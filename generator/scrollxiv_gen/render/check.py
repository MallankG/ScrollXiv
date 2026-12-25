"""Finds layout problems without drawing the scene."""

from __future__ import annotations

from collections.abc import Sequence

from ..schema import LayoutIssue, Scene, SpokenBeat
from .custom import check_code
from .params import validate_params
from .sandbox import SandboxError, can_run_locally, run_job
from .timing import estimate, plan

CHECK_TIMEOUT = 90.0
CHECK_FPS = 10


def check_scene(
    scene: Scene, spoken: Sequence[SpokenBeat] | None = None, timeout: float = CHECK_TIMEOUT
) -> list[LayoutIssue]:
    def error(message: str) -> LayoutIssue:
        return LayoutIssue(scene_id=scene.id, kind="error", message=message)

    custom = scene.template == "Custom"
    problems = check_code(scene.code or "") if custom else validate_params(scene.template, scene.params)
    if problems:
        return [error(p) for p in problems]
    wanted = {b.id for b in scene.beats}
    mine = [s for s in spoken or [] if s.beat_id in wanted]
    if not mine:
        mine = [estimate(b, i == len(scene.beats) - 1) for i, b in enumerate(scene.beats)]
    time = plan([scene], mine)[0]
    job = {
        "mode": "check",
        "template": scene.template,
        "params": scene.params,
        "code": scene.code,
        "beats": time.job(CHECK_FPS),
        "end_frames": time.end_frames(CHECK_FPS),
        "fps": CHECK_FPS,
        "width": 54,
        "height": 96,
    }
    try:
        result, _ = run_job(job, "docker" if custom or not can_run_locally() else "none", timeout)
        return [LayoutIssue(scene_id=scene.id, **issue) for issue in result["issues"]]
    except SandboxError as problem:
        return [error(str(problem))]
    except (TypeError, ValueError):  # a forged result from the sandbox
        return [error("the scene process wrote an unreadable result")]
