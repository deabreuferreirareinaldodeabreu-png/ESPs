"""Evaluate operator thresholds against live retrievals."""

from __future__ import annotations

from app.textutil import now_iso, stable_id

DEFAULTS = {
    "rain_hours": 6,
    "rain_probability": 60,
    "temp_change_c": 6,
    "quake_magnitude": 5.5,
    "notify_rain": True,
    "notify_weather": True,
    "notify_temperature": True,
    "notify_quakes": True,
    "notify_world": True,
    "notify_technology": True,
    "browser_notifications": False,
}


def evaluate(prefs: dict, weather: dict | None, quakes: dict | None, feed: list[dict]) -> list[dict]:
    alerts: list[dict] = []
    prefs = {**DEFAULTS, **(prefs or {})}

    if weather and prefs.get("notify_rain"):
        rain = weather.get("next_rain") or {}
        hours = rain.get("hours_until")
        probability = rain.get("probability_percent")
        if rain.get("occurring_now"):
            alerts.append(_alert("rain", "Precipitation is indicated now", "Open-Meteo current precipitation is at least 0.1 mm.", key="rain-now"))
        elif rain.get("expected") and hours is not None and hours <= float(prefs["rain_hours"]):
            if probability is None or probability >= float(prefs["rain_probability"]):
                alerts.append(
                    _alert(
                        "rain",
                        f"Rainfall expected at {rain.get('time_local')}",
                        f"Forecast precipitation {rain.get('precipitation_mm')} mm"
                        + (f", probability {probability}%." if probability is not None else "."),
                        key=f"rain-{rain.get('time_local')}",
                    )
                )

    if weather and prefs.get("notify_weather"):
        official = ((weather.get("official_alerts") or {}).get("items")) or []
        for item in official[:6]:
            alerts.append(
                _alert(
                    "weather",
                    item.get("event") or "Official weather alert",
                    item.get("headline") or item.get("area") or "NWS alert",
                    source="NWS",
                    key=f"nws-{item.get('url') or ''}-{item.get('event')}-{item.get('onset')}-{item.get('area')}",
                )
            )
        for signal in weather.get("model_signals") or []:
            alerts.append(_alert("weather", signal.get("label") or "Model weather signal", "Model signal, not an official warning.", source="Open-Meteo", key=f"model-{signal.get('kind')}"))

    if weather and prefs.get("notify_temperature"):
        delta = ((weather.get("history") or {}).get("max_temp_delta_c"))
        threshold = float(prefs["temp_change_c"])
        if isinstance(delta, (int, float)) and abs(delta) >= threshold:
            alerts.append(
                _alert(
                    "temperature",
                    f"Forecast high differs from last year by {delta}°C",
                    "Compared with the Open-Meteo archive for the same calendar date one year earlier.",
                    source="Open-Meteo",
                    key="temperature-year",
                )
            )

    if quakes and prefs.get("notify_quakes"):
        minimum = float(prefs["quake_magnitude"])
        for item in quakes.get("items") or []:
            if (item.get("magnitude") or 0) >= minimum:
                alerts.append(
                    _alert(
                        "earthquake",
                        f"M{item.get('magnitude')} {item.get('place')}",
                        "USGS earthquake feed.",
                        source="USGS",
                        key=f"quake-{item.get('id')}",
                    )
                )
                if len([alert for alert in alerts if alert["kind"] == "earthquake"]) >= 5:
                    break

    if prefs.get("notify_world") or prefs.get("notify_technology"):
        for item in feed[:30]:
            title = item.get("title") or ""
            desk = item.get("desk")
            if prefs.get("notify_technology") and desk == "technology" and _major(title):
                alerts.append(_alert("technology", title, item.get("publisher") or "Watchfloor", source=item.get("source"), key=f"tech-{item.get('id') or title}"))
            elif prefs.get("notify_world") and desk in {"science", "aerospace"} and _major(title):
                alerts.append(_alert("world", title, item.get("publisher") or "Watchfloor", source=item.get("source"), key=f"world-{item.get('id') or title}"))
            if len([alert for alert in alerts if alert["kind"] in {"technology", "world"}]) >= 4:
                break
    return alerts


def _major(title: str) -> bool:
    lowered = title.lower()
    keys = ("announce", "launch", "earthquake", "outbreak", "recall", "ban", "record", "warning", "breakthrough")
    return any(key in lowered for key in keys)


def _alert(kind: str, title: str, detail: str, source: str = "JARVIS", key: str | None = None) -> dict:
    return {
        "id": stable_id(kind, key or title),
        "kind": kind,
        "title": title,
        "detail": detail,
        "source": source,
        "created_at": now_iso(),
    }
