"""Storyboard to video.

Importing this needs neither manim nor torch; they load only when used.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from ..schema import LayoutIssue, PaperText, Passage, RenderResult, Scene, SpokenBeat, Storyboard
from .custom import CUSTOM_GUIDE, check_code
from .params import validate_params
from .registry import TEMPLATES, TemplateInfo

__all__ = [
    "CUSTOM_GUIDE",
    "TEMPLATES",
    "TemplateInfo",
    "check_code",
    "check_scene",
    "fallback_scene",
    "grab_frames",
    "render_storyboard",
    "speak",
    "validate_params",
]


def check_scene(scene: Scene, spoken: Sequence[SpokenBeat] | None = None) -> list[LayoutIssue]:
    """Build the scene without drawing it and report what is wrong. Empty means good.

    Runs in a separate process with a time limit; Custom scenes run in the Docker sandbox.
    Without `spoken`, sentence lengths are estimated from the number of words.
    """
    from .check import check_scene as run

    return run(scene, spoken)


def fallback_scene(scene: Scene) -> Scene:
    """A plain scene with the same beats that always renders."""
    from .fallback import fallback_scene as run

    return run(scene)


def speak(
    storyboard: Storyboard, out_dir: str | Path, voice: Literal["kokoro", "fake"] = "kokoro"
) -> list[SpokenBeat]:
    """One wav per beat, with word timings. Unchanged sentences come from the cache."""
    from .voice import speak as run

    return run(storyboard, out_dir, voice)


def render_storyboard(
    storyboard: Storyboard,
    spoken: Sequence[SpokenBeat],
    out_dir: str | Path,
    passages: PaperText | Sequence[Passage] | None = None,
    quality: Literal["draft", "final"] = "draft",
    sandbox: Literal["docker", "none"] = "docker",
) -> RenderResult:
    """Render, join, add sound, captions and a cover. `sandbox="none"` refuses Custom scenes.

    A scene that fails to render is replaced by `fallback_scene` and marked `used_fallback`.
    """
    from .assemble import render_storyboard as run

    return run(storyboard, spoken, out_dir, passages, quality, sandbox)


def grab_frames(result: RenderResult, scene_id: str, count: int = 3) -> list[str]:
    """JPG frames spread over one scene, for a person or a vision model to look at."""
    from .assemble import grab_frames as run

    return run(result, scene_id, count)
