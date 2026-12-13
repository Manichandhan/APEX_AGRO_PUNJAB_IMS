"""Password, OTP, and bearer-session primitives."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets

from app import queries
from app.database import get_db


PASSWORD_ITERATIONS = 310_000
OTP_ITERATIONS = 120_000
SESSION_HOURS = 12


def _pbkdf2(value: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), salt, iterations)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _pbkdf2(password, salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations_text, salt_hex, digest_hex = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = _pbkdf2(password, bytes.fromhex(salt_hex), int(iterations_text))
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def hash_otp(code: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _pbkdf2(code, salt, OTP_ITERATIONS)
    return f"{salt.hex()}${digest.hex()}"


def verify_otp(code: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        candidate = _pbkdf2(code, bytes.fromhex(salt_hex), OTP_ITERATIONS)
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def create_session(role: str) -> tuple[str, str, str]:
    token = secrets.token_urlsafe(36)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).isoformat(timespec="seconds")
    with get_db() as connection:
        connection.execute(queries.INSERT_AUTH_SESSION, (token_hash, role, expires_at))
    return token, token_hash, expires_at


def get_current_actor(authorization: str | None) -> dict | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.casefold() != "bearer" or not token:
        return None
    token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    with get_db() as connection:
        row = connection.execute(queries.GET_AUTH_SESSION, (token_hash,)).fetchone()
        if row is None:
            return None
        expires_at = datetime.fromisoformat(row["expires_at"])
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            connection.execute(queries.DELETE_AUTH_SESSION, (token_hash,))
            return None
        return {"role": row["role"], "email": row["email"], "token_hash": token_hash}
