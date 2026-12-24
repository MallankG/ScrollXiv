"""A pretend model that answers sensibly, a pretend renderer, and a small stand-in for the worker."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest

from scrollxiv_gen import render
from scrollxiv_gen.pipeline import fetch
from scrollxiv_gen.pipeline.config import Settings
from scrollxiv_gen.pipeline.fetch import Downloader, Throttle, fetch_paper
from scrollxiv_gen.pipeline.llm import FakeLLM, Request
from scrollxiv_gen.schema import (
    LayoutIssue,
    PaperText,
    RenderResult,
    SceneReport,
    SpokenBeat,
    TimelineEntry,
    Word,
)

FIXTURES = Path(__file__).parent / "fixtures"
PAPER_ID = "2101.00001"


NOTES = json.loads((FIXTURES / "notes.json").read_text())
DRAFT = json.loads((FIXTURES / "draft.json").read_text())


def draft() -> dict[str, Any]:
    return copy.deepcopy(DRAFT)


def data_block(request: Request, name: str) -> str:
    """What the prompt says inside <data name="...">."""
    m = re.search(rf'<data name="{name}" mark="(\w+)">\n(.*?)\n</data mark="\1">', request.user, re.S)
    assert m, f"no {name} block in the prompt"
    return m[2]


def task_of(request: Request) -> str:
    first = request.user.split("\n", 1)[0]
    starts = {
        "Read this research paper": "understand",
        "Write the script": "storyboard",
        "You check facts": "factcheck",
        "Some lines in the script": "rewrite",
        "Write the Manim code": "custom_scene",
        "One scene of a vertical": "fix_scene",
        "You look at still": "review",
        "A person reviewed": "redo",
    }
    return next(task for text, task in starts.items() if first.startswith(text))


def all_yes(request: Request) -> dict[str, Any]:
    items = json.loads(data_block(request, "items"))
    return {"items": [{"id": i["id"], "verdict": "yes", "reason": ""} for i in items]}


class Script:
    """Decides what the pretend models say. Set `answers[task]` to a value or function to change one."""

    def __init__(self) -> None:
        self.answers: dict[str, Any] = {
            "understand": NOTES,
            "storyboard": lambda _: draft(),
            "factcheck": all_yes,
            "review": lambda r: {
                "scenes": [{"id": s["id"], "ok": True} for s in json.loads(data_block(r, "scenes"))]
            },
        }
        self.models: list[tuple[str, str]] = []

    def __call__(self, model: str, request: Request) -> Any:
        task = task_of(request)
        self.models.append((task, model))
        answer = self.answers[task]
        return answer(request) if callable(answer) else answer

    def count(self, task: str) -> int:
        return sum(t == task for t, _ in self.models)


class FakeRenderer:
    """Real templates and real parameter checks, but no drawing."""

    def __init__(self) -> None:
        self.templates = render.TEMPLATES
        self.custom_guide = render.CUSTOM_GUIDE
        self.issues: Callable[[Any], list[LayoutIssue]] = lambda scene: []
        self.problem: str | None = None
        self.rendered: list[tuple[str, str]] = []  # (quality, sandbox)
        self.spoke = 0
        self.checked: list[Any] = []

    def not_ready(self, sandbox: str, voice: str) -> str | None:
        return self.problem

    def validate_params(self, template: str, params: dict[str, Any]) -> list[str]:
        return render.validate_params(template, params)

    def check_code(self, code: str) -> list[str]:
        return render.check_code(code)

    def check_scene(self, scene: Any, spoken: Any = None) -> list[LayoutIssue]:
        self.checked.append(scene)
        return self.issues(scene)

    def fallback_scene(self, scene: Any) -> Any:
        return render.fallback_scene(scene)

    def speak(self, storyboard: Any, out_dir: Path, voice: str) -> list[SpokenBeat]:
        self.spoke += 1
        out_dir.mkdir(parents=True, exist_ok=True)
        out = []
        for beat in storyboard.beats():
            words = beat.say.split()
            wav = out_dir / f"{beat.id}.wav"
            wav.write_bytes(b"RIFF" + beat.say.encode())
            timed = [Word(text=w, start=i * 0.35, end=(i + 1) * 0.35) for i, w in enumerate(words)]
            out.append(SpokenBeat(beat_id=beat.id, wav=str(wav), duration=len(words) * 0.35, words=timed))
        return out

    def render(
        self,
        storyboard: Any,
        spoken: Any,
        out_dir: Path,
        passages: PaperText | None,
        quality: str,
        sandbox: str,
    ) -> RenderResult:
        self.rendered.append((quality, sandbox))
        out_dir.mkdir(parents=True, exist_ok=True)
        body = storyboard.model_dump_json().encode()
        for name in ("video.mp4", "cover.jpg", "captions.vtt"):
            (out_dir / name).write_bytes(name.encode() + quality.encode() + body)
        timeline, at = [], 0.0
        length = {s.beat_id: s.duration for s in spoken}
        for scene in storyboard.scenes:
            for beat in scene.beats:
                sources = [p for s in beat.sources if passages and (p := passages.passage(s))]
                end = at + length[beat.id]
                timeline.append(
                    TimelineEntry(
                        beat=beat.id, scene=scene.id, start=at, end=end, say=beat.say, sources=sources
                    )
                )
                at = end
        return RenderResult(
            video=str(out_dir / "video.mp4"),
            thumbnail=str(out_dir / "cover.jpg"),
            captions=str(out_dir / "captions.vtt"),
            duration=at,
            width=1080,
            height=1920,
            timeline=timeline,
            scenes=[SceneReport(id=s.id, template=s.template) for s in storyboard.scenes],
        )

    def grab_frames(self, result: RenderResult, scene_id: str, count: int = 3) -> list[str]:
        out = []
        for n in range(count):
            path = Path(result.video).parent / f"{scene_id}-{n}.jpg"
            path.write_bytes(f"{scene_id}{n}".encode())
            out.append(str(path))
        return out


class Clock:
    """Time that only moves when someone sleeps."""

    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.t = start
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


def arxiv(overrides: dict[str, tuple[int, bytes]] | None = None) -> Callable[[httpx.Request], httpx.Response]:
    """A stand-in for arXiv and Hugging Face. Keys are parts of the address."""
    pages: dict[str, tuple[int, bytes]] = {
        "/api/query": (200, (FIXTURES / "atom.xml").read_bytes()),
        "/oai": (200, (FIXTURES / "oai.xml").read_bytes()),
        "/html/": (200, (FIXTURES / f"{PAPER_ID}.html").read_bytes()),
        "/pdf/": (404, b""),
        "/api/papers/": (404, b"{}"),
        f"huggingface.co/papers/{PAPER_ID}.md": (404, b""),
    } | (overrides or {})

    def answer(request: httpx.Request) -> httpx.Response:
        for part, (status, body) in pages.items():
            if part in str(request.url):
                return httpx.Response(status, content=body)
        raise AssertionError(f"unexpected address {request.url}")

    return answer


@pytest.fixture(autouse=True)
def own_arxiv_lock(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, request: pytest.FixtureRequest) -> None:
    if request.module.__name__.endswith("test_live"):
        return  # it asks the real arXiv, so the 3 seconds have to count between tests too
    monkeypatch.setattr(fetch, "ARXIV_LOCK", tmp_path / "home" / "arxiv.lock")


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(cache_dir=tmp_path / "cache")


@pytest.fixture
def downloader(tmp_path: Path) -> Callable[..., Downloader]:
    def build(overrides: dict[str, tuple[int, bytes]] | None = None, name: str = "dl") -> Downloader:
        throttle = Throttle(tmp_path / "arxiv.lock", sleep=lambda _: None)
        client = httpx.Client(transport=httpx.MockTransport(arxiv(overrides)))
        return Downloader(tmp_path / name, client=client, throttle=throttle, sleep=lambda _: None)

    return build


@pytest.fixture
def paper(downloader: Callable[..., Downloader]) -> PaperText:
    return fetch_paper(PAPER_ID, downloader(name="paper-fixture")).paper


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def llm(settings: Settings, script: Script, clock: Clock) -> FakeLLM:
    return FakeLLM(settings, script, now=clock.now, sleep=clock.sleep)


@pytest.fixture
def renderer() -> FakeRenderer:
    return FakeRenderer()


class StandInWorker:
    """The machine API from docs/CONTRACTS.md, in memory."""

    token = "worker-token-for-tests"

    def __init__(self) -> None:
        self.jobs: list[dict[str, Any]] = []
        self.media: dict[str, bytes] = {}
        self.videos: list[dict[str, Any]] = []
        self.fails: list[dict[str, Any]] = []
        self.beats = 0
        self.heartbeat_status = 200
        self.media_status = 200
        self.problems: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None: ...

            def _send(self, status: int, body: Any) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _error(self, status: int, message: str) -> None:
                self._send(status, {"error": {"code": "x", "message": message}})

            def _body(self) -> bytes:
                return self.rfile.read(int(self.headers["Content-Length"]))

            def do_GET(self) -> None:
                self._send(200, {"ok": True, "papers": 1, "videos": len(outer.videos)})

            def do_PUT(self) -> None:
                if "Content-Length" not in self.headers:
                    return self._error(411, "Content-Length needed")
                data = self._body()
                if not self._allowed():
                    return None
                key = self.path.removeprefix("/api/worker/media/")
                good = re.fullmatch(r"[0-9a-f]{32}\.(mp4|jpg|vtt)", key)
                if not good or hashlib.sha256(data).hexdigest()[:32] != key[:32]:
                    outer.problems.append(f"bad media key {key}")
                    return self._error(400, "bad key")
                if outer.media_status != 200:
                    return self._error(outer.media_status, "storage")
                outer.media[key] = data
                return self._send(200, {"key": key})

            def _allowed(self) -> bool:
                if self.headers.get("Authorization") == f"Bearer {outer.token}":
                    return True
                self._error(401, "wrong token")
                return False

            def do_POST(self) -> None:
                body = json.loads(self._body())
                if not self._allowed():
                    return None
                if self.path == "/api/worker/jobs/claim":
                    return self._send(200, {"job": outer.jobs.pop(0) if outer.jobs else None})
                if m := re.fullmatch(r"/api/worker/jobs/([^/]+)/(heartbeat|fail)", self.path):
                    if m[2] == "fail":
                        outer.fails.append({"job": m[1], **body})
                        return self._send(200, {"ok": True})
                    outer.beats += 1
                    return self._send(outer.heartbeat_status, {"ok": True})
                if self.path == "/api/worker/videos":
                    outer.check_video(body)
                    outer.videos.append(body)
                    return self._send(200, {"id": "v1", "status": "needs_review"})
                return self._error(404, "no such route")

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def check_video(self, v: dict[str, Any]) -> None:
        """Fields and types of VideoIn in the contract."""
        need = {
            "paper_id": str, "title": str, "takeaway": str, "video_key": str, "thumbnail_key": str,
            "captions_key": str, "duration": (int, float), "width": int, "height": int, "storyboard": dict,
            "timeline": list, "scenes": list, "model": str, "prompt_version": str,
        }  # fmt: skip
        for name, kind in need.items():
            if not isinstance(v.get(name), kind):
                self.problems.append(f"{name} is missing or has the wrong type")
        extra = set(v) - set(need) - {"job_id", "worker"}
        if extra:
            self.problems.append(f"unknown fields {extra}")
        for k in ("video_key", "thumbnail_key", "captions_key"):
            if v.get(k) not in self.media:
                self.problems.append(f"{k} was not uploaded first")
        for entry in v.get("timeline", []):
            if set(entry) != {"beat", "scene", "start", "end", "say", "sources"}:
                self.problems.append("bad timeline entry")
            if any(len(s["text"]) > 300 for s in entry["sources"]):
                self.problems.append("source text is too long")

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def worker() -> Iterator[StandInWorker]:
    w = StandInWorker()
    yield w
    w.close()
