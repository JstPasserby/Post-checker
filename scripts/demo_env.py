"""Generate local-only demo credentials and check offline prerequisites."""

import argparse
import json
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "bundle-2026-12-18-b"
KEYS = ("DEMO_USER_KEY", "DEMO_MODERATOR_KEY", "DEMO_DB_PASSWORD")


def check_files():
    bundle = ROOT / "artifacts/bundles" / VERSION
    clip = ROOT / "artifacts/pretrained/clip"
    required = [
        bundle / "bundle.json",
        bundle / "image/config.json",
        bundle / "fusion/config.json",
        bundle / "text/config.json",
        bundle / "text/model.safetensors",
        bundle / "text/tokenizer/tokenizer.json",
        clip / "config.json",
        clip / "pytorch_model.bin",
        clip / "preprocessor_config.json",
        clip / "tokenizer.json",
    ]
    for path in required:
        if not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"Missing {path.relative_to(ROOT)}. See docs/demo.md.")
    if (
        json.loads((bundle / "image/config.json").read_text())["model"]
        != "artifacts/pretrained/clip"
    ):
        raise SystemExit("Expected B's local CLIP checkpoint. See docs/demo.md.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true")
    args = parser.parse_args()
    if args.real:
        check_files()
    env = ROOT / ".env.demo.local"
    if not env.exists():
        with env.open("x") as f:
            env.chmod(0o600)
            for key in KEYS:
                f.write(f"{key}={secrets.token_hex(24)}\n")


if __name__ == "__main__":
    main()
