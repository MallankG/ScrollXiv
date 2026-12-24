"""The scene that always works: the sentences themselves, in large type."""

from __future__ import annotations

import re

from ..schema import Scene
from .params import _CONTROL

FALLBACK_TEMPLATE = "PlainText"


def fallback_scene(scene: Scene) -> Scene:
    lines = [re.sub(r"\s+", " ", _CONTROL.sub(" ", b.say)).strip() or "…" for b in scene.beats]
    return Scene(
        id=scene.id,
        purpose=scene.purpose,
        template=FALLBACK_TEMPLATE,
        params={"lines": lines},
        beats=scene.beats,
    )
