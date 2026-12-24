"""Real Hugging Face, real model. Skip with: pytest -m "not network"."""

from datetime import UTC, datetime

import numpy as np
import pytest
from conftest import load

from scrollxiv_daily import huggingface, pipeline
from scrollxiv_daily.cache import RawCache
from scrollxiv_daily.embed import Embedder
from scrollxiv_daily.http import Http
from scrollxiv_daily.store import Store


@pytest.mark.network
def test_real_papers_and_real_model(tmp_path, rules, monkeypatch):
    monkeypatch.setenv("HF_HUB_DISABLE_XET", "1")
    embed = Embedder()

    # Same vectors as sentence-transformers, including a text longer than 512 tokens can hold
    reference = load("reference_vectors.json")
    ours = embed([r["text"] for r in reference])
    theirs = np.array([r["vector"] for r in reference], dtype=np.float32)
    assert (ours * theirs).sum(axis=1).min() > 0.9999

    today = datetime.now(UTC).date()
    with Http(pause=1.0, follow_redirects=True) as http:
        papers = pipeline.merge(huggingface.fetch(http, RawCache(tmp_path), today, 0, huggingface.BASE), [])
    assert len(papers) >= 20
    papers = papers[:24]
    assert pipeline.enrich(papers, rules, Store(None), lambda: embed, today)
    assert all(p.summary and p.embedding for p in papers)
    assert any(p.featured_at for p in papers)
    assert any(p.similar for p in papers)
    assert sum(bool(p.topics) for p in papers) >= 20
    assert any(p.votes for p in papers)

    # Related topics are closer than unrelated ones
    a, b, c = embed(
        ["Humanoid robot walking", "Legged robot locomotion control", "Protein structure prediction"]
    )
    assert a @ b > a @ c + 0.1
