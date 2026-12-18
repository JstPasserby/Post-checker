"""Run inside the demo moderation container after Compose reports readiness."""

import hashlib
import os
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from PIL import Image

EXPECTED = "bundle-2026-12-18-b"


def main():
    # Exercise the same shared upload volume and service address as a real post.
    # Bypass case creation so repeated startups never populate moderation history.
    with NamedTemporaryFile(dir=os.environ["UPLOADS_DIR"], suffix=".png") as image:
        Image.new("RGB", (640, 360), "skyblue").save(image, "PNG")
        image.seek(0)
        body = {
            "image_ref": {
                "storage_key": Path(image.name).name,
                "sha256": hashlib.sha256(image.read()).hexdigest(),
            },
            "caption": "A clear blue sky over the lake.",
        }
        url = os.environ["ML_SERVICE_URL"] + "/v1/assess"
        with httpx.Client(timeout=60, trust_env=False) as client:
            for _ in range(3):
                started = time.monotonic()
                response = client.post(url, json=body)
                elapsed = time.monotonic() - started
                response.raise_for_status()
                result = response.json()
                signals = result["signals"]
                if (
                    result["model_bundle_version"] != EXPECTED
                    or len(signals) != 4
                    or any(s["model_version"] != f"fusion-{EXPECTED}" for s in signals)
                ):
                    raise SystemExit("Expected four fused signals from demo bundle B.")
                print(f"Real inference probe · {EXPECTED} · {elapsed:.2f}s", flush=True)
                # Leave headroom under moderation's existing ten-second deadline.
                if elapsed < 8:
                    return
                time.sleep(2)
        raise SystemExit("Slow inference. Reduce load and retry make demo-real.")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPError as exc:
        raise SystemExit("Real inference probe failed. Check make demo-logs.") from exc
