import numpy as np
from conftest import fake_embed

from scrollxiv_daily import topics
from scrollxiv_daily.models import Paper


def paper(title, abstract="", categories=()):
    return Paper("1", title, abstract, "2026-12-24T00:00:00Z", categories=list(categories))


def tags(rules, *args, **kwargs):
    item = paper(*args, **kwargs)
    topics.tag(rules, [item], None)
    return item.topics


def test_file_matches_what_we_expect(rules):
    assert len(rules) == 14 and all(t.id and t.label and t.keywords for t in rules)
    assert all(word in {k for t in rules for k in t.keywords} for word in topics.WEAK | topics.VAGUE)
    assert {c for t in rules for c in t.arxiv} >= topics.BROAD


def test_keywords(rules):
    assert tags(rules, "Gaussian Splatting for Fast 3D Point Cloud Rendering")[0] == "3d"
    assert tags(rules, "Humanoid Robot Locomotion")[0] == "robotics"
    assert tags(rules, "Text-to-Speech with Speaker Control")[0] == "audio"
    assert "science" in tags(rules, "Protein Folding", "We predict molecular structure of proteins.")


def test_keywords_match_from_the_start_of_a_word_only(rules):
    pattern = next(t for t in rules if t.id == "3d").patterns
    assert not any(p.search("h3d x3d nonmesh") for p, *_ in pattern)
    assert any(p.search("two meshes") for p, *_ in pattern)


def test_main_category_counts_and_broad_ones_count_less(rules):
    assert tags(rules, "A Study of Things", "", ["cs.RO"]) == ["robotics"]
    assert tags(rules, "A Study of Things", "", ["cs.LG"]) == []


def test_no_signal_means_no_topic(rules):
    assert tags(rules, "On Cheese", "Cheese is tasty.") == []


def test_at_most_three(rules):
    many = "Reinforcement learning agent for robot manipulation with 3D protein speech diffusion quantization"
    assert len(tags(rules, many)) == 3


def test_evaluation_is_not_the_main_topic_in_passing(rules):
    text = "We quantize a kv cache. Evaluation on a dataset and a benchmark shows gains."
    assert tags(rules, "Quantization of the KV Cache", text)[0] == "efficiency"
    assert tags(rules, "RoomBench: A Benchmark and Dataset")[0] == "evaluation"


def test_meaning_decides_when_there_are_no_keywords(rules):
    anchors = topics.topic_vectors(rules, fake_embed)
    want = [t.id for t in rules].index("audio")
    vectors = anchors[[want]]
    meaning = topics.standout(vectors, anchors, vectors)
    item = paper("Untitled")
    topics.tag(rules, [item], meaning)
    assert item.topics[0] == "audio"


def test_standout_cancels_a_topic_that_is_close_to_everything():
    anchors = np.eye(3, dtype=np.float32)
    rng = np.random.default_rng(0)
    known = rng.normal([0.9, 0.3, 0.3], 0.05, (200, 3)).astype(np.float32)  # topic 0 is always the closest
    mine = np.array([[0.9, 0.6, 0.3]], dtype=np.float32)
    assert topics.standout(mine, anchors, known[:5])[0].argmax() == 0  # too few papers to know
    assert topics.standout(mine, anchors, known)[0].argmax() == 1
