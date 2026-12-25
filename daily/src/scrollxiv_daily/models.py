"""The paper record used inside the job, and its shape on the wire (PaperIn in docs/CONTRACTS.md)."""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

_ID = re.compile(r"^(\d{4}\.\d{4,5}|[a-z][a-z-]*(?:\.[A-Z]{2})?/\d{7})(?:v(\d+))?$")
_REPO_PATH = re.compile(r"^/([A-Za-z0-9_-][\w.-]*)/([\w.-]+)")


@dataclass
class Paper:
    id: str
    title: str
    abstract: str
    published_at: str
    authors: list[str] = field(default_factory=list)
    featured_at: str | None = None  # when Hugging Face featured it, often days after published_at
    version: int | None = None
    code_url: str | None = None
    votes: int | None = None
    comments: int | None = None
    stars: int | None = None
    categories: list[str] = field(default_factory=list)  # arXiv categories, main one first
    # Filled in by the pipeline
    summary: str = ""
    topics: list[str] = field(default_factory=list)
    embedding: str | None = None
    similar: list[tuple[str, float]] = field(default_factory=list)

    @property
    def fresh_date(self) -> str:
        return max(self.published_at, self.featured_at or "")

    def wire(self) -> dict:
        """PaperIn. Unknown values are left out, so the worker keeps what it already has."""
        from .text import clean_latex

        out = {
            "id": self.id,
            "title": clean_latex(self.title),
            "authors": self.authors,
            "abstract": self.abstract,
            "published_at": self.published_at,
        }
        optional = {
            "version": self.version,
            "summary": self.summary or None,
            "topics": self.topics or None,
            "code_url": self.code_url,
            "embedding": self.embedding,
            "votes": self.votes,
            "featured_at": self.featured_at,
            "comments": self.comments,
            "stars": self.stars,
            "similar": [[i, s] for i, s in self.similar] or None,
        }
        return out | {k: v for k, v in optional.items() if v is not None}


def split_id(raw: str) -> tuple[str, int | None] | None:
    """'2412.00001v2' or an arXiv URL -> ('2412.00001', 2). None when it is not an arXiv id."""
    raw = re.sub(r"^https?://[^/]+/(?:abs|pdf)/", "", raw.strip())
    match = _ID.match(raw)
    if not match:
        return None
    return match[1], int(match[2]) if match[2] else None


def iso_utc(raw: str) -> str:
    """Any ISO date to '2026-12-24T19:00:00Z'. Raises ValueError on nonsense."""
    when = datetime.fromisoformat(raw)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def repo_url(raw: str | None) -> str | None:
    """A clean https://github.com/owner/name link, or None. Anything else is dropped: it becomes a link."""
    if not raw:
        return None
    try:
        parts = urlsplit(raw.strip())
        host = parts.hostname
    except ValueError:
        return None
    match = _REPO_PATH.match(parts.path)
    if parts.scheme not in ("http", "https") or host not in ("github.com", "www.github.com") or not match:
        return None
    name = match[2].rstrip(".").removesuffix(".git")
    return f"https://github.com/{match[1]}/{name}" if name else None


def squash(text: str) -> str:
    return " ".join(text.split())
