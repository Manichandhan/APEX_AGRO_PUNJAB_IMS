# Email verification and SMTP setup

The app loads a project-root `.env` file automatically on both Linux and Windows. Copy `.env.example` to `.env`, then replace the example email and password values. Existing process environment variables take precedence over `.env`. Surrounding whitespace and accidental quote characters are removed from SMTP settings.

For Gmail, enable 2-Step Verification and create an App Password. Use the App Password rather than your usual Google password. Keep `.env` private; it is listed in `.gitignore`. If an App Password was shared or committed, revoke it and create a replacement.

Example `.env` values:

```dotenv
APEX_SMTP_HOST=smtp.gmail.com
APEX_SMTP_PORT=587
APEX_SMTP_FROM=your-address@gmail.com
APEX_SMTP_USERNAME=your-address@gmail.com
APEX_SMTP_PASSWORD=your-new-gmail-app-password
APEX_SMTP_SSL=false
APEX_SMTP_TEST_TO=your-address@gmail.com
```

Port 587 uses SMTP with EHLO, STARTTLS, EHLO, then login. Port 465 uses implicit TLS. Set `APEX_SMTP_SSL=true` only when the provider expects implicit TLS (normally port 465). The server logs safe SMTP status (host, port, TLS mode, configured state) at startup, never the password.

## Resend SMTP

This FastAPI app already uses generic SMTP, so the Django `settings.py` and `get_connection()` snippet does not apply. Copy `.env.example` to `.env`, then set:

```dotenv
APEX_SMTP_HOST=smtp.resend.com
APEX_SMTP_PORT=587
APEX_SMTP_FROM=verified-sender@your-domain.com
APEX_SMTP_USERNAME=resend
APEX_SMTP_PASSWORD=your-resend-api-key
APEX_SMTP_SSL=false
APEX_SMTP_TEST_TO=your-email@example.com
```

For port 587, the app performs STARTTLS, equivalent to Django's `use_tls=True`. Resend uses `resend` as the SMTP username and an API key as the SMTP password. Use a sender address on a domain verified in Resend for OTPs to other people. Keep the API key only in `.env`.

## Test delivery

Run from the project root after creating `.env`:

```sh
python3 run.py --test-smtp
```

On Windows Command Prompt:

```bat
venv\Scripts\python.exe run.py --test-smtp
```

This sends a real diagnostic email to `APEX_SMTP_TEST_TO`, or to `APEX_SMTP_FROM` if that optional setting is omitted. The console shows actionable authentication, connection, or TLS errors and a traceback without printing the password. If the test succeeds, restart the app normally (`python3 run.py` on Linux or `venv\Scripts\python.exe run.py` on Windows) and retry OTP verification.
