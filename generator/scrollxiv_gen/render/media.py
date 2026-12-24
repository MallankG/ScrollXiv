"""Small helpers around ffmpeg and wav files."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

RATE = 24_000


class MediaError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(*args: str | Path, timeout: float = 1200) -> str:
    """Runs ffmpeg and returns its log."""
    command = [ffmpeg(), "-hide_banner", "-nostdin", "-y", *map(str, args)]
    done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout)
    if done.returncode:
        raise MediaError(f"ffmpeg failed: {done.stderr.strip()[-800:]}")
    return done.stderr


def write_wav(path: Path, audio: np.ndarray) -> None:
    data = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data)


def read_wav(path: str | Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise MediaError(f"{path} is not {RATE} Hz mono 16-bit")
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32767


def measure_loudness(path: str | Path) -> dict[str, float]:
    """Integrated loudness (LUFS), true peak and range, as ffmpeg's loudnorm sees them."""
    log = run_ffmpeg(
        "-i", path, "-vn", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"
    )
    found = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", log)
    if not found:
        raise MediaError("could not measure loudness")
    return {k: float(v) for k, v in json.loads(found.group(0)).items() if k != "normalization_type"}


def loudnorm_filter(path: str | Path) -> str:
    """Second pass of loudnorm, using what the first pass measured."""
    m = measure_loudness(path)
    if m["input_i"] < -70:  # silence
        return "anull"
    return (
        "loudnorm=I=-16:TP=-1.5:LRA=11:linear=true"
        f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
        f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}"
    )


def probe(path: str | Path) -> dict:
    """Basic facts about a video, read from ffmpeg's own log so ffprobe is not needed."""
    log = run_ffmpeg("-i", path, "-map", "0:v:0", "-f", "null", "-")
    size = re.search(r"Video: (\w+).*?(yuv\w+).*?(\d{2,5})x(\d{2,5}).*?([\d.]+) fps", log)
    frames = re.findall(r"frame=\s*(\d+)", log)
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", log)
    audio = re.search(r"Audio: (\w+)", log)
    if not (size and frames and length):
        raise MediaError("could not read the video")
    h, m, s = length.groups()
    return {
        "codec": size[1],
        "pixels": size[2],
        "width": int(size[3]),
        "height": int(size[4]),
        "fps": float(size[5]),
        "frames": int(frames[-1]),
        "duration": int(h) * 3600 + int(m) * 60 + float(s),
        "audio": audio[1] if audio else None,
    }
