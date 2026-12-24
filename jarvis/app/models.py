"""Document records exchanged between collectors and analysis."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app.textutil import clean_text, normalize_citation, safe_http_url, stable_id


@dataclass
class Document:
    title: str
    url: str
    source: str
    publisher: str
    snippet: str = ""
    published_at: str | None = None
    desk: str = "general"
    collector: str = ""
    id: str = field(default="")

    def __post_init__(self) -> None:
        self.title, self.publisher = normalize_citation(self.title, self.publisher or self.source)
        self.snippet = clean_text(self.snippet, 500)
        if not self.publisher:
            self.publisher = self.source
        safe = safe_http_url(self.url)
        self.url = safe or ""
        if not self.id:
            self.id = stable_id(self.url or self.title, self.publisher, self.title)

    def as_dict(self) -> dict:
        return asdict(self)
