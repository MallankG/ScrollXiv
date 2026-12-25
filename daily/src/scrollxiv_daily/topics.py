"""Up to three topics per paper, the main one first. Mixes keywords, arXiv category and meaning."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .models import Paper
from .text import clean_latex

MAX_TOPICS = 3
THRESHOLD = 1.6  # a second or third topic needs this much
MINIMUM = 1.0  # below this even the best topic is a guess, so the paper gets none
ENOUGH = 100  # papers needed before we can tell what an ordinary similarity is

# Words from topics.json that many unrelated abstracts use in passing. They count for less.
WEAK = {
    "efficient", "inference", "evaluation", "dataset", "benchmark", "image", "visual", "vision", "bias",
    "alignment", "planning", "transformer", "llm", "language model", "agent", "sparse", "theoretical",
    "convergence", "optimizer", "manipulation", "rendering", "reasoning", "reward", "safety", "physics",
    "generative model", "diffusion", "distillation", "privacy", "mesh", "speaker", "medical",
}  # fmt: skip
# Too vague even in a title
VAGUE = {"efficient", "inference", "visual", "image", "vision", "optimizer", "planning"}
# Nearly every paper evaluates something, so without a word in the title these are rarely the subject
SIDELINE = {"evaluation": 0.8}
# Categories almost every machine learning paper carries say little about its subject
BROAD = {"cs.LG", "stat.ML", "cs.CL", "cs.CV"}


@dataclass
class Topic:
    id: str
    label: str
    keywords: list[str]
    arxiv: list[str]

    def __post_init__(self):
        # From the start of a word, any ending: "tokeniz" finds "tokenization", "3d" does not find "x3d"
        self.patterns = [
            (
                re.compile(rf"(?<![A-Za-z0-9]){re.escape(k)}", re.I),
                0.5 if k in VAGUE else 1.0,  # in the title
                0.5 if k in WEAK else 1.0,  # in the abstract
            )
            for k in self.keywords
        ]


def load(path: Path) -> list[Topic]:
    return [
        Topic(t["id"], t["label"], t["keywords"], t["arxiv"]) for t in json.loads(path.read_text("utf-8"))
    ]


def topic_vectors(topics: list[Topic], embed: Callable[[list[str]], np.ndarray]) -> np.ndarray:
    return embed([f"{t.label}: {', '.join(t.keywords)}" for t in topics])


def _keywords(topic: Topic, title: str, abstract: str) -> float:
    in_title = sum(w for p, w, _ in topic.patterns if p.search(title))
    in_text = sum(w * min(len(p.findall(abstract)), 3) / 2 for p, _, w in topic.patterns)
    damp = 0.0 if in_title else SIDELINE.get(topic.id, 0.0)
    return min(in_title * 1.8, 3.0) + min(in_text, 2.5) - damp


def _category(topic: Topic, categories: list[str]) -> float:
    score = 0.0
    for place, name in enumerate(categories):
        if name in topic.arxiv:
            score = max(
                score, (0.6 if name in BROAD else 1.5) if place == 0 else (0.2 if name in BROAD else 0.8)
            )
    return score


def standout(vectors: np.ndarray, anchors: np.ndarray, known: np.ndarray) -> np.ndarray:
    """How strongly each paper points to each topic, about -2 to 3.

    Raw similarities bunch together, so a paper is compared with its other topics. Some topics are
    close to everything, so it is also compared with how close papers in general are to that topic."""
    close = vectors @ anchors.T
    row = (close - close.mean(1, keepdims=True)) / np.maximum(close.std(1, keepdims=True), 1e-6)
    if len(known) < ENOUGH:
        return row
    usual = known @ anchors.T
    column = (close - usual.mean(0)) / np.maximum(usual.std(0), 1e-6)
    return (row + column) / 2


def score(topics: list[Topic], paper: Paper, meaning: np.ndarray | None) -> np.ndarray:
    title, abstract = clean_latex(paper.title), clean_latex(paper.abstract)
    total = np.array([_keywords(t, title, abstract) + _category(t, paper.categories) for t in topics])
    return total if meaning is None else total + 1.3 * np.clip(meaning, -1.0, 2.0)


def tag(topics: list[Topic], papers: list[Paper], meaning: np.ndarray | None) -> None:
    """Sets paper.topics. Without `meaning` (see standout) it uses keywords and categories only."""
    for n, paper in enumerate(papers):
        scores = score(topics, paper, None if meaning is None else meaning[n])
        order = np.argsort(-scores, kind="stable")[:MAX_TOPICS]
        best = scores[order[0]]
        paper.topics = [
            topics[i].id
            for place, i in enumerate(order)
            if scores[i] >= (MINIMUM if place == 0 else max(THRESHOLD, 0.4 * best))
        ]
