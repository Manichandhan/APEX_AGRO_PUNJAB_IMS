"""Cross-platform application paths, environment config, and storage directories."""

import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"


def _clean_env_value(value: str) -> str:
    """Trim whitespace and one accidental pair of surrounding quotes."""
    cleaned = value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _load_dotenv(path: Path = ENV_FILE) -> None:
    """Load simple KEY=VALUE dotenv entries without overriding shell variables."""
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for line in lines:
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        if entry.startswith("export "):
            entry = entry[7:].lstrip()
        key, separator, raw_value = entry.partition("=")
        key = key.strip()
        if not separator or not key or not key.replace("_", "").isalnum():
            continue
        value = raw_value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()
        os.environ.setdefault(key, value)


_load_dotenv()
for _name in (
    "APEX_SMTP_HOST",
    "APEX_SMTP_FROM",
    "APEX_SMTP_USERNAME",
    "APEX_SMTP_PASSWORD",
    "APEX_SMTP_PORT",
    "APEX_SMTP_SSL",
    "APEX_SMTP_TEST_TO",
):
    if _name in os.environ:
        os.environ[_name] = _clean_env_value(os.environ[_name])

STATIC_DIR = BASE_DIR / "app" / "static"
# APEX_DATA_DIR can point at a persistent mounted disk (for example Render's
# /var/data). Vercel only has ephemeral writable storage, so retain /tmp there.
RUNTIME_DIR = Path(
    os.getenv("APEX_DATA_DIR")
    or ("/tmp/apex-agro" if os.getenv("VERCEL") else str(BASE_DIR))
)
DATA_DIR = RUNTIME_DIR / "data"
CACHE_DIR = DATA_DIR / "cache_dir"
UPLOADS_DIR = RUNTIME_DIR / "uploads"
PARTS_UPLOAD_DIR = UPLOADS_DIR / "parts"
LOCATIONS_UPLOAD_DIR = UPLOADS_DIR / "locations"
DB_PATH = DATA_DIR / "apex_agro_spares.sqlite3"

for directory in (DATA_DIR, CACHE_DIR, PARTS_UPLOAD_DIR, LOCATIONS_UPLOAD_DIR):
    directory.mkdir(parents=True, exist_ok=True)
