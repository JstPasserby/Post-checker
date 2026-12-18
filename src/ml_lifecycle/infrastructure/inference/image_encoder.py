from io import BytesIO
from pathlib import Path

import torch
from PIL import Image
from torch.nn.functional import normalize
from transformers import CLIPModel, CLIPProcessor

from .config import CATEGORIES, device, read_json


class ImageEncoder:
    @classmethod
    def load(cls, version: str, models_dir: Path) -> "ImageEncoder":
        return cls(read_json(models_dir / version / "image/config.json"))

    @torch.no_grad()
    def __init__(self, config: dict):
        self.scale = float(config.get("scale", 100.0))
        self.processor = CLIPProcessor.from_pretrained(config["model"], use_fast=False)
        self.model = CLIPModel.from_pretrained(config["model"]).to(device()).eval()
        prompts = [config["prompts"][c] for c in CATEGORIES] + [
            config["neutral_prompt"]
        ]
        tokens = self.processor(text=prompts, padding=True, return_tensors="pt")
        features = self.model.get_text_features(**tokens.to(self.model.device))
        self.prompts = normalize(features, dim=-1)

    @torch.no_grad()
    def encode(self, image_bytes: bytes) -> dict[str, float]:
        try:
            with Image.open(BytesIO(image_bytes), formats=("JPEG", "PNG")) as image:
                rgb = image.convert("RGB")
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Expected a valid JPEG or PNG image") from exc
        inputs = self.processor(images=rgb, return_tensors="pt").to(self.model.device)
        features = self.model.get_image_features(**inputs)
        similarities = normalize(features, dim=-1)[0] @ self.prompts.T
        scores = (self.scale * (similarities[:-1] - similarities[-1])).sigmoid()
        return dict(zip(CATEGORIES, scores.tolist(), strict=True))
