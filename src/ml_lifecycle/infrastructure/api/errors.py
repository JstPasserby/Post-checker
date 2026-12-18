from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from ml_lifecycle.application.registry import ModelNotFound
from ml_lifecycle.domain.errors import DomainError


async def problem(request: Request, exc: Exception) -> JSONResponse:
    headers = None
    if isinstance(exc, ModelNotFound):
        status, kind, detail = 404, "not-found", "Unknown model version."
    elif isinstance(exc, DomainError):
        status, kind, detail = 409, "invalid-transition", str(exc)
    elif isinstance(exc, RequestValidationError):
        if request.url.path == "/v1/assess":
            return await request_validation_exception_handler(request, exc)
        status, kind, detail = 422, "schema-violation", "Invalid request."
    elif isinstance(exc, HTTPException):
        status, detail, headers = exc.status_code, exc.detail, exc.headers
        kind = {
            401: "not-authenticated",
            403: "forbidden",
            422: "schema-violation",
        }.get(status, HTTPStatus(status).phrase.lower().replace(" ", "-"))
    else:
        status, kind, detail = 500, "internal-error", "Unexpected server error."
    return JSONResponse(
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
        content={
            "type": kind,
            "title": HTTPStatus(status).phrase,
            "status": status,
            "detail": detail,
            "instance": request.url.path,
        },
    )


def install_handlers(app: FastAPI) -> None:
    for error in (
        ModelNotFound,
        DomainError,
        RequestValidationError,
        HTTPException,
        Exception,
    ):
        app.add_exception_handler(error, problem)
