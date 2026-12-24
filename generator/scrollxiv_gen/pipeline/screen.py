"""What a scene shows as text and numbers, so on-screen facts are checked like spoken ones."""

from __future__ import annotations

import ast
import re
from typing import Any

from ..schema import Scene

# Settings that steer the drawing and never appear as a claim.
_NOT_SHOWN = {
    "id", "source", "target", "role", "visual", "focus", "candidates", "decimals", "chunks",
    "accepted", "share", "layers", "illustrative", "all_pairs", "brief",
}  # fmt: skip
# Made-up numbers that the renderer labels "example numbers" while `illustrative` is true.
_EXAMPLES = {
    "TokenAttention": {"weights"},
    "ScoresToWeights": {"score"},
    "MatrixMultiply": {"left", "right"},
    "LowRank": {"rows", "cols", "rank"},
    "LinePlot": {"points", "x"},
}
_NUMBER_CALLS = {"Integer", "DecimalNumber", "Variable", "set_value", "Counter", "count_to"}
_GLUED = re.compile(r"^\s?(%|[kKMBT]|bn)(?![A-Za-z])")


def _number(value: float, before: str = "", after: str = "") -> str:
    shown = f"{value:.12g}"
    if "e" in shown:
        shown = f"{value:f}".rstrip("0").rstrip(".")
    after = after.strip() if _GLUED.match(after) else after
    gap = " " if after and after[0].isalpha() and not _GLUED.match(after) else ""
    return f"{before}{shown}{gap}{after}".strip()


def on_screen(scene: Scene) -> list[str]:
    """Every piece of text and every number shown as a fact, in reading order."""
    if scene.template == "Custom":
        return _from_code(scene.code or "")
    p = scene.params
    skip = set(_NOT_SHOWN)
    if p.get("illustrative", True):
        skip |= _EXAMPLES.get(scene.template, set())
    out: list[str] = []

    def walk(value: Any, key: str, unit: tuple[str, str]) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                if k not in skip:
                    walk(v, k, unit)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v, key, unit)
        elif isinstance(value, bool) or value is None:
            return
        elif isinstance(value, (int, float)):
            out.append(_number(value, *(unit if key == "value" else ("", ""))))
        elif isinstance(value, str) and value.strip():
            if scene.template == "NeuralNet" and key == "steps":
                return
            out.append(value.strip())

    unit = ("", "")
    if scene.template == "KeyNumber":
        unit = (str(p.get("prefix") or ""), str(p.get("suffix") or ""))
        p = {k: v for k, v in p.items() if k not in ("prefix", "suffix")}
    elif scene.template == "BarCompare":
        unit = ("", str(p.get("unit") or ""))
        p = {k: v for k, v in p.items() if k != "unit"}
    walk(p, "", unit)
    return out


def _from_code(code: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value.strip()
            if text and not re.fullmatch(r"s\d+(\.b\d+)?|#[0-9A-Fa-f]{3,8}", text):
                out.append(text)
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name in _NUMBER_CALLS:
                for arg in [*node.args, *(k.value for k in node.keywords if k.arg in ("number", "value"))]:
                    negative = isinstance(arg, ast.UnaryOp) and isinstance(arg.op, ast.USub)
                    arg = arg.operand if negative else arg
                    if isinstance(arg, ast.Constant) and type(arg.value) in (int, float):
                        out.append(_number(-arg.value if negative else arg.value))
    return out
