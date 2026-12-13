"""SMTP delivery and diagnostics for account verification codes."""

import logging
import os
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage


logger = logging.getLogger(__name__)
TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off", ""}


class SMTPConfigurationError(RuntimeError):
    """Raised when SMTP settings are missing or invalid."""


class SMTPDeliveryError(RuntimeError):
    """Raised when an SMTP connection or delivery attempt fails."""


@dataclass(frozen=True)
class SMTPSettings:
    host: str
    port: int
    sender: str
    username: str
    password: str
    use_ssl: bool

    @property
    def mode(self) -> str:
        return "implicit TLS" if self.use_ssl else "STARTTLS"


def _value(name: str, default: str = "") -> str:
    value = os.getenv(name, default).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1].strip()
    return value


def get_smtp_settings() -> SMTPSettings:
    host = _value("APEX_SMTP_HOST")
    sender = _value("APEX_SMTP_FROM")
    if not host or not sender:
        raise SMTPConfigurationError(
            "SMTP is not configured. Set APEX_SMTP_HOST and APEX_SMTP_FROM in the project .env file."
        )
    try:
        port = int(_value("APEX_SMTP_PORT", "587"))
    except ValueError as exc:
        raise SMTPConfigurationError("APEX_SMTP_PORT must be a number (usually 587 or 465).") from exc
    if not 1 <= port <= 65535:
        raise SMTPConfigurationError("APEX_SMTP_PORT must be between 1 and 65535.")

    raw_ssl = _value("APEX_SMTP_SSL").casefold()
    if raw_ssl not in TRUE_VALUES | FALSE_VALUES:
        raise SMTPConfigurationError("APEX_SMTP_SSL must be true or false.")
    use_ssl = raw_ssl in TRUE_VALUES or port == 465
    username = _value("APEX_SMTP_USERNAME")
    password = _value("APEX_SMTP_PASSWORD")
    if username and not password:
        raise SMTPConfigurationError(
            "APEX_SMTP_USERNAME is set but APEX_SMTP_PASSWORD is empty. Use your provider's SMTP/app password."
        )
    return SMTPSettings(host, port, sender, username, password, use_ssl)


def smtp_status() -> dict[str, object]:
    """Return safe-to-display settings without exposing credentials."""
    try:
        settings = get_smtp_settings()
    except SMTPConfigurationError as exc:
        return {"configured": False, "message": str(exc)}
    return {
        "configured": True,
        "host": settings.host,
        "port": settings.port,
        "mode": settings.mode,
        "authenticated": bool(settings.username),
    }


def log_smtp_status() -> None:
    status = smtp_status()
    if status["configured"]:
        logger.info(
            "SMTP config: host=%s port=%s mode=%s configured=yes authenticated=%s",
            status["host"], status["port"], status["mode"], status["authenticated"],
        )
    else:
        logger.warning("SMTP config: configured=no (%s)", status["message"])


def _send_message(message: EmailMessage) -> None:
    settings = get_smtp_settings()
    stage = "connecting"
    try:
        context = ssl.create_default_context()
        if settings.use_ssl:
            smtp = smtplib.SMTP_SSL(
                settings.host, settings.port, timeout=15, context=context
            )
            with smtp:
                if settings.username:
                    stage = "SMTP authentication"
                    smtp.login(settings.username, settings.password)
                stage = "message delivery"
                smtp.send_message(message)
        else:
            smtp = smtplib.SMTP(settings.host, settings.port, timeout=15)
            with smtp:
                stage = "initial EHLO"
                smtp.ehlo()
                stage = "STARTTLS negotiation"
                smtp.starttls(context=context)
                stage = "post-TLS EHLO"
                smtp.ehlo()
                if settings.username:
                    stage = "SMTP authentication"
                    smtp.login(settings.username, settings.password)
                stage = "message delivery"
                smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        logger.exception("SMTP authentication was rejected by host=%s port=%s", settings.host, settings.port)
        raise SMTPDeliveryError(
            "SMTP authentication was rejected. Check the SMTP username and provider credential."
        ) from exc
    except smtplib.SMTPServerDisconnected as exc:
        logger.exception("SMTP server disconnected during %s (host=%s port=%s)", stage, settings.host, settings.port)
        if stage == "SMTP authentication":
            detail = (
                "The SMTP connection closed during authentication without returning an error code. "
                "Check the SMTP username/credential and network path."
            )
        else:
            detail = (
                f"The SMTP server disconnected during {stage}. Check host, port, TLS mode, "
                "and network/firewall access."
            )
        raise SMTPDeliveryError(detail) from exc
    except (TimeoutError, socket.timeout) as exc:
        logger.exception("SMTP connection timed out during %s for host=%s port=%s", stage, settings.host, settings.port)
        raise SMTPDeliveryError(
            f"SMTP timed out during {stage}. Check internet access, firewall rules, host, and port."
        ) from exc
    except smtplib.SMTPNotSupportedError as exc:
        logger.exception("SMTP server does not support the selected TLS mode for host=%s port=%s", settings.host, settings.port)
        raise SMTPDeliveryError(
            "The SMTP server rejected the selected TLS mode. Use port 587 with APEX_SMTP_SSL=false, or implicit TLS on port 465."
        ) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        logger.exception("SMTP server refused the recipient for host=%s port=%s", settings.host, settings.port)
        raise SMTPDeliveryError(
            "SMTP rejected the recipient address. Check the destination address and sender permissions."
        ) from exc
    except smtplib.SMTPDataError as exc:
        response = exc.smtp_error.decode("utf-8", "replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error)
        logger.exception("SMTP rejected message data (code=%s) for host=%s port=%s", exc.smtp_code, settings.host, settings.port)
        response_lower = response.casefold()
        if (
            "not authorized to send emails from" in response_lower
            or ("domain" in response_lower and "not verified" in response_lower)
        ):
            detail = (
                "Resend rejected the From address because its domain is not verified or is not authorized for this API key. "
                "Verify the exact sender domain in the same Resend team as this key, or change APEX_SMTP_FROM "
                "to an authorized sender domain."
            )
        else:
            detail = f"SMTP rejected the message (code {exc.smtp_code}). Check the sender and provider delivery rules."
        raise SMTPDeliveryError(detail) from exc
    except smtplib.SMTPConnectError as exc:
        logger.exception("SMTP connection was rejected during %s for host=%s port=%s", stage, settings.host, settings.port)
        raise SMTPDeliveryError(
            f"SMTP connection was rejected during {stage}. Check the host, port, and TLS mode."
        ) from exc
    except smtplib.SMTPResponseException as exc:
        logger.exception("SMTP response error during %s (code=%s) for host=%s port=%s", stage, exc.smtp_code, settings.host, settings.port)
        raise SMTPDeliveryError(
            f"SMTP provider returned code {exc.smtp_code} during {stage}. Check its SMTP dashboard and settings."
        ) from exc
    except smtplib.SMTPException as exc:
        logger.exception("SMTP protocol failure during %s for host=%s port=%s", stage, settings.host, settings.port)
        raise SMTPDeliveryError(
            f"SMTP protocol failure during {stage} ({type(exc).__name__}). Check provider settings."
        ) from exc
    except OSError as exc:
        logger.exception("SMTP connection/TLS failed during %s for host=%s port=%s", stage, settings.host, settings.port)
        raise SMTPDeliveryError(
            f"Could not connect or negotiate TLS during {stage}. Check host, port, TLS mode, and firewall/network access."
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected SMTP failure during %s for host=%s port=%s", stage, settings.host, settings.port)
        raise SMTPDeliveryError(
            f"Unexpected SMTP failure during {stage} ({type(exc).__name__}). See the server console for details."
        ) from exc


def send_verification_code(recipient: str, role: str, code: str) -> None:
    """Send a six-digit account setup or password reset code."""
    message = EmailMessage()
    message["Subject"] = "Apex Agro Spares account verification"
    message["From"] = _value("APEX_SMTP_FROM")
    message["To"] = recipient
    message.set_content(
        f"Your {role} account verification code is {code}.\n\n"
        "This code expires in 10 minutes. If you did not request it, ignore this email."
    )
    _send_message(message)


def send_test_email() -> str:
    """Send a real diagnostic message to APEX_SMTP_TEST_TO or the configured sender."""
    settings = get_smtp_settings()
    recipient = _value("APEX_SMTP_TEST_TO") or settings.sender
    message = EmailMessage()
    message["Subject"] = "Apex Agro Spares SMTP test"
    message["From"] = settings.sender
    message["To"] = recipient
    message.set_content(
        "SMTP test succeeded. This confirms Apex Agro Spares can authenticate and deliver email."
    )
    _send_message(message)
    return recipient
