"""The whole trip from paper to video, one saved step after another."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..schema import (
    PaperText,
    RenderResult,
    Scene,
    SceneReport,
    SpokenBeat,
    Storyboard,
)
from . import prompts
from .animate import Animator, SceneOutcome
from .errors import ConfigError, ModelError, PipelineError, QuotaExhausted
from .factcheck import check_facts
from .fetch import Downloader, Fetched, fetch_paper, split_id
from .llm import LLM
from .renderer import Renderer
from .review import look_at_frames
from .script import MAX_CUSTOM, Understanding, redo_scene, replace_scene, understand, write_storyboard
from .workspace import Workspace, fingerprint

Say = Callable[[str], None]


@dataclass(frozen=True)
class Options:
    voice: str = "kokoro"
    quality: Literal["draft", "final"] = "final"
    sandbox: Literal["docker", "none"] = "docker"
    review: bool = True  # let a vision model look at a draft


class VideoPackage(BaseModel):
    """Everything `publish` needs. Saved as video.json in the video's folder."""

    paper_id: str
    source: Literal["html", "pdf", "huggingface", "abstract", "unknown"]
    storyboard: Storyboard
    result: RenderResult
    model: str
    prompt_version: str
    model_calls: int = 0


@dataclass(frozen=True)
class Made:
    package: VideoPackage
    folder: Path


class _Script(BaseModel):
    storyboard: Storyboard
    writers: list[str]
    checkers: list[str] = []
    rewrites: int = 0


class _Speech(BaseModel):
    beats: list[SpokenBeat]


class _Picture(BaseModel):
    scene: Scene
    attempts: int
    used_fallback: bool
    writers: list[str]
    problems: list[str]


class _Pictures(BaseModel):
    scenes: list[_Picture]


class Maker:
    def __init__(
        self, llm: LLM, renderer: Renderer, get: Downloader, options: Options | None = None, say: Say = print
    ) -> None:
        self.llm, self.renderer, self.get = llm, renderer, get
        self.options = options or Options()
        self.say = say
        self._still_wanted: Callable[[], None] = lambda: None

    # --- public ---

    def check_ready(self) -> None:
        """Stop before any model call if this computer could not finish the video."""
        if problem := self.renderer.not_ready(self.options.sandbox, self.options.voice):
            raise ConfigError(problem)

    def make(self, text_id: str, out_root: Path, still_wanted: Callable[[], None] | None = None) -> Made:
        """Paper id to finished video. `still_wanted` may raise between steps to stop early."""
        self.check_ready()
        paper_id, _ = split_id(text_id)
        space = Workspace(out_root / paper_id.replace("/", "_"))
        self._still_wanted = still_wanted or (lambda: None)
        start = Counter(self.llm.calls)
        fetched = self._fetch(text_id, space, 1)
        paper = fetched.paper

        self._title(2, "Finding the main idea")
        notes, saved = space.step(
            "understand",
            fingerprint(paper, prompts.version("understand")),
            Understanding,
            lambda: understand(self.llm, paper).value,
        )
        self._done(saved, notes.one_idea)

        self._title(3, "Writing the script")
        max_custom = MAX_CUSTOM if self.options.sandbox == "docker" else 0

        def write() -> _Script:
            board, answer = write_storyboard(self.llm, paper, notes, self.renderer, max_custom)
            for warning in answer.warnings:
                self.say(f"   note: {warning}")
            return _Script(storyboard=board, writers=[answer.model])

        key = fingerprint(
            paper, notes, prompts.version("storyboard"), max_custom, sorted(self.renderer.templates)
        )
        script, saved = space.step("storyboard", key, _Script, write)
        self._done(saved, f"{len(script.storyboard.scenes)} scenes: {script.storyboard.title}")
        return self._finish(space, fetched.source, paper, script, start)

    def redo(
        self,
        paper_id: str,
        board: Storyboard,
        scene_id: str,
        note: str,
        out_root: Path,
        still_wanted: Callable[[], None] | None = None,
    ) -> Made:
        """Write one scene again and rebuild the video around it."""
        if scene_id not in {s.id for s in board.scenes}:
            raise PipelineError(f"The storyboard has no scene '{scene_id}'.")
        self.check_ready()
        name = f"{paper_id.replace('/', '_')}-redo-{fingerprint(board, scene_id, note)[:8]}"
        space = Workspace(out_root / name)
        self._still_wanted = still_wanted or (lambda: None)
        start = Counter(self.llm.calls)
        fetched = self._fetch(paper_id, space, 1)
        self._title(3, f"Writing scene {scene_id} again")

        def write() -> _Script:
            new, answer = redo_scene(self.llm, fetched.paper, board, scene_id, note, self.renderer)
            return _Script(storyboard=new, writers=[answer.model])

        key = fingerprint(fetched.paper, board, scene_id, note, prompts.version("redo"))
        script, saved = space.step("storyboard", key, _Script, write)
        self._done(saved, script.storyboard.title)
        return self._finish(space, fetched.source, fetched.paper, script, start, only={scene_id})

    def render_only(self, board: Storyboard, paper: PaperText | None, out: Path) -> Made:
        """Voice and pictures for a finished storyboard. No model is called."""
        self.check_ready()
        self._guard_custom(board)
        space = Workspace(out)
        speech = self._speak(space, board)
        self._title(9, f"Rendering the video ({self.options.quality})")
        result = self._render(space, board, speech, paper, self.options.quality)
        package = VideoPackage(
            paper_id=board.paper_id,
            source="unknown",
            storyboard=board,
            result=result,
            model="handmade",
            prompt_version="none",
        )
        return self._save(space, package)

    # --- steps ---

    def _fetch(self, text_id: str, space: Workspace, number: int) -> Fetched:
        self._title(number, "Reading the paper")
        paper_id, version = split_id(text_id)
        fetched, saved = space.step(
            "paper", fingerprint(paper_id, version), Fetched, lambda: fetch_paper(text_id, self.get)
        )
        for note in fetched.notes:
            self.say(f"   note: {note}")
        kind = {
            "html": "web version",
            "pdf": "PDF",
            "huggingface": "text from Hugging Face",
            "abstract": "ABSTRACT ONLY",
        }[fetched.source]
        self._done(saved, f"{fetched.paper.title} ({len(fetched.paper.passages)} passages, {kind})")
        return fetched

    def _finish(
        self,
        space: Workspace,
        source: Literal["html", "pdf", "huggingface", "abstract"],
        paper: PaperText,
        script: _Script,
        calls_before: Counter[tuple[str, str]],
        only: set[str] | None = None,
    ) -> Made:
        options, renderer = self.options, self.renderer
        self._guard_custom(script.storyboard)
        self._title(4, "Checking the facts")

        def check() -> _Script:
            report = check_facts(
                self.llm, paper, script.storyboard, script.writers, renderer, only=only, say=self._detail
            )
            return _Script(
                storyboard=report.storyboard,
                writers=sorted(report.writers),
                checkers=sorted(report.checkers),
                rewrites=report.rewrites,
            )

        key = fingerprint(
            paper, script, sorted(only or []), prompts.version("factcheck"), prompts.version("rewrite")
        )
        facts, saved = space.step("facts", key, _Script, check)
        board = facts.storyboard
        self._done(saved, f"checked by {', '.join(facts.checkers) or 'code'}, {facts.rewrites} corrections")

        speech = self._speak(space, board)

        self._title(6, "Building the scenes")
        animator = Animator(
            self.llm, paper, renderer, allow_custom=options.sandbox == "docker", say=self._detail
        )
        versions = [
            prompts.version("custom_scene"),
            prompts.version("fix_scene"),
            prompts.version("factcheck"),
        ]
        base = fingerprint(paper, speech, versions, options.sandbox)
        outcomes = []
        for scene in board.scenes:
            self._still_wanted()
            made, _ = space.step(
                f"scene-{scene.id}",
                fingerprint(base, scene),
                _Picture,
                lambda s=scene: _picture(animator.make(s, speech.beats)),
            )
            outcomes.append(_outcome(made))
        before = {s.id: s for s in board.scenes}
        key = fingerprint(base, facts.writers, board, [_picture(o) for o in outcomes])

        def recheck() -> _Pictures:
            animator.recheck_screens(before, outcomes, facts.writers)
            return _Pictures(scenes=[_picture(o) for o in outcomes])

        pictures, saved = space.step("scenes", key, _Pictures, recheck)
        self._done(saved, _scene_summary(pictures))

        if options.review:
            pictures = self._review(space, board, paper, speech, pictures, animator, facts.writers)
        else:
            self._title(7, "Looking at a draft: skipped")

        final = replace_scene(board, *(p.scene for p in pictures.scenes))
        space.save("storyboard.json", final)
        space.save("paper.json", paper)
        self._still_wanted()
        self._title(9, f"Rendering the video ({options.quality})")
        result = self._render(space, final, speech, paper, options.quality)
        result = _true_reports(result, pictures)
        writers = sorted(set(facts.writers).union(*(p.writers for p in pictures.scenes)))
        version = prompts.set_version() + (";abstract-only" if source == "abstract" else "")
        package = VideoPackage(
            paper_id=paper.id,
            source=source,
            storyboard=final,
            result=result,
            model=", ".join(writers),
            prompt_version=version,
            model_calls=(self.llm.calls - calls_before).total(),
        )
        made = self._save(space, package)
        self._cost(calls_before)
        return made

    def _speak(self, space: Workspace, board: Storyboard) -> _Speech:
        self._still_wanted()
        self._title(5, "Recording the voice")
        lines = [(b.id, b.say) for b in board.beats()]
        speech, saved = space.step(
            "voice",
            fingerprint(lines, self.options.voice),
            _Speech,
            lambda: _Speech(beats=self.renderer.speak(board, space.folder, self.options.voice)),
            still_good=lambda s: all(Path(b.wav).is_file() for b in s.beats),
        )
        self._done(saved, f"{sum(b.duration for b in speech.beats):.0f} seconds of speech")
        return speech

    def _review(
        self,
        space: Workspace,
        board: Storyboard,
        paper: PaperText,
        speech: _Speech,
        pictures: _Pictures,
        animator: Animator,
        writers: list[str],
    ) -> _Pictures:
        """Optional by design: any limit or model failure here is noted and the video goes on."""
        self._still_wanted()
        self._title(7, "Making a quick draft")
        drawn = replace_scene(board, *(p.scene for p in pictures.scenes))
        draft = self._render(space, drawn, speech, paper, "draft")
        self._title(8, "Looking at the pictures")

        def look() -> _Pictures:
            faults = look_at_frames(self.llm, self.renderer, drawn, draft)
            outcomes = [_outcome(p) for p in pictures.scenes]
            before = {o.scene.id: o.scene for o in outcomes}
            for o in outcomes:
                if o.scene.id in faults and not o.used_fallback:
                    self._detail(f"scene {o.scene.id}: {faults[o.scene.id]}")
                    animator.settle(o, speech.beats, complaint=[f"seen in the picture: {faults[o.scene.id]}"])
            animator.recheck_screens(before, outcomes, writers)
            return _Pictures(scenes=[_picture(o) for o in outcomes])

        key = fingerprint(pictures, speech, writers, prompts.version("review"), prompts.version("fix_scene"))
        try:
            reviewed, saved = space.step("review", key, _Pictures, look)
        except (QuotaExhausted, ModelError, ConfigError) as error:
            self.say(f"   skipped, the video goes on without it: {error}")
            return pictures
        self._done(saved, _scene_summary(reviewed))
        return reviewed

    def _render(
        self, space: Workspace, board: Storyboard, speech: _Speech, paper: PaperText | None, quality: str
    ) -> RenderResult:
        sandbox = self.options.sandbox

        def files_exist(r: RenderResult) -> bool:
            return all(Path(f).is_file() for f in (r.video, r.thumbnail, r.captions))

        result, saved = space.step(
            f"render-{quality}",
            fingerprint(board, speech, quality, paper),
            RenderResult,
            lambda: self.renderer.render(board, speech.beats, space.path(quality), paper, quality, sandbox),
            still_good=files_exist,
        )
        self._done(saved, f"{result.duration:.0f} seconds of video")
        return result

    def _guard_custom(self, board: Storyboard) -> None:
        if self.options.sandbox == "none" and any(s.template == "Custom" for s in board.scenes):
            raise ConfigError("This storyboard has scenes written as code. They only run inside Docker.")

    def _save(self, space: Workspace, package: VideoPackage) -> Made:
        path = space.save("video.json", package)
        self.say(f"Done: {package.result.video}")
        self.say(f"Everything for publishing is in {path.parent}")
        return Made(package, path.parent)

    # --- talking to the person ---

    def _title(self, number: int, text: str) -> None:
        self.say(f"[{number}/9] {text}")

    def _detail(self, text: str) -> None:
        self.say(f"   {text}")

    def _done(self, saved: bool, text: str) -> None:
        self.say(f"   {'already done: ' if saved else ''}{text}")

    def _cost(self, before: Counter[tuple[str, str]]) -> None:
        parts: Counter[str] = Counter()
        for (_, model), n in (self.llm.calls - before).items():
            parts[model] += n
        detail = f" ({', '.join(f'{m} {n}' for m, n in sorted(parts.items()))})" if parts else ""
        self.say(
            f"Cost: {parts.total()} model calls{detail}, 0 dollars, {self.llm.cache_hits} answers reused."
        )


def _picture(o: SceneOutcome) -> _Picture:
    return _Picture(
        scene=o.scene,
        attempts=o.attempts,
        used_fallback=o.used_fallback,
        writers=sorted(o.writers),
        problems=o.problems,
    )


def _outcome(p: _Picture) -> SceneOutcome:
    return SceneOutcome(p.scene, p.attempts, p.used_fallback, set(p.writers), list(p.problems))


def _scene_summary(pictures: _Pictures) -> str:
    plain = sum(p.used_fallback for p in pictures.scenes)
    fixes = sum(p.attempts - 1 for p in pictures.scenes)
    return f"{len(pictures.scenes)} scenes ready, {fixes} fixes, {plain} plain scenes"


def _true_reports(result: RenderResult, pictures: _Pictures) -> RenderResult:
    """The renderer cannot know how many tries a scene took before it got there."""
    made = {p.scene.id: p for p in pictures.scenes}
    reports = [
        SceneReport(
            id=r.id,
            template=r.template,
            attempts=max(r.attempts, made[r.id].attempts) if r.id in made else r.attempts,
            used_fallback=r.used_fallback or (r.id in made and made[r.id].used_fallback),
        )
        for r in result.scenes
    ]
    return result.model_copy(update={"scenes": reports})
