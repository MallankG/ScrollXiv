"""Speech, word times and captions."""

from __future__ import annotations

import re

import numpy as np
import pytest

from scrollxiv_gen.render import speak
from scrollxiv_gen.render import voice as voice_module
from scrollxiv_gen.render.captions import MAX_CHARS, phrases, webvtt
from scrollxiv_gen.render.media import RATE, read_wav
from scrollxiv_gen.render.timing import estimate, plan
from scrollxiv_gen.render.voice import align
from scrollxiv_gen.schema import Beat, SpokenBeat, Word

from .conftest import make_board, make_scene

SAYS = ("The robot dropped the cup, because it was slippery.", "What was slippery?")


def check_words(spoken: SpokenBeat, say: str) -> None:
    assert [w.text for w in spoken.words] == say.split()
    times = [t for w in spoken.words for t in (w.start, w.end)]
    assert times[0] >= 0 and times[-1] <= spoken.duration
    assert all(w.end >= w.start for w in spoken.words)
    starts = [w.start for w in spoken.words]
    assert starts == sorted(starts)


def test_fake_voice_is_repeatable_and_timed(tmp_path):
    board = make_board(make_scene(says=SAYS))
    one, two = speak(board, tmp_path / "a", "fake"), speak(board, tmp_path / "b", "fake")
    assert [s.words for s in one] == [s.words for s in two]
    for s, say in zip(one, SAYS, strict=True):
        audio = read_wav(s.wav)
        assert len(audio) / RATE == pytest.approx(s.duration, abs=1e-3)
        check_words(s, say)
        w = s.words[1]
        assert np.abs(audio[round(w.start * RATE) : round(w.end * RATE)]).max() > 0.1
        assert np.abs(audio[round((s.words[-1].end + 0.1) * RATE) :]).max() == 0


def test_the_same_sentence_is_only_spoken_once(tmp_path, monkeypatch):
    calls = []
    real = voice_module._fake
    monkeypatch.setattr(voice_module, "_fake", lambda text: calls.append(text) or real(text))
    monkeypatch.setenv("SCROLLXIV_CACHE", str(tmp_path / "cache"))
    speak(make_board(make_scene(says=SAYS)), tmp_path / "a", "fake")
    assert len(calls) == 2
    speak(make_board(make_scene(says=SAYS)), tmp_path / "b", "fake")
    assert len(calls) == 2
    speak(make_board(make_scene(says=(SAYS[0], "Now something else."))), tmp_path / "c", "fake")
    assert calls[2:] == ["Now something else."]


def test_unknown_voice():
    with pytest.raises(ValueError):
        speak(make_board(make_scene()), "/nonexistent", "someone")


def test_align_handles_numbers_punctuation_and_gaps():
    text = "It scored 28.4 points, didn't it?"
    tokens = [("It", 0.0, 0.2), ("scored", 0.2, 0.6), ("28.4", None, None), ("points", 1.5, 1.9), (",", 1.9, 2.0),
              ("did", 2.1, 2.2), ("n't", 2.2, 2.4), ("it", 2.4, 2.6), ("?", 2.6, 2.7)]  # fmt: skip
    words = align(text, tokens, 3.0)
    assert [w.text for w in words] == text.split()
    assert 0.6 <= words[2].start <= words[2].end <= 1.5
    assert (words[4].start, words[4].end) == (2.1, 2.4)
    assert (words[5].start, words[5].end) == (2.4, 2.6)


def test_align_without_any_times():
    words = align("one two three", [], 3.0)
    assert [w.text for w in words] == ["one", "two", "three"]
    assert 0 <= words[0].start < words[1].start < words[2].start < 3.0


def test_scene_frames_add_up_exactly():
    scenes = [make_scene(number=i, says=(f"Word number {i} is here.", "And one more.")) for i in range(1, 9)]
    spoken = [estimate(b) for s in scenes for b in s.beats]
    for fps in (15, 30):
        times = plan(scenes, spoken)
        total = sum(t.frames(fps) for t in times)
        assert total == round(sum(s.duration for s in spoken) * fps)
        assert all(t.end_frames(fps)[-1] == t.frames(fps) for t in times)


def test_missing_audio_is_named():
    with pytest.raises(ValueError, match=r"s1\.b1"):
        plan([make_scene()], [])


def test_captions_are_short_ordered_and_escaped():
    say = "If a < b & c, then the very long sentence has to be cut into several short pieces, right? Yes."
    spoken = [estimate(Beat(id="s1.b1", say=say)), estimate(Beat(id="s1.b2", say="A second one."))]
    text = webvtt(spoken)
    assert text.startswith("WEBVTT\n\n")
    assert "a &lt; b &amp; c," in text
    cues = re.findall(r"(\S+) --> (\S+)\n(.+)\n", text)

    def seconds(t):
        h, m, s = t.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)

    last = 0.0
    for a, b, line in cues:
        assert last <= seconds(a) < seconds(b)
        last = seconds(b)
        assert len(line) <= MAX_CHARS + 20
    assert last <= sum(s.duration for s in spoken) + 1e-3
    assert " ".join(c[2] for c in cues) == (say + " A second one.").replace("&", "&amp;").replace("<", "&lt;")


def test_phrases_stop_at_sentence_ends():
    words = [Word(text=t, start=i, end=i + 0.5) for i, t in enumerate(["Yes.", "No.", "Maybe", "so."])]
    assert [[w.text for w in p] for p in phrases(words)] == [["Yes."], ["No."], ["Maybe", "so."]]


@pytest.mark.slow
def test_the_real_voice(tmp_path):
    pytest.importorskip("kokoro", reason="needs the voice extra")
    say = "The score was 28.4, and that's high."
    spoken = speak(make_board(make_scene(says=(say,))), tmp_path, "kokoro")[0]
    check_words(spoken, say)
    audio = read_wav(spoken.wav)
    assert 1.5 < spoken.duration < 8
    # Sound starts at once, and there is a pause at the end.
    assert np.abs(audio[: RATE // 4]).max() > 0.01
    assert np.abs(audio[-RATE // 3 :]).max() < 0.01
    # The words carry the sound.
    level = np.sqrt(
        np.mean([np.mean(audio[round(w.start * RATE) : round(w.end * RATE)] ** 2) for w in spoken.words])
    )
    assert level > 0.01
