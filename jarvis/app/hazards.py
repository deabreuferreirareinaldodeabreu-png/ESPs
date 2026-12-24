"""Earthquakes, natural events, radar frames, and satellite imagery dates."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.http import FetchError, fetch
from app.textutil import now_iso


async def earthquakes(min_magnitude: float = 2.5) -> dict:
    feed = "4.5_day" if min_magnitude >= 4.5 else "2.5_day"
    url = f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/{feed}.geojson"
    response = await fetch(url, source="USGS Earthquakes", accept="application/json")
    payload = response.json()
    items = []
    for feature in payload.get("features") or []:
        props = feature.get("properties") or {}
        coords = (feature.get("geometry") or {}).get("coordinates") or [None, None, None]
        mag = props.get("mag")
        if mag is None or mag < min_magnitude:
            continue
        items.append(
            {
                "id": feature.get("id"),
                "magnitude": mag,
                "place": props.get("place"),
                "time_ms": props.get("time"),
                "longitude": coords[0],
                "latitude": coords[1],
                "depth_km": coords[2],
                "url": props.get("url"),
                "tsunami": props.get("tsunami"),
                "source": "USGS",
            }
        )
    items.sort(key=lambda item: item.get("time_ms") or 0, reverse=True)
    generated = (payload.get("metadata") or {}).get("generated")
    return {
        "source": "USGS Earthquake Hazards Program",
        "feed": feed,
        "retrieved_at": now_iso(),
        "generated_ms": generated,
        "count": len(items),
        "items": items[:80],
    }


def _point(coords) -> tuple[float | None, float | None]:
    """Return a representative lon/lat from an EONET point or polygon."""
    points: list[tuple[float, float]] = []

    def walk(node) -> None:
        if not isinstance(node, list) or not node:
            return
        if len(node) >= 2 and isinstance(node[0], (int, float)) and isinstance(node[1], (int, float)):
            points.append((float(node[0]), float(node[1])))
            return
        for child in node:
            walk(child)

    walk(coords)
    if not points:
        return None, None
    lons = [point[0] for point in points]
    if max(lons) - min(lons) > 180:
        lons = [lon + 360 if lon < 0 else lon for lon in lons]
    lon = sum(lons) / len(lons)
    if lon > 180:
        lon -= 360
    lat = sum(point[1] for point in points) / len(points)
    return lon, lat


async def natural_events() -> dict:
    url = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=40"
    response = await fetch(url, source="NASA EONET", accept="application/json")
    items = []
    for event in response.json().get("events") or []:
        categories = [item.get("title") for item in event.get("categories") or [] if item.get("title")]
        geometry = (event.get("geometry") or [{}])[-1]
        lon, lat = _point(geometry.get("coordinates"))
        items.append(
            {
                "id": event.get("id"),
                "title": event.get("title"),
                "categories": categories,
                "latitude": lat,
                "longitude": lon,
                "date": geometry.get("date"),
                "sources": [src.get("url") for src in event.get("sources") or [] if src.get("url")],
                "link": event.get("link"),
            }
        )
    return {
        "source": "NASA EONET",
        "retrieved_at": now_iso(),
        "count": len(items),
        "items": items,
        "note": "Open natural events published by NASA EONET. Positions are the latest geometry supplied by that service.",
    }


async def radar_frames() -> dict:
    response = await fetch(
        "https://api.rainviewer.com/public/weather-maps.json",
        source="RainViewer",
        accept="application/json",
    )
    payload = response.json()
    past = (payload.get("radar") or {}).get("past") or []
    latest = past[-1] if past else None
    return {
        "source": "RainViewer",
        "retrieved_at": now_iso(),
        "generated": payload.get("generated"),
        "host": payload.get("host"),
        "latest": latest,
        "frames": past[-6:],
        "tile_template": None
        if not latest
        else f"{payload.get('host')}{latest.get('path')}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
        "note": "Radar tiles are RainViewer composites. Coverage is incomplete over oceans and some regions.",
    }


async def satellite_layer() -> dict:
    layers = (
        "VIIRS_NOAA20_CorrectedReflectance_TrueColor",
        "MODIS_Terra_CorrectedReflectance_TrueColor",
    )
    chosen = None
    chosen_layer = None
    for layer in layers:
        for offset in range(0, 16):
            day = (datetime.now(timezone.utc).date() - timedelta(days=offset)).isoformat()
            url = (
                "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
                f"{layer}/default/{day}/GoogleMapsCompatible_Level9/2/1/1.jpg"
            )
            try:
                response = await fetch(url, source="NASA GIBS", accept="image/jpeg")
            except FetchError:
                continue
            # GIBS can return HTTP 200 with a black placeholder before imagery is published.
            if len(response.content) < 4000:
                continue
            chosen = day
            chosen_layer = layer
            break
        if chosen:
            break
    if not chosen or not chosen_layer:
        return {
            "available": False,
            "source": "NASA GIBS",
            "detail": "No recent true-color tile with visible imagery was returned for the probed dates.",
        }
    return {
        "available": True,
        "source": "NASA GIBS",
        "layer": chosen_layer,
        "date": chosen,
        "retrieved_at": now_iso(),
        "tile_template": (
            "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
            f"{chosen_layer}/default/{chosen}/GoogleMapsCompatible_Level9/{{z}}/{{y}}/{{x}}.jpg"
        ),
        "note": "Imagery date is the latest day for which GIBS returned a non-empty tile. It is not a live camera feed.",
    }
