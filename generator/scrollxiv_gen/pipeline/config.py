"""Settings from the environment and an optional .env file."""

from __future__ import annotations

import os
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import SecretStr

from .errors import ConfigError

KEY_NAMES = ("GEMINI_API_KEY", "ZAI_API_KEY", "WORKER_TOKEN", "HF_TOKEN")


@dataclass(frozen=True)
class ModelSpec:
    """A model we may use. Only free ones belong in MODELS."""

    name: str
    provider: str  # "gemini" or "zai"
    per_minute: int
    per_day: int
    day_starts: str  # time zone whose midnight resets the daily count
    vision: bool = False


# The daily and per-minute numbers are careful guesses: neither company publishes them.
# Check your own accounts and change them with SCROLLXIV_LIMITS.
MODELS: dict[str, ModelSpec] = {
    m.name: m
    for m in (
        ModelSpec("gemini-3.8-flash", "gemini", 5, 20, "America/Los_Angeles", vision=True),
        ModelSpec("gemini-3.5-flash-lite", "gemini", 10, 500, "America/Los_Angeles", vision=True),
        ModelSpec("glm-4.7-flash", "zai", 10, 500, "UTC"),
        ModelSpec("glm-4.6v-flash", "zai", 10, 500, "UTC", vision=True),
    )
}

_HARD = ("gemini-3.8-flash", "glm-4.7-flash")
_EASY = ("glm-4.7-flash", "gemini-3.5-flash-lite")
_EYES = ("glm-4.6v-flash", "gemini-3.5-flash-lite")

ROUTES: dict[str, tuple[str, ...]] = {
    "understand": _EASY,
    "storyboard": _HARD,
    "rewrite": _HARD,
    "redo": _HARD,
    "custom_scene": _HARD,
    "fix_scene": _EASY,
    "factcheck": _EASY,
    "review": _EYES,
}


@dataclass
class Settings:
    api: str | None = None
    keys: dict[str, SecretStr] = field(default_factory=dict)
    cache_dir: Path = field(default_factory=lambda: Path.home() / ".cache" / "scrollxiv")
    routes: dict[str, tuple[str, ...]] = field(default_factory=lambda: dict(ROUTES))
    limits: dict[str, tuple[int, int]] = field(default_factory=dict)  # model -> (a day, a minute)

    def key(self, name: str) -> str | None:
        value = self.keys.get(name)
        return value.get_secret_value() if value else None

    def spec(self, model: str) -> ModelSpec:
        base = MODELS[model]
        if model not in self.limits:
            return base
        day, minute = self.limits[model]
        return ModelSpec(base.name, base.provider, minute, day, base.day_starts, base.vision)

    @classmethod
    def load(cls, env: Mapping[str, str]) -> Settings:
        s = cls(api=env.get("SCROLLXIV_API") or None)
        s.keys = {k: SecretStr(env[k].strip()) for k in KEY_NAMES if env.get(k, "").strip()}
        if env.get("SCROLLXIV_CACHE"):
            s.cache_dir = Path(env["SCROLLXIV_CACHE"]).expanduser()
        for task in ROUTES:
            name = f"SCROLLXIV_MODELS_{task.upper()}"
            if env.get(name):
                s.routes[task] = _route(name, env[name], vision=task == "review")
        if env.get("SCROLLXIV_LIMITS"):
            s.limits = _limits(env["SCROLLXIV_LIMITS"])
        return s


def _known(where: str, model: str) -> str:
    if model not in MODELS:
        raise ConfigError(
            f"{where}: '{model}' is not on the list of free models ({', '.join(MODELS)}). "
            "ScrollXiv never uses paid models."
        )
    return model


def _route(name: str, text: str, vision: bool) -> tuple[str, ...]:
    models = tuple(_known(name, m.strip()) for m in text.split(",") if m.strip())
    if not models:
        raise ConfigError(f"{name} is set but names no model.")
    blind = [m for m in models if vision and not MODELS[m].vision]
    if blind:
        raise ConfigError(f"{name}: {blind[0]} cannot look at images.")
    return models


def _limits(text: str) -> dict[str, tuple[int, int]]:
    """`gemini-3.8-flash=20/5` means 20 requests a day and 5 a minute."""
    out = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        try:
            model, numbers = part.split("=")
            day, minute = (int(n) for n in numbers.split("/"))
            if day < 0 or minute < 1:
                raise ValueError
        except ValueError:
            raise ConfigError(
                f"SCROLLXIV_LIMITS: cannot read '{part}'. Write it like gemini-3.8-flash=20/5 "
                "(20 a day, 5 a minute)."
            ) from None
        out[_known("SCROLLXIV_LIMITS", model.strip())] = (day, minute)
    return out


def read_env_file(path: Path) -> dict[str, str]:
    """A plain KEY=value file. Quotes and `# comments` on their own line are understood."""
    out = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().removeprefix("export ")
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        out[name.strip()] = value.strip().strip("'\"")
    return out


def load_settings(env: MutableMapping[str, str] | None = None) -> Settings:
    """Read settings, then remove the keys from this process's environment.

    Programs we start later (renderer, LaTeX, Docker) inherit the environment and never need keys.
    """
    env = os.environ if env is None else env
    here = Path(__file__).resolve().parents[2] / ".env"
    merged = {**read_env_file(here), **read_env_file(Path.cwd() / ".env"), **env}
    settings = Settings.load(merged)
    for name in KEY_NAMES:
        env.pop(name, None)
    return settings
