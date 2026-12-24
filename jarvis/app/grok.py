"""Grok reasoning client. The API key stays on the server."""

from __future__ import annotations

import json
import os

import httpx

from app.config import REQUEST_TIMEOUT, USER_AGENT

SYSTEM = """You are the reasoning engine for JARVIS, a personal intelligence desk.
Use only the facts in the supplied JSON. Do not invent weather, alerts, magnitudes, or headlines.
If a field is missing, say it is unavailable.
Separate official warnings from model forecast signals.
Name the source and time for important claims.
Call out uncertainty, gaps, and disagreements between sources.
Keep answers concise and operational."""


def configured() -> bool:
    return bool(os.environ.get("XAI_API_KEY", "").strip())


def model_name() -> str:
    return os.environ.get("XAI_MODEL", "grok-4.7").strip() or "grok-4.7"


async def complete(task: str, facts: dict) -> dict:
    key = os.environ.get("XAI_API_KEY", "").strip()
    if not key:
        return {
            "available": False,
            "engine": "Grok",
            "detail": "XAI_API_KEY is not set on the server. Grok did not generate this response.",
        }
    base = os.environ.get("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/")
    payload = {
        "model": model_name(),
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": task + "\n\nFACTS:\n" + json.dumps(facts, ensure_ascii=False),
            },
        ],
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    try:
        async with httpx.AsyncClient(timeout=max(REQUEST_TIMEOUT, 45)) as client:
            response = await client.post(base + "/chat/completions", headers=headers, json=payload)
    except Exception as exc:
        return {"available": False, "engine": "Grok", "detail": f"Grok request failed: {type(exc).__name__}"}
    if response.status_code >= 400:
        return {
            "available": False,
            "engine": "Grok",
            "detail": f"Grok returned HTTP {response.status_code}.",
        }
    try:
        body = response.json()
        choices = body.get("choices") if isinstance(body, dict) else None
        message = (choices or [{}])[0].get("message") if choices else None
        text = (message or {}).get("content") or ""
        model = body.get("model") if isinstance(body, dict) else None
    except Exception:
        return {"available": False, "engine": "Grok", "detail": "Grok returned a response that could not be read."}
    if not str(text).strip():
        return {"available": False, "engine": "Grok", "detail": "Grok returned an empty response."}
    return {
        "available": True,
        "engine": "Grok",
        "model": model or model_name(),
        "text": str(text).strip(),
    }
