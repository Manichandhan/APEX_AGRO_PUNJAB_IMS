"""Role dependencies backed by verified bearer sessions."""

from typing import Annotated

from fastapi import Header, HTTPException, status

from app.services.auth_service import get_current_actor


def require_user(
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    """Require a valid signed-in admin or user session."""
    actor = get_current_actor(authorization)
    if actor is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in with a verified account to continue",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return actor


def require_admin(
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    """Require a valid signed-in admin account."""
    actor = require_user(authorization)
    if actor["role"] != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin account required")
    return actor
