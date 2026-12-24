from app.alerts import evaluate
from app.hazards import _point
from app.weather import _next_rain_from_series, valid_coords, year_earlier


def test_coordinates_reject_out_of_range():
    assert valid_coords(38.7, -9.1)
    assert not valid_coords(120, 0)


def test_next_rain_uses_first_hour_with_measurable_precipitation():
    hourly = {
        "time": ["2026-12-24T10:00", "2026-12-24T11:00", "2026-12-24T12:00"],
        "precipitation": [0.0, 0.0, 0.4],
        "precipitation_probability": [10, 40, 70],
    }
    rain = _next_rain_from_series(hourly, "2026-12-24T10:15", "Europe/Lisbon")
    assert rain["expected"] is True
    assert rain["time_local"] == "2026-12-24T12:00"
    assert rain["precipitation_mm"] == 0.4
    assert rain["probability_percent"] == 70


def test_alert_uses_configured_rain_window():
    weather = {
        "next_rain": {
            "expected": True,
            "occurring_now": False,
            "hours_until": 3,
            "time_local": "2026-12-24T15:00",
            "precipitation_mm": 1.2,
            "probability_percent": 80,
        },
        "official_alerts": {"items": []},
        "model_signals": [],
        "history": {},
    }
    alerts = evaluate({"rain_hours": 6, "rain_probability": 60, "notify_rain": True, "notify_weather": False, "notify_temperature": False, "notify_quakes": False, "notify_world": False, "notify_technology": False}, weather, None, [])
    assert alerts and alerts[0]["kind"] == "rain"
    changed = dict(weather)
    changed["next_rain"] = dict(weather["next_rain"], precipitation_mm=2.4, probability_percent=90)
    again = evaluate({"rain_hours": 6, "rain_probability": 60, "notify_rain": True, "notify_weather": False, "notify_temperature": False, "notify_quakes": False, "notify_world": False, "notify_technology": False}, changed, None, [])
    assert again[0]["id"] == alerts[0]["id"]


def test_year_earlier_keeps_local_calendar_date():
    assert year_earlier("2026-12-24") == "2025-12-24"
    assert year_earlier("2024-02-29") == "2023-02-28"


def test_polygon_event_gets_a_map_point():
    lon, lat = _point([[[-10.0, 30.0], [-8.0, 30.0], [-8.0, 32.0], [-10.0, 30.0]]])
    assert lon is not None and lat is not None
    assert -10.0 <= lon <= -8.0
    assert 30.0 <= lat <= 32.0


def test_dateline_polygon_stays_near_the_antimeridian():
    lon, lat = _point([[[179.0, 10.0], [-179.0, 10.0], [-179.0, 12.0], [179.0, 10.0]]])
    assert lon is not None
    assert abs(lon) > 170
    assert 10.0 <= lat <= 12.0
