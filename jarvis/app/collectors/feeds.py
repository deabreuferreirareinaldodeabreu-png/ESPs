"""RSS and Atom collectors for standing watch desks."""

from __future__ import annotations

import feedparser

from app.http import fetch
from app.models import Document
from app.textutil import parse_date, publisher_from_url, unwrap_bing_link

FEEDS = {
    "technology": [
        ("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
        ("TechCrunch", "https://techcrunch.com/feed/"),
        ("MIT Technology Review", "https://www.technologyreview.com/feed/"),
        ("Hacker News", "https://hnrss.org/frontpage"),
        ("Google Technology", "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en"),
    ],
    "science": [
        ("Nature", "https://www.nature.com/nature.rss"),
        ("Phys.org", "https://phys.org/rss-feed/"),
    ],
    "aerospace": [
        ("NASA", "https://www.nasa.gov/rss/dyn/breaking_news.rss"),
        ("Space.com", "https://www.space.com/feeds/all"),
        ("SpaceNews", "https://spacenews.com/feed/"),
    ],
}


def _entry_publisher(entry: dict, fallback: str) -> str:
    source = entry.get("source")
    if isinstance(source, dict) and source.get("title"):
        return str(source["title"])
    link = entry.get("link") or ""
    return publisher_from_url(link) if link else fallback


async def read_feed(name: str, url: str, desk: str, limit: int = 8) -> list[Document]:
    response = await fetch(url, source=name, accept="application/rss+xml, application/atom+xml, application/xml, text/xml")
    parsed = feedparser.parse(response.content)
    documents: list[Document] = []
    for entry in parsed.entries[:limit]:
        link = unwrap_bing_link(entry.get("link") or "")
        title = entry.get("title") or ""
        if not title or not link:
            continue
        summary = entry.get("summary") or entry.get("description") or ""
        published = entry.get("published") or entry.get("updated")
        documents.append(
            Document(
                title=title,
                url=link,
                source=name,
                publisher=_entry_publisher(entry, name),
                snippet=summary,
                published_at=parse_date(published),
                desk=desk,
                collector="feed",
            )
        )
    return documents


async def search_google_news(query: str, desk: str, limit: int = 10) -> list[Document]:
    from urllib.parse import quote_plus

    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=en-US&gl=US&ceid=US:en"
    )
    return await read_feed("Google News", url, desk, limit=limit)


async def search_bing_news(query: str, desk: str, limit: int = 8) -> list[Document]:
    from urllib.parse import quote_plus
    import xml.etree.ElementTree as ET

    url = "https://www.bing.com/news/search?q=" + quote_plus(query) + "&format=rss"
    response = await fetch(url, source="Bing News", accept="application/rss+xml, application/xml")
    root = ET.fromstring(response.content)
    documents: list[Document] = []
    ns = {"news": "https://www.bing.com/news/search?q=" + query + "&format=rss"}
    for item in root.findall("./channel/item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = unwrap_bing_link((item.findtext("link") or "").strip())
        if not title or not link:
            continue
        publisher = ""
        for child in list(item):
            if child.tag.endswith("Source") and child.text:
                publisher = child.text.strip()
        documents.append(
            Document(
                title=title,
                url=link,
                source="Bing News",
                publisher=publisher or publisher_from_url(link),
                snippet=item.findtext("description") or "",
                published_at=parse_date(item.findtext("pubDate")),
                desk=desk,
                collector="bing-news",
            )
        )
    # ns is unused; kept out of the parse because Bing namespaces vary by query string.
    del ns
    return documents
