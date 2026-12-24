"""Collector registry."""

from app.collectors.runner import collect_for_mission, collect_watchfloor

__all__ = ["collect_for_mission", "collect_watchfloor"]
