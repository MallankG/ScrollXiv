"""Find numbers in speech, formulas and paper text, and check that a claim matches its source.

This is plain code on purpose: a wrong number is the worst mistake a video can make,
and models are unreliable at noticing one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

_UNIT_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
)
_TEN_WORDS = "twenty thirty forty fifty sixty seventy eighty ninety"
UNITS = {w: i for i, w in enumerate(_UNIT_WORDS.split())}
TENS = {w: 10 * i for i, w in enumerate(_TEN_WORDS.split(), 2)}
SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
LETTERS = {"k": 1e3, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12, "bn": 1e9}
PARTS = {
    "half": 2, "third": 3, "thirds": 3, "quarter": 4, "quarters": 4, "fourth": 4, "fourths": 4,
    "fifth": 5, "fifths": 5, "sixth": 6, "sixths": 6, "eighth": 8, "eighths": 8,
    "tenth": 10, "tenths": 10, "hundredth": 100, "thousandth": 1000,
}  # fmt: skip
MULTIPLES = {
    "twice": 2, "double": 2, "doubles": 2, "doubled": 2, "doubling": 2, "twofold": 2,
    "triple": 3, "triples": 3, "tripled": 3, "tripling": 3, "threefold": 3, "thrice": 3,
    "quadruple": 4, "quadrupled": 4, "fourfold": 4, "tenfold": 10, "dozen": 12,
    "half": 0.5, "halve": 0.5, "halves": 0.5, "halved": 0.5, "halving": 0.5,
}  # fmt: skip

_ABOUT = {"about", "around", "roughly", "approximately", "nearly", "almost", "some", "close"}
_OVER = {"over", "above", "exceeds", "exceeding", "beyond", "more", "least", "greater", "past"}
_UNDER = {"under", "below", "less", "fewer", "most", "nearly", "almost", "within"}


@dataclass(frozen=True)
class Number:
    value: float
    text: str  # as written, for messages
    start: int
    percent: bool = False
    negative: bool = False
    unit: float = 1.0  # size of the last digit that was stated
    round_unit: float = 1.0  # the same, treating trailing zeros as rounding
    digits: int = 1  # how many digits were stated, not counting trailing zeros of whole numbers
    hedge: Literal["", "about", "over", "under"] = ""
    multiple: bool = False  # words such as "twice" or "half"


# --- tidying ---------------------------------------------------------------

_SUPERS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_THIN = r"(?:\\[,;:! ]|\{,\}|[\u2009\u202f\u00a0])"


def _tidy(text: str) -> str:
    text = re.sub(r"[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^{" + m[0].translate(_SUPERS) + "}", text)
    text = re.sub(r"[−–‒]", "-", text).replace("’", "'")
    text = re.sub(rf"(?<=\d){_THIN}(?=\d{{3}}(?!\d))", ",", text)
    text = text.replace(r"\%", "%").replace(r"\times", "×").replace(r"\cdot", "×")
    text = re.sub(r"\\[dt]?frac\s*\{\s*(-?[\d.]+)\s*\}\s*\{\s*([\d.]+)\s*\}", r" \1/\2 ", text)
    return text


# --- digits ----------------------------------------------------------------

_DIGITS = re.compile(
    r"(?<![\d.])(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"(?:\s*[×x*]\s*10\s*\^\s*\{?\s*(?P<sci>[+-]?\d+)\s*\}?|[eE](?P<exp>[+-]?\d+)(?![\w.])"
    r"|\s*\^\s*\{?\s*(?P<pow>[+-]?\d+)\s*\}?)?"
    r"(?P<scale>(?:[\s-]+(?:hundred|thousand|million|billion|trillion)\b)+|(?:bn|[kKMBT])(?![A-Za-z]))?"
    r"(?P<pct>\s*%|[\s-]+(?:percent|per\s+cent|percentage)\b)?"
)


def _from_digits(text: str, both: bool) -> list[Number]:
    out = []
    for m in _DIGITS.finditer(text):
        raw = m["num"]
        readings = [raw.replace(",", "")]
        if both and "," in raw and "." not in raw:
            readings += raw.split(",")  # "512,256" may be two numbers in a paper
        for i, plain in enumerate(readings):
            value = float(plain)
            whole, _, dec = plain.partition(".")
            unit = 10.0 ** -len(dec)
            digits = len((whole + dec).lstrip("0")) or 1
            round_unit = unit
            if not dec:
                zeros = len(whole) - len(whole.rstrip("0")) if value else 0
                round_unit, digits = 10.0**zeros, max(digits - zeros, 1)
            factor = 1.0
            power = m["sci"] or m["exp"]
            if power and abs(int(power)) < 300:
                factor = 10.0 ** int(power)
            if m["scale"]:
                for word in re.split(r"[\s-]+", m["scale"].strip(" -\n\t").strip()):
                    factor *= {"hundred": 100.0, **SCALES, **LETTERS}[word.lower() if len(word) > 2 else word]
            before = text[: m.start()]
            sign = re.search(r"(?:^|[\s(\[{=:,])-\s?$", before) and not re.search(r"\d\s*-\s?$", before)
            negative = bool(sign or re.search(r"\b(?:minus|negative)\s+$", before, re.I))
            shown = m[0].strip() if i == 0 else plain
            args = {"percent": bool(m["pct"]), "negative": negative, "digits": digits}
            power_of = int(m["pow"]) if m["pow"] and i == 0 else None
            if power_of is not None and value and abs(power_of) * max(len(whole), 1) < 300:
                out.append(Number(value**power_of, shown, m.start(), negative=negative))
                if not both or value == 10:  # the 10 in 10^{-9} does not back a claim about ten things
                    continue
            out.append(
                Number(value * factor, shown, m.start(), unit=unit * factor,
                       round_unit=round_unit * factor, **args)
            )  # fmt: skip
            if both and factor != 1 and i == 0:  # "7B" can also be read as 7
                out.append(Number(value, plain, m.start(), unit=unit, round_unit=round_unit, **args))
            if power_of is not None and value != 10:
                out.append(Number(float(abs(power_of)), m["pow"], m.start(), negative=power_of < 0))
    if both:  # a fraction in the paper supports its decimal value too
        for m in re.finditer(r"(?<![\d./])(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)(?![\d/])", text):
            if float(m[2]):
                out.append(Number(float(m[1]) / float(m[2]), m[0], m.start()))
    return out


# --- words -----------------------------------------------------------------

_WORD = re.compile(r"[A-Za-z]+")


def _from_words(text: str) -> list[Number]:
    words = [(m[0].lower(), m.start(), m.end()) for m in _WORD.finditer(text)]
    out: list[Number] = []
    i = 0
    while i < len(words):
        found, after = _read_words(text, words, i)
        if found:
            out.append(found)
            i = after
            continue
        w = words[i][0]
        if w in MULTIPLES:
            out.append(Number(MULTIPLES[w], w, words[i][1], multiple=True))
        i += 1
    return out


def _joined(text: str, words: list[tuple[str, int, int]], a: int) -> bool:
    """Word a and the next one are separated only by spaces or hyphens."""
    return a + 1 < len(words) and re.fullmatch(r"[\s-]+", text[words[a][2] : words[a + 1][1]]) is not None


def _read_words(text: str, words: list[tuple[str, int, int]], i: int) -> tuple[Number | None, int]:
    n = len(words)

    def word(k: int) -> str:
        return words[k][0] if 0 <= k < n else ""

    def next_to(k: int) -> bool:  # word k continues the run that ended at k - 1
        return k < n and _joined(text, words, k - 1)

    first = word(i)
    j = i
    total = cur = 0.0
    last = ""  # kind of the previous piece
    pieces = 0
    decimals = 0
    if first in ("a", "an"):
        if not next_to(i + 1) or word(i + 1) not in ("hundred", *SCALES, *PARTS):
            return None, i
        if word(i + 1) in PARTS:
            # "a third idea" is an order, "a third of the cost" is an amount
            if word(i + 1) != "half" and word(i + 2) not in ("of", "less", "fewer", "more", "as"):
                return None, i
            part = PARTS[word(i + 1)]
            return Number(1 / part, f"a {word(i + 1)}", words[i][1], unit=0.01, digits=2), i + 2
        cur, last, pieces, j = 1.0, "unit", 1, i + 1
    elif first == "point":
        if word(i - 1) in ("the", "this", "that", "a", "data", "each", "one", "every", "some", "which"):
            return None, i
        if not next_to(i + 1) or (word(i + 1) not in UNITS and word(i + 1) != "oh"):
            return None, i
    elif first not in UNITS and first not in TENS:
        return None, i

    def ends_run(k: int) -> bool:
        return k > i and not next_to(k)

    while j < n and not ends_run(j):
        w = word(j)
        if w in UNITS:
            u = UNITS[w]
            if last in ("", "hundred", "scale") or (last == "tens" and 1 <= u <= 9):
                cur += u
            elif last == "tens" and u >= 10 and pieces == 1:
                cur, last = cur * 100 + u, "year"  # "twenty seventeen"
                j, pieces = j + 1, 2
                break
            else:
                break
            last = "teen" if u >= 10 else "unit"
        elif w in TENS:
            if last in ("", "hundred", "scale"):
                cur += TENS[w]
            elif last in ("teen", "tens") and pieces == 1:
                cur = cur * 100 + TENS[w]  # "nineteen ninety"
                j, pieces = j + 1, 2
                if next_to(j) and 1 <= UNITS.get(word(j), 0) <= 9:
                    cur += UNITS[word(j)]
                    j += 1
                last = "year"
                break
            else:
                break
            last = "tens"
        elif w == "hundred" and last in ("unit", "teen", "tens"):
            cur, last = cur * 100, "hundred"
        elif w in SCALES and last:
            total += (cur or 1) * SCALES[w]
            cur, last = 0.0, "scale"
        elif w == "and" and last in ("hundred", "scale") and next_to(j + 1):
            if word(j + 1) not in UNITS and word(j + 1) not in TENS:
                break
            j += 1
            continue
        elif w == "point" and next_to(j + 1) and word(j + 1) in {*UNITS, *TENS, "oh"}:
            digits = ""
            j += 1
            while j < n and next_to(j):
                d = word(j)
                if d == "oh" or 0 <= UNITS.get(d, 99) <= 9:
                    digits += str(UNITS.get(d, 0))
                elif d in UNITS and not digits:
                    digits = str(UNITS[d])
                elif d in TENS and not digits:
                    digits = str(TENS[d])
                    if next_to(j + 1) and 1 <= UNITS.get(word(j + 1), 0) <= 9:
                        digits = str(TENS[d] + UNITS[word(j + 1)])
                        j += 1
                else:
                    break
                j += 1
            decimals = len(digits)
            cur += int(digits) / 10**decimals
            last = "decimal"
            pieces += 1
            if next_to(j) and word(j) in SCALES:
                total += cur * SCALES[word(j)]
                cur, last = 0.0, "scale"
                j += 1
            break
        else:
            break
        j += 1
        pieces += 1

    if pieces == 0:
        return None, i
    value = total + cur
    scale = SCALES[word(j - 1)] if last == "scale" else 1.0  # "175 billion" is stated in billions
    unit = 10.0**-decimals * scale

    # "two thirds", "one half"
    if next_to(j) and word(j) in PARTS and not decimals and value < 20 and pieces == 1:
        shown = text[words[i][1] : words[j][2]]
        return Number(value / PARTS[word(j)], shown, words[i][1], unit=0.01, digits=2), j + 1
    # "three and a half"
    tail = tuple(word(k) for k in range(j, j + 3) if next_to(k))
    if tail in (("and", "a", "half"), ("and", "a", "quarter")):
        value += 1 / PARTS[tail[2]]
        unit = 0.1 if tail[2] == "half" else 0.01
        decimals, j = 1, j + 3
        if next_to(j) and word(j) in SCALES:
            scale = SCALES[word(j)]
            value, unit = value * scale, unit * scale
            j += 1
    percent = next_to(j) and (
        word(j) in ("percent", "percentage") or (word(j), word(j + 1)) == ("per", "cent")
    )
    if value == 1 and pieces == 1 and not percent and first == "one":
        return None, i  # "one of", "this one"
    shown = text[words[i][1] : words[j - 1][2]]
    end = j + (2 if percent and word(j) == "per" else 1 if percent else 0)
    whole = f"{value / scale:.0f}" if not decimals else ""
    zeros = len(whole) - len(whole.rstrip("0")) if whole else 0
    if decimals:
        stated = max(len(f"{value / scale:.{decimals}f}".replace(".", "").lstrip("0")), 1)
        round_unit = unit
    else:
        stated, round_unit = max(len(whole) - zeros, 1), 10.0**zeros * scale
    return (
        Number(
            value, shown + (" percent" if percent else ""), words[i][1], percent=percent,
            negative=word(i - 1) in ("minus", "negative"),
            unit=unit, round_unit=round_unit, digits=stated,
        ),
        end,
    )  # fmt: skip


# --- public ----------------------------------------------------------------


def _hedge(text: str, start: int) -> Literal["", "about", "over", "under"]:
    before = re.split(r"[.,;:!?]\s", text[:start])[-1].lower().split()[-3:]
    for w in reversed([re.sub(r"\W", "", b) for b in before]):
        if w in _OVER:
            return "over"
        if w in _UNDER:
            return "under"
        if w in _ABOUT:
            return "about"
    return ""


_SMALL = "|".join(UNITS)
_NTH = {"first": 1, "second": 2, "third": 3, "fifth": 5, "eighth": 8, "ninth": 9, "twelfth": 12}
_EXPONENT = rf"(?P<minus>minus |negative )?(?P<n>{'|'.join(_NTH)}|{_SMALL})(?:th)?\b"
_TEN_TO = re.compile(rf"\bten to the (?:power of )?{_EXPONENT}(?: power)?", re.I)
_TIMES_TEN = re.compile(rf"\b((?:{_SMALL})(?: point(?: (?:{_SMALL}))+)?|\d+(?:\.\d+)?) times (?=10\^)", re.I)


def _spoken_powers(text: str) -> str:
    """'three times ten to the minus four' becomes '3 × 10^{-4}'."""

    def power(m: re.Match[str]) -> str:
        n = m["n"].lower()
        return f"10^{{{'-' if m['minus'] else ''}{_NTH.get(n, UNITS.get(n))}}}"

    def factor(m: re.Match[str]) -> str:
        found = _from_words(m[1])
        return f"{found[0].value:g} × " if found else "" if m[1].lower() == "one" else f"{m[1]} × "

    return _TIMES_TEN.sub(factor, _TEN_TO.sub(power, text))


def claims(text: str) -> list[Number]:
    """Numbers that a sentence or an on-screen label states."""
    tidy = _spoken_powers(_tidy(text))
    found = _from_digits(tidy, both=False) + _from_words(tidy)
    out = [Number(**{**n.__dict__, "hedge": _hedge(tidy, n.start)}) for n in found]
    return sorted(out, key=lambda n: n.start)


# "Table 3", "Section 4.2" and "[12]" are labels, not findings, so they cannot back a claim.
_LABELS = re.compile(
    r"\b(?:Tables?|Tab\.|Figures?|Figs?\.|Sections?|Sec\.|Equations?|Eqs?\.|Appendix|Algorithm|Theorem|Lemma)"
    r"\s*\(?\d+(?:\.\d+)*[a-z]?\)?|\[\d{1,3}\]"
)


@dataclass
class Evidence:
    """All numbers found in the cited passages."""

    numbers: list[tuple[Number, bool]]  # with: does its passage talk about percentages

    @classmethod
    def read(cls, passages: Iterable[str]) -> Evidence:
        out = []
        for text in passages:
            tidy = _LABELS.sub(" ", _tidy(text))
            pct = "%" in tidy or re.search(r"\bper\s?cent", tidy) is not None
            out += [(n, pct) for n in _from_digits(tidy, both=True) + _from_words(tidy)]
        return cls(out)

    def supports(self, claim: Number) -> bool:
        return any(_close(claim, v) for n, pct in self.numbers for v in _readings(claim, n, pct))


def _readings(claim: Number, source: Number, percent_nearby: bool) -> list[float]:
    """The ways a number in the paper can back a claim that uses another notation."""
    if claim.negative and not source.negative:
        return []
    v = source.value
    if claim.percent:
        out = [v] if source.percent or percent_nearby else []
        if not source.percent and 0 < v <= 1:
            out.append(v * 100)
        return out
    out = [v]
    if source.percent:
        out.append(v / 100)
        if claim.multiple and claim.value == 2 and v == 100:
            out.append(2)  # "100% more" is double
    return out


def _close(claim: Number, v: float) -> bool:
    c = claim.value
    size = max(abs(c), abs(v), 1e-12)
    if abs(v - c) <= 1e-9 * size:
        return True
    if claim.multiple:
        return False
    error = abs(v - c) / size
    if claim.digits >= 2 and abs(v - c) <= claim.unit * 0.5 * (1 + 1e-9):
        return True  # 28.4 said as "28", 0.4176 said as "0.42"
    unit = max(claim.unit, claim.round_unit)
    if claim.hedge == "over":
        return 0 <= v - c < unit and error <= 0.2
    if claim.hedge == "under" and 0 <= c - v < unit and error <= 0.1:
        return True
    return claim.hedge == "about" and abs(v - c) <= unit * 0.5 * (1 + 1e-9) and error <= 0.1


def unsupported(text: str, passages: Iterable[str]) -> list[str]:
    """Numbers stated in `text` that none of the passages contain, as written."""
    found = claims(text)
    if not found:
        return []
    evidence = Evidence.read(passages)
    return list(dict.fromkeys(n.text for n in found if not evidence.supports(n)))
