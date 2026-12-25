"""Colours, sizes and screen zones. One place, so every scene looks like the same video.

Units are manim units: the frame is 8 wide and 14.222 high, with (0, 0) in the middle.
"""

from __future__ import annotations

from dataclasses import dataclass

FRAME_W = 8.0
FRAME_H = 8.0 * 16 / 9

BG = "#0b0e13"
PANEL = "#151a22"
PANEL_HI = "#1d2530"
EDGE = "#2c3644"
TEXT = "#eef2f7"
QUIET = "#9aa7b8"

ROLES = {
    "main": "#58a6ff",
    "compare": "#f2cc60",
    "problem": "#ff7b72",
    "result": "#56d364",
    "math": "#bc8cff",
    "quiet": "#9aa7b8",
}

FONT = "Inter"

# Text sizes, as the height of one line of type (1 em). The frame is about 390 points wide on a
# phone, so 0.27 is roughly 13 points: the smallest text we allow.
TITLE = 0.66
BIG = 0.52
BODY = 0.40
SMALL = 0.32
TINY = 0.27


@dataclass(frozen=True)
class Box:
    left: float
    right: float
    bottom: float
    top: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.top - self.bottom

    @property
    def cx(self) -> float:
        return (self.left + self.right) / 2

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


# The app draws its text over the bottom 3.4 units, and its buttons over the right 1.2 units of the
# lower half.
SAFE_BOTTOM = -FRAME_H / 2 + 3.4
BUTTONS_LEFT = FRAME_W / 2 - 1.2

TITLE_ZONE = Box(-3.4, 3.4, 4.35, 6.1)
BODY_ZONE = Box(-3.4, 2.78, SAFE_BOTTOM + 0.12, 4.1)
