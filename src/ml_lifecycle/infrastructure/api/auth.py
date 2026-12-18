import os

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


def current_role(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    if credentials:
        for entry in os.getenv("API_KEYS", "").split(","):
            token, _, role = entry.strip().partition(":")
            if token == credentials.credentials and role:
                if role not in {"user", "moderator", "service", "admin"}:
                    raise HTTPException(403, "This role does not grant access.")
                return role
    raise HTTPException(
        401, "A valid bearer token is required.", headers={"WWW-Authenticate": "Bearer"}
    )


def current_service(role: str = Depends(current_role)) -> str:
    if role != "service":
        raise HTTPException(403, "A service key is required.")
    return role


def current_admin(role: str = Depends(current_role)) -> str:
    if role != "admin":
        raise HTTPException(403, "An admin key is required.")
    return role
