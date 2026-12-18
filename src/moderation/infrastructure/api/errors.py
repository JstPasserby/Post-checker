from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from moderation.application.errors import MLServiceUnavailable, MLTimeout, NotFound
from moderation.domain.errors import (
    AssessmentContractError,
    DomainError,
    InvalidTransition,
)


class NotAuthenticated(Exception):
    pass


class Forbidden(Exception):
    pass


class InvalidIdempotencyKey(Exception):
    pass


class IdempotencyConflict(Exception):
    pass


# More specific subclasses take precedence over their base classes.
PROBLEMS = {
    NotAuthenticated: (401, "not-authenticated", "A valid bearer token is required."),
    Forbidden: (403, "forbidden", "The token does not grant this role."),
    InvalidIdempotencyKey: (
        400,
        "invalid-idempotency-key",
        "Idempotency-Key must be a UUID.",
    ),
    IdempotencyConflict: (
        409,
        "idempotency-key-conflict",
        "This key was used with a different body.",
    ),
    NotFound: (404, "not-found", None),
    RequestValidationError: (
        422,
        "schema-violation",
        "The request does not match the schema.",
    ),
    AssessmentContractError: (
        502,
        "ml-contract-error",
        "The assessment contract was violated.",
    ),
    MLTimeout: (504, "ml-timeout", "The ML service timed out."),
    MLServiceUnavailable: (503, "ml-unavailable", "The ML service is unavailable."),
    InvalidTransition: (409, "invalid-transition", None),
    DomainError: (400, "domain-error", None),
}


def problem_body(path: str, exc: Exception) -> dict:
    if isinstance(exc, HTTPException):
        status = exc.status_code
        kind = HTTPStatus(status).phrase.lower().replace(" ", "-")
        detail = str(exc.detail)
    else:
        status, kind, detail = next(
            (spec for error, spec in PROBLEMS.items() if isinstance(exc, error)),
            (500, "internal-error", "An unexpected error occurred."),
        )
    return {
        "type": kind,
        "title": HTTPStatus(status).phrase,
        "status": status,
        "detail": detail or str(exc),
        "instance": path,
    }


async def problem_handler(request: Request, exc: Exception) -> JSONResponse:
    body = problem_body(request.url.path, exc)
    headers = exc.headers if isinstance(exc, HTTPException) else None
    if body["status"] == 401:
        headers = {"WWW-Authenticate": "Bearer"}
    return JSONResponse(
        body,
        status_code=body["status"],
        headers=headers,
        media_type="application/problem+json",
    )


def install_handlers(app: FastAPI) -> None:
    for error in (*PROBLEMS, HTTPException, Exception):
        app.add_exception_handler(error, problem_handler)
