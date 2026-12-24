"""Shared text normalization for collection, clustering, and display."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import parse_qs, urlparse

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "have", "has", "was",
    "were", "are", "been", "will", "into", "about", "after", "over", "under",
    "their", "they", "them", "its", "than", "then", "also", "more", "most",
    "new", "news", "says", "said", "could", "would", "should", "what", "when",
    "where", "which", "while", "your", "you", "our", "out", "not", "but",
    "all", "any", "can", "may", "via", "how", "why", "who", "his", "her",
    "she", "him", "had", "did", "does", "doing", "just", "than", "onto",
    "across", "amid", "among", "between", "during", "before", "being",
    "first", "last", "next", "year", "years", "week", "today", "says",
    "after", "over", "into", "from", "with", "their", "about",
}

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-]{2,}")
TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def clean_text(value: str | None, limit: int = 600) -> str:
    if not value:
        return ""
    text = unescape(TAG_RE.sub(" ", value))
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"(Article URL|Comments URL)\s*:?", "", text, flags=re.I)
    text = re.sub(r"#?\s*Comments\s*:\s*\d+", "", text, flags=re.I)
    text = re.sub(r"Points\s*:\s*\d+", "", text, flags=re.I)
    text = SPACE_RE.sub(" ", text).strip(" |")
    if len(text) > limit:
        return text[: limit - 1].rstrip() + "…"
    return text


def tokens(text: str) -> set[str]:
    return {tok for tok in TOKEN_RE.findall(text.lower()) if tok not in STOPWORDS}


def similarity(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def stable_id(*parts: str) -> str:
    raw = "|".join(parts).encode("utf-8", "replace")
    return hashlib.sha1(raw).hexdigest()[:16]


def parse_date(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    try:
        parsed = parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    except (TypeError, ValueError, IndexError):
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text.replace("Z", "+0000") if fmt.endswith("%z") else text, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        except ValueError:
            continue
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T.*", text):
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        except ValueError:
            return None
    return None


AGGREGATORS = {
    "msn", "yahoo", "yahoo finance", "nasdaq", "aol", "google news", "bing news",
    "smartnews", "newsbreak", "flipboard", "ground news",
}


def normalize_citation(title: str, publisher: str) -> tuple[str, str]:
    """Strip wire-service suffixes and collapse syndicated copies onto the originating publisher."""
    clean_title = clean_text(title, 240)
    clean_publisher = clean_text(publisher, 80)
    if clean_publisher.lower().endswith(" on msn"):
        clean_publisher = clean_publisher[: -len(" on msn")].strip()
    if " - " in clean_title:
        head, tail = clean_title.rsplit(" - ", 1)
        tail_key = tail.lower()
        publisher_key = clean_publisher.lower()
        if head and 2 <= len(tail) <= 42 and (
            tail_key == publisher_key
            or publisher_key in AGGREGATORS
            or publisher_key.endswith(tail_key)
        ):
            clean_title = head.strip()
            if publisher_key in AGGREGATORS or not clean_publisher:
                clean_publisher = tail
    return clean_title, clean_publisher or "unknown"


def publisher_from_url(url: str) -> str:
    host = urlparse(url).hostname or ""
    host = host.lower().removeprefix("www.")
    return host or "unknown"


def unwrap_bing_link(url: str) -> str:
    """Bing RSS wraps the publisher URL. Keep the publisher link for citation only."""
    parsed = urlparse(url)
    if parsed.hostname and parsed.hostname.endswith("bing.com"):
        target = parse_qs(parsed.query).get("url", [""])[0]
        if target.startswith("http://") or target.startswith("https://"):
            return target
    return url


def safe_http_url(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme in {"http", "https"} and parsed.hostname:
        return url
    return None
