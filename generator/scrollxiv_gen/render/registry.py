"""The list of templates a model can choose from: what each is for, and a working example."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .params import MODELS


@dataclass(frozen=True)
class TemplateInfo:
    name: str
    description: str  # what it shows, and what happens beat by beat
    params_schema: dict[str, Any]
    example: dict[str, Any]
    beats: int  # the number of sentences that suits the example


def _t(name: str, beats: int, description: str, example: dict[str, Any]) -> TemplateInfo:
    return TemplateInfo(name, description, MODELS[name].model_json_schema(), example, beats)


TEMPLATES: dict[str, TemplateInfo] = {
    t.name: t
    for t in (
        _t(
            "HookQuestion",
            3,
            "Opening scene. The question is on screen from the start. Beat 1: the visual builds. "
            "Beat 2: it shows the puzzle. Beat 3: the key words light up. Also used as the cover image, so keep the question short.",
            {
                "question": "How does a machine know what “it” means?",
                "emphasis": ["“it”"],
                "visual": "sentence",
                "tokens": ["The", "robot", "dropped", "the", "cup", "because", "it", "was", "wet"],
                "focus": 6,
                "candidates": [1, 4],
            },
        ),
        _t(
            "TokenAttention",
            4,
            "One word looks at all the others. Beat 1: the words. Beat 2: lines reach every word. "
            "Beat 3: lines grow or fade with their weight. Beat 4: meaning flows back into the word. "
            "With all_pairs, one more beat: every word does it at once.",
            {
                "title": "Every word looks at every other word",
                "tokens": ["robot", "dropped", "cup", "because", "it", "was", "wet"],
                "focus": 4,
                "weights": [12, 6, 58, 3, 8, 3, 10],
                "meaning": "the cup",
            },
        ),
        _t(
            "ScoresToWeights",
            3,
            "Scores become shares that add up to 100% (softmax). Beat 1: the query is compared with "
            "each item. Beat 2: raw scores. Beat 3: scores turn into shares and the winner stands out.",
            {
                "title": "Scores become attention",
                "query": "it",
                "items": [
                    {"label": "robot", "score": 1.2},
                    {"label": "cup", "score": 3.1},
                    {"label": "because", "score": -0.6},
                ],
            },
        ),
        _t(
            "MatrixMultiply",
            3,
            "Real matrix multiplication with small numbers. Beat 1: the two matrices. Beat 2: one row "
            "times one column gives one cell. Beat 3: the rest fills in.",
            {
                "title": "One row times one column",
                "left": [[1, 2], [0, 1]],
                "right": [[3, 1], [1, 2]],
                "left_label": "queries",
                "right_label": "keys",
                "result_label": "scores",
            },
        ),
        _t(
            "LowRank",
            4,
            "A huge matrix stays fixed while two thin ones carry the change. Beat 1: the big matrix. "
            "Beat 2: the thin pair. Beat 3: multiplied, they have the same shape and are added. "
            "Beat 4: the counts are compared.",
            {"title": "Two thin matrices do the learning", "rows": 1000, "cols": 1000, "rank": 4},
        ),
        _t(
            "NeuralNet",
            3,
            "A network of layers. Each entry of `steps` is one visual step: build, forward (signals run "
            "through), backward (corrections run back), freeze, adapters (small trainable parts).",
            {
                "title": "Training changes every connection",
                "layers": [4, 6, 6, 3],
                "layer_labels": ["input", "hidden", "hidden", "output"],
                "steps": ["build", "forward", "backward"],
            },
        ),
        _t(
            "FlowDiagram",
            3,
            "Boxes joined by arrows, top to bottom. Each beat reveals the next boxes, then a signal "
            "runs along the whole path. List nodes in reading order.",
            {
                "title": "From question to answer",
                "nodes": [
                    {"id": "q", "label": "Question"},
                    {"id": "s", "label": "Search", "detail": "find useful pages", "role": "compare"},
                    {"id": "m", "label": "Model", "detail": "reads them", "role": "math"},
                    {"id": "a", "label": "Answer", "role": "result"},
                ],
                "edges": [
                    {"source": "q", "target": "s"},
                    {"source": "s", "target": "m"},
                    {"source": "m", "target": "a"},
                ],
            },
        ),
        _t(
            "BarCompare",
            3,
            "Bars that grow while their numbers count up, one or more per beat, then a conclusion. "
            "Use role result for the paper's method and compare for the others.",
            {
                "title": "Translation quality",
                "bars": [
                    {"label": "Best before", "value": 26.4, "role": "compare"},
                    {"label": "This paper", "value": 28.4, "role": "result"},
                ],
                "unit": "BLEU",
                "decimals": 1,
                "callout": "Higher is better",
            },
        ),
        _t(
            "LinePlot",
            3,
            "Curves drawn one after another on labelled axes, with an optional marker line at the end.",
            {
                "title": "Longer training, smaller error",
                "x_label": "training time",
                "y_label": "error",
                "series": [
                    {"label": "old", "points": [[0, 9], [1, 7], [2, 6], [3, 5.5]], "role": "compare"},
                    {"label": "new", "points": [[0, 9], [1, 4], [2, 2.4], [3, 2]], "role": "result"},
                ],
                "marker": {"x": 1, "label": "already ahead"},
            },
        ),
        _t(
            "FormulaBuild",
            3,
            "A formula that grows. Each step is the whole formula so far plus a plain-word note. "
            "One step per beat works best.",
            {
                "title": "Attention in one line",
                "steps": [
                    {"tex": r"QK^\top", "note": "Compare every question with every key"},
                    {
                        "tex": r"\mathrm{softmax}\left(\frac{QK^\top}{\sqrt{d_k}}\right)",
                        "note": "Scale, then turn scores into shares",
                    },
                    {
                        "tex": r"\mathrm{softmax}\left(\frac{QK^\top}{\sqrt{d_k}}\right)V",
                        "note": "Use the shares to mix the values",
                    },
                ],
            },
        ),
        _t(
            "Timeline",
            3,
            "Events on a vertical line, revealed in order.",
            {
                "title": "How we got here",
                "events": [
                    {"when": "First", "label": "Read one word at a time", "role": "compare"},
                    {"when": "Then", "label": "Add a little attention", "role": "math"},
                    {"when": "Now", "label": "Attention only", "role": "result"},
                ],
            },
        ),
        _t(
            "BeforeAfter",
            2,
            "Two cards. Beat 1: the old way. Beat 2: the old way dims and the new way lights up.",
            {
                "title": "What changed",
                "before": {"label": "Before", "points": ["One word at a time", "Slow to train"]},
                "after": {"label": "Now", "points": ["All words at once", "Runs in parallel"]},
            },
        ),
        _t(
            "KeyNumber",
            2,
            "One big number that counts up, with what it means and an optional older number.",
            {
                "title": "The result",
                "value": 28.4,
                "decimals": 1,
                "suffix": " BLEU",
                "label": "English to German translation",
                "points": ["Over 2 BLEU better than the best before"],
            },
        ),
        _t(
            "GridOfItems",
            3,
            "Cards that appear and light up one after another. Good for parts, uses or findings.",
            {
                "title": "What it was tested on",
                "items": [
                    {"label": "Translation", "detail": "two language pairs"},
                    {"label": "Parsing", "detail": "sentence structure", "role": "compare"},
                    {"label": "Small data", "role": "math"},
                    {"label": "Large data", "role": "result"},
                ],
            },
        ),
        _t(
            "StepRace",
            3,
            "Lanes produce the same words in a different number of steps, with a live step counter. "
            "Shows one-by-one against many-at-once. `chunks` says how many words come per step.",
            {
                "title": "Same words, fewer steps",
                "lanes": [
                    {
                        "label": "One by one",
                        "tokens": ["The", "cat", "sat", "on", "the", "mat"],
                        "chunks": [1, 1, 1, 1, 1, 1],
                        "role": "compare",
                    },
                    {
                        "label": "All at once",
                        "tokens": ["The", "cat", "sat", "on", "the", "mat"],
                        "chunks": [6],
                        "role": "result",
                    },
                ],
            },
        ),
        _t(
            "ProposeVerify",
            4,
            "A small helper drafts several words, a stronger checker tests them all together, keeps the "
            "good ones and fixes the first bad one. Each round has three steps (draft, check, keep); a last step "
            "shows the totals.",
            {
                "title": "Draft fast, check once",
                "prompt": ["The", "cat"],
                "rounds": [
                    {"draft": ["sat", "on", "a"], "accepted": 2, "correction": "the"},
                    {"draft": ["warm", "mat", "."], "accepted": 3},
                ],
            },
        ),
        _t(
            "EndCard",
            2,
            "Closing scene. Beat 1: the takeaway. Later beats: limits, one by one.",
            {
                "takeaway": "Attention alone is enough to model language",
                "emphasis": ["Attention alone"],
                "limits": ["Tested on translation and parsing"],
                "paper": "Attention Is All You Need",
            },
        ),
    )
}
