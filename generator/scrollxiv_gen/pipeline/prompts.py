"""Prompt files from generator/prompts, filled in without ever expanding text from a paper."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..schema import PaperText, Passage
from .errors import ConfigError
from .llm import Request
from .untrusted import fence

TASKS = ("understand", "storyboard", "factcheck", "rewrite", "custom_scene", "fix_scene", "review", "redo")


def _folder() -> Path:
    return Path(os.environ.get("SCROLLXIV_PROMPTS") or Path(__file__).resolve().parents[2] / "prompts")


@functools.lru_cache(maxsize=64)
def _read(path: Path, _changed: int) -> str:
    return path.read_text(encoding="utf-8")


def load(name: str) -> str:
    path = _folder() / f"{name}.md"
    if not path.is_file():
        raise ConfigError(
            f"The prompt file {path} is missing. Run the generator from a full copy of the repo."
        )
    return _read(path, path.stat().st_mtime_ns)


def version(name: str) -> str:
    """Changes whenever the prompt text or the shared rules change, so old answers are not reused."""
    return hashlib.sha256((load("rules") + "\0" + load(name)).encode()).hexdigest()[:10]


def set_version() -> str:
    """One short name for all prompts together, stored with each video."""
    return "p-" + hashlib.sha256("".join(version(t) for t in TASKS).encode()).hexdigest()[:10]


def build(
    name: str, *, max_tokens: int = 8000, temperature: float = 0.4, images: Any = (), **values: str
) -> Request:
    text = load(name)
    wanted = set(re.findall(r"\{\{(\w+)\}\}", text))
    if wanted != set(values):
        raise ConfigError(f"Prompt {name}.md needs {sorted(wanted)} but got {sorted(values)}.")
    # One pass: a value that itself contains {{...}} is left alone.
    user = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], text)
    return Request(load("rules"), user, tuple(images), max_tokens, temperature)


def passages_block(name: str, passages: Iterable[Passage]) -> str:
    return fence(name, "\n\n".join(f"[{p.id}] ({p.section})\n{p.text}" for p in passages))


def paper_block(paper: PaperText, passages: Iterable[Passage]) -> str:
    return fence("title", paper.title) + "\n\n" + passages_block("paper", passages)


def json_block(name: str, value: Any) -> str:
    return fence(name, json.dumps(value, ensure_ascii=False, indent=1))
