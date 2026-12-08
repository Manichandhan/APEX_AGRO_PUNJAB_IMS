"""Perceptual hashing and similarity matching for stock images."""

import json
from collections.abc import Mapping, Sequence
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any

import imagehash
from PIL import Image, UnidentifiedImageError

from app import queries
from app.config import BASE_DIR, UPLOADS_DIR
from app.database import get_db


def compute_image_hashes(image_source: Path | BytesIO) -> tuple[str, str]:
    """Compute 64-bit perceptual and difference hashes for an image."""
    try:
        with Image.open(image_source) as source:
            image = source.convert("RGB")
            return str(imagehash.phash(image)), str(imagehash.dhash(image))
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid or unreadable image") from exc


def _part_images(value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return []
    else:
        decoded = value
    if not isinstance(decoded, Sequence) or isinstance(decoded, (str, bytes, bytearray)):
        return []
    return [path for path in decoded if isinstance(path, str)]


def compute_stored_image_hashes(relative_url: str) -> tuple[str, str]:
    """Compute hashes for a known uploaded part-image URL."""
    path = _stored_image_path(relative_url)
    if path is None:
        raise ValueError("Image path is not a stored part image")
    return compute_image_hashes(path)


def find_matching_parts(
    uploaded_bytes: bytes,
    stored_rows: list[Mapping[str, Any]],
    max_distance: int = 18,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Find closest stored image hashes and return each stock part once."""
    if limit <= 0:
        return []
    query_phash_text, query_dhash_text = compute_image_hashes(BytesIO(uploaded_bytes))
    query_phash = imagehash.hex_to_hash(query_phash_text)
    query_dhash = imagehash.hex_to_hash(query_dhash_text)
    maximum_combined_distance = max(0, max_distance) * 2
    best_by_stock: dict[int, tuple[int, dict[str, Any]]] = {}

    for row in stored_rows:
        try:
            stock_s_no = int(row["stock_s_no"])
            distance = (
                imagehash.hex_to_hash(str(row["phash"])) - query_phash
            ) + (
                imagehash.hex_to_hash(str(row["dhash"])) - query_dhash
            )
        except (KeyError, TypeError, ValueError):
            continue
        if distance > maximum_combined_distance:
            continue

        similarity = round(max(0.0, (1 - distance / 128) * 100), 1)
        result = {
            "s_no": row["s_no"],
            "part_name": row["part_name"],
            "part_no": row["part_no"],
            "stock_quantity": row["stock_quantity"],
            "location_name": row["location_name"],
            "part_images": _part_images(row["part_images"]),
            "matched_image": row["image_path"],
            "similarity_percent": similarity,
        }
        previous = best_by_stock.get(stock_s_no)
        if previous is None or distance < previous[0]:
            best_by_stock[stock_s_no] = (distance, result)

    matches = [entry[1] for entry in best_by_stock.values()]
    matches.sort(key=lambda item: (-item["similarity_percent"], item["part_name"].casefold(), item["part_no"]))
    return matches[:limit]


def _stored_image_path(relative_url: str) -> Path | None:
    relative = PurePosixPath(relative_url)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    if len(relative.parts) < 3 or relative.parts[:2] != ("uploads", "parts"):
        return None
    candidate = BASE_DIR.joinpath(*relative.parts)
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(UPLOADS_DIR.resolve())
    except (OSError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def backfill_existing_images() -> int:
    """Hash unindexed images already listed on stock records."""
    added = 0
    with get_db() as connection:
        stock_rows = connection.execute(queries.GET_STOCK_IMAGES).fetchall()
        indexed_paths = {
            (row["stock_s_no"], row["image_path"])
            for row in connection.execute(queries.LIST_STOCK_IMAGE_HASH_PATHS).fetchall()
        }
        for stock in stock_rows:
            stock_s_no = stock["s_no"]
            for relative_url in _part_images(stock["part_images"]):
                key = (stock_s_no, relative_url)
                if key in indexed_paths:
                    continue
                path = _stored_image_path(relative_url)
                if path is None:
                    continue
                try:
                    phash, dhash = compute_image_hashes(path)
                except ValueError:
                    continue
                cursor = connection.execute(
                    queries.INSERT_STOCK_IMAGE_HASH,
                    (stock_s_no, relative_url, phash, dhash),
                )
                added += cursor.rowcount
                indexed_paths.add(key)
    return added
