"""The whole run: collect, merge, embed, tag, summarise, find similar."""

import logging
from collections.abc import Callable, Iterable
from datetime import date

import numpy as np

from . import topics as topic_rules
from .embed import quantise, to_base64
from .models import Paper
from .store import Store, text_key
from .text import summarise

log = logging.getLogger(__name__)

Embed = Callable[[list[str]], np.ndarray]


def merge(hugging_face: Iterable[Paper], arxiv: Iterable[Paper]) -> list[Paper]:
    """One record per paper. arXiv is right about the paper, Hugging Face about the attention."""
    out: dict[str, Paper] = {}
    for paper in hugging_face:
        old = out.get(paper.id)
        if old is None:
            out[paper.id] = paper
            continue
        # The same paper from two lists: counts and dates only grow, so the larger one is newer
        for name in ("votes", "comments", "stars", "featured_at"):
            values = [v for v in (getattr(old, name), getattr(paper, name)) if v is not None]
            setattr(old, name, max(values, default=None))
        old.code_url = old.code_url or paper.code_url
    for paper in arxiv:
        old = out.get(paper.id)
        if old is None:
            out[paper.id] = paper
            continue
        if old is paper or old.categories:
            continue
        paper.votes, paper.comments, paper.stars = old.votes, old.comments, old.stars
        paper.featured_at = old.featured_at
        paper.code_url = old.code_url or paper.code_url
        paper.authors = paper.authors or old.authors
        out[paper.id] = paper
    return list(out.values())


def pick(papers: list[Paper], limit: int) -> list[Paper]:
    """Papers people already noticed first, then the newest. Keeps a run inside the free write limit."""
    ranked = sorted(papers, key=lambda p: (p.votes is not None, p.fresh_date, p.id), reverse=True)
    if len(ranked) > limit:
        log.info("Keeping %d of %d papers", limit, len(ranked))
    return ranked[:limit]


def embed_all(papers: list[Paper], store: Store, embed: Embed, today: date) -> np.ndarray:
    texts = [f"{p.title}. {p.abstract}" for p in papers]
    keys = [text_key(t) for t in texts]
    missing = [n for n, p in enumerate(papers) if store.get(p.id, keys[n]) is None]
    if missing:
        fresh = quantise(embed([texts[n] for n in missing]))
        for row, n in enumerate(missing):
            store.put(papers[n].id, keys[n], fresh[row], today)
    for paper in papers:
        store.entries[paper.id].seen = today.toordinal()
    log.info("Embedded %d papers, %d came from the file", len(missing), len(papers) - len(missing))
    return np.array([store.entries[p.id].vector for p in papers], dtype=np.int8)


def enrich(
    papers: list[Paper],
    topics: list[topic_rules.Topic],
    store: Store,
    make_embedder: Callable[[], Embed],
    today: date,
) -> bool:
    """Fills summary, topics, embedding and similar. False when the model could not be used:
    the papers are then still worth sending, with keyword topics and no embedding."""
    for paper in papers:
        paper.summary = summarise(paper.abstract, paper.title)
    try:
        embed = make_embedder()
        vectors = embed_all(papers, store, embed, today)
        anchors = topic_rules.topic_vectors(topics, embed)
    except Exception:
        log.exception("Embedding failed, going on without embeddings and similar papers")
        topic_rules.tag(topics, papers, None)
        return False
    known = np.array([e.vector for e in store.entries.values()], dtype=np.float32) / 127
    topic_rules.tag(topics, papers, topic_rules.standout(vectors.astype(np.float32) / 127, anchors, known))
    near = store.similar([p.id for p in papers])
    for paper, vector in zip(papers, vectors, strict=True):
        paper.embedding = to_base64(vector)
        paper.similar = near[paper.id]
    return True
