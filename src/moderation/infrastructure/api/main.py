from fastapi import FastAPI

app = FastAPI(title="Moderation API")


@app.get("/v1/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/ready")
async def ready() -> dict[str, str]:
    return {"status": "ready"}
