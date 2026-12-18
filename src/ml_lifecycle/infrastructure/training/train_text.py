"""Fine-tune an encoder on training rows and checkpoint by validation loss."""

import argparse
import os
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer, set_seed

from ..inference.config import CATEGORIES, read_json
from .common import SEED, write_json
from .text_data import prepare


def positive_weights(labels, mode, cap=None):
    if mode == "none":
        return None
    if mode != "balanced" or (cap is not None and cap <= 0):
        raise ValueError("Expected balanced or none and a positive optional cap")
    counts = labels.sum(dim=0)
    ratios = (len(labels) - counts) / counts.clamp(min=1)
    weights = torch.where((counts > 0) & (counts < len(labels)), ratios, 1.0)
    return weights.clamp(max=cap) if cap else weights


def train(
    dataset: Path,
    out: Path,
    base: str,
    epochs: int,
    batch_size: int,
    max_length: int,
    seed=SEED,
    device="cpu",
    learning_rate=5e-5,
    class_weight="balanced",
    weight_cap=None,
    patience=2,
    split_dir=None,
    plots=False,
    objective="f1",
):
    if min(epochs, batch_size, max_length, learning_rate, patience) <= 0:
        raise ValueError("Training parameters must be positive")
    folder = out / "text"
    if (out / "bundle.json").exists() or folder.exists():
        raise FileExistsError("Choose a fresh output folder for training")
    set_seed(seed)
    texts, labels, ids = prepare(dataset, split_dir or out, seed)
    train_ids, val_ids = ids["train"], ids["validation"]
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable")
    tokenizer = AutoTokenizer.from_pretrained(base)
    model = AutoModelForSequenceClassification.from_pretrained(
        base,
        num_labels=len(CATEGORIES),
        problem_type="multi_label_classification",
        id2label=dict(enumerate(CATEGORIES)),
        label2id={c: i for i, c in enumerate(CATEGORIES)},
    ).to(device)
    model.config.base_model = str(base)
    y = torch.tensor(labels, dtype=torch.float32, device=device)
    weights = positive_weights(y[train_ids], class_weight, weight_cap)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate)
    settings = dict(
        objective=objective,
        base=str(base),
        epochs=epochs,
        batch_size=batch_size,
        max_length=max_length,
        seed=seed,
        device=device,
        learning_rate=learning_rate,
        patience=patience,
        class_weight=class_weight,
        weight_cap=weight_cap,
        pos_weight=weights.tolist() if weights is not None else None,
        split_sha256=read_json((split_dir or out) / "split.json")["sha256"],
        history=[],
    )
    print(settings, flush=True)

    def logits(rows):
        batch = tokenizer(
            [texts[i] for i in rows],
            truncation=True,
            max_length=max_length,
            padding=True,
            return_tensors="pt",
        )
        return model(**batch.to(device)).logits

    best = float("inf")
    for epoch in range(1, epochs + 1):
        model.train()
        order = torch.randperm(len(train_ids)).tolist()
        for start in range(0, len(order), batch_size):
            rows = [train_ids[i] for i in order[start : start + batch_size]]
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(logits(rows), y[rows])
            loss.backward()
            optimizer.step()
            if start % (100 * batch_size) == 0:
                print(f"epoch={epoch} rows={start} loss={loss.item():.4f}", flush=True)
        model.eval()
        with torch.no_grad():
            raw = torch.cat(
                [
                    logits(val_ids[i : i + batch_size])
                    for i in range(0, len(val_ids), batch_size)
                ]
            )
            val_loss = loss_fn(raw, y[val_ids]).item()
        if not np.isfinite(val_loss):
            raise ValueError("Non-finite validation loss")
        settings["history"].append(val_loss)
        if val_loss < best:
            best = val_loss
            settings["best_epoch"] = epoch
            predictions = raw.sigmoid().cpu().numpy()
            model.save_pretrained(folder, safe_serialization=True)
            config = folder / "config.json"
            write_json(
                config,
                read_json(config)
                | {"num_labels": len(CATEGORIES), "max_length": max_length},
            )
            tokenizer.save_pretrained(folder / "tokenizer")
        elif epoch - settings["best_epoch"] >= patience:
            break
    write_json(folder / "training.json", settings)
    from .evaluation import validation_report

    return validation_report(
        folder, labels[val_ids], predictions, plots=plots, objective=objective
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split-dir", type=Path)
    parser.add_argument("--base", default="distilbert-base-uncased")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--max-length", type=int, default=128)
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument(
        "--device",
        choices=["cpu", "cuda", "auto"],
        default=os.getenv("ML_DEVICE", "cpu"),
    )
    parser.add_argument(
        "--class-weight", choices=["none", "balanced"], default="balanced"
    )
    parser.add_argument("--weight-cap", type=float)
    parser.add_argument("--patience", type=int, default=2)
    parser.add_argument("--objective", choices=["fixed", "f1"], default="f1")
    parser.add_argument("--plots", action="store_true")
    train(**vars(parser.parse_args()))
