import argparse
import csv
from pathlib import Path

from ..inference.config import CATEGORIES
from ..inference.fusion import make_mlp
from .common import SEED, metrics, probability, split, write_json


def train(bundle: Path, dataset: Path | None = None):
    folder = bundle / "fusion"
    if not dataset:
        config = {
            "type": "weighted_average",
            "weights": {c: [0.5, 0.5] for c in CATEGORIES},
        }
        write_json(folder / "config.json", config)
        write_json(folder / "metrics.json", {"type": config["type"]})
        return

    import torch

    torch.manual_seed(SEED)
    features, labels = [], []
    with dataset.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            features.append(
                [
                    probability(row[f"{source}_score_{c}"])
                    for source in ("text", "image")
                    for c in CATEGORIES
                ]
            )
            labels.append(
                [int(probability(row[f"label_{c}"]) >= 0.5) for c in CATEGORIES]
            )

    train_ids, val_ids = split(len(features))
    x, y = torch.tensor(features), torch.tensor(labels, dtype=torch.float32)
    model = make_mlp()
    loss = torch.nn.BCEWithLogitsLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.01)
    train_indices = torch.tensor(train_ids)
    for _ in range(100):
        for batch in train_indices[torch.randperm(len(train_ids))].split(64):
            optimizer.zero_grad()
            loss(model(x[batch]), y[batch]).backward()
            optimizer.step()

    with torch.no_grad():
        predictions = model.eval()(x[val_ids]).sigmoid().tolist()
    result = metrics(y[val_ids].tolist(), predictions)
    write_json(folder / "config.json", {"type": "mlp"})
    torch.save(model.state_dict(), folder / "model.pt")
    write_json(folder / "metrics.json", result)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--dataset", type=Path)
    train(**vars(parser.parse_args()))
