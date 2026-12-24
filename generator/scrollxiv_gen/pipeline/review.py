"""Let a vision model look at a few pictures of the draft. Optional: a video never waits for this."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from ..schema import RenderResult, Storyboard
from . import prompts
from .llm import LLM, Image, Problems
from .renderer import Renderer

FRAMES_PER_SCENE = 2


class Look(BaseModel):
    id: str
    ok: bool
    problem: str = ""


class Looks(BaseModel):
    scenes: list[Look]


def look_at_frames(llm: LLM, renderer: Renderer, board: Storyboard, draft: RenderResult) -> dict[str, str]:
    """Visible faults by scene id. One call for the whole video."""
    images = []
    for scene in board.scenes:
        for n, path in enumerate(renderer.grab_frames(draft, scene.id, FRAMES_PER_SCENE), start=1):
            file = Path(path)
            mime = "image/png" if file.suffix.lower() == ".png" else "image/jpeg"
            images.append(Image(f"Scene {scene.id}, picture {n}:", file.read_bytes(), mime))
    wanted = {s.id for s in board.scenes}

    def check(answer: Looks) -> Problems:
        missing = wanted - {s.id for s in answer.scenes}
        return Problems([f"no answer for {', '.join(sorted(missing))}"] if missing else [])

    spoken = [{"id": s.id, "says": [b.say for b in s.beats]} for s in board.scenes]
    request = prompts.build(
        "review", scenes=prompts.json_block("scenes", spoken), images=images, max_tokens=3000, temperature=0.0
    )
    answer = llm.ask("review", prompts.version("review"), request, Looks, check=check)
    return {
        s.id: s.problem.strip()[:400] or "something is hard to see"
        for s in answer.value.scenes
        if s.id in wanted and not s.ok
    }
