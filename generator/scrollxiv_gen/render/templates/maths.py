"""Scenes about numbers and networks."""

from __future__ import annotations

import math
import random
from itertools import pairwise

from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    AnimationGroup,
    Create,
    Dot,
    FadeIn,
    FadeOut,
    GrowFromEdge,
    LaggedStart,
    Line,
    MoveAlongPath,
    Rectangle,
    ReplacementTransform,
    Square,
    TransformMatchingShapes,
    VGroup,
    VMobject,
    linear,
)

from ..kit import (
    Counter,
    Cue,
    Label,
    Paragraph,
    breathe,
    card,
    color_of,
    dashed,
    dim,
    format_number,
    formula,
    glow,
    ignore_layout,
    pop,
    rise,
    send,
    tint,
)
from ..theme import BIG, BODY, EDGE, PANEL, QUIET, SMALL, TEXT, TINY, Box
from .base import TemplateScene


class MatrixMultiply(TemplateScene):
    """The right matrix stands above the result, so each cell sits where its row and column cross."""

    def build(self):
        p = self.p
        title = self.make_title(p.title)
        note = self.note() if p.illustrative else None
        b = self.body
        n, m, k = len(p.left), len(p.left[0]), len(p.right[0])
        gap = 0.55
        names = 0.5
        sums = 1.0
        c = min((b.width - gap) / (m + k), (b.height - gap - names * 2 - sums) / (n + m), 1.15)
        width = c * (m + k) + gap
        x0 = b.left + (b.width - width) / 2
        used = c * (n + m) + gap + names * 2 + sums
        y0 = b.top - names - (b.height - used) * 0.35
        lx, rx = x0, x0 + c * m + gap
        ry, ly = y0, y0 - c * m - gap
        size = min(BODY + 0.08, c * 0.44)

        def fmt(v):
            return f"{v:.3g}" if abs(v) < 1e4 else f"{v:.0e}"

        def grid(values, x, y, role):
            cells = []
            for i, line in enumerate(values):
                cells.append([])
                for j, v in enumerate(line):
                    box = Square(c * 0.92).set_fill(tint(role, 0.16), 1).set_stroke(color_of(role), 1.5, 0.6)
                    box.move_to([x + c * (j + 0.5), y - c * (i + 0.5), 0])
                    cells[-1].append(
                        VGroup(
                            box,
                            Label(fmt(v), size, TEXT, "MEDIUM", max_width=c * 0.76).place(
                                *box.get_center()[:2]
                            ),
                        )
                    )
            return cells

        result = [[sum(p.left[i][t] * p.right[t][j] for t in range(m)) for j in range(k)] for i in range(n)]
        left = grid(p.left, lx, ly, "main")
        right = grid(p.right, rx, ry, "compare")
        out = grid(result, rx, ly, "result")
        slots = VGroup(
            *[
                Square(c * 0.92).set_fill(PANEL, 1).set_stroke(EDGE, 1.5).move_to(cell[0])
                for line in out
                for cell in line
            ]
        )
        lname = Label(p.left_label, SMALL, color_of("main"), "MEDIUM", max_width=max(c * m, 1.4)).place(
            lx + c * m / 2, ly + 0.3
        )
        rname = Label(p.right_label, SMALL, color_of("compare"), "MEDIUM", max_width=2.6).place(
            rx + c * k / 2, ry + 0.3
        )
        oname = Label(p.result_label, SMALL, color_of("result"), "MEDIUM", max_width=2.6).place(
            rx + c * k / 2, ly - c * n - 0.32
        )
        for name in (lname, rname, oname):  # a long name over one narrow column
            name.shift(RIGHT * (min(0, b.right - name.get_right()[0]) + max(0, b.left - name.get_left()[0])))
        L = VGroup(*[x for line in left for x in line])
        R = VGroup(*[x for line in right for x in line])
        O = VGroup(*[x for line in out for x in line])  # noqa: E741
        self.focus = out[0][0]
        self.highlights = [
            (p.left_label, VGroup(L, lname)),
            (p.right_label, VGroup(R, rname)),
            (p.result_label, VGroup(O, oname)),
        ]
        terms = " + ".join(f"{fmt(p.left[0][t])} × {fmt(p.right[t][0])}" for t in range(m))
        work = Label(f"{terms} = {fmt(result[0][0])}", BIG, TEXT, "BOLD", max_width=b.width)
        work.place(b.left, ly - c * n - 0.94, "left")

        def cell(i, j):
            return [out[i][j]]

        def pick():
            row = VGroup(*left[0])
            col = VGroup(*[right[t][0] for t in range(m)])
            return [
                *[x[0].animate.set_stroke(color_of("main"), 5, 1).set_fill(tint("main", 0.5)) for x in row],
                *[
                    x[0].animate.set_stroke(color_of("compare"), 5, 1).set_fill(tint("compare", 0.5))
                    for x in col
                ],
            ]

        def cross(i, j):
            paths = [Line(left[i][t].get_center(), slots[i * k + j].get_center()) for t in range(m)]
            paths += [Line(right[t][j].get_center(), slots[i * k + j].get_center()) for t in range(m)]
            return AnimationGroup(
                send(paths, ["main"] * m + ["compare"] * m, 0.07), pop(*cell(i, j)), lag_ratio=0.5
            )

        def rest():
            back = [
                *[
                    x[0].animate.set_stroke(color_of("main"), 1.5, 0.6).set_fill(tint("main", 0.16))
                    for x in left[0]
                ],
                *[
                    right[t][0][0]
                    .animate.set_stroke(color_of("compare"), 1.5, 0.6)
                    .set_fill(tint("compare", 0.16))
                    for t in range(m)
                ],
            ]
            return back

        others = [(i, j) for i in range(n) for j in range(k) if (i, j) != (0, 0)]
        return [
            [
                Cue(lambda: AnimationGroup(rise(*title.words, lag=0.06), rise(L, lname, lag=0.1)), 0.9),
                Cue(lambda: [rise(R, rname), *([FadeIn(note)] if note else [])], 0.7, say=p.right_label),
                Cue(lambda: rise(slots, oname), 0.5),
            ],
            [
                Cue(pick, 0.6),
                Cue(lambda: cross(0, 0), 1.0),
                Cue(lambda: rise(work), 0.8),
            ],
            [
                Cue(rest, 0.3),
                *[Cue(lambda i=i, j=j: cross(i, j), max(0.35, 4.0 / max(1, len(others)))) for i, j in others],
            ]
            if others
            else [Cue(lambda: breathe(out[0][0]), 0.8)],
        ]


class LowRank(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        note = self.note() if p.illustrative else None
        b = self.body
        ratio = min(1.6, max(0.625, (p.rows / p.cols) ** 0.5))
        thin = 0.3
        s = (b.width - 1.0 - thin) / 2
        w, h = (s, s * ratio) if ratio <= 1 else (s / ratio, s)
        top = b.top - 0.95
        cells = 8

        def grid(x, role, strong):
            box = Rectangle(width=w, height=h).set_fill(tint(role, strong), 1).set_stroke(color_of(role), 3)
            lines = VGroup(
                *[
                    Line([-w / 2 + w * i / cells, h / 2, 0], [-w / 2 + w * i / cells, -h / 2, 0])
                    for i in range(1, cells)
                ],
                *[
                    Line([-w / 2, -h / 2 + h * i / cells, 0], [w / 2, -h / 2 + h * i / cells, 0])
                    for i in range(1, cells)
                ],
            ).set_stroke(color_of(role), 1, 0.35)
            return VGroup(box, ignore_layout(lines)).move_to([x + w / 2, top - h / 2, 0])

        big = grid(b.left, "main", 0.4)
        big_name = Label(p.big_name, 0.62, TEXT, "BOLD", max_width=w * 0.7).place(b.left + w / 2, top - h / 2)
        size_text = f"{p.rows:,} × {p.cols:,}"
        big_size = Label(size_text, SMALL, QUIET, max_width=w).place(b.left + w / 2, top + 0.3)
        plus = Label("+", 0.7, TEXT, "BOLD").place(b.left + w + 0.33, top - h / 2)
        bx = b.left + w + 0.66
        tall = Rectangle(width=thin, height=h).set_fill(color_of("result"), 0.9).set_stroke(width=0)
        tall.move_to([bx + thin / 2, top - h / 2, 0])
        wide = Rectangle(width=w, height=thin).set_fill(color_of("result"), 0.9).set_stroke(width=0)
        # The wide strip lies along the top edge of the grid it helps to fill.
        wide.move_to([bx + thin + 0.12 + w / 2, top + 0.12 + thin / 2, 0])
        patch = grid(bx + thin + 0.12, "result", 0.3)
        patch_name = Label(f"{p.left_name} × {p.right_name}", BIG, TEXT, "BOLD", max_width=w * 0.8).place(
            patch.get_x(), top - h / 2
        )
        tall_name = Label(p.left_name, 0.42, color_of("result"), "BOLD", max_width=0.6).place(
            bx + thin / 2, top + 0.3
        )
        wide_name = Label(p.right_name, 0.42, color_of("result"), "BOLD", max_width=w).place(
            wide.get_x(), top + 0.12 + thin + 0.3
        )
        under = top - h - 0.36
        big_tag = Label(p.big_label, BODY, color_of("main"), "MEDIUM", max_width=w + 0.2).place(
            b.left, under, "left"
        )
        small_tag = Label(p.small_label, BODY, color_of("result"), "MEDIUM", max_width=w + thin).place(
            bx, under, "left"
        )
        # Counting: bars to scale, with the real product and sum.
        full, few = p.rows * p.cols, p.rank * (p.rows + p.cols)
        y = under - 1.05
        room = y - b.bottom
        rows = VGroup()
        counts = []
        for i, (value, role, name) in enumerate(
            ((full, "main", p.big_name), (few, "result", f"{p.left_name} and {p.right_name}"))
        ):
            yy = y - i * min(1.75, room / 2)
            what = Label(f"Numbers in {name}", SMALL, QUIET, max_width=3.2).place(b.left, yy, "left")
            num = Counter(value, 0, BIG, role, anchor=(b.right, yy), align="right", max_width=3.0)
            bw = max(0.05, b.width * value / full)
            bar = Rectangle(width=bw, height=0.34).set_fill(color_of(role), 1).set_stroke(width=0)
            bar.move_to([b.left + bw / 2, yy - 0.52, 0])
            rows.add(VGroup(what, bar))
            counts.append(num)
        whole = VGroup(big, big_name)
        self.focus = VGroup(tall, wide)
        self.highlights = [
            (p.big_name, whole),
            (p.big_label, big_tag),
            (p.small_label, small_tag),
            ("fewer", counts[1]),
        ]

        def freeze():
            return [
                big[0].animate.set_fill(tint("main", 0.14)).set_stroke(color_of("main"), 3, 0.55),
                rise(big_tag),
            ]

        def multiply():
            """Each row of the tall matrix, times the wide one, fills one row of the patch."""
            paths = [
                Line(
                    [tall.get_x(), top - h * (i + 0.5) / cells, 0],
                    [patch.get_right()[0], top - h * (i + 0.5) / cells, 0],
                )
                for i in range(cells)
            ]
            return AnimationGroup(
                send(paths, "result", 0.07, lag=0.08),
                AnimationGroup(FadeIn(patch, shift=DOWN * 0.1), FadeIn(patch_name)),
                lag_ratio=0.45,
            )

        def add():
            ghost = VGroup(patch.copy())  # without its name, or the letters would double
            ghost.generate_target()
            ghost.target.move_to(big).set_opacity(0)
            from manim import MoveToTarget

            return AnimationGroup(
                MoveToTarget(ghost, remover=True),
                big[0].animate.set_stroke(color_of("result"), 5, 1),
                lag_ratio=0.5,
            )

        def count(i):
            return [
                FadeIn(rows[i][0]),
                counts[i].count_to(full if i == 0 else few, 0),
                GrowFromEdge(rows[i][1], LEFT),
                *([FadeIn(note)] if note and i == 0 else []),
            ]

        return [
            [
                Cue(
                    lambda: AnimationGroup(rise(*title.words, lag=0.06), rise(whole, big_size, lag=0.2)), 1.0
                ),
                Cue(freeze, 0.8, say=p.big_label),
                Cue(lambda: count(0), 1.0),
            ],
            [
                Cue(lambda: [rise(plus), GrowFromEdge(tall, UP), rise(tall_name)], 0.7),
                Cue(lambda: [GrowFromEdge(wide, LEFT), rise(wide_name), rise(small_tag)], 0.7),
            ],
            [Cue(multiply, 1.5), Cue(add, 1.2)],
            [
                Cue(lambda: breathe(counts[0], 1.12), 0.8),
                Cue(lambda: count(1), 1.1),
                Cue(lambda: breathe(counts[1], 1.2), 0.7),
            ],
        ]


class NeuralNet(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        b = self.body
        if p.notes:
            b = Box(b.left, b.right, b.bottom + 0.75, b.top)
        labels = VGroup()
        nx0 = b.left
        if p.layer_labels:
            nx0 += 1.55
        n = len(p.layers)
        most = max(p.layers)
        r = min(0.27, (b.right - nx0) / (most * 2.7), b.height / (n * 3.2))
        gap_x = min(1.05, (b.right - nx0 - 2 * r) / max(1, most - 1))
        gap_y = min(2.0, (b.height - 2 * r - 0.1) / (n - 1))
        cx = (nx0 + b.right) / 2
        top = b.cy + gap_y * (n - 1) / 2 + min(0.25, (b.height - gap_y * (n - 1) - 2 * r) / 2)
        layers = []
        for i, count in enumerate(p.layers):
            y = top - i * gap_y
            row = VGroup(
                *[
                    Dot([cx + (j - (count - 1) / 2) * gap_x, y, 0], r)
                    .set_fill(tint("main", 0.35), 1)
                    .set_stroke(color_of("main"), 2.5)
                    for j in range(count)
                ]
            )
            layers.append(row)
            if p.layer_labels:
                labels.add(Label(p.layer_labels[i], SMALL, QUIET, max_width=1.45).place(b.left, y, "left"))
        rng = random.Random(7)
        edges = []
        for a, c in pairwise(layers):
            group = VGroup()
            for u in a:
                for v in c:
                    e = Line(u.get_center(), v.get_center()).set_stroke(
                        color_of("main"), rng.uniform(0.8, 2.6), rng.uniform(0.25, 0.6)
                    )
                    e.layout = "line"
                    group.add(e.set_z_index(-1))
            edges.append(group)
        for row in layers:
            ignore_layout(row)
        nodes = VGroup(*layers)
        web = VGroup(*edges)
        self.focus = nodes
        self.highlights = [(p.layer_labels[i] if p.layer_labels else "", layers[i]) for i in range(n)]
        shown = {"note": None}

        def caption(index):
            if not p.notes:
                return []
            text = Label(p.notes[index], BODY, TEXT, "MEDIUM", max_width=b.width).place(
                b.left, self.body.bottom + 0.2, "left"
            )
            old, shown["note"] = shown["note"], text
            if old is None:
                return [FadeIn(text, shift=UP * 0.15)]
            # One after the other, so the two lines are never on top of each other.
            return [AnimationGroup(FadeOut(old), FadeIn(text), lag_ratio=1)]

        def some(group, back=False, k=16):
            picks = rng.sample(list(group), min(k, len(group)))
            return [
                Line(e.get_end(), e.get_start()) if back else Line(e.get_start(), e.get_end()) for e in picks
            ]

        def build(index):
            cues = [
                Cue(
                    lambda: AnimationGroup(rise(*title.words, lag=0.06), rise(layers[0], *labels, lag=0.05)),
                    0.8,
                )
            ]
            t = max(0.35, 2.4 / (n - 1))
            for i, group in enumerate(edges):
                cues.append(
                    Cue(
                        lambda i=i, group=group: AnimationGroup(
                            *[Create(e) for e in group], rise(layers[i + 1])
                        ),
                        t,
                    )
                )
            cues[1].make = _with(cues[1].make, lambda: caption(index))
            return cues

        def pulse(role, back=False):
            order = list(range(len(edges)))
            if back:
                order.reverse()
            cues = []
            t = max(0.4, 2.6 / len(edges))
            for i in order:
                target = layers[i] if back else layers[i + 1]

                def go(i=i, target=target):
                    return AnimationGroup(
                        send(some(edges[i], back), role, 0.065),
                        AnimationGroup(
                            *[
                                v.animate.set_fill(tint(role, 0.85)).set_stroke(color_of(role))
                                for v in target
                            ],
                            *([edges[i].animate.set_stroke(color_of(role))] if back else []),
                        ),
                        lag_ratio=0.5,
                    )

                cues.append(Cue(go, t))
            return cues

        def freeze():
            return [
                LaggedStart(
                    *[row.animate.set_fill(tint("quiet", 0.16)).set_stroke(QUIET, 2, 0.6) for row in layers],
                    lag_ratio=0.15,
                ),
                *[g.animate.set_stroke(QUIET, 1, 0.22) for g in edges],
            ]

        extras = VGroup()
        # Under the button column, the lower rows have less room on the right.
        ax = b.left + 0.2 if not p.layer_labels else nx0 - 0.12
        for i in range(n - 1):
            y = (layers[i].get_y() + layers[i + 1].get_y()) / 2
            box = card(0.4, min(0.4, gap_y * 0.4), "result", color_of("result"), stroke=0, radius=0.08)
            extras.add(ignore_layout(box.move_to([ax, y, 0])))

        def adapters():
            return pop(*extras, lag=0.2)

        def adapt():
            runs = []
            for i, x in enumerate(extras):
                runs += [Line(x.get_center(), v.get_center()) for v in layers[i + 1]]
            return [
                send(runs, "result", 0.06),
                *[v.animate.set_stroke(color_of("result"), 3, 1) for row in layers[1:] for v in row],
            ]

        steps = []
        for index, step in enumerate(p.steps):
            if step == "build":
                steps.append(build(index))
                continue
            if step in ("forward", "backward"):
                cues = pulse("main" if step == "forward" else "problem", step == "backward")
            elif step == "freeze":
                cues = [Cue(freeze, 1.2)]
            else:
                cues = [Cue(adapters, 1.0), Cue(adapt, 1.2)]
            cues[0].make = _with(cues[0].make, lambda index=index: caption(index))
            steps.append(cues)
        self.web = web
        return steps


def _with(make, more):
    def both():
        a = make()
        return [*(a if isinstance(a, (list, tuple)) else [a]), *more()]

    return both


class FormulaBuild(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title, role="math")
        b = self.body
        n = len(p.steps)
        plate_h = min(2.7, b.height * 0.36)
        plate = card(b.width, plate_h, "math", PANEL, stroke=2.5)
        plate.move_to([b.cx, b.top - plate_h / 2, 0])
        forms = [formula(s.tex, b.width - 0.9, plate_h - 0.7, size=1.25) for s in p.steps]
        # Same letter size in every step, so only the new part seems to change.
        common = min(f.shrunk for f in forms)
        for f in forms:
            f.scale(common / f.shrunk).move_to(plate)
        # The part that is new in each step gets the maths colour.
        for i, f in enumerate(forms):
            known = {_shape_key(g) for g in forms[i - 1].family_members_with_points()} if i else set()
            for g in f.family_members_with_points():
                if _shape_key(g) not in known:
                    g.set_fill(color_of("math"), 1)
        calm = [f.copy().set_color(TEXT) for f in forms]
        y = b.top - plate_h - 0.6
        room = y - b.bottom
        rows = VGroup()
        slot = min(1.5, room / n)
        for i, s in enumerate(p.steps):
            badge = card(0.62, 0.62, "math", tint("math", 0.35), stroke=2, radius=0.31)
            text = Paragraph(s.note, 0.46, b.width - 0.95, max_height=slot - 0.12, min_size=0.24)
            row_y = y - i * slot
            badge.move_to([b.left + 0.31, row_y - 0.31, 0])
            num = Label(str(i + 1), 0.36, TEXT, "BOLD").place(*badge.get_center()[:2])
            text.place(
                b.left + 0.92, row_y - 0.31 + 0.727 * text.size / 2 + (0.0 if text.line_count == 1 else 0.12)
            )
            rows.add(VGroup(badge, num, text))
        self.focus = plate
        self.highlights = [(s.note, r) for s, r in zip(p.steps, rows, strict=True)]
        self.shown = None

        def go(i):
            out = []
            if i == 0:
                out.append(FadeIn(forms[0], scale=0.85))
            else:
                old = self.shown
                out.append(TransformMatchingShapes(old, forms[i], path_arc=0.4))
                out.append(dim(rows[i - 1], 0.45))
            self.shown = forms[i]
            out.append(rise(rows[i]))
            return out

        def settle(i):
            return [breathe(self.shown, 1.06)]

        steps = [[Cue(lambda i=i: go(i), 1.3), Cue(lambda i=i: settle(i), 0.8)] for i in range(n)]
        steps[0].insert(0, Cue(lambda: AnimationGroup(rise(*title.words, lag=0.06), rise(plate)), 0.8))

        def finish():
            return [ReplacementTransform(self.shown, calm[-1]), *[dim(r, 1) for r in rows]]

        steps[-1].append(Cue(finish, 0.7))
        return steps


def _shape_key(glyph) -> int:
    m = glyph.copy()
    m.set(height=1) if m.height > 1e-6 else m.set(width=1)
    m.center()
    return hash(tuple(round(float(v), 2) + 0.0 for v in m.points[:, :2].flatten()))


def nice_ticks(lo: float, hi: float, count: int = 4) -> list[float]:
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / count
    base = 10 ** math.floor(math.log10(raw))
    step = next(s * base for s in (1, 2, 2.5, 5, 10) if s * base >= raw * 0.999)
    first = math.ceil(lo / step - 1e-9) * step
    out = []
    v = first
    while v <= hi + step * 1e-6:
        out.append(0.0 if abs(v) < step * 1e-9 else v)
        v += step
    return out


class LinePlot(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        note = self.note("Drawn to show the idea, not measured data") if p.illustrative else None
        b = self.body
        xs = [x for s in p.series for x, _ in s.points]
        ys = [y for s in p.series for _, y in s.points]
        x_lo, x_hi, y_lo, y_hi = min(xs), max(xs), min(ys), max(ys)
        if y_lo > 0 and y_lo < 0.6 * y_hi:
            y_lo = 0.0
        if y_hi == y_lo:
            y_lo, y_hi = y_lo - 1, y_hi + 1
        # Legend rows on top, then the plot.
        legend, lx, ly = VGroup(), b.left, b.top - 0.2
        for s in p.series:
            key = Line([0, 0, 0], [0.42, 0, 0]).set_stroke(color_of(s.role), 8)
            key.layout = "line"
            text = Label(s.label, BODY, color_of(s.role), "MEDIUM", max_width=2.9)
            w = 0.42 + 0.15 + text.width
            if lx > b.left and lx + w > b.right:
                lx, ly = b.left, ly - 0.55
            key.shift([lx, ly, 0])
            text.place(lx + 0.57, ly, "left")
            legend.add(VGroup(key, text))
            lx += w + 0.45
        yt = [] if p.illustrative else nice_ticks(y_lo, y_hi)
        xt = [] if p.illustrative else nice_ticks(x_lo, x_hi, 3)
        ylab = Label(p.y_label, SMALL, QUIET, max_width=4.5).place(b.left, ly - 0.75, "left")
        tick_labels = VGroup()
        texts = [Label(format_number(v), TINY, QUIET, max_width=1.1) for v in yt]
        x0 = b.left + (max((t.width for t in texts), default=0) + 0.18 if texts else 0.05)
        x1 = b.right - 0.1
        y1 = ly - 1.15
        y0 = b.bottom + (1.0 if xt else 0.65)

        def at(x, y):
            return [
                x0 + (x - x_lo) / ((x_hi - x_lo) or 1) * (x1 - x0),
                y0 + (y - y_lo) / (y_hi - y_lo) * (y1 - y0),
                0,
            ]

        grid = VGroup()
        for v, t in zip(yt, texts, strict=True):
            yy = at(x_lo, v)[1]
            tick_labels.add(t.place(x0 - 0.14, yy, "right"))
            grid.add(Line([x0, yy, 0], [x1, yy, 0]).set_stroke(EDGE, 1.5, 0.7))
        for v in xt:
            xx = at(v, y_lo)[0]
            t = Label(format_number(v), TINY, QUIET, max_width=1.1)
            half = t.width / 2
            tick_labels.add(t.place(min(max(xx, x0 + half), x1 - half + 0.1), y0 - 0.28))
        axes = VGroup(Line([x0, y0, 0], [x1, y0, 0]), Line([x0, y0, 0], [x0, y1 + 0.1, 0])).set_stroke(
            QUIET, 3
        )
        for m in (*grid, *axes):
            m.layout = "line"
        xlab = Label(p.x_label, SMALL, QUIET, max_width=4.5).place(x1, y0 - (0.68 if xt else 0.32), "right")
        curves = []
        for s in p.series:
            c = VMobject().set_points_as_corners([at(x, y) for x, y in s.points])
            c.set_stroke(color_of(s.role), 7).set_fill(opacity=0)
            c.layout = "line"
            curves.append(c)
        self.focus = legend[-1]
        self.highlights = [(s.label, legend[i]) for i, s in enumerate(p.series)]

        def draw(i):
            head = glow(p.series[i].role, 0.12)
            return [
                rise(legend[i]),
                Create(curves[i], rate_func=linear),
                MoveAlongPath(head, curves[i], rate_func=linear, remover=True, introducer=True),
            ]

        steps = [
            [
                Cue(
                    lambda: AnimationGroup(
                        rise(*title.words, lag=0.06),
                        *[Create(a) for a in axes],
                        FadeIn(VGroup(grid, tick_labels, xlab, ylab)),
                        *([FadeIn(note)] if note else []),
                    ),
                    0.9,
                )
            ]
        ]
        for i, s in enumerate(p.series):
            cue = Cue(lambda i=i: draw(i), 1.8, say=s.label)
            if i == 0:
                steps[0].append(cue)
            else:
                steps.append([cue])
        if p.marker:
            mx = at(p.marker.x, y_lo)[0]
            line = dashed([mx, y0, 0], [mx, y1, 0], "problem", 3, 0.9)
            line.layout = "line"
            text = Label(p.marker.label, SMALL, color_of("problem"), "MEDIUM", max_width=2.6)
            side = "left" if mx < (x0 + x1) / 2 else "right"
            text.place(mx + (0.18 if side == "left" else -0.18), y1 - 0.02, side)
            dots = VGroup()
            for s in p.series:
                pts = s.points
                if pts[0][0] <= p.marker.x <= pts[-1][0]:
                    dots.add(Dot(at(p.marker.x, _interp(pts, p.marker.x)), 0.13, color=color_of(s.role)))
            ignore_layout(dots).set_stroke(TEXT, 2)
            # A solid patch keeps the words readable where a curve passes behind.
            back = (
                Rectangle(width=text.width + 0.16, height=0.42).set_fill("#0b0e13", 0.85).set_stroke(width=0)
            )
            ignore_layout(back.move_to(text))
            steps.append([Cue(lambda: [Create(line), FadeIn(back), rise(text), pop(*dots)], 1.0)])
        return steps


def _interp(points, x):
    for (xa, ya), (xb, yb) in pairwise(points):
        if xa <= x <= xb:
            return ya + (yb - ya) * (x - xa) / (xb - xa)
    return points[-1][1]
