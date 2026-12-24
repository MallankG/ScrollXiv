"""check_scene finds known faults, and only those."""

from __future__ import annotations

import pytest

from scrollxiv_gen.render import check_scene, speak
from scrollxiv_gen.render.check import check_scene as check_with_limit

from .conftest import CUSTOM, make_board, make_scene

pytestmark = pytest.mark.slow

SAY = ("Here is a sentence that takes a few seconds to say out loud.",)


def custom(body: str, says=SAY):
    lines = "\n".join("            " + line for line in body.strip().splitlines())
    code = f"""
from manim import *
from kit import *

class Demo(PaperScene):
    def construct(self):
        with self.beat("s2.b1"):
{lines}
"""
    return make_scene("Custom", 2, says, code=code)


def kinds(scene):
    return {i.kind for i in check_scene(scene)}


@pytest.mark.parametrize(
    "body",
    [
        "self.play(FadeIn(Label('Hello').place(0, 1)), run_time=1)",
        # text inside a box, a box inside a box, lines through things
        "a = card(3, 1).move_to([0, 1, 0])\nself.play(FadeIn(a, Label('In').place(0, 1)), run_time=1)",
        "self.add(card(5, 4).move_to([0, 2, 0]), card(2, 1, 'main').move_to([0, 2, 0]))\nself.wait(0.5)",
        "self.add(Label('A').place(0, 2), Line([-2, 2, 0], [2, 2, 0]), arrow([-2, 0, 0], [2, 3, 0]))\nself.wait(0.5)",
        "self.add(Label('A').place(0, 2), ignore_layout(Square(1).set_fill(RED, 1).move_to([0.4, 2, 0])))\nself.wait(0.5)",
    ],
)
def test_good_scenes(body):
    assert check_scene(custom(body)) == []


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        ("self.add(Label('far away').place(4.5, 2))\nself.wait(0.5)", "off_screen"),
        ("self.add(Label('low').place(0, -5))\nself.wait(0.5)", "unsafe_zone"),
        ("self.add(Label('beside').place(3.2, -2))\nself.wait(0.5)", "unsafe_zone"),
        ("self.add(Label('one').place(0, 2), Label('two').place(0.1, 2.05))\nself.wait(0.5)", "overlap"),
        (
            "self.add(card(1, 1).move_to([0, 2, 0]), Label('much too wide').place(0, 2))\nself.wait(0.5)",
            "overlap",
        ),
        (
            "self.add(Label('gone').place(0, 2))\n"
            "self.add(Square(3).set_fill(BLUE, 1).move_to([0, 2, 0]).set_z_index(5))\nself.wait(0.5)",
            "overlap",
        ),
        (
            "self.add(Square(2).set_fill(RED, 1).move_to([0, 2, 0]))\n"
            "self.add(Square(2).set_fill(BLUE, 1).move_to([1, 2, 0]))\nself.wait(0.5)",
            "overlap",
        ),
        ("self.play(FadeIn(Label('slow').place(0, 2)), run_time=30)", "too_long"),
        ("x = 1 / 0", "error"),
        ("self.play(Nothing())", "error"),
        ("self.add(formula(r'\\nosuchcommand x'))", "error"),
    ],
)
def test_bad_scenes(body, kind):
    assert kind in kinds(custom(body))


def test_an_error_names_the_line_and_the_sentence():
    issue = check_scene(custom("a = 1\nx = 1 / 0"))[0]
    assert "line 9" in issue.message and "ZeroDivisionError" in issue.message
    assert issue.beat_id == "s2.b1"


def test_a_sentence_without_its_block_is_reported():
    scene = make_scene("Custom", 2, ("One.", "Two."), code=CUSTOM)
    assert any("s2.b2" in i.message for i in check_scene(scene))


def test_refused_code_never_runs(monkeypatch):
    monkeypatch.setattr("scrollxiv_gen.render.check.run_job", lambda *a: pytest.fail("it ran"))
    assert kinds(custom("open('/etc/passwd')")) == {"error"}


def test_bad_tex_is_an_error():
    params = {"title": "t", "steps": [{"tex": r"\nosuchcommand{x}", "note": "n"}]}
    issues = check_scene(make_scene("FormulaBuild", params=params))
    assert [i.kind for i in issues] == ["error"]


def test_uses_the_real_sentence_lengths(tmp_path):
    scene = make_scene("KeyNumber")
    spoken = speak(make_board(scene), tmp_path, "fake")
    assert check_scene(scene, spoken) == []


def test_an_endless_scene_is_stopped():
    issues = check_with_limit(custom("while True:\n    x = 1"), timeout=12)
    assert [i.kind for i in issues] == ["error"]
    assert "stopped after 12 s" in issues[0].message
