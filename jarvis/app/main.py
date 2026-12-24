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
from app.alerts import DEFAULTS, evaluate
from app.analysis.companies import clean_company_name, watchlist
from app.cache import cached
from app.config import STATIC_DIR
from app import grok, hazards, weather
from app.monitor import monitor_loop, refresh_watchfloor

_tasks: set[asyncio.Task] = set()
_last_mission_at = 0.0


class MissionRequest(BaseModel):
    query: str = Field(min_length=1, max_length=240)
    domain: str = "general"
    depth: str = "standard"


class AskRequest(BaseModel):
    question: str = Field(default="Daily briefing", min_length=3, max_length=400)
    latitude: float | None = None
    longitude: float | None = None
    place: str | None = None


class LocationRequest(BaseModel):
    place: str = Field(min_length=1, max_length=120)
    latitude: float
    longitude: float


class PreferenceRequest(BaseModel):
    rain_hours: float = Field(default=6, ge=1, le=48)
    rain_probability: float = Field(default=60, ge=0, le=100)
    temp_change_c: float = Field(default=6, ge=1, le=25)
    quake_magnitude: float = Field(default=5.5, ge=2.5, le=9)
    notify_rain: bool = True
    notify_weather: bool = True
    notify_temperature: bool = True
    notify_quakes: bool = True
    notify_world: bool = True
    notify_technology: bool = True
    browser_notifications: bool = False
    place: str | None = None
    latitude: float | None = None
    longitude: float | None = None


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


def _coords(lat: float, lon: float) -> tuple[float, float]:
    if not weather.valid_coords(lat, lon):
        raise HTTPException(400, "Latitude or longitude is outside the valid range.")
    return lat, lon


@app.get("/api/geocode")
async def geocode(q: str) -> dict:
    query = " ".join(q.split())
    if len(query) < 2 or len(query) > 80 or "://" in query:
        raise HTTPException(400, "Enter a city or place name.")
    try:
        results = await weather.geocode(query)
    except Exception as exc:
        raise HTTPException(502, f"Geocoding failed: {type(exc).__name__}") from exc
    return {"query": query, "source": "Open-Meteo Geocoding", "results": results}


@app.get("/api/weather")
async def weather_for(lat: float, lon: float, place: str | None = None) -> dict:
    lat, lon = _coords(lat, lon)
    key = f"weather:{lat:.3f}:{lon:.3f}"
    try:
        packed = await cached(key, 600, lambda: weather.forecast(lat, lon))
    except Exception as exc:
        raise HTTPException(502, f"Weather retrieval failed: {type(exc).__name__}") from exc
    data = dict(packed["data"])
    data["place"] = place
    return {**packed, "data": data}


@app.get("/api/air")
async def air_for(lat: float, lon: float) -> dict:
    lat, lon = _coords(lat, lon)
    key = f"air:{lat:.3f}:{lon:.3f}"
    try:
        return await cached(key, 900, lambda: weather.air_quality(lat, lon))
    except Exception as exc:
        raise HTTPException(502, f"Air quality retrieval failed: {type(exc).__name__}") from exc


@app.get("/api/weather/cities")
async def city_weather() -> dict:
    try:
        return await cached("weather:cities", 900, weather.reference_cities)
    except Exception as exc:
        raise HTTPException(502, f"City weather retrieval failed: {type(exc).__name__}") from exc


@app.get("/api/hazards")
async def hazard_board() -> dict:
    try:
        quakes = await cached("hazards:quakes", 300, hazards.earthquakes)
        events = await cached("hazards:eonet", 600, hazards.natural_events)
    except Exception as exc:
        raise HTTPException(502, f"Hazard retrieval failed: {type(exc).__name__}") from exc
    return {"earthquakes": quakes, "events": events}


@app.get("/api/radar")
async def radar() -> dict:
    try:
        return await cached("radar", 300, hazards.radar_frames)
    except Exception as exc:
        raise HTTPException(502, f"Radar retrieval failed: {type(exc).__name__}") from exc


@app.get("/api/satellite")
async def satellite() -> dict:
    try:
        return await cached("satellite", 6 * 3600, hazards.satellite_layer)
    except Exception as exc:
        raise HTTPException(502, f"Satellite lookup failed: {type(exc).__name__}") from exc


@app.get("/api/preferences")
async def read_preferences() -> dict:
    return {"preferences": {**DEFAULTS, **db.get_preferences()}}


@app.post("/api/preferences")
async def write_preferences(payload: PreferenceRequest) -> dict:
    value = payload.model_dump()
    if value.get("latitude") is not None and value.get("longitude") is not None:
        _coords(value["latitude"], value["longitude"])
    # Keep a previously saved place when the operator only changes thresholds.
    stored = db.get_preferences()
    if value.get("latitude") is None and stored.get("latitude") is not None:
        value["place"] = stored.get("place")
        value["latitude"] = stored.get("latitude")
        value["longitude"] = stored.get("longitude")
    db.save_preferences(value)
    return {"preferences": {**DEFAULTS, **value}}


@app.post("/api/location")
async def save_location(payload: LocationRequest) -> dict:
    _coords(payload.latitude, payload.longitude)
    stored = {**DEFAULTS, **db.get_preferences()}
    stored["place"] = payload.place[:120]
    stored["latitude"] = payload.latitude
    stored["longitude"] = payload.longitude
    db.save_preferences(stored)
    return {"preferences": stored}


@app.get("/api/alerts")
async def alerts(lat: float | None = None, lon: float | None = None) -> dict:
    prefs = {**DEFAULTS, **db.get_preferences()}
    weather_data = None
    quakes = None
    errors = []
    if lat is not None and lon is not None:
        lat, lon = _coords(lat, lon)
        try:
            packed = await cached(f"weather:{lat:.3f}:{lon:.3f}", 600, lambda: weather.forecast(lat, lon))
            weather_data = packed["data"]
        except Exception as exc:
            errors.append(f"Weather unavailable for alerts: {type(exc).__name__}")
    try:
        quakes = (await cached("hazards:quakes", 300, hazards.earthquakes))["data"]
    except Exception as exc:
        errors.append(f"Earthquake feed unavailable: {type(exc).__name__}")
    items = evaluate(prefs, weather_data, quakes, db.list_feed(limit=40))
    return {
        "alerts": items,
        "preferences": prefs,
        "errors": errors,
        "generated_at": __import__("app.textutil", fromlist=["now_iso"]).now_iso(),
    }


@app.get("/api/engine")
async def engine_status() -> dict:
    return {"engine": "Grok", "configured": grok.configured(), "model": grok.model_name()}


async def _fact_pack(lat: float | None, lon: float | None, place: str | None) -> dict:
    facts: dict = {}
    if lat is not None and lon is not None and weather.valid_coords(lat, lon):
        try:
            packed = await cached(f"weather:{lat:.3f}:{lon:.3f}", 600, lambda: weather.forecast(lat, lon))
            weather_data = packed["data"]
            facts["weather"] = {
                "place": place,
                "current": weather_data.get("current"),
                "next_rain": weather_data.get("next_rain"),
                "official_alerts": weather_data.get("official_alerts"),
                "model_signals": weather_data.get("model_signals"),
                "history": weather_data.get("history"),
                "source": weather_data.get("source"),
                "retrieved_at": weather_data.get("retrieved_at"),
                "limitations": weather_data.get("limitations"),
                "stale": packed.get("stale"),
            }
        except Exception as exc:
            facts["weather_error"] = type(exc).__name__
    facts["feed"] = db.mixed_feed(8)
    facts["reports"] = db.list_reports(3)
    try:
        quakes = (await cached("hazards:quakes", 300, hazards.earthquakes))["data"]
        events = (await cached("hazards:eonet", 600, hazards.natural_events))["data"]
        facts["hazards"] = {
            "earthquakes": {
                "source": quakes.get("source"),
                "retrieved_at": quakes.get("retrieved_at"),
                "count": quakes.get("count"),
                "items": (quakes.get("items") or [])[:8],
            },
            "events": {
                "source": events.get("source"),
                "retrieved_at": events.get("retrieved_at"),
                "count": events.get("count"),
                "items": (events.get("items") or [])[:8],
            },
        }
    except Exception as exc:
        facts["hazards_error"] = type(exc).__name__
    return facts


@app.post("/api/briefing")
async def briefing(payload: AskRequest) -> dict:
    facts = await _fact_pack(payload.latitude, payload.longitude, payload.place)
    result = await grok.complete(
        "Write a concise daily intelligence briefing. Cover local weather and next rainfall if present, "
        "official alerts, earthquakes, open natural events, and the supplied headlines. "
        "State source limitations. Do not add facts that are not in the JSON.",
        facts,
    )
    result["facts_retrieved_at"] = facts.get("weather", {}).get("retrieved_at")
    return result


@app.post("/api/ask")
async def ask(payload: AskRequest) -> dict:
    question = " ".join(payload.question.split())
    if "://" in question:
        raise HTTPException(400, "Ask a question in words, without a URL.")
    facts = await _fact_pack(payload.latitude, payload.longitude, payload.place)
    result = await grok.complete(
        "Answer this operator question using only the facts. Question: " + question,
        facts,
    )
    return result
