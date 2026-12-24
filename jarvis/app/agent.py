"""Mission orchestrator: plan, collect, verify, and report."""

from __future__ import annotations

import asyncio
import uuid

from app import db
from app.analysis.planner import followup_terms, infer_domain, matched_company, query_is_safe, sanitize_query
from app.analysis.verify import assessment_confidence, verify
from app.collectors.runner import collect_for_mission
from app.config import DEPTHS, DOMAINS
from app.reports.writer import write_report

_RUN_LOCK = asyncio.Lock()


class MissionError(ValueError):
    pass


def validate_mission(query: str, domain: str, depth: str) -> tuple[str, str, str]:
    clean = sanitize_query(query)
    if not query_is_safe(clean):
        raise MissionError("Enter a research question of 3 to 180 characters, without URLs or markup.")
    if domain not in DOMAINS:
        raise MissionError("Unknown research desk.")
    if depth not in DEPTHS:
        raise MissionError("Depth must be scan, standard, or deep.")
    return clean, domain, depth


async def run_mission(mission_id: str, query: str, domain: str, depth: str) -> None:
    async with _RUN_LOCK:
        db.set_mission_status(mission_id, "running")
        resolved = infer_domain(query, domain)
        company = matched_company(query)
        db.add_event(mission_id, "plan", f"Desk set to {resolved}; depth {depth}.")
        if company:
            db.add_event(mission_id, "plan", f"Company focus identified: {company}.")
        try:
            db.add_event(mission_id, "collect", "Opening primary collectors.")
            documents, notes = await collect_for_mission(query, resolved, depth, focus=company)
            db.add_event(mission_id, "collect", f"Primary collection retained {len(documents)} unique records.")

            followups: list[str] = []
            if depth in {"standard", "deep"} and documents:
                followups = followup_terms(query, documents, 2 if depth == "standard" else 3)
                if followups:
                    db.add_event(mission_id, "collect", "Follow-up tasking: " + "; ".join(followups))
                    extra, extra_notes = await collect_for_mission(
                        query, resolved, depth, followups=followups, focus=company
                    )
                    notes.extend(extra_notes)
                    merged = {doc.id: doc for doc in documents}
                    for doc in extra:
                        merged.setdefault(doc.id, doc)
                    documents = list(merged.values())
                    db.add_event(mission_id, "collect", f"Merged collection holds {len(documents)} records.")

            db.save_documents(mission_id, [doc.as_dict() for doc in documents])
            db.add_event(mission_id, "verify", "Clustering accounts and checking independent publishers.")
            findings = verify(documents)
            db.save_findings(mission_id, findings)
            corroborated = sum(1 for item in findings if item["status"] == "corroborated")
            db.add_event(
                mission_id,
                "verify",
                f"{corroborated} corroborated, "
                f"{sum(1 for item in findings if item['status'] == 'contested')} contested, "
                f"{sum(1 for item in findings if item['status'] == 'single_source')} single-source.",
            )

            publishers = {doc.publisher for doc in documents}
            confidence = assessment_confidence(findings, len(publishers))
            report = write_report(
                query=query,
                domain=resolved,
                depth=depth,
                documents=documents,
                findings=findings,
                confidence=confidence,
                collector_notes=notes,
                followups=followups,
                company=company,
            )
            report_id = uuid.uuid4().hex[:12]
            db.save_report(report_id, mission_id, report["title"], report, confidence)
            db.add_event(mission_id, "report", f"Assessment {report_id} filed at {report['confidence_label']} confidence.")
            db.set_mission_status(mission_id, "complete", summary=report["bluf"])
        except Exception as exc:
            db.add_event(mission_id, "error", f"Mission failed: {type(exc).__name__}")
            db.set_mission_status(mission_id, "failed", error=type(exc).__name__)


def new_mission_id() -> str:
    return uuid.uuid4().hex[:10]
