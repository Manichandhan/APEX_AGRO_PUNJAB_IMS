"""Launch the local API, or run a real SMTP delivery diagnostic."""

import argparse

import uvicorn


def main() -> int:
    parser = argparse.ArgumentParser(description="Apex Agro Spares server")
    parser.add_argument(
        "--test-smtp",
        action="store_true",
        help="send a diagnostic email to APEX_SMTP_TEST_TO or APEX_SMTP_FROM, then exit",
    )
    args = parser.parse_args()
    if args.test_smtp:
        # Import config first so the CLI loads the project-root .env as well.
        from app import config as _config  # noqa: F401
        from app.services.mail_service import (
            SMTPConfigurationError,
            SMTPDeliveryError,
            send_test_email,
            smtp_status,
        )

        status = smtp_status()
        if not status["configured"]:
            print(f"SMTP test failed: {status['message']}")
            return 1
        print(
            f"SMTP config: host={status['host']} port={status['port']} "
            f"mode={status['mode']} authenticated={status['authenticated']}"
        )
        try:
            recipient = send_test_email()
        except (SMTPConfigurationError, SMTPDeliveryError) as exc:
            print(f"SMTP test failed: {exc}")
            return 1
        print(f"SMTP test succeeded. Diagnostic email sent to {recipient}.")
        return 0

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
