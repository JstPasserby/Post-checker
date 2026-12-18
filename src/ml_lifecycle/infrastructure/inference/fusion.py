from pathlib import Path

from .config import CATEGORIES, read_json


def make_mlp():
    from torch import nn

    return nn.Sequential(
        nn.Linear(2 * len(CATEGORIES), 32), nn.ReLU(), nn.Linear(32, len(CATEGORIES))
    )


class Fusion:
    def __init__(self, weights: dict, model=None):
        self.weights = weights
        self.model = model

    @classmethod
    def load(cls, version: str, models_dir: Path) -> "Fusion":
        folder = models_dir / version / "fusion"
        config = read_json(folder / "config.json")
        if config["type"] == "weighted_average":
            return cls(config.get("weights", {}))
        if config["type"] != "mlp":
            raise ValueError("Unknown fusion type")
        import torch

        model = make_mlp()
        model.load_state_dict(
            torch.load(folder / "model.pt", map_location="cpu", weights_only=True)
        )
        return cls({}, model.eval())

    def fuse(
        self, text_scores: dict[str, float], image_scores: dict[str, float]
    ) -> dict[str, float]:
        if self.model is None:
            result = {}
            for c in CATEGORIES:
                t, i = self.weights.get(c, (0.5, 0.5))
                if t < 0 or i < 0 or t + i <= 0:
                    raise ValueError(f"Invalid fusion weights for {c}")
                score = (t * text_scores[c] + i * image_scores[c]) / (t + i)
                result[c] = max(0.0, min(1.0, score))
            return result
        import torch

        features = [
            scores[c] for scores in (text_scores, image_scores) for c in CATEGORIES
        ]
        with torch.no_grad():
            scores = self.model(torch.tensor(features, dtype=torch.float32)).sigmoid()
        return dict(zip(CATEGORIES, scores.tolist(), strict=True))
