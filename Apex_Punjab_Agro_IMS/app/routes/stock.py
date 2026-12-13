"""Stock CRUD, image uploads, bulk Excel operations, and suggestions."""

import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse

from app import queries
from app.cache import app_cache
from app.database import get_db
from app.dependencies import require_admin, require_user
from app.schemas import StockCreate, StockResponse, StockUpdate
from app.services import excel_service, file_service, image_search_service


router = APIRouter(prefix="/api/stock", tags=["stock"])
admin_only = [Depends(require_admin)]


def _stock_dict(row) -> dict:
    return dict(row)


@router.get("", dependencies=[Depends(require_user)])
def list_stock(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=36, ge=1, le=100),
    q: str = "",
):
    normalized = " ".join(q.casefold().split())

    def load_page() -> dict:
        pattern = f"%{normalized}%"
        offset = (page - 1) * page_size
        with get_db() as connection:
            total = connection.execute(
                queries.COUNT_STOCK_SEARCH, (normalized, pattern, pattern)
            ).fetchone()["total"]
            rows = connection.execute(
                queries.SEARCH_STOCK_PAGE,
                (normalized, pattern, pattern, page_size, offset),
            ).fetchall()
        items = [StockResponse.model_validate(dict(row)).model_dump() for row in rows]
        return {
            "items": items,
            "page": page,
            "page_size": page_size,
            "total_items": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        }

    return app_cache.get_stock_page(page, page_size, normalized, load_page)


@router.get("/excel-template", dependencies=admin_only)
def download_excel_template():
    content = excel_service.generate_template()
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="stock-template.xlsx"'},
    )


@router.post("/bulk-upload", dependencies=admin_only)
def bulk_upload(file: UploadFile = File(...)):
    if not file.filename or not file.filename.casefold().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Upload an .xlsx workbook")
    try:
        with get_db() as connection:
            result = excel_service.bulk_upsert(file.file, connection)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Unable to process workbook: {exc}") from exc
    app_cache.invalidate_stock_cache()
    return result


@router.post("/bulk-delete", dependencies=admin_only)
def bulk_delete(file: UploadFile = File(...)):
    if not file.filename or not file.filename.casefold().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Upload an .xlsx workbook")
    try:
        with get_db() as connection:
            result = excel_service.bulk_delete(file.file, connection)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Unable to process workbook: {exc}") from exc
    for item in result["deleted_items"]:
        file_service.delete_images(item["part_images"] + item["location_images"])
    app_cache.invalidate_stock_cache()
    result.pop("deleted_items", None)
    return result


@router.get("/suggest", dependencies=[Depends(require_user)])
def suggest_stock(q: str = ""):
    normalized = " ".join(q.casefold().split())
    if not normalized:
        return []
    cached = app_cache.get_suggestions(normalized)
    if cached is not None:
        return cached
    pattern = f"%{normalized}%"
    with get_db() as connection:
        rows = connection.execute(queries.SUGGEST_STOCK, (pattern, pattern, 10)).fetchall()
    matches = []
    for row in rows:
        item = _stock_dict(row)
        try:
            images = json.loads(item["part_images"] or "[]")
        except (TypeError, json.JSONDecodeError):
            images = []
        item["part_images"] = images
        try:
            item["location_images"] = json.loads(item["location_images"] or "[]")
        except (TypeError, json.JSONDecodeError):
            item["location_images"] = []
        item["part_image"] = images[0] if images else None
        matches.append(item)
    app_cache.set_suggestions(normalized, matches)
    return matches


@router.get("/{s_no}", response_model=StockResponse, dependencies=[Depends(require_user)])
def get_stock_item(s_no: int):
    with get_db() as connection:
        row = connection.execute(queries.GET_STOCK_BY_ID, (s_no,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Stock item not found")
    return dict(row)


@router.post("/search-by-image", dependencies=[Depends(require_user)])
def search_stock_by_image(file: UploadFile = File(...)):
    extension = Path(file.filename or "").suffix.casefold()
    if extension not in file_service.ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Upload a .jpg, .jpeg, .png, or .webp image")
    uploaded_bytes = file.file.read()
    if not uploaded_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty")
    content_sha256 = sha256(uploaded_bytes).hexdigest()
    cached = app_cache.get_image_search(content_sha256)
    if cached is not None:
        return cached
    try:
        with get_db() as connection:
            stored_rows = connection.execute(queries.FETCH_STOCK_IMAGE_HASHES).fetchall()
        matches = image_search_service.find_matching_parts(uploaded_bytes, stored_rows)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    app_cache.set_image_search(content_sha256, matches)
    return matches


@router.post("", response_model=StockResponse, status_code=status.HTTP_201_CREATED, dependencies=admin_only)
def create_stock_item(payload: StockCreate):
    try:
        with get_db() as connection:
            cursor = connection.execute(
                queries.INSERT_STOCK,
                (
                    payload.part_name,
                    payload.part_no,
                    payload.stock_quantity,
                    payload.with_gst_price,
                    payload.with_gst_price,
                    payload.without_gst_price,
                    ((payload.with_gst_price - payload.without_gst_price) / payload.without_gst_price * 100 if payload.without_gst_price else 0),
                    json.dumps(payload.part_images),
                    payload.location_name,
                    json.dumps(payload.location_images),
                ),
            )
            row = connection.execute(queries.GET_STOCK_BY_ID, (cursor.lastrowid,)).fetchone()
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="part_no already exists") from exc
        raise
    app_cache.invalidate_stock_cache()
    return _stock_dict(row)


@router.post("/{s_no}/images", dependencies=admin_only)
def upload_stock_images(
    s_no: int,
    part_images: list[UploadFile] | None = File(default=None),
    location_images: list[UploadFile] | None = File(default=None),
):
    part_images = part_images or []
    location_images = location_images or []
    if not part_images and not location_images:
        raise HTTPException(status_code=400, detail="Provide part_images or location_images")
    saved: list[str] = []
    try:
        with get_db() as connection:
            row = connection.execute(queries.GET_STOCK_BY_ID, (s_no,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Stock item not found")
            current_part = json.loads(row["part_images"] or "[]")
            current_location = json.loads(row["location_images"] or "[]")
            for upload in part_images:
                path = file_service.save_image(upload, "parts")
                saved.append(path)
                current_part.append(path)
                phash, dhash = image_search_service.compute_stored_image_hashes(path)
                connection.execute(
                    queries.INSERT_STOCK_IMAGE_HASH,
                    (s_no, path, phash, dhash),
                )
            for upload in location_images:
                path = file_service.save_image(upload, "locations")
                saved.append(path)
                current_location.append(path)
            connection.execute(
                queries.UPDATE_STOCK_IMAGES,
                (json.dumps(current_part), json.dumps(current_location), s_no),
            )
    except ValueError as exc:
        file_service.delete_images(saved)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except BaseException:
        file_service.delete_images(saved)
        raise
    app_cache.invalidate_stock_cache()
    return {"s_no": s_no, "part_images": current_part, "location_images": current_location}


@router.put("/{s_no}", response_model=StockResponse, dependencies=admin_only)
def update_stock_item(s_no: int, payload: StockUpdate):
    try:
        with get_db() as connection:
            cursor = connection.execute(
                queries.UPDATE_STOCK,
                (payload.part_name, payload.part_no, payload.location_name, payload.stock_quantity, payload.with_gst_price, payload.with_gst_price, payload.without_gst_price, ((payload.with_gst_price - payload.without_gst_price) / payload.without_gst_price * 100 if payload.without_gst_price else 0), s_no),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Stock item not found")
            row = connection.execute(queries.GET_STOCK_BY_ID, (s_no,)).fetchone()
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="part_no already exists") from exc
        raise
    app_cache.invalidate_stock_cache()
    return _stock_dict(row)


@router.delete("/{s_no}", status_code=status.HTTP_204_NO_CONTENT, dependencies=admin_only)
def delete_stock_item(s_no: int):
    try:
        with get_db() as connection:
            row = connection.execute(queries.GET_STOCK_BY_ID, (s_no,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Stock item not found")
            connection.execute(queries.DELETE_IMAGE_HASHES_BY_STOCK_ID, (s_no,))
            connection.execute(queries.DELETE_STOCK_BY_ID, (s_no,))
    except Exception as exc:
        if "FOREIGN KEY constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="Stock item is referenced by an order") from exc
        raise
    paths = json.loads(row["part_images"] or "[]") + json.loads(row["location_images"] or "[]")
    file_service.delete_images(paths)
    app_cache.invalidate_stock_cache()
