"""Run the collectors selected for a mission or a watchfloor refresh."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from app.collectors import aerospace, feeds, knowledge, scholarly, tech
from app.analysis.planner import distinctive_tokens
from app.config import MAX_DOCUMENTS
from app.models import Document

Job = tuple[str, Callable[[], Awaitable[list[Document]]]]


async def _run_jobs(jobs: list[Job]) -> tuple[list[Document], list[str]]:
    documents: list[Document] = []
    notes: list[str] = []

    async def one(name: str, factory: Callable[[], Awaitable[list[Document]]]) -> None:
        try:
            found = await factory()
            documents.extend(found)
            notes.append(f"{name}: {len(found)} records")
        except Exception as exc:
            notes.append(f"{name}: unavailable ({exc})")

    await asyncio.gather(*(one(name, factory) for name, factory in jobs))
    return documents, notes


def dedupe(documents: list[Document], limit: int = MAX_DOCUMENTS) -> list[Document]:
    seen: set[str] = set()
    unique: list[Document] = []
    for doc in documents:
        key = (doc.url or doc.title).rstrip("/").lower()
        title_key = doc.title.lower()
        if not doc.title or key in seen or title_key in seen:
            continue
        seen.add(key)
        seen.add(title_key)
        unique.append(doc)
        if len(unique) >= limit:
            break
    return unique


def relevant(documents: list[Document], query: str) -> list[Document]:
    needed = distinctive_tokens(query)
    if not needed:
        return documents
    kept = []
    for doc in documents:
        bag = distinctive_tokens(f"{doc.title} {doc.snippet}")
        if needed & bag or doc.source in {"Launch Library"}:
            kept.append(doc)
    return kept or documents


async def collect_for_mission(
    query: str,
    domain: str,
    depth: str,
    followups: list[str] | None = None,
    focus: str | None = None,
) -> tuple[list[Document], list[str]]:
    desk = domain if domain != "general" else "technology"
    subject = focus or query
    jobs: list[Job] = []
    if not followups:
        jobs = [
            ("Wikipedia", lambda: knowledge.wikipedia_search(subject, desk)),
            ("Google News", lambda: feeds.search_google_news(query, desk, 10 if depth != "scan" else 6)),
            ("Bing News", lambda: feeds.search_bing_news(query, desk, 8 if depth != "scan" else 5)),
            ("Hacker News", lambda: knowledge.hacker_news(query, desk, 6)),
        ]
    if not followups and domain in {"ai", "technology", "general"}:
        jobs.append(("GitHub", lambda: tech.github_search(query, 4)))
        jobs.append(("Federal Register", lambda: tech.federal_register(query, 3)))
    if not followups and domain in {"ai", "general", "technology"}:
        jobs.append(("Wikidata", lambda: knowledge.wikidata_entity(subject, desk)))
    if not followups and (domain in {"science", "ai", "general"} or depth != "scan"):
        jobs.append(("arXiv", lambda: scholarly.arxiv_search(query, "science" if domain == "science" else desk, 6)))
    if not followups and (domain == "science" or depth == "deep"):
        jobs.append(("PubMed", lambda: scholarly.pubmed_search(query, "science", 4)))
        jobs.append(("Crossref", lambda: scholarly.crossref_search(query, "science", 4)))
    if not followups and depth == "deep":
        jobs.append(("OpenAlex", lambda: scholarly.openalex_search(query, desk, 4)))
    if not followups and (domain == "aerospace" or depth == "deep"):
        jobs.append(("Launch Library", lambda: aerospace.upcoming_launches(5)))
        jobs.append(("Recent launches", lambda: aerospace.previous_launches(4)))
    for term in followups or []:
        jobs.append((f"Follow-up {term}", lambda term=term: feeds.search_google_news(term, desk, 5)))
        if depth == "deep":
            jobs.append((f"Follow-up papers {term}", lambda term=term: scholarly.arxiv_search(term, desk, 3)))

    documents, notes = await _run_jobs(jobs)
    documents = relevant(dedupe(documents), focus or query)
    return documents, notes


async def collect_watchfloor() -> tuple[list[Document], list[str]]:
    jobs: list[Job] = []
    for desk, entries in feeds.FEEDS.items():
        for name, url in entries:
            jobs.append((name, lambda name=name, url=url, desk=desk: feeds.read_feed(name, url, desk, 6)))
    jobs.extend(
        [
            ("arXiv cs.AI", lambda: scholarly.arxiv_recent("cs.AI", "science", 5)),
            ("arXiv astro-ph", lambda: scholarly.arxiv_recent("astro-ph", "aerospace", 4)),
            ("Launch Library", lambda: aerospace.upcoming_launches(6)),
            ("GitHub Trending", lambda: tech.github_trending(8)),
            ("Hacker News front page", lambda: knowledge.hacker_news(None, "technology", 8)),
        ]
    )
    documents, notes = await _run_jobs(jobs)
    return dedupe(documents, limit=220), notes
