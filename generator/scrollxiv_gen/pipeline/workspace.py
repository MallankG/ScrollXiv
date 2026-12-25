"""One folder per video. Every finished step is a file, so a stopped run goes on where it was."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .llm import write_atomic


def fingerprint(*parts: Any) -> str:
    def plain(value: Any) -> Any:
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        return sorted(value) if isinstance(value, (set, frozenset)) else str(value)

    text = json.dumps(parts, default=plain, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:20]


class Workspace:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        return self.folder / name

    def step[T: BaseModel](
        self,
        name: str,
        key: str,
        shape: type[T],
        run: Callable[[], T],
        *,
        still_good: Callable[[T], bool] = lambda _: True,
    ) -> tuple[T, bool]:
        """The saved result if its inputs have not changed, or a new one. Second value: was it saved."""
        path = self.path(f"steps/{name}.json")
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved["key"] == key:
                value = shape.model_validate(saved["result"])
                if still_good(value):
                    return value, True
        except (OSError, ValueError, KeyError, TypeError):
            pass
        value = run()
        body = {"key": key, "result": value.model_dump(mode="json")}
        write_atomic(path, json.dumps(body, ensure_ascii=False, indent=1))
        return value, False

    def save(self, name: str, value: BaseModel) -> Path:
        path = self.path(name)
        write_atomic(path, value.model_dump_json(indent=1))
        return path
