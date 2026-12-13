"""Excel template generation and row-by-row stock bulk operations."""

import json
from io import BytesIO
from typing import Any, BinaryIO

from openpyxl import Workbook, load_workbook

from app import queries
from app.services import pricing_service


TEMPLATE_HEADERS = (
    "part_name",
    "part_no",
    "stock_quantity",
    "with_gst_price",
    "without_gst_price",
    "location_name",
)


def generate_template() -> bytes:
    """Return an in-memory .xlsx template for stock imports."""
    workbook = Workbook()
    workbook.active.title = "Stock"
    workbook.active.append(TEMPLATE_HEADERS)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def _open_sheet(file_obj: BinaryIO, required_headers: set[str]):
    workbook = load_workbook(file_obj, read_only=True, data_only=True)
    sheet = workbook.active
    if sheet is None:
        workbook.close()
        raise ValueError("Workbook does not contain a worksheet")
    first_row = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    headers = [str(value).strip().casefold() if value is not None else "" for value in first_row]
    populated_headers = [header for header in headers if header]
    if len(populated_headers) != len(set(populated_headers)):
        workbook.close()
        raise ValueError("Workbook contains duplicate column headers")
    missing = required_headers.difference(headers)
    if missing:
        workbook.close()
        raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")
    return workbook, sheet, {name: index for index, name in enumerate(headers) if name}


def _blank(row: tuple[Any, ...]) -> bool:
    return not any(value is not None and str(value).strip() for value in row)


def bulk_upsert(file_obj: BinaryIO, connection) -> dict[str, Any]:
    """Upsert valid import rows on part_no and report row-level errors."""
    required = {"part_name", "part_no", "stock_quantity", "location_name"}
    workbook, sheet, columns = _open_sheet(file_obj, required)
    errors: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    success_count = 0
    processed = 0
    try:
        for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if _blank(row):
                continue
            processed += 1
            try:
                part_name = str(row[columns["part_name"]] or "").strip()
                part_no = str(row[columns["part_no"]] or "").strip()
                quantity_value = row[columns["stock_quantity"]]
                location_value = row[columns["location_name"]]
                # Keep accepting older workbooks with one `price` column.
                with_gst_value = row[columns["with_gst_price"]] if "with_gst_price" in columns else row[columns["price"]] if "price" in columns else 0
                without_gst_value = row[columns["without_gst_price"]] if "without_gst_price" in columns else with_gst_value
                with_gst_price = float(with_gst_value or 0)
                without_gst_price = float(without_gst_value or 0)
                if with_gst_price < 0 or without_gst_price < 0:
                    raise ValueError("prices must be non-negative numbers")
                if not part_name or not part_no:
                    raise ValueError("part_name and part_no are required")
                if quantity_value is None or isinstance(quantity_value, bool):
                    raise ValueError("stock_quantity must be a non-negative integer")
                quantity = float(quantity_value)
                if not quantity.is_integer() or quantity < 0:
                    raise ValueError("stock_quantity must be a non-negative integer")
                location_name = str(location_value).strip() if location_value is not None else None
                gst_percent = pricing_service.calculate_gst_percent(with_gst_price, without_gst_price)
                connection.execute(
                    queries.UPSERT_STOCK_BY_PART_NO,
                    (part_name, part_no, int(quantity), with_gst_price, with_gst_price,
                     without_gst_price, gst_percent, location_name),
                )
                success_count += 1
                results.append({"row": row_number, "part_no": part_no, "status": "success"})
            except Exception as exc:
                error = {"row": row_number, "error": str(exc)}
                errors.append(error)
                results.append({**error, "status": "error"})
    finally:
        workbook.close()
    return {
        "processed": processed,
        "success_count": success_count,
        "error_count": len(errors),
        "errors": errors,
        "results": results,
    }


def bulk_delete(file_obj: BinaryIO, connection) -> dict[str, Any]:
    """Delete stock rows listed by part_no and return image paths for cleanup."""
    workbook, sheet, columns = _open_sheet(file_obj, {"part_no"})
    errors: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    deleted_items: list[dict[str, Any]] = []
    processed = 0
    try:
        for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if _blank(row):
                continue
            processed += 1
            try:
                part_no = str(row[columns["part_no"]] or "").strip()
                if not part_no:
                    raise ValueError("part_no is required")
                existing = connection.execute(queries.GET_STOCK_BY_PART_NO, (part_no,)).fetchone()
                if existing is None:
                    raise ValueError("part_no was not found")
                connection.execute(queries.DELETE_STOCK_BY_PART_NO, (part_no,))
                deleted_items.append({
                    "part_no": part_no,
                    "part_images": json.loads(existing["part_images"] or "[]"),
                    "location_images": json.loads(existing["location_images"] or "[]"),
                })
                results.append({"row": row_number, "part_no": part_no, "status": "success"})
            except Exception as exc:
                error = {"row": row_number, "error": str(exc)}
                errors.append(error)
                results.append({**error, "status": "error"})
    finally:
        workbook.close()
    return {
        "processed": processed,
        "success_count": len(deleted_items),
        "error_count": len(errors),
        "errors": errors,
        "results": results,
        "deleted_items": deleted_items,
    }
