"""Safe image persistence using generated names and constrained paths."""

from pathlib import Path, PurePosixPath
from typing import Literal
from uuid import uuid4

from fastapi import UploadFile

from app.config import BASE_DIR, LOCATIONS_UPLOAD_DIR, PARTS_UPLOAD_DIR, UPLOADS_DIR


ImageKind = Literal["parts", "locations"]
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
_IMAGE_DIRECTORIES: dict[ImageKind, Path] = {
    "parts": PARTS_UPLOAD_DIR,
    "locations": LOCATIONS_UPLOAD_DIR,
}


def save_image(upload: UploadFile, kind: ImageKind) -> str:
    """Save an uploaded image and return its POSIX-style relative URL."""
    extension = Path(upload.filename or "").suffix.casefold()
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Image must use .jpg, .jpeg, .png, or .webp")

    directory = _IMAGE_DIRECTORIES[kind]
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{uuid4().hex}{extension}"
    try:
        with destination.open("xb") as output:
            while chunk := upload.file.read(1024 * 1024):
                output.write(chunk)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination.relative_to(BASE_DIR).as_posix()


def delete_image(relative_url: str) -> bool:
    """Delete a stored upload only when the resolved path stays under uploads."""
    relative = PurePosixPath(relative_url)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        return False
    candidate = BASE_DIR.joinpath(*relative.parts)
    try:
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(UPLOADS_DIR.resolve())
    except (OSError, ValueError):
        return False
    if not resolved.is_file():
        return False
    resolved.unlink(missing_ok=True)
    return True


def delete_images(relative_urls: list[str]) -> int:
    """Delete listed images and return the number of files removed."""
    return sum(delete_image(path) for path in relative_urls)
