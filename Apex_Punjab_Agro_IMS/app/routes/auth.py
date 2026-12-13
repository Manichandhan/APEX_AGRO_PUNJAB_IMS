"""Email-verified account setup, password login, and session management."""

from datetime import datetime, timedelta, timezone
import ipaddress
import hmac
import os
import secrets

from fastapi import APIRouter, Header, HTTPException, Request, Response, status

from app import queries
from app.database import get_db
from app.schemas import AuthLogin, AuthOtpRequest, AuthOtpVerify
from app.services.auth_service import (
    create_session,
    get_current_actor,
    hash_otp,
    hash_password,
    verify_otp,
    verify_password,
)
from app.services.mail_service import SMTPDeliveryError, send_verification_code


router = APIRouter(prefix="/api/auth", tags=["authentication"])
OTP_LIFETIME = timedelta(minutes=10)
OTP_RESEND_DELAY = timedelta(seconds=60)
MAX_OTP_ATTEMPTS = 5


def _is_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _authorize_initial_setup(request: Request, setup_key: str) -> None:
    """Require a deployment secret for first-account setup over the network."""
    if _is_loopback(request):
        return
    expected = os.getenv("APEX_INITIAL_SETUP_KEY", "")
    if not expected or not setup_key or not hmac.compare_digest(setup_key, expected):
        raise HTTPException(
            status_code=403,
            detail=(
                "Initial account setup is available only on this computer unless the "
                "deployment owner configures its setup key."
            ),
        )


@router.get("/status")
def auth_status(authorization: str | None = Header(default=None)):
    actor = get_current_actor(authorization)
    with get_db() as connection:
        saved = {
            row["role"]: row
            for row in connection.execute(queries.LIST_AUTH_ACCOUNTS).fetchall()
        }
    accounts = []
    for role in ("admin", "user"):
        row = saved.get(role)
        may_view_email = actor is not None and (actor["role"] == "admin" or actor["role"] == role)
        accounts.append({
            "role": role,
            "configured": row is not None,
            "email": row["email"] if row is not None and may_view_email else None,
        })
    current = {"role": actor["role"], "email": actor["email"]} if actor else None
    return {"accounts": accounts, "current": current}


@router.post("/request-otp", status_code=status.HTTP_202_ACCEPTED)
def request_otp(
    payload: AuthOtpRequest,
    request: Request,
    authorization: str | None = Header(default=None),
):
    actor = get_current_actor(authorization)
    with get_db() as connection:
        account = connection.execute(queries.GET_AUTH_ACCOUNT, (payload.role,)).fetchone()
        latest = connection.execute(
            queries.GET_LATEST_AUTH_OTP, (payload.role, payload.email)
        ).fetchone()

    if account is None:
        _authorize_initial_setup(request, payload.setup_key)
    if account is not None and account["email"].casefold() != payload.email.casefold():
        if actor is None or (actor["role"] != payload.role and actor["role"] != "admin"):
            raise HTTPException(
                status_code=403,
                detail=(
                    "The email does not match this account's saved email. "
                    "Use the saved email to reset its password, or sign in before changing the email."
                ),
            )

    if latest is not None:
        created_at = datetime.fromisoformat(latest["created_at"])
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        remaining = OTP_RESEND_DELAY - (datetime.now(timezone.utc) - created_at)
        if remaining.total_seconds() > 0:
            retry_after = max(1, int(remaining.total_seconds()))
            raise HTTPException(
                status_code=429,
                detail=f"Wait {retry_after} seconds before requesting another code",
                headers={"Retry-After": str(retry_after)},
            )

    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        send_verification_code(payload.email, payload.role, code)
    except SMTPDeliveryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    expires_at = (datetime.now(timezone.utc) + OTP_LIFETIME).isoformat(timespec="seconds")
    with get_db() as connection:
        connection.execute(queries.DELETE_AUTH_OTPS_FOR_ROLE, (payload.role,))
        connection.execute(
            queries.INSERT_AUTH_OTP,
            (payload.role, payload.email, hash_otp(code), expires_at),
        )
    return {"message": f"A verification code was sent to {payload.email}", "expires_in_seconds": 600}


@router.post("/verify-otp")
def verify_account_otp(
    payload: AuthOtpVerify,
    request: Request,
    authorization: str | None = Header(default=None),
):
    actor = get_current_actor(authorization)
    now = datetime.now(timezone.utc)
    otp_error: tuple[int, str] | None = None
    with get_db() as connection:
        account = connection.execute(queries.GET_AUTH_ACCOUNT, (payload.role,)).fetchone()
        if account is None:
            _authorize_initial_setup(request, payload.setup_key)
        otp_row = connection.execute(
            queries.GET_LATEST_AUTH_OTP, (payload.role, payload.email)
        ).fetchone()
        if otp_row is None:
            otp_error = (400, "Request a new verification code first")
        elif otp_row["attempts"] >= MAX_OTP_ATTEMPTS:
            connection.execute(queries.DELETE_AUTH_OTP, (otp_row["otp_id"],))
            otp_error = (429, "Too many incorrect codes. Request a new code.")
        else:
            expires_at = datetime.fromisoformat(otp_row["expires_at"])
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= now:
                connection.execute(queries.DELETE_AUTH_OTP, (otp_row["otp_id"],))
                otp_error = (400, "Verification code expired. Request a new code.")
            elif not verify_otp(payload.otp, otp_row["otp_hash"]):
                connection.execute(queries.INCREMENT_AUTH_OTP_ATTEMPTS, (otp_row["otp_id"],))
                if otp_row["attempts"] + 1 >= MAX_OTP_ATTEMPTS:
                    connection.execute(queries.DELETE_AUTH_OTP, (otp_row["otp_id"],))
                otp_error = (400, "Incorrect verification code")
            else:
                verified_at = now.isoformat(timespec="seconds")
                connection.execute(
                    queries.UPSERT_AUTH_ACCOUNT,
                    (payload.role, payload.email, hash_password(payload.new_password), verified_at),
                )
                connection.execute(queries.DELETE_AUTH_OTP, (otp_row["otp_id"],))
                connection.execute(queries.DELETE_AUTH_SESSIONS_FOR_ROLE, (payload.role,))

    if otp_error is not None:
        raise HTTPException(status_code=otp_error[0], detail=otp_error[1])
    if actor is not None and actor["role"] == "admin" and payload.role != "admin":
        return {"access_token": None, "token_type": "bearer", "role": actor["role"],
                "email": actor["email"], "updated_role": payload.role}
    token, _, expires_at = create_session(payload.role)
    return {"access_token": token, "token_type": "bearer", "role": payload.role,
            "email": payload.email, "expires_at": expires_at}


@router.post("/login")
def login(payload: AuthLogin):
    with get_db() as connection:
        connection.execute(
            queries.DELETE_EXPIRED_AUTH_SESSIONS,
            (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
        )
        account = connection.execute(queries.GET_AUTH_ACCOUNT, (payload.role,)).fetchone()
    if (
        account is None
        or account["email"].casefold() != payload.email.casefold()
        or not verify_password(payload.password, account["password_hash"])
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email, password, or account type is incorrect",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, _, expires_at = create_session(payload.role)
    return {"access_token": token, "token_type": "bearer", "role": payload.role,
            "email": account["email"], "expires_at": expires_at}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(authorization: str | None = Header(default=None)):
    actor = get_current_actor(authorization)
    if actor is not None:
        with get_db() as connection:
            connection.execute(queries.DELETE_AUTH_SESSION, (actor["token_hash"],))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
