"""Read a paper as Hugging Face serves it: huggingface.co/papers/<id>.md.

There are a few looks. Pages made from arXiv's HTML start with "Title:" and "Markdown Content:", and
show formulas either twice or without any marks. Some of them have lost the marks of their headings.
Pages made from the PDF have $formulas$, HTML tables, and paragraphs cut in two by columns, footnotes
and pictures.
"""

from __future__ import annotations

import html
import re

from .untrusted import clean
from .untwin import CLOSE, OPEN, mark_bare, undouble

_LINK = re.compile(
    r"(!?)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]"
    r"\(((?:https?://|#|/|data:)(?:[^\s()]|\([^\s()]*\))*)(?:\s+\"(?:[^\"]|\"(?!\)))*\")?\)"
)
_TAGS = re.compile(r"</?(?:sup|sub|b|i|u|em|strong|br|img|math|span|div|p|center|a|hr)\b[^>]*>", re.I)
_NUMBER_CITE = re.compile(r"\s*\[\d{1,3}[a-z]?(?:\s*[,;–-]\s*\d{1,3}[a-z]?)*\]")
_JUNK = re.compile(
    r"^\W*(?:equal contribution|work (?:done|performed) (?:while|during)|correspond(?:ence|ing)\b.{0,40}@|"
    r"correspondence to|proceedings of the|copyright \d{4}|preprint\b.{0,60}$|under review|arxiv:\d{4}|"
    r"generated (?:on|by)\b.*latexml|report issue|why html|refer to caption|instructions for reporting|"
    r"\d+(?:st|nd|rd|th) conference on|html conversions|experimental support|license:|published as a)",
    re.I,
)
_CAPTION = re.compile(r"^\W*(?:figure|fig\.|table|algorithm|listing)\s*[A-Z]?[\d.]*\d\w?\s*[:.|]", re.I)
_NOT_A_SECTION = re.compile(
    r"^\W*(?:algorithm|figure|table|listing|proof|theorem|lemma|definition|corollary|proposition|remark|example)"
    r"\b\s*(?:[\d.:(]|$)",
    re.I,
)
SKIP = re.compile(
    r"^\W*(?:(?:appendix\s+)?[\dA-Z.]*\s+)?(?:references|bibliography|acknowledge?ments?(?: and .*)?|"
    r"author contributions|author list|contributions and acknowledge?ments|(?:table of )?contents)\W*$",
    re.I,
)
_LAST = re.compile(r"^\W*(?:[\dA-Z.]*\s+)?(?:neurips |icml |iclr )?paper checklist\W*$", re.I)
_BIG_NAMES = re.compile(
    r"^\W*(?:introduction|background|related works?|preliminaries|methods?|methodology|experiments?|results?|"
    r"discussion|limitations?|conclusions?|broader impacts?(?: statement)?|impact statement|references|"
    r"bibliography|acknowledge?ments?.*|author contributions|author list|appendix|appendices|"
    r"supplementary materials?)\W*$",
    re.I,
)
_ITEM = re.compile(r"^\s*(?:[*+•–-]\s+(?:•\s*)?|\(?\d{1,2}[.)]\s+)")
_ENDS = re.compile(r"[.!?:;][\"”’')\]*]*$")


def is_web_style(text: str) -> bool:
    return bool(re.search(r"^Markdown Content:", text[:3000], re.M))


def web_version(text: str, paper_id: str) -> int | None:
    m = re.search(rf"arxiv\.org/(?:html|abs|pdf)/{re.escape(paper_id)}v(\d+)", text)
    return int(m[1]) if m else None


# --- text inside a paragraph -------------------------------------------------


def _link(m: re.Match[str]) -> str:
    image, label, address = m.groups()
    if image:
        return " "
    if "#bib" in address and re.fullmatch(r"\W*\d{1,3}\W*", label):
        return "\ue003"  # a citation like [12]
    before = m.string[max(0, m.start() - 1) : m.start()]
    after = m.string[m.end() : m.end() + 1]
    left = " " if re.fullmatch(r"[\w,.;)]", before) and label[:1].isalnum() else ""
    return left + label + (" " if after.isalnum() else "")


def _links(text: str) -> str:
    # "GPT-2(Radford et al., [2019](...))" has lost its space
    text = re.sub(r"(?<=\w)\((?=[^()\n]{0,80}\]\(\S*#bib)", " (", text)
    text = _LINK.sub(_link, text)
    text = re.sub(r"\s*\[[\ue003\s,;–-]*\ue003[\ue003\s,;–-]*\]", "", text)
    text = re.sub(r"\ue003[ \t,;]*", "", text)
    return re.sub(r"<(https?://[^\s>]+)>", r"\1", text)


def _hide_formulas(text: str) -> str:
    def mark(m: re.Match[str]) -> str:
        tex = re.sub(r"\\tag\{[^}]*\}", "", m[1])
        tex = re.sub(r"(?:\\q?quad|\s)+\((?:\d+|[A-Z]\.?\d+)[a-z]?\)\s*$", "", tex)
        tex = re.sub(r"(?<=\d)\{,\}(?=\d)", ",", tex)
        return f"{OPEN}{re.sub(r'\s+', ' ', tex).strip()}{CLOSE}"

    text = re.sub(r"(?<!\\)\$\$(.+?)\$\$", mark, text, flags=re.S)
    return re.sub(r"(?<![\\$])\$(?!\$)([^$\n]+?)(?<!\\)\$", mark, text)


def _notes(text: str) -> str:
    text = re.sub(r"(?:\b(\d{1,2}) \1 )?footnotemark:\s*\S+", " ", text)
    text = re.sub(r"\b(\d{1,2}) \1 footnotetext:\s*", "", text)
    return re.sub(r"(?<!\d)\s*(\d{1,2}) \1 \1 ?(?=[^\W\d]|[\"“(\[])", " [Note] ", text)


def _raised(m: re.Match[str]) -> str:
    inside = m[1].strip()
    if inside in ("st", "nd", "rd", "th"):
        return inside
    if re.fullmatch(r"[-−]?\d+", inside) and re.search(r"\b10$", m.string[: m.start()]):
        return f"^{inside}"
    return ""  # a footnote mark


def inline(text: str, web: bool) -> str:
    """One paragraph as plain text with $LaTeX$. Links and marked formulas are already handled."""
    text = re.sub(r"\s*\n\s*", " ", text)
    if web:
        text = mark_bare(undouble(_notes(text)))
    text = re.sub(r"<sup>(.*?)</sup>", _raised, text, flags=re.I)
    parts = re.split(f"({OPEN}[^{CLOSE}]*{CLOSE})", text)
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = f"${clean(part[1:-1]).strip()}$"
            continue
        part = html.unescape(_TAGS.sub(" ", part))
        part = re.sub(r"(?<=\d)\{,\}(?=\d)", ",", part)
        part = re.sub(r"\\([\\`*_{}\[\]()#+.!|$~&%-])", r"\1", part)
        part = _NUMBER_CITE.sub(_drop_cite, part)
        if i and part[:1].isalnum():
            part = " " + part
        if i + 1 < len(parts) and re.search(r"[\w.,;:)]$", part):
            part += " "
        parts[i] = part
    text = re.sub(r"\s+", " ", clean(_emphasis("".join(parts)))).strip()
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"([(\[])\s+(?=\S)", r"\1", text)
    text = re.sub(r"(?<=[\w$)])\.\.(?=\s|$)", ".", text)  # the note before it had a full stop too
    return re.sub(r"\s+([.,;:)])(?=\s|$|[)$])", r"\1", text).strip()


def _drop_cite(m: re.Match[str]) -> str:
    """[12, 13] is a citation. [0, 1] and [256, 480] are ranges."""
    return "" if all(0 < int(n) <= 200 for n in re.findall(r"\d+", m[0])) else m[0]


def _emphasis(text: str) -> str:
    """Drop * and _ around words, but not inside formulas."""
    formulas: list[str] = []

    def keep(m: re.Match[str]) -> str:
        formulas.append(m[0])
        return f"\ue004{len(formulas) - 1}\ue005"

    text = re.sub(r"\$[^$]+\$", keep, text)
    text = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w*])\*(?=[^\s*])([^*]+?)(?<=\S)\*(?![\w*])", r"\1", text)
    text = re.sub(r"(?<!\w)_(?=[^\s_])([^_]+?)(?<=\S)_(?!\w)", r"\1", text)
    text = text.replace("**", "")
    return re.sub("\ue004(\\d+)\ue005", lambda m: formulas[int(m[1])], text)


# --- blocks ------------------------------------------------------------------


def _is_formula(text: str) -> bool:
    rest = re.sub(r"\$[^$]+\$", "", text)
    return "$" in text and not re.search(r"[A-Za-z]{2}", rest) and len(re.findall(r"\d+", rest)) < 3


def _no_number(text: str) -> str:
    """'$E=mc^2$(3)' has the number of the equation at its end."""
    return re.sub(r"(?<=\$)[\s,.]*\(\d{1,3}(?:\.\d+)?[a-z]?\)$", "", text)


def _is_prose(text: str) -> bool:
    """False for rows of tables and labels inside pictures."""
    if _is_formula(text):
        return True
    words = re.sub(r"\$[^$]+\$", " ", text).split()
    plain = sum(bool(re.fullmatch(r"\W*[a-z][a-z'’-]*\W*", w)) for w in words)
    if not words:
        return False
    if _ENDS.search(text):
        return plain >= 3 and plain / len(words) > 0.3
    return plain >= 8 and plain / len(words) > 0.5


def _items(block: str) -> list[str]:
    out: list[str] = []
    for line in block.split("\n"):
        if _ITEM.match(line + " ") or not out:
            out.append(_ITEM.sub("", line + " ", count=1).strip())
        else:
            out[-1] = f"{out[-1]} {line}".strip()
    return out


def _web_block(block: str) -> list[str]:
    """In pages made from HTML a paragraph is one line. More lines are lists, formulas or tables."""
    lines = [line.strip() for line in block.split("\n") if line.strip()]
    lines = [line for line in lines if not re.match(r"^\W*(?:\d+ \d+ )?footnotetext:", line)]
    if not lines:
        return []
    if _ITEM.match(lines[0] + " "):
        return [text for item in _items("\n".join(lines)) if (text := inline(item, True))]
    found = [_no_number(inline(line, True)) for line in lines]
    if len(found) > 1 and all(_is_formula(t) for t in found):
        return [" ".join(found)]
    return [t for t in found if _CAPTION.match(t) or _is_prose(t)]


_REFERENCE = re.compile(r"\s*(?:[-*]\s+)?\[\d{1,3}\]\s+[A-Z].{20,}\b(?:19|20)\d\d\b", re.S)


def _print_block(block: str) -> list[str]:
    if all(re.match(r"\s*\|", line) for line in block.split("\n")):
        return []
    items = _items(block) if _ITEM.match(block) else [block]
    return [text for item in items if (text := _no_number(inline(item, False)))]


_GLUED_CAPTION = re.compile(r"(?<=[^\s*(])(?=(?:Figure|Table) \d+(?:[:.]| \|) )|(?<=[a-z]\.)(?=\*\*[A-Z])")
_GLUED_NOTE = re.compile(rf"(?<=[a-z{CLOSE})>][.)])(?=[a-z]{{2}})")


def _unglue(block: str) -> list[str]:
    """In "...author(s).probability distribution" a footnote ran into the rest of a paragraph."""
    out = []
    for piece in _GLUED_CAPTION.split(block):
        cut = None
        if re.match(r"\s*<sup>", piece) or _JUNK.match(piece):
            for m in _GLUED_NOTE.finditer(piece):
                word = re.search(r"\S*$", piece[: m.start()])[0]  # type: ignore[index]
                if not re.search(r"https?:|www\.|/", word):
                    cut = m.start()
                    break
        out += [piece[:cut], piece[cut:]] if cut else [piece]
    return out


_LONE = re.compile(r"^[*_ ]*(references|bibliography|acknowledge?ments?)[*_ ]*$", re.I | re.M)
_GLUED_HEADING = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})([A-Z][^\n]{2,100})$", re.M)


def _find_headings(text: str) -> str:
    """'1Introduction' and '4.1.1Data Source' are headings in pages that have lost their marks."""
    if len(re.findall(r"^#{2,6} |^-{3,}$", text, re.M)) > 3 or not re.search(r"^1Introduction$", text, re.M):
        return text
    if start := re.search(r"^Abstract$", text, re.M):  # above it is a menu with the same names
        text = "## Abstract" + text[start.end() :]
    now = [0]

    def mark(m: re.Match[str]) -> str:
        nonlocal now
        numbers = [int(n) for n in m[1].split(".")]
        k = len(numbers) - 1
        next_one = numbers[:k] == now[:k] and numbers[k] == (now[k] if len(now) > k else 0) + 1
        if not next_one or not re.search(r"[a-z]{3}", m[2]):
            return m[0]
        now = numbers
        return f"\n{'#' * (k + 2)} {m[1]} {m[2]}\n"

    return _GLUED_HEADING.sub(mark, text)


def _drop_big_citations(text: str) -> str:
    """Surveys have more than 200 references. Below that, `_drop_cite` does it."""
    found = [int(n) for n in re.findall(r"\[(\d{3,4})\](?!\()", text)]
    big = [n for n in found if 200 < n < 3000]
    if len(big) < 5:
        return text
    many = re.compile(r"(?<=[^\n]) ?\[\d{1,4}(?:, ?\d{1,4})*\](?!\()")
    top = max(big)
    return many.sub(lambda m: "" if all(0 < int(n) <= top for n in re.findall(r"\d+", m[0])) else m[0], text)


def _prepare(text: str, web: bool) -> str:
    text = text.replace("\r\n", "\n")
    if web:
        text = re.split(r"^Markdown Content:\s*$", text, maxsplit=1, flags=re.M)[-1]
        text = _find_headings(_drop_big_citations(text))
        # "Name\n----" and "Name\n====" are headings
        text = re.sub(r"^(?!\s*$)(.{1,250})\n(?:-{3,}|={3,})[ \t]*$", r"\n## \1\n", text, flags=re.M)
        text = re.sub(r"^#(?= .)", "", text, flags=re.M)  # "# Epochs 30 60" is a row of a table
    else:
        text = _hide_formulas(re.sub(r"\s*```.*?```", _code, text, flags=re.S))
        text = re.sub(r"<table\b.*?</table>", "\n\n", text, flags=re.S | re.I)
        text = re.sub(rf"(?<={CLOSE})(?=\*\*[A-Z])", "\n\n", text)
    text = _LONE.sub(r"\n## \1\n", text)
    return re.sub(r"(?m)^(#{2,6} .*|# .*)$", r"\n\1\n", _links(text))


def _code(m: re.Match[str]) -> str:
    """Keep pseudo-code that follows 'Algorithm 1 ...'. Other blocks are bits of pictures."""
    before = m.string[max(0, m.start() - 160) : m.start()].rstrip().rsplit("\n", 1)[-1]
    if not re.search(r"\*\*Algorithm\s*\d|^\W*Algorithm\s*\d", before):
        return "\n\n"
    return ": " + re.sub(r"\s*\n\s*", " ", m[0].strip("`\n ")) + "\n\n"


class _Reader:
    """Collects paragraphs into numbered sections, with the same ids as the other readers."""

    def __init__(self, web: bool, numbered: bool, top_level: int) -> None:
        self.web = web
        self.numbered, self.top_level = numbered, top_level
        self.out: list[tuple[str, str, str]] = []  # id, section, text
        self.counts: dict[str, int] = {}
        self.prefix, self.top, self.name = "s0", "Opening", "Opening"
        self.major, self.letters = 0, 0
        self.appendix = self.skipping = self.finished = False
        self.main = ""
        self.floating: list[str] = []

    def _write(self, text: str) -> None:
        if len(text) < 25 or not re.search(r"[A-Za-z]{2}", text):
            return
        self.counts[self.prefix] = n = self.counts.get(self.prefix, 0) + 1
        self.out.append((f"{self.prefix}.p{n}", self.name, text))

    def flush(self) -> None:
        self._write(self.main)
        self.main = ""
        for text in self.floating:
            self._write(text)
        self.floating = []

    def aside(self, text: str) -> None:
        """A caption or footnote. It may stand in the middle of a paragraph."""
        self.floating.append(text)
        if not self.main:
            self.flush()

    def add(self, text: str, item: bool = False) -> None:
        cut = bool(self.main) and not _ENDS.search(self.main)
        # A page break can come before a capital letter too: "the 34-layer" + "ResNet reduces ..."
        halfway = not self.web and len(self.main) > 40 and self.main[-1].isalnum()
        goes_on = halfway or text[:1].islower() or text[:1] in ("$", "(", ",")
        if self.main and (_is_formula(text) or (cut and goes_on) or (item and len(self.main) < 900)):
            if re.search(r"[a-z]-$", self.main) and text[:1].islower():
                self.main = self.main[:-1] + text
            else:
                self.main = f"{self.main} {text}"
            return
        self.flush()
        self.main = text

    def references(self) -> None:
        """A list of references without a heading. What follows is an appendix."""
        self.flush()
        if not self.appendix:
            self.appendix = True
            self._open("a1", "Appendix")

    def heading(self, level: int, name: str) -> None:
        self.flush()
        if self.finished:
            return
        if _LAST.match(name):
            self.finished = self.skipping = True
            return
        self.skipping = bool(SKIP.match(name))
        main = re.match(r"(\d{1,2}|[IVX]{1,5})\.?\s+\S", name)
        sub = re.match(r"(?:\d{1,2}|[A-Z])(?:\.\d{1,2})+\.?\s", name)
        letter = re.match(r"(?:Appendix\s+)?([A-Z])[.:]?\s+\S", name)
        named = bool(re.match(r"appendi(?:x|ces)\b|supplement", name, re.I))
        named = named or (self.numbered and self.major > 2 and bool(re.match(r"A[.:]\s+\S", name)))
        if named or (letter and self.appendix and not sub):
            self.appendix = True
            self.letters = ord(letter[1]) - 64 if letter else max(self.letters, 1)
            self._open(f"a{self.letters}", name)
        elif self.skipping:
            if re.search(r"references|bibliography", name, re.I):
                self.appendix = True  # whatever comes after the references
                self._open("a1", "Appendix")
        elif sub:
            if name[0].isalpha() and self.appendix and self.letters != ord(name[0]) - 64:
                self.letters = ord(name[0]) - 64
                self._open(f"a{self.letters}", f"Appendix {name[0]}")
            self._under(name)
        elif self.appendix:
            self._under(name)
        elif main:
            n = int(main[1]) if main[1].isdigit() else 0
            self.major = n if n > self.major else self.major + 1
            self._open(f"s{self.major}", name)
        elif _BIG_NAMES.match(name) or self.prefix == "s0" or (not self.numbered and level <= self.top_level):
            self.major += 1
            self._open(f"s{self.major}", name)
        else:
            self._under(name)

    def _open(self, prefix: str, name: str) -> None:
        self.prefix, self.top, self.name = prefix, name[:120], name[:120]

    def _under(self, name: str) -> None:
        self.name = f"{self.top} > {name[:120]}"


def _blocks(text: str, web: bool) -> list[tuple[int, str]]:
    """(level of the heading or 0, text) for each block."""
    out: list[tuple[int, str]] = []
    for block in re.split(r"\n[ \t]*\n", text):
        if not block.strip() or re.fullmatch(r"\s*[-*_]{3,}\s*", block):
            continue
        m = re.fullmatch(r"\s*(#{1,6})\s+(.*?)\s*#*\s*", block)
        if not m:
            out.append((0, block.strip("\n")))
            continue
        name = inline(m[2], web).rstrip(".:")
        if _NOT_A_SECTION.match(name):
            out.append((0, name + "."))
        elif name:
            out.append((len(m[1]), name))
    return out


def read(text: str) -> tuple[str, str, list[tuple[str, str, str]]]:
    """Title, abstract, and (id, section, text) for each paragraph."""
    web = is_web_style(text)
    title = ""
    if web and (m := re.search(r"^Title:\s*(.+)$", text[:3000], re.M)):
        title = inline(m[1], True)
    blocks = _blocks(_prepare(text, web), web)
    if not title:
        title = next((name for level, name in blocks if level == 1), "")

    start = next((i for i, (n, t) in enumerate(blocks) if n and re.match(r"\W*abstract\W*$", t, re.I)), -1)
    abstract: list[str] = []
    after = start + 1
    while start >= 0 and after < len(blocks) and not blocks[after][0]:
        found = _web_block(blocks[after][1]) if web else _print_block(blocks[after][1])
        abstract += [t for t in found if not _CAPTION.match(t) and not _JUNK.match(t)]
        after += 1

    levels = [level for level, name in blocks[after:] if level and not SKIP.match(name)]
    numbered = sum(bool(re.match(r"\d{1,2}\.?\s", t)) for level, t in blocks if level) >= 2
    reader = _Reader(web, numbered, min(levels, default=2))
    if sum(map(len, abstract)) > 4000:  # there is no heading between the abstract and the paper
        for t in abstract[1:]:
            reader.add(t)
        abstract = abstract[:1]
    for level, block in blocks[after:]:
        if level:
            if not (level == 1 and block == title):
                reader.heading(level, block)
        elif reader.skipping:
            continue
        elif reader.major > 1 and _REFERENCE.match(block):
            reader.references()
        else:
            for piece in [block] if web else _unglue(block):
                _paragraph(reader, piece, web)
    reader.flush()
    passages = reader.out
    if start < 0 and any(i.startswith("s1.") for i, _, _ in passages):
        passages = [p for p in passages if not p[0].startswith("s0.")]  # authors and addresses
    return title, " ".join(abstract), passages


def _paragraph(reader: _Reader, block: str, web: bool) -> None:
    note = not web and bool(re.match(r"\s*<sup>", block))
    item = bool(_ITEM.match(block.split("\n", 1)[0] + " "))
    for text in _web_block(block) if web else _print_block(block):
        if _JUNK.match(text):
            continue
        if note or _CAPTION.match(text):
            reader.aside(text)
        elif web or _is_formula(text) or len(re.findall(r"[^\W\d]{2,}", text)) > 3:
            reader.add(text, item)
