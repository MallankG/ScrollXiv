"""Looks at a scene after every movement and says what is wrong with the picture. Needs manim."""

from __future__ import annotations

from dataclasses import dataclass

from manim import Arc, Arrow, DashedLine, Dot, ImageMobject, Line, MathTex, Mobject, Text, VMobject

from .theme import BUTTONS_LEFT, FRAME_H, FRAME_W, SAFE_BOTTOM

SEEN = 0.12  # fainter than this counts as invisible
EDGE_SLACK = 0.05
_LINES = (Line, Arrow, DashedLine, Arc)


@dataclass
class Item:
    mob: Mobject
    kind: str  # text or shape
    box: tuple[float, float, float, float]  # left, bottom, right, top
    order: int
    solid: bool
    name: str

    @property
    def area(self) -> float:
        return max(self.box[2] - self.box[0], 1e-3) * max(self.box[3] - self.box[1], 1e-3)


def _fill(m: VMobject) -> float:
    return float(m.get_fill_opacity() or 0)


def _visible(m: Mobject) -> bool:
    if isinstance(m, ImageMobject):
        return True
    if not isinstance(m, VMobject) or not m.has_points():
        return False
    return _fill(m) > SEEN or (m.get_stroke_opacity() > SEEN and m.get_stroke_width() > 0.1)


def _box(parts: list[Mobject]) -> tuple[float, float, float, float]:
    return (
        min(m.get_left()[0] for m in parts),
        min(m.get_bottom()[1] for m in parts),
        max(m.get_right()[0] for m in parts),
        max(m.get_top()[1] for m in parts),
    )


def _is_line(m: Mobject) -> bool:
    if isinstance(m, _LINES) or getattr(m, "layout", "") == "line":
        return True
    # An open, unfilled path is a curve or a plotted graph.
    if isinstance(m, VMobject) and m.has_points() and _fill(m) <= SEEN:
        return not m.is_closed()
    return False


def collect(mobjects: list[Mobject]) -> list[Item]:
    items: list[Item] = []
    counter = 0

    def visit(m: Mobject, z: float) -> None:
        nonlocal counter
        layout = getattr(m, "layout", "")
        if layout in ("ignore", "line"):
            return
        z = max(z, getattr(m, "z_index", 0) or 0)
        if layout == "text" or isinstance(m, (Text, MathTex)):
            parts = [x for x in m.get_family() if _visible(x)]
            if parts:
                counter += 1
                name = getattr(m, "text", "") or getattr(m, "tex_string", "") or "number"
                items.append(Item(m, "text", _box(parts), (z, counter), True, f"'{str(name)[:24]}'"))
            return
        if _visible(m) and not _is_line(m):
            box = _box([m])
            small = max(box[2] - box[0], box[3] - box[1]) < 0.3
            if not (isinstance(m, Dot) and small):
                counter += 1
                solid = isinstance(m, ImageMobject) or _fill(m) > 0.5
                items.append(Item(m, "shape", box, (z, counter), solid, type(m).__name__))
        for child in m.submobjects:
            visit(child, z)

    for mob in mobjects:
        visit(mob, 0)
    return items


def _shared(a: Item, b: Item) -> tuple[float, float]:
    w = min(a.box[2], b.box[2]) - max(a.box[0], b.box[0])
    h = min(a.box[3], b.box[3]) - max(a.box[1], b.box[1])
    return max(0.0, w), max(0.0, h)


def _touch_words(a: Item, b: Item) -> bool:
    """Two texts: compare letter by letter when the boxes only graze each other."""
    w, h = _shared(a, b)
    if w < 0.03 or h < 0.03:
        return False
    return w * h > 0.06 * min(a.area, b.area)


def problems(mobjects: list[Mobject]) -> list[tuple[str, str]]:
    """(kind, message) for the picture as it is now."""
    items = collect(mobjects)
    out: list[tuple[str, str]] = []
    for it in items:
        left, bottom, right, top = it.box
        over = max(-FRAME_W / 2 - left, right - FRAME_W / 2, -FRAME_H / 2 - bottom, top - FRAME_H / 2)
        if over > EDGE_SLACK:
            out.append(("off_screen", f"{it.name} is {over:.1f} units outside the frame"))
            continue
        if bottom < SAFE_BOTTOM - EDGE_SLACK:
            out.append(("unsafe_zone", f"{it.name} reaches y={bottom:.1f}; stay above y={SAFE_BOTTOM:.2f}"))
        elif right > BUTTONS_LEFT + EDGE_SLACK and bottom < -EDGE_SLACK:
            out.append(
                (
                    "unsafe_zone",
                    f"{it.name} reaches x={right:.1f} below the middle; stay left of x={BUTTONS_LEFT:.1f}",
                )
            )
    for i, a in enumerate(items):
        for b in items[i + 1 :]:
            w, h = _shared(a, b)
            if w <= 0.02 or h <= 0.02:
                continue
            if a.kind == b.kind == "text":
                if _touch_words(a, b):
                    out.append(("overlap", f"{a.name} and {b.name} are on top of each other"))
                continue
            if a.kind == b.kind == "shape":
                # One inside the other is a design choice. Two solid shapes biting into each other is not.
                part = w * h / min(a.area, b.area)
                if a.solid and b.solid and 0.12 < part < 0.9:
                    out.append(("overlap", f"{a.name} and {b.name} partly cover each other"))
                continue
            text, shape = (a, b) if a.kind == "text" else (b, a)
            part = w * h / text.area
            if part > 0.6 and shape.solid and shape.order > text.order:
                out.append(("overlap", f"{text.name} is hidden behind a {shape.name}"))
            elif 0.1 < part < 0.9:
                out.append(("overlap", f"{text.name} sticks out of or runs into a {shape.name}"))
    return out
