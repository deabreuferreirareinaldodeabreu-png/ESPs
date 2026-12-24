"""Launch and spaceflight collectors."""

from __future__ import annotations

from app.http import fetch
from app.models import Document
from app.textutil import parse_date


async def upcoming_launches(limit: int = 6) -> list[Document]:
    url = f"https://ll.thespacedevs.com/2.2.0/launch/upcoming/?limit={limit}&mode=list"
    response = await fetch(url, source="Launch Library", accept="application/json")
    documents: list[Document] = []
    for item in response.json().get("results") or []:
        name = item.get("name") or ""
        status = item.get("status")
        if isinstance(status, dict):
            status = status.get("name")
        mission = item.get("mission")
        mission_name = mission.get("name") if isinstance(mission, dict) else item.get("mission")
        provider = item.get("lsp_name") or ""
        snippet = " · ".join(
            part for part in [
                f"Status: {status}" if status else "",
                f"Provider: {provider}" if provider else "",
                f"Mission: {mission_name}" if mission_name else "",
                f"NET {item.get('net')}" if item.get("net") else "",
            ] if part
        )
        link = item.get("url") or "https://ll.thespacedevs.com/2.2.0/launch/upcoming/"
        # Citation URL stays on the Launch Library API host family; the public page is fine to show
        # but we only store https links.
        if name:
            documents.append(
                Document(
                    title=name,
                    url=link if str(link).startswith("http") else "https://thespacedevs.com/",
                    source="Launch Library",
                    publisher=provider or "Launch Library",
                    snippet=snippet,
                    published_at=parse_date(item.get("net")),
                    desk="aerospace",
                    collector="launch-library",
                )
            )
    return documents


async def previous_launches(limit: int = 5) -> list[Document]:
    url = f"https://ll.thespacedevs.com/2.2.0/launch/previous/?limit={limit}&mode=list"
    response = await fetch(url, source="Launch Library", accept="application/json")
    documents: list[Document] = []
    for item in response.json().get("results") or []:
        name = item.get("name") or ""
        status = item.get("status")
        if isinstance(status, dict):
            status = status.get("name")
        if not name:
            continue
        documents.append(
            Document(
                title=name,
                url=item.get("url") if str(item.get("url") or "").startswith("http") else "https://ll.thespacedevs.com/",
                source="Launch Library",
                publisher=item.get("lsp_name") or "Launch Library",
                snippet=f"Status: {status or 'unknown'}. NET {item.get('net') or 'unknown'}.",
                published_at=parse_date(item.get("net")),
                desk="aerospace",
                collector="launch-library",
            )
        )
    return documents
