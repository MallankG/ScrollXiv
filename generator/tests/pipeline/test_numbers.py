import random

import pytest

from scrollxiv_gen.pipeline.numbers import claims, unsupported

from .conftest import FIXTURES


def value(text: str) -> list[float]:
    return [round(n.value, 9) for n in claims(text)]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("twenty-eight point four BLEU", [28.4]),
        ("one point five eight bits", [1.58]),
        ("point oh one", [0.01]),
        ("three and a half days on eight GPUs", [3.5, 8]),
        ("one hundred and fifty thousand", [150_000]),
        ("one hundred seventy-five billion", [175e9]),
        ("two and a half million", [2.5e6]),
        ("twenty seventeen", [2017]),
        ("nineteen ninety-five", [1995]),
        ("twenty twenty-four", [2024]),
        ("between two and three", [2, 3]),
        ("two, three, or four", [2, 3, 4]),
        ("a hundred words, a million tokens", [100, 1e6]),
        ("5 hundred thousand", [500_000]),
        ("175B and 7k", [175e9, 7000]),
        ("1,024 samples", [1024]),
        (r"3\times 10^{-4}", [3e-4]),
        ("10⁻⁹", [1e-9]),
        ("three times ten to the minus four", [3e-4]),
        ("one point five times ten to the sixth", [1.5e6]),
        ("ten to the minus nine", [1e-9]),
        ("ten to the fifth power", [1e5]),
        ("1e-4", [1e-4]),
        ("GPT-4", [4]),
        ("two thirds of it", [round(2 / 3, 9)]),
        ("a third of the cost", [round(1 / 3, 9)]),
        ("twice as fast", [2]),
        ("half of the work", [0.5]),
        ("sixteen by sixteen", [16, 16]),
        ("16x16", [16, 16]),
    ],
)
def test_reads(text: str, want: list[float]) -> None:
    assert value(text) == want


@pytest.mark.parametrize(
    "text",
    ["one of the words", "this one", "a third idea", "the point one makes", "first, second", "an hour", ""],
)
def test_ignores_words_that_are_not_amounts(text: str) -> None:
    assert value(text) == []


@pytest.mark.parametrize(
    ("claim", "source"),
    [
        ("twenty-eight point four", "We reach 28.4 BLEU"),
        ("about twenty-eight", "We reach 28.4 BLEU"),
        ("twenty-eight", "We reach 28.4 BLEU"),
        ("forty-two percent less", "41.8% less compute"),
        ("about forty percent", "41.8\\% less compute"),
        ("forty-one point eight percent", "a drop of 0.418 in cost"),
        ("ninety-five percent", "Accuracy (%) | 95 | 91"),
        ("over ninety percent", "92.5% of cases"),
        ("nearly thirty", "a score of 29.1"),
        ("one hundred seventy-five billion", "the 175B model"),
        ("seven billion", "Llama-7B"),
        ("about one and a half billion", "1,542M parameters"),
        ("a thousand and twenty-four", "1,024 updates"),
        ("eight", "on eight GPUs"),
        ("8", "on eight GPUs"),
        ("one half", r"a cut-off of $\frac{1}{2}$"),
        ("zero point five", r"a cut-off of $\frac{1}{2}$"),
        ("twice as fast", "a 2x speed-up"),
        ("double", "we doubled the size"),
        ("half", "50% of the tokens"),
        ("three times ten to the minus four", r"a rate of $3\times10^{-4}$"),
        ("512", "sizes 512,256"),
        ("minus zero point five", "a slope of −0.5"),
        ("two hundred thousand", r"$200{,}000$ steps"),
        ("one point five eight", "1.58 bits"),
        ("twenty seventeen", "since 2017"),
    ],
)
def test_supported(claim: str, source: str) -> None:
    assert unsupported(claim, [source]) == []


@pytest.mark.parametrize(
    ("claim", "source"),
    [
        ("twenty-nine", "We reach 28.4 BLEU"),
        ("twenty-eight point five", "We reach 28.4 BLEU"),
        ("thirty", "We reach 28.4 BLEU"),  # rounding this far needs a word such as "about"
        ("over thirty", "We reach 28.4 BLEU"),
        ("under twenty", "We reach 28.4 BLEU"),
        ("three percent", "in 3 days"),  # nothing there is a percentage
        ("three million", "3 thousand rows"),
        ("fifty percent", "a sixty percent drop"),
        ("four", "a score of 3.5"),
        ("two parts", "It has a gate and a rule"),
        ("twice as fast", "it is faster"),
        ("minus five", "a gain of 5 points"),
        ("three", "see Table 3 and Section 3.1, as in [3]"),
        ("ten", ""),
        ("ten times faster", r"a rate of $3\times10^{-4}$ or $10^{-9}$"),
        ("one hundred percent", "0.9 of cases"),
    ],
)
def test_not_supported(claim: str, source: str) -> None:
    assert unsupported(claim, [source])


def test_every_cited_passage_counts() -> None:
    assert unsupported("eight GPUs for 3.5 days", ["on eight GPUs", "for 3.5 days"]) == []
    assert unsupported("eight GPUs for 3.5 days", ["on eight GPUs"]) == ["3.5"]
    assert unsupported("nine", []) == ["nine"]


def test_strange_text_never_crashes() -> None:
    """Papers contain anything, so throw random mixtures at the reader."""
    pieces = (FIXTURES / "number-pieces.txt").read_text().split()
    rng = random.Random(7)
    for _ in range(20_000):
        text = rng.choice(["", " "]).join(rng.choices(pieces, k=rng.randint(1, 9)))
        unsupported(text, [text])
    unsupported("9" * 400, ["9" * 400])
