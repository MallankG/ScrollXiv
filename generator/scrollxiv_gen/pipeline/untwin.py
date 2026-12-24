"""Put formulas from web pages back together.

A page turned into plain text often shows each formula twice, first as seen and then as LaTeX:
`dimension d k d_{k}`. Newer pages show only the LaTeX, without marks: `dimension d_{k}`.
Both become `dimension $d_{k}$`.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterator

OPEN, CLOSE = "\ue000", "\ue001"  # stand for the $ around a formula while a text is being cleaned

LONGEST = 700  # characters a formula may have as seen
DEEPEST = 20  # groups inside groups
STEPS = 60  # per character; real papers need 5 or less
_ZERO = "\u200b\u2061\u2062\u2063\u2064"  # joins the parts of one formula

_GREEK = [
    "alpha",
    "beta",
    "gamma",
    "delta",
    "epsilon",
    "zeta",
    "eta",
    "theta",
    "iota",
    "kappa",
    "lambda",
    "mu",
    "nu",
    "xi",
    "omicron",
    "pi",
    "rho",
    "sigma",
    "tau",
    "upsilon",
    "phi",
    "chi",
    "psi",
    "omega",
]
_SYMBOLS: dict[str, str] = {}
for _name in _GREEK:
    _look = "lamda" if _name == "lambda" else _name
    _SYMBOLS[_name] = unicodedata.lookup(f"GREEK SMALL LETTER {_look.upper()}")
    _SYMBOLS[_name.capitalize()] = unicodedata.lookup(f"GREEK CAPITAL LETTER {_look.upper()}")
_SYMBOLS |= {f"var{n}": _SYMBOLS[n] for n in ("epsilon", "theta", "rho", "sigma", "phi", "kappa", "pi")}
_SYMBOLS |= dict(
    pair.split(":")
    for pair in [
        "cdot:⋅",
        "times:×",
        "div:÷",
        "pm:±",
        "mp:∓",
        "leq:≤",
        "le:≤",
        "geq:≥",
        "ge:≥",
        "neq:≠",
        "ne:≠",
        "ll:≪",
        "gg:≫",
        "approx:≈",
        "sim:∼",
        "simeq:≃",
        "cong:≅",
        "equiv:≡",
        "propto:∝",
        "in:∈",
        "notin:∉",
        "ni:∋",
        "subset:⊂",
        "subseteq:⊆",
        "supset:⊃",
        "supseteq:⊇",
        "cup:∪",
        "cap:∩",
        "setminus:∖",
        "emptyset:∅",
        "varnothing:∅",
        "forall:∀",
        "exists:∃",
        "neg:¬",
        "land:∧",
        "wedge:∧",
        "lor:∨",
        "vee:∨",
        "sum:∑",
        "prod:∏",
        "int:∫",
        "partial:∂",
        "nabla:∇",
        "infty:∞",
        "to:→",
        "rightarrow:→",
        "leftarrow:←",
        "leftrightarrow:↔",
        "Rightarrow:⇒",
        "Leftarrow:⇐",
        "Leftrightarrow:⇔",
        "iff:⇔",
        "implies:⇒",
        "mapsto:↦",
        "uparrow:↑",
        "downarrow:↓",
        "longrightarrow:→",
        "langle:⟨",
        "rangle:⟩",
        "lfloor:⌊",
        "rfloor:⌋",
        "lceil:⌈",
        "rceil:⌉",
        "mid:|",
        "vert:|",
        "lvert:|",
        "rvert:|",
        "Vert:∥",
        "lVert:∥",
        "rVert:∥",
        "|:∥",
        "ell:ℓ",
        "hbar:ℏ",
        "circ:∘",
        "bullet:∙",
        "star:⋆",
        "ast:*",
        "odot:⊙",
        "oplus:⊕",
        "otimes:⊗",
        "dagger:†",
        "ddagger:‡",
        "top:⊤",
        "bot:⊥",
        "perp:⟂",
        "parallel:∥",
        "prime:'",
        "ldots:...",
        "dots:...",
        "dotsc:...",
        "dotsb:...",
        "cdots:⋯",
        "vdots:⋮",
        "ddots:⋱",
        "triangleq:≜",
        "coloneqq:≔",
        "diamond:⋄",
        "square:□",
        "checkmark:✓",
        "backslash:\\",
        "_:_",
        "%:%",
        "&:&",
        "#:#",
        "$:$",
        "{:{",
        "}:}",
        "lbrace:{",
        "rbrace:}",
        "lbrack:[",
        "rbrack:]",
        "slash:/",
        "Re:ℜ",
        "Im:ℑ",
        "sqsubset:⊏",
        "prec:≺",
        "succ:≻",
    ]
)
_SYMBOLS["colon"] = ":"
_WORDS = set(
    [
        "log",
        "ln",
        "lg",
        "exp",
        "sin",
        "cos",
        "tan",
        "sinh",
        "cosh",
        "tanh",
        "arcsin",
        "arccos",
        "arctan",
        "max",
        "min",
        "sup",
        "inf",
        "arg",
        "det",
        "dim",
        "ker",
        "deg",
        "gcd",
        "lim",
        "limsup",
        "liminf",
        "Pr",
        "hom",
        "sec",
        "csc",
        "cot",
    ]
)
_SIZED = re.compile(
    r"left|right|middle|[bB]ig+[lrm]?|displaystyle|textstyle|scriptstyle|scriptscriptstyle|limits|nolimits"
)
_WITH_LENGTH = {"hspace", "vspace", "color", "textcolor", "phantom", "label", "tag"}


def _seen(char: str) -> str:
    """The letters and signs that a displayed character stands for."""
    if char.isspace() or char in _ZERO or char in "_^~":
        return ""
    if char.isascii():
        return char
    return "".join(_KNOWN.get(c, "") for c in unicodedata.normalize("NFKC", char))


_SAME = {
    "−": "-", "‐": "-", "∗": "*", "∣": "|", "‖": "∥", "′": "'", "∶": ":", "⟺": "⇔", "⟹": "⇒", "⟶": "→",
    "⊥": "⟂", "…": "...", "·": "⋅", "ϵ": "ε", "ϕ": "φ", "ϑ": "θ", "ϱ": "ρ", "ς": "σ", "ϖ": "π", "µ": "μ",
    "△": "Δ", "▽": "∇", "∆": "Δ", "≔": "≔", "⩽": "≤", "⩾": "≥", "ß": "β",
}  # fmt: skip
_KNOWN = (
    {c: c for value in _SYMBOLS.values() for c in value}
    | {chr(c): chr(c) for c in range(33, 127) if chr(c) not in "_^~"}
    | _SAME
)


def _plain(text: str) -> str:
    return "".join(_seen(c) for c in text)


def _group(text: str, at: int) -> int:
    """The position after the {group} that starts at `at`, or -1."""
    depth = 0
    while at < len(text):
        if text[at] == "\\":
            at += 2
            continue
        depth += {"{": 1, "}": -1}.get(text[at], 0)
        at += 1
        if depth == 0:
            return at
    return -1


def _argument(text: str, at: int) -> tuple[int, int]:
    """Start and end of the next group, command or character. (-1, -1) when there is none."""
    while at < len(text) and text[at] == " ":
        at += 1
    if at >= len(text):
        return -1, -1
    if text[at] == "{":
        return at, _group(text, at)
    command = re.compile(r"\\(?:[A-Za-z]+|.)").match(text, at)
    if not command:
        return at, at + 1
    end = command.end()
    if end < len(text) and text[end] == "{":  # \mathrm{x}
        end = _group(text, end)
    return at, end


def _written(text: str, at: int, depth: int = 0) -> Iterator[tuple[str, int]]:
    """Read LaTeX from `at`: what each part looks like, and where the part ends."""
    if depth > DEEPEST:
        return
    size = len(text)
    while at < size:
        c = text[at]
        if c == "{":
            end = _group(text, at)
            if end < 0:
                return
            inner = "".join(look for look, _ in _written(text[at + 1 : end - 1], 0, depth + 1))
            yield inner, end
            at = end
        elif c == "}" or c in (OPEN, CLOSE):
            return
        elif c in "_^":
            start, end = _argument(text, at + 1)
            if end < 0:
                return
            look = "".join(look for look, _ in _written(text[start:end], 0, depth + 1))
            if (
                end < size and text[end] in "_^" and text[end] != c
            ):  # both: the page shows the lower one first
                start2, end2 = _argument(text, end + 1)
                if end2 < 0:
                    return
                other = "".join(look for look, _ in _written(text[start2:end2], 0, depth + 1))
                look = other + look if c == "^" else look + other
                end = end2
            yield look, end
            at = end
        elif c == "\\":
            command = re.compile(r"\\([A-Za-z]+|.)\*?").match(text, at)
            if not command:
                return
            name, at = command[1], command.end()
            if name in ("begin", "end"):
                end = _group(text, at)
                if end > 0 and name == "begin" and "array" in text[at:end] and text[end : end + 1] == "{":
                    end = _group(text, end)
                if end < 0:
                    return
                at = end
                yield "", at
            elif name in _WITH_LENGTH and text[at : at + 1] in ("{", "["):
                at = re.compile(r"(?:\[[^\]]*\])?").match(text, at).end()  # type: ignore[union-attr]
                at = _group(text, at) if text[at : at + 1] == "{" else at
                if at < 0:
                    return
                yield "", at
            elif name in ("left", "right") and text[at : at + 1] == ".":
                at += 1
                yield "", at
            elif name in _SYMBOLS:
                yield _plain(_SYMBOLS[name]), at
            elif name in _WORDS:
                yield name, at
            else:  # fonts, spaces, sizes, \frac, and commands we do not know
                yield "", at
        elif c == "~" or c == "&":
            at += 1
            yield "", at
        else:
            at += 1
            yield _seen(c), at


_START = re.compile(r"(?<![A-Za-z0-9\\])[^\s\\]|[^\sA-Za-z0-9\\]")
_ENOUGH = re.compile(r"[A-Za-z0-9]|[^\x00-\x7f]")


def _twin(text: str, start: int, firsts: dict[str, list[int]], work: list[int]) -> tuple[int, int] | None:
    """If a formula as seen starts here, return where its LaTeX starts and ends."""
    stop = min(len(text), start + LONGEST)
    looks: list[str] = []  # the look of text[start:j], for every j
    look = ""
    for j in range(start, stop):
        if text[j] in ("\\", OPEN, CLOSE) or text[j : j + 2] in ("_{", "^{"):
            stop = j
        looks.append(look)
        if stop == j:
            break
        look += _seen(text[j])
    else:
        looks.append(look)
    if not look:
        return None
    places = firsts.get(look[0], [])  # the LaTeX must begin with the same sign
    for j in places[bisect_right(places, start) :]:
        if j - start >= len(looks):
            return None
        want = looks[j - start]
        if not want:
            continue
        before, here = text[j - 1], text[j]
        if before in _ZERO or (before.isalnum() and here.isalnum()):
            continue
        if work[0] <= 0:
            return None
        end = _match(text, j, want, work)
        if end is not None and _is_formula(text[start:j], text[j:end], want):
            plain = not re.search(r"[\\^_{]", text[j:end])
            if (
                not plain
                or before.isspace()
                or _BRACKETED.search(want)
                or not (here.isalnum() or here in ".,:;-")
            ):  # not "3.2.2"
                return j, end
    return None


def _match(text: str, at: int, want: str, work: list[int]) -> int | None:
    done = 0
    for look, end in _written(text, at):
        work[0] -= 1
        if not want.startswith(look, done):
            return None
        done += len(look)
        if done == len(want):
            if text[end - 1].isalnum() and text[end : end + 1].isalnum():
                return None  # the middle of a word
            return end
    return None


_BRACKETED = re.compile(r"[A-Za-z]\(.*\)")  # "r(x,y)r(x,y)"


def _is_formula(seen: str, tex: str, look: str) -> bool:
    if not _ENOUGH.search(look) or len(tex.strip()) == 0:
        return False
    if re.search(r"[\\^{]|_\{", tex) or any(z in seen for z in _ZERO):
        return True
    # "that that" and "1, 1," are just words
    return tex[-1] not in ",.;:" and not re.search(r"[A-Za-z]{2}", tex)


def undouble(text: str) -> str:
    """Replace each `as seen` + `LaTeX` pair by the LaTeX between OPEN and CLOSE."""
    firsts: dict[str, list[int]] = {}
    for j, c in enumerate(text):
        if c.isspace() or c in _ZERO or c in "}_^":
            continue
        if c in "\\{":
            for part, _ in _written(text[j : j + 200], 0):
                if part:
                    firsts.setdefault(part[0], []).append(j)
                    break
        elif look := _seen(c):
            firsts.setdefault(look[0], []).append(j)
    out: list[str] = []
    at = 0
    work = [STEPS * len(text)]  # so that a strange page, like "[[[[[[...", cannot keep us busy for hours
    while at < len(text):
        # A formula can also follow the end of another one directly.
        if _START.match(text, at) or (out and out[-1] == CLOSE and not text[at].isspace()):
            found = _twin(text, at, firsts, work)
            if found:
                tex = tidy_tex(text[found[0] : found[1]])
                if re.fullmatch(r"[\d.,]+", tex):
                    out.append(tex)
                else:
                    out += [OPEN, tex, CLOSE]
                at = found[1]
                continue
        out.append(text[at])
        at += 1
    return "".join(out)


def tidy_tex(tex: str) -> str:
    tex = re.sub(r"\\(?:displaystyle|textstyle|scriptstyle)(?![A-Za-z])\s*", "", tex)
    tex = re.sub(r"(?<=\d)\{,\}(?=\d)", ",", tex)
    return re.sub(r"\s+", " ", tex).strip()


# --- LaTeX without any marks -------------------------------------------------

_TEXY = re.compile(r"\\[A-Za-z]+|\\[{},;!|]|[_^]\{")
_WANTS_MORE = re.compile(r"\\(?:[A-Za-z]+|[,;!])$|[=<>+*/]$")


def _words(text: str) -> list[str]:
    """Split at spaces that are not inside {...}."""
    out, depth, start, at = [], 0, 0, 0
    while at < len(text):
        c = text[at]
        if c == "\\":
            at += 2
            continue
        depth = max(0, depth + {"{": 1, "}": -1}.get(c, 0))
        if c == " " and depth == 0:
            out.append(text[start:at])
            start = at + 1
        at += 1
    return [*out, text[start:]]


def _trim(word: str) -> tuple[str, str, str]:
    """Take punctuation and brackets that belong to the sentence off both ends."""
    before = after = ""
    if m := re.match(r"(?:[A-Za-z]{2,}[.:]|[A-Za-z]{3,}(?=\\|\|))", word):  # "Intervention.\Delta"
        before, word = m[0], word[m.end() :]
    while word:
        bare = re.sub(r"\\[{}]", "", word)
        if word[-1] in ",.;:" and not re.search(r"\\[,;:]$", word):
            word, after = word[:-1], word[-1] + after
        elif word[-1] == ")" and bare.count(")") > bare.count("(") and "[" not in bare:
            word, after = word[:-1], ")" + after
        elif word[0] == "(" and bare.count("(") > bare.count(")") and "]" not in bare:
            word, before = word[1:], before + "("
        else:
            break
    return before, word, after


def mark_bare(text: str) -> str:
    """Put OPEN and CLOSE around LaTeX that has no marks."""
    parts = re.split(f"({OPEN}[^{CLOSE}]*{CLOSE})", text)
    for i in range(0, len(parts), 2):
        if not _TEXY.search(parts[i]):
            continue
        words = _words(parts[i])
        out: list[str] = []
        n = 0
        while n < len(words):
            word = words[n]
            if _TEXY.search(word):
                while (
                    _WANTS_MORE.search(word)
                    and n + 1 < len(words)
                    and words[n + 1]
                    and not re.fullmatch(r"[a-z]{2,}\W*", words[n + 1])  # "57\times more"
                ):
                    n += 1
                    word = f"{word} {words[n]}"
                before, core, after = _trim(word)
                if core:
                    word = f"{before}{OPEN}{tidy_tex(core)}{CLOSE}{after}"
            out.append(word)
            n += 1
        parts[i] = " ".join(out)
    return "".join(parts)
