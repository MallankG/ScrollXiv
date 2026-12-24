"""Check every claim against the paper: numbers with code, meaning with a second model."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from ..schema import PaperText, Passage, Scene, Storyboard
from . import prompts
from .errors import NeedsHuman
from .llm import LLM, Problems
from .numbers import unsupported
from .renderer import Renderer
from .screen import on_screen
from .script import (
    cited,
    number_problems,
    params_problems,
    sentence_problems,
    source_problems,
    templates_text,
)

MAX_REWRITES = 2


class Verdict(BaseModel):
    id: str
    verdict: Literal["yes", "partly", "no"]
    reason: str = ""

    @field_validator("verdict", mode="before")
    @classmethod
    def _tidy(cls, value: Any) -> Any:
        return value.strip().lower().rstrip(".") if isinstance(value, str) else value


class Verdicts(BaseModel):
    items: list[Verdict]


class NewBeat(BaseModel):
    id: str
    say: str = Field(min_length=1, max_length=400)
    sources: list[str] = []


class NewScene(BaseModel):
    id: str
    params: dict[str, Any] | None = None
    beats: list[NewBeat] = []


class Rewrite(BaseModel):
    title: str | None = Field(None, max_length=80)
    one_idea: str | None = None
    takeaway: str | None = Field(None, max_length=160)
    scenes: list[NewScene] = []


@dataclass(frozen=True)
class Item:
    id: str
    text: str
    passages: tuple[str, ...]


@dataclass
class FactReport:
    storyboard: Storyboard
    writers: set[str]
    rewrites: int = 0
    checkers: set[str] = field(default_factory=set)
    history: list[list[str]] = field(default_factory=list)  # problems found in each round


HEADLINES = ("title", "one_idea", "takeaway")


def scene_items(scene: Scene) -> list[Item]:
    items = [Item(b.id, b.say, tuple(b.sources)) for b in scene.beats]
    if screen := screen_item(scene):
        items.append(screen)
    return items


def screen_item(scene: Scene) -> Item | None:
    shown = [scene.params["brief"]] if _unwritten(scene) else on_screen(scene)
    if not shown:
        return None
    sources = tuple(dict.fromkeys(s for b in scene.beats for s in b.sources))
    return Item(f"{scene.id}.screen", " / ".join(shown), sources)


def _unwritten(scene: Scene) -> bool:
    return scene.template == "Custom" and isinstance(scene.params.get("brief"), str)


def headline_items(board: Storyboard, paper: PaperText) -> list[Item]:
    sources = dict.fromkeys(p.id for p in paper.passages if p.id.startswith("abs."))
    sources |= dict.fromkeys(s for b in board.beats() for s in b.sources)
    return [Item(name, getattr(board, name), tuple(sources)) for name in HEADLINES]


def ask_checker(
    llm: LLM, paper: PaperText, items: list[Item], writers: Collection[str]
) -> tuple[dict[str, Verdict], str]:
    """Verdicts by item id. The checking model is never one that wrote part of the script."""
    wanted = {i.id for i in items}

    def check(answer: Verdicts) -> Problems:
        missing = wanted - {v.id for v in answer.items}
        return Problems([f"no verdict for {', '.join(sorted(missing))}"] if missing else [])

    ids = {s for i in items for s in i.passages}
    listed = [{"id": i.id, "text": i.text, "cites": list(i.passages)} for i in items]
    request = prompts.build(
        "factcheck",
        items=prompts.json_block("items", listed),
        passages=prompts.passages_block("passages", [p for p in paper.passages if p.id in ids]),
        temperature=0.0,
    )
    version = prompts.version("factcheck")
    answer = llm.ask("factcheck", version, request, Verdicts, check=check, exclude=writers)
    # If an item was judged twice, the worse verdict counts.
    order = {"yes": 0, "partly": 1, "no": 2}
    out: dict[str, Verdict] = {}
    for v in answer.value.items:
        if v.id in wanted and (v.id not in out or order[v.verdict] > order[out[v.id].verdict]):
            out[v.id] = v
    return out, answer.model


def code_problems(
    board: Storyboard, paper: PaperText, only: Collection[str] | None = None
) -> dict[str, list[str]]:
    """Problems that plain code can find, by item id."""
    out: dict[str, list[str]] = {}
    for scene in board.scenes:
        if only is not None and scene.id not in only:
            continue
        for beat in scene.beats:
            for p in source_problems(beat.sources, paper) + sentence_problems(beat.say):
                out.setdefault(beat.id, []).append(p)
        for line in number_problems(scene, paper):
            where, _, what = line.partition(": ")
            out.setdefault(where, []).append(what)
    if only is None:
        for item in headline_items(board, paper):
            texts = [p.text for p in paper.passages if p.id in item.passages]
            for n in unsupported(item.text, [paper.title, *texts]):
                out.setdefault(item.id, []).append(f"'{n}' is not in the cited passages")
    return out


def check_facts(
    llm: LLM,
    paper: PaperText,
    board: Storyboard,
    writers: Collection[str],
    renderer: Renderer,
    *,
    only: Collection[str] | None = None,
    say: Callable[[str], None] = lambda _: None,
) -> FactReport:
    """Check, correct at most twice, then ask for a person. `only` limits the work to some scenes."""
    report = FactReport(board, set(writers))
    passed: dict[str, Item] = {}
    for round_ in range(MAX_REWRITES + 1):
        board = report.storyboard
        problems = code_problems(board, paper, only)
        items = [i for s in board.scenes if only is None or s.id in only for i in scene_items(s)]
        items += headline_items(board, paper) if only is None else []
        # Items the code already rejects will be rewritten anyway; items that passed are not asked again.
        ask = [i for i in items if i.id not in problems and passed.get(i.id) != i]
        if ask:
            verdicts, checker = ask_checker(llm, paper, ask, report.writers)
            report.checkers.add(checker)
            for item in ask:
                v = verdicts[item.id]
                if v.verdict == "yes":
                    passed[item.id] = item
                else:
                    why = v.reason or "the cited passages do not show this"
                    problems.setdefault(item.id, []).append(f"supported: {v.verdict}. {why}"[:500])
        lines = [f"{where}: {p}" for where, found in problems.items() for p in found]
        report.history.append(lines)
        if not lines:
            say(f"all {len(items)} claims are backed by the paper")
            return report
        if round_ == MAX_REWRITES:
            raise NeedsHuman(lines)
        say(f"{len(problems)} of {len(items)} claims need a correction (try {round_ + 1} of {MAX_REWRITES})")
        report.storyboard, writer = rewrite(llm, paper, board, problems, renderer)
        report.writers.add(writer)
        report.rewrites += 1
    raise AssertionError("unreachable")


def _nearby(paper: PaperText, scenes: list[Scene]) -> list[Passage]:
    """Cited passages plus the ones right before and after, in case a better source is next door."""
    used = {p.id for p in cited(paper, [b for s in scenes for b in s.beats])}
    keep = set()
    for i, p in enumerate(paper.passages):
        if p.id in used:
            keep |= {i - 1, i, i + 1}
        elif p.id.startswith("abs."):
            keep.add(i)
    return [p for i, p in enumerate(paper.passages) if i in keep]


def rewrite(
    llm: LLM, paper: PaperText, board: Storyboard, problems: dict[str, list[str]], renderer: Renderer
) -> tuple[Storyboard, str]:
    broken = {k.split(".")[0] for k in problems} - set(HEADLINES)
    scenes = [s for s in board.scenes if s.id in broken]
    headlines = [h for h in HEADLINES if h in problems]
    passages = _nearby(paper, scenes or board.scenes)

    def check(answer: Rewrite) -> Problems:
        out = Problems()
        changed = {b.id for s in answer.scenes for b in s.beats}
        for where in problems:
            if where in HEADLINES:
                if not getattr(answer, where):
                    out.hard.append(f"{where} is a problem but was not rewritten")
            elif where.endswith(".screen"):
                if not any(s.id == where.split(".")[0] and s.params is not None for s in answer.scenes):
                    out.hard.append(f"{where} is a problem, so scene {where.split('.')[0]} needs new params")
            elif where not in changed:
                out.hard.append(f"{where} is a problem but was not rewritten")
        new = _apply(board, answer, problems, paper)
        for scene in new.scenes:
            if scene.id not in broken:
                continue
            for beat in scene.beats:
                if beat.id in problems:
                    out.hard += [f"{beat.id}: {p}" for p in sentence_problems(beat.say)]
                    out.hard += [f"{beat.id}: {p}" for p in source_problems(beat.sources, paper)]
            for p in params_problems(renderer, scene.template, scene.params):
                out.soft.append(f"{scene.id} params: {p}")
            out.soft += number_problems(scene, paper)
        return out

    lines = [f"{where}: {p}" for where, found in problems.items() for p in found]
    shown: list[dict[str, Any]] = [s.model_dump(exclude={"code"}) for s in scenes]
    names = {s.template for s in scenes}
    request = prompts.build(
        "rewrite",
        problems=prompts.json_block("problems", lines),
        scenes=prompts.json_block(
            "scenes", {"headlines": {h: getattr(board, h) for h in headlines}, "scenes": shown}
        ),
        templates=templates_text(renderer, names) if names else "",
        passages=prompts.passages_block("passages", passages),
        temperature=0.3,
    )
    answer = llm.ask("rewrite", prompts.version("rewrite"), request, Rewrite, check=check)
    return _apply(board, answer.value, problems, paper), answer.model


def _apply(board: Storyboard, new: Rewrite, problems: dict[str, list[str]], paper: PaperText) -> Storyboard:
    """Take only what was asked for. Anything else the model changed is ignored."""
    scenes = []
    by_id = {s.id: s for s in new.scenes}
    for scene in board.scenes:
        change = by_id.get(scene.id)
        if change is None:
            scenes.append(scene)
            continue
        beats = {b.id: b for b in change.beats if b.id in problems}
        updated = []
        for beat in scene.beats:
            if b := beats.get(beat.id):
                sources = [s for s in dict.fromkeys(b.sources) if paper.passage(s)] or beat.sources
                beat = beat.model_copy(update={"say": " ".join(b.say.split()), "sources": sources})
            updated.append(beat)
        update: dict[str, Any] = {"beats": updated}
        if change.params is not None and f"{scene.id}.screen" in problems:
            update["params"] = change.params
        scenes.append(scene.model_copy(update=update))
    heads = {h: getattr(new, h) for h in HEADLINES if h in problems and getattr(new, h)}
    return board.model_copy(update={"scenes": scenes, **heads})
