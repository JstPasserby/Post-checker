from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from .config import CATEGORIES, device, read_json


class TextEncoder:
    def __init__(self, tokenizer, model, max_length: int):
        self.tokenizer = tokenizer
        self.model = model.to(device()).eval()
        self.max_length = max_length

    @classmethod
    def load(cls, version: str, models_dir: Path) -> "TextEncoder":
        folder = models_dir / version / "text"
        config = read_json(folder / "config.json")
        tokenizer = AutoTokenizer.from_pretrained(
            folder / "tokenizer", local_files_only=True
        )
        model = AutoModelForSequenceClassification.from_pretrained(
            folder, local_files_only=True, problem_type="multi_label_classification"
        )
        if model.config.num_labels != len(CATEGORIES):
            raise ValueError("Expected one text output per category")
        return cls(tokenizer, model, config.get("max_length", 128))

    @torch.no_grad()
    def encode(self, caption: str) -> dict[str, float]:
        inputs = self.tokenizer(
            caption, max_length=self.max_length, truncation=True, return_tensors="pt"
        ).to(self.model.device)
        scores = self.model(**inputs).logits[0].sigmoid().tolist()
        return dict(zip(CATEGORIES, scores, strict=True))
