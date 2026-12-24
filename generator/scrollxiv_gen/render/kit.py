"""Building blocks for every scene: text that fits, cards, signals, and beats that match the voice."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache

import numpy as np
from manim import (
    ORIGIN,
    RIGHT,
    UP,
    Animation,
    AnimationGroup,
    CubicBezier,
    DashedLine,
    Dot,
    FadeIn,
    FadeOut,
    LaggedStart,
    MathTex,
    Mobject,
    MoveAlongPath,
    MoveToTarget,
    RoundedRectangle,
    Scene,
    Text,
    Transform,
    Triangle,
    VGroup,
    VMobject,
    config,
    interpolate_color,
    rate_functions,
    smooth,
    tempconfig,
    there_and_back,
)

from .theme import (
    BG,
    BIG,
    BODY,
    BODY_ZONE,
    EDGE,
    FONT,
    PANEL,
    PANEL_HI,
    QUIET,
    ROLES,
    SMALL,
    TEXT,
    TINY,
    TITLE,
    TITLE_ZONE,
    Box,
)

# What a Custom scene gets from `from kit import *`. manim's own names come from `from manim import *`.
__all__ = [
    "BG",
    "BIG",
    "BODY",
    "BODY_ZONE",
    "EDGE",
    "PANEL",
    "PANEL_HI",
    "QUIET",
    "ROLES",
    "SMALL",
    "TEXT",
    "TINY",
    "TITLE",
    "TITLE_ZONE",
    "Box",
    "Counter",
    "KitError",
    "Label",
    "PaperScene",
    "Paragraph",
    "arrow",
    "card",
    "chip",
    "color_of",
    "dim",
    "formula",
    "glow",
    "ignore_layout",
    "link",
    "pop",
    "rise",
    "send",
]

ease_out = rate_functions.ease_out_cubic


class KitError(ValueError):
    """The scene was asked to do something that cannot look right."""


def color_of(role: str) -> str:
    return ROLES.get(role, role)


def ignore_layout(mob: Mobject) -> Mobject:
    """Tell the layout check that this is decoration and may overlap other things."""
    mob.layout = "ignore"
    return mob


# --- text ---------------------------------------------------------------------------------------

_glyphs: dict[tuple[str, str], tuple[VGroup, float, float]] = {}
_RTL = re.compile(r"[\u0590-\u08ff\ufb1d-\ufefc]")


def _printable(text: str) -> str:
    """Drop characters that cannot be drawn as outlines, such as colour emoji."""
    out = "".join(
        c
        for c in unicodedata.normalize("NFC", text)
        if not (0x1F000 <= ord(c) <= 0x1FAFF or 0xFE00 <= ord(c) <= 0xFE0F or 0xE000 <= ord(c) <= 0xF8FF)
        and unicodedata.category(c) not in ("Cc", "Cf", "Cn", "Cs")
    )
    return out if out.strip() else "•"


def _wide_page(method):
    """Pango wraps text at the page width, and manim uses the video width in pixels for that. A small
    draft would then break lines that the final video keeps, so always lay out on a very wide page."""

    def text2svg(self, color):
        with tempconfig({"pixel_width": 40_000, "pixel_height": 8_000}):
            return method(self, color)

    return text2svg


Text._text2svg = _wide_page(Text._text2svg)


@cache
def _capitals(weight: str) -> tuple[float, float, float]:
    """For this weight: scale to 1 em = 1 unit, room between two capitals, and the width of a space."""
    pair = Text("HH", font=FONT, weight=weight, font_size=96)
    spaced = Text("H H", font=FONT, weight=weight, font_size=96)
    scale = 0.727 / pair.height  # Inter capitals are 0.727 em high
    room = (pair[1].get_left()[0] - pair[0].get_right()[0]) * scale
    space = (spaced[1].get_left()[0] - spaced[0].get_right()[0]) * scale - room
    return scale, room, space


def _raw(text: str, weight: str) -> tuple[VGroup, float, float]:
    """Glyphs at 1 em = 1 unit, how far the middle of a capital is above the centre, and the width.

    The word is set between two capitals, which give its true height on the line and the room it
    takes including the thin gaps at both sides. Those gaps are kept in the width.
    """
    key = (text, weight)
    if key not in _glyphs:
        scale, room, space = _capitals(weight)
        mob = VGroup()
        if _RTL.search(text):
            mob.add(*Text(text, font=FONT, weight=weight, font_size=96).scale(scale).submobjects)
            offset, width = 0.0, mob.width + room
            mob.shift(RIGHT * (room / 2 - mob.get_left()[0]))
        else:
            x = 0.0
            for word in text.split(" "):
                if word:
                    laid = Text(f"H{word}H", font=FONT, weight=weight, font_size=96).scale(scale)
                    first, last = laid.submobjects[0], laid.submobjects[-1]
                    left = first.get_right()[0] + room / 2
                    move = [x - left, -first.get_center()[1], 0]
                    glyphs = [g for g in laid.submobjects[1:-1] if g.has_points()]
                    mob.add(*[g.shift(move) for g in glyphs])
                    x += last.get_left()[0] - room / 2 - left
                x += space
            width = max(x - space, 0.0)
            offset = -mob.get_center()[1] if mob.submobjects else 0.0
        _glyphs[key] = (mob, offset, width)
    return _glyphs[key]


class Label(VGroup):
    """One line of text. `place` lines it up by capital height, so neighbours share a baseline."""

    layout = "text"

    def __init__(
        self,
        text: str,
        size: float = BODY,
        color: str = TEXT,
        weight: str = "NORMAL",
        max_width: float | None = None,
    ):
        super().__init__()
        self.text = _printable(str(text))
        mob, offset, width = _raw(self.text, weight)
        if max_width and width * size > max_width:
            size = max_width / width
        self.size, self.weight = size, weight
        self.add(*[g.copy() for g in mob.submobjects])
        # Text always sits above shapes: manim moves whatever it animates to the front.
        self.set_fill(color, 1).set_stroke(width=0).set_z_index(1)
        self.scale(size, about_point=ORIGIN)
        self.side = self.get_left()[0] if len(self) else 0.0  # the thin gap before the first letter
        self._offset, self._height0 = offset * size, max(self.height, 1e-6)

    def place(self, x: float, y: float, align: str = "center") -> Label:
        """Put the capital-letter middle at height y, with x as the left, centre or right."""
        k = self.height / self._height0
        self.move_to([0, y - self._offset * k, 0])
        if align == "left":
            self.shift(RIGHT * (x - self.get_left()[0]))
        elif align == "right":
            self.shift(RIGHT * (x - self.get_right()[0]))
        else:
            self.shift(RIGHT * (x - self.get_center()[0]))
        return self


def _is_cjk(text: str) -> bool:
    return any(unicodedata.east_asian_width(c) in "WF" for c in text)


def _norm(text: str) -> str:
    return re.sub(r"[^\w%]+", "", text.lower())


class Paragraph(VGroup):
    """Wrapped text that shrinks until it fits. Its `words` can be animated one by one."""

    def __init__(
        self,
        text: str,
        size: float = BODY,
        width: float = 6.2,
        max_height: float | None = None,
        color: str = TEXT,
        weight: str = "NORMAL",
        align: str = "left",
        emphasis: Iterable[str] = (),
        emphasis_color: str = ROLES["main"],
        leading: float = 1.28,
        min_size: float = 0.2,
        max_lines: int | None = None,
    ):
        super().__init__()
        words = []
        for word in _printable(text).split():
            words += list(word) if _is_cjk(word) else [word]
        tight = _is_cjk(text)
        widths = [_raw(w, weight)[2] for w in words]
        gap = 0.0 if tight else _capitals(weight)[2]
        size = min(size, width / max(widths)) if max(widths) else size

        def wrap(limit: float) -> list[list[int]]:
            lines: list[list[int]] = [[]]
            x = 0.0
            for i, w in enumerate(widths):
                if lines[-1] and (x + w) * size > limit + 1e-6:
                    lines.append([])
                    x = 0.0
                lines[-1].append(i)
                x += w + gap
            return lines

        while True:
            lines = wrap(width)
            height = (len(lines) - 1) * leading * size + size
            if (max_height is None or height <= max_height) and (
                max_lines is None or len(lines) <= max_lines
            ):
                break
            size *= 0.96
            if size < min_size * 0.999:
                raise KitError(f"text is too long for its place: '{text[:60]}'")
        if 1 < len(lines) <= 5:  # even out the lines, so no short word is left alone
            low, high = max(widths) * size, width
            for _ in range(12):
                middle = (low + high) / 2
                low, high = (low, middle) if len(wrap(middle)) <= len(lines) else (middle, high)
            lines = wrap(high)
        self.size, self.line_count = size, len(lines)
        colored = _find_phrases(words, emphasis)
        self.words: list[Label] = []
        self.lines: list[VGroup] = []
        for row, line in enumerate(lines):
            total = sum(widths[i] for i in line) + gap * (len(line) - 1)
            x = {"left": 0.0, "center": -total / 2, "right": -total}[align] * size
            group = VGroup()
            # Hebrew and Arabic run from right to left.
            for i in reversed(line) if _RTL.search(text) else line:
                label = Label(words[i], size, emphasis_color if i in colored else color, weight)
                label.place(x + (label.side if x or align != "left" else 0), -row * leading * size, "left")
                x += (widths[i] + gap) * size
                self.words.append(label)
                group.add(label)
            self.lines.append(group)
            self.add(group)
        # Room the text takes, measured from the first capital to the last baseline.
        self.block_height = (len(lines) - 1) * leading * size + 0.727 * size

    def place(self, x: float, top: float) -> Paragraph:
        """Top of the first line's capitals at `top`; x is the left, centre or right edge it was built for."""
        self.shift([x, top - 0.727 * self.size / 2, 0])
        return self


def _find_phrases(words: Sequence[str], phrases: Iterable[str]) -> set[int]:
    clean = [_norm(w) for w in words]
    found: set[int] = set()
    for phrase in phrases:
        parts = [_norm(w) for w in phrase.split() if _norm(w)]
        for i in range(len(clean) - len(parts) + 1):
            if parts and clean[i : i + len(parts)] == parts:
                found.update(range(i, i + len(parts)))
    return found


def formula(
    tex: str, width: float = 6.0, height: float = 1.6, color: str = TEXT, size: float = 1.0
) -> MathTex:
    """LaTeX that fits its place. `size` 1 is comfortable for one line."""
    try:
        mob = MathTex(tex, color=color, font_size=72 * size)
    except Exception as error:
        raise KitError(f"LaTeX could not read '{tex[:80]}'") from error
    if not mob.family_members_with_points():
        raise KitError(f"LaTeX drew nothing for '{tex[:80]}'")
    mob.shrunk = min(1.0, width / mob.width, height / mob.height)
    mob.scale(mob.shrunk)
    if mob.height < 0.12:
        raise KitError(f"formula is too long to read: '{tex[:60]}'")
    mob.layout = "text"
    return mob.set_z_index(1)


# --- shapes -------------------------------------------------------------------------------------


def card(
    width: float,
    height: float,
    color: str = EDGE,
    fill: str = PANEL,
    fill_opacity: float = 1.0,
    stroke: float = 2.5,
    radius: float = 0.16,
) -> RoundedRectangle:
    mob = RoundedRectangle(width=width, height=height, corner_radius=min(radius, width / 2.01, height / 2.01))
    return mob.set_fill(fill, fill_opacity).set_stroke(color_of(color), stroke)


def tint(color: str, amount: float = 0.2) -> str:
    """The colour mixed into the panel: solid, so nothing behind it shows through."""
    return interpolate_color(_mc(PANEL), _mc(color_of(color)), amount)


def _mc(value):
    from manim import ManimColor

    return ManimColor(value)


class Chip(VGroup):
    """A word in a rounded box."""

    def __init__(self, text: str, width: float, height: float, role: str, size: float, strong: bool):
        super().__init__()
        self.role = role
        self.box = card(
            width, height, color_of(role), tint(role, 0.42 if strong else 0.16), stroke=3 if strong else 2
        )
        self.label = Label(text, size, TEXT, "MEDIUM", max_width=width - 0.22).place(0, 0)
        self.add(self.box, self.label)

    def look(self, role: str, strong: bool = True):
        """Animation: change the meaning colour of this chip."""
        self.role = role
        return self.box.animate.set_stroke(color_of(role), 3 if strong else 2).set_fill(
            tint(role, 0.42 if strong else 0.16), 1
        )


def chip(
    text: str,
    role: str = "main",
    width: float | None = None,
    height: float = 0.66,
    size: float = BODY,
    strong: bool = False,
    max_width: float = 6.0,
) -> Chip:
    if width is None:
        width = min(max_width, _raw(_printable(text), "MEDIUM")[2] * size + 0.44)
    return Chip(text, width, height, role, size, strong)


def token_rows(
    tokens: Sequence[str],
    box_width: float,
    role: str = "main",
    size: float = BODY,
    height: float = 0.66,
    gap: float = 0.14,
) -> VGroup:
    """Words as chips, wrapped into rows like normal text, starting at (0, 0) top left."""
    out = VGroup()
    x = y = 0.0
    for token in tokens:
        c = chip(token, role, size=size, height=height, max_width=box_width)
        if x and x + c.width > box_width + 1e-6:
            x, y = 0.0, y - height - gap
        c.move_to([x + c.box.width / 2, y - height / 2, 0])
        x += c.box.width + gap
        out.add(c)
    return out


def link(
    start, end, color: str = QUIET, width: float = 3, opacity: float = 1.0, bend: float = 0.5, axis: str = ""
) -> CubicBezier:
    """A soft curve that leaves and arrives along one axis: "x", "y", or the longer way by default."""
    a, b = np.array(start, float), np.array(end, float)
    d = b - a
    sideways = axis == "x" or (axis != "y" and abs(d[0]) >= abs(d[1]) * 0.6)
    pull = np.array([d[0], 0, 0]) if sideways else np.array([0, d[1], 0])
    mob = CubicBezier(a, a + pull * bend, b - pull * bend, b)
    mob.layout = "line"
    return mob.set_stroke(color_of(color), width, opacity).set_fill(opacity=0)


def arrow(start, end, color: str = QUIET, width: float = 3.5, bend: float = 0.5, tip: float = 0.17) -> VGroup:
    """A curved arrow. `.path` is the line, for sending signals along it."""
    path = link(start, end, color, width, bend=bend)
    direction = path.point_from_proportion(1) - path.point_from_proportion(0.96)
    angle = math.atan2(direction[1], direction[0])
    head = Triangle().set_fill(color_of(color), 1).set_stroke(width=0)
    head.set(height=tip).rotate(angle - math.pi / 2).move_to(end)
    head.shift(-direction / max(np.linalg.norm(direction), 1e-6) * tip * 0.4)
    head.layout = "line"
    group = VGroup(path, head)
    group.path, group.head = path, head
    return group


def dashed(start, end, color: str = QUIET, width: float = 2, opacity: float = 0.7) -> DashedLine:
    return DashedLine(start, end, dash_length=0.1, dashed_ratio=0.55).set_stroke(
        color_of(color), width, opacity
    )


def glow(color: str = "main", radius: float = 0.09) -> VGroup:
    """A small light used as a moving signal."""
    c = color_of(color)
    dots = VGroup(
        Dot(radius=radius * 2.6, color=c, fill_opacity=0.12),
        Dot(radius=radius * 1.7, color=c, fill_opacity=0.25),
        Dot(radius=radius, color=interpolate_color(_mc(c), _mc("#ffffff"), 0.45), fill_opacity=1),
    )
    return ignore_layout(dots)


@cache
def _digit_width(weight: str) -> float:
    return max(_raw(d, weight)[2] for d in "0123456789")


def _middle(mob: Mobject) -> float:
    return float(mob.get_center()[0])


class Counter(VGroup):
    """A number that can change every frame without new text being laid out."""

    layout = "text"

    def __init__(
        self,
        value: float,
        decimals: int = 0,
        size: float = BODY,
        color: str = TEXT,
        weight: str = "BOLD",
        prefix: str = "",
        suffix: str = "",
        anchor=(0.0, 0.0),
        align: str = "left",
        max_width: float | None = None,
    ):
        super().__init__()
        self.decimals, self.color_, self.weight = decimals, color_of(color), weight
        self.prefix, self.suffix = prefix, suffix
        self.anchor, self.align = anchor, align
        self.size = size
        if max_width:
            natural = self._width(self.format(value))
            self.size = min(size, max_width / max(natural, 1e-6))
        self.show(value)

    def format(self, value: float) -> str:
        return f"{self.prefix}{value:,.{self.decimals}f}{self.suffix}"

    def _advance(self, char: str) -> float:
        if char == " ":
            return 0.27
        # All digits take the same room, so the number does not wobble while it counts.
        return _digit_width(self.weight) if char.isdigit() else _raw(char, self.weight)[2]

    def _width(self, text: str) -> float:
        return sum(self._advance(c) for c in text)

    def show(self, value: float) -> Counter:
        self.value = value
        text = self.format(value)
        opacity = self.submobjects[0].get_fill_opacity() if self.submobjects else 1
        total = self._width(text) * self.size
        x = self.anchor[0] - {"left": 0, "center": total / 2, "right": total}[self.align]
        used = 0
        for char in text:
            advance = self._advance(char) * self.size
            source = _raw(char, self.weight)[0] if char != " " else VGroup()
            for g in source.submobjects:
                # Reuse the same shapes: manim draws leftovers if a moving group gets new members.
                if used == len(self.submobjects):
                    self.add(VMobject())
                mob = self.submobjects[used]
                mob.set_points(g.points * self.size)
                middle = _middle(source)
                mob.shift([x + advance / 2 - middle * self.size, self.anchor[1], 0])
                used += 1
            x += advance
        for mob in self.submobjects[used:]:
            mob.clear_points()
        self.set_fill(self.color_, opacity).set_stroke(width=0).set_z_index(1)
        return self

    def count_to(self, value: float, start: float | None = None):
        """Animation from `start` (or the current value) to `value`."""
        from manim import UpdateFromAlphaFunc

        begin = self.value if start is None else start

        def update(mob, alpha):
            mob.show(value if alpha >= 1 else begin + (value - begin) * alpha)

        return UpdateFromAlphaFunc(self, update, rate_func=ease_out)


def format_number(value: float, decimals: int | None = None) -> str:
    """Short and exact enough for a label: 1,234 or 0.05 or 1.2 million."""
    size = abs(value)
    if decimals is None:
        if size >= 1e15 or (0 < size < 1e-4):
            return f"{value:.1e}"
        for limit, name in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
            if size >= limit:
                return f"{value / limit:,.1f}".removesuffix(".0") + f" {name}"
        return f"{value:,.4g}" if size < 1000 else f"{value:,.0f}"
    return f"{value:,.{decimals}f}"


# --- animations ---------------------------------------------------------------------------------


def rise(*mobs: Mobject, lag: float = 0.12, shift: float = 0.18):
    """Things appear one after another, moving up a little."""
    items = [m for m in mobs if m.family_members_with_points()]
    if not items:
        return Animation(VMobject())
    return LaggedStart(*[FadeIn(m, shift=UP * shift, rate_func=ease_out) for m in items], lag_ratio=lag)


def pop(*mobs: Mobject, lag: float = 0.15):
    items = [m for m in mobs if m.family_members_with_points()]
    if not items:
        return Animation(VMobject())
    return LaggedStart(*[FadeIn(m, scale=0.7, rate_func=ease_out) for m in items], lag_ratio=lag)


def dim(mob: Mobject, amount: float = 0.35):
    """Animation: fade to a share of the full strength. dim(mob, 1) brings it back."""
    for m in mob.get_family():
        if isinstance(m, VMobject) and not hasattr(m, "full"):
            m.full = (m.get_fill_opacity(), m.get_stroke_opacity())
    mob.generate_target()
    for m, t in zip(mob.get_family(), mob.target.get_family(), strict=True):
        if isinstance(m, VMobject):
            fill, stroke = m.full
            # Solid boxes stay solid, otherwise lines behind them shine through.
            if getattr(m, "keep_solid", False):
                t.set_stroke(opacity=stroke * amount, family=False)
            else:
                t.set_fill(opacity=fill * amount, family=False)
                t.set_stroke(opacity=stroke * amount, family=False)
    return MoveToTarget(mob)


def breathe(mob: Mobject, amount: float = 1.05):
    """A small swell and back, to hold attention while the voice goes on."""
    big = mob.copy().scale(amount)
    return Transform(mob, big, rate_func=there_and_back)


def send(
    paths: Sequence[VMobject], color: str | Sequence[str] = "main", radius: float = 0.09, lag: float = 0.0
):
    """Lights run along the lines and disappear at the end."""
    colors = [color] * len(paths) if isinstance(color, str) else list(color)
    runs = []
    for path, c in zip(paths, colors, strict=True):
        dot = glow(c, radius)
        dot.move_to(path.point_from_proportion(0))
        runs.append(MoveAlongPath(dot, path, rate_func=smooth, remover=True, introducer=True))
    return AnimationGroup(*runs, lag_ratio=lag)


# --- beats --------------------------------------------------------------------------------------


@dataclass
class BeatTiming:
    id: str
    duration: float
    words: list[tuple[str, float, float]] = field(default_factory=list)


@dataclass
class Cue:
    """One movement. `say` ties it to the moment a word is spoken."""

    make: Callable[[], object]  # returns an animation or a list of them
    time: float = 0.8
    say: str | None = None


class BeatClock:
    def __init__(self, scene: PaperScene, timing: BeatTiming, end_frame: int):
        self.scene, self.timing, self.end_frame = scene, timing, end_frame
        self.start_frame = scene.frame

    @property
    def duration(self) -> float:
        return (self.end_frame - self.start_frame) / config.frame_rate

    @property
    def remaining(self) -> float:
        return max(0.0, (self.end_frame - self.scene.frame) / config.frame_rate)

    def when(self, phrase: str, after: float = 0.0) -> float | None:
        """Seconds into the beat at which a word is spoken, or None."""
        parts = [_norm(p) for p in phrase.split() if _norm(p)]
        words = [(_norm(w), s) for w, s, _ in self.timing.words]
        if not parts:
            return None
        for i in range(len(words) - len(parts) + 1):
            if words[i][1] >= after and all(
                words[i + j][0].startswith(p[: max(4, len(p) - 2)]) for j, p in enumerate(parts)
            ):
                return words[i][1]
        return None

    def wait_for(self, phrase: str, lead: float = 0.2) -> None:
        """Hold still until just before a word is spoken."""
        at = self.when(phrase)
        if at is not None:
            now = (self.scene.frame - self.start_frame) / config.frame_rate
            self.scene.hold(at - lead - now)


class PaperScene(Scene):
    """Base of every scene. Use `with self.beat("s1.b1"):` once per sentence, in order."""

    timings: Sequence[BeatTiming] = ()
    end_frames: Sequence[int] = ()  # where each beat ends, counted from the start of the scene
    fade_out = True

    def setup(self) -> None:
        self.camera.background_color = BG
        self.current_beat: str | None = None
        self.problems: list[tuple[str | None, str, str]] = []  # beat, kind, message
        self.beats_done = 0
        self._bar_free()

    def _bar_free(self) -> None:
        self.title_mob: VGroup | None = None
        self.body = BODY_ZONE

    # time

    @property
    def frame(self) -> int:
        return round(self.renderer.time * config.frame_rate)

    def play(self, *args, run_time: float | None = None, **kwargs) -> None:
        if run_time is not None:
            # Half a frame less, so manim draws exactly this many frames.
            frames = max(1, round(run_time * config.frame_rate))
            kwargs["run_time"] = (frames - 0.5) / config.frame_rate
        super().play(*args, **kwargs)
        self.after_play()

    def after_play(self) -> None:
        """The layout check hooks in here."""

    def hold(self, seconds: float) -> None:
        frames = round(seconds * config.frame_rate)
        if frames > 0:
            self.wait((frames + 0.1) / config.frame_rate, frozen_frame=True)

    @contextmanager
    def beat(self, beat_id: str):
        index = self.beats_done
        if index >= len(self.timings) or self.timings[index].id != beat_id:
            expected = self.timings[index].id if index < len(self.timings) else "no more beats"
            raise KitError(f"beat '{beat_id}' is out of order; expected {expected}")
        self.current_beat = beat_id
        clock = BeatClock(self, self.timings[index], self.end_frames[index])
        yield clock
        over = (self.frame - clock.end_frame) / config.frame_rate
        if over > 0.12:
            self.problems.append(
                (beat_id, "too_long", f"the animation runs {over:.1f} s past the end of the sentence")
            )
        last = index == len(self.timings) - 1
        if last and self.fade_out and self.mobjects:
            fade = min(0.35, clock.remaining)
            self.hold(clock.remaining - fade)
            if fade > 0.1:
                self.before_fade()
                super().play(
                    *[FadeOut(m) for m in self.mobjects],
                    run_time=(max(1, clock.end_frame - self.frame) - 0.5) / config.frame_rate,
                )
        self.hold(clock.remaining)
        self.beats_done += 1

    def before_fade(self) -> None:
        """The layout check hooks in here."""

    def run_cues(
        self, clock: BeatClock, cues: Sequence[Cue], idle: Callable[[], object] | None = None
    ) -> None:
        """Spread cues over the sentence: on their word if they have one, evenly if not."""
        keep = 0.45 if clock.end_frame == self.end_frames[-1] and self.fade_out else 0.1
        room = max(0.3, clock.remaining - keep)
        natural = sum(c.time for c in cues) or 1.0
        # Never more than 85% motion, so there is time to read; never a frantic rush either.
        k = min(1.45, 0.85 * room / natural)
        times = [c.time * k for c in cues]
        spare = room - sum(times)
        begin = self.frame
        even = 0.0
        for i, (cue, t) in enumerate(zip(cues, times, strict=True)):
            now = (self.frame - begin) / config.frame_rate
            left = sum(times[i:])
            anchor = clock.when(cue.say, after=max(0.0, now - 0.3)) if cue.say else None
            start = anchor - 0.2 if anchor is not None else even + spare * 0.75 * i / len(cues)
            self._wait_alive(min(start, room - left) - now, idle)
            now = (self.frame - begin) / config.frame_rate
            if left > 0:  # rounding to whole frames may have eaten a little time
                t *= min(1.0, max(0.1, (room - now) / left))
            anims = cue.make()
            anims = [a for a in (anims if isinstance(anims, (list, tuple)) else [anims]) if a is not None]
            if anims:
                self.play(*anims, run_time=t)
            else:
                self.hold(t)
            even += times[i]
        self._wait_alive(room - (self.frame - begin) / config.frame_rate, idle)

    def _wait_alive(self, seconds: float, idle: Callable[[], object] | None) -> None:
        """Waits longer than a moment get a small movement, so the picture never looks frozen."""
        if seconds > 1.3 and idle is not None:
            anim = idle()
            if anim is not None:
                self.hold(0.35)
                self.play(anim, run_time=min(1.1, seconds - 0.4))
                seconds -= 0.35 + min(1.1, seconds - 0.4)
                if seconds > 1.6:
                    return self._wait_alive(seconds, idle)
        self.hold(seconds)
        return None

    # layout

    def make_title(self, text: str, emphasis: Iterable[str] = (), role: str = "main") -> Paragraph:
        """The scene title, left aligned at the top. Also sets `self.body` to the room below it."""
        z = TITLE_ZONE
        style = {
            "width": z.width,
            "weight": "BOLD",
            "leading": 1.2,
            "emphasis": emphasis,
            "emphasis_color": color_of(role),
        }
        try:
            title = Paragraph(text, TITLE, max_lines=2, min_size=0.5, **style)
        except KitError:  # long: three smaller lines read better than two tiny ones
            title = Paragraph(text, 0.54, max_lines=3, min_size=0.3, **style)
        title.place(z.left, z.top)
        self.title_mob = title
        bottom = z.top - title.block_height
        self.body = Box(BODY_ZONE.left, BODY_ZONE.right, BODY_ZONE.bottom, bottom - 0.62)
        return title
