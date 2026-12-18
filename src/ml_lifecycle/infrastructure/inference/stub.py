from hashlib import sha256

from .config import CATEGORIES

BUNDLE_VERSION = "bundle-2025-01-01-a"


def assess(image_sha256: str, caption: str) -> list[dict]:
    """Map SHA-256(UTF-8 digest + caption + category) to [0, 1] as big-endian."""
    signals = []
    for category in CATEGORIES:
        digest = sha256((image_sha256 + caption + category).encode()).digest()
        score = int.from_bytes(digest, "big") / (2**256 - 1)
        signals.append(
            {"category": category, "score": score, "model_version": "stub-v1"}
        )
    return signals
