"""Client for the ScrollXiv worker: jobs, uploads, finished videos."""

from __future__ import annotations

import contextlib
import hashlib
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from .errors import ApiError, ConfigError, LeaseLost, PipelineError
from .excerpt import excerpt
from .run import VideoPackage

LEASE_SECONDS = 900


class Api:
    def __init__(
        self,
        base: str,
        token: str | None,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        parts = urlsplit(base)
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ConfigError(
                f"'{base}' is not a web address. It should look like https://scrollxiv.example.workers.dev"
            )
        if parts.scheme == "http" and not local:
            raise ConfigError(
                "The API address must start with https://, because a secret token is sent to it."
            )
        self.base = base.rstrip("/")
        self._token = token
        self._sleep = sleep
        # No redirects: the token must never follow one to another site.
        self._client = client or httpx.Client(timeout=httpx.Timeout(120, connect=15), follow_redirects=False)

    def __repr__(self) -> str:
        return f"<Api {self.base}>"

    def health(self) -> dict[str, Any]:
        return self._call("GET", "/api/health", secret=False, tries=1)

    def claim(self, worker: str, lease_seconds: int = LEASE_SECONDS) -> dict[str, Any] | None:
        body = {"worker": worker, "lease_seconds": lease_seconds}
        return self._call("POST", "/api/worker/jobs/claim", json=body).get("job")

    def heartbeat(self, job_id: str, worker: str, lease_seconds: int = LEASE_SECONDS) -> None:
        body = {"worker": worker, "lease_seconds": lease_seconds}
        self._call("POST", f"/api/worker/jobs/{quote(job_id, safe='')}/heartbeat", json=body, tries=1)

    def fail(
        self, job_id: str, worker: str, error: str, retry_at: datetime | None = None, permanent: bool = False
    ) -> None:
        body: dict[str, Any] = {"worker": worker, "error": error[:1000]}
        if retry_at:
            body["retry_at"] = retry_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if permanent:
            body["permanent"] = True
        self._call("POST", f"/api/worker/jobs/{quote(job_id, safe='')}/fail", json=body)

    def upload(self, path: Path) -> str:
        """Send a file under a name made from its content, so sending it twice is harmless."""
        data = path.read_bytes()
        suffix = path.suffix.lower().replace(".jpeg", ".jpg")
        types = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".vtt": "text/vtt"}
        if suffix not in types:
            raise PipelineError(f"{path.name} cannot be published; only mp4, jpg and vtt files can.")
        key = hashlib.sha256(data).hexdigest()[:32] + suffix
        headers = {"Content-Type": types[suffix]}
        self._call("PUT", f"/api/worker/media/{key}", content=data, headers=headers)
        return key

    def add_video(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._call("POST", "/api/worker/videos", json=body)

    def _call(
        self,
        method: str,
        path: str,
        *,
        secret: bool = True,
        tries: int = 4,
        headers: dict[str, str] | None = None,
        **body: Any,
    ) -> dict[str, Any]:
        headers = dict(headers or {})
        if secret:
            if not self._token:
                raise ConfigError(
                    "WORKER_TOKEN is not set. Copy it from your worker's secrets into generator/.env"
                )
            headers["Authorization"] = f"Bearer {self._token}"
        problem = ApiError("no answer")
        for attempt in range(tries):
            if attempt:
                self._sleep(2.0**attempt)
            try:
                r = self._client.request(method, self.base + path, headers=headers, **body)
            except httpx.HTTPError as error:
                problem = ApiError(f"Could not reach {self.base} ({type(error).__name__}).")
                continue
            if r.is_success:
                try:
                    data = r.json() if r.content else {}
                except ValueError:
                    raise ApiError(f"{self.base} did not answer with JSON. Is the address right?") from None
                return data if isinstance(data, dict) else {}
            problem = ApiError(self._reason(r), r.status_code)
            if r.status_code != 429 and (r.status_code < 500 or r.status_code == 507):
                break
        raise problem

    @staticmethod
    def _reason(r: httpx.Response) -> str:
        detail = ""
        with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):
            detail = str(r.json()["error"]["message"])[:300]
        plain = {
            401: "The worker did not accept WORKER_TOKEN. It must be the same as the secret in Cloudflare.",
            403: "The worker did not accept WORKER_TOKEN. It must be the same as the secret in Cloudflare.",
            507: "The free storage is full (8 GB). Remove old videos before publishing new ones.",
        }.get(r.status_code, f"The worker answered {r.status_code}.")
        return f"{plain} {detail}".strip()


def publish(
    api: Api,
    folder: Path,
    *,
    job_id: str | None = None,
    worker: str | None = None,
    say: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Upload the three files, then the video record."""
    path = folder / "video.json"
    if not path.is_file():
        raise PipelineError(f"{folder} has no video.json. Run 'scrollxiv-gen make' or 'render' first.")
    package = VideoPackage.model_validate_json(path.read_text(encoding="utf-8"))
    result = package.result
    keys = {}
    for name, file in (
        ("video", result.video),
        ("thumbnail", result.thumbnail),
        ("captions", result.captions),
    ):
        real = _find(folder, file)
        say(f"   uploading {name} ({real.stat().st_size / 1e6:.1f} MB)")
        keys[f"{name}_key"] = api.upload(real)
    timeline = [t.model_dump() for t in result.timeline]
    for entry in timeline:
        for source in entry["sources"]:
            source["text"] = excerpt(entry["say"], source["text"])
    body: dict[str, Any] = {
        "paper_id": package.paper_id,
        "title": package.storyboard.title,
        "takeaway": package.storyboard.takeaway,
        **keys,
        "duration": result.duration,
        "width": result.width,
        "height": result.height,
        "storyboard": package.storyboard.model_dump(),
        "timeline": timeline,
        "scenes": [s.model_dump() for s in result.scenes],
        "model": package.model,
        "prompt_version": package.prompt_version,
    }
    if job_id:
        body |= {"job_id": job_id, "worker": worker}
    answer = api.add_video(body)
    say("   sent. It waits for review unless automatic publishing is on.")
    return answer


def _find(folder: Path, name: str) -> Path:
    """Saved paths may be from another place if the folder was moved."""
    path = Path(name)
    for candidate in (path, folder / path, *sorted(folder.rglob(path.name))):
        if candidate.is_file():
            return candidate
    raise PipelineError(f"The file {name} is missing. Run the render step again.")


class Heartbeat:
    """Tells the worker every few minutes that this computer is still busy with the job."""

    def __init__(self, api: Api, job_id: str, worker: str, lease_seconds: int = LEASE_SECONDS) -> None:
        self._api, self._job, self._worker, self._lease = api, job_id, worker, lease_seconds
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread = threading.Thread(target=self._run, name="heartbeat", daemon=True)

    def __enter__(self) -> Heartbeat:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.wait(self._lease / 3):
            try:
                self._api.heartbeat(self._job, self._worker, self._lease)
            except ApiError as error:
                # Only a clear "not yours" counts. A short network break must not throw work away.
                if error.status in (404, 409, 410):
                    self._lost.set()
                    return

    def check(self) -> None:
        if self._lost.is_set():
            raise LeaseLost("Another computer took over this job, so this one stops.")
