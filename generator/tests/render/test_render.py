"""From storyboard to a finished video, in tiny drafts with the fake voice."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest

from scrollxiv_gen.render import assemble, grab_frames, render_storyboard, speak
from scrollxiv_gen.render.media import RATE, ffmpeg, measure_loudness, probe
from scrollxiv_gen.schema import PaperText, Passage

from .conftest import CUSTOM, make_board, make_scene

pytestmark = pytest.mark.slow

PAPER = PaperText(
    id="1234.56789", title="T", authors=["A"], abstract="x",
    passages=[Passage(id="abs.p1", section="Abstract", text="The proof.")],
)  # fmt: skip


def three_scenes(custom=False):
    grid = {"title": "Parts", "items": [{"label": "One"}, {"label": "Two"}]}
    last = (
        make_scene("Custom", 2, ("A dot moves to the right place.",), code=CUSTOM)
        if custom
        else make_scene("GridOfItems", 2, ("First there is one.", "Then there are two of them."), grid)
    )
    return make_board(make_scene(says=("One number tells the whole story.", "It is high.")), last)


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = tmp_path_factory.mktemp("video")
    board = three_scenes()
    spoken = speak(board, out, "fake")
    return board, spoken, render_storyboard(board, spoken, out, PAPER, "draft", "none"), out


def test_the_video_has_the_promised_format(made):
    _, spoken, result, _ = made
    facts = probe(result.video)
    assert (facts["codec"], facts["pixels"], facts["audio"]) == ("h264", "yuv420p", "aac")
    assert (
        (facts["width"], facts["height"], facts["fps"]) == (result.width, result.height, 15) == (360, 640, 15)
    )
    assert facts["frames"] == round(sum(s.duration for s in spoken) * 15)
    assert facts["duration"] == pytest.approx(result.duration, abs=0.1)


def test_final_quality_is_full_size():
    assert assemble.QUALITY["final"][:3] == (1080, 1920, 30)


def test_it_can_start_before_it_is_loaded(made):
    head = Path(made[2].video).read_bytes()
    assert head.index(b"moov") < head.index(b"mdat")


def test_loudness(made):
    assert measure_loudness(made[2].video)["input_i"] == pytest.approx(-16, abs=1.5)


def decode_sound(path) -> np.ndarray:
    raw = subprocess.check_output(
        [ffmpeg(), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    )
    return np.frombuffer(raw, "<f4")


def test_sound_is_in_sync_with_the_timeline(made):
    """Every sentence's first tone is where the timeline says, in the finished file."""
    _, spoken, result, _ = made
    sound = np.abs(decode_sound(result.video))
    for entry, s in zip(result.timeline, spoken, strict=True):
        a = round(entry.start * RATE)
        first = np.flatnonzero(sound[a : a + RATE] > 0.03)[0] / RATE
        assert first == pytest.approx(s.words[0].start, abs=0.06)


def frames_of(path) -> np.ndarray:
    raw = subprocess.check_output(
        [ffmpeg(), "-v", "error", "-i", str(path), "-vf", "scale=36:64,format=gray", "-f", "rawvideo", "-"]
    )
    return np.frombuffer(raw, np.uint8).reshape(-1, 64, 36).astype(float)


def test_pictures_are_in_sync_with_the_timeline(made):
    """The scene change, a jump from an empty frame to a new title, falls on the first frame of scene 2."""
    _, _, result, _ = made
    light = frames_of(result.video)[:, :20].max(axis=(1, 2))
    change = next(e.start for e in result.timeline if e.scene == "s2")
    at = round(change * 15)
    assert light[at - 1] < 60  # scene 1 has faded out
    risen = next(i for i in range(at, at + 15) if light[i] > 100)
    assert risen / 15 - change < 0.5
    dark = max(i for i in range(at + 3) if light[i] < 60) / 15
    assert abs(dark - change) < 0.2


def test_every_sentence_moves_something(made):
    _, _, result, _ = made
    frames = frames_of(result.video)
    for e in result.timeline:
        part = frames[round(e.start * 15) + 1 : round(e.end * 15) - 1]
        assert np.abs(np.diff(part, axis=0)).max() > 5, e.beat


def test_timeline_cover_and_captions(made):
    board, _, result, _ = made
    assert [e.beat for e in result.timeline] == [b.id for b in board.beats()]
    assert result.timeline[0].start == 0
    for a, b in zip(result.timeline, result.timeline[1:], strict=False):
        assert a.end == b.start
    assert result.timeline[0].sources[0].text == "The proof."
    assert Path(result.thumbnail).read_bytes()[:2] == b"\xff\xd8"
    cover = frames_of(result.thumbnail)[0]
    assert cover.max() > 150 and (cover > 40).mean() > 0.03  # complete, and not faded
    assert Path(result.captions).read_text().startswith("WEBVTT")
    assert [s.used_fallback for s in result.scenes] == [False, False]


def test_grab_frames(made):
    paths = grab_frames(made[2], "s2", 3)
    assert len(set(paths)) == 3
    assert (frames_of(paths[-1])[0] > 40).mean() > 0.05
    with pytest.raises(ValueError):
        grab_frames(made[2], "s9")


def test_unchanged_scenes_come_from_the_cache(made, monkeypatch, tmp_path):
    board, spoken, _, _ = made
    monkeypatch.setattr(assemble, "run_job", lambda *a: pytest.fail("rendered again"))
    render_storyboard(board, spoken, tmp_path, PAPER, "draft", "none")


def test_a_broken_scene_becomes_plain_text(tmp_path, monkeypatch):
    broken = make_scene("FormulaBuild", 1, ("This formula cannot be set.",), {
        "title": "t", "steps": [{"tex": r"\nosuchcommand{x}", "note": "n"}]
    })  # fmt: skip
    board = make_board(broken)
    result = render_storyboard(board, speak(board, tmp_path, "fake"), tmp_path, PAPER, "draft", "none")
    assert result.scenes[0].used_fallback
    assert result.scenes[0].template == "FormulaBuild"
    assert probe(result.video)["frames"] > 10


def test_custom_and_template_scenes_in_docker(tmp_path):
    board = three_scenes(custom=True)
    result = render_storyboard(board, speak(board, tmp_path, "fake"), tmp_path, PAPER, "draft", "docker")
    assert [s.used_fallback for s in result.scenes] == [False, False]
    assert probe(result.video)["frames"] == round(result.duration * 15)
