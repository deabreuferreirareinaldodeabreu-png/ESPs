from app.alerts import evaluate
from app.weather import _next_rain_from_series, valid_coords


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
