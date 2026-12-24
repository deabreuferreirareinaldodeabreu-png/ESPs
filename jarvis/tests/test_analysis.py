from app.analysis.planner import infer_domain, query_is_safe, sanitize_query
from app.analysis.verify import verify
from app.http import _host_allowed
from app.models import Document
from app.textutil import normalize_citation
from app.reports.writer import write_report


def test_query_rejects_urls_and_markup():
    assert query_is_safe(sanitize_query("Starship flight test"))
    assert not query_is_safe(sanitize_query("https://example.com"))
    assert not query_is_safe(sanitize_query("<script>"))


def test_domain_inference_prefers_aerospace():
    assert infer_domain("NASA Artemis lunar landing", "general") == "aerospace"
    assert infer_domain("anything", "science") == "science"


def test_corroboration_requires_two_publishers():
    docs = [
        Document("OpenAI releases new reasoning model", "https://example.com/a", "Google News", "Reuters", "Model release details"),
        Document("OpenAI releases new reasoning model today", "https://example.com/b", "Bing News", "AP News", "The company released a reasoning model"),
        Document("Unrelated chip factory opens in Ohio", "https://example.com/c", "Google News", "The Verge", "Factory opening"),
    ]
    findings = verify(docs)
    corroborated = [item for item in findings if item["status"] == "corroborated"]
    assert corroborated
    assert set(corroborated[0]["publishers"]) >= {"Reuters", "AP News"}


def test_report_states_collection_limits():
    docs = [
        Document("Fusion milestone reported", "https://example.com/f", "Google News", "Nature", "Lab result"),
    ]
    findings = verify(docs)
    report = write_report(
        query="fusion milestone",
        domain="science",
        depth="standard",
        documents=docs,
        findings=findings,
        confidence=0.4,
        collector_notes=["Nature: 1 records"],
        followups=[],
        company=None,
    )
    assert "provisional" in report["bluf"]
    assert any("Paywalled" in gap for gap in report["gaps"])


def test_syndicated_publisher_collapses_to_origin():
    title, publisher = normalize_citation(
        "Anthropic stock jumps - MarketWatch",
        "MarketWatch on MSN",
    )
    assert title == "Anthropic stock jumps"
    assert publisher == "MarketWatch"
    title, publisher = normalize_citation(
        "Better AI Stock: Nvidia vs. Anthropic - The Motley Fool",
        "Nasdaq",
    )
    assert publisher == "The Motley Fool"


def test_allowlist_blocks_arbitrary_hosts():
    assert _host_allowed("https://en.wikipedia.org/wiki/OpenAI")
    assert not _host_allowed("https://example.com/secret")
    assert not _host_allowed("http://127.0.0.1/")
