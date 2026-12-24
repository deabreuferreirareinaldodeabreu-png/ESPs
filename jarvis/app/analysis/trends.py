"""Detect rising terms on the watchfloor."""

from __future__ import annotations

from collections import Counter

from app.textutil import tokens


def detect_trends(items: list[dict], limit: int = 12) -> list[dict]:
    by_desk: dict[str, list[dict]] = {}
    for item in items:
        by_desk.setdefault(item.get("desk") or "technology", []).append(item)

    trends: list[dict] = []
    for desk, rows in by_desk.items():
        counts: Counter[str] = Counter()
        examples: dict[str, str] = {}
        for row in rows:
            seen = tokens(row.get("title") or "")
            for term in seen:
                if term.isdigit() or len(term) < 4:
                    continue
                counts[term] += 1
                examples.setdefault(term, row.get("title") or "")
        for term, count in counts.most_common(8):
            if count < 2:
                continue
            trends.append(
                {
                    "term": term,
                    "score": float(count),
                    "desk": desk,
                    "example": examples.get(term, ""),
                }
            )
    trends.sort(key=lambda row: (-row["score"], row["term"]))
    # Keep the board readable: strongest signals, with desk diversity.
    chosen: list[dict] = []
    used: set[str] = set()
    for row in trends:
        key = row["term"]
        if key in used:
            continue
        used.add(key)
        chosen.append(row)
        if len(chosen) >= limit:
            break
    return chosen
