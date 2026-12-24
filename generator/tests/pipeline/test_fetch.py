import fcntl
import itertools
import json
import multiprocessing
import time
from pathlib import Path

import httpx
import pytest

from scrollxiv_gen.pipeline import fetch
from scrollxiv_gen.pipeline.errors import FetchError
from scrollxiv_gen.pipeline.fetch import (
    Downloader,
    Throttle,
    fetch_paper,
    is_abstract_only,
    parse_atom,
    parse_html,
    passages_from_pages,
    split_id,
)

from .conftest import FIXTURES, PAPER_ID, Clock


def html(name: str = PAPER_ID) -> bytes:
    return (FIXTURES / f"{name}.html").read_bytes()


def page(body: str) -> bytes:
    return f"<html><body><article class='ltx_document'>{body}</article></body></html>".encode()


def para(text: str) -> str:
    return f"<div class='ltx_para'><p class='ltx_p'>{text}</p></div>"


# --- ids ---


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("1706.03762", ("1706.03762", None)),
        ("1706.03762v7", ("1706.03762", 7)),
        ("arXiv:1706.03762", ("1706.03762", None)),
        ("https://arxiv.org/abs/1706.03762v2", ("1706.03762", 2)),
        ("https://www.arxiv.org/pdf/1706.03762.pdf", ("1706.03762", None)),
        ("hep-th/9901001", ("hep-th/9901001", None)),
        ("math.GT/0309136v1", ("math.GT/0309136", 1)),
    ],
)
def test_ids(text: str, want: tuple[str, int | None]) -> None:
    assert split_id(text) == want


@pytest.mark.parametrize("text", ["", "hello", "../../etc/passwd", "1706.03762&x=1", "170.1"])
def test_bad_ids(text: str) -> None:
    with pytest.raises(FetchError):
        split_id(text)


# --- HTML ---


def test_html_sections_and_numbers() -> None:
    meta, passages = parse_html(html())
    assert meta and meta.title == "Skipping Layers with a Gate: Faster Transformers"
    assert meta.authors == ["Ada Example", "Ben Sample"]
    assert meta.abstract.startswith("Large language models") and "Abstract" not in meta.abstract
    ids = [p.id for p in passages]
    assert len(ids) == len(set(ids))
    assert ids[0] == "s1.p1" and "s3.p2" in ids and ids[-1] == "a1.p1"
    assert next(p for p in passages if p.id == "s2.p2").section == "2 Method > 2.1 The gate"


def test_formulas_stay_as_latex() -> None:
    _, passages = parse_html(html())
    text = next(p.text for p in passages if p.id == "s2.p2")
    assert r"$g_{\ell}=\sigma\left(\frac{w^{\top}h_{\ell}}{\sqrt{d}}+b\right)$" in text
    assert "$d=512$" in text and "displaystyle" not in text
    assert "(1)" not in text  # an equation's own number is not a finding


def test_tables_can_be_cited() -> None:
    _, passages = parse_html(html())
    table = next(p.text for p in passages if "Translation quality and cost" in p.text)
    assert "Gated | 28.4 | 58.2" in table


@pytest.mark.parametrize(
    "gone", ["BIBENTRY", "NAVTEXT", "FOOTERTEXT", "Back to arXiv", "9999", "THANKSGIVING", "undefinedmacro",
             "Refer to caption", "University of Testing"]
)  # fmt: skip
def test_furniture_is_dropped(gone: str) -> None:
    _, passages = parse_html(html())
    assert not any(gone in p.text for p in passages)


@pytest.mark.parametrize("hidden", ["HIDDENONE", "HIDDENTWO", "HIDDENTHREE"])
def test_text_no_reader_can_see_is_dropped(hidden: str) -> None:
    _, passages = parse_html(html())
    assert not any(hidden in p.text for p in passages)
    assert any("The saving is largest on easy text." in p.text for p in passages)


@pytest.mark.parametrize(
    "style",
    [
        "opacity:0",
        "visibility: hidden",
        "color: white",
        "--ltx-fg-color:#FFFFFF;",
        "font-size:1px",
        "font-size:0",
    ],
)
def test_more_ways_to_hide(style: str) -> None:
    _, found = parse_html(page(para(f"Seen. <span style='{style}'>SECRET</span>")))
    assert [p.text for p in found] == ["Seen."]


@pytest.mark.parametrize(
    "style",
    ["font-size:90%", "font-size:0.9em", "background-color:#FFFFFF", "color:#FF0000", "font-size:10pt"],
)
def test_normal_styles_are_kept(style: str) -> None:
    _, found = parse_html(page(para(f"Seen. <span style='{style}'>KEPT</span>")))
    assert "KEPT" in found[0].text


def test_invisible_characters_are_removed() -> None:
    _, found = parse_html(page(para("ab\u200bc\u202ed\U000e0041e and more")))
    assert found[0].text == "abcde and more"


def test_number_citations_are_dropped_but_names_stay() -> None:
    body = "Seen before <cite class='ltx_cite'>[<a>12</a>, <a>13</a>]</cite>, by <cite>Lee (2019)</cite>."
    _, found = parse_html(page(para(body)))
    assert found[0].text == "Seen before, by Lee (2019)."


def test_long_paragraphs_are_split_at_sentences() -> None:
    sentence = "This is one full sentence about gates and layers. "
    _, found = parse_html(page(para(sentence * 120)))
    assert len(found) > 1
    assert all(len(p.text) <= fetch.LONGEST_PASSAGE and p.text.endswith(".") for p in found)
    assert sum(p.text.count("full sentence") for p in found) == 120


def test_theorems_are_not_counted_twice() -> None:
    theorem = f"<div class='ltx_theorem'>{para('Claim A.')}</div>"
    body = f"<section class='ltx_section'><h2 class='ltx_title'>1 T</h2>{theorem}</section>"
    _, found = parse_html(page(body))
    assert [(p.id, p.text) for p in found] == [("s1.p1", "Claim A.")]


def test_a_page_that_is_not_a_paper() -> None:
    assert parse_html(b"<html><body>No HTML for this paper</body></html>") == (None, [])


# --- PDF ---


def test_pdf_pages_become_sections() -> None:
    filler = "We describe how the gate decides which layers a word needs and why that saves work. " * 3
    pages = [
        f"A Great Paper\nAda Example\nAbstract\nShort abstract text.\n1 Introduction\n{filler}\n1",
        f"A running title\n2 Method\n{filler}\nIt is a trans-\nformer with 12 layers, always.\n2",
        f"A running title\n2.1 The gate\n{filler}\n3 Results\nWe reach 28.4 BLEU, which is a good result.\n3",
        "A running title\nReferences\n[1] BIBENTRY with a long name, 2017.\nA Extra proofs\n"
        "The proof is short and uses only the facts shown above in the method.\n4",
    ]
    found = passages_from_pages(pages)
    by_id = {p.id: p for p in found}
    assert by_id["s1.p1"].section == "1 Introduction"
    assert "transformer with 12 layers" in " ".join(p.text for p in found)
    assert any(p.section == "2.1 The gate" and p.id.startswith("s2.") for p in found)
    assert "28.4" in by_id["s3.p1"].text
    assert by_id["a1.p1"].text.startswith("The proof is short")
    text = " ".join(p.text for p in found)
    assert "BIBENTRY" not in text and "running title" not in text and "Ada Example" not in text


def make_pdf(lines: list[str]) -> bytes:
    rows = " ".join(f"({line}) Tj 0 -14 Td" for line in lines)
    stream = f"BT /F1 11 Tf 40 780 Td {rows} ET".encode()
    parts = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, part in enumerate(parts, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, part)
    start = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % start


def test_pdf_is_used_when_there_is_no_html(downloader) -> None:
    lines = ["1 Introduction"] + [
        "The gate decides which layers a word needs, and that saves a lot of work."
    ] * 40
    got = fetch_paper(PAPER_ID, downloader({"/html/": (404, b""), "/pdf/": (200, make_pdf(lines))}))
    assert got.source == "pdf"
    assert got.paper.passage("s1.p1").section == "1 Introduction"


# --- everything together ---


def test_html_first(downloader) -> None:
    got = fetch_paper("arxiv.org/abs/" + PAPER_ID, downloader())
    assert got.source == "html" and got.notes == []
    assert got.paper.id == PAPER_ID and got.paper.version == 3
    assert got.paper.license == "http://creativecommons.org/licenses/by/4.0/"
    assert got.paper.passages[0].id == "abs.p1"
    assert not is_abstract_only(got.paper)


def test_abstract_only_is_marked(downloader) -> None:
    got = fetch_paper(PAPER_ID, downloader({"/html/": (404, b""), "/pdf/": (200, b"not a pdf")}))
    assert got.source == "abstract" and got.abstract_only and is_abstract_only(got.paper)
    assert any("only the abstract" in n for n in got.notes)
    assert any("PDF" in n for n in got.notes)


def test_thin_html_is_not_mistaken_for_the_paper(downloader) -> None:
    got = fetch_paper(PAPER_ID, downloader({"/html/": (200, page(para("Conversion failed.")))}))
    assert got.source == "abstract"


def test_hugging_face_is_the_backup_for_details(downloader) -> None:
    authors = [{"name": "Ada", "hidden": False}, {"name": "X", "hidden": True}]
    hf = json.dumps({"title": "Skipping\nLayers", "summary": "We add a gate.", "authors": authors}).encode()
    got = fetch_paper(PAPER_ID, downloader({"/api/query": (503, b""), "/api/papers/": (200, hf)}))
    assert got.paper.title == "Skipping Layers" and got.paper.authors == ["Ada"]
    assert got.paper.license is None and got.source == "html"


def test_the_page_itself_is_the_last_backup_for_details(downloader) -> None:
    got = fetch_paper(PAPER_ID, downloader({"/api/query": (503, b"")}))
    assert got.paper.title.startswith("Skipping Layers")


@pytest.mark.parametrize("pages", [{"/html/": (503, b"")}, {"/html/": (404, b""), "/pdf/": (429, b"")}])
def test_a_busy_arxiv_does_not_lead_to_a_poorer_video(downloader, pages) -> None:
    with pytest.raises(FetchError, match="later") as error:
        fetch_paper(PAPER_ID, downloader(pages))
    assert error.value.temporary


def test_unknown_paper(downloader) -> None:
    empty = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>none</title></feed>'
    with pytest.raises(FetchError, match="Could not find"):
        fetch_paper(PAPER_ID, downloader({"/api/query": (200, empty), "/html/": (404, b"")}))


def test_arxiv_error_entries_are_not_papers() -> None:
    body = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/api/errors#x</id>
    <title>Error</title><summary>incorrect id</summary></entry></feed>"""
    assert parse_atom(body) is None


def test_network_failure_has_a_plain_message(tmp_path: Path) -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    client = httpx.Client(transport=httpx.MockTransport(broken))
    throttle = Throttle(tmp_path / "l", sleep=lambda _: None)
    get = Downloader(tmp_path, client=client, throttle=throttle, sleep=lambda _: None)
    with pytest.raises(FetchError, match=r"could not reach export\.arxiv\.org"):
        fetch_paper(PAPER_ID, get)


def test_huge_files_are_refused(downloader, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "MAX_BYTES", 1000)
    with pytest.raises(FetchError, match="larger than"):
        downloader().get(f"https://arxiv.org/html/{PAPER_ID}")


def test_pages_are_kept_for_a_day(tmp_path: Path, clock: Clock) -> None:
    calls = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=b"x")

    clock.t = time.time()
    client = httpx.Client(transport=httpx.MockTransport(answer))
    throttle = Throttle(tmp_path / "l", sleep=lambda _: None)
    get = Downloader(tmp_path, client=client, throttle=throttle, now=clock.now)
    get.get("https://arxiv.org/html/1")
    get.get("https://arxiv.org/html/1")
    assert len(calls) == 1
    clock.t += 25 * 3600
    get.get("https://arxiv.org/html/1")
    assert len(calls) == 2


def test_the_hugging_face_token_goes_only_to_hugging_face(tmp_path: Path) -> None:
    seen = {}

    def answer(request: httpx.Request) -> httpx.Response:
        seen[request.url.host] = request.headers.get("authorization")
        return httpx.Response(200, content=b"x")

    client = httpx.Client(transport=httpx.MockTransport(answer))
    throttle = Throttle(tmp_path / "l", sleep=lambda _: None)
    get = Downloader(tmp_path, client=client, throttle=throttle, hf_token="hf_secret")
    get.get("https://arxiv.org/html/1")
    get.get("https://huggingface.co/api/papers/1")
    assert seen == {"arxiv.org": None, "huggingface.co": "Bearer hf_secret"}


# --- the 3-second rule ---


def test_throttle_waits_between_requests(tmp_path: Path, clock: Clock) -> None:
    throttle = Throttle(tmp_path / "lock", now=clock.now, sleep=clock.sleep)
    starts = []
    for _ in range(3):
        with throttle.turn():
            starts.append(clock.t)
            clock.t += 0.5
    assert starts[1] - starts[0] >= 3 and starts[2] - starts[1] >= 3


def _one_request(path: str, out: str) -> None:
    with Throttle(Path(path), seconds=0.3).turn(), open(out, "a") as f:
        f.write(f"{time.time()}\n")


def test_throttle_is_shared_between_programs(tmp_path: Path) -> None:
    args = (str(tmp_path / "lock"), str(tmp_path / "times"))
    context = multiprocessing.get_context("spawn")
    programs = [context.Process(target=_one_request, args=args) for _ in range(4)]
    for p in programs:
        p.start()
    for p in programs:
        p.join()
        assert p.exitcode == 0
    times = sorted(float(t) for t in (tmp_path / "times").read_text().split())
    assert len(times) == 4
    assert all(b - a >= 0.29 for a, b in itertools.pairwise(times))


def test_throttle_survives_a_damaged_file(tmp_path: Path, clock: Clock) -> None:
    (tmp_path / "lock").write_text("nonsense")
    with Throttle(tmp_path / "lock", now=clock.now, sleep=clock.sleep).turn():
        pass
    assert clock.slept == []


def test_failed_requests_count_too(tmp_path: Path, clock: Clock) -> None:
    throttle = Throttle(tmp_path / "lock", now=clock.now, sleep=clock.sleep)
    with pytest.raises(FetchError), throttle.turn():
        raise FetchError("no")
    with throttle.turn():
        pass
    assert clock.slept == [3.0]


def test_the_lock_is_the_one_the_daily_job_uses(tmp_path: Path) -> None:
    assert Downloader(tmp_path / "somewhere-else").throttle.path == fetch.ARXIV_LOCK
    daily = Path(__file__).parents[3] / "daily" / "src" / "scrollxiv_daily" / "arxiv.py"
    assert 'Path.home() / ".cache" / "scrollxiv" / "arxiv.lock"' in daily.read_text()
    assert 'Path.home() / ".cache" / "scrollxiv" / "arxiv.lock"' in Path(fetch.__file__).read_text()


# --- a server that is busy ---


def answers(
    tmp_path: Path, clock: Clock, *replies: httpx.Response | Exception
) -> tuple[Downloader, list[str]]:
    """Gives these replies one after the other, and repeats the last one."""
    left, asked = list(replies), []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        reply = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(reply.status_code, headers=reply.headers, content=reply.content)

    client = httpx.Client(transport=httpx.MockTransport(answer))
    throttle = Throttle(tmp_path / "l", sleep=lambda _: None)
    return Downloader(tmp_path, client=client, throttle=throttle, sleep=clock.sleep), asked


@pytest.mark.parametrize("problem", [httpx.Response(503), httpx.Response(429), httpx.ConnectError("boom")])
def test_a_short_failure_is_tried_again(tmp_path: Path, clock: Clock, problem) -> None:
    get, asked = answers(tmp_path, clock, problem, httpx.Response(200, content=b"paper"))
    assert get.get("https://arxiv.org/html/1") == b"paper"
    assert len(asked) == 2 and clock.slept == [5.0]


def test_three_tries_and_then_one_each(tmp_path: Path, clock: Clock) -> None:
    get, asked = answers(tmp_path, clock, httpx.Response(503))
    for expected in (3, 4):
        with pytest.raises(FetchError, match="answered 503") as error:
            get.get("https://arxiv.org/html/1")
        assert error.value.temporary and len(asked) == expected
    assert clock.slept == [5.0, 20.0]


def test_retry_after_is_respected(tmp_path: Path, clock: Clock) -> None:
    busy = httpx.Response(429, headers={"Retry-After": "30"})
    get, _ = answers(tmp_path, clock, busy, httpx.Response(200, content=b"paper"))
    assert get.get("https://arxiv.org/html/1") == b"paper"
    assert clock.slept == [30.0]


@pytest.mark.parametrize(
    "problem",
    [
        httpx.Response(429, headers={"Retry-After": "3600"}),
        httpx.Response(404),
        httpx.Response(403),
        httpx.ProxyError("403 Forbidden"),
    ],
)
def test_no_second_try_when_it_is_useless(tmp_path: Path, clock: Clock, problem) -> None:
    get, asked = answers(tmp_path, clock, problem)
    with pytest.raises(FetchError):
        get.get("https://arxiv.org/html/1")
    assert len(asked) == 1 and clock.slept == []


def test_other_programs_can_use_arxiv_during_the_wait(tmp_path: Path) -> None:
    free = []

    def sleep(_: float) -> None:
        with open(tmp_path / "l") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises if it is taken
            free.append(True)

    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    throttle = Throttle(tmp_path / "l", sleep=lambda _: None)
    with pytest.raises(FetchError):
        Downloader(tmp_path, client=client, throttle=throttle, sleep=sleep).get("https://arxiv.org/html/1")
    assert free == [True, True]


# --- the copy at Hugging Face ---

HF_PAGE = f"huggingface.co/papers/{PAPER_ID}.md"
SENTENCE = "The gate decides which layers a word needs, and that saves a lot of work in practice. "


def hf_copy(version: str = "v3", paragraphs: int = 8) -> bytes:
    return (
        f"Title: Skipping Layers\n\nURL Source: https://arxiv.org/html/{PAPER_ID}\n\nMarkdown Content:\n"
        "###### Abstract\n\nWe add a gate that skips layers.\n\n## 1 Introduction\n\n"
        + (SENTENCE * 4 + "\n\n") * paragraphs
        + f"See [Figure 1](https://arxiv.org/html/{PAPER_ID}{version}#S1.F1) for all of the details.\n\n"
    ).encode()


def test_hugging_face_text_comes_after_the_pdf(downloader) -> None:
    lines = ["1 Introduction"] + [SENTENCE] * 40
    pdf = {"/html/": (404, b""), "/pdf/": (200, make_pdf(lines)), HF_PAGE: (200, hf_copy())}
    assert fetch_paper(PAPER_ID, downloader(pdf, name="a")).source == "pdf"
    got = fetch_paper(PAPER_ID, downloader(pdf | {"/pdf/": (404, b"")}, name="b"))
    assert got.source == "huggingface" and not got.abstract_only
    assert got.paper.license and got.paper.version == 3
    assert got.paper.passage("s1.p1").section == "1 Introduction"
    assert any("came from Hugging Face" in n for n in got.notes)


@pytest.mark.parametrize("status", [429, 503])
def test_hugging_face_text_replaces_a_busy_arxiv(downloader, status: int) -> None:
    down = dict.fromkeys(("/api/query", "/oai", "/html/", "/pdf/"), (status, b""))
    got = fetch_paper(PAPER_ID, downloader(down | {HF_PAGE: (200, hf_copy())}))
    assert got.source == "huggingface"
    assert got.paper.title == "Skipping Layers" and got.paper.abstract == "We add a gate that skips layers."
    assert got.paper.license is None and got.paper.version == 3


def test_another_version_is_said(downloader) -> None:
    pages = {"/html/": (404, b""), HF_PAGE: (200, hf_copy("v3"))}
    got = fetch_paper(PAPER_ID + "v1", downloader(pages, name="a"))
    assert got.paper.version == 3 and any("may not be version 1" in n for n in got.notes)
    got = fetch_paper(PAPER_ID + "v3", downloader(pages, name="b"))
    assert not any("may not be" in n for n in got.notes)


@pytest.mark.parametrize("body", [b"", b"<!DOCTYPE html><p>Sorry</p>", hf_copy(paragraphs=1), b"\xff\xfe"])
def test_a_useless_copy_leaves_only_the_abstract(downloader, body: bytes) -> None:
    got = fetch_paper(PAPER_ID, downloader({"/html/": (404, b""), HF_PAGE: (200, body)}))
    assert got.source == "abstract"


def test_a_busy_hugging_face_does_not_lead_to_a_poorer_video(downloader) -> None:
    with pytest.raises(FetchError, match="later") as error:
        fetch_paper(PAPER_ID, downloader({"/html/": (404, b""), HF_PAGE: (429, b"")}))
    assert error.value.temporary


def test_long_paragraphs_from_hugging_face_are_split() -> None:
    body = (
        b"## Abstract\n\nShort.\n\n## 1. Method\n\n"
        + (SENTENCE * 80).encode()
        + b"\n\nThe last one is short.\n"
    )
    _, passages = fetch.parse_markdown(b"# Title\n\n" + body)
    assert len(passages) >= 3 and max(len(p.text) for p in passages) <= fetch.LONGEST_PASSAGE
    assert len({p.id for p in passages}) == len(passages)
    assert " ".join(p.text for p in passages).count("The gate decides") == 80
