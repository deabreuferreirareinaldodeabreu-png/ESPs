"""Background watchfloor collection."""

from __future__ import annotations

import asyncio
import time

from app import db
from app.analysis.trends import detect_trends
from app.collectors.runner import collect_watchfloor
from app.config import MONITOR_INTERVAL_SEC

_refresh_lock = asyncio.Lock()
_last_refresh = 0.0


async def refresh_watchfloor(force: bool = False) -> dict:
    global _last_refresh
    async with _refresh_lock:
        age = time.time() - _last_refresh
        if not force and _last_refresh and age < 45:
            return {"skipped": True, "age_sec": int(age)}
        db.add_event(None, "monitor", "Watchfloor refresh started.")
        documents, notes = await collect_watchfloor()
        inserted = db.upsert_feed([doc.as_dict() for doc in documents])
        trends = detect_trends(db.list_feed(limit=240), limit=12)
        db.replace_trends(trends)
        _last_refresh = time.time()
        db.add_event(None, "monitor", f"Watchfloor stored {inserted} new items; {len(trends)} trend signals.")
        return {
            "skipped": False,
            "collected": len(documents),
            "inserted": inserted,
            "trends": len(trends),
            "notes": notes,
        }


async def monitor_loop() -> None:
    while True:
        try:
            await refresh_watchfloor(force=True)
        except Exception as exc:
            db.add_event(None, "monitor", f"Watchfloor refresh failed: {type(exc).__name__}")
        await asyncio.sleep(MONITOR_INTERVAL_SEC)
