"""The voice. One wav per sentence with the time of every word, cached by what was said."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import numpy as np

from ..schema import Beat, SpokenBeat, Storyboard, Word
from .media import RATE, read_wav, write_wav
from .timing import PAUSE, SCENE_PAUSE, estimate

KOKORO_VOICE = "af_heart"
KOKORO_SPEED = 0.9  # a little slower than normal: there is a picture to follow too
VERSION = "3"  # raise when the sound for the same text changes


class VoiceError(RuntimeError):
    pass


def cache_root() -> Path:
    return Path(os.environ.get("SCROLLXIV_CACHE", Path.home() / ".cache" / "scrollxiv"))


def speak(
    storyboard: Storyboard, out_dir: str | Path, voice: Literal["kokoro", "fake"] = "kokoro"
) -> list[SpokenBeat]:
    if voice not in ("kokoro", "fake"):
        raise ValueError(f"unknown voice '{voice}'")
    out = Path(out_dir) / "audio"
    out.mkdir(parents=True, exist_ok=True)
    cache = cache_root() / "voice"
    cache.mkdir(parents=True, exist_ok=True)
    engine: Callable[[str], tuple[np.ndarray, list[Word]]] | None = None
    spoken = []
    for scene in storyboard.scenes:
        for i, beat in enumerate(scene.beats):
            pause = SCENE_PAUSE if i == len(scene.beats) - 1 else PAUSE
            text = clean(beat.say)
            name = KOKORO_VOICE if voice == "kokoro" else "fake"
            key = hashlib.sha256(json.dumps([VERSION, voice, name, text, pause]).encode()).hexdigest()[:32]
            wav, meta = cache / f"{key}.wav", cache / f"{key}.json"
            if not (wav.exists() and meta.exists()):
                if engine is None:
                    engine = _kokoro() if voice == "kokoro" else _fake
                audio, words = engine(text)
                audio = np.concatenate([audio, np.zeros(round(pause * RATE), np.float32)])
                part = cache / f"{key}.{os.getpid()}.part"
                write_wav(part, audio)
                meta.write_text(json.dumps([w.model_dump() for w in words]))
                part.replace(wav)
            target = out / f"{beat.id}.wav"
            shutil.copyfile(wav, target)
            words = [Word(**w) for w in json.loads(meta.read_text())]
            duration = len(read_wav(target)) / RATE
            spoken.append(SpokenBeat(beat_id=beat.id, wav=str(target), duration=duration, words=words))
    return spoken


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", text)).strip()


def _fake(text: str) -> tuple[np.ndarray, list[Word]]:
    """A soft tone per word, so tests can hear where words are. Always the same for the same text."""
    beat = estimate(Beat(id="s1.b1", say=text))
    audio = np.zeros(round((beat.words[-1].end + 0.05) * RATE), np.float32)
    for i, w in enumerate(beat.words):
        a, b = round(w.start * RATE), round(w.end * RATE)
        t = np.arange(b - a) / RATE
        shape = np.minimum(1, np.minimum(t, t[::-1]) * 80)
        audio[a:b] = 0.2 * np.sin(2 * np.pi * (180 + 40 * (i % 5)) * t) * shape
    return audio, beat.words


def _kokoro() -> Callable[[str], tuple[np.ndarray, list[Word]]]:
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    try:
        import warnings

        warnings.filterwarnings("ignore", module=r"torch|kokoro|huggingface_hub")
        from kokoro import KPipeline

        pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    except Exception as error:
        raise VoiceError(
            f"Kokoro could not start ({type(error).__name__}: {error}). Install it with "
            "`uv sync --extra voice`; the first run downloads the voice from Hugging Face."
        ) from error

    def say(text: str) -> tuple[np.ndarray, list[Word]]:
        parts, tokens, offset = [], [], 0.0
        for r in pipeline(text, voice=KOKORO_VOICE, speed=KOKORO_SPEED):
            audio = r.audio.detach().cpu().numpy().astype(np.float32)
            for t in r.tokens or []:
                if t.start_ts is not None and t.end_ts is not None:
                    tokens.append((t.text, offset + t.start_ts, offset + t.end_ts))
                else:
                    tokens.append((t.text, None, None))
            parts.append(audio)
            offset += len(audio) / RATE
        if not parts:
            raise VoiceError(f"nothing was spoken for '{text[:60]}'")
        audio = np.concatenate(parts)
        start, end = _sound_range(audio)
        words = align(text, tokens, len(audio) / RATE)
        length = (end - start) / RATE
        words = [
            Word(
                text=w.text,
                start=round(min(max(w.start - start / RATE, 0), length), 3),
                end=round(min(max(w.end - start / RATE, 0), length), 3),
            )
            for w in words
        ]
        return audio[start:end], words

    return say


def _sound_range(audio: np.ndarray) -> tuple[int, int]:
    """Cut the silence Kokoro leaves at both ends, keeping a breath of 60 ms."""
    size = RATE // 100
    n = len(audio) // size
    if n == 0:
        return 0, len(audio)
    level = np.sqrt((audio[: n * size].reshape(n, size) ** 2).mean(axis=1))
    loud = np.flatnonzero(level > max(0.004, level.max() * 0.02))
    if len(loud) == 0:
        return 0, len(audio)
    return max(0, (loud[0] - 6) * size), min(len(audio), (loud[-1] + 9) * size)


def align(text: str, tokens: list[tuple[str, float | None, float | None]], length: float) -> list[Word]:
    """Give the words as written the times of the tokens the voice used.

    The voice splits and joins text its own way ("28.4" or "it's"), so match by position in the text.
    Words without a time get one from their neighbours.
    """
    spans, at = [], 0
    for word in text.split():
        i = text.index(word, at)
        spans.append((word, i, i + len(word)))
        at = i + len(word)
    times: list[list[float]] = [[] for _ in spans]
    cursor = 0
    for token, start, end in tokens:
        token = token.strip()
        if not token:
            continue
        i = text.find(token, cursor)
        if i < 0 or i > cursor + 40:
            continue
        cursor = i + len(token)
        if start is None or end is None or not any(c.isalnum() for c in token):
            continue
        for k, (_, a, b) in enumerate(spans):
            if a < cursor and b > i:
                times[k] += [start, end]
    known = [(k, min(t), max(t)) for k, t in enumerate(times) if t]
    out = []
    for k, (word, _, _) in enumerate(spans):
        if times[k]:
            out.append(Word(text=word, start=min(times[k]), end=max(times[k])))
            continue
        before = max((x for x in known if x[0] < k), default=(-1, 0.0, 0.0))
        after = min((x for x in known if x[0] > k), default=(len(spans), length, length))
        step = (after[1] - before[2]) / (after[0] - before[0])
        a = before[2] + step * (k - before[0] - 0.5)
        out.append(Word(text=word, start=max(0.0, a), end=max(0.0, a + step * 0.5)))
    # Times never run backwards.
    last = 0.0
    fixed = []
    for w in out:
        start = max(last, w.start)
        fixed.append(Word(text=w.text, start=round(start, 3), end=round(max(start, w.end), 3)))
        last = start
    return fixed
