from datetime import date

import numpy as np
from conftest import FIXTURES, fake_embed

from scrollxiv_daily import arxiv, huggingface, pipeline
from scrollxiv_daily.models import Paper
from scrollxiv_daily.store import Store

TODAY = date(2026, 12, 24)


def paper(paper_id, **more):
    base = {
        "title": f"T {paper_id}",
        "abstract": "We propose a thing.",
        "published_at": "2026-12-20T00:00:00Z",
    }
    return Paper(paper_id, **(base | more))


def recorded():
    day = huggingface.parse((FIXTURES / "hf_day.json").read_bytes())
    trending = huggingface.parse((FIXTURES / "hf_trending.json").read_bytes())
    return day + trending, arxiv.parse((FIXTURES / "arxiv.xml").read_bytes())[0]


def test_merge_recorded_sources():
    from_hf, from_arxiv = recorded()
    merged = pipeline.merge(from_hf, from_arxiv)
    ids = [p.id for p in merged]
    assert len(ids) == len(set(ids)) == len({p.id for p in from_hf} | {p.id for p in from_arxiv})
    both = next(p for p in merged if p.id == "2612.37874")
    assert both.categories == ["cs.LG", "cs.NE"] and both.version == 1  # from arXiv
    assert both.published_at == "2026-12-22T11:03:10Z"
    assert both.votes == 1 and both.stars == 1  # from Hugging Face
    assert both.code_url == "https://github.com/Idriss-Malek/NCACO"


def test_merge_keeps_the_larger_count():
    merged = pipeline.merge([paper("1", votes=5, stars=None), paper("1", votes=9, stars=3, comments=0)], [])
    assert [(p.votes, p.stars, p.comments) for p in merged] == [(9, 3, 0)]


def test_pick_prefers_noticed_papers_then_new_ones():
    papers = [
        paper("old"),
        paper("new", published_at="2026-12-24T00:00:00Z"),
        paper("noticed", votes=0, published_at="2020-01-01T00:00:00Z"),
    ]
    assert [p.id for p in pipeline.pick(papers, 2)] == ["noticed", "new"]


def test_enrich_and_wire_format(rules):
    papers = pipeline.merge(*recorded())
    store = Store(None)
    assert pipeline.enrich(papers, rules, store, lambda: fake_embed, TODAY)
    known, topic_ids = {p.id for p in papers}, {t.id for t in rules}
    allowed = {
        "id", "version", "title", "authors", "abstract", "summary", "topics", "license", "code_url",
        "published_at", "embedding", "votes", "comments", "stars", "similar",
    }  # fmt: skip
    for item in papers:
        wire = item.wire()
        assert wire.keys() <= allowed and None not in wire.values()
        assert len(wire["embedding"]) == 512 and wire["summary"]
        assert set(wire.get("topics", [])) <= topic_ids
        assert len(wire["similar"]) == 20
        ids, scores = zip(*wire["similar"], strict=True)
        assert item.id not in ids and set(ids) <= known and len(set(ids)) == 20
        assert list(scores) == sorted(scores, reverse=True) and scores[0] <= 1


def test_second_run_embeds_only_new_or_changed_text(rules):
    calls = []

    def embed(texts):
        calls.append(len(texts))
        return fake_embed(texts)

    store = Store(None)
    pipeline.embed_all([paper("1"), paper("2")], store, embed, TODAY)
    pipeline.embed_all([paper("1"), paper("2", abstract="New text."), paper("3")], store, embed, TODAY)
    pipeline.embed_all([paper("1")], store, embed, TODAY)
    assert calls == [2, 2]


def test_broken_model_still_gives_sendable_papers(rules):
    def broken():
        raise OSError("model could not be downloaded")

    papers = [paper("1", title="Humanoid Robot Locomotion"), paper("2")]
    assert not pipeline.enrich(papers, rules, Store(None), broken, TODAY)
    wire = papers[0].wire()
    assert wire["topics"] == ["robotics"] and wire["summary"]
    assert "embedding" not in wire and "similar" not in wire


def test_embedding_input_is_title_then_abstract(rules):
    seen = []

    def embed(texts):
        seen.extend(texts)
        return np.ones((len(texts), 384), dtype=np.float32) / np.sqrt(384)

    pipeline.embed_all([paper("1", title="Title", abstract="Abstract.")], Store(None), embed, TODAY)
    assert seen == ["Title. Abstract."]
