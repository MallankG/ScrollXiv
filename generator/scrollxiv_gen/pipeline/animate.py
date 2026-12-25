"""Make every scene drawable: write custom code, check the layout, fix it, or fall back to a plain scene."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from ..schema import PaperText, Scene, SpokenBeat
from . import prompts
from .errors import ModelError
from .factcheck import ask_checker, screen_item
from .llm import LLM, Problems
from .renderer import Renderer
from .script import CUSTOM_TODO, cited, number_problems, params_problems, templates_text

MAX_FIXES = 3


class Code(BaseModel):
    code: str


class Fix(BaseModel):
    template: str
    params: dict[str, Any] = {}
    code: str | None = None


@dataclass
class SceneOutcome:
    scene: Scene
    attempts: int = 1
    used_fallback: bool = False
    writers: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)  # what was wrong along the way


class Animator:
    def __init__(
        self,
        llm: LLM,
        paper: PaperText,
        renderer: Renderer,
        *,
        allow_custom: bool = True,
        say: Callable[[str], None] = lambda _: None,
    ) -> None:
        self.llm, self.paper, self.renderer = llm, paper, renderer
        self.allow_custom, self.say = allow_custom, say

    def problems(self, scene: Scene, spoken: Sequence[SpokenBeat]) -> list[str]:
        """Cheap checks first; the renderer's layout check only sees scenes that passed them."""
        if scene.template == "Custom":
            if scene.code == CUSTOM_TODO:
                return ["the code is not written yet"]
            if found := self.renderer.check_code(scene.code or ""):
                return found
        elif found := self.renderer.validate_params(scene.template, scene.params):
            return [f"params: {p}" for p in found]
        if found := [p for p in number_problems(scene, self.paper) if ".screen" in p]:
            return found
        ids = {b.id for b in scene.beats}
        timing = [s for s in spoken if s.beat_id in ids]
        issues = self.renderer.check_scene(scene, timing or None)
        return [f"{i.kind}{f' at {i.beat_id}' if i.beat_id else ''}: {i.message}" for i in issues]

    def make(self, scene: Scene, spoken: Sequence[SpokenBeat]) -> SceneOutcome:
        out = SceneOutcome(scene)
        if scene.template == "Custom" and scene.code == CUSTOM_TODO:
            if not self.allow_custom:
                return self._fall_back(out, ["custom scenes are switched off"])
            try:
                self._write_code(out)
            except ModelError as error:
                return self._fall_back(out, [str(error)])
        return self.settle(out, spoken)

    def settle(
        self, out: SceneOutcome, spoken: Sequence[SpokenBeat], complaint: list[str] | None = None
    ) -> SceneOutcome:
        """Fix until the checks pass, at most three times. `complaint`: a fault a reviewer saw."""
        found = complaint or self.problems(out.scene, spoken)
        for _ in range(MAX_FIXES):
            if not found:
                return out
            out.problems += found
            self.say(f"scene {out.scene.id}: fixing {_short(found)}")
            try:
                self._fix(out, found)
            except ModelError as error:
                found = [str(error)]
                break
            found = self.problems(out.scene, spoken)
        return self._fall_back(out, found) if found else out

    def _fall_back(self, out: SceneOutcome, why: list[str]) -> SceneOutcome:
        self.say(f"scene {out.scene.id}: using a plain scene instead ({_short(why)})")
        out.problems += why
        out.scene = self._same_words(out.scene, self.renderer.fallback_scene(out.scene))
        out.used_fallback = True
        return out

    @staticmethod
    def _same_words(old: Scene, new: Scene) -> Scene:
        """The sentences are recorded and fact-checked, so a new picture never changes them."""
        return new.model_copy(update={"id": old.id, "purpose": old.purpose, "beats": old.beats})

    def _write_code(self, out: SceneOutcome) -> None:
        scene = out.scene

        def check(answer: Code) -> Problems:
            return Problems(soft=self.renderer.check_code(answer.code))

        request = prompts.build(
            "custom_scene",
            guide=self.renderer.custom_guide,
            scene=prompts.json_block("scene", scene.model_dump(exclude={"code", "template"})),
            passages=prompts.passages_block("passages", cited(self.paper, scene.beats)),
            max_tokens=12000,
        )
        answer = self.llm.ask("custom_scene", prompts.version("custom_scene"), request, Code, check=check)
        out.writers.add(answer.model)
        out.scene = scene.model_copy(update={"code": answer.value.code, "params": {}})

    def _fix(self, out: SceneOutcome, found: list[str]) -> None:
        scene, renderer = out.scene, self.renderer
        custom = scene.template == "Custom"

        def check(fix: Fix) -> Problems:
            if fix.template == "Custom":
                if not custom:
                    return Problems(["use a template from the list, not Custom"])
                if not fix.code:
                    return Problems(['template Custom needs "code"'])
                return Problems()
            return Problems(soft=params_problems(renderer, fix.template, fix.params))

        rule = '- Do not write code. Set "code" to null.'
        if custom:
            rule = '- Return template "Custom" with the whole corrected "code", or switch to a template.'
        request = prompts.build(
            "fix_scene",
            code_rule=rule,
            template=scene.template,
            problems=prompts.json_block("problems", found[:20]),
            scene=prompts.json_block("scene", scene.model_dump()),
            templates=templates_text(renderer),
            guide=renderer.custom_guide if custom else "",
            passages=prompts.passages_block("passages", cited(self.paper, scene.beats)),
            max_tokens=12000,
            temperature=0.3 + 0.1 * out.attempts,
        )
        # Code needs the stronger model; filling in a template does not.
        task = "custom_scene" if custom else "fix_scene"
        answer = self.llm.ask(task, prompts.version("fix_scene"), request, Fix, check=check)
        fix = answer.value
        out.attempts += 1
        out.writers.add(answer.model)
        is_code = fix.template == "Custom"
        out.scene = Scene(
            id=scene.id,
            purpose=scene.purpose,
            template=fix.template,
            params={} if is_code else fix.params,
            code=fix.code if is_code else None,
            beats=scene.beats,
        )

    def recheck_screens(
        self, before: dict[str, Scene], outcomes: list[SceneOutcome], writers: Collection[str]
    ) -> None:
        """Pictures changed after the fact check get their on-screen words checked again, in one call."""
        changed = [
            o for o in outcomes if not o.used_fallback and _picture(o.scene) != _picture(before[o.scene.id])
        ]
        items = [i for o in changed if (i := screen_item(o.scene))]
        if not items:
            return
        all_writers = set(writers).union(*(o.writers for o in changed))
        verdicts, _ = ask_checker(self.llm, self.paper, items, all_writers)
        for o in changed:
            v = verdicts.get(f"{o.scene.id}.screen")
            if v and v.verdict != "yes":
                self._fall_back(o, [f"the new on-screen text is not backed by the paper: {v.reason}"])


def _picture(scene: Scene) -> tuple[Any, ...]:
    return scene.template, scene.params, scene.code


def _short(problems: list[str]) -> str:
    more = f" and {len(problems) - 1} more" if len(problems) > 1 else ""
    return problems[0][:140] + more
