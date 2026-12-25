"""Params that are allowed but unkind: the longest texts, one item, the most items, odd numbers, other scripts."""

from __future__ import annotations

WIDE = (
    "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW"
)


def words(n: int) -> str:
    """Real words, exactly n characters."""
    text = "Extraordinarily comprehensive representations generalise across heterogeneous distributions remarkably "
    return (text * 3)[: n - 1].rstrip() + "s"


def one_word(n: int) -> str:
    return ("Pneumonoultramicroscopicsilicovolcanoconiosis" * 4)[:n]


T70, T40, T30, T20, T14 = words(70), words(40), words(30), one_word(20), one_word(14)
JAPANESE = "注意機構だけで翻訳できるのか、それとも再帰が必要なのか"
MIXED = "Ünïcödé “naïve” café — ∑ λ → ≤ 你好 Привет"

HARD: list[tuple[str, dict]] = [
    ("HookQuestion", {"question": words(110)}),
    ("HookQuestion", {"question": "Why?"}),
    ("HookQuestion", {"question": JAPANESE, "emphasis": ["再帰"]}),
    ("HookQuestion", {"question": "🤖 Can robots 🤖 read?"}),
    (
        "HookQuestion",
        {"question": words(110), "visual": "sentence", "tokens": [T14] * 12, "focus": 11, "candidates": [0, 5, 10]},
    ),
    ("HookQuestion", {"question": "One word?", "visual": "sentence", "tokens": ["hi"]}),
    (
        "HookQuestion",
        {"question": "Same row?", "visual": "sentence", "tokens": ["a", "b", "c", "d"], "focus": 1, "candidates": [0, 3]},
    ),
    ("HookQuestion", {"question": words(110), "visual": "typing", "tokens": [T14] * 12, "label": T40}),
    ("HookQuestion", {"question": "One?", "visual": "typing", "tokens": ["I"]}),
    ("HookQuestion", {"question": words(110), "visual": "dots", "count": 240, "share": 1, "label": T40}),
    ("HookQuestion", {"question": "Few?", "visual": "dots", "count": 10, "share": 0}),
    ("TokenAttention", {"title": T70, "tokens": [T14] * 10, "focus": 9, "weights": [1e9] + [1e-9] * 9, "meaning": T20, "all_pairs": True}),
    ("TokenAttention", {"title": "Two", "tokens": ["a", "b"], "focus": 0, "weights": [0, 1], "illustrative": False}),
    ("TokenAttention", {"title": MIXED, "tokens": ["猫", "é", "Ж", "—"], "focus": 0, "weights": [1, 1, 1, 1]}),
    ("ScoresToWeights", {"title": T70, "query": T20, "items": [{"label": T20, "score": (-1) ** i * 10.0**i} for i in range(7)]}),
    ("ScoresToWeights", {"title": "One", "query": "q", "items": [{"label": "a", "score": 0}]}),
    ("ScoresToWeights", {"title": "All negative", "query": "q", "items": [{"label": "a", "score": -1e12}, {"label": "b", "score": -0.0001}]}),
    ("MatrixMultiply", {"title": T70, "left": [[-123456.789] * 4] * 4, "right": [[0.000123] * 4] * 4, "left_label": T20, "right_label": T20, "result_label": T20}),
    ("MatrixMultiply", {"title": "One", "left": [[2]], "right": [[3]], "illustrative": False}),
    ("MatrixMultiply", {"title": "Row by column", "left": [[1, 2, 3, 4]], "right": [[1], [2], [3], [4]]}),
    ("LowRank", {"title": T70, "rows": 1_000_000, "cols": 1_000_000, "rank": 1000, "big_name": T20, "left_name": T20, "right_name": T20, "big_label": T30, "small_label": T30}),
    ("LowRank", {"title": "Tall", "rows": 10_000, "cols": 20, "rank": 2}),
    ("LowRank", {"title": "Wide", "rows": 20, "cols": 10_000, "rank": 2, "illustrative": False}),
    ("NeuralNet", {"title": T70, "layers": [10] * 6, "layer_labels": [T20] * 6, "steps": ["build", "forward", "backward", "freeze", "adapters", "forward"], "notes": [T40] * 6}),
    ("NeuralNet", {"title": "Tiny", "layers": [1, 1]}),
    ("FlowDiagram", {"title": "One box", "nodes": [{"id": "a", "label": "Alone"}]}),
    ("FlowDiagram", {"title": T70, "nodes": [{"id": str(i), "label": T30, "detail": T40} for i in range(7)]}),
    (
        "FlowDiagram",
        {
            "title": "Branches and a way back",
            "nodes": [{"id": i, "label": T30, "detail": T40} for i in "abcdefghij"],
            "edges": [
                {"source": s, "target": t, "label": T20}
                for s, t in ("ab", "ac", "ad", "be", "ce", "df", "eg", "fg", "gh", "hi", "ij", "jg", "ga", "ah")
            ],
        },
    ),
    ("BarCompare", {"title": T70, "bars": [{"label": T30, "value": 10.0 ** (i * 1.6), "note": T30} for i in range(10)], "unit": T20, "callout": T70}),
    ("BarCompare", {"title": "Zero", "bars": [{"label": "none", "value": 0}]}),
    ("BarCompare", {"title": "Small", "bars": [{"label": "a", "value": 0.00012}, {"label": "b", "value": 0.5, "role": "result"}], "unit": "%"}),
    ("LinePlot", {"title": T70, "x_label": T30, "y_label": T30, "series": [{"label": T20, "points": [[x, (-10.0) ** (x % 7)] for x in range(60)]}] * 4, "marker": {"x": 59, "label": T30}, "illustrative": False}),
    ("LinePlot", {"title": "Flat", "x_label": "x", "y_label": "y", "series": [{"label": "same", "points": [[0, 5], [1, 5]]}], "illustrative": False}),
    ("LinePlot", {"title": "Large", "x_label": "x", "y_label": "y", "series": [{"label": "big", "points": [[1e9, 1e14], [2e9, 5e14]]}], "illustrative": False}),
    ("FormulaBuild", {"title": T70, "steps": [{"tex": r"\sum_{i=1}^{n} x_i^2 + " * k + r"\int_0^\infty e^{-x}\,dx", "note": T70} for k in range(5)]}),
    ("FormulaBuild", {"title": "Short", "steps": [{"tex": "x", "note": "A number"}]}),
    ("Timeline", {"title": T70, "events": [{"when": T20, "label": T40, "detail": T70}] * 10}),
    ("Timeline", {"title": T70, "events": [{"when": T20, "label": T40, "detail": T70}] * 3}),
    ("Timeline", {"title": "One", "events": [{"when": "Now", "label": "Here"}]}),
    ("BeforeAfter", {"title": T70, "before": {"label": T30, "points": [T40] * 4, "value": T20}, "after": {"label": T30, "points": [T40] * 4, "value": T20}}),
    ("BeforeAfter", {"title": "Short", "before": {"label": "a", "points": ["b"]}, "after": {"label": "c", "points": ["d"]}}),
    ("KeyNumber", {"title": T70, "value": 123456789012345, "decimals": 3, "prefix": "~US", "suffix": "tokens", "label": T70, "compare": {"value": 0.001, "label": T30}, "points": [T70]}),
    ("KeyNumber", {"title": T70, "value": 12.5, "label": T70, "points": [T70] * 3}),
    ("KeyNumber", {"title": "Minus", "value": -3, "label": "below zero"}),
    ("GridOfItems", {"title": T70, "items": [{"label": T30, "detail": T40}] * 10}),
    ("GridOfItems", {"title": "One", "items": [{"label": "Only"}]}),
    ("GridOfItems", {"title": MIXED[:40], "items": [{"label": JAPANESE[:20]}, {"label": "Привет мир", "detail": "שלום עולם"}]}),
    ("StepRace", {"title": T70, "lanes": [{"label": T30, "tokens": [T14] * 12, "chunks": [1] * 12}] * 3, "step_name": T20}),
    ("StepRace", {"title": "One", "lanes": [{"label": "a", "tokens": ["b"], "chunks": [1]}]}),
    ("ProposeVerify", {"title": T70, "prompt": [T14] * 5, "rounds": [{"draft": [T14] * 5, "accepted": 4, "correction": T14}] * 3, "drafter": T20, "checker": T20}),
    ("ProposeVerify", {"title": "Nothing kept", "prompt": ["a"], "rounds": [{"draft": ["b"], "accepted": 0}]}),
    ("EndCard", {"takeaway": words(160), "limits": [T70] * 3, "limits_title": T30, "paper": words(110)}),
    ("EndCard", {"takeaway": "Done."}),
]  # fmt: skip
