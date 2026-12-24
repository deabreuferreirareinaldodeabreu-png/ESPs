"""JARVIS Intelligence HTTP application."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import db
from app.agent import MissionError, new_mission_id, run_mission, validate_mission
from app.analysis.companies import clean_company_name, watchlist
from app.config import STATIC_DIR
from app.monitor import monitor_loop, refresh_watchfloor

_tasks: set[asyncio.Task] = set()
_last_mission_at = 0.0


class MissionRequest(BaseModel):
    query: str = Field(min_length=1, max_length=240)
    domain: str = "general"
    depth: str = "standard"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    task = asyncio.create_task(monitor_loop())
    _tasks.add(task)
    yield
    task.cancel()


app = FastAPI(title="JARVIS Intelligence", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/overview")
async def overview() -> dict:
    return {
        "counts": db.overview_counts(),
        "health": db.list_health(),
        "trends": db.list_trends()[:8],
        "feed": db.mixed_feed(8),
        "missions": db.list_missions(8),
        "reports": db.list_reports(6),
    }


@app.get("/api/feed")
async def feed(desk: str = "all") -> dict:
    if desk not in {"all", "technology", "science", "aerospace"}:
        raise HTTPException(400, "Unknown desk")
    return {"items": db.list_feed(None if desk == "all" else desk, 50)}


@app.get("/api/sources")
async def sources() -> dict:
    return {"sources": db.list_health()}


@app.get("/api/trends")
async def trends() -> dict:
    return {"trends": db.list_trends()}


@app.get("/api/companies")
async def companies() -> dict:
    return {"companies": watchlist()}


@app.post("/api/companies/dossier")
async def company_dossier(payload: MissionRequest) -> dict:
    name = clean_company_name(payload.query)
    if not name:
        raise HTTPException(400, "Enter a company name.")
    return await start_mission(MissionRequest(query=f"{name} artificial intelligence", domain="ai", depth=payload.depth or "standard"))


@app.get("/api/missions")
async def missions() -> dict:
    return {"missions": db.list_missions(40)}


@app.post("/api/missions")
async def start_mission(payload: MissionRequest) -> dict:
    global _last_mission_at
    import time

    try:
        query, domain, depth = validate_mission(payload.query, payload.domain, payload.depth)
    except MissionError as exc:
        raise HTTPException(400, str(exc)) from exc
    if db.overview_counts()["missions_active"]:
        raise HTTPException(409, "A mission is already running. Wait for it to finish.")
    if time.time() - _last_mission_at < 4:
        raise HTTPException(429, "Collection cooldown is active.")
    mission_id = new_mission_id()
    db.create_mission(mission_id, query, domain, depth)
    db.add_event(mission_id, "queue", "Mission accepted.")
    _last_mission_at = time.time()
    task = asyncio.create_task(run_mission(mission_id, query, domain, depth))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"id": mission_id, "status": "queued"}


@app.get("/api/missions/{mission_id}")
async def mission_detail(mission_id: str) -> dict:
    mission = db.get_mission(mission_id)
    if not mission:
        raise HTTPException(404, "Mission not found")
    return {
        "mission": mission,
        "events": db.mission_events(mission_id),
        "documents": db.mission_documents(mission_id),
        "findings": db.mission_findings(mission_id),
        "report": db.get_report(mission_id),
    }


@app.get("/api/reports")
async def reports() -> dict:
    return {"reports": db.list_reports(40)}


@app.get("/api/reports/{report_id}")
async def report_detail(report_id: str) -> dict:
    report = db.get_report(report_id)
    if not report:
        raise HTTPException(404, "Report not found")
    return report


@app.post("/api/monitor/refresh")
async def monitor_refresh() -> dict:
    return await refresh_watchfloor(force=False)


@app.get("/api/events")
async def recent_events() -> dict:
    rows = db._query(
        "SELECT ts, stage, message, mission_id FROM events ORDER BY id DESC LIMIT 30"
    )
    return {"events": rows}
