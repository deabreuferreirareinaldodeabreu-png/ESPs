"""SQLite persistence for missions, reports, feeds, and source health."""

from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any

from app.config import DATA_DIR, DB_PATH
from app.textutil import now_iso

_LOCK = threading.Lock()
_CONN: sqlite3.Connection | None = None


def connect() -> sqlite3.Connection:
    global _CONN
    if _CONN is None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _CONN = sqlite3.connect(DB_PATH, check_same_thread=False)
        _CONN.row_factory = sqlite3.Row
        _CONN.execute("PRAGMA journal_mode=WAL")
        _CONN.execute("PRAGMA foreign_keys=ON")
    return _CONN


def init_db() -> None:
    conn = connect()
    with _LOCK:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS missions (
                id TEXT PRIMARY KEY,
                query TEXT NOT NULL,
                domain TEXT NOT NULL,
                depth TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                finished_at TEXT,
                error TEXT,
                summary TEXT
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mission_id TEXT,
                ts TEXT NOT NULL,
                stage TEXT NOT NULL,
                message TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT NOT NULL,
                mission_id TEXT NOT NULL,
                title TEXT,
                url TEXT,
                source TEXT,
                publisher TEXT,
                snippet TEXT,
                published_at TEXT,
                desk TEXT,
                collector TEXT,
                PRIMARY KEY (mission_id, id)
            );
            CREATE TABLE IF NOT EXISTS findings (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                claim TEXT,
                status TEXT,
                confidence REAL,
                publishers_json TEXT,
                evidence_json TEXT,
                notes TEXT
            );
            CREATE TABLE IF NOT EXISTS reports (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                body_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                confidence REAL
            );
            CREATE TABLE IF NOT EXISTS feed_items (
                id TEXT PRIMARY KEY,
                title TEXT,
                url TEXT,
                source TEXT,
                publisher TEXT,
                snippet TEXT,
                published_at TEXT,
                collected_at TEXT,
                desk TEXT
            );
            CREATE TABLE IF NOT EXISTS source_health (
                source TEXT PRIMARY KEY,
                ok INTEGER NOT NULL,
                last_checked TEXT NOT NULL,
                last_ok TEXT,
                latency_ms INTEGER,
                detail TEXT
            );
            CREATE TABLE IF NOT EXISTS trends (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                captured_at TEXT NOT NULL,
                term TEXT NOT NULL,
                score REAL NOT NULL,
                desk TEXT NOT NULL,
                example TEXT
            );
            CREATE TABLE IF NOT EXISTS preferences (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_feed_desk ON feed_items(desk, collected_at);
            CREATE INDEX IF NOT EXISTS idx_events_mission ON events(mission_id, id);
            """
        )
        conn.commit()


def _execute(sql: str, params: tuple = ()) -> None:
    conn = connect()
    with _LOCK:
        conn.execute(sql, params)
        conn.commit()


def _query(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    conn = connect()
    with _LOCK:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def record_health(source: str, ok: bool, latency_ms: int, detail: str) -> None:
    ts = now_iso()
    _execute(
        """
        INSERT INTO source_health (source, ok, last_checked, last_ok, latency_ms, detail)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(source) DO UPDATE SET
            ok=excluded.ok,
            last_checked=excluded.last_checked,
            last_ok=CASE WHEN excluded.ok=1 THEN excluded.last_checked ELSE source_health.last_ok END,
            latency_ms=excluded.latency_ms,
            detail=excluded.detail
        """,
        (source, 1 if ok else 0, ts, ts if ok else None, latency_ms, detail[:180]),
    )


def add_event(mission_id: str | None, stage: str, message: str) -> None:
    _execute(
        "INSERT INTO events (mission_id, ts, stage, message) VALUES (?, ?, ?, ?)",
        (mission_id, now_iso(), stage, message[:400]),
    )


def create_mission(mission_id: str, query: str, domain: str, depth: str) -> None:
    _execute(
        """
        INSERT INTO missions (id, query, domain, depth, status, created_at)
        VALUES (?, ?, ?, ?, 'queued', ?)
        """,
        (mission_id, query, domain, depth, now_iso()),
    )


def set_mission_status(mission_id: str, status: str, error: str | None = None, summary: str | None = None) -> None:
    finished = now_iso() if status in {"complete", "failed"} else None
    _execute(
        """
        UPDATE missions
        SET status=?, error=?, summary=COALESCE(?, summary), finished_at=COALESCE(?, finished_at)
        WHERE id=?
        """,
        (status, error, summary, finished, mission_id),
    )


def save_documents(mission_id: str, documents: list[dict]) -> None:
    conn = connect()
    with _LOCK:
        conn.executemany(
            """
            INSERT OR REPLACE INTO documents
            (id, mission_id, title, url, source, publisher, snippet, published_at, desk, collector)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    doc["id"], mission_id, doc["title"], doc["url"], doc["source"],
                    doc["publisher"], doc["snippet"], doc.get("published_at"),
                    doc.get("desk"), doc.get("collector"),
                )
                for doc in documents
            ],
        )
        conn.commit()


def save_findings(mission_id: str, findings: list[dict]) -> None:
    conn = connect()
    with _LOCK:
        conn.execute("DELETE FROM findings WHERE mission_id=?", (mission_id,))
        conn.executemany(
            """
            INSERT INTO findings
            (id, mission_id, claim, status, confidence, publishers_json, evidence_json, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    f"{mission_id}:{item['id']}:{index}", mission_id, item["claim"], item["status"], item["confidence"],
                    json.dumps(item["publishers"]), json.dumps(item["evidence"]), item.get("notes", ""),
                )
                for index, item in enumerate(findings)
            ],
        )
        conn.commit()


def save_report(report_id: str, mission_id: str, title: str, body: dict, confidence: float) -> None:
    _execute(
        """
        INSERT OR REPLACE INTO reports (id, mission_id, title, body_json, created_at, confidence)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (report_id, mission_id, title, json.dumps(body), now_iso(), confidence),
    )


def upsert_feed(items: list[dict]) -> int:
    if not items:
        return 0
    conn = connect()
    inserted = 0
    with _LOCK:
        for item in items:
            cur = conn.execute(
                """
                INSERT INTO feed_items
                (id, title, url, source, publisher, snippet, published_at, collected_at, desk)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    snippet=excluded.snippet,
                    publisher=excluded.publisher,
                    collected_at=excluded.collected_at
                """,
                (
                    item["id"], item["title"], item["url"], item["source"], item["publisher"],
                    item["snippet"], item.get("published_at"), now_iso(), item.get("desk", "technology"),
                ),
            )
            inserted += cur.rowcount
        # Keep the watchfloor bounded.
        conn.execute(
            """
            DELETE FROM feed_items WHERE id NOT IN (
                SELECT id FROM feed_items ORDER BY collected_at DESC LIMIT 800
            )
            """
        )
        conn.commit()
    return inserted


def replace_trends(rows: list[dict]) -> None:
    conn = connect()
    captured = now_iso()
    with _LOCK:
        conn.execute("DELETE FROM trends")
        conn.executemany(
            "INSERT INTO trends (captured_at, term, score, desk, example) VALUES (?, ?, ?, ?, ?)",
            [(captured, row["term"], row["score"], row["desk"], row.get("example", "")) for row in rows],
        )
        conn.commit()


def list_missions(limit: int = 40) -> list[dict]:
    return _query("SELECT * FROM missions ORDER BY created_at DESC LIMIT ?", (limit,))


def get_mission(mission_id: str) -> dict | None:
    rows = _query("SELECT * FROM missions WHERE id=?", (mission_id,))
    return rows[0] if rows else None


def mission_events(mission_id: str) -> list[dict]:
    return _query("SELECT ts, stage, message FROM events WHERE mission_id=? ORDER BY id", (mission_id,))


def mission_documents(mission_id: str) -> list[dict]:
    return _query("SELECT * FROM documents WHERE mission_id=? ORDER BY published_at DESC", (mission_id,))


def mission_findings(mission_id: str) -> list[dict]:
    rows = _query("SELECT * FROM findings WHERE mission_id=? ORDER BY confidence DESC", (mission_id,))
    for row in rows:
        row["publishers"] = json.loads(row.pop("publishers_json") or "[]")
        row["evidence"] = json.loads(row.pop("evidence_json") or "[]")
    return rows


def list_reports(limit: int = 40) -> list[dict]:
    return _query(
        "SELECT id, mission_id, title, created_at, confidence FROM reports ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )


def get_report(report_id: str) -> dict | None:
    rows = _query("SELECT * FROM reports WHERE id=? OR mission_id=?", (report_id, report_id))
    if not rows:
        return None
    row = rows[0]
    row["body"] = json.loads(row.pop("body_json"))
    return row


def list_feed(desk: str | None = None, limit: int = 40) -> list[dict]:
    if desk and desk != "all":
        return _query(
            "SELECT * FROM feed_items WHERE desk=? ORDER BY collected_at DESC, published_at DESC LIMIT ?",
            (desk, limit),
        )
    return _query(
        "SELECT * FROM feed_items ORDER BY collected_at DESC, published_at DESC LIMIT ?",
        (limit,),
    )


def mixed_feed(limit: int = 8) -> list[dict]:
    rows: list[dict] = []
    per_desk = max(2, limit // 3)
    for desk in ("technology", "science", "aerospace"):
        rows.extend(list_feed(desk, per_desk))
    rows.sort(key=lambda item: item.get("collected_at") or "", reverse=True)
    return rows[:limit]


def list_health() -> list[dict]:
    return _query("SELECT * FROM source_health ORDER BY source")


def list_trends() -> list[dict]:
    return _query("SELECT term, score, desk, example, captured_at FROM trends ORDER BY score DESC")


def get_preferences() -> dict:
    rows = _query("SELECT value_json FROM preferences WHERE key='operator'")
    if not rows:
        return {}
    return json.loads(rows[0]["value_json"])


def save_preferences(value: dict) -> None:
    _execute(
        """
        INSERT INTO preferences (key, value_json) VALUES ('operator', ?)
        ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json
        """,
        (json.dumps(value),),
    )


def update_preferences(fields: dict) -> dict:
    """Merge fields into the stored preference document under the database lock."""
    conn = connect()
    with _LOCK:
        row = conn.execute("SELECT value_json FROM preferences WHERE key='operator'").fetchone()
        current = json.loads(row["value_json"]) if row else {}
        current.update(fields)
        conn.execute(
            """
            INSERT INTO preferences (key, value_json) VALUES ('operator', ?)
            ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json
            """,
            (json.dumps(current),),
        )
        conn.commit()
    return current


def overview_counts() -> dict:
    missions = _query("SELECT COUNT(*) AS n FROM missions")[0]["n"]
    reports = _query("SELECT COUNT(*) AS n FROM reports")[0]["n"]
    feed = _query("SELECT COUNT(*) AS n FROM feed_items")[0]["n"]
    sources = _query("SELECT COUNT(*) AS n FROM source_health WHERE ok=1")[0]["n"]
    sources_total = _query("SELECT COUNT(*) AS n FROM source_health")[0]["n"]
    running = _query("SELECT COUNT(*) AS n FROM missions WHERE status IN ('queued','running')")[0]["n"]
    corroborated = _query("SELECT COUNT(*) AS n FROM findings WHERE status='corroborated'")[0]["n"]
    return {
        "missions": missions,
        "reports": reports,
        "feed_items": feed,
        "sources_online": sources,
        "sources_seen": sources_total,
        "missions_active": running,
        "corroborated_findings": corroborated,
    }
