from __future__ import annotations

import pytest

from scrollxiv_gen.schema import Beat, Scene, Storyboard


@pytest.fixture(autouse=True, scope="session")
def own_cache(tmp_path_factory):
    """Never read or fill the user's cache."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SCROLLXIV_CACHE", str(tmp_path_factory.mktemp("cache")))
        yield


CUSTOM = """
from manim import *
from kit import *


class Demo(PaperScene):
    def construct(self):
        title = self.make_title("A dot moves")
        with self.beat("s2.b1"):
            self.play(rise(*title.words), run_time=0.6)
            dot = Dot([self.body.cx, 1, 0], 0.3, color=color_of("main"))
            self.play(FadeIn(dot), run_time=0.5)
"""


def make_scene(
    template="KeyNumber", number=1, says=("One number tells the story.",), params=None, code=None
) -> Scene:
    if params is None and template == "KeyNumber":
        params = {"title": "Result", "value": 28.4, "decimals": 1, "label": "points"}
    return Scene(
        id=f"s{number}",
        purpose="hook" if number == 1 else "idea",
        template=template,
        params=params or {},
        code=code,
        beats=[Beat(id=f"s{number}.b{i + 1}", say=s, sources=["abs.p1"]) for i, s in enumerate(says)],
    )


def make_board(*scenes: Scene) -> Storyboard:
    return Storyboard(
        paper_id="1234.56789", title="Test", one_idea="One idea.", takeaway="Done.", scenes=list(scenes)
    )
