"""Classify a research request and derive collection follow-ups."""

from __future__ import annotations

import re

from app.config import AI_COMPANIES, DOMAINS
from app.models import Document
from app.textutil import tokens

DOMAIN_HINTS = {
    "aerospace": {
        "space", "nasa", "orbit", "rocket", "launch", "satellite", "lunar", "mars",
        "spacex", "esa", "starship", "artemis", "aerospace", "iss", "telescope",
    },
    "science": {
        "paper", "study", "clinical", "genome", "quantum", "physics", "biology",
        "fusion", "crispr", "vaccine", "climate", "neuroscience", "arxiv", "trial",
    },
    "ai": {
        "ai", "llm", "model", "openai", "anthropic", "deepmind", "inference",
        "transformer", "agent", "neural", "chatbot", "gpu", "benchmark",
    },
    "technology": {
        "chip", "semiconductor", "cyber", "software", "startup", "cloud",
        "smartphone", "browser", "open-source", "github", "regulation",
    },
}


def sanitize_query(raw: str) -> str:
    text = re.sub(r"\s+", " ", (raw or "")).strip()
    text = re.sub(r"[\x00-\x1f]", "", text)
    return text[:180]


def query_is_safe(query: str) -> bool:
    if len(query) < 3:
        return False
    lowered = query.lower()
    if "://" in lowered or lowered.startswith("www."):
        return False
    if any(char in query for char in "<>{}|\\`"):
        return False
    return True


def infer_domain(query: str, requested: str) -> str:
    if requested in DOMAINS and requested != "general":
        return requested
    bag = tokens(query)
    scores = {domain: len(bag & hints) for domain, hints in DOMAIN_HINTS.items()}
    for company in AI_COMPANIES:
        if company.lower() in query.lower():
            scores["ai"] += 2
    best = max(scores, key=scores.get)
    return best if scores[best] else "general"


def matched_company(query: str) -> str | None:
    lowered = query.lower()
    for company in AI_COMPANIES:
        if company.lower() in lowered:
            return company
    return None


GENERIC = {
    "artificial", "intelligence", "technology", "science", "research", "company",
    "model", "models", "system", "systems", "using", "based", "study",
}


def distinctive_tokens(text: str) -> set[str]:
    return {token for token in tokens(text) if token not in GENERIC}


def followup_terms(query: str, documents: list[Document], limit: int = 2) -> list[str]:
    """Pick recurring distinctive phrases that are not already the query."""
    query_tokens = tokens(query)
    counts: dict[str, int] = {}
    for doc in documents:
        for token in tokens(doc.title):
            if token in query_tokens or token.isdigit() or len(token) < 4:
                continue
            counts[token] = counts.get(token, 0) + 1
    ranked = [term for term, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])) if count >= 3]
    followups = []
    for term in ranked:
        phrase = f"{query} {term}"
        followups.append(phrase)
        if len(followups) >= limit:
            break
    return followups
