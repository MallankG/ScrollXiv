"""Understand the paper and write the storyboard."""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..schema import Beat, PaperText, Passage, Scene, Storyboard
from . import prompts
from .fetch import is_abstract_only
from .llm import LLM, Answer, Problems
from .numbers import unsupported
from .renderer import Renderer
from .screen import on_screen

MIN_WORDS, MAX_WORDS = 280, 310  # what we ask for
LEAST_WORDS, MOST_WORDS = 250, 340  # what we accept when a weaker model cannot hit it exactly
MAX_CUSTOM = 2
PAPER_CHARS = 150_000
SCRIPT_CHARS = 60_000
CUSTOM_TODO = "# not written yet"

_ABSTRACT_MODE = (
    "Only the abstract of this paper could be read. Use nothing else, and do not guess at details."
)


class _Loose(BaseModel):
    """Model answers may carry extra fields; we ignore them."""


class Finding(_Loose):
    claim: str
    passage: str = ""


class Formula(_Loose):
    tex: str = ""
    spoken: str = ""
    passage: str = ""


class Understanding(_Loose):
    one_idea: str = Field(min_length=10)
    why_it_matters: str = ""
    how_it_works: list[str] = Field(min_length=1)
    analogy: str = ""
    key_results: list[Finding] = []
    limits: list[Finding] = []
    formula: Formula | None = None
    passages: list[str] = Field(min_length=1)


class DraftBeat(_Loose):
    say: str = Field(min_length=1, max_length=400)
    show: str = ""
    sources: list[str] = []


class DraftScene(_Loose):
    purpose: Literal["hook", "problem", "idea", "result", "limits"]
    template: str
    params: dict[str, Any] = {}
    beats: list[DraftBeat] = Field(min_length=1)


class Draft(_Loose):
    title: str = Field(min_length=3, max_length=80)
    one_idea: str = Field(min_length=3)
    takeaway: str = Field(min_length=3, max_length=160)
    scenes: list[DraftScene] = Field(min_length=1, max_length=9)


class RedoDraft(_Loose):
    template: str
    params: dict[str, Any] = {}
    beats: list[DraftBeat] = Field(min_length=1)


# --- choosing text ---------------------------------------------------------


def fit(passages: Iterable[Passage], limit: int) -> list[Passage]:
    """As many passages as fit, giving up appendices first, in the paper's order."""
    order = list(passages)
    ranked = sorted(
        range(len(order)), key=lambda i: (order[i].id.startswith("a") and order[i].section != "Abstract", i)
    )
    keep, size = set(), 0
    for i in ranked:
        size += len(order[i].text) + 60
        if size > limit:
            break
        keep.add(i)
    return [p for i, p in enumerate(order) if i in keep]


def cited(paper: PaperText, beats: Iterable[Beat]) -> list[Passage]:
    wanted = {s for b in beats for s in b.sources}
    return [p for p in paper.passages if p.id in wanted]


def templates_text(renderer: Renderer, only: Collection[str] | None = None) -> str:
    out = []
    for name, info in renderer.templates.items():
        if only is not None and name not in only:
            continue
        schema = json.dumps(_short_schema(info.params_schema), ensure_ascii=False, separators=(",", ":"))
        example = json.dumps(info.example, ensure_ascii=False, separators=(",", ":"))
        beats = getattr(info, "beats", None)
        suits = f" Suits about {beats} beats." if beats else ""
        out.append(f"### {name}\n{info.description}{suits}\nSchema: {schema}\nExample: {example}")
    return "\n\n".join(out)


def _short_schema(schema: Any) -> Any:
    """The generated schema without its automatic titles, to save tokens."""
    if isinstance(schema, dict):
        return {k: _short_schema(v) for k, v in schema.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(schema, list):
        return [_short_schema(v) for v in schema]
    return schema


# --- checks shared by every step that writes sentences ---------------------


def count_words(texts: Iterable[str]) -> int:
    return sum(len(re.findall(r"[^\W_]+(?:['’.\-][^\W_]+)*", t)) for t in texts)


def sentence_problems(say: str) -> list[str]:
    out = []
    if re.search(r"[\\$^_={}<>|]", say):
        out.append("contains symbols; say formulas in words")
    if re.search(r"https?:|www\.|\w@\w|\b\w+\.(?:com|org|net|io|ai|ly|co)\b", say, re.I):
        out.append("contains a web or mail address")
    if count_words([say]) > 40:
        out.append("is too long to say in one breath; use at most 25 words")
    return out


def source_problems(sources: list[str], paper: PaperText) -> list[str]:
    if not sources:
        return ["has no sources"]
    unknown = [s for s in sources if paper.passage(s) is None]
    return [f"cites unknown passages: {', '.join(unknown)}"] if unknown else []


def params_problems(renderer: Renderer, template: str, params: dict[str, Any]) -> list[str]:
    if template == "Custom":
        brief = params.get("brief")
        return [] if isinstance(brief, str) and brief.strip() else ['Custom needs params {"brief": "..."}']
    if template not in renderer.templates:
        return [f"there is no template '{template}'; choose from {', '.join(renderer.templates)}"]
    return renderer.validate_params(template, params)


def number_problems(scene: Scene, paper: PaperText) -> list[str]:
    """Numbers said or shown in a scene that its cited passages do not contain."""
    out = []
    for beat in scene.beats:
        texts = [p.text for p in cited(paper, [beat])]
        out += [f"{beat.id}: '{n}' is not in its cited passages" for n in unsupported(beat.say, texts)]
    texts = [p.text for p in cited(paper, scene.beats)]
    missing = dict.fromkeys(n for shown in on_screen(scene) for n in unsupported(shown, texts))
    return out + [f"{scene.id}.screen: '{n}' is shown but is not in the scene's passages" for n in missing]


def _to_scene(scene_id: str, purpose: str, draft: DraftScene | RedoDraft) -> Scene:
    custom = draft.template == "Custom"
    return Scene(
        id=scene_id,
        purpose=purpose,  # type: ignore[arg-type]
        template=draft.template,
        params=draft.params,
        code=CUSTOM_TODO if custom else None,
        beats=[
            Beat(
                id=f"{scene_id}.b{i}",
                say=re.sub(r"\s+", " ", b.say).strip(),
                show=b.show,
                sources=list(dict.fromkeys(b.sources)),
            )
            for i, b in enumerate(draft.beats, start=1)
        ],
    )


def to_storyboard(draft: Draft, paper_id: str) -> Storyboard:
    return Storyboard(
        paper_id=paper_id,
        title=draft.title,
        one_idea=draft.one_idea,
        takeaway=draft.takeaway,
        scenes=[_to_scene(f"s{i}", s.purpose, s) for i, s in enumerate(draft.scenes, start=1)],
    )


# --- the two steps ---------------------------------------------------------


def understand(llm: LLM, paper: PaperText) -> Answer[Understanding]:
    def check(u: Understanding) -> Problems:
        known = [p for p in u.passages if paper.passage(p)]
        problems = Problems()
        if not known:
            problems.hard.append("passages: none of these ids exist in the paper")
        elif len(known) < len(u.passages):
            unknown = [p for p in u.passages if p not in known]
            problems.soft.append(f"passages: these ids do not exist: {', '.join(unknown[:10])}")
        for name, findings in (("key_results", u.key_results), ("limits", u.limits)):
            for f in findings:
                source = paper.passage(f.passage)
                if source is None:
                    problems.soft.append(f"{name}: '{f.passage}' is not a passage id")
                elif missing := unsupported(f.claim, [source.text]):
                    problems.soft.append(f"{name}: {', '.join(missing)} is not in passage {f.passage}")
        return problems

    request = prompts.build(
        "understand",
        mode=_ABSTRACT_MODE if is_abstract_only(paper) else "",
        paper=prompts.paper_block(paper, fit(paper.passages, PAPER_CHARS)),
        temperature=0.2,
    )
    return llm.ask("understand", prompts.version("understand"), request, Understanding, check=check)


def script_passages(paper: PaperText, notes: Understanding) -> list[Passage]:
    extra = [f.passage for f in [*notes.key_results, *notes.limits]]
    extra += [notes.formula.passage] if notes.formula else []
    return _with_neighbours(paper, [*notes.passages, *extra])


def _with_neighbours(paper: PaperText, ids: Iterable[str]) -> list[Passage]:
    """The abstract, the given passages, and the one after each, as far as they fit."""
    index = {p.id: i for i, p in enumerate(paper.passages)}
    picked = [index[i] for i in dict.fromkeys(ids) if i in index]
    order = [i for i, p in enumerate(paper.passages) if p.id.startswith("abs.")]
    order += picked + [i + 1 for i in picked if i + 1 < len(paper.passages)]
    keep, size = set(), 0
    for i in dict.fromkeys(order):
        size += len(paper.passages[i].text) + 60
        if size > SCRIPT_CHARS:
            break
        keep.add(i)
    return [p for i, p in enumerate(paper.passages) if i in keep]


def write_storyboard(
    llm: LLM, paper: PaperText, notes: Understanding, renderer: Renderer, max_custom: int = MAX_CUSTOM
) -> tuple[Storyboard, Answer[Draft]]:
    passages = script_passages(paper, notes)
    visible = paper.model_copy(update={"passages": passages})
    short = is_abstract_only(paper)

    def check(draft: Draft) -> Problems:
        problems = Problems()
        try:
            board = to_storyboard(draft, paper.id)
        except ValueError as error:
            return Problems([str(error)[:300]])
        if not 5 <= len(board.scenes) <= 7:
            problems.hard.append(f"there are {len(board.scenes)} scenes; use 5 to 7")
        if board.scenes[0].purpose != "hook":
            problems.hard.append('the first scene must have purpose "hook"')
        custom = sum(s.template == "Custom" for s in board.scenes)
        if custom > max_custom:
            problems.hard.append(f"{custom} scenes use Custom; at most {max_custom} may")
        words = count_words(b.say for b in board.beats())
        if not MIN_WORDS <= words <= MAX_WORDS:
            far = not LEAST_WORDS <= words <= MOST_WORDS
            (problems.hard if far else problems.soft).append(
                f"the script has {words} spoken words; it needs {MIN_WORDS} to {MAX_WORDS}"
            )
        if short and not any("abstract" in b.say.lower() for b in board.beats()):
            problems.hard.append(
                "one sentence must say that this video is based on the paper's abstract only"
            )
        for scene in board.scenes:
            for beat in scene.beats:
                problems.hard += [f"{beat.id}: {p}" for p in sentence_problems(beat.say)]
                problems.hard += [f"{beat.id}: {p}" for p in source_problems(beat.sources, visible)]
            problems.soft += [
                f"{scene.id} params: {p}" for p in params_problems(renderer, scene.template, scene.params)
            ]
            problems.soft += number_problems(scene, visible)
        return problems

    mode = (
        f"\n{_ABSTRACT_MODE} One sentence must say that the video is based on the abstract only."
        if short
        else ""
    )
    request = prompts.build(
        "storyboard",
        min_words=str(MIN_WORDS),
        max_words=str(MAX_WORDS),
        max_custom=str(max_custom),
        mode=mode,
        templates=templates_text(renderer),
        notes=prompts.json_block("notes", notes.model_dump()),
        paper=prompts.paper_block(paper, passages),
        max_tokens=16000,
        temperature=0.7,
    )
    answer = llm.ask("storyboard", prompts.version("storyboard"), request, Draft, check=check)
    return to_storyboard(answer.value, paper.id), answer


def redo_scene(
    llm: LLM, paper: PaperText, board: Storyboard, scene_id: str, note: str, renderer: Renderer
) -> tuple[Storyboard, Answer[RedoDraft]]:
    """Write one scene again, following a reviewer's note. All other scenes stay as they are."""
    old = next(s for s in board.scenes if s.id == scene_id)
    near = [i for beat in [*old.beats, *board.beats()] for i in beat.sources]
    passages = _with_neighbours(paper, near)
    visible = paper.model_copy(update={"passages": passages})
    others = sum(s.template == "Custom" for s in board.scenes if s.id != scene_id)
    old_words = count_words(b.say for b in old.beats)

    def check(draft: RedoDraft) -> Problems:
        problems = Problems()
        scene = _to_scene(scene_id, old.purpose, draft)
        if draft.template == "Custom" and others >= MAX_CUSTOM:
            problems.hard.append(f"{MAX_CUSTOM} other scenes already use Custom; choose a template")
        words = count_words(b.say for b in scene.beats)
        if words > old_words * 1.5 + 10:
            problems.soft.append(f"the scene has {words} words; keep it near {old_words}")
        for beat in scene.beats:
            problems.hard += [f"{beat.id}: {p}" for p in sentence_problems(beat.say)]
            problems.hard += [f"{beat.id}: {p}" for p in source_problems(beat.sources, visible)]
        problems.soft += [f"params: {p}" for p in params_problems(renderer, scene.template, scene.params)]
        problems.soft += number_problems(scene, visible)
        return problems

    whole = [{"id": s.id, "purpose": s.purpose, "say": [b.say for b in s.beats]} for s in board.scenes]
    request = prompts.build(
        "redo",
        note=prompts.json_block("reviewer note", note[:2000]),
        scene=prompts.json_block("scene to redo", old.model_dump(exclude={"code"})),
        storyboard=prompts.json_block("the whole script", whole),
        templates=templates_text(renderer),
        passages=prompts.passages_block("passages", passages),
        temperature=0.7,
    )
    answer = llm.ask("redo", prompts.version("redo"), request, RedoDraft, check=check)
    return replace_scene(board, _to_scene(scene_id, old.purpose, answer.value)), answer


def replace_scene(board: Storyboard, *new: Scene) -> Storyboard:
    by_id: Mapping[str, Scene] = {s.id: s for s in new}
    return board.model_copy(update={"scenes": [by_id.get(s.id, s) for s in board.scenes]})
