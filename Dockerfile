FROM python:3.12-slim AS installer
RUN python -m pip install --disable-pip-version-check --no-cache-dir uv==0.14.0

FROM python:3.12-slim
# PyTorch requires glibc. Even CPU-only wheels add hundreds of MB to this image.
WORKDIR /app
COPY requirements.txt .
# Resolve and download wheels in parallel. The installer stays in the build stage.
RUN --mount=from=installer,source=/usr/local/bin/uv,target=/usr/local/bin/uv \
    uv pip install --torch-backend cpu --system --no-cache -r requirements.txt

ENV PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    CONTRACTS_DIR=/app/contracts
COPY src/ src/
COPY contracts/ contracts/
