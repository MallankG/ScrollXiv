"""Every template, with its example and with unkind params, must give a clean picture."""

from __future__ import annotations

import pytest

from scrollxiv_gen.render import TEMPLATES, check_scene, validate_params
from scrollxiv_gen.schema import Beat, Scene

from .hard_params import HARD

SAY = [
    "First we look at what goes in, and what the model has to do with it.",
    "Then something changes.",
    "The parts are compared one after another, so that the difference is easy to see.",
    "At the end we see the result.",
]


def scene(template: str, params: dict, beats: int = 3) -> Scene:
    return Scene(
        id="s1",
        purpose="idea",
        template=template,
        params=params,
        beats=[Beat(id=f"s1.b{i + 1}", say=SAY[i % len(SAY)]) for i in range(beats)],
    )


@pytest.mark.slow
@pytest.mark.parametrize("name", TEMPLATES)
def test_example_is_clean(name):
    info = TEMPLATES[name]
    assert check_scene(scene(name, info.example, info.beats)) == []


@pytest.mark.slow
@pytest.mark.parametrize("beats", [1, 7])
@pytest.mark.parametrize("name", TEMPLATES)
def test_any_number_of_sentences_works(name, beats):
    assert check_scene(scene(name, TEMPLATES[name].example, beats)) == []


@pytest.mark.slow
@pytest.mark.parametrize(("name", "params"), HARD, ids=[f"{n}-{i}" for i, (n, _) in enumerate(HARD)])
def test_unkind_params_still_look_right(name, params):
    assert validate_params(name, params) == []
    assert check_scene(scene(name, params)) == []
