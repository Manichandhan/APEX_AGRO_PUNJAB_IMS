"""FastAPI application, lifecycle, CORS, and uploaded file serving."""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.cache import app_cache
from app.config import STATIC_DIR, UPLOADS_DIR
from app.database import init_db
from app.routes import auth, dealers, stock, warehouse
from app.services.image_search_service import backfill_existing_images
from app.services.mail_service import log_smtp_status


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    backfill_existing_images()
    log_smtp_status()
    try:
        yield
    finally:
        app_cache.close()


app = FastAPI(title="Apex Agro Spares API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
app.include_router(stock.router)
app.include_router(dealers.router)
app.include_router(warehouse.router)
app.include_router(auth.router)
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="frontend")
