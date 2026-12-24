import pytest
from conftest import load

from scrollxiv_daily.text import MAX_SUMMARY, clean_latex, split_sentences, summarise


@pytest.mark.parametrize(
    ("raw", "plain"),
    [
        (r"a $2.5\times$ speedup and 0.4\% loss", "a 2.5× speedup and 0.4% loss"),
        (r"\textbf{Bold} and \emph{\textit{nested}} text", "Bold and nested text"),
        (r"{\em old} style", "old style"),
        (r"$\pi_{0}$ and $x^{2}$ and $\mathcal{O}(n \log n)$", "π₀ and x² and O(n log n)"),
        (r"as shown before~\cite{a,b}, it works", "as shown before, it works"),
        (r"M\"uller, Erd\H{o}s, Jos\'e, Fran\c{c}ois", "Müller, ErdHos, José, François"),
        ("costs $5 and later $10 per month", "costs $5 and later $10 per month"),
        (r"costs \$5", "costs $5"),
        ("a ~5% gain over GPT-4_turbo", "a ~5% gain over GPT-4_turbo"),
        (r"$\frac{a}{b}$ and $\sqrt{d_k}$", "a/b and √d_k"),
        ("A^2-JEPA and L^2WM", "A²-JEPA and L²WM"),
        ("see \\url{https://x.org/a_b}", "see https://x.org/a_b"),
        ("2.1times faster, three times", "2.1× faster, three times"),
        ("plain text. Nothing to do!", "plain text. Nothing to do!"),
    ],
)
def test_clean_latex(raw, plain):
    assert clean_latex(raw) == plain


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("Large models, e.g. GPT-4, are slow. We fix it.", 2),
        ("Large models (e.g., GPT-4) are slow. We fix it.", 2),
        ("Lee et al. 2025 show this. Smith et al. (2024) agree.", 2),
        ("Prior work by Lee et al. We improve on it.", 2),
        ("We gain 3.5 points. That is 0.4% more.", 2),
        ("See Fig. 3 and Eq. 4 for details. Done.", 2),
        ("It is fast, i.e. Real time. Done.", 2),
        ("J. Smith wrote GPT-3.5 vs. GPT-4 notes. Done.", 2),
        ("Does it work? Yes! It does.", 3),
        ("Code is at https://a.org/b.c/d. Enjoy it.", 2),
        ("It scores 91.2. 7B models score less.", 2),
        ("It uses images, text, etc. We show more.", 2),
        ("It uses images, text, etc. in one model.", 1),
        ("No final stop", 1),
        ("", 0),
    ],
)
def test_split_sentences(text, count):
    parts = split_sentences(text)
    assert len(parts) == count, parts
    assert " ".join(parts) == text


def test_summary_takes_the_contribution_and_the_result():
    abstract = (
        "Language models are popular. However, they are slow, e.g. on phones (Lee et al. 2025). "
        "To address this challenge, we propose FastLM, a decoder that skips layers. "
        "It uses a small gate. Experiments show that FastLM is $2.5\\times$ faster with a 0.4\\% loss. "
        "Code is available at https://github.com/a/b."
    )
    assert summarise(abstract) == (
        "We propose FastLM, a decoder that skips layers. "
        "Experiments show that FastLM is 2.5× faster with a 0.4% loss."
    )


def test_summary_without_we_uses_the_name_from_the_title():
    abstract = (
        "Recent progress in the field has been driven by scale and data. "
        "Tensorly is an open-source library that makes tensor methods simple to use. "
        "It is available at https://example.org."
    )
    assert summarise(abstract, "Tensorly: Tensors in Python").startswith("Tensorly is an open-source library")


def test_summary_does_not_open_with_a_sentence_that_refers_back():
    abstract = (
        "Robots fall over a lot when the floor is wet or uneven. "
        "This is improved by 30% with better shoes that grip the floor. "
        "We study walking robots on ice and measure how often they fall."
    )
    assert summarise(abstract).startswith("We study walking robots on ice")


def test_background_is_not_reported_as_the_result():
    abstract = (
        "Small models achieve 90% of the quality at lower cost these days. "
        "We introduce TinyThing, a benchmark for small models on phones."
    )
    assert summarise(abstract) == "We introduce TinyThing, a benchmark for small models on phones."


def test_long_sentence_is_cut_at_a_word():
    out = summarise("We propose " + "a very long method name " * 40 + "today.")
    assert len(out) <= MAX_SUMMARY
    assert out.endswith("...") and not out.endswith(" ...")


def test_empty_and_tiny_abstracts():
    assert summarise("") == ""
    assert summarise("Too short.") == "Too short."


def test_summaries_of_recorded_abstracts():
    for item in load("hf_day.json") + load("hf_trending.json"):
        paper = item["paper"]
        out = summarise(paper["summary"], paper["title"])
        assert 40 <= len(out) <= MAX_SUMMARY, paper["id"]
        assert out[0] == out[0].upper() or out[0].isdigit() or paper["title"].startswith(out.split()[0])
        assert not any(c in out for c in "\\{}\n"), out
        # Nothing is invented: every word comes from the abstract
        source = clean_latex(paper["summary"]).lower()
        assert all(word in source for word in out.lower().removesuffix("...").split()), out
