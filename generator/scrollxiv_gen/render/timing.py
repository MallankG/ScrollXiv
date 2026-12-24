"""Turns spoken sentences into exact frame numbers, so sound and picture cannot drift apart."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..schema import Beat, Scene, SpokenBeat, Word

PAUSE = 0.42  # after a sentence
SCENE_PAUSE = 1.0  # after the last sentence of a scene


def estimate(beat: Beat, last: bool = False) -> SpokenBeat:
    """Length and word times from the word count, for checks before the voice exists."""
    words, at = [], 0.05
    for text in beat.say.split():
        length = 0.1 + 0.045 * len(text)
        words.append(Word(text=text, start=round(at, 3), end=round(at + length, 3)))
        at += length + (0.18 if text[-1] in ".,;:?!" else 0.02)
    return SpokenBeat(
        beat_id=beat.id, wav="", duration=round(at + (SCENE_PAUSE if last else PAUSE), 3), words=words
    )


@dataclass(frozen=True)
class SceneTime:
    scene: Scene
    spoken: list[SpokenBeat]
    start: float  # seconds into the video
    end: float

    def frames(self, fps: int) -> int:
        return round(self.end * fps) - round(self.start * fps)

    def job(self, fps: int) -> list[dict]:
        return [
            {"id": s.beat_id, "duration": s.duration, "words": [[w.text, w.start, w.end] for w in s.words]}
            for s in self.spoken
        ]

    def end_frames(self, fps: int) -> list[int]:
        """Where each beat ends, counted from this scene's first frame."""
        first, at, out = round(self.start * fps), self.start, []
        for s in self.spoken:
            at += s.duration
            out.append(round(at * fps) - first)
        return out


def plan(scenes: Sequence[Scene], spoken: Sequence[SpokenBeat]) -> list[SceneTime]:
    by_id = {s.beat_id: s for s in spoken}
    missing = [b.id for sc in scenes for b in sc.beats if b.id not in by_id]
    if missing:
        raise ValueError(f"no audio for {', '.join(missing)}")
    out, at = [], 0.0
    for scene in scenes:
        mine = [by_id[b.id] for b in scene.beats]
        end = at + sum(s.duration for s in mine)
        out.append(SceneTime(scene, mine, at, end))
        at = end
    return out
