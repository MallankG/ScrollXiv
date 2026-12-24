"""The loop that takes jobs from the worker and turns them into videos."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..schema import Storyboard
from .api import LEASE_SECONDS, Api, Heartbeat, publish
from .errors import ApiError, ConfigError, LeaseLost, NeedsHuman, PipelineError, QuotaExhausted
from .run import Maker

IDLE_SECONDS = 60.0


class Jobs:
    def __init__(
        self,
        api: Api,
        maker: Maker,
        out: Path,
        worker: str,
        *,
        say: Callable[[str], None] = print,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        lease_seconds: int = LEASE_SECONDS,
    ) -> None:
        self.api, self.maker, self.out, self.worker = api, maker, out, worker
        self.say, self._sleep, self._now, self.lease = say, sleep, now, lease_seconds

    def run(self, once: bool = False) -> bool:
        """Work until stopped, or do at most one job. Returns False if a single job did not succeed."""
        self.maker.check_ready()
        while True:
            try:
                job = self.api.claim(self.worker, self.lease)
            except ApiError as error:
                # A wrong token will not fix itself; a network break will.
                if once or error.status in (401, 403, 404):
                    raise
                self.say(f"{error} Trying again in a minute.")
                self._sleep(IDLE_SECONDS)
                continue
            if job is None:
                if once:
                    self.say("There is nothing to do.")
                    return True
                self._sleep(IDLE_SECONDS)
                continue
            retry_at, good = self.do(job)
            if once:
                return good
            if retry_at:
                self.say(f"Resting until {retry_at:%Y-%m-%d %H:%M} UTC, when the free limits reset.")
                self._sleep(max((retry_at - self._now()).total_seconds(), IDLE_SECONDS))

    def do(self, job: dict[str, Any]) -> tuple[datetime | None, bool]:
        """One job. Returns when to go on (only after a model limit) and whether it worked."""
        job_id, kind, paper_id = str(job["id"]), job.get("kind"), str(job.get("paper_id"))
        self.say(f"Job {job_id}: {kind} for paper {paper_id}")
        try:
            with Heartbeat(self.api, job_id, self.worker, self.lease) as beat:
                folder = self._make(job, beat.check)
                beat.check()
                self.say("Publishing")
                publish(self.api, folder, job_id=job_id, worker=self.worker, say=self.say)
            return None, True
        except QuotaExhausted as limit:
            self.say(str(limit) + " Finished steps are saved.")
            self._give_back(job_id, str(limit), limit.retry_at)
            return limit.retry_at, False
        except LeaseLost as error:
            self.say(str(error))
            return None, False
        except ConfigError as error:
            # This computer is the problem, not the paper: give the job back and stop.
            self._give_back(job_id, str(error), self._now())
            raise
        except PipelineError as error:
            self.say(f"This job failed: {error}")
            # Trying again cannot fix a script that needs a person.
            self._give_back(job_id, str(error), permanent=isinstance(error, NeedsHuman))
            return None, False
        except KeyboardInterrupt:
            self.say("Stopping. The job goes back to the queue, and finished steps are saved.")
            self._give_back(job_id, "stopped by the user", self._now())
            raise
        except Exception as error:
            # One strange paper must not stop the queue. The type is enough for the log on the server.
            self.say(f"This job failed in an unexpected way: {type(error).__name__}: {error}")
            self._give_back(job_id, f"unexpected {type(error).__name__}: {error}")
            return None, False

    def _make(self, job: dict[str, Any], still_wanted: Callable[[], None]) -> Path:
        kind, paper_id = job.get("kind"), str(job["paper_id"])
        if kind == "make_video":
            return self.maker.make(paper_id, self.out, still_wanted).folder
        if kind == "redo_scene":
            payload = _as_dict(job.get("payload"), "payload")
            try:
                board = Storyboard.model_validate(_as_dict(payload.get("storyboard"), "storyboard"))
            except ValueError as error:
                raise PipelineError(f"The job's storyboard cannot be read: {str(error)[:300]}") from error
            scene, note = str(payload.get("scene", "")), str(payload.get("note") or "")
            return self.maker.redo(paper_id, board, scene, note, self.out, still_wanted).folder
        raise PipelineError(f"This version cannot do jobs of kind '{kind}'. Update the generator.")

    def _give_back(
        self, job_id: str, error: str, retry_at: datetime | None = None, permanent: bool = False
    ) -> None:
        try:
            self.api.fail(job_id, self.worker, error, retry_at, permanent)
        except PipelineError as problem:
            self.say(f"Could not tell the worker ({problem}). The job frees itself when its time runs out.")


def _as_dict(value: Any, name: str) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = None
    if not isinstance(value, dict):
        raise PipelineError(f"The job has no readable {name}.")
    return value
