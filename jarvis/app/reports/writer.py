"""Turn verified findings into a structured intelligence report."""

from __future__ import annotations

from app.analysis.verify import confidence_label
from app.models import Document
from app.textutil import now_iso


def _timeline(documents: list[Document]) -> list[dict]:
    dated = [doc for doc in documents if doc.published_at]
    dated.sort(key=lambda doc: doc.published_at or "", reverse=True)
    rows = []
    for doc in dated[:8]:
        rows.append(
            {
                "when": doc.published_at,
                "title": doc.title,
                "publisher": doc.publisher,
                "url": doc.url,
            }
        )
    return rows


def write_report(
    *,
    query: str,
    domain: str,
    depth: str,
    documents: list[Document],
    findings: list[dict],
    confidence: float,
    collector_notes: list[str],
    followups: list[str],
    company: str | None,
) -> dict:
    corroborated = [item for item in findings if item["status"] == "corroborated"]
    contested = [item for item in findings if item["status"] == "contested"]
    single = [item for item in findings if item["status"] == "single_source"]
    publishers = sorted({doc.publisher for doc in documents if doc.publisher})
    label = confidence_label(confidence)

    if corroborated:
        lead = corroborated[0]["claim"]
        bluf = (
            f"Open-source collection on “{query}” found {len(corroborated)} corroborated "
            f"development{'s' if len(corroborated) != 1 else ''} across {len(publishers)} publishers. "
            f"The strongest shared account is: {lead}."
        )
    elif documents:
        bluf = (
            f"Collection on “{query}” returned {len(documents)} records from {len(publishers)} publishers, "
            "but no claim yet meets the two-publisher corroboration threshold. Treat the picture as provisional."
        )
    else:
        bluf = (
            f"No usable open-source records were returned for “{query}”. "
            "The requirement should be re-tasked with a narrower name, organization, or program."
        )

    judgments = []
    for item in corroborated[:4]:
        judgments.append(
            {
                "text": item["claim"],
                "confidence": "High" if item["confidence"] >= 0.8 else "Moderate",
                "basis": "Independent publishers: " + ", ".join(item["publishers"]),
            }
        )
    if not judgments and single:
        judgments.append(
            {
                "text": single[0]["claim"],
                "confidence": "Low",
                "basis": "Single-source reporting. Not independently confirmed in this collection.",
            }
        )

    gaps = []
    failed = [note for note in collector_notes if "unavailable" in note]
    if failed:
        gaps.append("Some collectors did not return: " + "; ".join(failed[:6]))
    if not corroborated:
        gaps.append("No finding was confirmed by two independent publishers.")
    if contested:
        gaps.append("Numeric disagreement remains unresolved and needs a primary document.")
    if depth == "scan":
        gaps.append("Scan depth omitted scholarly follow-up. Re-run at standard or deep depth for papers and filings.")
    gaps.append("Collection used public APIs and feeds only. Paywalled full text was not retrieved.")

    reference = [doc for doc in documents if doc.source in {"Wikipedia", "Wikidata"}][:2]

    return {
        "title": f"Intelligence assessment: {query}",
        "classification": "UNCLASSIFIED // OPEN SOURCE",
        "prepared_at": now_iso(),
        "query": query,
        "domain": domain,
        "depth": depth,
        "company": company,
        "bluf": bluf,
        "confidence": confidence,
        "confidence_label": label,
        "judgments": judgments,
        "corroborated": corroborated[:8],
        "contested": contested[:6],
        "unconfirmed": single[:8],
        "timeline": _timeline(documents),
        "reference": [
            {"title": doc.title, "snippet": doc.snippet, "url": doc.url, "publisher": doc.publisher}
            for doc in reference
        ],
        "sources": [
            {
                "title": doc.title,
                "url": doc.url,
                "publisher": doc.publisher,
                "source": doc.source,
                "published_at": doc.published_at,
            }
            for doc in documents
        ],
        "collector_notes": collector_notes,
        "followups": followups,
        "gaps": gaps,
        "method": (
            "JARVIS planned collectors from the request, gathered public records, "
            "clustered similar accounts, and marked a finding corroborated only when "
            "at least two independent publishers carried it. Confidence reflects "
            "corroboration and source diversity, not editorial certainty."
        ),
        "document_count": len(documents),
        "publisher_count": len(publishers),
    }
