"""How a template turns its params and the spoken sentences into movement.

`build` lays everything out and returns steps. Each step is a list of cues. Steps are shared out over
the sentences: extra steps are grouped, and extra sentences get a highlight.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, ClassVar

from manim import AnimationGroup, Mobject

from .. import kit
from ..kit import Cue, Label, PaperScene, breathe, rise
from ..params import MODELS
from ..theme import QUIET, TINY


def share_steps(steps: Sequence[Sequence[Cue]], durations: Sequence[float]) -> list[list[Cue]]:
    """Group steps into beats, matching how long the sentences are."""
    n, m = len(steps), len(durations)
    if n <= m:
        return [list(s) for s in steps] + [[] for _ in range(m - n)]
    cost = [max(0.2, sum(c.time for c in s)) for s in steps]
    out: list[list[Cue]] = []
    at, spent, said = 0, 0.0, 0.0
    for b in range(m):
        said += durations[b]
        target = said / sum(durations) * sum(cost)
        last = n - (m - 1 - b)  # leave one step for each later beat
        end = at + 1
        spent += cost[at]
        while end < last and (b == m - 1 or spent + cost[end] / 2 <= target):
            spent += cost[end]
            end += 1
        out.append([c for s in steps[at:end] for c in s])
        at = end
    return out


class TemplateScene(PaperScene):
    raw_params: ClassVar[dict[str, Any]] = {}

    def setup(self) -> None:
        super().setup()
        self.p = MODELS[type(self).__name__].model_validate(self.raw_params)
        # What to highlight when there are more sentences than steps: (words that call it, thing)
        self.highlights: list[tuple[str, Mobject]] = []
        self.focus: Mobject | None = None

    def build(self) -> list[list[Cue]]:
        raise NotImplementedError

    def construct(self) -> None:
        steps = self.build()
        plan = self._plan(steps)
        for i, (timing, cues) in enumerate(zip(self.timings, plan, strict=True)):
            with self.beat(timing.id) as clock:
                self.run_cues(clock, cues or self.extra(clock, i), self.idle)

    def _plan(self, steps: list[list[Cue]]) -> list[list[Cue]]:
        pace = self.p.pace
        if pace is None:
            return share_steps(steps, [t.duration for t in self.timings])
        if len(pace) != len(self.timings) or sum(pace) != len(steps):
            raise kit.KitError(
                f"pace needs {len(self.timings)} numbers, one per sentence, that add up to {len(steps)} steps"
            )
        out, at = [], 0
        for n in pace:
            out.append([c for s in steps[at : at + n] for c in s])
            at += n
        return out

    def on_screen(self, mob: Mobject) -> bool:
        there = {id(m) for m in self.get_mobject_family_members()}
        parts = mob.family_members_with_points()
        return bool(parts) and all(id(m) in there for m in parts)

    def idle(self):
        if self.focus is None or not self.on_screen(self.focus):
            return None
        return breathe(self.focus, 1.035)

    def extra(self, clock, k: int) -> list[Cue]:
        """More sentences than steps: point at the thing being talked about."""
        shown = [(w, m) for w, m in self.highlights if self.on_screen(m)]
        if not shown:
            return []
        spoken = [(clock.when(w), w, m) for w, m in shown if w]
        hits = sorted(((t, w, m) for t, w, m in spoken if t is not None), key=lambda h: h[0])
        if hits:
            return [Cue(lambda m=m: breathe(m, 1.08), 0.9, say=w) for _, w, m in hits[:4]]
        chosen = shown[k % len(shown)][1]
        return [Cue(lambda: breathe(chosen, 1.08), 1.0)]

    # shared pieces

    def titled(self, text: str, *more: Mobject, role: str = "main") -> Cue:
        """First cue of most scenes: the title and the first shapes arrive together."""
        title = self.title_mob or self.make_title(text, role=role)
        return Cue(lambda: AnimationGroup(rise(*title.words, lag=0.06), rise(*more, lag=0.05)), 0.8)

    def note(self, text: str = "Example numbers, to show the idea") -> Label:
        """Small print at the bottom of the body. Takes its room from the body."""
        label = Label(text, TINY, QUIET, max_width=self.body.width).place(
            self.body.left, self.body.bottom + 0.14, "left"
        )
        b = self.body
        self.body = kit.Box(b.left, b.right, b.bottom + 0.55, b.top)
        return label


Make = Callable[[], object]
