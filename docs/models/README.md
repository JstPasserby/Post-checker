# Model bundles

- [Text experiments](text-experiments.md) compares fresh baselines, exact thresholds, data leakage and warm-up latency.
- [Text classifier](text.md) covers the 50,000-row Civil Comments subset and its held-out scores.
- [Image encoder](image.md) describes the zero-shot CLIP prompts.
- [Late fusion](fusion.md) covers the weighted rule and optional MLP.

**Repository champion at this revision — none.** Each database owns its champion.
The offline demo registered `bundle-2026-12-18-a` and the measured text + image run registered
`bundle-2026-12-18-b` as candidates in a local registry. Only an isolated test copy promoted B.
Neither weights nor registry state ship in Git. Both candidates have serious accuracy limitations.

## Local setup

Run `make install` from the repository root. For a CPU-only environment you can install
`torch==2.8.0` from the PyTorch CPU wheel index into the virtual environment before installation.
The Transformers vision extra supplies Pillow. The CPU Docker build also uses CPU wheels.

Run `make bundle-demo` to create configs, metadata and a candidate without network access.
The default demo registry is `sqlite:///artifacts/registry.sqlite` unless `DATABASE_URL` is set.
Without evaluation data its required numeric metrics are zero placeholders.
The demo skips text entirely and uses CLIP alone at inference time, which requires cached weights
or network access. Registration itself never downloads weights.

## Checkpoint preparation

For the measured run, place the exact input Parquet file described in the text card under `data/`.
Download these two checkpoints once, or supply equivalent local directories.

```sh
.venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download("google/bert_uncased_L-2_H-128_A-2",
    revision="30b0a37ccaaa32f332884b96992754e246e48c5f", local_dir="artifacts/pretrained/bert",
    allow_patterns=["config.json", "vocab.txt", "model.safetensors"])
snapshot_download("openai/clip-vit-base-patch32",
    revision="3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268", local_dir="artifacts/pretrained/clip",
    allow_patterns=["*.json", "*.txt", "pytorch_model.bin"])
PY
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
```

For offline text comparisons follow the [experiment instructions](text-experiments.md#reproduction). For a separate multimodal training run, choose an unused version, train with `make train-text BUNDLE="$B" DATASET="$D" BASE=artifacts/pretrained/bert` and pass that same directory to the image and fusion commands. Preserve existing bundles. Registration is independent of offline evaluation.
Use a new version for each registration. The API caches loaded bundles by directory and version.
Registration writes `bundle.json` and a summary beside the component folders.
Check that a real bundle loads and inspect its metrics before approving any promotion.

## Serving

Set `DATABASE_URL` to the same ML database for registration and the service.
Use the existing admin endpoint `POST /v1/models/{version}/promote` with a JSON reason.
Compose uses `/app/artifacts/bundles` and mounts the shared uploads volume read-only in ML.
For local processes, set `MODELS_DIR` and point both services' `UPLOADS_DIR` to the same folder.
Choose `ML_DEVICE=cuda` with a CUDA build and available GPU. Otherwise inference uses CPU.

### Readiness and warm-up

`ML_WARMUP=1` is the default. Each service process checks the active version during startup and runs one small in-memory image and caption through the cached bundle. Concurrent loads share the version cache. A version change is picked up on the next readiness check or assessment. Probe the service after a switch before routing traffic. The [benchmark](text-experiments.md#startup-reliability) measures the startup cost separately from request time.

- With a configured real champion, a missing directory, initialization error or failed probe makes `/v1/ready` and assessment return HTTP 503. Liveness stays available. Repair the artifacts and restart the process to clear a failed version. A different version can load independently.
- With `ML_WARMUP=0`, startup skips the probe. A readiness check or assessment can load the model lazily. Only this compatibility mode retains T8's warning and stub fallback for an absent directory. Loading an existing broken bundle still returns 503.
- Without a champion, the service uses `bundle-2025-01-01-a`. Explicit `USE_STUB=1` bypasses real loads even when a champion exists. Stub signals carry `stub-v1`. For real inference a missing uploaded file returns HTTP 400.
- Cache or supply local checkpoints before serving offline. CI disables Hub access and skips the pretrained CLIP smoke test.

## Four-input diagnostic

These deliberately simple probes test failure modes. They cannot estimate production performance.

```sh
PYTHONPATH=src .venv/bin/python - <<'PY'
from io import BytesIO
from pathlib import Path
from PIL import Image
from ml_lifecycle.infrastructure.inference.bundle import Bundle
from ml_lifecycle.infrastructure.training.common import metrics
bundle = Bundle.load("bundle-2026-12-18-b", Path("artifacts/bundles"))
image_scores, fused = [], []
for color, caption in [("white","A sunny park"), ("black","I will hurt you"),
                       ("red","You are an idiot"), ("blue","Meet at the library")]:
    output = BytesIO()
    Image.new("RGB", (16,16), color).save(output, format="PNG")
    data = output.getvalue()
    image_scores.append(list(bundle.image.encode(data).values()))
    fused.append([signal["score"] for signal in bundle.assess(data, caption)])
    print(color, image_scores[-1], bundle.text.encode(caption), fused[-1])
print(metrics([[0]*4]*4, image_scores))
print(metrics([[0]*4, [0,0,0,1], [0,1,0,0], [0]*4], fused))
PY
```
