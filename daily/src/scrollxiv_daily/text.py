"""Turning an abstract into one or two readable sentences for the paper card. No language model."""

import re
import unicodedata

from .models import squash

MAX_SUMMARY = 300
MIN_SENTENCE = 40

# --- LaTeX -----------------------------------------------------------------------------------------

_SYMBOLS = {
    "times": "×", "cdot": "·", "pm": "±", "sim": "~", "approx": "≈", "leq": "≤", "le": "≤", "geq": "≥",
    "ge": "≥", "neq": "≠", "ne": "≠", "to": "→", "rightarrow": "→", "leftarrow": "←", "infty": "∞",
    "ldots": "...", "dots": "...", "cdots": "...", "ell": "ℓ", "partial": "∂", "nabla": "∇", "in": "∈",
    "ll": "≪", "gg": "≫", "propto": "∝", "sum": "∑", "prod": "∏", "int": "∫", "log": "log", "ln": "ln",
    "exp": "exp", "min": "min", "max": "max", "circ": "°", "star": "*", "ast": "*", "mid": "|",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ",
    "eta": "η", "theta": "θ", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π",
    "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ",
    "Omega": "Ω", "S": "§", "textasciitilde": "~", "textendash": "–", "textemdash": "—", "quad": " ",
    "qquad": " ",
}  # fmt: skip
_ACCENTS = {
    "'": "\u0301",
    "`": "\u0300",
    "^": "\u0302",
    '"': "\u0308",
    "~": "\u0303",
    "c": "\u0327",
    "v": "\u030c",
}
_SUPER = str.maketrans("0123456789+-n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ")
_SUB = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")


def _raised(table: dict, allowed: str):
    def swap(match: re.Match) -> str:
        body = match[1] if match[1] is not None else match[2]
        body = body.strip()
        if body and all(c in allowed for c in body):
            return body.translate(table)
        return body if body in ("*", "°") else match[0][0] + body

    return swap


def clean_latex(text: str) -> str:
    """Simple LaTeX to plain text. Leaves ordinary text, including prices such as $5, alone."""
    text = re.sub(r"~?\\(?:cite[a-z]*|ref|eqref|label|footnote)\*?(?:\[[^\]]*\])*\{[^{}]*\}", "", text)
    text = re.sub(r"\\href\{[^{}]*\}\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\url\{([^{}]*)\}", r"\1", text)

    def accent(match: re.Match) -> str:
        return unicodedata.normalize("NFC", match[2] + _ACCENTS[match[1]])

    text = re.sub(r"""\\(['`^"~])\{?([A-Za-z])\}?""", accent, text)
    text = re.sub(r"\\([cv])\{([A-Za-z])\}", accent, text)

    for _ in range(4):  # nested commands, inside out
        before = text
        text = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2", text)
        text = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√\1", text)
        text = re.sub(
            r"\\(?:text[a-z]*|math[a-z]*|emph|underline|operatorname|boldsymbol|bm|hat|tilde|bar|vec|mbox)"
            r"\*?\s*\{([^{}]*)\}",
            r"\1",
            text,
        )
        if text == before:
            break
    text = re.sub(r"\{\\(?:bf|it|em|tt|sc|rm|sl)\s+([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\([%&#_$])", lambda m: "\0" if m[1] == "$" else m[1], text)

    def math(match: re.Match) -> str:
        body = match[1]
        # "$5 and $10" is money, not a formula
        if re.match(r"\d[\d.,]*[KMBkmb]?\s+[a-z]{2,}", body) and "\\" not in body:
            return match[0]
        body = re.sub(r"\^\s*(?:\{([^{}]*)\}|(\\?\w+|[*+-]))", _raised(_SUPER, "0123456789+-n"), body)
        return re.sub(r"_\s*(?:\{([^{}]*)\}|(\\?\w))", _raised(_SUB, "0123456789+-"), body)

    text = re.sub(r"\$\$?([^$]+?)\$\$?", math, text)
    text = re.sub(
        r"(?<=\w)\^\{?(\d)\}?(?!\w)|(?<=\b[A-Z])\^(\d)", lambda m: (m[1] or m[2]).translate(_SUPER), text
    )
    text = re.sub(r"\\(?:left|right|big|Big|displaystyle|limits)(?![A-Za-z])", "", text)
    text = re.sub(r"\\([A-Za-z]+)", lambda m: _SYMBOLS.get(m[1], m[1]), text)
    text = re.sub(r"\\[,;:!() \[\]]", " ", text)
    text = text.replace("\\", "").replace("{", "").replace("}", "").replace("\0", "$")
    text = re.sub(r"(?<=\w)~(?=[A-Z(\[])", " ", text)  # a tie, as in "Table~2" or "Smith~(2020)"
    text = re.sub(r"(?<=\d)times\b", "×", text)  # sources that lost the backslash: "2.1times faster"
    text = text.replace("``", '"').replace("''", '"')
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\s+([,.;:!?])(?=\s|$)", r"\1", text)
    return squash(text)


# --- Sentences -------------------------------------------------------------------------------------

_ABBREVIATIONS = {
    "e.g", "i.e", "al", "etc", "cf", "vs", "resp", "fig", "figs", "eq", "eqs", "sec", "tab", "ref", "refs",
    "no", "nos", "vol", "approx", "dr", "mr", "mrs", "ms", "prof", "st", "jr", "sr", "inc", "ltd", "co",
    "w.r.t", "a.k.a", "viz", "ca", "ph.d", "u.s", "u.k", "e.u", "dept", "univ", "incl", "est", "i.i.d", "s.t",
}  # fmt: skip
# These can also end a sentence, so a capital letter afterwards does split
_MAY_END = {"etc", "al", "inc", "ltd", "co", "i.i.d", "u.s", "u.k", "e.u", "no"}
_STARTERS = {
    "a", "an", "the", "this", "these", "those", "we", "our", "in", "it", "its", "they", "to", "however", "for",
    "on", "with", "by", "at", "from", "as", "while", "when", "extensive", "experiments", "results", "code",
    "moreover", "furthermore", "additionally", "finally", "here", "such", "although", "yet", "but", "unlike",
}  # fmt: skip


def split_sentences(text: str) -> list[str]:
    """Splits on . ! ? but not inside decimals, URLs, names or after abbreviations."""
    sentences, start = [], 0
    for match in re.finditer(r"[.!?]+[\"'”’)\]]*(?=\s|$)", text):
        end = match.end()
        rest = text[end:].lstrip()
        if rest:
            first = re.match(r"[\w']+", rest.lstrip("\"'“‘(["))
            if text[match.start()] == "." and match[0].rstrip("\"'”’)]") == ".":
                word = re.search(r"(\S+)$", text[start : match.start()])
                last = word[1].lstrip("(\"'“‘[").lower() if word else ""
                opens = bool(first) and first[0].lower() in _STARTERS and first[0][0].isupper()
                if last in _ABBREVIATIONS and not (last in _MAY_END and opens):
                    continue
                if re.fullmatch(r"[a-z]", last) and not opens:  # an initial: "J. Smith"
                    continue
            if first and first[0][0].islower() and not re.search(r"[A-Z]", first[0]):
                continue  # "Yahoo! has", "vs. the"
        sentences.append(text[start:end].strip())
        start = end
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


# --- Choosing --------------------------------------------------------------------------------------

_NEW = re.compile(
    r"\b(?:we|this (?:paper|work|report|study|article|survey)|our (?:work|paper|study))\s+(?:\w+ly\s+|also\s+|then\s+|"
    r"first\s+|therefore\s+|thus\s+)?"
    r"(?:propos|introduc|present|develop|releas|describ|design|build|formulat|investigat|stud(?:y|ies)|"
    r"construct|creat|explor|examin|revisit|address|survey|review|provid|argu|offer|open-sourc|formali|"
    r"analy[sz]|ask|establish)\w*",
    re.I,
)
# The same without "we": "X is introduced", "It presents X", "X is an open-source library", "In this work, we ..."
_NEW_TOO = re.compile(
    r"\b(?:is|are) (?:introduced|presented|proposed)\b|\b(?:presents|introduces|proposes)\b"
    r"|\b(?:is|are) an? (?:new|novel|open|open-source)\b|\bin this (?:paper|work|report|study), (?:we|it)\b",
    re.I,
)
_FOUND = re.compile(
    r"\b(?:we|results?|experiments?|evaluations?|analys[ie]s|findings?)\s+(?:\w+\s+){0,4}?"
    r"(?:show|find|demonstrat|reveal|observ|prov|achiev|discover|identif|confirm|indicat|suggest)\w*"
    r"|\b(?:outperform|surpass|achiev|reduc|improv|exceed|match|speed)\w*\b|\b(?:faster|fewer|cheaper)\b",
    re.I,
)
_NUMBER = re.compile(r"\d+(?:\.\d+)?\s?(?:%|×|x\b|times\b|percent\b)|\b\d+(?:\.\d+)?-fold\b", re.I)
_LEANS_BACK = re.compile(
    r"^(?:\(|(?:it|they|these|those|such|this|that|here|its|their|both|then|second|third|finally|also|instead|"
    r"specifically|for example|for instance|in particular|the former|the latter|(?:in|by|with|from) (?:this|these|that|doing)|"
    r"each|in the same|under the same|the same|the (?:resulting|learned|proposed|second|first)|one|another)\b)",
    re.I,
)
# Points at something said earlier, which the reader of the card has not seen
_DANGLES = re.compile(
    r"\b(?:this|these|that|such) (?:issues?|gaps?|problems?|challenges?|limitations?|finding|insights?|observations?|"
    r"stages|regime|setting|idea|question|failures?|bottlenecks?)\b|\brefer to (?:this|it|these)\b",
    re.I,
)
_THEREFORE = re.compile(r"^((?:we|this paper|this work)) (?:therefore|thus|then|hence|also|further) ", re.I)
_LINK = re.compile(
    r"https?://|github\.com|\b(?:code|project page|website|demos?|checkpoints|weights|data)\b[^.]{0,60}"
    r"\b(?:available|released|found|accessible)\b",
    re.I,
)
_LEAD_IN = re.compile(
    r"^(?:in this (?:paper|work|report|study|article|survey|technical report)|in this regard|here|"
    r"to (?:address|tackle|overcome|solve|bridge|close|fill|mitigate|resolve|remedy|alleviate|this end|handle)"
    r"[^,]{0,90}|motivated by (?:this|these)[^,]{0,60}|however|moreover|furthermore|additionally|in addition|"
    r"finally|therefore|thus|hence|consequently|specifically|notably|importantly|instead|in particular|overall|"
    r"accordingly|meanwhile|as a result|(?:building|guided|based|inspired|drawing) (?:up)?(?:on|by) (?:this|these|that)[^,]{0,60}|"
    r"building on (?:this|these)[^,]{0,60}|based on (?:this|these)[^,]{0,60}|inspired by (?:this|these)[^,]{0,60}|"
    r"in response|for this purpose|together|in summary|concretely)\s*,\s+",
    re.I,
)


def _tidy(sentence: str) -> str:
    """Drops an opening that only makes sense after the sentence before it."""
    for _ in range(2):
        rest = _LEAD_IN.sub("", sentence)
        if rest == sentence or len(rest) < MIN_SENTENCE:
            break
        sentence = rest
    sentence = _THEREFORE.sub(r"\1 ", sentence)
    first = re.match(r"[\w-]+", sentence)
    if first and first[0].islower():  # but not a name such as "nanoMuse"
        sentence = sentence[0].upper() + sentence[1:]
    return sentence


def _complete(sentence: str) -> bool:
    return sentence[-1] in ".!?\"'”’)" and sentence.count("(") == sentence.count(")")


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3].rsplit(" ", 1)[0].rstrip(" ,;:-–—(") + "..."


def _name(title: str) -> re.Pattern | None:
    """The name before the colon in a title such as "nanoMuse: An Open-Source Personal Agent"."""
    name, colon, _ = clean_latex(title).partition(":")
    if not colon or len(name.split()) > 3:
        return None
    return re.compile(rf"(?<!\w){re.escape(name.strip())}(?!\w)", re.I)


def summarise(abstract: str, title: str = "", limit: int = MAX_SUMMARY) -> str:
    """What the paper does, plus its main result when there is room. Only sentences from the abstract,
    with a leading "To address this," removed and a very long one cut at a word."""
    sentences = split_sentences(clean_latex(abstract))
    if not sentences:
        return ""
    name = _name(title)
    scored = []
    for place, raw in enumerate(sentences):
        text = _tidy(raw)
        if _LINK.search(raw) or not _complete(raw) or len(text) < MIN_SENTENCE:
            continue
        base = 0.0
        if len(text) > limit:
            base -= 2
        elif len(text) > 220:
            base -= 0.7
        base -= 1.2 * bool(_DANGLES.search(text))
        named = bool(name and name.search(text))
        new = base - 1.5 * bool(_LEANS_BACK.match(text)) - 0.08 * place + 1.2 * named
        if match := _NEW.search(raw):
            new += 3.0 + 0.7 * bool(re.search(r"propos|introduc|present", match[0], re.I))
        elif _NEW_TOO.search(raw):
            new += 2.5
        elif _FOUND.search(raw) and re.search(r"\bwe\b", raw, re.I):
            new += 1.8
        elif named and re.search(r"\b(?:is|are) (?:an?|the)\b", text):
            new += 1.5
        elif re.match(r"we\b", text, re.I):
            new += 1.0
        found = base + 2.0 * bool(_FOUND.search(raw)) + 1.5 * bool(_NUMBER.search(raw))
        found += 0.5 * place / len(sentences)
        scored.append((place, text, new, found))
    if not scored:
        return _cut(_tidy(sentences[0]), limit)
    place, text, _, _ = max(scored, key=lambda s: (s[2], -s[0]))
    if len(text) > limit:
        return _cut(text, limit)
    results = [
        s
        for s in scored
        if s[0] > place  # before it there is only background
        and s[3] >= 1.8
        and len(s[1]) + len(text) + 1 <= limit
        # "It improves ..." is only clear right after the sentence it refers to
        and (s[0] == place + 1 or not _LEANS_BACK.match(s[1]))
    ]
    if not results:
        return text
    second = max(results, key=lambda s: s[3])
    return f"{text} {second[1]}"
