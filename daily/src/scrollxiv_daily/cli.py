"""python -m scrollxiv_daily run"""

import argparse
import json
import logging
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import arxiv, huggingface, pipeline, topics, worker
from .cache import RawCache, write_atomic
from .http import Http
from .store import Store

log = logging.getLogger("scrollxiv_daily")

HERE = Path(__file__).resolve()
DEFAULT_TOPICS = HERE.parents[3] / "shared" / "topics.json"
DEFAULT_CACHE = HERE.parents[2] / ".cache"


def _count(low: int, high: int):
    def parse(raw: str) -> int:
        value = int(raw)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be from {low} to {high}")
        return value

    return parse


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="scrollxiv_daily", description=__doc__)
    run = top.add_subparsers(dest="command", required=True).add_parser(
        "run", help="collect papers and send them to the worker"
    )
    run.add_argument(
        "--api", default=os.environ.get("SCROLLXIV_API"), help="worker address (or SCROLLXIV_API)"
    )
    run.add_argument("--dry-run", action="store_true", help="send nothing, write the result instead")
    run.add_argument("--out", type=Path, help="file for --dry-run (default: standard output)")
    run.add_argument("--days", type=_count(1, 30), default=7, help="how many days back to look (default 7)")
    run.add_argument("--max-papers", type=_count(1, 3000), default=1000, help="most papers per run")
    run.add_argument(
        "--arxiv-max", type=_count(0, 2000), default=600, help="most arXiv papers, 0 skips arXiv"
    )
    run.add_argument("--topics", type=Path, default=DEFAULT_TOPICS)
    run.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    run.add_argument("-v", "--verbose", action="store_true")
    return top


def _address(raw: str | None) -> str:
    """The token goes to this address, so it must be https (plain http only on this computer)."""
    parts = urlsplit(raw or "")
    local = parts.hostname in ("localhost", "127.0.0.1", "::1")
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise ValueError("--api or SCROLLXIV_API must be an https address")
    return raw.rstrip("/")


def _embedder():
    from .embed import Embedder

    return Embedder()


def collect(cache: RawCache, categories: list[str], today, days: int, arxiv_max: int, http_options: dict):
    """Both sources. Either may fail; the run goes on with the other."""
    found: dict[str, list] = {"hf": [], "arxiv": []}
    try:
        options = {"token": os.environ.get("HF_TOKEN"), "pause": 1.0, "follow_redirects": True}
        with Http(**(options | http_options)) as http:
            found["hf"] = huggingface.fetch(http, cache, today, days, huggingface.BASE)
    except Exception as error:
        log.error("Hugging Face gave nothing: %s", error, exc_info=log.isEnabledFor(logging.DEBUG))
    if arxiv_max:
        try:
            options = {"pause": arxiv.PAUSE, "base_delay": 5.0, "follow_redirects": True}
            with Http(**(options | http_options)) as http:
                found["arxiv"] = arxiv.fetch(http, cache, categories, today, days, arxiv_max, arxiv.BASE)
        except Exception as error:
            log.error("arXiv gave nothing: %s", error, exc_info=log.isEnabledFor(logging.DEBUG))
    return found["hf"], found["arxiv"]


def run(args: argparse.Namespace, make_embedder=_embedder, http_options: dict | None = None) -> int:
    started = time.monotonic()
    token, api = os.environ.get("WORKER_TOKEN"), None
    if not args.dry_run:
        try:
            api = _address(args.api)
        except ValueError as error:
            log.error("%s", error)
            return 2
        if not token:
            log.error("WORKER_TOKEN is not set")
            return 2
    http_options = http_options or {}
    today = datetime.now(UTC).date()
    rules = topics.load(args.topics)
    categories = sorted({c for t in rules for c in t.arxiv})
    raw = RawCache(args.cache_dir / "raw")
    raw.prune()
    store = Store(args.cache_dir / "embeddings.npz")
    store.load()

    from_hf, from_arxiv = collect(raw, categories, today, args.days, args.arxiv_max, http_options)
    papers = pipeline.pick(pipeline.merge(from_hf, from_arxiv), args.max_papers)
    if not papers:
        log.error("No papers were found, nothing to send")
        return 1
    log.info("%d papers after merging", len(papers))
    embedded = pipeline.enrich(papers, rules, store, make_embedder, today)
    if embedded:
        store.save(today)
    wire = [p.wire() for p in papers]

    if args.dry_run:
        text = json.dumps({"papers": wire}, ensure_ascii=False, indent=1)
        if args.out:
            write_atomic(args.out.resolve(), text.encode())
        else:
            print(text)
        log.info("Dry run: %d papers, nothing sent, %.1fs", len(wire), time.monotonic() - started)
        return 0

    with Http(token=token, **http_options) as http:
        sent = worker.send(http, api, wire)
        if not sent.ids:
            log.error("Nothing could be sent")
            return 1
        if embedded:
            store.mark_sent(sent.ids)
            store.save(today)
        refreshed = worker.refresh(http, api)
    log.info(
        "Done in %.1fs: %d sent, %d refused, %d not sent, refresh %s",
        time.monotonic() - started,
        len(sent.ids),
        len(sent.refused),
        sent.failed,
        "ok" if refreshed else "failed",
    )
    return 0


class HideTokens(logging.Formatter):
    """Last line of defence: no token reaches the log, even inside an error reply or a traceback."""

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for name in ("WORKER_TOKEN", "HF_TOKEN"):
            if secret := os.environ.get(name):
                text = text.replace(secret, "***")
        return text


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(HideTokens("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    log.parent.setLevel(logging.INFO)
    logging.getLogger("scrollxiv_daily").setLevel(logging.DEBUG if args.verbose else logging.INFO)
    for noisy in ("httpx", "httpcore", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return run(args)
