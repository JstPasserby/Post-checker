import json
import os
from pathlib import Path

from shared.contracts import load_contract

CATEGORIES = tuple(load_contract("categories.v1.json")["categories"])


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def device() -> str:
    import torch

    return (
        "cuda"
        if os.getenv("ML_DEVICE") == "cuda" and torch.cuda.is_available()
        else "cpu"
    )
