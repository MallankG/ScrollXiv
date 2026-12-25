"""Look for everything a video needs and say in plain words how to fix what is missing."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..render.sandbox import docker_problem
from .api import Api
from .config import MODELS, Settings
from .errors import PipelineError
from .llm import Ledger


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""
    needed: bool = True  # False: videos can be made without it


def _runs(*command: str) -> bool:
    try:
        return subprocess.run(command, capture_output=True, timeout=30, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _python() -> Check:
    good = sys.version_info[:2] == (3, 12)
    version = ".".join(map(str, sys.version_info[:3]))
    return Check("Python 3.12", good, f"this is {version}", "Run: uv python install 3.12, then uv sync")


def _docker() -> Check:
    if not shutil.which("docker"):
        return Check(
            "Docker", False, "not installed", "Install Docker Desktop from docker.com and open it once."
        )
    if not _runs("docker", "info"):
        return Check(
            "Docker",
            False,
            "installed but not running",
            "Open Docker Desktop and wait until it says running.",
        )
    problem = docker_problem()
    if problem:
        return Check(
            "Docker", False, problem, "Run the docker build command above from the ScrollXiv folder."
        )
    return Check("Docker", True, "running, and the rendering image is built")


def _latex() -> Check:
    found = shutil.which("latex") and shutil.which("dvisvgm")
    return Check(
        "LaTeX (only for rendering without Docker)",
        bool(found),
        "found" if found else "latex or dvisvgm is missing",
        "Formulas need it outside Docker. On a Mac: brew install --cask mactex-no-gui",
        needed=False,
    )


def _voice() -> Check:
    missing = [m for m in ("kokoro", "torch", "soundfile") if not _has(m)]
    return Check(
        "Voice (Kokoro)",
        not missing,
        "installed" if not missing else f"missing: {', '.join(missing)}",
        "Run: uv sync --extra voice   Until then, --voice fake makes a silent test video.",
    )


def _ffmpeg() -> Check:
    found = shutil.which("ffmpeg") is not None or _has("imageio_ffmpeg")
    return Check(
        "ffmpeg", found, "found" if found else "missing", "Run: uv sync   or on a Mac: brew install ffmpeg"
    )


def _space(folder: Path) -> Check:
    while not folder.exists():
        folder = folder.parent
    free = shutil.disk_usage(folder).free / 1e9
    return Check(
        "Disk space", free > 5, f"{free:.0f} GB free", "Free up at least 5 GB. Drafts and sound need room."
    )


def _keys(settings: Settings) -> list[Check]:
    out = []
    where = {
        "GEMINI_API_KEY": ("Google Gemini key", "Get a free key at aistudio.google.com/apikey", "gemini"),
        "ZAI_API_KEY": ("Z.ai key", "Get a free key at z.ai, under API keys", "zai"),
    }
    ledger = Ledger(settings.cache_dir / "model-use.json")
    for name, (label, how, provider) in where.items():
        there = settings.key(name) is not None
        detail = "not set"
        if there:
            specs = [settings.spec(m.name) for m in MODELS.values() if m.provider == provider]
            use = [f"{s.name} {ledger.used_today(s)} of {s.per_day} used today" for s in specs]
            detail = "set; " + ", ".join(use)
        fix = f"{how}, then put {name}=... in generator/.env. Do not add billing to that account."
        if name == "ZAI_API_KEY":
            fix += " Without it there are fewer free requests a day and no backup models."
        out.append(Check(label, there, detail, fix, needed=name == "GEMINI_API_KEY"))
    return out


def _api(settings: Settings, connect: Callable[[], Api] | None) -> list[Check]:
    if not settings.api:
        fix = (
            "Put SCROLLXIV_API=https://your-worker-address in generator/.env. Only publish and work need it."
        )
        return [Check("ScrollXiv address", False, "not set", fix, needed=False)]
    out = []
    try:
        api = connect() if connect else Api(settings.api, settings.key("WORKER_TOKEN"))
        state = api.health()
        out.append(
            Check("ScrollXiv address", True, f"answers, {state.get('videos', '?')} videos", needed=False)
        )
    except PipelineError as error:
        fix = "Check the address, your internet connection, and that the worker is deployed."
        out.append(Check("ScrollXiv address", False, str(error), fix, needed=False))
    token = settings.key("WORKER_TOKEN") is not None
    fix = "Put WORKER_TOKEN=... in generator/.env, the same value as the secret in Cloudflare."
    out.append(Check("Worker token", token, "set" if token else "not set", fix, needed=False))
    return out


def examine(settings: Settings, out: Path, connect: Callable[[], Api] | None = None) -> list[Check]:
    return [
        _python(),
        _docker(),
        _ffmpeg(),
        _voice(),
        _latex(),
        _space(out.resolve()),
        *_keys(settings),
        *_api(settings, connect),
    ]


def tell(checks: list[Check], say: Callable[[str], None]) -> bool:
    """Print the list. True when a video can be made."""
    for c in checks:
        mark = "ok  " if c.ok else "FIX " if c.needed else "note"
        say(f"{mark} {c.name}: {c.detail}")
        if not c.ok and c.fix:
            say(f"       {c.fix}")
    ready = all(c.ok for c in checks if c.needed)
    say("")
    say("Ready to make videos." if ready else "Fix the lines marked FIX, then run this again.")
    return ready
