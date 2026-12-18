import argparse
import csv
from pathlib import Path

from ..inference.config import CATEGORIES
from .common import metrics, probability, write_json

CLIP = "openai/clip-vit-base-patch32"
PROMPTS = {
    "hate_speech": "a hateful image with racist slogans or hate symbols",
    "harassment": "a picture of someone being bullied or humiliated",
    "nsfw": "a sexually explicit image with nudity",
    "violence": "a violent attack with weapons or blood",
}


def train(out: Path, eval_csv: Path | None = None, model: str = CLIP):
    config = {
        "model": model,
        "prompts": PROMPTS,
        "neutral_prompt": "an ordinary safe everyday photo",
        "scale": 100.0,
    }
    write_json(out / "image/config.json", config)
    result = {"type": "zero_shot"}
    if eval_csv:
        from ..inference.image_encoder import ImageEncoder

        encoder = ImageEncoder.load(out.name, out.parent)
        labels, scores = [], []
        with eval_csv.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                image = (eval_csv.parent / row["image_path"]).read_bytes()
                prediction = encoder.encode(image)
                scores.append([prediction[c] for c in CATEGORIES])
                labels.append([int(probability(row[c]) >= 0.5) for c in CATEGORIES])
        result.update(metrics(labels, scores))
    write_json(out / "image/metrics.json", result)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--model", default=CLIP, help="CLIP identifier or local directory"
    )
    parser.add_argument("--eval-csv", type=Path)
    train(**vars(parser.parse_args()))
