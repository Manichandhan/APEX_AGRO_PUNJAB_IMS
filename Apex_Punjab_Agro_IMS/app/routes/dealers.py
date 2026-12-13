"""Dealer CRUD and atomic dealer stock orders."""

from collections import defaultdict
import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from app import queries
from app.cache import app_cache
from app.database import get_db
from app.dependencies import require_admin, require_user
from app.schemas import DealerCreate, DealerResponse, DealerUpdate, OrderCreate


router = APIRouter(prefix="/api", tags=["dealers", "orders"])


@router.post("/dealers", response_model=DealerResponse, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_user)])
def create_dealer(payload: DealerCreate):
    with get_db() as connection:
        cursor = connection.execute(queries.INSERT_DEALER, (payload.name, payload.ph_no, payload.address))
        row = connection.execute(queries.GET_DEALER_BY_ID, (cursor.lastrowid,)).fetchone()
    app_cache.invalidate_dealer_cache()
    return dict(row)


@router.get("/dealers", response_model=list[DealerResponse], dependencies=[Depends(require_user)])
def list_dealers():
    def load() -> list[dict]:
        with get_db() as connection:
            return [dict(row) for row in connection.execute(queries.LIST_DEALERS).fetchall()]

    return app_cache.get_dealer_list(load)


@router.put("/dealers/{dealer_s_no}", response_model=DealerResponse,
            dependencies=[Depends(require_admin)])
def update_dealer(dealer_s_no: int, payload: DealerUpdate):
    with get_db() as connection:
        cursor = connection.execute(
            queries.UPDATE_DEALER,
            (payload.name, payload.ph_no, payload.address, dealer_s_no),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Dealer not found")
        row = connection.execute(queries.GET_DEALER_BY_ID, (dealer_s_no,)).fetchone()
    app_cache.invalidate_dealer_cache()
    return dict(row)


@router.delete("/dealers/{dealer_s_no}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[Depends(require_admin)])
def delete_dealer(dealer_s_no: int):
    try:
        with get_db() as connection:
            cursor = connection.execute(queries.DELETE_DEALER, (dealer_s_no,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Dealer not found")
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="This dealer has order records and cannot be deleted. Update the dealer instead.",
        ) from exc
    app_cache.invalidate_dealer_cache()


@router.post("/orders", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_user)])
def create_order(payload: OrderCreate):
    quantities: dict[int, int] = defaultdict(int)
    for item in payload.items:
        quantities[item.stock_s_no] += item.quantity

    with get_db() as connection:
        dealer = connection.execute(queries.GET_DEALER_BY_ID, (payload.dealer_s_no,)).fetchone()
        if dealer is None:
            raise HTTPException(status_code=404, detail="Dealer not found")

        stock_rows = {}
        for stock_s_no, requested in quantities.items():
            stock = connection.execute(queries.GET_ORDER_STOCK, (stock_s_no,)).fetchone()
            if stock is None:
                raise HTTPException(status_code=400, detail=f"Stock item {stock_s_no} was not found")
            if stock["stock_quantity"] < requested:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock for item {stock_s_no}: available {stock['stock_quantity']}, requested {requested}",
                )
            stock_rows[stock_s_no] = connection.execute(
                queries.GET_STOCK_BY_ID, (stock_s_no,)
            ).fetchone()

        cursor = connection.execute(queries.INSERT_ORDER, (payload.dealer_s_no, payload.gst_percent))
        order_id = cursor.lastrowid
        for item in payload.items:
            connection.execute(queries.INSERT_ORDER_ITEM, (order_id, item.stock_s_no, item.quantity, item.unit_price))
        for stock_s_no, requested in quantities.items():
            updated = connection.execute(
                queries.DEDUCT_STOCK, (requested, stock_s_no, requested)
            )
            if updated.rowcount != 1:
                raise HTTPException(status_code=400, detail=f"Insufficient stock for item {stock_s_no}")

        order_items = [
            {
                "stock_s_no": item.stock_s_no,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "part_name": stock_rows[item.stock_s_no]["part_name"],
                "part_no": stock_rows[item.stock_s_no]["part_no"],
                "location_name": stock_rows[item.stock_s_no]["location_name"],
            }
            for item in payload.items
        ]
        order_row = connection.execute(queries.GET_ORDER_BY_ID, (order_id,)).fetchone()

    app_cache.invalidate_stock_cache()
    return {
        "order_id": order_row["order_id"],
        "order_date": order_row["order_date"],
        "status": order_row["status"],
        "gst_percent": order_row["gst_percent"],
        "dealer": dict(dealer),
        "items": order_items,
    }


@router.post("/orders/{order_id}/complete", dependencies=[Depends(require_user)])
def complete_order(order_id: int):
    with get_db() as connection:
        order = connection.execute(queries.GET_ORDER_STATUS, (order_id,)).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order["status"] != "QUEUED":
            raise HTTPException(status_code=409, detail="Only queued orders can be completed")
        connection.execute(queries.COMPLETE_QUEUED_ORDER, (order_id,))
        updated = connection.execute(queries.GET_ORDER_STATUS, (order_id,)).fetchone()
    return {"order_id": updated["order_id"], "status": updated["status"]}


@router.post("/orders/{order_id}/cancel", dependencies=[Depends(require_user)])
def cancel_order(order_id: int):
    with get_db() as connection:
        order = connection.execute(queries.GET_ORDER_STATUS, (order_id,)).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order["status"] != "QUEUED":
            raise HTTPException(status_code=409, detail="Only queued orders can be cancelled")
        items = connection.execute(queries.GET_ORDER_ITEMS_FOR_CANCEL, (order_id,)).fetchall()
        for item in items:
            connection.execute(queries.RESTORE_STOCK, (item["quantity"], item["stock_s_no"]))
        connection.execute(queries.CANCEL_QUEUED_ORDER, (order_id,))
    app_cache.invalidate_stock_cache()
    return {"order_id": order_id, "status": "CANCELLED"}


@router.get("/orders", dependencies=[Depends(require_user)])
def list_orders():
    with get_db() as connection:
        rows = connection.execute(queries.LIST_ORDERS).fetchall()
        result = []
        for row in rows:
            order = dict(row)
            order["dealer"] = {
                "s_no": order.pop("dealer_s_no"),
                "name": order.pop("dealer_name"),
                "ph_no": order.pop("dealer_ph_no"),
                "address": order.pop("dealer_address"),
            }
            order_items = connection.execute(queries.LIST_ORDER_ITEMS, (order["order_id"],)).fetchall()
            order["items"] = []
            for item in order_items:
                item_data = dict(item)
                try:
                    item_data["part_images"] = json.loads(item_data["part_images"] or "[]")
                except (TypeError, ValueError):
                    item_data["part_images"] = []
                order["items"].append(item_data)
            result.append(order)
    return result


@router.delete("/orders/history", dependencies=[Depends(require_admin)])
def clear_order_history():
    with get_db() as connection:
        count = connection.execute(queries.COUNT_ORDER_HISTORY).fetchone()["total"]
        connection.execute(queries.DELETE_ORDER_HISTORY_ITEMS)
        connection.execute(queries.DELETE_ORDER_HISTORY)
    return {"deleted_orders": count}
