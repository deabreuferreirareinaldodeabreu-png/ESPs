"""Meteorological intelligence from Open-Meteo, with official alerts where available."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from app.http import FetchError, fetch
from app.textutil import now_iso

RAIN_MM = 0.1
WMO = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}
THUNDER = {95, 96, 99}
SNOW = {71, 73, 75, 77, 85, 86}
HEAVY_RAIN = {65, 67, 82}


def valid_coords(lat: float, lon: float) -> bool:
    return -90 <= lat <= 90 and -180 <= lon <= 180


def describe(code: int | None) -> str:
    if code is None:
        return "Condition code unavailable"
    return WMO.get(int(code), f"WMO weather code {int(code)}")


def _series(block: dict, key: str) -> list:
    values = block.get(key)
    return values if isinstance(values, list) else []


def next_rainfall(hourly: dict, timezone_name: str) -> dict:
    times = _series(hourly, "time")
    precip = _series(hourly, "precipitation")
    probs = _series(hourly, "precipitation_probability")
    now = datetime.now(timezone.utc)
    for index, stamp in enumerate(times):
        try:
            when = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if when.tzinfo is None:
            # Open-Meteo returns local wall time for the requested timezone.
            # Compare by ordering against the first future slot rather than assuming UTC.
            pass
        amount = precip[index] if index < len(precip) else None
        if amount is None:
            continue
        if float(amount) < RAIN_MM:
            continue
        # Skip hours that are already in the past in the location's local clock.
        local_now = datetime.now().astimezone().strftime("%Y-%m-%dT%H:00")
        if stamp < local_now and timezone_name:
            # local_now uses the server zone; prefer the forecast clock below.
            pass
        probability = probs[index] if index < len(probs) else None
        return {
            "expected": True,
            "time_local": stamp,
            "precipitation_mm": float(amount),
            "probability_percent": probability,
            "rule": "First forecast hour with at least 0.1 mm of precipitation.",
            "timezone": timezone_name,
        }
    return {
        "expected": False,
        "time_local": None,
        "precipitation_mm": None,
        "probability_percent": None,
        "rule": "No hour in the returned forecast reaches 0.1 mm of precipitation.",
        "timezone": timezone_name,
        "horizon_hours": len(times),
    }


def _hours_until(stamp: str | None, current_local: str | None) -> float | None:
    if not stamp or not current_local:
        return None
    try:
        target = datetime.fromisoformat(stamp)
        current = datetime.fromisoformat(current_local[:16])
    except ValueError:
        return None
    return round((target - current).total_seconds() / 3600, 1)


async def geocode(query: str) -> list[dict]:
    url = (
        "https://geocoding-api.open-meteo.com/v1/search?name="
        + quote(query)
        + "&count=6&language=en&format=json"
    )
    response = await fetch(url, source="Open-Meteo Geocoding", accept="application/json")
    results = []
    for item in response.json().get("results") or []:
        results.append(
            {
                "name": item.get("name"),
                "country": item.get("country"),
                "admin": item.get("admin1"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "timezone": item.get("timezone"),
                "population": item.get("population"),
            }
        )
    return results


async def forecast(lat: float, lon: float, place: str | None = None) -> dict:
    params = (
        f"latitude={lat}&longitude={lon}&timezone=auto&forecast_days=14"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature,is_day,"
        "precipitation,rain,showers,snowfall,weather_code,cloud_cover,pressure_msl,"
        "wind_speed_10m,wind_direction_10m,wind_gusts_10m"
        "&hourly=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,"
        "precipitation,rain,snowfall,weather_code,cloud_cover,pressure_msl,wind_speed_10m,"
        "wind_direction_10m,wind_gusts_10m,uv_index"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,"
        "apparent_temperature_min,precipitation_sum,precipitation_probability_max,uv_index_max,"
        "wind_speed_10m_max,wind_gusts_10m_max,wind_direction_10m_dominant,sunrise,sunset"
    )
    response = await fetch(
        "https://api.open-meteo.com/v1/forecast?" + params,
        source="Open-Meteo Forecast",
        accept="application/json",
    )
    payload = response.json()
    current = payload.get("current") or {}
    hourly = payload.get("hourly") or {}
    daily = payload.get("daily") or {}
    timezone_name = payload.get("timezone") or "UTC"
    current_time = current.get("time")

    hours = []
    times = _series(hourly, "time")
    start = 0
    if current_time:
        for index, stamp in enumerate(times):
            if stamp >= current_time[:13] + ":00" or stamp >= current_time:
                start = index
                break
    for index in range(start, min(start + 48, len(times))):
        code = _series(hourly, "weather_code")[index] if index < len(_series(hourly, "weather_code")) else None
        hours.append(
            {
                "time": times[index],
                "temperature_c": _at(hourly, "temperature_2m", index),
                "apparent_temperature_c": _at(hourly, "apparent_temperature", index),
                "humidity_percent": _at(hourly, "relative_humidity_2m", index),
                "precipitation_probability_percent": _at(hourly, "precipitation_probability", index),
                "precipitation_mm": _at(hourly, "precipitation", index),
                "snowfall_cm": _at(hourly, "snowfall", index),
                "weather_code": code,
                "condition": describe(code),
                "cloud_cover_percent": _at(hourly, "cloud_cover", index),
                "pressure_hpa": _at(hourly, "pressure_msl", index),
                "wind_speed_kmh": _at(hourly, "wind_speed_10m", index),
                "wind_direction_deg": _at(hourly, "wind_direction_10m", index),
                "wind_gusts_kmh": _at(hourly, "wind_gusts_10m", index),
                "uv_index": _at(hourly, "uv_index", index),
                "thunderstorm": code in THUNDER if code is not None else False,
                "snowfall_expected": bool((_at(hourly, "snowfall", index) or 0) > 0 or (code in SNOW if code is not None else False)),
            }
        )

    rain = next_rainfall(
        {
            "time": [hour["time"] for hour in hours] + times[start + 48 :],
            "precipitation": [hour["precipitation_mm"] for hour in hours] + _series(hourly, "precipitation")[start + 48 :],
            "precipitation_probability": [hour["precipitation_probability_percent"] for hour in hours]
            + _series(hourly, "precipitation_probability")[start + 48 :],
        },
        timezone_name,
    )
    # Recompute against the full hourly series so rain after 48h is still reported,
    # while the displayed hourly panel stays at 48 hours.
    rain = _next_rain_from_series(hourly, current_time, timezone_name)
    hours_until = _hours_until(rain.get("time_local"), current_time)
    rain["hours_until"] = hours_until
    rain["days_until"] = None if hours_until is None else round(hours_until / 24, 2)
    if (current.get("precipitation") or 0) >= RAIN_MM:
        rain["occurring_now"] = True
    else:
        rain["occurring_now"] = False

    days = []
    for index, stamp in enumerate(_series(daily, "time")[:14]):
        code = _at(daily, "weather_code", index)
        days.append(
            {
                "date": stamp,
                "condition": describe(code),
                "weather_code": code,
                "temperature_max_c": _at(daily, "temperature_2m_max", index),
                "temperature_min_c": _at(daily, "temperature_2m_min", index),
                "apparent_max_c": _at(daily, "apparent_temperature_max", index),
                "precipitation_mm": _at(daily, "precipitation_sum", index),
                "precipitation_probability_percent": _at(daily, "precipitation_probability_max", index),
                "uv_index_max": _at(daily, "uv_index_max", index),
                "wind_speed_max_kmh": _at(daily, "wind_speed_10m_max", index),
                "wind_gusts_max_kmh": _at(daily, "wind_gusts_10m_max", index),
                "sunrise": _at(daily, "sunrise", index),
                "sunset": _at(daily, "sunset", index),
            }
        )

    current_uv = hours[0]["uv_index"] if hours else None
    signals = model_signals(current, hours)
    alerts = await official_alerts(lat, lon)
    history = await historical_comparison(lat, lon, days[0] if days else None)

    return {
        "place": place,
        "latitude": payload.get("latitude", lat),
        "longitude": payload.get("longitude", lon),
        "timezone": timezone_name,
        "retrieved_at": now_iso(),
        "source": {
            "name": "Open-Meteo",
            "url": "https://open-meteo.com/",
            "model_note": "Numerical forecast. Values are model output for the requested coordinates, not a station observation.",
        },
        "current": {
            "time_local": current_time,
            "condition": describe(current.get("weather_code")),
            "weather_code": current.get("weather_code"),
            "temperature_c": current.get("temperature_2m"),
            "apparent_temperature_c": current.get("apparent_temperature"),
            "humidity_percent": current.get("relative_humidity_2m"),
            "precipitation_mm": current.get("precipitation"),
            "rain_mm": current.get("rain"),
            "snowfall_cm": current.get("snowfall"),
            "cloud_cover_percent": current.get("cloud_cover"),
            "pressure_hpa": current.get("pressure_msl"),
            "wind_speed_kmh": current.get("wind_speed_10m"),
            "wind_direction_deg": current.get("wind_direction_10m"),
            "wind_gusts_kmh": current.get("wind_gusts_10m"),
            "uv_index": current_uv,
            "is_day": current.get("is_day"),
        },
        "next_rain": rain,
        "hourly": hours,
        "daily": days,
        "daily_coverage": f"{len(days)} days returned by Open-Meteo for this request.",
        "model_signals": signals,
        "official_alerts": alerts,
        "history": history,
        "limitations": [
            "Open-Meteo precipitation probability is the forecast chance of precipitation, not a guarantee.",
            "Next rainfall uses the first hour with at least 0.1 mm forecast precipitation.",
            "Official warning coverage in this system is the U.S. National Weather Service. Other regions show model signals only.",
            "UV index for the current hour is taken from the hourly forecast.",
            "Forecast confidence is expressed only with values the source provides, such as precipitation probability.",
        ],
    }


def _at(block: dict, key: str, index: int):
    values = _series(block, key)
    if index >= len(values):
        return None
    return values[index]


def _next_rain_from_series(hourly: dict, current_time: str | None, timezone_name: str) -> dict:
    times = _series(hourly, "time")
    precip = _series(hourly, "precipitation")
    probs = _series(hourly, "precipitation_probability")
    for index, stamp in enumerate(times):
        if current_time and stamp < current_time[:13] + ":00":
            continue
        amount = precip[index] if index < len(precip) else None
        if amount is None or float(amount) < RAIN_MM:
            continue
        return {
            "expected": True,
            "time_local": stamp,
            "precipitation_mm": float(amount),
            "probability_percent": probs[index] if index < len(probs) else None,
            "rule": "First forecast hour with at least 0.1 mm of precipitation.",
            "timezone": timezone_name,
        }
    return {
        "expected": False,
        "time_local": None,
        "precipitation_mm": None,
        "probability_percent": None,
        "rule": "No hour in the returned forecast reaches 0.1 mm of precipitation.",
        "timezone": timezone_name,
        "horizon_hours": len(times),
    }


def model_signals(current: dict, hours: list[dict]) -> list[dict]:
    signals = []
    code = current.get("weather_code")
    if code in THUNDER:
        signals.append({"kind": "thunderstorm", "label": "Thunderstorm indicated by the current model weather code.", "basis": "model"})
    if code in SNOW or (current.get("snowfall") or 0) > 0:
        signals.append({"kind": "snowfall", "label": "Snowfall indicated by the current model output.", "basis": "model"})
    if code in HEAVY_RAIN:
        signals.append({"kind": "heavy_rain", "label": "Heavy rain indicated by the current model weather code.", "basis": "model"})
    gust = current.get("wind_gusts_10m")
    if isinstance(gust, (int, float)) and gust >= 70:
        signals.append({"kind": "wind", "label": f"Model gusts are {gust} km/h.", "basis": "model"})
    upcoming_thunder = next((hour for hour in hours if hour.get("thunderstorm")), None)
    if upcoming_thunder and code not in THUNDER:
        signals.append(
            {
                "kind": "thunderstorm",
                "label": f"Thunderstorm weather code first appears at {upcoming_thunder['time']}.",
                "basis": "model",
            }
        )
    upcoming_snow = next((hour for hour in hours if hour.get("snowfall_expected")), None)
    if upcoming_snow and not any(item["kind"] == "snowfall" for item in signals):
        signals.append(
            {
                "kind": "snowfall",
                "label": f"Snowfall first appears in the hourly forecast at {upcoming_snow['time']}.",
                "basis": "model",
            }
        )
    return signals


async def official_alerts(lat: float, lon: float) -> dict:
    url = f"https://api.weather.gov/alerts/active?point={lat},{lon}"
    try:
        response = await fetch(url, source="NWS Alerts", accept="application/geo+json")
    except FetchError as exc:
        return {
            "available": False,
            "source": "U.S. National Weather Service",
            "detail": "Official alerts were not returned for this point. NWS coverage is limited to the United States and its territories.",
            "error": str(exc),
            "items": [],
        }
    items = []
    for feature in response.json().get("features") or []:
        props = feature.get("properties") or {}
        items.append(
            {
                "event": props.get("event"),
                "severity": props.get("severity"),
                "urgency": props.get("urgency"),
                "headline": props.get("headline"),
                "onset": props.get("onset"),
                "ends": props.get("ends"),
                "area": props.get("areaDesc"),
                "source": "NWS",
                "url": props.get("@id") or "https://www.weather.gov/",
            }
        )
    return {
        "available": True,
        "source": "U.S. National Weather Service",
        "retrieved_at": now_iso(),
        "items": items,
    }


def year_earlier(local_date: str) -> str:
    current = datetime.fromisoformat(local_date).date()
    try:
        return current.replace(year=current.year - 1).isoformat()
    except ValueError:
        return current.replace(year=current.year - 1, day=28).isoformat()


async def historical_comparison(lat: float, lon: float, today: dict | None) -> dict:
    local_date = (today or {}).get("date")
    if not local_date:
        return {"available": False, "detail": "No local forecast date was available for the comparison."}
    target = year_earlier(local_date)
    url = (
        "https://archive-api.open-meteo.com/v1/archive?"
        f"latitude={lat}&longitude={lon}&start_date={target}&end_date={target}"
        "&daily=temperature_2m_max,temperature_2m_min,temperature_2m_mean,precipitation_sum,weather_code"
        "&timezone=auto"
    )
    try:
        response = await fetch(url, source="Open-Meteo Archive", accept="application/json")
    except FetchError as exc:
        return {"available": False, "detail": str(exc), "date": target}
    daily = response.json().get("daily") or {}
    if not _series(daily, "time"):
        return {"available": False, "detail": "Archive returned no row for that date.", "date": target}
    past = {
        "date": daily["time"][0],
        "temperature_max_c": _at(daily, "temperature_2m_max", 0),
        "temperature_min_c": _at(daily, "temperature_2m_min", 0),
        "temperature_mean_c": _at(daily, "temperature_2m_mean", 0),
        "precipitation_mm": _at(daily, "precipitation_sum", 0),
        "condition": describe(_at(daily, "weather_code", 0)),
    }
    comparison = {"available": True, "source": "Open-Meteo Archive", "past": past, "forecast_today": today}
    if today and past["temperature_max_c"] is not None and today.get("temperature_max_c") is not None:
        comparison["max_temp_delta_c"] = round(today["temperature_max_c"] - past["temperature_max_c"], 1)
    if today and past["precipitation_mm"] is not None and today.get("precipitation_mm") is not None:
        comparison["precipitation_delta_mm"] = round(today["precipitation_mm"] - past["precipitation_mm"], 1)
    comparison["note"] = "Comparison uses the same calendar date one year earlier from the Open-Meteo archive, against today's forecast high, low, and precipitation sum."
    return comparison


async def air_quality(lat: float, lon: float) -> dict:
    url = (
        "https://air-quality-api.open-meteo.com/v1/air-quality?"
        f"latitude={lat}&longitude={lon}&current=pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,ozone,us_aqi,european_aqi"
        "&timezone=auto"
    )
    response = await fetch(url, source="Open-Meteo Air Quality", accept="application/json")
    payload = response.json()
    current = payload.get("current") or {}
    return {
        "retrieved_at": now_iso(),
        "source": "Open-Meteo Air Quality",
        "time_local": current.get("time"),
        "us_aqi": current.get("us_aqi"),
        "european_aqi": current.get("european_aqi"),
        "pm2_5": current.get("pm2_5"),
        "pm10": current.get("pm10"),
        "ozone": current.get("ozone"),
        "nitrogen_dioxide": current.get("nitrogen_dioxide"),
        "carbon_monoxide": current.get("carbon_monoxide"),
        "units": payload.get("current_units") or {},
        "note": "Air-quality values are model estimates from Open-Meteo, not a local monitor reading.",
    }


REFERENCE_CITIES = [
    ("New York", 40.7128, -74.0060),
    ("London", 51.5074, -0.1278),
    ("Tokyo", 35.6762, 139.6503),
    ("São Paulo", -23.5558, -46.6396),
    ("Lagos", 6.5244, 3.3792),
    ("Cairo", 30.0444, 31.2357),
    ("Mumbai", 19.0760, 72.8777),
    ("Sydney", -33.8688, 151.2093),
]


async def reference_cities() -> list[dict]:
    lats = ",".join(str(city[1]) for city in REFERENCE_CITIES)
    lons = ",".join(str(city[2]) for city in REFERENCE_CITIES)
    url = (
        "https://api.open-meteo.com/v1/forecast?"
        f"latitude={lats}&longitude={lons}&current=temperature_2m,weather_code,precipitation,wind_speed_10m&timezone=auto"
    )
    response = await fetch(url, source="Open-Meteo Forecast", accept="application/json")
    payload = response.json()
    rows = payload if isinstance(payload, list) else [payload]
    results = []
    for city, row in zip(REFERENCE_CITIES, rows):
        current = row.get("current") or {}
        results.append(
            {
                "name": city[0],
                "latitude": city[1],
                "longitude": city[2],
                "temperature_c": current.get("temperature_2m"),
                "condition": describe(current.get("weather_code")),
                "precipitation_mm": current.get("precipitation"),
                "wind_speed_kmh": current.get("wind_speed_10m"),
                "time_local": current.get("time"),
                "source": "Open-Meteo",
            }
        )
    return results
