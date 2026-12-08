"""Disk-backed cache for stock searches and dealer lists."""

from collections.abc import Callable
from typing import Any

from diskcache import Cache

from app.config import CACHE_DIR


class AppCache:
    """Tagged cache with explicit invalidation for stock and dealers."""

    def __init__(self) -> None:
        self._cache = Cache(directory=str(CACHE_DIR))

    @staticmethod
    def _normalize(query: str) -> str:
        return " ".join(query.casefold().split())

    def get_suggestions(self, query: str) -> list[dict[str, Any]] | None:
        return self._cache.get(f"suggest:{self._normalize(query)}", default=None)

    def set_suggestions(self, query: str, value: list[dict[str, Any]]) -> None:
        self._cache.set(f"suggest:{self._normalize(query)}", value, expire=300, tag="stock")

    def get_image_search(self, content_sha256: str) -> list[dict[str, Any]] | None:
        return self._cache.get(f"image-search:{content_sha256}", default=None)

    def set_image_search(self, content_sha256: str, value: list[dict[str, Any]]) -> None:
        self._cache.set(f"image-search:{content_sha256}", value, expire=300, tag="stock")

    def _get_or_load(self, key: str, loader: Callable[[], Any], tag: str) -> Any:
        value = self._cache.get(key, default=None)
        if value is None:
            value = loader()
            self._cache.set(key, value, tag=tag)
        return value

    def get_stock_list(self, loader: Callable[[], list[dict[str, Any]]]) -> list[dict[str, Any]]:
        return self._get_or_load("stock:list", loader, "stock")

    def get_stock_page(
        self, page: int, page_size: int, query: str, loader: Callable[[], dict[str, Any]]
    ) -> dict[str, Any]:
        normalized = self._normalize(query)
        return self._get_or_load(
            f"stock:page:{page}:{page_size}:{normalized}", loader, "stock"
        )

    def get_dealer_list(self, loader: Callable[[], list[dict[str, Any]]]) -> list[dict[str, Any]]:
        return self._get_or_load("dealers:list", loader, "dealers")

    def invalidate_stock_cache(self) -> None:
        self._cache.evict(tag="stock")

    def invalidate_dealer_cache(self) -> None:
        self._cache.evict(tag="dealers")

    def close(self) -> None:
        self._cache.close()


app_cache = AppCache()
