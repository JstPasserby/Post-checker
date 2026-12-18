import logging
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from .config import CATEGORIES, read_json
from .fusion import Fusion

if TYPE_CHECKING:
    from .image_encoder import ImageEncoder
    from .text_encoder import TextEncoder

_cache: dict[tuple[Path, str], "Bundle"] = {}
_lock = Lock()


@dataclass
class Bundle:
    version: str
    image: "ImageEncoder"
    text: "TextEncoder | None"
    fusion: Fusion

    @classmethod
    def load(cls, version: str, models_dir: Path) -> "Bundle":
        key = (models_dir.resolve(), version)
        with _lock:
            if key in _cache:
                return _cache[key]
            folder = models_dir / version
            if not folder.is_dir():
                raise FileNotFoundError(f"Bundle directory not found: {folder}")
            manifest = read_json(folder / "bundle.json")
            if (
                manifest["version"] != version
                or tuple(manifest["categories"]) != CATEGORIES
            ):
                raise ValueError(
                    "Bundle version or categories do not match the contract"
                )

            from .image_encoder import ImageEncoder
            from .text_encoder import TextEncoder

            fusion = Fusion.load(version, models_dir)
            text = None
            if (folder / "text").exists():
                text = TextEncoder.load(version, models_dir)
            elif fusion.model is not None:
                raise ValueError("MLP fusion requires a text model")
            else:
                logging.getLogger(__name__).info("Image-only demo bundle %s", version)
            image = ImageEncoder.load(version, models_dir)
            bundle = cls(version, image, text, fusion)
            _cache[key] = bundle
            return bundle

    def assess(self, image_bytes: bytes, caption: str) -> list[dict]:
        scores = self.image.encode(image_bytes)
        component = "image"
        if self.text is not None:
            scores = self.fusion.fuse(self.text.encode(caption), scores)
            component = "fusion"
        return [
            {
                "category": c,
                "score": scores[c],
                "model_version": f"{component}-{self.version}",
            }
            for c in CATEGORIES
        ]
