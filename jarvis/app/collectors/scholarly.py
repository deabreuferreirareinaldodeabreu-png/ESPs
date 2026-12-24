"""Scholarly collectors: arXiv, PubMed, Crossref, and OpenAlex."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import quote

from app.http import fetch
from app.models import Document
from app.textutil import parse_date

ATOM = {"atom": "http://www.w3.org/2005/Atom"}


async def arxiv_search(query: str, desk: str, limit: int = 6) -> list[Document]:
    url = (
        "https://export.arxiv.org/api/query?search_query=all:"
        + quote(query)
        + f"&start=0&max_results={limit}&sortBy=relevance&sortOrder=descending"
    )
    try:
        response = await fetch(url, source="arXiv", accept="application/atom+xml")
    except Exception:
        import asyncio
        await asyncio.sleep(2)
        response = await fetch(url, source="arXiv", accept="application/atom+xml")
    root = ET.fromstring(response.content)
    documents: list[Document] = []
    for entry in root.findall("atom:entry", ATOM):
        title = " ".join((entry.findtext("atom:title", default="", namespaces=ATOM) or "").split())
        summary = " ".join((entry.findtext("atom:summary", default="", namespaces=ATOM) or "").split())
        link = ""
        for node in entry.findall("atom:link", ATOM):
            if node.attrib.get("rel") == "alternate" or node.attrib.get("type") == "text/html":
                link = node.attrib.get("href") or link
        if not link:
            link = entry.findtext("atom:id", default="", namespaces=ATOM) or ""
        if not title or not link:
            continue
        documents.append(
            Document(
                title=title,
                url=link,
                source="arXiv",
                publisher="arXiv",
                snippet=summary,
                published_at=parse_date(entry.findtext("atom:published", default="", namespaces=ATOM)),
                desk=desk,
                collector="arxiv",
            )
        )
    return documents


async def arxiv_recent(category: str, desk: str, limit: int = 6) -> list[Document]:
    url = (
        "https://export.arxiv.org/api/query?search_query=cat:"
        + quote(category)
        + f"&start=0&max_results={limit}&sortBy=submittedDate&sortOrder=descending"
    )
    try:
        response = await fetch(url, source="arXiv", accept="application/atom+xml")
    except Exception:
        import asyncio
        await asyncio.sleep(2)
        response = await fetch(url, source="arXiv", accept="application/atom+xml")
    root = ET.fromstring(response.content)
    documents: list[Document] = []
    for entry in root.findall("atom:entry", ATOM):
        title = " ".join((entry.findtext("atom:title", default="", namespaces=ATOM) or "").split())
        link = entry.findtext("atom:id", default="", namespaces=ATOM) or ""
        summary = " ".join((entry.findtext("atom:summary", default="", namespaces=ATOM) or "").split())
        if title and link:
            documents.append(
                Document(
                    title=title,
                    url=link,
                    source="arXiv",
                    publisher="arXiv",
                    snippet=summary,
                    published_at=parse_date(entry.findtext("atom:published", default="", namespaces=ATOM)),
                    desk=desk,
                    collector="arxiv",
                )
            )
    return documents


async def pubmed_search(query: str, desk: str, limit: int = 5) -> list[Document]:
    search = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed"
        f"&retmode=json&retmax={limit}&sort=pub+date&term={quote(query)}"
    )
    found = await fetch(search, source="PubMed", accept="application/json")
    ids = ((found.json().get("esearchresult") or {}).get("idlist")) or []
    if not ids:
        return []
    summary = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed"
        f"&retmode=json&id={','.join(ids)}"
    )
    detail = await fetch(summary, source="PubMed", accept="application/json")
    result = detail.json().get("result") or {}
    documents: list[Document] = []
    for pmid in ids:
        item = result.get(pmid) or {}
        title = item.get("title") or ""
        if not title:
            continue
        journal = item.get("fulljournalname") or item.get("source") or "PubMed"
        documents.append(
            Document(
                title=title,
                url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                source="PubMed",
                publisher=journal,
                snippet=f"{journal}. Published {item.get('pubdate') or 'date unknown'}.",
                published_at=parse_date(item.get("sortpubdate") or item.get("pubdate")),
                desk=desk,
                collector="pubmed",
            )
        )
    return documents


async def crossref_search(query: str, desk: str, limit: int = 5) -> list[Document]:
    url = f"https://api.crossref.org/works?query={quote(query)}&rows={limit}&sort=relevance"
    response = await fetch(url, source="Crossref", accept="application/json")
    documents: list[Document] = []
    for item in (response.json().get("message") or {}).get("items") or []:
        titles = item.get("title") or []
        title = titles[0] if titles else ""
        doi = item.get("DOI")
        link = item.get("URL") or (f"https://doi.org/{doi}" if doi else "")
        if not title or not link:
            continue
        container_list = item.get("container-title") or []
        container = container_list[0] if container_list else "Crossref"
        documents.append(
            Document(
                title=title,
                url=link,
                source="Crossref",
                publisher=container,
                snippet=f"DOI {doi}." if doi else "",
                published_at=None,
                desk=desk,
                collector="crossref",
            )
        )
    return documents


async def openalex_search(query: str, desk: str, limit: int = 4) -> list[Document]:
    url = f"https://api.openalex.org/works?search={quote(query)}&per-page={limit}"
    response = await fetch(url, source="OpenAlex", accept="application/json")
    documents: list[Document] = []
    for item in response.json().get("results") or []:
        title = item.get("display_name") or ""
        location = item.get("primary_location") or {}
        link = location.get("landing_page_url") or item.get("doi") or item.get("id") or ""
        if not title or not link:
            continue
        source = ((location.get("source") or {}).get("display_name")) or "OpenAlex"
        year = item.get("publication_year")
        documents.append(
            Document(
                title=title,
                url=link,
                source="OpenAlex",
                publisher=source,
                snippet=f"Published {year}." if year else "",
                published_at=f"{year}-01-01T00:00:00+00:00" if year else None,
                desk=desk,
                collector="openalex",
            )
        )
    return documents
