import base64
from datetime import date, timedelta

import numpy as np
import pytest
from conftest import fake_embed

from scrollxiv_daily.embed import quantise, to_base64
from scrollxiv_daily.store import Store

TODAY = date(2026, 12, 24)


def vectors(count, seed=0):
    raw = np.random.default_rng(seed).standard_normal((count, 384)).astype(np.float32)
    return quantise(raw / np.linalg.norm(raw, axis=1, keepdims=True))


def fill(store, count, today=TODAY, prefix="p"):
    for n, row in enumerate(vectors(count)):
        store.put(f"{prefix}{n}", f"k{n}", row, today)


def test_quantised_vectors_survive_the_wire():
    exact = fake_embed(["robots walk over grass", "speech models listen to people"])
    rows = [np.frombuffer(base64.b64decode(to_base64(r)), dtype=np.int8) for r in quantise(exact)]
    assert all(r.shape == (384,) for r in rows)
    for row, original in zip(rows, exact, strict=True):
        assert row @ original / np.linalg.norm(row.astype(float)) > 0.998
    with pytest.raises(ValueError):
        to_base64(exact[0])


def test_save_and_load(tmp_path):
    store = Store(tmp_path / "e.npz")
    fill(store, 5)
    store.mark_sent(["p1", "unknown"])
    store.save(TODAY)
    again = Store(tmp_path / "e.npz")
    again.load()
    assert again.entries.keys() == store.entries.keys()
    assert (again.get("p3", "k3") == vectors(5)[3]).all()
    assert again.get("p3", "other text") is None and again.get("p9", "k9") is None
    assert [i for i, e in again.entries.items() if e.sent] == ["p1"]


def test_empty_store_round_trip(tmp_path):
    Store(tmp_path / "e.npz").save(TODAY)
    store = Store(tmp_path / "e.npz")
    store.load()
    assert store.entries == {}


@pytest.mark.parametrize("damage", [b"", b"not a zip", None])
def test_damaged_file_starts_fresh(tmp_path, damage):
    path = tmp_path / "e.npz"
    store = Store(path)
    fill(store, 5)
    store.save(TODAY)
    path.write_bytes(path.read_bytes()[:-200] if damage is None else damage)
    store.load()
    assert store.entries == {}


def test_another_model_starts_fresh(tmp_path, monkeypatch):
    store = Store(tmp_path / "e.npz")
    fill(store, 2)
    store.save(TODAY)
    monkeypatch.setattr("scrollxiv_daily.store.FORMAT", "2:other")
    store.load()
    assert store.entries == {}


def test_size_is_bounded_and_old_entries_go_first(tmp_path):
    store = Store(tmp_path / "e.npz", max_entries=6, max_age_days=30)
    fill(store, 4, TODAY - timedelta(days=31), "expired")
    fill(store, 4, TODAY - timedelta(days=5), "older")
    fill(store, 4, TODAY, "new")
    store.save(TODAY)
    assert set(store.entries) == {"new0", "new1", "new2", "new3", "older0", "older1"}


def test_similar_matches_a_plain_calculation():
    store = Store(None)
    fill(store, 300)
    near = store.similar([f"p{n}" for n in range(300)], least=-1)
    exact = vectors(300).astype(float)
    exact /= np.linalg.norm(exact, axis=1, keepdims=True)
    for n in (0, 255, 256, 299):
        scores = exact @ exact[n]
        scores[n] = -9
        want = np.argsort(-scores)[:20]
        assert [i for i, _ in near[f"p{n}"]] == [f"p{j}" for j in want]
        assert near[f"p{n}"][0][1] == pytest.approx(scores[want[0]], abs=1e-3)


def test_similar_leaves_out_weak_matches():
    store = Store(None)
    angles = {"me": 1.0, "near": 0.85, "edge": 0.81, "weak": 0.79, "far": 0.1}
    for name, cosine in angles.items():
        row = np.zeros((1, 384), dtype=np.float32)
        row[0, :2] = cosine, np.sqrt(1 - cosine**2)
        store.put(name, name, quantise(row)[0], TODAY)
    store.mark_sent(list(angles))
    assert [i for i, _ in store.similar(["me"])["me"]] == ["near", "edge"]


def test_similar_only_uses_papers_the_worker_can_know():
    store = Store(None)
    fill(store, 4)
    store.mark_sent(["p2"])
    assert {i for i, _ in store.similar(["p0", "p1"], least=-1)["p0"]} == {"p1", "p2"}
    alone = Store(None)
    fill(alone, 1)
    assert alone.similar(["p0"]) == {"p0": []}
