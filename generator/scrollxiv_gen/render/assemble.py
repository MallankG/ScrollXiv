"""Renders the scenes side by side and joins them with sound, captions and a cover."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np

from ..schema import (
    PaperText,
    Passage,
    RenderResult,
    Scene,
    SceneReport,
    SpokenBeat,
    Storyboard,
    TimelineEntry,
)
from .captions import webvtt
from .custom import check_code
from .fallback import fallback_scene
from .media import RATE, loudnorm_filter, read_wav, run_ffmpeg, write_wav
from .params import validate_params
from .sandbox import IMAGE, SandboxError, docker_problem, run_job
from .timing import SceneTime, plan
from .voice import cache_root

log = logging.getLogger(__name__)

# width, height, frames per second, x264 quality
QUALITY = {"draft": (360, 640, 15, 28), "final": (1080, 1920, 30, 24)}


class SceneError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _code_version() -> str:
    """Changes when anything that draws scenes changes, so old cached scenes are not reused."""
    here = Path(__file__).parent
    digest = hashlib.sha256()
    for name in ("kit.py", "theme.py", "runner.py", "params.py", "custom.py"):
        digest.update((here / name).read_bytes())
    for path in sorted((here / "templates").glob("*.py")):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _render_one(time: SceneTime, scene: Scene, quality: tuple, sandbox: Literal["docker", "none"]) -> bytes:
    width, height, fps, _ = quality
    problems = (
        check_code(scene.code or "")
        if scene.template == "Custom"
        else validate_params(scene.template, scene.params)
    )
    if problems:
        raise SceneError("; ".join(problems[:3]))
    job = {
        "mode": "render",
        "template": scene.template,
        "params": scene.params,
        "code": scene.code,
        "beats": time.job(fps),
        "end_frames": time.end_frames(fps),
        "fps": fps,
        "width": width,
        "height": height,
    }
    key = hashlib.sha256(
        json.dumps([job, _code_version(), sandbox, IMAGE], sort_keys=True).encode()
    ).hexdigest()[:40]
    cached = cache_root() / "scenes" / f"{key}.mp4"
    if cached.exists():
        return cached.read_bytes()
    limit = 120 + time.frames(fps) / fps * 20  # seconds; a normal scene needs a tenth of this
    result, video = run_job(job, sandbox, limit)
    errors = [i["message"] for i in result["issues"] if i["kind"] == "error"]
    if errors or not video:
        raise SceneError("; ".join(errors) or "no video was made")
    cached.parent.mkdir(parents=True, exist_ok=True)
    part = cached.with_suffix(f".{os.getpid()}.{time.scene.id}.part")
    part.write_bytes(video)
    part.replace(cached)
    return video


def _render_scene(time: SceneTime, quality: tuple, sandbox, folder: Path) -> tuple[Path, SceneReport]:
    scene = time.scene
    used_fallback = False
    try:
        video = _render_one(time, scene, quality, sandbox)
    except (SceneError, SandboxError) as error:
        log.warning("scene %s (%s) failed, using the plain version: %s", scene.id, scene.template, error)
        used_fallback = True
        try:
            video = _render_one(time, fallback_scene(scene), quality, sandbox)
        except (SceneError, SandboxError) as second:
            raise SceneError(f"scene {scene.id} failed, and so did its plain version: {second}") from error
    path = folder / f"{scene.id}.mp4"
    path.write_bytes(video)
    return path, SceneReport(id=scene.id, template=scene.template, used_fallback=used_fallback)


def _workers() -> int:
    asked = os.environ.get("SCROLLXIV_JOBS")
    return max(1, int(asked)) if asked else max(1, min(4, (os.cpu_count() or 2) - 1))


def render_storyboard(
    storyboard: Storyboard,
    spoken: Sequence[SpokenBeat],
    out_dir: str | Path,
    passages: PaperText | Sequence[Passage] | None = None,
    quality: Literal["draft", "final"] = "draft",
    sandbox: Literal["docker", "none"] = "docker",
) -> RenderResult:
    if sandbox not in ("docker", "none"):
        raise ValueError(f"unknown sandbox '{sandbox}'")
    if sandbox == "none" and any(s.template == "Custom" for s in storyboard.scenes):
        raise ValueError("Custom scenes need sandbox='docker'")
    if sandbox == "docker" and (problem := docker_problem()):
        raise SandboxError(problem)
    settings = QUALITY[quality]
    width, height, fps, crf = settings
    out = Path(out_dir)
    folder = out / "scenes"
    folder.mkdir(parents=True, exist_ok=True)
    times = plan(storyboard.scenes, spoken)
    with ThreadPoolExecutor(_workers()) as pool:
        made = list(pool.map(lambda t: _render_scene(t, settings, sandbox, folder), times))
    ordered = [s for t in times for s in t.spoken]

    # Sound: every sentence at its exact place.
    total = times[-1].end
    frames = round(total * fps)
    track = np.zeros(round(total * RATE), np.float32)
    at = 0.0
    for s in ordered:
        audio = read_wav(s.wav)
        i = round(at * RATE)
        audio = audio[: max(0, len(track) - i)]
        track[i : i + len(audio)] = audio
        at += s.duration
    sound = out / "voice.wav"
    write_wav(sound, track)

    # Picture: every scene cut or held to its exact number of frames.
    inputs, chains = [], []
    for i, ((path, _), t) in enumerate(zip(made, times, strict=True)):
        inputs += ["-i", path]
        chains.append(
            f"[{i}:v]fps={fps},tpad=stop_mode=clone:stop_duration=3,trim=end_frame={t.frames(fps)},"
            f"setpts=PTS-STARTPTS,setsar=1[v{i}]"
        )
    joined = "".join(f"[v{i}]" for i in range(len(made)))
    graph = ";".join([*chains, f"{joined}concat=n={len(made)}:v=1:a=0,format=yuv420p[v]"])
    video = out / "video.mp4"
    run_ffmpeg(
        *inputs, "-i", sound,
        "-filter_complex", f"{graph};[{len(made)}:a]{loudnorm_filter(sound)},aresample=48000,apad[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", crf, "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-r", fps, "-g", fps * 2, "-frames:v", frames,
        "-c:a", "aac", "-b:a", "112k", "-ac", "1", "-t", f"{frames / fps:.4f}",
        "-map_metadata", "-1", "-movflags", "+faststart", video,
    )  # fmt: skip

    captions = out / "captions.vtt"
    captions.write_text(webvtt(ordered), encoding="utf-8")

    # Cover: the opening scene once everything is on screen, just before it fades.
    cover = out / "thumbnail.jpg"
    moment = max(0.0, min(times[0].end - 0.55, total - 0.2))
    _frame(video, moment, cover, 720 if quality == "final" else width)

    result = RenderResult(
        video=str(video),
        thumbnail=str(cover),
        captions=str(captions),
        duration=round(frames / fps, 3),
        width=width,
        height=height,
        timeline=_timeline(times, passages),
        scenes=[r for _, r in made],
    )
    (out / "result.json").write_text(result.model_dump_json(indent=1), encoding="utf-8")
    return result


def _timeline(
    times: Sequence[SceneTime], passages: PaperText | Sequence[Passage] | None
) -> list[TimelineEntry]:
    known = {p.id: p for p in (passages.passages if isinstance(passages, PaperText) else passages or [])}
    out = []
    for t in times:
        at = t.start
        for beat, s in zip(t.scene.beats, t.spoken, strict=True):
            out.append(
                TimelineEntry(
                    beat=beat.id,
                    scene=t.scene.id,
                    start=round(at, 3),
                    end=round(at + s.duration, 3),
                    say=beat.say,
                    sources=[known[i] for i in beat.sources if i in known],
                )
            )
            at += s.duration
    return out


def _frame(video: str | Path, seconds: float, target: Path, width: int | None = None) -> None:
    scale = ["-vf", f"scale={width}:-2:flags=lanczos"] if width else []
    run_ffmpeg("-ss", f"{seconds:.3f}", "-i", video, "-frames:v", "1", *scale, "-q:v", "3", target)


def grab_frames(result: RenderResult, scene_id: str, count: int = 3) -> list[str]:
    """Frames spread over a scene; the last one shows it complete, before the fade."""
    entries = [e for e in result.timeline if e.scene == scene_id]
    if not entries:
        raise ValueError(f"no scene '{scene_id}' in this video")
    start, end = entries[0].start, min(entries[-1].end - 0.5, result.duration - 0.1)
    folder = Path(result.video).parent / "frames"
    folder.mkdir(exist_ok=True)
    out = []
    for i in range(count):
        moment = start + (end - start) * (i + 1) / count
        path = folder / f"{scene_id}-{i + 1}.jpg"
        _frame(result.video, max(start, moment), path)
        out.append(str(path))
    return out
