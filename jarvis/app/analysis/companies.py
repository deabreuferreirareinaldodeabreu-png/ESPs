"""Company watchlist helpers."""

from __future__ import annotations

import re

from app.config import AI_COMPANIES


def watchlist() -> list[dict]:
    return [{"name": name, "desk": "ai"} for name in AI_COMPANIES]


def clean_company_name(raw: str) -> str | None:
    name = re.sub(r"\s+", " ", (raw or "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .,&'\-]{1,58}", name):
        return None
    return name
