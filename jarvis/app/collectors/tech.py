"""GitHub and regulatory collectors used by the technology desk."""

from __future__ import annotations

from urllib.parse import quote

from bs4 import BeautifulSoup

from app.http import fetch
from app.models import Document


async def github_search(query: str, limit: int = 5) -> list[Document]:
    url = (
        "https://api.github.com/search/repositories?q="
        + quote(query)
        + f"&sort=stars&order=desc&per_page={limit}"
    )
    response = await fetch(url, source="GitHub", accept="application/vnd.github+json")
    documents: list[Document] = []
    for item in response.json().get("items") or []:
        name = item.get("full_name") or ""
        link = item.get("html_url") or ""
        if not name or not link:
            continue
        documents.append(
            Document(
                title=name,
                url=link,
                source="GitHub",
                publisher="GitHub",
                snippet=item.get("description") or "No repository description.",
                desk="technology",
                collector="github",
            )
        )
    return documents


async def github_trending(limit: int = 8) -> list[Document]:
    response = await fetch(
        "https://github.com/trending?since=daily",
        source="GitHub Trending",
        accept="text/html",
    )
    soup = BeautifulSoup(response.text, "html.parser")
    documents: list[Document] = []
    for article in soup.select("article.Box-row")[:limit]:
        anchor = article.select_one("h2 a")
        if not anchor or not anchor.get("href"):
            continue
        href = anchor["href"]
        name = " ".join(anchor.get_text(" ", strip=True).split())
        desc_node = article.select_one("p")
        description = desc_node.get_text(" ", strip=True) if desc_node else ""
        documents.append(
            Document(
                title=name,
                url="https://github.com" + href,
                source="GitHub Trending",
                publisher="GitHub",
                snippet=description,
                desk="technology",
                collector="github-trending",
            )
        )
    return documents


async def federal_register(query: str, limit: int = 4) -> list[Document]:
    url = (
        "https://www.federalregister.gov/api/v1/documents.json?per_page="
        + str(limit)
        + "&order=relevance&conditions[term]="
        + quote(query)
    )
    response = await fetch(url, source="Federal Register", accept="application/json")
    documents: list[Document] = []
    for item in response.json().get("results") or []:
        title = item.get("title") or ""
        link = item.get("html_url") or ""
        if not title or not link:
            continue
        agencies = ", ".join(a.get("name", "") for a in item.get("agencies") or [] if a.get("name"))
        documents.append(
            Document(
                title=title,
                url=link,
                source="Federal Register",
                publisher=agencies or "Federal Register",
                snippet=item.get("abstract") or item.get("type") or "",
                desk="technology",
                collector="federal-register",
            )
        )
    return documents
