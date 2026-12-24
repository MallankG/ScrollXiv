"""Get a paper as numbered passages: arXiv's HTML, its PDF, the copy at Hugging Face, or only the abstract."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import io
import json
import re
import time
from collections.abc import Callable, Iterator
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Literal

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag
from pydantic import BaseModel

from ..schema import PaperText, Passage
from . import markdown
from .errors import FetchError
from .untrusted import clean

ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_OAI = "https://oaipmh.arxiv.org/oai"
ARXIV_HTML = "https://arxiv.org/html"
ARXIV_PDF = "https://export.arxiv.org/pdf"
HF_PAPERS = "https://huggingface.co/api/papers"
HF_MARKDOWN = "https://huggingface.co/papers"

# The daily job uses the same file, see daily/src/scrollxiv_daily/arxiv.py
ARXIV_LOCK = Path.home() / ".cache" / "scrollxiv" / "arxiv.lock"

SECONDS_BETWEEN = 3.0
RETRY_WAITS = (5.0, 20.0)  # seconds before the second and third try
LONGEST_WAIT = 60.0
KEEP_SECONDS = 24 * 3600
MAX_BYTES = 40_000_000
MAX_PAGES = 80
ENOUGH_TEXT = 2000  # characters of body text; less than this means the page is not the real paper
LONGEST_PASSAGE = 2400

_NEW_ID = re.compile(r"\d{4}\.\d{4,5}")
_OLD_ID = re.compile(r"[a-z-]+(?:\.[A-Z]{2})?/\d{7}")


class Fetched(BaseModel):
    paper: PaperText
    source: Literal["html", "pdf", "huggingface", "abstract"]
    notes: list[str] = []

    @property
    def abstract_only(self) -> bool:
        return self.source == "abstract"


def is_abstract_only(paper: PaperText) -> bool:
    return all(p.id.startswith("abs.") for p in paper.passages)


def split_id(text: str) -> tuple[str, int | None]:
    """'https://arxiv.org/abs/1706.03762v7' becomes ('1706.03762', 7)."""
    text = re.sub(r"^(?:https?://)?(?:www\.|export\.)?arxiv\.org/(?:abs|pdf|html)/", "", text.strip())
    text = re.sub(r"^arxiv:\s*", "", text, flags=re.I).removesuffix(".pdf").rstrip("/")
    m = re.fullmatch(rf"({_NEW_ID.pattern}|{_OLD_ID.pattern})(?:v(\d+))?", text)
    if not m:
        raise FetchError(f"'{text[:60]}' is not an arXiv id. It should look like 1706.03762.")
    return m[1], int(m[2]) if m[2] else None


# --- polite downloads ------------------------------------------------------


class Throttle:
    """One request per 3 seconds for every process on this computer that uses the same file."""

    def __init__(
        self,
        path: Path,
        seconds: float = SECONDS_BETWEEN,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.path, self.seconds, self._now, self._sleep = path, seconds, now, sleep

    @contextlib.contextmanager
    def turn(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)  # held during the request, so there is only one at a time
            f.seek(0)
            try:
                last = float(f.read() or 0)
            except ValueError:
                last = 0.0
            wait = min(last + self.seconds - self._now(), self.seconds)
            if wait > 0:
                self._sleep(wait)
            try:
                yield
            finally:
                f.seek(0)
                f.truncate()
                f.write(str(self._now()))
                f.flush()


class _TryAgain(FetchError):
    """The server is busy or the connection broke. `wait` is what the server asked for."""

    def __init__(self, message: str, wait: float = 0.0) -> None:
        super().__init__(message, temporary=True)
        self.wait = wait


def _retry_after(r: httpx.Response) -> float:
    raw = r.headers.get("retry-after", "").strip()
    if raw.isdigit():
        return float(raw)
    try:
        when = parsedate_to_datetime(raw)
    except ValueError:
        return 0.0
    return max(0.0, when.timestamp() - time.time())


class Downloader:
    def __init__(
        self,
        cache_dir: Path,
        client: httpx.Client | None = None,
        throttle: Throttle | None = None,
        now: Callable[[], float] = time.time,
        hf_token: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.cache = cache_dir / "papers"
        self.throttle = throttle or Throttle(ARXIV_LOCK)
        self._now, self._sleep = now, sleep
        self._down: set[str] = set()  # hosts that failed three times in a row
        self._hf_token = hf_token
        self.client = client or httpx.Client(
            timeout=60, follow_redirects=True, headers={"User-Agent": "scrollxiv-gen/0.1 (paper explainer)"}
        )

    def get(self, url: str) -> bytes:
        """The body, from the 24-hour cache if possible. Raises FetchError with a plain reason."""
        path = self.cache / hashlib.sha256(url.encode()).hexdigest()
        with contextlib.suppress(OSError):
            if self._now() - path.stat().st_mtime < KEEP_SECONDS:
                return path.read_bytes()
        host = httpx.URL(url).host
        body = self._patiently(url, host)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".part")
        temp.write_bytes(body)
        temp.replace(path)
        return body

    def _patiently(self, url: str, host: str) -> bytes:
        waits = () if host in self._down else RETRY_WAITS
        for wait in (*waits, None):
            try:
                with self.throttle.turn() if host.endswith("arxiv.org") else contextlib.nullcontext():
                    body = self._download(url, host)
                self._down.discard(host)
                return body
            except _TryAgain as error:
                if wait is None or error.wait > LONGEST_WAIT:
                    self._down.add(host)
                    raise
                self._sleep(max(wait, error.wait))  # other programs may use arXiv meanwhile
        raise AssertionError("unreachable")

    def _download(self, url: str, host: str) -> bytes:
        headers = {}
        if host == "huggingface.co" and self._hf_token:
            headers["Authorization"] = f"Bearer {self._hf_token}"
        try:
            with self.client.stream("GET", url, headers=headers) as r:
                if r.status_code in (408, 425, 429) or r.status_code >= 500:
                    raise _TryAgain(f"{host} answered {r.status_code}", _retry_after(r))
                if r.status_code != 200:
                    raise FetchError(f"{host} answered {r.status_code}", r.status_code not in (404, 410))
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise FetchError(f"the file from {host} is larger than {MAX_BYTES // 1_000_000} MB")
                return bytes(body)
        except httpx.ProxyError as error:  # this network does not allow the host, so waiting is useless
            raise FetchError(f"could not reach {host} (ProxyError)", temporary=True) from error
        except httpx.HTTPError as error:
            raise _TryAgain(f"could not reach {host} ({type(error).__name__})") from error


# --- facts about the paper -------------------------------------------------


class _Meta(BaseModel):
    title: str
    authors: list[str]
    abstract: str
    version: int | None = None
    license: str | None = None


def _line(text: str) -> str:
    return re.sub(r"\s+", " ", clean(text)).strip()


def parse_atom(body: bytes) -> _Meta | None:
    entry = BeautifulSoup(body, "xml").find("entry")
    if not entry or not entry.find("title") or not entry.find("summary"):
        return None
    link = entry.find("id")
    if not link or "/api/errors" in link.text:
        return None
    version = re.search(r"v(\d+)$", link.text.strip())
    return _Meta(
        title=_line(entry.find("title").text),
        abstract=_line(entry.find("summary").text),
        authors=[_line(a.find("name").text) for a in entry.find_all("author") if a.find("name")],
        version=int(version[1]) if version else None,
    )


def parse_oai_license(body: bytes) -> str | None:
    found = BeautifulSoup(body, "xml").find("license")
    return _line(found.text) or None if found else None


def parse_hf(body: bytes) -> _Meta | None:
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict) or not data.get("title") or not data.get("summary"):
        return None
    authors = [_line(a["name"]) for a in data.get("authors") or [] if a.get("name") and not a.get("hidden")]
    return _Meta(title=_line(data["title"]), abstract=_line(data["summary"]), authors=authors)


def _metadata(get: Downloader, paper_id: str, notes: list[str]) -> _Meta | None:
    meta = None
    try:
        meta = parse_atom(get.get(f"{ARXIV_API}?id_list={paper_id}&max_results=1"))
        if meta is None:
            notes.append("arXiv's list does not know this id")
    except FetchError as error:
        notes.append(f"arXiv details: {error}")
    if meta:
        try:
            url = f"{ARXIV_OAI}?verb=GetRecord&metadataPrefix=arXiv&identifier=oai:arXiv.org:{paper_id}"
            meta.license = parse_oai_license(get.get(url))
        except FetchError as error:
            notes.append(f"license unknown: {error}")
        return meta
    try:
        meta = parse_hf(get.get(f"{HF_PAPERS}/{paper_id}"))
        if meta:
            notes.append("details came from Hugging Face; version and license are unknown")
    except FetchError as error:
        notes.append(f"Hugging Face details: {error}")
    return meta


# --- HTML ------------------------------------------------------------------

_DROP = (
    "script, style, noscript, template, nav, header, footer, button, svg, img, .ltx_bibliography, .ltx_TOC, "
    ".ltx_page_navbar, .ltx_page_header, .ltx_page_footer, .ltx_authors, .ltx_dates, .ltx_ERROR, "
    ".ltx_role_affiliation, .ltx_tag_note, .ltx_tag_equation, .ltx_tag_equationgroup, .ltx_tag_item, "
    ".ltx_note_mark, .ltx_role_footnotemark, .ltx_index, "
    ".ltx_acknowledgements, .ltx_pagination, .package-alerts, .ltx_rdf"
)
_INVISIBLE = re.compile(
    r"display:none|visibility:hidden|opacity:0(?:\.0+)?(?:;|$)"
    r"|font-size:0*(?:\.0\d*)?(?:px|pt|em|%)?(?:;|$)|font-size:0*[01]?(?:\.\d+)?(?:px|pt|%)(?:;|$)"
    r"|(?<![-\w])(?:--ltx-fg-)?color:(?:#fff(?:fff)?(?![0-9a-f])|white|transparent|rgb\(255,255,255\))",
    re.I,
)
_BLOCKS = {
    "div",
    "p",
    "table",
    "tr",
    "ul",
    "ol",
    "li",
    "section",
    "figure",
    "figcaption",
    "blockquote",
    "dl",
    "dt",
    "dd",
}


def _hide(soup: Tag) -> None:
    """Remove navigation, references, and anything a reader could not see."""
    for tag in soup.select(_DROP):
        tag.decompose()
    for cite in soup.select("cite"):  # "[12, 13]" would look like numbers from the paper
        if not re.search(r"[A-Za-z]", cite.get_text()):
            cite.decompose()
    for tag in soup.find_all(attrs={"hidden": True}) + soup.find_all(attrs={"style": True}):
        if tag.decomposed or tag.attrs is None:
            continue
        style = re.sub(r"\s+", "", str(tag.get("style", "")))
        if tag.has_attr("hidden") or _INVISIBLE.search(style):
            tag.decompose()


def _tex(math: Tag) -> str:
    source = math.get("alttext")
    if not source:
        note = math.find("annotation", attrs={"encoding": "application/x-tex"})
        source = note.text if note else math.get_text(" ")
    source = re.sub(r"%\s*\n", " ", str(source))
    source = re.sub(r"\\(?:displaystyle|textstyle|scriptstyle)\b\s*", "", source)
    return _line(source)


def _flat(node: Tag) -> str:
    """Readable text with formulas as $LaTeX$."""
    out: list[str] = []

    def walk(tag: Tag) -> None:
        for child in tag.children:
            if isinstance(child, NavigableString):
                if type(child) is NavigableString:  # not a comment
                    out.append(str(child))
            elif child.name == "math":
                out.append(f"${_tex(child)}$")
            elif child.name in ("td", "th") and "ltx_eqn_cell" not in (child.get("class") or []):
                walk(child)
                out.append(" | ")
            elif child.name == "br":
                out.append(" ")
            elif child.name == "tr" and "ltx_eqn_row" not in (child.get("class") or []):
                walk(child)
                out.append(" ; ")
            else:
                note = "ltx_note" in (child.get("class") or [])
                out.append(" (" if note else "")
                walk(child)
                out.append(") " if note else " " if child.name in _BLOCKS else "")

    walk(node)
    text = _line("".join(out))
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)  # emptied citations and notes
    text = re.sub(r"\s+([.,;:)])", r"\1", text)
    text = re.sub(r"(?:\s*\|)*\s*;(?:\s*[;|])*", ";", text) if " | " in text else text
    return _line(re.sub(r"[\s|;]+$", "", text) if " | " in text else text)


def _pieces(text: str) -> list[str]:
    """Split very long paragraphs at sentence ends."""
    if len(text) <= LONGEST_PASSAGE:
        return [text]
    out, current = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z$(])", text):
        while len(sentence) > LONGEST_PASSAGE:  # tables and lists without sentences
            cut = sentence.rfind(" ", 0, LONGEST_PASSAGE)
            cut = cut if cut > 0 else LONGEST_PASSAGE
            out += [current] if current else []
            out.append(sentence[:cut])
            current, sentence = "", sentence[cut:].strip()
        if current and len(current) + len(sentence) > LONGEST_PASSAGE:
            out.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
    return [*out, current] if current else out


_SKIP_SECTIONS = re.compile(
    r"^\W*(?:[\dA-Z.]*\s+)?(?:references|bibliography|acknowledge?ments?|author contributions|"
    r"neurips paper checklist)\W*$",
    re.I,
)


def parse_html(body: bytes) -> tuple[_Meta | None, list[Passage]]:
    """arXiv pages come from LaTeXML: sections `ltx_section`, paragraphs `ltx_para`, formulas in `alttext`."""
    soup = BeautifulSoup(body, "lxml", from_encoding="utf-8")  # arXiv always sends UTF-8
    root = soup.select_one("article.ltx_document") or soup.select_one(".ltx_document")
    if root is None:
        return None, []
    authors = [_line(a.get_text(" ")) for a in root.select(".ltx_authors .ltx_personname")]
    _hide(root)
    title = root.select_one(".ltx_title_document")
    abstract = root.select_one(".ltx_abstract")
    abstract_text = ""
    if abstract:
        for heading in abstract.select(".ltx_title"):
            heading.decompose()
        abstract_text = _flat(abstract)
        abstract.decompose()

    passages: list[Passage] = []
    tops = [
        t
        for t in root.select("section.ltx_section, section.ltx_appendix, section.ltx_chapter")
        if not t.find_parent("section", class_=re.compile(r"ltx_(section|appendix|chapter)$"))
    ]
    counts = {"s": 0, "a": 0}
    if not tops:  # short papers without sections
        passages += _section(root, "s1", "Main text")
    else:
        intro = [c for c in root.find_all("div", class_="ltx_para") if not c.find_parent("section")]
        loose = [t for c in intro for t in _pieces(_flat(c)) if len(t) > 40]
        passages += [Passage(id=f"s0.p{i}", section="Opening", text=t) for i, t in enumerate(loose, start=1)]
    for top in tops:
        kind = "a" if "ltx_appendix" in top["class"] else "s"
        counts[kind] += 1
        name = _heading(top)
        if _SKIP_SECTIONS.match(name):
            continue
        passages += _section(top, f"{kind}{counts[kind]}", name)
    meta = None
    if title and abstract_text:
        meta = _Meta(title=_flat(title), authors=[a for a in authors if a], abstract=abstract_text)
    return meta, passages


def _heading(section: Tag) -> str:
    for child in section.find_all(class_="ltx_title", recursive=False):
        return _flat(child)[:120]
    return ""


def _section(top: Tag, prefix: str, name: str) -> list[Passage]:
    out: list[Passage] = []
    n = 0
    wanted = re.compile(r"^(ltx_para|ltx_figure|ltx_table|ltx_float|ltx_theorem|ltx_proof|ltx_listing)$")
    for block in top.find_all(class_=wanted):
        # Take the outermost block only, so nothing is counted twice.
        parent = block.find_parent(class_=wanted)
        if parent is not None and (parent is not top and top in parent.parents):
            continue
        section = name
        inner = block.find_parent("section")
        if inner is not None and inner is not top:
            sub = _heading(inner)
            if _SKIP_SECTIONS.match(sub):
                continue
            section = f"{name} > {sub}" if sub else name
        for text in _pieces(_flat(block)):
            if len(text) < 3 or not re.search(r"\w", text):
                continue
            n += 1
            out.append(Passage(id=f"{prefix}.p{n}", section=section, text=text))
    return out


# --- PDF -------------------------------------------------------------------

_KNOWN = (
    r"abstract|introduction|background|related works?|preliminaries|methods?|methodology|approach|model|"
    r"experiments?|results?|evaluation|analysis|discussion|limitations?|conclusions?|references|bibliography|"
    r"acknowledge?ments?|appendix|supplementary materials?"
)
_NUMBERED = re.compile(r"^(?P<n>\d{1,2})(?:\.\d{1,2}){0,2}\.?\s+(?P<t>[A-Z][^.!?=]{2,70})$")
_NAMED = re.compile(rf"^(?:{_KNOWN})\s*:?$", re.I)
_LETTERED = re.compile(r"^(?:Appendix\s+)?(?P<n>[A-H])(?:\.\d{1,2})?\.?\s+(?P<t>[A-Z][^.!?=]{2,70})$")


def parse_pdf(body: bytes) -> list[Passage]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(body))
        pages = [page.extract_text() or "" for page in reader.pages[:MAX_PAGES]]
    except Exception as error:  # pypdf raises many kinds of errors on damaged files
        raise FetchError(f"the PDF could not be read ({type(error).__name__})") from error
    return passages_from_pages(pages)


def passages_from_pages(pages: list[str]) -> list[Passage]:
    seen: dict[str, int] = {}
    split = [[_line(row) for row in page.splitlines()] for page in pages]
    for rows in split:
        for row in {re.sub(r"\d+", "#", r) for r in rows}:
            seen[row] = seen.get(row, 0) + 1
    limit = max(3, len(pages) // 2)  # rows on this many pages are headers or footers

    out: list[Passage] = []
    prefix, name, n = "s0", "Opening", 0
    major, skipping, appendix = 0, False, False
    buffer = ""

    def flush() -> None:
        nonlocal buffer, n
        for text in _pieces(buffer.strip()) if len(buffer.strip()) > 40 else []:
            n += 1
            out.append(Passage(id=f"{prefix}.p{n}", section=name, text=text))
        buffer = ""

    for rows in split:
        for row in rows:
            if not row or re.fullmatch(r"\d{1,4}", row) or row.startswith("arXiv:"):
                continue
            if seen[re.sub(r"\d+", "#", row)] >= limit and len(row) < 120:
                continue
            numbered, lettered = _NUMBERED.match(row), _LETTERED.match(row)
            named = _NAMED.match(row)
            if numbered and not appendix and major <= int(numbered["n"]) <= major + 1:
                flush()
                if int(numbered["n"]) != major:
                    major = int(numbered["n"])
                    prefix, n = f"s{major}", 0
                name, skipping = row, bool(_SKIP_SECTIONS.match(row))
                continue
            if named or (lettered and (appendix or skipping)):
                flush()
                skipping = bool(_SKIP_SECTIONS.match(row)) or row.lower().startswith("abstract")
                if lettered or row.lower().startswith(("appendix", "supplementary")):
                    letter = "ABCDEFGH".index(lettered["n"]) + 1 if lettered else 1
                    if not appendix or f"a{letter}" != prefix:
                        prefix, n = f"a{letter}", 0
                    appendix = True
                elif not skipping:
                    major += 1
                    prefix, n = f"s{major}", 0
                name = row
                continue
            if skipping:
                continue
            if buffer.endswith("-") and row[:1].islower():
                buffer = buffer[:-1] + row
            else:
                buffer = f"{buffer} {row}".strip()
            if len(buffer) > 700 and re.search(r"[.!?]$", row):
                flush()
    flush()
    if any(p.id.startswith("s1.") for p in out):
        out = [p for p in out if not p.id.startswith("s0.")]  # title, authors and abstract
    return out


# --- Markdown from Hugging Face --------------------------------------------


def parse_markdown(body: bytes) -> tuple[_Meta | None, list[Passage]]:
    text = body.decode("utf-8", errors="replace")
    if re.match(r"\s*<(?:!doctype|html)\b", text, re.I):  # an error page
        return None, []
    title, abstract, found = markdown.read(text)
    passages: list[Passage] = []
    counts: dict[str, int] = {}
    for passage_id, section, long in found:
        prefix = passage_id.rsplit(".", 1)[0]
        for piece in _pieces(long):
            counts[prefix] = n = counts.get(prefix, 0) + 1
            passages.append(Passage(id=f"{prefix}.p{n}", section=section, text=piece))
    meta = _Meta(title=title, authors=[], abstract=abstract) if title and abstract else None
    return meta, passages


# --- all together ----------------------------------------------------------


def _body_size(passages: list[Passage]) -> int:
    return sum(len(p.text) for p in passages)


def fetch_paper(text_id: str, get: Downloader) -> Fetched:
    paper_id, version = split_id(text_id)
    notes: list[str] = []
    meta = _metadata(get, paper_id, notes)
    asked = f"{paper_id}v{version}" if version else paper_id

    passages: list[Passage] = []
    busy = False
    source: Literal["html", "pdf", "huggingface", "abstract"] = "abstract"
    try:
        page_meta, found = parse_html(get.get(f"{ARXIV_HTML}/{asked}"))
        meta = meta or page_meta
        if _body_size(found) >= ENOUGH_TEXT:
            passages, source = found, "html"
        else:
            notes.append("the HTML page has too little text")
    except FetchError as error:
        notes.append(f"HTML version: {error}")
        busy = error.temporary
    if not passages:
        try:
            found = parse_pdf(get.get(f"{ARXIV_PDF}/{asked}"))
            if _body_size(found) >= ENOUGH_TEXT:
                passages, source = found, "pdf"
            else:
                notes.append("the PDF has too little readable text")
        except FetchError as error:
            notes.append(f"PDF version: {error}")
            busy = busy or error.temporary
    if not passages:
        try:
            body = get.get(f"{HF_MARKDOWN}/{paper_id}.md")
            page_meta, found = parse_markdown(body)
            meta = meta or page_meta
            if _body_size(found) >= ENOUGH_TEXT:
                passages, source = found, "huggingface"
                has = markdown.web_version(body.decode("utf-8", errors="replace"), paper_id)
                notes.append("the text came from Hugging Face")
                if version and has != version:
                    notes.append(f"this may not be version {version}: Hugging Face has v{has or '?'}")
                version = has or version
            else:
                notes.append("Hugging Face has too little text")
        except FetchError as error:
            notes.append(f"Hugging Face text: {error}")
            busy = busy or error.temporary
    if meta is None:
        raise FetchError(f"Could not find paper {paper_id}. " + "; ".join(notes), temporary=busy)
    if source == "abstract" and busy:
        # The full text exists or may exist. A poorer video would stay, so wait instead.
        raise FetchError(
            f"The full text is not available now, try paper {paper_id} later. " + "; ".join(notes),
            temporary=True,
        )
    if source == "abstract":
        notes.append("only the abstract could be read, so the video can only cover what the abstract says")

    abstract = [
        Passage(id=f"abs.p{i}", section="Abstract", text=t)
        for i, t in enumerate(_pieces(meta.abstract), start=1)
    ]
    paper = PaperText(
        id=paper_id,
        version=version or meta.version,
        title=meta.title,
        authors=meta.authors,
        abstract=meta.abstract,
        license=meta.license,
        passages=abstract + passages,
    )
    return Fetched(paper=paper, source=source, notes=notes)
