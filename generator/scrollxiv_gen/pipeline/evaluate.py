"""Numbers we can measure without a person, for the 20 test papers in evals/."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ..schema import PaperText
from .errors import PipelineError, QuotaExhausted
from .factcheck import code_problems
from .llm import write_atomic
from .run import Maker, VideoPackage
from .script import MAX_CUSTOM, MAX_WORDS, MIN_WORDS, count_words


class Metrics(BaseModel):
    paper_id: str
    status: str  # made, needs_person, failed, not_made
    detail: str = ""
    source: str = ""
    words: int = 0
    scenes: int = 0
    seconds: float = 0
    megabytes: float = 0
    templates: int = 0
    custom_scenes: int = 0
    plain_scenes: int = 0
    scene_fixes: int = 0
    unsupported_claims: int = 0  # found by code in the finished storyboard; must be 0
    model_calls: int = 0
    model: str = ""
    prompt_version: str = ""

    @property
    def misses(self) -> list[str]:
        """Automatic targets that this video does not meet."""
        if self.status != "made":
            return [self.status]
        out = []
        if not MIN_WORDS <= self.words <= MAX_WORDS:
            out.append("words")
        if not 5 <= self.scenes <= 7:
            out.append("scenes")
        if not 90 <= self.seconds <= 140:
            out.append("length")
        if self.unsupported_claims:
            out.append("facts")
        if self.custom_scenes > MAX_CUSTOM:
            out.append("custom")
        if self.megabytes > 15:
            out.append("size")
        return out


def measure(folder: Path) -> Metrics:
    package = VideoPackage.model_validate_json((folder / "video.json").read_text(encoding="utf-8"))
    paper = PaperText.model_validate_json((folder / "paper.json").read_text(encoding="utf-8"))
    board, result = package.storyboard, package.result
    video = Path(result.video)
    return Metrics(
        paper_id=package.paper_id,
        status="made",
        source=package.source,
        words=count_words(b.say for b in board.beats()),
        scenes=len(board.scenes),
        seconds=round(result.duration, 1),
        megabytes=round(video.stat().st_size / 1e6, 2) if video.is_file() else 0,
        templates=len({s.template for s in board.scenes}),
        custom_scenes=sum(s.template == "Custom" for s in board.scenes),
        plain_scenes=sum(s.used_fallback for s in result.scenes),
        scene_fixes=sum(s.attempts - 1 for s in result.scenes),
        unsupported_claims=sum(len(p) for p in code_problems(board, paper).values()),
        model_calls=package.model_calls,
        model=package.model,
        prompt_version=package.prompt_version,
    )


def load_papers(path: Path) -> list[dict[str, Any]]:
    try:
        papers = json.loads(path.read_text(encoding="utf-8"))["papers"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PipelineError(f"Cannot read the list of test papers at {path}.") from error
    return papers


def evaluate(
    papers: list[dict[str, Any]],
    out: Path,
    maker: Maker | None,
    say: Callable[[str], None] = print,
) -> tuple[list[Metrics], datetime | None]:
    """Make (or, without a maker, only measure) each paper. Stops cleanly at a model limit."""
    rows: list[Metrics] = []
    paused: datetime | None = None
    for paper in papers:
        paper_id = paper["id"]
        folder = out / paper_id.replace("/", "_")
        say(f"--- {paper_id} {paper['title']}")
        if maker and paused is None:
            try:
                maker.make(paper_id, out)
            except QuotaExhausted as limit:
                paused = limit.retry_at
                say(f"{limit} Run the same command again later; finished work is kept.")
            except PipelineError as error:
                status = "needs_person" if type(error).__name__ == "NeedsHuman" else "failed"
                say(str(error))
                rows.append(Metrics(paper_id=paper_id, status=status, detail=str(error)[:500]))
                continue
        try:
            rows.append(measure(folder))
        except (OSError, ValueError):
            rows.append(Metrics(paper_id=paper_id, status="not_made"))
    return rows, paused


def summary(rows: list[Metrics]) -> dict[str, Any]:
    made = [r for r in rows if r.status == "made"]
    scenes = sum(r.scenes for r in made)
    plain = sum(r.plain_scenes for r in made)
    return {
        "papers": len(rows),
        "made": len(made),
        "need_a_person": sum(r.status == "needs_person" for r in rows),
        "failed": sum(r.status == "failed" for r in rows),
        "met_every_automatic_target": sum(not r.misses for r in made),
        "unsupported_claims": sum(r.unsupported_claims for r in made),
        "plain_scene_share": round(plain / scenes, 3) if scenes else None,  # target: under 0.15
        "model_calls_per_video": round(sum(r.model_calls for r in made) / len(made), 1) if made else None,
    }


def report(rows: list[Metrics], path: Path) -> str:
    """Write the results file and return a table for the screen."""
    body = {
        "date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": summary(rows),
        "videos": [r.model_dump() | {"misses": r.misses} for r in rows],
    }
    write_atomic(path, json.dumps(body, indent=1, ensure_ascii=False))
    names = ("words", "scenes", "secs", "plain", "fixes", "calls")
    head = f"{'paper':<14}{'status':<14}" + "".join(f"{n:>7}" for n in names) + "  misses"
    lines = [head, "-" * len(head)]
    for r in rows:
        lines.append(
            f"{r.paper_id:<14}{r.status:<14}{r.words:>7}{r.scenes:>7}{r.seconds:>7.0f}"
            f"{r.plain_scenes:>7}{r.scene_fixes:>7}{r.model_calls:>7}  {', '.join(r.misses)}"
        )
    lines += ["", *(f"{k.replace('_', ' ')}: {v}" for k, v in summary(rows).items())]
    return "\n".join(lines)
