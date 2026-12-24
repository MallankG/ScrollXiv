"""The only file that talks to language models.

Rules it enforces: free models only, counted limits that survive restarts, answers checked against
a fixed shape, and keys that never reach a log, an error message or the cache.
"""

from __future__ import annotations

import base64
import contextlib
import fcntl
import hashlib
import json
import os
import re
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ValidationError

from .config import MODELS, ModelSpec, Settings
from .errors import ConfigError, ModelError, QuotaExhausted

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
ZAI_URL = "https://api.z.ai/api/paas/v4"
LONGEST_WAIT = 75.0  # seconds we wait for a per-minute limit before trying the next model
REPAIRS = 2


@dataclass(frozen=True)
class Image:
    label: str
    data: bytes
    mime: str = "image/jpeg"


@dataclass(frozen=True)
class Request:
    system: str
    user: str
    images: tuple[Image, ...] = ()
    max_tokens: int = 8000
    temperature: float = 0.4


@dataclass(frozen=True)
class Reply:
    text: str
    cut_off: bool = False


class RateLimited(Exception):
    """`seconds` until it may work again, or None for "the daily allowance is gone"."""

    def __init__(self, seconds: float | None, detail: str = "") -> None:
        self.seconds = seconds
        super().__init__(detail)


class Refused(Exception):
    """This model will not work now, and asking again will not help (bad key, bad request)."""


class Hiccup(Exception):
    """A timeout or server error. Worth another try."""


class Provider(Protocol):
    def send(self, model: str, request: Request) -> Reply: ...


# --- real providers --------------------------------------------------------


class _Http:
    def __init__(self, key: str, client: httpx.Client | None = None) -> None:
        self._key = key
        self._client = client or httpx.Client(timeout=httpx.Timeout(300, connect=15), follow_redirects=False)

    def __repr__(self) -> str:
        return f"<{type(self).__name__}>"

    def _hide(self, text: str) -> str:
        return text.replace(self._key, "[key]")[:300]

    def _post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> httpx.Response:
        try:
            return self._client.post(url, headers=headers, json=body)
        except httpx.HTTPError as error:
            raise Hiccup(self._hide(f"{type(error).__name__}: {error}")) from None

    def _json(self, response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            if response.status_code == 429 or 400 <= response.status_code < 500:
                return {}
            raise Hiccup(f"HTTP {response.status_code} without a readable answer")
        return data


class Gemini(_Http):
    def send(self, model: str, request: Request) -> Reply:
        parts: list[dict[str, Any]] = [{"text": request.user}]
        for image in request.images:
            parts.append({"text": image.label})
            data = base64.b64encode(image.data).decode()
            parts.append({"inlineData": {"mimeType": image.mime, "data": data}})
        response = self._post(
            f"{GEMINI_URL}/models/{model}:generateContent",
            {"x-goog-api-key": self._key},
            {
                "systemInstruction": {"parts": [{"text": request.system}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "maxOutputTokens": request.max_tokens,
                    "temperature": request.temperature,
                },
            },
        )
        data = self._json(response)
        if response.status_code != 200:
            self._fail(response, data)
        candidates = data.get("candidates") or []
        if not candidates:
            return Reply("")  # blocked by a filter; treated as an unusable answer
        first = candidates[0]
        parts = (first.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return Reply(text, cut_off=first.get("finishReason") == "MAX_TOKENS")

    def _fail(self, response: httpx.Response, data: dict[str, Any]) -> None:
        error = data.get("error") if isinstance(data.get("error"), dict) else {}
        message = self._hide(str(error.get("message", "")))
        code = response.status_code
        if code == 429:
            seconds, daily = 60.0, False
            for detail in error.get("details") or []:
                if not isinstance(detail, dict):
                    continue
                for violation in detail.get("violations") or []:
                    daily = daily or "PerDay" in str(violation.get("quotaId", ""))
                delay = re.fullmatch(r"([\d.]+)s", str(detail.get("retryDelay", "")))
                if delay:
                    seconds = max(float(delay[1]), 1.0)
            raise RateLimited(None if daily or "limit: 0" in message else seconds, message)
        if code in (408, 500, 502, 503, 504):
            raise Hiccup(f"HTTP {code} {message}")
        raise Refused(f"HTTP {code} {message}")


class Zai(_Http):
    # From Z.ai's published error list: no balance, and usage limits with a fixed reset.
    _USED_UP = frozenset({"1113", "1308", "1310", "1316", "1321"})

    def send(self, model: str, request: Request) -> Reply:
        user: str | list[dict[str, Any]] = request.user
        if request.images:
            user = [{"type": "text", "text": request.user}]
            for image in request.images:
                data = base64.b64encode(image.data).decode()
                user.append({"type": "text", "text": image.label})
                user.append({"type": "image_url", "image_url": {"url": f"data:{image.mime};base64,{data}"}})
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": request.system}, {"role": "user", "content": user}],
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "thinking": {"type": "disabled"},
            "stream": False,
        }
        if not request.images:
            body["response_format"] = {"type": "json_object"}
        response = self._post(f"{ZAI_URL}/chat/completions", {"Authorization": f"Bearer {self._key}"}, body)
        data = self._json(response)
        error = data.get("error")
        if response.status_code != 200 or error:
            self._fail(response, error if isinstance(error, dict) else {})
        choices = data.get("choices") or []
        if not choices:
            return Reply("")
        content = (choices[0].get("message") or {}).get("content") or ""
        return Reply(str(content), cut_off=choices[0].get("finish_reason") == "length")

    def _fail(self, response: httpx.Response, error: dict[str, Any]) -> None:
        number = str(error.get("code", ""))
        message = self._hide(f"{number} {error.get('message', '')}".strip())
        if number in self._USED_UP:
            raise RateLimited(None, message)
        if response.status_code == 429 or number in ("1302", "1303", "1305"):
            after = response.headers.get("retry-after", "")
            raise RateLimited(max(float(after), 1.0) if after.isdigit() else 30.0, message)
        if response.status_code >= 500 or response.status_code == 408:
            raise Hiccup(f"HTTP {response.status_code} {message}")
        raise Refused(f"HTTP {response.status_code} {message}")


# --- counting --------------------------------------------------------------


class Ledger:
    """How many requests each model has had. Kept in one file, shared by every run on this computer."""

    def __init__(self, path: Path, now: Callable[[], float] = time.time) -> None:
        self.path = path
        self._now = now

    @contextlib.contextmanager
    def _open(self) -> Iterator[dict[str, Any]]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix(".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                data = json.loads(self.path.read_text())
            except FileNotFoundError:
                data = {}
            except ValueError:
                # Damaged file: keep it for inspection and start again.
                self.path.replace(self.path.with_suffix(".broken"))
                data = {}
            yield data
            write_atomic(self.path, json.dumps(data, indent=1))

    def _entry(self, data: dict[str, Any], spec: ModelSpec) -> tuple[dict[str, Any], float, float]:
        now = self._now()
        local = datetime.fromtimestamp(now, ZoneInfo(spec.day_starts))
        tomorrow = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), local.tzinfo)
        entry = data.setdefault(spec.name, {})
        if entry.get("day") != str(local.date()):
            entry.update(day=str(local.date()), used=0)
        entry["recent"] = [t for t in entry.get("recent", []) if now - 60 < t <= now]
        return entry, now, tomorrow.timestamp()

    def take(self, spec: ModelSpec) -> float:
        """Count one request now and return 0, or return the seconds until one is allowed."""
        with self._open() as data:
            entry, now, tomorrow = self._entry(data, spec)
            wait = max(0.0, entry.get("blocked_until", 0) - now)
            if entry["used"] >= spec.per_day:
                wait = max(wait, tomorrow - now)
            if len(entry["recent"]) >= spec.per_minute:
                wait = max(wait, entry["recent"][-spec.per_minute] + 60 - now)
            if wait <= 0:
                entry["used"] += 1
                entry["recent"].append(now)
            return wait

    def block(self, spec: ModelSpec, seconds: float | None) -> None:
        """The company said stop: for `seconds`, or until its day ends."""
        with self._open() as data:
            entry, now, tomorrow = self._entry(data, spec)
            entry["blocked_until"] = tomorrow if seconds is None else now + seconds

    def used_today(self, spec: ModelSpec) -> int:
        with self._open() as data:
            return self._entry(data, spec)[0]["used"]


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


# --- reading answers -------------------------------------------------------

# LaTeX commands whose first letter is also a JSON escape, so "\frac" would silently become a form feed.
_TEX = re.compile(
    r"(?:f(?:rac|orall|lat|rown)|t(?:imes|heta|au|ext(?:bf|it|rm|sf|tt)?|ilde|op|an|anh|o|riangle|frac|herefore)|"
    r"b(?:eta|ar|egin|ig[lrg]?|oldsymbol|inom|mod|f|m|ot|ullet|ecause)|n(?:abla|eq|ot|otin|u|e|orm|mid)|"
    r"r(?:ight(?:arrow)?|ho|angle|m|ceil|floor|vert)|u(?:psilon|parrow|nderset|nderbrace|nderline))"
    r"(?![a-zA-Z])"
)


def _fix_escapes(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        if text[i] != "\\":
            out.append(text[i])
            i += 1
            continue
        follow = text[i + 1 : i + 2]
        if follow and follow in '"\\/':
            out.append(text[i : i + 2])
            i += 2
            continue
        rest = text[i + 1 : i + 20]
        unicode_escape = re.match(r"u[0-9a-fA-F]{4}", rest)
        plain = follow in tuple("bfnrt") and not _TEX.match(rest)
        out.append("\\" if unicode_escape or plain else "\\\\")
        i += 1
    return "".join(out)


def parse_json(text: str) -> Any:
    """JSON from a model answer, forgiving code fences, talk around it and single LaTeX backslashes."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("there is no JSON object in the answer")
    body = _fix_escapes(text[start : end + 1])
    return json.loads(body, strict=False)


@dataclass
class Problems:
    """What is wrong with an answer. `hard` ones are never accepted; `soft` ones are after repairs."""

    hard: list[str] = field(default_factory=list)
    soft: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.hard or self.soft)


@dataclass(frozen=True)
class Answer[T: BaseModel]:
    value: T
    model: str
    cached: bool
    warnings: tuple[str, ...] = ()


# --- the client ------------------------------------------------------------


class LLM:
    def __init__(
        self,
        settings: Settings,
        providers: dict[str, Provider] | None = None,
        *,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = lambda _: None,
    ) -> None:
        self.settings = settings
        if providers is None:
            providers = {}
            if key := settings.key("GEMINI_API_KEY"):
                providers["gemini"] = Gemini(key)
            if key := settings.key("ZAI_API_KEY"):
                providers["zai"] = Zai(key)
        self.providers = providers
        self.ledger = Ledger(settings.cache_dir / "model-use.json", now)
        self.cache = settings.cache_dir / "answers"
        self._now, self._sleep, self.say = now, sleep, say
        self.calls: Counter[tuple[str, str]] = Counter()  # (task, model) -> requests sent
        self.cache_hits = 0

    @property
    def call_count(self) -> int:
        return sum(self.calls.values())

    def ask[T: BaseModel](
        self,
        task: str,
        version: str,
        request: Request,
        shape: type[T],
        *,
        check: Callable[[T], Problems] = lambda _: Problems(),
        exclude: Collection[str] = (),
    ) -> Answer[T]:
        """One checked answer from the first free model that can give it."""
        route = self.settings.routes[task]
        for model in route:
            if model not in MODELS:  # also guards settings built in code
                raise ConfigError(f"'{model}' is not on the list of free models.")
        models = [m for m in route if m not in exclude]
        for model in models:
            if hit := self._read_cache(self._cache_path(task, version, request, model), shape, check):
                self.cache_hits += 1
                return Answer(hit, model, cached=True)
        ready = [m for m in models if MODELS[m].provider in self.providers]
        if not ready:
            raise ConfigError(self._no_model(task, models, exclude))

        waits: list[float] = []
        failures: list[str] = []
        for model in ready:
            spec = self.settings.spec(model)
            try:
                value, warnings = self._ask_model(task, spec, request, shape, check)
            except RateLimited as limit:
                waits.append(limit.seconds or 0.0)
                self.say(f"{model} is at its free limit")
                continue
            except (Refused, Hiccup, ValueError) as error:
                failures.append(f"{model}: {error}")
                self.say(f"{model} did not work: {error}")
                continue
            path = self._cache_path(task, version, request, model)
            write_atomic(path, value.model_dump_json())
            return Answer(value, model, cached=False, warnings=tuple(warnings))
        if waits:
            at = datetime.fromtimestamp(self._now() + max(min(waits), 60), UTC)
            raise QuotaExhausted(at, task)
        raise ModelError(f"No free model could do '{task}'. " + " | ".join(failures))

    # one model, with waiting, retries and repairs
    def _ask_model[T: BaseModel](
        self, task: str, spec: ModelSpec, request: Request, shape: type[T], check: Callable[[T], Problems]
    ) -> tuple[T, list[str]]:
        current = request
        for attempt in range(REPAIRS + 1):
            reply = self._send(task, spec, current)
            value, problems = self._read(reply, shape, check)
            if value is not None and (not problems or (attempt == REPAIRS and not problems.hard)):
                return value, problems.soft
            listed = "\n".join(f"- {p}" for p in [*problems.hard, *problems.soft][:25])
            if attempt == REPAIRS:
                break
            count = len(problems.hard) + len(problems.soft)
            self.say(f"asking {spec.name} to repair its answer ({count} problems)")
            current = Request(
                request.system,
                f"{request.user}\n\nYour last answer was:\n{reply.text[:40000]}\n\n"
                f"It has these problems:\n{listed}\n\nAnswer again with the whole corrected JSON object.",
                request.images,
                request.max_tokens,
                request.temperature,
            )
        raise ValueError(f"the answer was still wrong after {REPAIRS} repairs: {listed[:600]}")

    @staticmethod
    def _read[T: BaseModel](
        reply: Reply, shape: type[T], check: Callable[[T], Problems]
    ) -> tuple[T | None, Problems]:
        if not reply.text.strip():
            return None, Problems(["the answer was empty"])
        try:
            value = shape.model_validate(parse_json(reply.text))
        except ValidationError as error:
            lines = [f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in error.errors()]
            return None, Problems(lines)
        except ValueError as error:
            hint = " (it was cut off, so write less)" if reply.cut_off else ""
            return None, Problems([f"the answer is not valid JSON{hint}: {error}"])
        return value, check(value)

    def _send(self, task: str, spec: ModelSpec, request: Request) -> Reply:
        hiccups = limits = 0
        while True:
            wait = self.ledger.take(spec)
            if wait > LONGEST_WAIT:
                raise RateLimited(wait)
            if wait > 0:
                self.say(f"waiting {wait:.0f} seconds for {spec.name}'s per-minute limit")
                self._sleep(wait + 0.1)
                continue
            self.calls[task, spec.name] += 1
            try:
                return self.providers[spec.provider].send(spec.name, request)
            except RateLimited as limit:
                limits += 1
                seconds = limit.seconds
                if seconds is not None and limits >= 3:
                    seconds = max(seconds, 900.0)  # it keeps saying no: leave it alone for a while
                self.ledger.block(spec, seconds)
            except Hiccup as error:
                hiccups += 1
                if hiccups >= 3:
                    raise
                self.say(f"{spec.name} had a hiccup, trying again ({error})")
                self._sleep(4.0**hiccups)

    def _no_model(self, task: str, models: list[str], exclude: Collection[str]) -> str:
        names = {"gemini": "GEMINI_API_KEY", "zai": "ZAI_API_KEY"}
        needed = sorted({names[MODELS[m].provider] for m in models})
        if not needed:
            return f"No model is left for '{task}': it must differ from {', '.join(sorted(exclude))}."
        why = " The model that checks facts must differ from the one that wrote them." if exclude else ""
        return f"'{task}' needs {' or '.join(needed)}. Both keys are free.{why}"

    # --- cache ---

    def _cache_path(self, task: str, version: str, request: Request, model: str) -> Path:
        images = [[i.label, i.mime, hashlib.sha256(i.data).hexdigest()] for i in request.images]
        settings = [request.max_tokens, request.temperature]
        parts = [task, version, model, request.system, request.user, images, settings]
        digest = hashlib.sha256(json.dumps(parts).encode()).hexdigest()
        return self.cache / digest[:2] / f"{digest}.json"

    @staticmethod
    def _read_cache[T: BaseModel](path: Path, shape: type[T], check: Callable[[T], Problems]) -> T | None:
        try:
            value = shape.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return None if check(value).hard else value


# --- for tests -------------------------------------------------------------


class FakeProvider:
    """Answers from `handler(model, request)`, which returns text or a dict, or raises."""

    def __init__(self, handler: Callable[[str, Request], Any]) -> None:
        self.handler = handler
        self.sent: list[tuple[str, Request]] = []

    def send(self, model: str, request: Request) -> Reply:
        self.sent.append((model, request))
        answer = self.handler(model, request)
        if isinstance(answer, Reply):
            return answer
        return Reply(answer if isinstance(answer, str) else json.dumps(answer))


class FakeLLM(LLM):
    """The real client, with its real limits, cache and checks, but no network."""

    def __init__(self, settings: Settings, handler: Callable[[str, Request], Any], **options: Any) -> None:
        fake = FakeProvider(handler)
        super().__init__(settings, {"gemini": fake, "zai": fake}, **options)
        self.sent: Sequence[tuple[str, Request]] = fake.sent
