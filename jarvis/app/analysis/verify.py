"""Cluster documents and score whether independent sources agree."""

from __future__ import annotations

import re

from app.models import Document
from app.textutil import similarity, stable_id, tokens

NUMBER_RE = re.compile(
    r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>%|percent|billion|million|trillion|km|miles|gb|tb|mw|gw)?",
    re.I,
)


def _numbers(text: str) -> list[tuple[float, str]]:
    found = []
    for match in NUMBER_RE.finditer(text):
        unit = (match.group("unit") or "").lower()
        if not unit:
            continue
        found.append((float(match.group("value")), unit.replace("percent", "%")))
    return found


def _contested(docs: list[Document]) -> str:
    by_unit: dict[str, list[tuple[float, str]]] = {}
    for doc in docs:
        for value, unit in _numbers(f"{doc.title} {doc.snippet}"):
            by_unit.setdefault(unit, []).append((value, doc.publisher))
    notes = []
    for unit, values in by_unit.items():
        publishers = {publisher for _, publisher in values}
        amounts = [value for value, _ in values]
        if len(publishers) < 2 or len(amounts) < 2:
            continue
        low, high = min(amounts), max(amounts)
        if low > 0 and (high - low) / low >= 0.25:
            notes.append(f"Reported {unit} figures range from {low:g} to {high:g}.")
    return " ".join(notes)


def cluster_documents(documents: list[Document]) -> list[list[Document]]:
    clusters: list[list[Document]] = []
    signatures: list[set[str]] = []
    for doc in documents:
        signature = tokens(doc.title)
        placed = False
        for index, existing in enumerate(signatures):
            overlap = len(signature & existing)
            if similarity(signature, existing) >= 0.42 or overlap >= 4:
                clusters[index].append(doc)
                signatures[index] = existing | signature
                placed = True
                break
        if not placed:
            clusters.append([doc])
            signatures.append(set(signature))
    return clusters


def verify(documents: list[Document]) -> list[dict]:
    findings: list[dict] = []
    for group in cluster_documents(documents):
        publishers = []
        for doc in group:
            name = doc.publisher.strip()
            if name and name.lower() not in {item.lower() for item in publishers}:
                publishers.append(name)
        independent = len(publishers)
        contest = _contested(group) if independent >= 2 else ""
        if contest:
            status = "contested"
            confidence = 0.42
        elif independent >= 3:
            status = "corroborated"
            confidence = 0.86
        elif independent == 2:
            status = "corroborated"
            confidence = 0.72
        else:
            status = "single_source"
            confidence = 0.46 if group[0].source in {"Wikipedia", "Wikidata", "arXiv", "PubMed", "Crossref", "OpenAlex"} else 0.38
        lead = max(group, key=lambda doc: len(doc.snippet))
        evidence = [
            {
                "title": doc.title,
                "url": doc.url,
                "publisher": doc.publisher,
                "source": doc.source,
                "published_at": doc.published_at,
                "snippet": doc.snippet,
            }
            for doc in group[:6]
        ]
        findings.append(
            {
                "id": stable_id(lead.title, ",".join(publishers)),
                "claim": lead.title,
                "status": status,
                "confidence": confidence,
                "publishers": publishers,
                "evidence": evidence,
                "notes": contest or (
                    f"Reported by {independent} independent publisher{'s' if independent != 1 else ''}."
                ),
            }
        )
    findings.sort(key=lambda item: (item["status"] != "corroborated", -item["confidence"], item["claim"]))
    return findings


def assessment_confidence(findings: list[dict], source_count: int) -> float:
    if not findings:
        return 0.15
    lead = findings[:10]
    corroborated = sum(1 for item in lead if item["status"] == "corroborated")
    contested = sum(1 for item in lead if item["status"] == "contested")
    ratio = corroborated / len(lead)
    diversity = min(source_count / 8, 1)
    score = 0.28 + 0.42 * ratio + 0.22 * diversity - 0.06 * contested
    if findings[0]["status"] == "corroborated":
        score += 0.06
    return round(max(0.1, min(score, 0.93)), 2)


def confidence_label(score: float) -> str:
    if score >= 0.75:
        return "High"
    if score >= 0.55:
        return "Moderate"
    if score >= 0.35:
        return "Low"
    return "Tentative"
