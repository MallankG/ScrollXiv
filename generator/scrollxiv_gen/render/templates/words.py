"""Scenes about words: the hook, attention, scores, races and draft-and-check."""

from __future__ import annotations

import math

from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    AnimationGroup,
    Circle,
    Create,
    Dot,
    FadeIn,
    FadeOut,
    GrowFromEdge,
    LaggedStart,
    Line,
    Rectangle,
    ReplacementTransform,
    Transform,
    VGroup,
    VMobject,
)

from ..kit import (
    Counter,
    Cue,
    Label,
    Paragraph,
    arrow,
    breathe,
    card,
    chip,
    color_of,
    dim,
    glow,
    ignore_layout,
    link,
    pop,
    rise,
    send,
    tint,
    token_rows,
)
from ..theme import BIG, BODY, EDGE, PANEL, QUIET, SMALL, TEXT, TINY, Box
from .base import TemplateScene


class HookQuestion(TemplateScene):
    def build(self):
        p = self.p
        alone = p.visual == "none"
        self.question = Paragraph(
            p.question,
            1.05 if alone else 0.86,
            6.15 if alone else 6.8,  # alone, it reaches down beside the buttons
            max_height=6.5 if alone else 3.3,
            weight="BOLD",
            leading=1.18,
            min_size=0.36,
        )
        top = 3.6 if alone else 5.75
        self.question.place(-3.4, top)
        self.title_mob = self.question
        self.body = Box(-3.4, 2.78, self.body.bottom, top - self.question.block_height - 0.75)
        colored = Paragraph(
            p.question,
            self.question.size,
            6.15 if alone else 6.8,
            weight="BOLD",
            leading=1.18,
            min_size=0.1,
            emphasis=p.emphasis,
        ).place(-3.4, top)
        bright = [
            (a, b)
            for a, b in zip(self.question.words, colored.words, strict=True)
            if a.get_fill_color() != b.get_fill_color()
        ]
        self.highlights = [("", a) for a, _ in bright] or [("", self.question)]
        ask = Cue(lambda: rise(*self.question.words, lag=0.08), 0.9)
        land = Cue(
            lambda: (
                LaggedStart(*[Transform(a, b) for a, b in bright], lag_ratio=0.2)
                if bright
                else breathe(self.question, 1.02)
            ),
            0.7,
        )
        steps = getattr(self, "_" + p.visual)()
        steps[0].insert(0, ask)
        steps[-1].insert(0, land)
        return steps

    def _none(self):
        self.focus = self.question
        return [[], []]

    def _label(self, default: str | None = None) -> VGroup:
        text = self.p.label or default
        if not text:
            return VGroup()
        b = self.body
        mob = Label(text, SMALL, QUIET, max_width=b.width).place(b.left, b.bottom + 0.2, "left")
        self.body = Box(b.left, b.right, b.bottom + 0.6, b.top)
        return mob

    def _sentence(self):
        p = self.p
        label = self._label()
        size, gap = 0.52, 0.62
        while True:
            chips = token_rows(p.tokens, self.body.width, "quiet", size, size * 1.7, 0.16)
            rows = sorted({round(c.box.get_center()[1], 3) for c in chips}, reverse=True)
            for c in chips:  # open up room between the rows for the arrows
                c.shift(DOWN * gap * rows.index(round(c.box.get_center()[1], 3)))
            if chips.height <= self.body.height or size < 0.15:
                break
            size, gap = size * 0.93, gap * 0.9
        chips.align_to([self.body.left, 0, 0], LEFT)
        chips.set_y(self.body.top - chips.height / 2 - (self.body.height - chips.height) * 0.3)
        steps = [[Cue(lambda c=c: pop(c), 0.3, say=c.label.text) for c in chips]]
        steps[0].append(Cue(lambda: rise(label), 0.3))
        if p.focus is None:
            self.focus = chips
            return [*steps, []]
        f = chips[p.focus]
        self.focus = f
        arrows = VGroup()
        marks = VGroup()
        for i in p.candidates:
            c = chips[i]
            dy = c.get_y() - f.get_y()
            if abs(dy) < 0.1:
                a, b = f.box.get_top(), c.box.get_top()
                mid = (a + b) / 2 + UP * (0.5 + 0.1 * abs(a[0] - b[0]))
                path = link(a, b, "problem", 4)
                path.set_points([a, [a[0], mid[1], 0], [b[0], mid[1], 0], b])
                arr = arrow(a, b, "problem", 4)
                arr.path.become(path)
                arr.head.rotate(math.pi - 0).move_to(b + UP * 0.07)
            else:
                up = dy > 0
                arr = arrow(
                    f.box.get_top() if up else f.box.get_bottom(),
                    c.box.get_bottom() if up else c.box.get_top(),
                    "problem",
                    4,
                )
            arr.set_z_index(-1)
            arrows.add(arr)
            spot = c.box.get_corner(UP + RIGHT)
            badge = card(0.5, 0.5, "problem", color_of("problem"), stroke=0, radius=0.25).move_to(spot)
            marks.add(
                ignore_layout(VGroup(badge, Label("?", 0.38, "#0b0e13", "BOLD").place(spot[0], spot[1])))
            )
        steps.append(
            [
                Cue(lambda: [f.look("problem"), breathe(f.label, 1.1)], 0.5, say=f.label.text),
                *[
                    Cue(
                        lambda a=a, m=m, i=i: [
                            Create(a.path),
                            FadeIn(a.head),
                            FadeIn(m, scale=0.5),
                            chips[i].look("compare", True),
                        ],
                        0.7,
                        say=chips[i].label.text,
                    )
                    for a, m, i in zip(arrows, marks, p.candidates, strict=True)
                ],
            ]
        )
        steps.append(
            [Cue(lambda: [send([a.path for a in arrows], "problem"), breathe(f)], 0.9)] if arrows else []
        )
        return steps

    def _typing(self):
        p = self.p
        b = self.body
        model = card(4.2, 1.35, "main", tint("main", 0.18), stroke=3)
        name = Label("The model", BIG, TEXT, "BOLD")
        # The counter sits at the bottom, the words above it, the model on top.
        count = Counter(0, 0, 0.95, "problem", anchor=(b.left, b.bottom + 0.45))
        text = Label(p.label or "full runs of the model", BODY, QUIET, max_width=4.4)
        size = 0.46
        room = b.height - 1.35 - 1.5 - 0.9
        while True:
            chips = token_rows(p.tokens, b.width, "main", size, size * 1.65, 0.14)
            if chips.height <= room or size < 0.15:
                break
            size *= 0.94
        used = 1.35 + 0.9 + chips.height
        top = b.top - max(0.0, (b.height - 1.5 - used) * 0.35)
        model.move_to([b.cx, top - 0.675, 0])
        name.place(b.cx, model.get_y())
        chips.align_to([b.left, 0, 0], LEFT).set_y(top - 1.35 - 0.9 - chips.height / 2)
        digits = 1 if len(p.tokens) < 10 else 2
        text.place(b.left + digits * 0.67 * 0.95 + 0.3, b.bottom + 0.45, "left")
        self.focus = count
        self.highlights = [("model", VGroup(model, name)), ("", count)]
        cues = []
        for i, c in enumerate(chips):
            path = Line(model.get_bottom(), c.get_top())
            path.layout = "line"

            def one(c=c, i=i, path=path):
                light = model.animate(rate_func=_blink).set_fill(tint("main", 0.65))
                return AnimationGroup(
                    AnimationGroup(light, count.count_to(i + 1)),
                    send([path], "main"),
                    FadeIn(c, shift=DOWN * 0.15),
                    lag_ratio=0.45,
                )

            cues.append(Cue(one, 0.62))
        cut = max(1, len(cues) // 3)
        first = [Cue(lambda: [rise(model, name), FadeIn(count), FadeIn(text)], 0.6), *cues[:cut]]
        return [
            first,
            cues[cut:] or [Cue(lambda: breathe(count), 0.8)],
            [Cue(lambda: breathe(count, 1.2), 0.9)],
        ]

    def _dots(self):
        p = self.p
        label = self._label()
        b = self.body
        # As close to square cells as the space allows, with whole rows first.
        cols = next(c for c in range(6, 21) if math.ceil((p.count + 1) / c) * b.width / (c - 0.4) <= b.height)
        step = b.width / (cols - 0.4)
        r = step * 0.3
        dots = VGroup()
        for i in range(p.count):
            row, col = divmod(i, cols)
            dots.add(Dot([b.left + r + col * step, b.top - r - row * step, 0], r, color=color_of("main")))
        row, col = divmod(p.count, cols)
        extra = Dot([b.left + r + col * step, b.top - r - row * step, 0], r * 0.55, color=color_of("result"))
        ring = Circle(r * 1.5, color=color_of("result"), stroke_width=4).move_to(extra)
        new = ignore_layout(VGroup(extra, ring))
        ignore_layout(dots).set_fill(opacity=0.85)
        n = len(dots)
        keep = max(1, round(p.share * n)) if p.share > 0 else 0
        # Spread the chosen ones evenly but not in a line.
        chosen = {(37 + k * max(1, round(n * 0.618))) % n for k in range(keep)}
        k = 0
        while len(chosen) < keep:
            chosen.add(k)
            k += 1
        self.focus = VGroup(*[dots[i] for i in chosen]) if chosen else new
        self.highlights = [("", self.focus)]

        def wave():
            order = sorted(dots, key=lambda d: d.get_x() - d.get_y())
            return LaggedStart(*[FadeIn(d, scale=0.3) for d in order], lag_ratio=0.02)

        def heat():
            order = sorted(dots, key=lambda d: -d.get_y() + d.get_x() * 0.3)
            return LaggedStart(*[d.animate.set_fill(color_of("compare"), 1) for d in order], lag_ratio=0.015)

        def settle():
            out = []
            for i, d in enumerate(dots):
                if i in chosen:
                    out.append(d.animate.set_fill(color_of("result"), 1).scale(1.5))
                else:
                    out.append(d.animate.set_fill(color_of("main"), 0.22))
            if not chosen:
                out.append(FadeIn(new, scale=3))
            return AnimationGroup(*out)

        return [
            [Cue(wave, 1.6), Cue(lambda: rise(label), 0.4)],
            [Cue(heat, 1.8)],
            [Cue(settle, 1.0)],
        ]


def _step_back(t: float) -> float:
    return min(1.0, 5 * t, 5 * (1 - t))


def _blink(t: float) -> float:
    return math.sin(math.pi * min(1.0, t)) ** 0.6 if 0 < t < 1 else 0.0


class TokenAttention(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        note = self.note() if p.illustrative else None
        b = self.body
        n = len(p.tokens)
        row = min(0.98, b.height / n)
        h = min(0.72, row * 0.8)
        size = min(BODY + 0.04, h * 0.62)
        chip_w = min(2.15, max(1.3, max(chip(t, size=size, height=h).box.width for t in p.tokens)))
        top = b.cy + row * n / 2 + min(0.3, (b.height - row * n) / 2)
        ys = [top - row * (i + 0.5) for i in range(n)]
        left = VGroup(
            *[
                chip(t, "main", chip_w, h, size).move_to([b.left + chip_w / 2, y, 0])
                for t, y in zip(p.tokens, ys, strict=True)
            ]
        )
        total = sum(p.weights)
        shares = [w / total for w in p.weights]
        focus = left[p.focus]
        pct_x = b.left + chip_w + 0.12
        line_x = pct_x + 0.92
        card_w, card_h = 1.75, 1.75
        cx, cy = b.right - card_w / 2, (ys[0] + ys[-1]) / 2
        box = card(card_w, card_h, "problem", tint("problem", 0.25), stroke=4)
        box.move_to([cx, cy, 0])
        word = Label(p.tokens[p.focus], 0.62, TEXT, "BOLD", max_width=card_w - 0.3).place(cx, cy)
        center = VGroup(box, word)
        tie = [cx - card_w / 2 - 0.06, cy, 0]
        lines = VGroup(*[link([b.left + chip_w + 0.06, y, 0], tie, "quiet", 2.5, 0.55, axis="x") for y in ys])
        pcts = VGroup(
            *[
                Counter(
                    0,
                    0,
                    min(0.34, h * 0.6),
                    "quiet",
                    "MEDIUM",
                    suffix="%",
                    anchor=(line_x - 0.12, y),
                    align="right",
                )
                for y in ys
            ]
        )
        best = max(range(n), key=lambda i: shares[i])
        whole = _rounded_percent(shares)
        self.focus = center
        self.highlights = [(t, c) for t, c in zip(p.tokens, left, strict=True)]

        def lift():
            copy = focus.copy()
            self.remove(copy)
            return [focus.look("problem"), ReplacementTransform(copy, center)]

        def reach():
            return LaggedStart(*[Create(x) for x in lines], lag_ratio=0.08)

        def weigh():
            out = []
            for i, (line, c) in enumerate(zip(lines, left, strict=True)):
                strength = shares[i] / shares[best]
                hot = "compare" if i != best else "result"
                short = link(
                    [line_x, ys[i], 0],
                    tie,
                    hot if strength > 0.12 else "quiet",
                    1.5 + 11 * strength,
                    0.25 + 0.7 * strength,
                    axis="x",
                )
                out.append(Transform(line, short))
                out.append(pcts[i].count_to(whole[i], 0))
                if i == best:
                    out.append(c.look("result"))
                elif i != p.focus:
                    out.append(
                        c.box.animate.set_fill(tint("compare", 0.08 + 0.4 * strength)).set_stroke(
                            color_of("compare") if strength > 0.12 else EDGE, 2
                        )
                    )
            return out

        def flow():
            order = [i for i in range(n) if shares[i] / shares[best] > 0.05]
            return AnimationGroup(
                *[
                    send([lines[i]], "result" if i == best else "compare", 0.06 + 0.1 * math.sqrt(shares[i]))
                    for i in order
                ],
                lag_ratio=0.06,
            )

        def become():
            out = [box.animate.set_stroke(color_of("result")).set_fill(tint("result", 0.3))]
            if p.meaning:
                eq = Label("= " + p.meaning, 0.4, color_of("result"), "BOLD", max_width=card_w - 0.24).place(
                    cx, cy - 0.4
                )
                center.add(eq)
                word.generate_target()
                word.target.shift(UP * 0.28)
                from manim import MoveToTarget

                out += [MoveToTarget(word), FadeIn(eq, shift=UP * 0.15)]
            return out

        first = [
            Cue(lambda: AnimationGroup(rise(*title.words, lag=0.06), rise(*left, lag=0.1)), 1.1),
        ]

        def show_note():
            return [*weigh(), FadeIn(note)] if note else weigh()

        steps = [
            first,
            [Cue(lift, 0.8, say=p.tokens[p.focus]), Cue(reach, 1.2)],
            [Cue(show_note, 1.6)],
            [Cue(flow, 1.3), Cue(become, 0.7), Cue(flow, 1.2)],
        ]
        if p.all_pairs:
            right = VGroup(
                *[
                    chip(t, "main", chip_w, h, size).move_to([b.right - chip_w / 2, y, 0])
                    for t, y in zip(p.tokens, ys, strict=True)
                ]
            )
            web = VGroup()
            for i, a in enumerate(left):
                for j, c in enumerate(right):
                    x = link(
                        a.box.get_right() + RIGHT * 0.06,
                        c.box.get_left() + LEFT * 0.06,
                        "main",
                        1.8,
                        0.4,
                        axis="x",
                    )
                    web.add(x)
                    if (i * 7 + j * 3) % 5 == 0:
                        x.set_stroke(color_of("compare"), 3.2, 0.85)

            def swap():
                gone = [center, lines, pcts] + ([note] if note else [])
                self.focus = right
                return [
                    *[FadeOut(g) for g in gone],
                    *[c.look("main", False) for c in left],
                    rise(*right, lag=0.02),
                ]

            steps.append(
                [
                    Cue(swap, 0.8),
                    Cue(lambda: AnimationGroup(*[Create(x) for x in web]), 0.9),
                    Cue(lambda: send(list(web)[:: max(1, len(web) // 24)], "compare", 0.06), 1.0),
                ]
            )
        return steps


def _rounded_percent(shares: list[float]) -> list[int]:
    """Whole percentages that still add up to 100."""
    raw = [s * 100 for s in shares]
    out = [math.floor(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: out[i] - raw[i])[: 100 - sum(out)]:
        out[i] += 1
    return out


class ScoresToWeights(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        note = self.note() if p.illustrative else None
        b = self.body
        n = len(p.items)
        query = chip(p.query, "problem", height=0.82, size=BIG, strong=True, max_width=2.6)
        query.move_to([b.left + query.box.width / 2, b.top - 0.41, 0])
        space = b.height - 1.35
        row = min(1.25, space / n)
        h = min(0.74, row * 0.72)
        size = min(BODY, h * 0.6)
        chip_w = min(2.0, max(1.2, max(chip(i.label, size=size, height=h).box.width for i in p.items)))
        top = b.top - 1.35 - max(0, (space - row * n) * 0.25)
        ys = [top - row * (i + 0.5) for i in range(n)]
        chips = VGroup(
            *[
                chip(i.label, "main", chip_w, h, size).move_to([b.left + chip_w / 2, y, 0])
                for i, y in zip(p.items, ys, strict=True)
            ]
        )
        head = Label(p.score_name, SMALL, QUIET, max_width=3.2).place(b.right, b.top - 0.41, "right")
        head2 = Label(p.weight_name, SMALL, color_of("result"), "MEDIUM", max_width=3.2).place(
            b.right, b.top - 0.41, "right"
        )
        x0, x1 = b.left + chip_w + 0.25, b.right
        num_w = 1.0
        scores = [i.score for i in p.items]
        hi = max(max(scores), 0.0)
        lo = min(min(scores), 0.0)
        span = (hi - lo) or 1.0
        width = x1 - x0 - num_w
        zero = x0 + width * (-lo / span)
        peak = max(scores)
        exps = [math.exp(max(-700, s - peak)) for s in scores]
        shares = [e / sum(exps) for e in exps]
        whole = _rounded_percent(shares)
        best = max(range(n), key=lambda i: shares[i])
        bar_h = h * 0.55
        bars, nums = VGroup(), VGroup()
        # The same number of decimals for all: 3.0 above 2.6, not 3 above 2.6.
        decimals = next((d for d in range(3) if all(abs(s - round(s, d)) < 1e-9 for s in scores)), None)
        for i, y in enumerate(ys):
            w = max(0.05, abs(scores[i]) / span * width)
            x = zero if scores[i] >= 0 else zero - w
            bar = Rectangle(width=w, height=bar_h).set_fill(color_of("compare"), 1).set_stroke(width=0)
            bars.add(bar.move_to([x + w / 2, y, 0]))
            if decimals is not None and max(map(abs, scores)) < 1e4:
                shown = f"{scores[i]:.{decimals}f}"
            else:
                shown = f"{scores[i]:.4g}" if abs(scores[i]) < 1e4 else f"{scores[i]:.1e}"
            edge = zero + (w if scores[i] >= 0 else 0)
            nums.add(
                Label(shown, size * 0.9, TEXT, "MEDIUM", max_width=num_w - 0.15).place(edge + 0.14, y, "left")
            )
        axis = Line([zero, ys[0] + row / 2, 0], [zero, ys[-1] - row / 2, 0]).set_stroke(EDGE, 2.5)
        axis.layout = "line"
        ties = [link(query.box.get_bottom(), c.box.get_top(), "problem") for c in chips]
        self.focus = chips[best]
        self.highlights = [(i.label, c) for i, c in zip(p.items, chips, strict=True)]

        def score(i):
            return [
                send([ties[i]], "problem"),
                GrowFromEdge(bars[i], LEFT if scores[i] >= 0 else RIGHT),
                FadeIn(nums[i], shift=RIGHT * 0.2),
            ]

        def soften():
            out = [ReplacementTransform(head, head2), FadeOut(axis)]
            for i, y in enumerate(ys):
                w = max(0.05, shares[i] * width)
                role = "result" if i == best else "compare"
                bar = Rectangle(width=w, height=bar_h).set_fill(color_of(role), 1).set_stroke(width=0)
                bar.move_to([x0 + w / 2, y, 0])
                pct = Label(f"{whole[i]}%", size, TEXT, "BOLD", max_width=num_w - 0.2).place(
                    x0 + w + 0.14, y, "left"
                )
                out += [Transform(bars[i], bar), FadeOut(nums[i]), FadeIn(pct)]
            out.append(chips[best].look("result"))
            return out

        first = [
            Cue(
                lambda: AnimationGroup(
                    rise(*title.words, lag=0.06),
                    rise(query, *chips, lag=0.12),
                    *([FadeIn(note)] if note else []),
                ),
                1.1,
            )
        ]
        return [
            [*first, Cue(lambda: send(ties, "problem", lag=0.25), 1.2)],
            [
                Cue(lambda: [FadeIn(head), Create(axis)], 0.4),
                *[Cue(lambda i=i: score(i), 0.6, say=p.items[i].label) for i in range(n)],
            ],
            [Cue(soften, 1.4), Cue(lambda: breathe(chips[best], 1.08), 0.8)],
        ]


class StepRace(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        note = VGroup(self.note("An example, to show the idea")) if p.illustrative else VGroup()
        b = self.body
        k = len(p.lanes)
        gap = 0.62
        lane_h = (b.height - gap * (k - 1)) / k
        size = {1: 0.62, 2: 0.48}.get(k, 0.4)
        head = 1.05 if k == 1 else 0.85
        while True:
            groups = [token_rows(x.tokens, b.width - 0.1, "quiet", size, size * 1.65, 0.16) for x in p.lanes]
            if max(g.height for g in groups) <= lane_h - head or size < 0.15:
                break
            size *= 0.94
        used = sum(g.height + head for g in groups)
        gap = min(1.1, (b.height - used) / max(1, k - 1)) if k > 1 else 0
        y = b.top - max(0, (b.height - used - gap * (k - 1)) * 0.4)
        lanes, names, counts, units = [], VGroup(), [], VGroup()
        for lane, chips in zip(p.lanes, groups, strict=True):
            digits = 1 if len(lane.chunks) < 10 else 2
            unit = Label(
                p.step_name + ("" if len(lane.chunks) == 1 else "s"), SMALL, QUIET, max_width=1.4
            ).place(b.right, y - 0.3, "right")
            count = Counter(
                0,
                0,
                0.74,
                lane.role,
                anchor=(unit.get_left()[0] - 0.14 - 0.02 * digits, y - 0.26),
                align="right",
            )
            names.add(
                Label(lane.label, BIG, color_of(lane.role), "BOLD", max_width=3.6).place(
                    b.left, y - 0.28, "left"
                )
            )
            chips.shift([b.left, y - head, 0])
            for c in chips:
                c.box.set_stroke(EDGE, 2).set_fill(PANEL, 1)
                c.label.set_fill(QUIET, 0.35)
            lanes.append(chips)
            counts.append(count)
            units.add(unit)
            y -= head + chips.height + gap
        self.focus = counts[-1]
        self.highlights = [(lane.label, VGroup(names[i], counts[i])) for i, lane in enumerate(p.lanes)]

        def read_along():
            """A light runs through the empty words in reading order."""
            runs = []
            for lane, chips in zip(p.lanes, lanes, strict=True):
                if len(lane.chunks) == 1:
                    runs.append(send([Line(c.get_top(), c.get_bottom()) for c in chips], lane.role, 0.06))
                    continue
                path = VMobject().set_points_as_corners([c.get_center() for c in chips])
                if len(chips) > 1:
                    runs.append(send([path], lane.role, 0.09))
            return AnimationGroup(*runs) if runs else breathe(names)

        def light(c, role):
            return [
                c.box.animate.set_stroke(color_of(role), 3).set_fill(tint(role, 0.42), 1),
                c.label.animate.set_fill(TEXT, 1),
            ]

        def tick(t):
            out = []
            for lane, chips, count in zip(p.lanes, lanes, counts, strict=True):
                if t >= len(lane.chunks):
                    continue
                at = sum(lane.chunks[:t])
                new = chips[at : at + lane.chunks[t]]
                if at:  # the next word had to wait for this one
                    prev = chips[at - 1]
                    out.append(
                        send(
                            [link(prev.get_center(), c.get_center(), lane.role) for c in new[:1]],
                            lane.role,
                            0.07,
                        )
                    )
                for c in new:
                    out += light(c, lane.role)
                out.append(count.count_to(t + 1))
            return out

        ticks = max(len(x.chunks) for x in p.lanes)
        shared = min(len(x.chunks) for x in p.lanes)
        t = min(0.8, max(0.32, 5.5 / ticks))
        order = sorted(range(k), key=lambda i: len(p.lanes[i].chunks))

        def verdict():
            out = [breathe(counts[order[0]], 1.35)]
            out += [dim(VGroup(lanes[i], names[i]), 0.45) for i in order[1:]] if k > 1 else []
            return out

        return [
            [
                Cue(
                    lambda: AnimationGroup(
                        rise(*title.words, lag=0.06), rise(*names, *counts, *units, *lanes, note, lag=0.08)
                    ),
                    1.1,
                ),
                Cue(read_along, 1.6),
            ],
            [Cue(lambda i=i: tick(i), t if i >= shared else max(t, 0.6)) for i in range(ticks)],
            [Cue(verdict, 1.0)],
        ]


class ProposeVerify(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        note = VGroup(self.note("An example, to show the idea")) if p.illustrative else VGroup()
        b = self.body
        # Lay out the finished text first, so nothing jumps while it grows.
        kept: list[tuple[str, str]] = [(t, "quiet") for t in p.prompt]
        for r in p.rounds:
            kept += [(t, "result") for t in r.draft[: r.accepted]]
            if r.correction:
                kept.append((r.correction, "main"))
        size = 0.46
        while True:
            final = token_rows([t for t, _ in kept], b.width, "quiet", size, size * 1.6, 0.14)
            if final.height <= 2.35 or size < 0.15:
                break
            size *= 0.94
        final.shift([b.left, b.top, 0])
        for c, (_, role) in zip(final, kept, strict=True):
            c.box.set_stroke(color_of(role) if role != "quiet" else EDGE, 2).set_fill(tint(role, 0.18), 1)
            c.role = role
        # Bottom to top: the drafter, its words, the checker's gate, the finished text.
        draft_box = card(2.7, 0.92, "compare", tint("compare", 0.16), stroke=3)
        gate = card(b.width, 1.0, "main", tint("main", 0.2), stroke=3)
        text_bottom = b.top - max(final.height, 0.8)
        room = text_bottom - b.bottom
        gate_y = text_bottom - room * 0.27
        draft_y = b.bottom + room * 0.36
        gate.move_to([b.cx, gate_y, 0])
        draft_box.move_to([b.left + 1.35, b.bottom + 0.46, 0])
        gate_name = Label(p.checker, BIG, TEXT, "BOLD", max_width=3.3).place(b.left + 0.3, gate_y, "left")
        draft_name = Label(p.drafter, BODY, TEXT, "BOLD", max_width=2.4).place(*draft_box.get_center()[:2])
        runs_label = Label("runs", SMALL, QUIET).place(b.right - 0.3, gate_y, "right")
        runs = Counter(0, 0, 0.7, "main", anchor=(runs_label.get_left()[0] - 0.14, gate_y), align="right")
        words_label = Label("new words", SMALL, QUIET).place(b.right, b.bottom + 0.46, "right")
        words = Counter(
            0, 0, 0.7, "result", anchor=(words_label.get_left()[0] - 0.14, b.bottom + 0.46), align="right"
        )
        self.focus = VGroup(gate, gate_name)
        self.highlights = [
            (p.checker, VGroup(gate, gate_name, runs, runs_label)),
            (p.drafter, VGroup(draft_box, draft_name)),
        ]
        n_prompt = len(p.prompt)
        steps = []
        at, new_words = n_prompt, 0
        for index, r in enumerate(p.rounds):
            m = len(r.draft)
            dsize = 0.46
            widths = [chip(t, size=dsize, height=0.76).box.width for t in r.draft]
            space = b.width - 0.14 * (m - 1)
            if sum(widths) > space:
                f = space / sum(widths)
                widths, dsize = [w * f for w in widths], dsize * f
            x = b.left
            chips = VGroup()
            for t, w in zip(r.draft, widths, strict=True):
                chips.add(chip(t, "compare", w, 0.76, dsize).move_to([x + w / 2, draft_y, 0]))
                x += w + 0.14

            def write(c):
                path = Line(draft_box.get_top(), c.box.get_bottom())
                return AnimationGroup(send([path], "compare", 0.07), pop(c), lag_ratio=0.35)

            draft = [Cue(lambda c=c: write(c), 0.45) for c in chips]

            def test(chips=chips, r=r, index=index):
                """One run of the big model reads all the draft words together."""
                paths = [Line(c.box.get_top(), [c.get_x(), gate.get_bottom()[1], 0]) for c in chips]
                looks = []
                for i, c in enumerate(chips):
                    looks.append(
                        c.look("result" if i < r.accepted else "problem" if i == r.accepted else "quiet")
                    )
                return AnimationGroup(
                    AnimationGroup(send(paths, "compare", 0.08), runs.count_to(index + 1)),
                    gate.animate(rate_func=_blink).set_fill(tint("main", 0.6)),
                    AnimationGroup(*looks),
                    lag_ratio=0.55,
                )

            good = [final[at + i] for i in range(r.accepted)]
            fix = final[at + r.accepted] if r.correction else None
            at += r.accepted + (1 if r.correction else 0)
            new_words += r.accepted + (1 if r.correction else 0)

            def merge(chips=chips, r=r, good=good, fix=fix, total=new_words):
                moves = [ReplacementTransform(c, target) for c, target in zip(chips, good, strict=False)]
                out = [LaggedStart(*moves, lag_ratio=0.45)] if moves else []
                for c in chips[r.accepted :]:
                    out.append(FadeOut(c, shift=DOWN * 0.5))
                if fix is not None:
                    out.append(FadeIn(fix, target_position=gate.get_center(), scale=0.4))
                out.append(words.count_to(total))
                # The kept words pass through the gate, so its name steps back for a moment.
                out.append(gate_name.animate(rate_func=_step_back).set_opacity(0.12))
                return out

            def cross(chips=chips, r=r):
                bad = chips[r.accepted]
                line = Line(bad.box.get_corner(DOWN + LEFT), bad.box.get_corner(UP + RIGHT))
                line.set_stroke(color_of("problem"), 5)
                line.layout = "line"
                bad.add(line)
                return [Create(line)]

            settle = [Cue(merge, 1.4)]
            if r.accepted < len(r.draft):
                settle.insert(0, Cue(cross, 0.4))
            if index == 0:
                parts = [gate, gate_name, runs, runs_label, draft_box, draft_name, words, words_label, note]
                draft.insert(
                    0,
                    Cue(
                        lambda parts=parts: AnimationGroup(
                            rise(*title.words, lag=0.06), rise(*final[:n_prompt], *parts, lag=0.05)
                        ),
                        1.1,
                    ),
                )
            steps += [draft, [Cue(test, 1.5)], settle]
        ends = VGroup(runs, runs_label)
        ends2 = VGroup(words, words_label)
        if new_words:
            steps.append([Cue(lambda: breathe(ends2, 1.2), 0.8), Cue(lambda: breathe(ends, 1.2), 0.8)])
        return steps


__all__ = ["TINY", "HookQuestion", "ProposeVerify", "ScoresToWeights", "StepRace", "TokenAttention", "glow"]
