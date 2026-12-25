import hashlib
import json
import re
from pathlib import Path

import httpx
import numpy as np
import pytest

from scrollxiv_daily import arxiv, topics
from scrollxiv_daily.http import Http

FIXTURES = Path(__file__).parent / "fixtures"
TOPICS_FILE = Path(__file__).parents[2] / "shared" / "topics.json"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("WORKER_TOKEN", "SCROLLXIV_API"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def arxiv_waits(monkeypatch, tmp_path):
    """The lock is in the test's own folder. Returns the waits, which take no time."""
    waits = []
    monkeypatch.setattr(arxiv, "LOCK", tmp_path / "lock" / "arxiv.lock")
    monkeypatch.setattr(arxiv, "_sleep", waits.append)
    return waits


@pytest.fixture
def rules():
    return topics.load(TOPICS_FILE)


def load(name: str):
    return json.loads((FIXTURES / name).read_text("utf-8"))


def fake_embed(texts: list[str]) -> np.ndarray:
    """Papers that share words get similar vectors. Same input, same output."""
    out = np.zeros((len(texts), 384), dtype=np.float32)
    for row, text in enumerate(texts):
        for word in re.findall(r"[a-z]{4,}", text.lower()):
            seed = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big")
            out[row] += np.random.default_rng(seed).standard_normal(384)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


class Clock:
    """Time that only moves when somebody sleeps."""

    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def fake_http(clock):
    """Builds an Http whose replies come from a function, with no real waiting."""

    def build(handler, **options):
        return Http(transport=httpx.MockTransport(handler), sleep=clock.sleep, clock=clock, **options)

    return build
