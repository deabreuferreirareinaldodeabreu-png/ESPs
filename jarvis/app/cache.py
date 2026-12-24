"""In-memory TTL cache that can return the last good payload when a refresh fails."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

_STORE: dict[str, dict[str, Any]] = {}


async def cached(key: str, ttl: int, loader: Callable[[], Awaitable[Any]]) -> dict:
    now = time.time()
    hit = _STORE.get(key)
    if hit and now - hit["stored_at"] < ttl:
        return {"data": hit["data"], "stale": False, "cached": True, "stored_at": hit["stored_at"]}
    try:
        data = await loader()
    except Exception:
        if hit:
            return {
                "data": hit["data"],
                "stale": True,
                "cached": True,
                "stored_at": hit["stored_at"],
                "error": "Refresh failed. Showing the last successful retrieval.",
            }
        raise
    _STORE[key] = {"data": data, "stored_at": now}
    return {"data": data, "stale": False, "cached": False, "stored_at": now}


def peek(key: str) -> Any | None:
    hit = _STORE.get(key)
    return None if hit is None else hit["data"]
