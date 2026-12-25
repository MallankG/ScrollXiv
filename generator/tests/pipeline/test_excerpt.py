import re

import pytest

from scrollxiv_gen.pipeline.excerpt import excerpt

GPT3 = (
    "An important paradigm of language processing consists of large-scale training on general data "
    "and later adaptation to particular tasks. As larger models are trained, full tuning, which "
    "changes all of their parameters, becomes less feasible for most teams that want to use them. "
    "Using GPT-3 175B as an example, running separate copies of tuned models, each with 175B "
    "parameters, is far too expensive. We propose a method that freezes the weights and adds small "
    "parts to every layer. It needs 10,000 times fewer trained parameters and 3 times less memory."
)
TRANSLATION = (
    "We propose a simple network that is based solely on attention. Our model achieves 28.4 BLEU on "
    "the English-to-German task, improving over the best earlier results by over 2 BLEU. On the "
    "English-to-French task, our model reaches a new best score of 41.8 after training for 3.5 days "
    "on eight GPUs, a small part of the training costs of the best models so far. It also works well"
    " for other tasks, and we show this by using it for parsing with large and limited data."
)


def words(text: str) -> list[str]:
    return text.replace("…", " ").split()


@pytest.mark.parametrize(
    ("say", "text", "wanted"),
    [
        ("GPT-3 is made of one hundred and seventy-five billion numbers.", GPT3, "175B parameters"),
        ("It trains ten thousand times fewer numbers.", GPT3, "10,000 times fewer"),
        ("So it leaves all of the old weights frozen.", GPT3, "freezes the weights"),
        ("It trained for just three and a half days.", TRANSLATION, "3.5 days"),
        ("It scored twenty-eight point four on BLEU.", TRANSLATION, "28.4 BLEU"),
        ("That beat the best earlier results by more than two points.", TRANSLATION, "over 2 BLEU"),
    ],
)
def test_the_quote_shows_what_is_said(say: str, text: str, wanted: str) -> None:
    got = excerpt(say, text)
    assert wanted in got and len(got) <= 300


def test_a_short_passage_stays_whole() -> None:
    assert excerpt("Anything.", "A short passage, and nothing is left out.") == (
        "A short passage, and nothing is left out."
    )
    exact = "word " * 59 + "words"
    assert len(exact) == 300 and excerpt("Anything.", exact) == exact


def test_marks_show_where_something_is_missing() -> None:
    first = excerpt("An important paradigm is training on general data.", GPT3)
    assert first.startswith("An important") and first.endswith(" …")
    last = excerpt("It needs 3 times less memory.", GPT3)
    assert last.startswith("… ") and last.endswith("less memory.")
    middle = excerpt("It has 175 billion parameters.", GPT3)
    assert middle.startswith("… ") and middle.endswith(" …")


@pytest.mark.parametrize("limit", [40, 80, 150, 300])
@pytest.mark.parametrize("say", ["It has 175 billion parameters.", "Memory shrinks three times.", "", "???"])
@pytest.mark.parametrize("text", [GPT3, GPT3.replace(".", ","), "x" * 900, "a" * 400 + " end of it. " * 30])
def test_never_too_long_and_never_changes_words(text: str, say: str, limit: int) -> None:
    got = excerpt(say, text, limit)
    assert 0 < len(got) <= limit
    inside = re.sub(r"^… | …$", "", got)
    assert inside in text


def test_one_long_sentence_is_cut_between_words() -> None:
    long = (
        "the model " + "that we describe here " * 20 + "has 175B parameters " + "and it is quite slow " * 20
    )
    got = excerpt("It has one hundred and seventy-five billion parameters.", long)
    assert "175B parameters" in got and got.startswith("… ") and got.endswith(" …")
    assert set(words(got)) <= set(words(long))


def test_a_formula_is_not_cut_in_half() -> None:
    long = (
        "We keep the matrix fixed " + "for every layer of it " * 12 + "with $W_0 + B A x + c$ as the sum " * 6
    )
    got = excerpt("We add the sum to the fixed matrix.", long)
    assert got.count("$") % 2 == 0


def test_no_shared_words_falls_back_to_the_beginning() -> None:
    assert excerpt("Zebra.", GPT3).startswith("An important paradigm")
