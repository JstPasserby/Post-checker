import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from ..deps import current_user, require_user
from ..schemas import UploadResponse

router = APIRouter()
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


async def _upload_user(request: Request, user: str = Depends(current_user)) -> str:
    require_user(user)
    content_type = request.headers.get("content-type", "")
    if content_type.partition(";")[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Use multipart/form-data for uploads.")
    # FastAPI has already parsed and cached the form before resolving dependencies.
    form = await request.form()
    if (
        sum(isinstance(item, StarletteUploadFile) for _, item in form.multi_items())
        != 1
    ):
        raise HTTPException(400, "Send one file in a multipart form.")
    return user


def _store(data: bytes) -> UploadResponse:
    directory = Path(os.getenv("UPLOADS_DIR", "uploads"))
    directory.mkdir(parents=True, exist_ok=True)
    storage_key = str(uuid4())
    (directory / storage_key).write_bytes(data)
    return UploadResponse(
        storage_key=storage_key,
        sha256=sha256(data).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )


@router.post("/uploads", status_code=201)
async def upload(
    file: UploadFile = File(...), user: str = Depends(_upload_user)
) -> UploadResponse:
    if not (file.content_type or "").lower().startswith("image/"):
        raise HTTPException(415, "An image content type is required.")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The image exceeds the upload size limit.")
    return await run_in_threadpool(_store, data)
