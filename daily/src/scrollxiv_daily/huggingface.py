"""Hugging Face daily papers: votes, comments and GitHub stars."""

import json
import logging
from datetime import date, timedelta

from .cache import RawCache
from .http import Http, HttpError
from .models import Paper, iso_utc, repo_url, split_id, squash

log = logging.getLogger(__name__)

BASE = "https://huggingface.co/api/daily_papers"
LIMIT = 100


def _count(value) -> int | None:
    return max(0, value) if isinstance(value, int) and not isinstance(value, bool) else None


def _date(value) -> str | None:
    try:
        return iso_utc(value)
    except (TypeError, ValueError):
        return None


def parse(body: bytes) -> list[Paper]:
    items = json.loads(body)
    if not isinstance(items, list):
        raise ValueError("expected a list of papers")
    papers = []
    for item in items:
        try:
            raw = item["paper"]
            found = split_id(raw["id"])
            title, abstract = squash(raw["title"]), squash(raw["summary"])
            published = iso_utc(raw["publishedAt"])
            authors = [squash(a["name"]) for a in raw.get("authors") or [] if a.get("name")]
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            log.warning("Hugging Face: skipped a malformed paper (%s)", type(error).__name__)
            continue
        if not found or not title or not abstract:
            continue
        code = repo_url(raw.get("githubRepo"))
        papers.append(
            Paper(
                id=found[0],
                title=title,
                abstract=abstract,
                published_at=published,
                featured_at=_date(raw.get("submittedOnDailyAt")),
                authors=authors,
                code_url=code,
                votes=_count(raw.get("upvotes")),
                comments=_count(item.get("numComments")),
                stars=_count(raw.get("githubStars")) if code else None,
            )
        )
    return papers


def fetch(http: Http, cache: RawCache, today: date, days: int, base: str) -> list[Paper]:
    """One request per day plus one for trending. A bad day is skipped; all bad raises."""
    queries = [f"date={today - timedelta(days=back)}&limit={LIMIT}" for back in range(days)]
    queries.append(f"sort=trending&limit={LIMIT}")
    papers: list[Paper] = []
    failed = 0
    for query in queries:
        url = f"{base}?{query}"
        try:
            body = cache.get(url)
            fresh = body is None
            if body is None:
                body = http.request("GET", url).content
            found = parse(body)
            if fresh:
                cache.put(url, body)
        except HttpError as error:
            failed += 1
            log.warning("Hugging Face, %s: %s", query, error)
            if error.status == 429:  # already waited and retried, more requests only make it worse
                log.warning("Hugging Face is limiting us, keeping the %d papers so far", len(papers))
                failed += len(queries) - queries.index(query) - 1
                break
            continue
        except ValueError as error:
            failed += 1
            log.warning("Hugging Face, %s: unreadable reply (%s)", query, error)
            continue
        log.info("Hugging Face, %s: %d papers%s", query, len(found), "" if fresh else " (cached)")
        papers += found
    if failed == len(queries):
        raise HttpError("Hugging Face: every request failed")
    return papers
