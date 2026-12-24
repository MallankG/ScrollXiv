"""Pick the part of a passage that backs one spoken sentence, short enough to show as a quote.

Numbers count most, then shared words that are rare in the passage. The script uses everyday words
("delay") where papers use their own ("latency"), so a few groups of words count as the same.
Words are never changed. What is left out is marked with "…".
"""

from __future__ import annotations

import re
from bisect import bisect_right
from functools import cache
from itertools import pairwise

from .numbers import _LABELS, Evidence, claims

_COMMON = set(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "so",
        "then",
        "than",
        "that",
        "this",
        "these",
        "those",
        "there",
        "here",
        "it",
        "its",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "am",
        "do",
        "does",
        "did",
        "done",
        "has",
        "have",
        "had",
        "having",
        "will",
        "would",
        "can",
        "could",
        "may",
        "might",
        "must",
        "shall",
        "should",
        "not",
        "no",
        "nor",
        "of",
        "in",
        "on",
        "at",
        "by",
        "to",
        "from",
        "for",
        "with",
        "without",
        "into",
        "onto",
        "over",
        "under",
        "as",
        "we",
        "our",
        "us",
        "you",
        "your",
        "they",
        "their",
        "them",
        "he",
        "she",
        "his",
        "her",
        "i",
        "me",
        "my",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "any",
        "both",
        "some",
        "many",
        "most",
        "more",
        "much",
        "few",
        "other",
        "another",
        "such",
        "only",
        "own",
        "same",
        "just",
        "also",
        "very",
        "too",
        "now",
        "still",
        "even",
        "once",
        "again",
        "up",
        "down",
        "out",
        "off",
        "about",
        "above",
        "below",
        "between",
        "through",
        "during",
        "before",
        "after",
        "while",
        "because",
        "until",
        "yes",
        "one",
        "ones",
        "get",
        "gets",
        "got",
        "make",
        "makes",
        "made",
        "take",
        "takes",
        "took",
        "put",
        "puts",
        "let",
        "lets",
        "go",
        "goes",
        "went",
        "come",
        "comes",
        "keep",
        "keeps",
        "give",
        "gives",
        "say",
        "says",
        "said",
        "want",
        "need",
        "needs",
        "called",
        "call",
        "use",
        "uses",
        "used",
        "using",
        "based",
        "case",
        "way",
        "ways",
        "thing",
        "things",
        "paper",
        "authors",
        "reports",
        "shows",
        "show",
        "however",
        "thus",
        "hence",
        "therefore",
        "e.g",
        "i.e",
        "et",
        "al",
        "respectively",
        "due",
        "per",
        "via",
    ]
)

_SAME = [
    "adjust correct update retrain train learn teach tune finetune adapt trainable",
    "number weight parameter connection",
    "freeze frozen unchanged alone",
    "delay latency",
    "copy instance",
    "tiny small little thin low quick",
    "strip matrix grid decomposition",
    "guess draft completion speculative propose",
    "word token position",
    "big huge large target",
    "small efficient approximation",
    "check test evaluate verify read",
    "stay keep accept",
    "wrong reject replace fix",
    "together parallel",
    "wait sequential previous serial order step",
    "attention attend look share",
    "short less fast quick speedup acceleration accelerate faster",
    "beat improve better outperform",
    "score bleu point",
    "identical exact same unchanged",
    "sentence sequence text input",
    "drop dispense eschew remove",
    "only solely entirely",
    "poor well bad good quality",
    "add inject sum additional",
    "merge combine",
    "tested experiment applied",
    "speed fast slow time",
    "cost expensive",
    "probability distribution odds",
    "recurrent recurrence rnn",
    "column row vector",
    "simple low intrinsic rank",
    "hypothesize bet assume",
    "scale divide",
    "question query",
    "match compatibility dot",
    "mix sum",
]


@cache
def _stem(word: str) -> str:
    for end in (
        "able",
        "ization",
        "ations",
        "ation",
        "ingly",
        "ing",
        "ions",
        "ion",
        "ies",
        "ed",
        "ely",
        "ly",
        "es",
        "s",
    ):
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[: -len(end)] + ("y" if end == "ies" else "")
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "sl":  # dropped, running
        word = word[:-1]
    return word.rstrip("e") if len(word) > 4 else word


_GROUPS: dict[str, set[int]] = {}
for _n, _line in enumerate(_SAME):
    for _w in _line.split():
        _GROUPS.setdefault(_stem(_w), set()).add(_n)


_AT_ONCE = re.compile(
    r"\bat (?:the same time|once)\b|\bside by side\b|\b(?:parallel|simultaneous|concurrent)\w*", re.I
)
_BEFORE = re.compile(r"\bpre-?train\w*|\balready trained\b", re.I)
_IF = re.compile(r"\bif\b|\bdepend\w*(?= on how)", re.I)
_ALL = re.compile(r"\b(?:every|all|each|full|whole|entire)\b", re.I)


def _words(text: str) -> list[tuple[str, int, int]]:
    """(stem, start, end) of the words that carry meaning."""
    out = []
    for stem, pattern in (("parallel", _AT_ONCE), ("all", _ALL), ("pretrain", _BEFORE), ("if", _IF)):
        out += [(stem, m.start(), m.end()) for m in pattern.finditer(text)]
        text = pattern.sub(lambda m: " " * len(m[0]), text)
    out += [("add", m.start(), m.end()) for m in re.finditer(r"(?<= )\+(?= )", text)]
    for m in re.finditer(r"[^\W\d_]+(?:['’][a-z]+)?", text):
        word = re.sub(r"['’].*", "", m[0].lower())
        if len(m[0]) == 1 and m[0].isupper() and re.search(r"[a-z,] $", text[: m.start()]):
            out.append((m[0], m.start(), m.end()))  # "called B and A"
        elif word not in _COMMON and len(word) > 1:
            out.append((_stem(word), m.start(), m.end()))
    return sorted(out, key=lambda w: w[1])


# --- where a quote may start and end -----------------------------------------

_SENTENCE = re.compile(r"(?<=[.!?])[\"”’)]*\s+(?=[\"“‘(\[$…]*[A-Z0-9$…])")
_SHORT_FORM = re.compile(
    r"(?:\b(?:e\.g|i\.e|et al|cf|vs|resp|approx|Fig|Figs|Eq|Eqs|Sec|Tab|Ref|No|Dr|St|[A-Z]))\.$"
)
_CLAUSE = re.compile(r"(?<=[,;:…])\s+|\s+(?=(?:-|--|–|—|\(\d\)|and|but|which|while|where|because|so)\s)")
_JOINS = re.compile(r"(?:and|but|or|because)\b")
_SPACE = re.compile(r"\s+")


def _cuts(text: str) -> dict[int, tuple[float, int]]:
    """For each place where a word starts: how bad a cut there is, and where the word before ends."""
    inside = [False] * (len(text) + 1)
    for m in re.finditer(r"\$[^$]+\$|\([^()]{0,60}\)", text):
        for i in range(m.start() + 1, m.end()):
            inside[i] = True
    out = {m.end(): (9.0 if inside[m.start()] else 6.0, m.start()) for m in _SPACE.finditer(text)}
    for m in _CLAUSE.finditer(text):
        if not inside[m.start()]:
            following = text[m.end() : m.end() + 6]
            cost = 0.6 if re.match(r"\(\d\)", following) else 2.5 if _JOINS.match(following) else 1.6
            out[m.end()] = (cost, m.start())
    for m in _SENTENCE.finditer(text):
        if not _SHORT_FORM.search(text[: m.start()]):
            before = m.end() - len(m[0]) + len(m[0].rstrip())
            out[m.end()] = (0.0, before)
    out[0] = (0.0, 0)
    out[len(text)] = (0.0, len(text))
    return out


# --- what a quote is worth ---------------------------------------------------


def _related(a: str, b: str) -> bool:
    return a == b or bool(_GROUPS.get(a, set()) & _GROUPS.get(b, set()))


def _number_places(say: str, text: str) -> list[list[tuple[int, int, float]]]:
    """For each number in the sentence: (start, end, worth) of the places in the text that state it."""
    blank = _LABELS.sub(lambda m: " " * len(m[0]), text)  # "Table 3" does not state a 3
    percent = "%" in text or "percent" in text
    words = [(m.start(), m.end()) for m in re.finditer(r"\S+", blank)]
    of_what = _words(text)
    said = _words(say)
    out = []
    for claim in claims(say):
        # "two points" is about points, so "2 BLEU" fits better than "two tasks"
        spoken = max(say.find(claim.text.removesuffix(" percent")), 0) + len(claim.text)
        unit = next((stem for stem, start, _ in said if 0 <= start - spoken < 15), None)
        places = []
        for i, (start, _) in enumerate(words):
            for k in range(i, min(i + 6, len(words))):
                found = Evidence.read([blank[start : words[k][1]]])
                if not found.numbers:
                    if k == i:
                        break  # a number has to start here
                    continue
                found.numbers = [(n, percent) for n, _ in found.numbers]
                if found.supports(claim):
                    end = words[k][1]
                    near = unit and any(_related(unit, w) and 0 <= at - end < 15 for w, at, _ in of_what)
                    places.append((start, end, 14.0 if near else 10.0))
                    break
        out.append(places)
    return out


def _closeness(said: str, other: str, written: str) -> float:
    if said == "all":
        return 0.5
    return 1.0 if other == said else 0.5 if written.endswith("able") else 0.8


def _word_places(say: str, text: str) -> list[tuple[float, list[tuple[int, int, float]]]]:
    """For each word in the sentence: its weight, and (start, end, how close) for each match."""
    ends = [m.start() for m in _SENTENCE.finditer(text)]
    in_text = _words(text)
    said = [stem for stem, _, _ in _words(say)]
    out: list[tuple[float, list[tuple[int, int, float]]]] = []
    for stem in dict.fromkeys(said):
        places = [
            (start, end, _closeness(stem, other, text[start:end]))
            for other, start, end in in_text
            if _related(stem, other)
        ]
        if places:
            found_in = len({bisect_right(ends, start) for start, _, _ in places})
            out.append((1 + 2 * (1 - (found_in - 1) / (len(ends) + 1)), places))
    # Two words next to each other in both: "corrects every weight" and "retrains all parameters"
    for one, two in dict.fromkeys(pairwise(said)):
        pairs = [
            (min(a, c), max(b, d), 1.0)
            for i, (x, a, b) in enumerate(in_text)
            if _related(one, x) or _related(two, x)
            for y, c, d in in_text[i + 1 : i + 4]
            if c - b < 25
            and ((_related(one, x) and _related(two, y)) or (_related(two, x) and _related(one, y)))
        ]
        if pairs and one != two:
            out.append((1.5, pairs))
    return out


def excerpt(say: str, text: str, limit: int = 300) -> str:
    """The part of `text`, at most `limit` characters with its "…", that best supports `say`."""
    text = text.strip()
    if len(text) <= limit:
        return text
    cuts = _cuts(text)
    starts = sorted(cuts)
    numbers = _number_places(say, text)
    words = _word_places(say, text)
    per_letter = -0.004
    if not words and not any(numbers):  # nothing to go by, so as much of the beginning as fits
        per_letter = 0.02

    best: tuple[float, int, int] | None = None
    for start in starts[:-1] if per_letter < 0 else [0]:
        for after in starts:
            if after <= start:
                continue
            penalty, end = cuts[after]
            size = end - start + (2 if start else 0) + (2 if end < len(text) else 0)
            if size > limit:
                break
            score = -cuts[start][0] - penalty + per_letter * (end - start)
            for places in numbers:
                score += max((worth for a, b, worth in places if start <= a and b <= end), default=0)
            for weight, places in words:
                score += weight * max((c for a, b, c in places if start <= a and b <= end), default=0)
            if best is None or score > best[0] + 1e-9:
                best = (score, start, end)
    if best is None:  # one endless word
        return text[: limit - 2] + " …"
    _, start, end = best
    piece = text[start:end]
    if end < len(text):
        piece = re.sub(r"(?:[\s,;:]+(?:and|or|but|then))?[\s,;:]*$", "", piece)
    front = "… " if start and not piece.startswith("…") else ""
    back = " …" if end < len(text) and not piece.endswith("…") else ""
    return f"{front}{piece}{back}"
