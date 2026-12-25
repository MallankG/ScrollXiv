"""Shared data formats. Every step of the generator reads and writes these."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Passage(Model):
    id: str  # "s3.p2" is section 3, paragraph 2; "abs.p1" is the abstract
    section: str
    text: str


class PaperText(Model):
    id: str
    version: int | None = None
    title: str
    authors: list[str]
    abstract: str
    license: str | None = None
    passages: list[Passage]

    def passage(self, passage_id: str) -> Passage | None:
        return next((p for p in self.passages if p.id == passage_id), None)


class Beat(Model):
    """One spoken sentence and what the screen does while it is said."""

    id: str = Field(pattern=r"^s\d+\.b\d+$")
    say: str = Field(min_length=1, max_length=400)
    show: str = ""
    sources: list[str] = Field(default_factory=list)


class Scene(Model):
    id: str = Field(pattern=r"^s\d+$")
    purpose: Literal["hook", "problem", "idea", "result", "limits"]
    template: str  # a name in the template registry, or "Custom"
    params: dict[str, Any] = Field(default_factory=dict)
    code: str | None = None  # only for template "Custom"
    beats: list[Beat] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Scene:
        if (self.template == "Custom") != (self.code is not None):
            raise ValueError("code is required for, and only allowed with, template Custom")
        for beat in self.beats:
            if not beat.id.startswith(self.id + "."):
                raise ValueError(f"beat {beat.id} does not belong to scene {self.id}")
        return self


class Storyboard(Model):
    paper_id: str
    title: str = Field(max_length=80)
    one_idea: str
    takeaway: str = Field(max_length=160)
    scenes: list[Scene] = Field(min_length=1, max_length=9)

    @model_validator(mode="after")
    def _unique(self) -> Storyboard:
        ids = [b.id for s in self.scenes for b in s.beats]
        if len(ids) != len(set(ids)) or len({s.id for s in self.scenes}) != len(self.scenes):
            raise ValueError("scene and beat ids must be unique")
        return self

    def beats(self) -> list[Beat]:
        return [b for s in self.scenes for b in s.beats]


class Word(Model):
    text: str
    start: float
    end: float


class SpokenBeat(Model):
    """Audio for one beat. Times inside `words` are relative to the beat start."""

    beat_id: str
    wav: str
    duration: float
    words: list[Word]


class LayoutIssue(Model):
    scene_id: str
    beat_id: str | None = None
    kind: Literal["error", "off_screen", "overlap", "too_long", "unsafe_zone"]
    message: str


class SceneReport(Model):
    id: str
    template: str
    attempts: int = 1
    used_fallback: bool = False


class TimelineEntry(Model):
    beat: str
    scene: str
    start: float
    end: float
    say: str
    sources: list[Passage] = Field(default_factory=list)


class RenderResult(Model):
    video: str
    thumbnail: str
    captions: str
    duration: float
    width: int
    height: int
    timeline: list[TimelineEntry]
    scenes: list[SceneReport]
