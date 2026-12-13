"""Warehouse layout endpoints."""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from app import queries
from app.database import get_db
from app.dependencies import require_admin, require_user
from app.schemas import WarehouseZoneCreate, WarehouseZoneResponse, WarehouseZoneUpdate


router = APIRouter(prefix="/api/warehouse", tags=["warehouse"])


@router.get("/zones", response_model=list[WarehouseZoneResponse], dependencies=[Depends(require_user)])
def list_zones():
    with get_db() as connection:
        rows = connection.execute(queries.LIST_WAREHOUSE_ZONES).fetchall()
    return [dict(row) for row in rows]


@router.post("/zones", response_model=WarehouseZoneResponse, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_admin)])
def create_zone(payload: WarehouseZoneCreate):
    values = (
        payload.zone_code, payload.label, payload.region, payload.x_pct, payload.y_pct,
        payload.w_pct, payload.h_pct, payload.color,
    )
    try:
        with get_db() as connection:
            cursor = connection.execute(queries.INSERT_WAREHOUSE_ZONE, values)
            row = connection.execute(queries.GET_WAREHOUSE_ZONE_BY_ID, (cursor.lastrowid,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="A zone with this code already exists") from exc
    return dict(row)


@router.put("/zones/{zone_id}", response_model=WarehouseZoneResponse,
            dependencies=[Depends(require_admin)])
def update_zone(zone_id: int, payload: WarehouseZoneUpdate):
    values = (
        payload.zone_code, payload.label, payload.region, payload.x_pct, payload.y_pct,
        payload.w_pct, payload.h_pct, payload.color, zone_id,
    )
    try:
        with get_db() as connection:
            cursor = connection.execute(queries.UPDATE_WAREHOUSE_ZONE, values)
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Warehouse zone not found")
            row = connection.execute(queries.GET_WAREHOUSE_ZONE_BY_ID, (zone_id,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="A zone with this code already exists") from exc
    return dict(row)


@router.delete("/zones/{zone_id}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[Depends(require_admin)])
def delete_zone(zone_id: int):
    with get_db() as connection:
        cursor = connection.execute(queries.DELETE_WAREHOUSE_ZONE, (zone_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Warehouse zone not found")
