"""Params are checked before anything is drawn, with messages a model can act on."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from scrollxiv_gen.render import TEMPLATES, fallback_scene, validate_params
from scrollxiv_gen.render.fallback import FALLBACK_TEMPLATE

from .conftest import make_scene


def test_at_least_twelve_templates_with_docs():
    assert len(TEMPLATES) >= 12
    for name, info in TEMPLATES.items():
        assert info.name == name
        assert len(info.description) > 20
        assert info.params_schema["type"] == "object"
        assert info.beats >= 1
        json.dumps([info.params_schema, info.example])


@pytest.mark.parametrize("name", TEMPLATES)
def test_examples_are_valid(name):
    assert validate_params(name, TEMPLATES[name].example) == []


@pytest.mark.parametrize("name", TEMPLATES)
def test_unknown_and_missing_params_are_named(name):
    problems = validate_params(name, {**TEMPLATES[name].example, "colour": "blue"})
    assert any("colour" in p for p in problems)
    assert validate_params(name, {})


def test_no_other_names():
    assert "Nope" in validate_params("Nope", {})[0]
    assert validate_params("Custom", {})


NUMBER = {"title": "t", "value": 1, "label": "l"}


@pytest.mark.parametrize(
    ("template", "params", "word"),
    [
        ("KeyNumber", {**NUMBER, "title": "x" * 71}, "title"),
        ("KeyNumber", {**NUMBER, "title": ""}, "title"),
        ("KeyNumber", {**NUMBER, "title": "a\x00b"}, "title"),
        ("KeyNumber", {**NUMBER, "value": float("nan")}, "value"),
        ("KeyNumber", {**NUMBER, "value": float("inf")}, "value"),
        ("KeyNumber", {**NUMBER, "value": "many"}, "value"),
        ("KeyNumber", {**NUMBER, "compare": {"value": 1, "label": "o"}, "points": ["a", "b"]}, "room"),
        ("GridOfItems", {"title": "t", "items": []}, "items"),
        ("GridOfItems", {"title": "t", "items": [{"label": "a"}] * 11}, "items"),
        ("GridOfItems", {"title": "t", "items": [{"label": "a", "role": "pink"}]}, "role"),
        ("TokenAttention", {"title": "t", "tokens": ["a", "b"], "focus": 5, "weights": [1, 1]}, "focus"),
        ("TokenAttention", {"title": "t", "tokens": ["a", "b"], "focus": 0, "weights": [1]}, "weights"),
        ("MatrixMultiply", {"title": "t", "left": [[1, 2]], "right": [[1, 2]]}, "right"),
        ("MatrixMultiply", {"title": "t", "left": [[1, 2], [1]], "right": [[1], [2]]}, "left"),
        (
            "StepRace",
            {"title": "t", "lanes": [{"label": "a", "tokens": ["a", "b"], "chunks": [1]}]},
            "chunks",
        ),
        (
            "FlowDiagram",
            {"title": "t", "nodes": [{"id": "a", "label": "A"}], "edges": [{"source": "a", "target": "z"}]},
            "z",
        ),
        ("FormulaBuild", {"title": "t", "steps": [{"tex": r"\frac{1", "note": "n"}]}, "brace"),
        ("FormulaBuild", {"title": "t", "steps": [{"tex": r"\input{/etc/passwd}", "note": "n"}]}, "input"),
        ("FormulaBuild", {"title": "t", "steps": [{"tex": r"\write18{ls}", "note": "n"}]}, "write"),
    ],
)
def test_bad_params_get_a_clear_message(template, params, word):
    problems = validate_params(template, params)
    assert problems
    assert any(word in p for p in problems), problems
    assert all(len(p) < 400 for p in problems)


def test_not_even_a_dict():
    assert validate_params("KeyNumber", None)
    assert validate_params("KeyNumber", [1])


def test_the_fallback_accepts_any_sentence():
    scene = fallback_scene(make_scene(says=("  A\x07  bell {and} \\tex  ", "Ünï — 你好")))
    assert scene.template == FALLBACK_TEMPLATE
    assert scene.params["lines"] == ["A bell {and} \\tex", "Ünï — 你好"]
    assert validate_params(scene.template, scene.params) == []
    assert FALLBACK_TEMPLATE not in TEMPLATES


def test_import_needs_neither_manim_nor_torch():
    code = "import sys, scrollxiv_gen.render as r; r.TEMPLATES; print([m for m in ('manim','torch','kokoro') if m in sys.modules])"
    assert subprocess.check_output([sys.executable, "-c", code], text=True).strip() == "[]"
