"""Diagrams, comparisons, lists and the closing card."""

from __future__ import annotations

import re

from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    AnimationGroup,
    Create,
    CubicBezier,
    FadeIn,
    FadeOut,
    GrowFromEdge,
    LaggedStart,
    Line,
    Rectangle,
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
    color_of,
    dim,
    format_number,
    ignore_layout,
    pop,
    rise,
    send,
    tint,
)
from ..params import flow_ranks
from ..theme import BIG, BODY, EDGE, PANEL, QUIET, SMALL, TEXT, TINY, Box
from .base import TemplateScene


def check_mark(role: str = "result", size: float = 0.28) -> VMobject:
    m = VMobject().set_points_as_corners([[-0.5, 0, 0], [-0.12, -0.38, 0], [0.55, 0.42, 0]])
    m.layout = "line"
    return m.scale(size).set_stroke(color_of(role), 6).set_fill(opacity=0)


def cross_mark(role: str = "problem", size: float = 0.24) -> VGroup:
    g = VGroup(Line([-0.5, -0.5, 0], [0.5, 0.5, 0]), Line([-0.5, 0.5, 0], [0.5, -0.5, 0]))
    for m in g:
        m.layout = "line"
    return g.scale(size).set_stroke(color_of(role), 6)


class FlowDiagram(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        b = self.body
        rows = flow_ranks(p)
        rank = {n: i for i, r in enumerate(rows) for n in r}
        side = [e for e in p.edges if rank[e.target] != rank[e.source] + 1]
        if side:  # room on the left for lines that go around
            b = Box(b.left + 0.75, b.right, b.bottom, b.top)
        by_id = {n.id: n for n in p.nodes}
        k = len(rows)
        has_labels = any(e.label for e in p.edges)
        gap = min(1.0 if has_labels else 0.85, 0.42 * b.height / max(1, k))
        h = min(1.5, (b.height - gap * (k - 1)) / k)
        used = h * k + gap * (k - 1)
        top = b.top - (b.height - used) * 0.35
        nodes = {}
        for i, row in enumerate(rows):
            m = len(row)
            space = 0.22
            w = min({1: 4.6, 2: 3.0, 3: 2.1}[m], (b.width - space * (m - 1)) / m)
            for j, node_id in enumerate(row):
                node = by_id[node_id]
                x = b.cx + (j - (m - 1) / 2) * (w + space)
                y = top - i * (h + gap) - h / 2
                box = card(w, h, node.role, tint(node.role, 0.18), stroke=3).move_to([x, y, 0])
                group = VGroup(box)
                inner = w - 0.3
                if node.detail and h >= 0.8:
                    label = Paragraph(
                        node.label,
                        BIG,
                        inner,
                        max_height=h * 0.46,
                        weight="BOLD",
                        align="center",
                        min_size=0.2,
                    )
                    detail = Paragraph(
                        node.detail,
                        SMALL,
                        inner,
                        max_height=h * 0.42,
                        color=QUIET,
                        align="center",
                        min_size=0.19,
                    )
                    total = label.block_height + 0.2 + detail.block_height
                    label.place(x, y + total / 2)
                    detail.place(x, y + total / 2 - label.block_height - 0.2)
                    group.add(label, detail)
                else:
                    label = Paragraph(
                        node.label,
                        BIG,
                        inner,
                        max_height=h * 0.8,
                        weight="BOLD",
                        align="center",
                        min_size=0.2,
                    )
                    label.place(x, y + label.block_height / 2)
                    group.add(label)
                nodes[node_id] = group
        links = []
        written: list[Label] = []
        for index, e in enumerate(p.edges):
            a, c = nodes[e.source][0], nodes[e.target][0]
            if e in side:
                reach = self.body.left + 0.12 + 0.2 * (side.index(e) % 3)
                start, end = a.get_left(), c.get_left() + LEFT * 0.04
                arr = arrow(start, end, by_id[e.source].role)
                arr.path.become(CubicBezier(start, [reach - 0.3, start[1], 0], [reach - 0.3, end[1], 0], end))
                arr.path.set_stroke(color_of(by_id[e.source].role), 3.5).set_fill(opacity=0)
                arr.path.layout = "line"
                arr.head.become(arrow(end + LEFT * 0.5, end, by_id[e.source].role).head)
            else:
                arr = arrow(a.get_bottom(), c.get_top() + UP * 0.03, by_id[e.source].role)
            group = VGroup(arr)
            if e.label and e not in side:
                text = self._edge_label(
                    e.label, arr.path, written, index % 2 == 1 and len(rows[rank[e.source]]) > 1
                )
                if text is not None:
                    group.add(text)
                    written.append(text)
            links.append((e, arr, group))
        everything = list(nodes.values())
        self.focus = everything[-1]
        self.highlights = [(n.label, nodes[n.id]) for n in p.nodes]

        def reveal(i, m):
            into = [x for x in links if x[0].target == m and rank[x[0].source] <= i and x[0] not in side]
            anims = [Create(a.path) for _, a, _ in into]
            anims += [FadeIn(a.head) for _, a, _ in into]
            anims += [FadeIn(g[1]) for _, _, g in into if len(g) > 1]
            show = FadeIn(nodes[m], shift=UP * 0.15)
            return AnimationGroup(AnimationGroup(*anims), show, lag_ratio=0.6) if anims else show

        steps = []
        for i, row in enumerate(rows):
            steps.append([Cue(lambda i=i, m=m: reveal(i, m), 0.8, say=by_id[m].label) for m in row])
        steps[0].insert(0, Cue(lambda: rise(*title.words, lag=0.06), 0.6))
        around = [x for x in links if x[0] in side]
        if around:
            steps.append([Cue(lambda x=x: [Create(x[1].path), FadeIn(x[1].head)], 0.7) for x in around])
        if links:

            def run():
                parts = []
                for i in range(len(rows)):
                    here = [x for x in links if rank[x[0].source] == i]
                    if here:
                        parts.append(
                            send([x[1].path for x in here], [by_id[x[0].source].role for x in here], 0.11)
                        )
                return AnimationGroup(*parts, lag_ratio=0.8)

            steps.append([Cue(run, max(1.2, 0.5 * k)), Cue(lambda: breathe(everything[-1]), 0.7)])
        return steps

    def _edge_label(self, text: str, path, others: list[Label], left_first: bool) -> Label | None:
        """The words beside a line, where they hit no other words. None if there is no such place."""
        b = self.body
        for size in (TINY, 0.2):
            for left in (left_first, not left_first):
                for t in (0.5, 0.35, 0.65):
                    x, y = path.point_from_proportion(t)[:2]
                    label = Label(text, size, QUIET, max_width=2.2)
                    label.place(x + (-0.2 if left else 0.2), y, "right" if left else "left")
                    inside = label.get_left()[0] >= b.left and label.get_right()[0] <= b.right
                    clear = all(
                        abs(label.get_x() - o.get_x()) * 2 > label.width + o.width + 0.2
                        or abs(label.get_y() - o.get_y()) * 2 > label.height + o.height + 0.06
                        for o in others
                    )
                    if inside and clear:
                        return label
        return None


class BarCompare(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        b = self.body
        callout = None
        if p.callout:
            callout = Paragraph(
                p.callout, 0.46, b.width, max_height=1.2, weight="BOLD", color=color_of("result")
            )
            b = Box(b.left, b.right, b.bottom + callout.block_height + 0.6, b.top)
        n = len(p.bars)
        row = min(2.3, b.height / n)
        top = b.top - max(0, (b.height - row * n) * 0.4)
        if callout:
            callout.place(b.left, top - row * n - 0.1)
        size = min(BODY + 0.04, row * 0.3)
        thick = min(0.92, row * 0.38)
        peak = max(x.value for x in p.bars) or 1.0
        big = peak >= 1e6
        unit = f" {p.unit}" if p.unit and p.unit not in "%×x" else (p.unit or "")

        def text_of(v):
            return format_number(v, None if big or (0 < v < 0.5 * 10**-p.decimals) else p.decimals) + unit

        num_size = min(0.56, thick * 0.85, row * 0.32)
        num_w = min(2.4, max(Label(text_of(x.value), num_size, weight="BOLD").width for x in p.bars) + 0.2)
        area = b.width - num_w
        rows = []
        for i, x in enumerate(p.bars):
            y = top - row * i
            name = Label(x.label, size, TEXT, "MEDIUM", max_width=b.width * (0.58 if x.note else 1)).place(
                b.left, y - size / 2, "left"
            )
            group = VGroup(name)
            if x.note:
                group.add(
                    Label(x.note, min(SMALL, size), QUIET, max_width=b.width * 0.38).place(
                        b.right, y - size / 2, "right"
                    )
                )
            by = y - size - 0.1 - thick / 2
            track = Rectangle(width=area, height=thick).set_fill(PANEL, 1).set_stroke(width=0)
            track.move_to([b.left + area / 2, by, 0])
            w = max(0.06, area * x.value / peak)
            bar = Rectangle(width=w, height=thick).set_fill(color_of(x.role), 1).set_stroke(width=0)
            bar.move_to([b.left + w / 2, by, 0])
            exact = not big and text_of(x.value) == format_number(x.value, p.decimals) + unit
            if exact:
                num = Counter(
                    x.value,
                    p.decimals,
                    num_size,
                    x.role,
                    suffix=unit,
                    anchor=(b.left + area + 0.16, by),
                    max_width=num_w - 0.1,
                )
            else:
                num = Label(
                    text_of(x.value), num_size, color_of(x.role), "BOLD", max_width=num_w - 0.1
                ).place(b.left + area + 0.16, by, "left")
            rows.append((group, track, bar, num))
        best = next((i for i, x in enumerate(p.bars) if x.role == "result"), None)
        self.focus = rows[best if best is not None else -1][3]
        self.highlights = [(x.label, VGroup(r[0], r[3])) for x, r in zip(p.bars, rows, strict=True)]

        def grow(i):
            group, track, bar, num = rows[i]
            count = (
                num.count_to(p.bars[i].value, 0)
                if isinstance(num, Counter)
                else FadeIn(num, shift=RIGHT * 0.2)
            )
            return [rise(*group), FadeIn(track), GrowFromEdge(bar, LEFT), count]

        t = 1.1 if n <= 4 else 0.7
        steps = [[Cue(lambda i=i: grow(i), t, say=x.label)] for i, x in enumerate(p.bars)]
        steps[0].insert(0, Cue(lambda: rise(*title.words, lag=0.06), 0.6))

        def conclude():
            out = [
                dim(VGroup(*rows[i][0], rows[i][2]), 0.45) for i in range(n) if best is not None and i != best
            ]
            if callout:
                out.append(rise(*callout.words, lag=0.05))
            return out

        if callout or best is not None:
            steps.append([Cue(conclude, 0.9), Cue(lambda: breathe(self.focus, 1.15), 0.8)])
        return steps


class Timeline(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        b = self.body
        n = len(p.events)
        row = min(2.3, b.height / n)
        top = b.top - (b.height - row * n) * 0.3
        x = b.left + 0.22
        roomy = row >= 1.15
        events = []
        for i, e in enumerate(p.events):
            y = top - row * i - 0.25
            dot = card(0.36, 0.36, e.role, tint(e.role, 0.8), stroke=3, radius=0.18).move_to([x, y, 0])
            ignore_layout(dot)
            tx = x + 0.55
            width = b.right - tx
            group = VGroup()
            if roomy:
                when = Label(e.when, SMALL, color_of(e.role), "BOLD", max_width=width).place(tx, y, "left")
                room = row - 0.75
                has = e.detail and room > 0.85
                label = Paragraph(
                    e.label, BIG, width, max_height=room * (0.55 if has else 1), weight="BOLD", min_size=0.24
                ).place(tx, y - 0.34)
                group.add(when, label)
                if has:
                    group.add(
                        Paragraph(
                            e.detail,
                            SMALL,
                            width,
                            max_height=room - label.block_height - 0.12,
                            color=QUIET,
                            min_size=0.2,
                        ).place(tx, y - 0.34 - label.block_height - 0.24)
                    )
            else:
                size = min(BODY, row * 0.44)
                when = Label(e.when, size * 0.8, color_of(e.role), "BOLD", max_width=1.6).place(tx, y, "left")
                label = Label(e.label, size, TEXT, "MEDIUM", max_width=width - 1.75).place(
                    tx + 1.75, y, "left"
                )
                group.add(when, label)
            events.append((dot, group, y))
        lines = []
        for i in range(1, n):
            line = Line([x, events[i - 1][2] - 0.18, 0], [x, events[i][2] + 0.18, 0]).set_stroke(EDGE, 5)
            line.layout = "line"
            lines.append(line)
        self.focus = events[-1][0]
        self.highlights = [(e.label, ev[1]) for e, ev in zip(p.events, events, strict=True)]

        def reveal(i):
            dot, group, _ = events[i]
            show = AnimationGroup(pop(dot), rise(*group))
            earlier = [dim(events[i - 1][1], 0.55)] if i else []
            if i:
                return [
                    AnimationGroup(
                        AnimationGroup(Create(lines[i - 1]), send([lines[i - 1]], p.events[i].role, 0.08)),
                        show,
                        lag_ratio=0.6,
                    ),
                    *earlier,
                ]
            return [show]

        steps = [[Cue(lambda i=i: reveal(i), 0.9, say=e.label)] for i, e in enumerate(p.events)]
        steps[0].insert(0, Cue(lambda: rise(*title.words, lag=0.06), 0.6))
        return steps


class BeforeAfter(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        b = self.body
        gap = 0.75
        h = (b.height - gap) / 2
        sides = []
        for i, (side, role) in enumerate(((p.before, "compare"), (p.after, "result"))):
            top = b.top - i * (h + gap)
            box = card(b.width, h, role, tint(role, 0.1), stroke=3).move_to([b.cx, top - h / 2, 0])
            pad = b.left + 0.35
            head = Label(side.label, BIG, color_of(role), "BOLD", max_width=2.9 if side.value else 5.4).place(
                pad, top - 0.5, "left"
            )
            value = (
                Label(side.value, 0.72, TEXT, "BOLD", max_width=2.3).place(
                    b.right - 0.35, top - 0.52, "right"
                )
                if side.value
                else VGroup()
            )
            m = len(side.points)
            space = h - 1.2
            slot = space / m
            points = VGroup()
            for j, text in enumerate(side.points):
                para = Paragraph(text, 0.44, b.width - 1.4, max_height=slot - 0.08, max_lines=2, min_size=0.2)
                mid = top - 1.02 - slot * (j + 0.5)
                para.place(pad + 0.6, mid + para.block_height / 2)
                mark = cross_mark("compare") if i == 0 else check_mark("result")
                points.add(
                    VGroup(
                        mark.move_to([pad + 0.16, mid + para.block_height / 2 - 0.727 * para.size / 2, 0]),
                        para,
                    )
                )
            sides.append((box, head, value, points))
        down = arrow(
            sides[0][0].get_bottom() + DOWN * 0.08, sides[1][0].get_top() + UP * 0.06, "result", 5, tip=0.24
        )
        self.focus = sides[1][1]
        self.highlights = [
            *[
                (t, m)
                for s, side in zip(sides, (p.before, p.after), strict=True)
                for t, m in zip(side.points, s[3], strict=True)
            ],
        ]

        def open_(i):
            box, head, value, _ = sides[i]
            return [FadeIn(box, shift=UP * 0.15), rise(head, value)]

        first = [
            Cue(lambda: AnimationGroup(rise(*title.words, lag=0.06), *open_(0)), 0.9),
            *[
                Cue(lambda m=m: rise(m), 0.5, say=t)
                for t, m in zip(p.before.points, sides[0][3], strict=True)
            ],
        ]
        old = VGroup(*[x for x in sides[0]])
        sides[0][0].keep_solid = True
        second = [
            Cue(
                lambda: [dim(old, 0.45), Create(down.path), FadeIn(down.head), *open_(1)],
                0.9,
            ),
            *[Cue(lambda m=m: rise(m), 0.5, say=t) for t, m in zip(p.after.points, sides[1][3], strict=True)],
        ]
        return [first, second]


class KeyNumber(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        b = self.body
        low = VGroup()
        y = b.bottom
        if p.points:
            paras = [Paragraph(t, 0.44, b.width - 0.55, max_lines=2, max_height=1.1) for t in p.points]
            total = sum(q.block_height for q in paras) + 0.38 * (len(paras) - 1)
            at = y + total + 0.05
            for q in paras:
                q.place(b.left + 0.55, at)
                mark = check_mark("result", 0.26).move_to([b.left + 0.17, at - 0.727 * q.size / 2, 0])
                low.add(VGroup(mark, q))
                at -= q.block_height + 0.38
            y += total + 0.55
        bars = []
        if p.compare:
            peak = max(abs(p.value), abs(p.compare.value)) or 1
            for value, name, role in (
                (p.value, "this paper", "result"),
                (p.compare.value, p.compare.label, "compare"),
            ):
                bw = max(0.06, (b.width - 2.1) * abs(value) / peak)
                bar = Rectangle(width=bw, height=0.34).set_fill(color_of(role), 1).set_stroke(width=0)
                bar.move_to([b.left + bw / 2, y + 0.2, 0])
                num = Label(
                    p.prefix + format_number(value, p.decimals if peak < 1e6 else None) + p.suffix,
                    BODY,
                    color_of(role),
                    "BOLD",
                    max_width=1.85,
                ).place(b.left + b.width - 2.1 + 0.2, y + 0.2, "left")
                name_mob = Label(name, SMALL, QUIET, max_width=b.width).place(b.left, y + 0.62, "left")
                bars.insert(0, (name_mob, bar, num))
                y += 1.1
            y += 0.1
        area = Box(b.left, b.right, y, b.top)
        label = Paragraph(p.label, BIG, area.width, max_height=1.25, weight="MEDIUM", align="center")
        ring_r = min((area.height - label.block_height - 0.45) / 2, area.width / 2 - 0.1, 2.35)
        ring_r = max(ring_r, 1.0)
        used = 2 * ring_r + 0.45 + label.block_height
        top = area.top - max(0, (area.height - used) * 0.35)
        cx, cy = b.cx, top - ring_r
        number = Counter(
            p.value,
            p.decimals,
            1.75,
            "result",
            prefix=p.prefix,
            suffix=p.suffix,
            anchor=(cx, cy),
            align="center",
            max_width=2 * ring_r * 0.76,
        )
        label.place(cx, top - 2 * ring_r - 0.45)
        import numpy as np

        ticks = VGroup()
        count = 60
        for i in range(count):
            angle = np.pi / 2 - 2 * np.pi * i / count
            d = np.array([np.cos(angle), np.sin(angle), 0])
            c = np.array([cx, cy, 0])
            ticks.add(Line(c + d * ring_r * 0.93, c + d * ring_r).set_stroke(EDGE, 5))
        ignore_layout(ticks)
        self.focus = number
        self.highlights = [(p.label, number), *[(t, m) for t, m in zip(p.points, low, strict=True)]]

        def count_up():
            return [
                number.count_to(p.value, 0),
                LaggedStart(*[t.animate.set_stroke(color_of("result")) for t in ticks], lag_ratio=0.04),
            ]

        steps = [
            [
                Cue(lambda: AnimationGroup(rise(*title.words, lag=0.06), FadeIn(ticks)), 0.7),
                Cue(count_up, 1.6),
                Cue(lambda: rise(*label.words, lag=0.05), 0.6),
            ]
        ]
        if bars:
            steps.append(
                [Cue(lambda r=r: [rise(r[0]), GrowFromEdge(r[1], LEFT), FadeIn(r[2])], 0.9) for r in bars]
            )
        for text, m in zip(p.points, low, strict=True):
            steps.append([Cue(lambda m=m: rise(m), 0.7, say=text), Cue(lambda: breathe(number, 1.06), 0.7)])
        return steps


class GridOfItems(TemplateScene):
    def build(self):
        p = self.p
        title = self.make_title(p.title)
        b = self.body
        n = len(p.items)
        cols = 1 if n <= 4 else 2
        rows = -(-n // cols)
        gap = 0.28
        w = (b.width - gap * (cols - 1)) / cols
        h = min(1.75 if cols == 1 else 1.6, (b.height - gap * (rows - 1)) / rows)
        top = b.top - (b.height - h * rows - gap * (rows - 1)) * 0.3
        cards = []
        for i, item in enumerate(p.items):
            r, c = divmod(i, cols)
            x, y = b.left + c * (w + gap), top - r * (h + gap)
            box = card(w, h, EDGE, PANEL, stroke=2.5).move_to([x + w / 2, y - h / 2, 0])
            stripe = (
                Rectangle(width=0.12, height=h - 0.44).set_fill(color_of(item.role), 1).set_stroke(width=0)
            )
            ignore_layout(stripe.move_to([x + 0.26, y - h / 2, 0]))
            tx, tw = x + 0.52, w - 0.72
            has = bool(item.detail) and h > 0.95
            label = Paragraph(
                item.label,
                BIG if cols == 1 else 0.42,
                tw,
                max_height=h * (0.42 if has else 0.75),
                weight="BOLD",
                min_size=0.14,
            )
            parts = [label]
            if has:
                parts.append(
                    Paragraph(item.detail, SMALL, tw, max_height=h * 0.4, color=QUIET, min_size=0.14)
                )
            total = sum(q.block_height for q in parts) + 0.2 * (len(parts) - 1)
            yy = y - h / 2 + total / 2
            for q in parts:
                q.place(tx, yy)
                yy -= q.block_height + 0.2
            cards.append(VGroup(box, stripe, *parts))
        self.focus = cards[-1]
        self.cards = cards
        # Empty frames first, so the viewer sees how much is coming.
        frames = VGroup(*[c[0].copy().set_fill(opacity=0.35) for c in cards])

        def show(i):
            role = p.items[i].role
            out = [FadeIn(cards[i], shift=UP * 0.2)]
            if i:
                old = cards[i - 1][0]
                out.append(old.animate.set_stroke(EDGE, 2.5).set_fill(PANEL))
            cards[i][0].set_stroke(color_of(role), 4).set_fill(tint(role, 0.2))
            return out

        t = 0.8 if n <= 4 else 0.55
        steps = [[Cue(lambda i=i: show(i), t, say=it.label)] for i, it in enumerate(p.items)]
        steps[0].insert(0, Cue(lambda: AnimationGroup(rise(*title.words, lag=0.06), rise(*frames)), 0.7))
        return steps

    def extra(self, clock, k):
        """Light up the cards whose words are spoken, or walk through all of them."""
        items = self.p.items
        words = [
            [w for w in re.findall(r"\w+", f"{it.label} {it.detail or ''}") if len(w) > 3] for it in items
        ]
        hits = [i for i, ws in enumerate(words) if any(clock.when(w) is not None for w in ws)]
        groups = [hits] if hits and len(hits) < len(items) else [[i] for i in range(len(items))]

        def light(chosen):
            out = []
            for i, (it, c) in enumerate(zip(items, self.cards, strict=True)):
                on = i in chosen
                out.append(
                    c[0]
                    .animate.set_stroke(color_of(it.role) if on else EDGE, 4 if on else 2.5)
                    .set_fill(tint(it.role, 0.2) if on else PANEL)
                )
                if on:
                    out.append(breathe(VGroup(*c[1:]), 1.03))
            return out

        return [Cue(lambda g=g: light(g), 0.8) for g in groups]


class EndCard(TemplateScene):
    fade_out = False

    def build(self):
        p = self.p
        b = self.body
        fine = Label("AI-generated. May contain mistakes.", TINY, QUIET).place(
            b.left, b.bottom + 0.14, "left"
        )
        bottom = b.bottom + 0.6
        paper = VGroup()
        if p.paper:
            text = Paragraph(p.paper, BODY, b.width, max_lines=2, weight="MEDIUM", min_size=0.2)
            text.place(b.left, bottom + text.block_height)
            tag = Label("Read the paper", SMALL, color_of("main"), "BOLD").place(
                b.left, bottom + text.block_height + 0.36, "left"
            )
            paper = VGroup(tag, text)
            bottom += text.block_height + 1.05
        top = 5.6
        words = Paragraph(
            p.takeaway,
            0.86,
            6.8,
            max_height=(top - bottom) * (0.5 if p.limits else 0.8),
            weight="BOLD",
            leading=1.2,
            min_size=0.3,
        ).place(-3.4, top)
        lit = Paragraph(
            p.takeaway,
            words.size,
            6.8,
            weight="BOLD",
            leading=1.2,
            min_size=0.1,
            emphasis=p.emphasis,
            emphasis_color=color_of("result"),
        ).place(-3.4, top)
        pairs = [
            (a, c)
            for a, c in zip(words.words, lit.words, strict=True)
            if a.get_fill_color() != c.get_fill_color()
        ]
        self.title_mob = words
        limits = VGroup()
        head = VGroup()
        if p.limits:
            zone_top = top - words.block_height - 0.8
            room = zone_top - bottom
            head = Label(p.limits_title, BODY, color_of("compare"), "BOLD").place(
                b.left, zone_top - 0.15, "left"
            )
            slot = min(1.25, (room - 0.6) / len(p.limits))
            for i, t in enumerate(p.limits):
                q = Paragraph(t, 0.42, b.width - 0.5, max_height=slot - 0.14, max_lines=2, min_size=0.16)
                q.place(b.left + 0.5, zone_top - 0.72 - i * slot)
                dot = card(0.17, 0.17, "compare", color_of("compare"), stroke=0, radius=0.085)
                dot.move_to([b.left + 0.12, zone_top - 0.72 - i * slot - 0.727 * q.size / 2, 0])
                limits.add(VGroup(ignore_layout(dot), q))
        self.focus = words
        self.highlights = [("", words)]

        def light():
            if not pairs:
                return breathe(words, 1.02)
            return LaggedStart(*[Transform(a, c) for a, c in pairs], lag_ratio=0.15)

        steps = [[Cue(lambda: rise(*words.words, lag=0.1), 1.6), Cue(light, 0.8)]]
        for i, m in enumerate(limits):
            cue = Cue(lambda m=m: rise(m), 0.7)
            steps.append([Cue(lambda: rise(head), 0.4), cue] if i == 0 else [cue])
        steps.append([Cue(lambda: [rise(*paper), FadeIn(fine)], 0.8)])
        return steps


class PlainText(TemplateScene):
    """Each sentence in large type, word by word with the voice. Used when a scene cannot be saved."""

    def build(self):
        p = self.p
        steps = []
        old = None
        for text in p.lines:
            q = Paragraph(text, 0.72, 6.2, max_height=7.6, weight="BOLD", leading=1.25, min_size=0.3)
            q.place(-3.4, 1.2 + q.block_height / 2)
            groups = [q.words[i : i + 3] for i in range(0, len(q.words), 3)]
            cues = [Cue(lambda g=g: rise(*g, lag=0.3), 0.6, say=g[0].text) for g in groups]
            if old is not None:
                cues.insert(0, Cue(lambda o=old: FadeOut(o, shift=UP * 0.4), 0.35))
            steps.append(cues)
            old = q
        return steps
