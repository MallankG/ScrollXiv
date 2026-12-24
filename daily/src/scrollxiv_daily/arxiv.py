"""The newest arXiv papers in our categories. At most one request every 3 seconds, one connection."""

import fcntl
import logging
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

from .cache import RawCache
from .http import Http, HttpError
from .models import Paper, iso_utc, repo_url, split_id, squash

log = logging.getLogger(__name__)

BASE = "https://export.arxiv.org/api/query"
PAUSE = 3.1  # seconds between requests, arXiv asks for 3
PAGE = 200
# The video generator uses the same file, see Throttle in generator/scrollxiv_gen/pipeline/fetch.py
LOCK = Path.home() / ".cache" / "scrollxiv" / "arxiv.lock"
_sleep = time.sleep
_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "x": "http://arxiv.org/schemas/atom",
    "o": "http://a9.com/-/spec/opensearch/1.1/",
}
_GITHUB = re.compile(r"https?://(?:www\.)?github\.com/[\w.-]+/[\w.-]+")


class ArxivError(ValueError):
    pass


def parse(body: bytes) -> tuple[list[Paper], int]:
    """The papers on this page, and how many results there are in total."""
    try:
        root = ET.fromstring(body)  # noqa: S314  # fixed https host, and expat limits entity expansion
    except ET.ParseError as error:
        raise ArxivError(f"not XML: {error}") from error
    papers = []
    for entry in root.findall("a:entry", _NS):
        link = entry.findtext("a:id", "", _NS)
        if "/api/errors" in link:
            raise ArxivError(squash(entry.findtext("a:summary", "unknown error", _NS)))
        found = split_id(link)
        title = squash(entry.findtext("a:title", "", _NS))
        abstract = squash(entry.findtext("a:summary", "", _NS))
        try:
            published = iso_utc(entry.findtext("a:published", "", _NS))
        except ValueError:
            continue
        if not found or not title or not abstract:
            continue
        main = entry.find("x:primary_category", _NS)
        categories = [main.get("term", "")] if main is not None else []
        categories += [c.get("term", "") for c in entry.findall("a:category", _NS)]
        github = _GITHUB.search(f"{abstract} {entry.findtext('x:comment', '', _NS)}")
        papers.append(
            Paper(
                id=found[0],
                version=found[1],
                title=title,
                abstract=abstract,
                published_at=published,
                authors=[squash(n.text or "") for n in entry.findall("a:author/a:name", _NS) if n.text],
                categories=list(dict.fromkeys(c for c in categories if c)),
                code_url=repo_url(github[0]) if github else None,
            )
        )
    total = root.findtext("o:totalResults", "", _NS).strip()
    return papers, int(total) if total.isdigit() else len(papers)


def query_url(categories: list[str], today: date, days: int, start: int, size: int, base: str) -> str:
    # Whole days, so every run on the same day has the same key in the raw cache
    window = f"[{today - timedelta(days=days):%Y%m%d}0000 TO {today:%Y%m%d}2359]"
    wanted = " OR ".join(f"cat:{c}" for c in categories)
    return f"{base}?" + urlencode(
        {
            "search_query": f"({wanted}) AND submittedDate:{window}",
            "sortBy": "submittedDate",
            "sortOrder": "descending",
            "start": start,
            "max_results": size,
        }
    )


@contextmanager
def _turn() -> Iterator[None]:
    """Only one program on this computer asks arXiv at a time, 3 seconds after the last one finished."""
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)  # held until the file is closed
        f.seek(0)
        try:
            last = float(f.read() or 0)
        except ValueError:
            last = 0.0
        wait = min(last + PAUSE - time.time(), PAUSE)
        if wait > 0:
            _sleep(wait)
        try:
            yield
        finally:
            f.seek(0)
            f.truncate()
            f.write(str(time.time()))
            f.flush()


def _page(http: Http, cache: RawCache, url: str, start: int) -> tuple[list[Paper], int]:
    body = cache.get(url)
    if body is not None:
        return parse(body)
    for _ in range(3):
        with _turn():
            body = http.request("GET", url).content
        found, total = parse(body)
        if found or start >= total:
            cache.put(url, body)
            return found, total
        log.warning("arXiv: empty page although it reports %d papers, asking again", total)
    raise ArxivError("kept sending empty pages")


def fetch(
    http: Http, cache: RawCache, categories: list[str], today: date, days: int, limit: int, base: str
) -> list[Paper]:
    """Newest first, up to `limit`. Keeps the earlier pages when a later one fails."""
    papers: list[Paper] = []
    for start in range(0, limit, PAGE):
        size = min(PAGE, limit - start)
        try:
            found, total = _page(http, cache, query_url(categories, today, days, start, size, base), start)
        except (HttpError, ArxivError) as error:
            if not papers:
                raise
            log.warning("arXiv: stopped after %d papers: %s", len(papers), error)
            break
        log.info("arXiv: %d papers from position %d of %d", len(found), start, total)
        papers += found
        if start + size >= total:
            break
    return papers
