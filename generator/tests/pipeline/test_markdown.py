"""Short, trimmed pieces of real pages in the three looks that Hugging Face serves."""

import re
import time

import pytest

from scrollxiv_gen.pipeline.markdown import inline, is_web_style, read, web_version
from scrollxiv_gen.pipeline.untwin import CLOSE, OPEN, mark_bare, undouble

from .conftest import FIXTURES


def page(name: str) -> str:
    return (FIXTURES / f"hf-{name}.md").read_text(encoding="utf-8")


def shown(text: str) -> str:
    return text.replace(OPEN, "$").replace(CLOSE, "$")


def body(text: str) -> list[tuple[str, str, str]]:
    return read(f"# Title\n\n## Abstract\n\nShort.\n\n{text}")[2]


@pytest.mark.parametrize("name", ["old-html", "new-html", "pdf"])
def test_no_markup_is_left(name: str) -> None:
    title, abstract, passages = read(page(name))
    assert title and len(abstract) > 100 and len(passages) >= 4
    ids = [p[0] for p in passages]
    assert len(set(ids)) == len(ids) and all(re.fullmatch(r"[sa]\d+\.p\d+", i) for i in ids)
    for _, section, text in passages:
        for bad in ("](", "http", "**", "<", "footnote", "\u200b", OPEN, CLOSE):
            assert bad not in re.sub(r"\$[^$]+\$", "", text + section), (bad, text)
        assert text.count("$") % 2 == 0
        assert not re.search(r"Equal contribution|Copyright|Refer to caption|fruitful|arXiv preprint", text)


def test_page_from_html_with_every_formula_twice() -> None:
    title, abstract, passages = read(page("old-html"))
    assert title == "Attention Is All You Need"
    assert abstract.startswith("The dominant sequence")
    text = {i: t for i, _, t in passages}
    names = {i: n for i, n, _ in passages}
    assert names["s1.p1"] == "1 Introduction"
    assert "s2.p1" not in names  # numbers of sections are kept
    assert names["s3.p2"] == "3 Model Architecture > 3.2.1 Scaled Dot-Product Attention"
    assert "dimension $d_{k}$, and values of dimension $d_{v}$." in text["s3.p2"]
    assert r"by $\sqrt{d_{k}}$, and" in text["s3.p2"] and "(Figure 2)" in text["s3.p2"]
    assert r"matrix $Q$. The keys" in text["s3.p3"]
    formula = r"$\mathrm{Attention}(Q,K,V)=\mathrm{softmax}(\frac{QK^{T}}{\sqrt{d_{k}}})V$"
    assert text["s3.p3"].endswith("as: " + formula)
    assert "attention functions are additive attention, and dot-product" in text["s3.p4"]
    everything = " ".join(text.values())
    assert "Table 3: Variations" in everything  # the caption stays
    assert "4.92" not in everything and "Jimmy" not in everything  # rows and references do not


def test_page_from_html_with_unmarked_formulas() -> None:
    _, _, passages = read(page("new-html"))
    everything = " ".join(t for _, _, t in passages)
    assert r"key set $S_{\text{char}}$ (defined in Section 3.3) raises the $L_{1}$ error" in everything
    assert r"$57–263\times$ more than" in everything
    assert r"$u(t_{k-2},\cdot)$, $u(t_{k-1},\cdot)$, $u(t_{k},\cdot)$ together" in everything
    assert "against 5.5% expected" in everything
    assert "PDEs Li et al. (2022); Hao et al. (2023)" in everything


def test_page_from_pdf() -> None:
    title, abstract, passages = read(page("pdf"))
    assert title == "Fast Inference from Transformers via Speculative Decoding"
    assert abstract.endswith("$K$ serial runs of the model.")
    everything = " ".join(t for _, _, t in passages)
    assert "several approaches were developed to make inference" in everything  # cut by a column
    assert "Let $M_p$ be the target model" in everything
    assert "prefix $x_{<t}$. The core idea" in everything  # without the footnote mark
    assert "The above bound assumes" in everything  # the footnote itself
    assert "1.96X" not in everything and "nikkei" not in everything


# --- small pieces ---


@pytest.mark.parametrize(
    ("raw", "wanted"),
    [
        ("of size d k d_{k} here", "of size $d_{k}$ here"),
        ("with N=6 N=6 identical layers", "with $N=6$ identical layers"),
        ("see 3.2.2 for more", "see 3.2.2 for more"),
        ("the cat sat on the mat", "the cat sat on the mat"),
        ("in 2017 2018 and 2019", "in 2017 2018 and 2019"),
    ],
)
def test_undouble(raw: str, wanted: str) -> None:
    assert shown(undouble(raw)) == wanted


@pytest.mark.parametrize(
    ("raw", "wanted"),
    [
        (r"the error \rho=+0.608\pm 0.091 over", r"the error $\rho=+0.608\pm 0.091$ over"),
        ("a file named my_file.py is", "a file named my_file.py is"),
        ("no formula here", "no formula here"),
    ],
)
def test_mark_bare(raw: str, wanted: str) -> None:
    assert shown(mark_bare(raw)) == wanted


@pytest.mark.parametrize(
    ("raw", "wanted"),
    [
        ("as shown in [12, 13] and [4]", "as shown in and"),
        ("scaled to [0, 1] and to [256, 480] pixels", "scaled to [0, 1] and to [256, 480] pixels"),
        ("the 40<sup>th</sup> layer<sup>3</sup> has 10<sup>-3</sup>", "the 40th layer has 10^-3"),
        ("*soft* and **hard** and snake_case_name", "soft and hard and snake_case_name"),
        ("5 &lt; 6 and 40\\% more", "5 < 6 and 40% more"),
    ],
)
def test_inline(raw: str, wanted: str) -> None:
    assert inline(raw, web=False) == wanted


LONG = "This paragraph has enough words to be taken for real text of the paper."


def test_appendix_after_the_references_has_its_own_numbers() -> None:
    got = body(
        f"## 1. Introduction\n\n{LONG}\n\n## 2. Method\n\n{LONG}\n\n## References\n\n"
        f"[1] A. Author. A title that is not text. 2017.\n\n## A. Proofs\n\n{LONG}\n\n"
        f"### B.1. Data\n\n{LONG}\n"
    )
    assert [p[0] for p in got] == ["s1.p1", "s2.p1", "a1.p1", "a2.p1"]
    assert got[2][1] == "A. Proofs" and got[3][1] == "Appendix B > B.1. Data"


def test_references_without_a_heading() -> None:
    entry = "- [1] R. Girshick. Fast R-CNN and its many longer names. In ICCV, 2015."
    got = body(f"## 1. Introduction\n\n{LONG}\n\n## 2. Method\n\n{LONG}\n\n{entry}\n\n{LONG}\n")
    assert [p[0] for p in got] == ["s1.p1", "s2.p1", "a1.p1"]
    assert "Girshick" not in " ".join(p[2] for p in got)


def test_acknowledgements_and_checklist_are_left_out() -> None:
    got = body(
        f"## 1. Introduction\n\n{LONG}\n\n## Acknowledgments\n\nThanks to everybody who helped us here.\n\n"
        f"## 2. Method\n\n{LONG}\n\n## NeurIPS Paper Checklist\n\n{LONG}\n\n## 3. Claims\n\n{LONG}\n"
    )
    assert [p[0] for p in got] == ["s1.p1", "s2.p1"]


def test_text_cut_by_a_figure_is_joined() -> None:
    got = body(
        "## 1. Results\n\nCompared to its plain counterpart, the 34-layer\n\n"
        "Table 3. Error rates of all the models that we trained.\n\nResNet reduces the error by 3.5%.\n"
    )
    assert got[0][2] == "Compared to its plain counterpart, the 34-layer ResNet reduces the error by 3.5%."
    assert got[1][2].startswith("Table 3.")


def test_strange_input_does_not_break_it() -> None:
    assert read("") == ("", "", [])
    assert read("\n\n# \n\n$$$\n\n```\n")[2] == []
    for text in (
        "$" * 5000,
        "[" * 5000,
        "(" * 3000 + "[a](",
        "d_{" * 2000,
        "<sup>" * 2000,
        "{" * 3000 + "}" * 3000,
    ):
        started = time.monotonic()
        read("Markdown Content:\n" + text)
        read("## Abstract\n\n" + text)
        assert time.monotonic() - started < 30


def test_version() -> None:
    old = page("old-html")
    assert is_web_style(old) and web_version(old, "1706.03762") == 7
    assert not is_web_style(page("pdf")) and web_version(page("pdf"), "2211.17192") is None


# --- found by reading the passages of real papers ---


def test_headings_that_have_lost_their_marks() -> None:
    menu = "\n".join([" Abstract", "1Introduction", "2Overview", "3Data", " References"])
    text = (
        f"Title: A Survey\n\nMarkdown Content:\nBack to arXiv\n{menu}\n\nAbstract\n\nWe read many papers.\n"
        f"1Introduction\n\n{LONG}\n\n2Overview\n\n{LONG}\n7Billion Parameters\n2.1Background\n\n{LONG}\n"
        f"2.1.1Data Source\n\n{LONG}\nReferences\n[1]\nA. Author, “A title that is long enough,” 2017.\n"
    )
    title, abstract, passages = read(text)
    assert title == "A Survey" and abstract == "We read many papers."
    assert [(p[0], p[1]) for p in passages] == [
        ("s1.p1", "1 Introduction"),
        ("s2.p1", "2 Overview"),
        ("s2.p2", "2 Overview > 2.1 Background"),
        ("s2.p3", "2 Overview > 2.1.1 Data Source"),
    ]


def test_references_whose_heading_has_no_marks() -> None:
    got = body(
        f"## 1 INTRODUCTION\n\n{LONG}\n\n## 2 METHOD\n\n{LONG}\n\nREFERENCES\n\nY. Bisk. Reasoning "
        f"about common sense in natural language, 2019.\n\n### A.1 MORE MODELS\n\n{LONG}\n"
    )
    assert [p[0] for p in got] == ["s1.p1", "s2.p1", "a1.p1"]


def test_citations_above_two_hundred() -> None:
    many = " ".join(f"Work {n} is good [{n}]." for n in range(500, 520))
    text = f"Markdown Content:\n## 1 Introduction\n\n{many} "
    text += "It uses both [12, 519] and images of [640, 480] pixels.\n"
    got = read(text)[2][0][2]
    assert "Work 519 is good." in got and "uses both and" in got and "[640, 480]" in got


def test_years_in_links_are_not_numbers_of_references() -> None:
    link = "Smith et al., [2023](https://arxiv.org/html/2305.18290v3#bib.bib11)"
    got = read("Markdown Content:\n## 1 Introduction\n\n" + f"It is known ({link}) and used. " * 8)[2][0][2]
    assert "(Smith et al., 2023)" in got and "http" not in got


def test_functions_written_twice_without_a_space() -> None:
    assert shown(undouble("functions r(x,y)r(x,y) and more")) == "functions $r(x,y)$ and more"
