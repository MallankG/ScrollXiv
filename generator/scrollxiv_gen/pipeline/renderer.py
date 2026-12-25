"""The renderer as the pipeline sees it. Tests pass their own object with the same methods."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Protocol

from ..schema import LayoutIssue, PaperText, RenderResult, Scene, SpokenBeat, Storyboard


class Renderer(Protocol):
    templates: Mapping[str, Any]  # name -> object with description, params_schema, example
    custom_guide: str

    def not_ready(self, sandbox: str, voice: str) -> str | None: ...
    def validate_params(self, template: str, params: dict[str, Any]) -> list[str]: ...
    def check_code(self, code: str) -> list[str]: ...
    def check_scene(self, scene: Scene, spoken: Sequence[SpokenBeat] | None = None) -> list[LayoutIssue]: ...
    def fallback_scene(self, scene: Scene) -> Scene: ...
    def speak(self, storyboard: Storyboard, out_dir: Path, voice: str) -> list[SpokenBeat]: ...
    def render(
        self,
        storyboard: Storyboard,
        spoken: Sequence[SpokenBeat],
        out_dir: Path,
        passages: PaperText | None,
        quality: str,
        sandbox: str,
    ) -> RenderResult: ...
    def grab_frames(self, result: RenderResult, scene_id: str, count: int) -> list[str]: ...


class RealRenderer:
    def __init__(self) -> None:
        from .. import render

        self._r = render
        self.templates = render.TEMPLATES
        self.custom_guide = render.CUSTOM_GUIDE
        self.validate_params = render.validate_params
        self.check_code = render.check_code
        self.check_scene = render.check_scene
        self.fallback_scene = render.fallback_scene
        self.grab_frames = render.grab_frames

    def not_ready(self, sandbox: str, voice: str) -> str | None:
        """What this computer lacks. Asked before any model call, so none is wasted."""
        from ..render.sandbox import can_run_locally, docker_problem

        if voice == "kokoro" and find_spec("kokoro") is None:
            return "The voice is not installed. Run: uv sync --extra voice"
        if sandbox == "docker":
            return docker_problem()
        if not can_run_locally():
            return "Manim is not installed. Run: uv sync --extra render"
        return None

    def speak(self, storyboard: Storyboard, out_dir: Path, voice: str) -> list[SpokenBeat]:
        return self._r.speak(storyboard, out_dir, voice=voice)

    def render(
        self,
        storyboard: Storyboard,
        spoken: Sequence[SpokenBeat],
        out_dir: Path,
        passages: PaperText | None,
        quality: str,
        sandbox: str,
    ) -> RenderResult:
        return self._r.render_storyboard(
            storyboard, spoken, out_dir, passages=passages, quality=quality, sandbox=sandbox
        )
