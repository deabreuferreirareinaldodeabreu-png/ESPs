"""HTTP client restricted to the collector allowlist."""

from __future__ import annotations

import time
from urllib.parse import urljoin, urlparse

import httpx

from app.config import ALLOWED_HOSTS, MAX_REDIRECTS, REQUEST_TIMEOUT, USER_AGENT
from app import db


class FetchError(RuntimeError):
    pass


def _host_allowed(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ALLOWED_HOSTS


async def fetch(url: str, *, source: str, accept: str = "*/*") -> httpx.Response:
    if not _host_allowed(url):
        raise FetchError(f"blocked host for {source}")

    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    started = time.perf_counter()
    current = url
    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT, follow_redirects=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                if not _host_allowed(current):
                    raise FetchError(f"redirect left allowlist for {source}")
                response = await client.get(current, headers=headers)
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError(f"redirect without location for {source}")
                    current = urljoin(current, location)
                    continue
                latency = int((time.perf_counter() - started) * 1000)
                if response.status_code >= 400:
                    db.record_health(source, False, latency, f"HTTP {response.status_code}")
                    raise FetchError(f"{source} returned HTTP {response.status_code}")
                db.record_health(source, True, latency, "ok")
                return response
            raise FetchError(f"too many redirects for {source}")
    except FetchError:
        raise
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        db.record_health(source, False, latency, type(exc).__name__)
        raise FetchError(f"{source} failed: {type(exc).__name__}") from exc
