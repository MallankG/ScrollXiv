"""The three storyboards written by hand."""

from __future__ import annotations

from pathlib import Path

import pytest

from scrollxiv_gen.render import check_scene, validate_params
from scrollxiv_gen.schema import PaperText, Storyboard

FOLDER = Path(__file__).parents[2] / "storyboards"
IDS = ["1706.03762", "2211.17192", "2106.09685"]


def load(paper_id: str) -> tuple[Storyboard, PaperText]:
    return (
        Storyboard.model_validate_json((FOLDER / f"{paper_id}.json").read_text()),
        PaperText.model_validate_json((FOLDER / f"{paper_id}.passages.json").read_text()),
    )


@pytest.mark.parametrize("paper_id", IDS)
def test_text_and_sources(paper_id):
    board, paper = load(paper_id)
    assert board.paper_id == paper.id == paper_id
    assert 280 <= sum(len(b.say.split()) for b in board.beats()) <= 310
    known = {p.id for p in paper.passages}
    assert known >= {x for b in board.beats() for x in b.sources}
    assert paper.passages[0].text == paper.abstract
    for scene in board.scenes:
        assert validate_params(scene.template, scene.params) == []
        if scene.purpose == "result":
            assert all(b.sources for b in scene.beats)
    assert board.scenes[0].purpose == "hook"
    assert board.scenes[-1].purpose == "limits"
    assert all(b.show for b in board.beats())


@pytest.mark.slow
@pytest.mark.parametrize("paper_id", IDS)
def test_every_scene_is_clean(paper_id):
    for scene in load(paper_id)[0].scenes:
        assert check_scene(scene) == [], scene.id
