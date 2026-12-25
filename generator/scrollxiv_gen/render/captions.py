"""WebVTT captions in short phrases that follow the voice."""

from __future__ import annotations

import html
from collections.abc import Sequence

from ..schema import SpokenBeat, Word

MAX_CHARS = 34
MAX_SECONDS = 3.2


def phrases(words: Sequence[Word]) -> list[list[Word]]:
    out: list[list[Word]] = []
    now: list[Word] = []
    for w in words:
        length = len(" ".join(x.text for x in now)) + 1 + len(w.text)
        if now and (length > MAX_CHARS or w.end - now[0].start > MAX_SECONDS):
            out.append(now)
            now = []
        now.append(w)
        size = len(" ".join(x.text for x in now))
        if w.text[-1] in ".?!" or (w.text[-1] in ",;:" and size >= 12):
            out.append(now)
            now = []
    if now:
        # One short leftover word reads better with the phrase before it.
        if (
            out
            and len(now) == 1
            and len(" ".join(x.text for x in out[-1])) + len(now[0].text) < MAX_CHARS + 8
        ):
            if out[-1][-1].text[-1] not in ".?!":
                out[-1] += now
            else:
                out.append(now)
        else:
            out.append(now)
    return out


def _stamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3_600_000:02}:{ms // 60_000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def webvtt(spoken: Sequence[SpokenBeat]) -> str:
    lines = ["WEBVTT", ""]
    at = 0.0
    cues: list[tuple[float, float, str]] = []
    for beat in spoken:
        for group in phrases(beat.words):
            text = " ".join(w.text for w in group)
            cues.append((at + group[0].start, at + group[-1].end, text))
        at += beat.duration
    for i, (start, end, text) in enumerate(cues):
        after = cues[i + 1][0] if i + 1 < len(cues) else at
        end = min(after, max(end + 0.25, start + 0.7))  # hold a moment, never two at once
        if end <= start:
            end = start + 0.05
        lines += [f"{_stamp(start)} --> {_stamp(end)}", html.escape(text, quote=False), ""]
    return "\n".join(lines)
