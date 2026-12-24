"""Wikipedia, Wikidata, and Hacker News collectors."""

from __future__ import annotations

from urllib.parse import quote

from app.http import fetch
from app.models import Document
from app.textutil import parse_date


async def wikipedia_search(query: str, desk: str, limit: int = 4) -> list[Document]:
    url = (
        "https://en.wikipedia.org/w/api.php?action=query&generator=search"
        f"&gsrsearch={quote(query)}&gsrlimit={limit}&prop=extracts|info"
        "&exintro=1&explaintext=1&inprop=url&format=json"
    )
    response = await fetch(url, source="Wikipedia", accept="application/json")
    payload = response.json()
    pages = (payload.get("query") or {}).get("pages") or {}
    documents: list[Document] = []
    for page in pages.values():
        title = page.get("title") or ""
        extract = page.get("extract") or ""
        fullurl = page.get("fullurl") or f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
        if not title or not extract:
            continue
        documents.append(
            Document(
                title=title,
                url=fullurl,
                source="Wikipedia",
                publisher="Wikipedia",
                snippet=extract,
                published_at=None,
                desk=desk,
                collector="wikipedia",
            )
        )
    documents.sort(key=lambda doc: 0 if doc.title.lower() == query.lower() else 1)
    return documents


async def wikipedia_summary(title: str, desk: str) -> Document | None:
    url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(title.replace(" ", "_"))
    response = await fetch(url, source="Wikipedia", accept="application/json")
    payload = response.json()
    extract = payload.get("extract") or ""
    page_url = ((payload.get("content_urls") or {}).get("desktop") or {}).get("page")
    if not extract or not page_url:
        return None
    return Document(
        title=payload.get("title") or title,
        url=page_url,
        source="Wikipedia",
        publisher="Wikipedia",
        snippet=extract,
        desk=desk,
        collector="wikipedia",
    )


async def wikidata_entity(query: str, desk: str) -> list[Document]:
    search_url = (
        "https://www.wikidata.org/w/api.php?action=wbsearchentities"
        f"&search={quote(query)}&language=en&format=json&limit=1"
    )
    response = await fetch(search_url, source="Wikidata", accept="application/json")
    hits = response.json().get("search") or []
    if not hits:
        return []
    entity_id = hits[0]["id"]
    label = hits[0].get("label") or query
    description = hits[0].get("description") or ""
    data_url = f"https://www.wikidata.org/wiki/Special:EntityData/{entity_id}.json"
    detail = await fetch(data_url, source="Wikidata", accept="application/json")
    entity = (detail.json().get("entities") or {}).get(entity_id) or {}
    claims = entity.get("claims") or {}

    def first_time(prop: str) -> str | None:
        for claim in claims.get(prop) or []:
            value = (((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {})
            if isinstance(value, dict) and value.get("time"):
                return str(value["time"]).lstrip("+")[:10]
        return None

    inception = first_time("P571")
    website = None
    for claim in claims.get("P856") or []:
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, str) and value.startswith("http"):
            website = value
            break

    bits = [description]
    if inception:
        bits.append(f"Inception recorded as {inception}.")
    if website:
        bits.append(f"Official site listed as {website}.")
    snippet = " ".join(bit for bit in bits if bit)
    return [
        Document(
            title=f"{label} — Wikidata {entity_id}",
            url=f"https://www.wikidata.org/wiki/{entity_id}",
            source="Wikidata",
            publisher="Wikidata",
            snippet=snippet,
            desk=desk,
            collector="wikidata",
        )
    ]


async def hacker_news(query: str | None, desk: str, limit: int = 6) -> list[Document]:
    if query:
        url = (
            "https://hn.algolia.com/api/v1/search?tags=story&hitsPerPage="
            f"{limit}&query={quote(query)}"
        )
    else:
        url = f"https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage={limit}"
    response = await fetch(url, source="Hacker News", accept="application/json")
    documents: list[Document] = []
    for hit in response.json().get("hits") or []:
        title = hit.get("title") or ""
        link = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        if not title:
            continue
        documents.append(
            Document(
                title=title,
                url=link,
                source="Hacker News",
                publisher="Hacker News",
                snippet=f"HN score {hit.get('points') or 0}, {hit.get('num_comments') or 0} comments.",
                published_at=parse_date(hit.get("created_at")),
                desk=desk,
                collector="hacker-news",
            )
        )
    return documents
