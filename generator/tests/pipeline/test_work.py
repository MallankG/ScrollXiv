"""Publishing and the job loop, against a small local stand-in for the worker."""

import json
import threading
import time
from datetime import UTC, datetime

import httpx
import pytest

from scrollxiv_gen.pipeline.api import Api, Heartbeat, publish
from scrollxiv_gen.pipeline.errors import ApiError, ConfigError, LeaseLost, PipelineError
from scrollxiv_gen.pipeline.llm import RateLimited
from scrollxiv_gen.pipeline.run import Maker, Options
from scrollxiv_gen.pipeline.work import Jobs

from .conftest import PAPER_ID, Script, StandInWorker
from .test_factcheck import verdicts
from .test_script import REDO


@pytest.fixture
def api(worker: StandInWorker) -> Api:
    return Api(worker.url, worker.token, sleep=lambda _: None)


@pytest.fixture
def maker(llm, renderer, downloader) -> Maker:
    return Maker(llm, renderer, downloader(), Options(voice="fake"), lambda _: None)


@pytest.fixture
def jobs(api: Api, maker: Maker, tmp_path) -> Jobs:
    return Jobs(api, maker, tmp_path / "out", "mac", say=lambda _: None)


def job(kind: str = "make_video", paper_id: str = PAPER_ID, payload: object = "{}") -> dict:
    return {"id": "j1", "kind": kind, "paper_id": paper_id, "payload": payload, "attempts": 1}


# --- publish ---


def test_publish(api: Api, maker: Maker, worker: StandInWorker, tmp_path) -> None:
    folder = maker.make(PAPER_ID, tmp_path).folder
    answer = publish(api, folder, say=lambda _: None)
    assert answer["status"] == "needs_review" and worker.problems == []
    video = worker.videos[0]
    assert video["paper_id"] == PAPER_ID and "job_id" not in video
    assert worker.media[video["video_key"]] == (folder / "final" / "video.mp4").read_bytes()
    assert video["timeline"][0]["sources"][0]["id"] == "s1.p1"
    assert video["storyboard"]["title"] == video["title"]


def test_publish_twice_uses_the_same_names(api: Api, maker: Maker, worker, tmp_path) -> None:
    folder = maker.make(PAPER_ID, tmp_path).folder
    publish(api, folder, say=lambda _: None)
    publish(api, folder, say=lambda _: None)
    assert len(worker.media) == 3


def test_publish_after_moving_the_folder(api: Api, maker: Maker, worker, tmp_path) -> None:
    folder = maker.make(PAPER_ID, tmp_path / "a").folder
    moved = folder.rename(tmp_path / "moved")
    publish(api, moved, say=lambda _: None)
    assert worker.problems == [] and len(worker.videos) == 1


def test_publish_without_a_video(api: Api, tmp_path) -> None:
    with pytest.raises(PipelineError, match=r"no video\.json"):
        publish(api, tmp_path)


def test_full_storage_is_explained(api: Api, maker: Maker, worker, tmp_path) -> None:
    worker.media_status = 507
    with pytest.raises(ApiError, match="storage is full"):
        publish(api, maker.make(PAPER_ID, tmp_path).folder, say=lambda _: None)
    assert worker.videos == []


def test_wrong_token_is_explained(worker: StandInWorker) -> None:
    with pytest.raises(ApiError, match="WORKER_TOKEN") as error:
        Api(worker.url, "wrong-token").claim("mac")
    assert "wrong-token" not in str(error.value)
    with pytest.raises(ConfigError, match="WORKER_TOKEN is not set"):
        Api(worker.url, None).claim("mac")


@pytest.mark.parametrize("url", ["http://scrollxiv.example.com", "ftp://x", "scrollxiv.dev"])
def test_the_token_is_only_sent_over_https(url: str) -> None:
    with pytest.raises(ConfigError):
        Api(url, "t")


def test_short_breaks_are_retried_but_refusals_are_not() -> None:
    answers = iter([503, None, 200])
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        status = next(answers)
        if status is None:
            raise httpx.ConnectError("x")
        return httpx.Response(status, json={"job": None})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    assert Api("https://x.dev", "t", client=client, sleep=lambda _: None).claim("m") is None
    assert len(seen) == 3
    refuse = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={})))
    with pytest.raises(ApiError, match="400"):
        Api("https://x.dev", "t", client=refuse).claim("m")


# --- jobs ---


def test_one_job(jobs: Jobs, worker: StandInWorker) -> None:
    worker.jobs = [job()]
    assert jobs.run(once=True) is True
    assert worker.problems == [] and worker.fails == []
    assert worker.videos[0]["job_id"] == "j1" and worker.videos[0]["worker"] == "mac"


def test_nothing_to_do(jobs: Jobs) -> None:
    assert jobs.run(once=True) is True


@pytest.mark.parametrize("as_text", [True, False])
def test_redo_job(jobs: Jobs, maker: Maker, worker, script: Script, tmp_path, as_text: bool) -> None:
    board = maker.make(PAPER_ID, tmp_path).package.storyboard.model_dump()
    script.answers["redo"] = REDO
    payload = {"video_id": "v1", "scene": "s5", "note": "one number", "storyboard": board}
    worker.jobs = [job("redo_scene", payload=json.dumps(payload) if as_text else payload)]
    assert jobs.run(once=True) is True
    assert worker.problems == [] and worker.videos[0]["storyboard"]["scenes"][4]["template"] == "KeyNumber"


def test_model_limit_gives_the_job_back_with_a_time(jobs: Jobs, worker, script: Script) -> None:
    def no(_):
        raise RateLimited(None)

    script.answers["storyboard"] = no
    worker.jobs = [job()]
    assert jobs.run(once=True) is False
    fail = worker.fails[0]
    assert fail["job"] == "j1" and fail["worker"] == "mac"
    assert fail["retry_at"].endswith("Z") and datetime.fromisoformat(fail["retry_at"]).tzinfo


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (job(paper_id="not-an-id"), "not an arXiv id"),
        (job(kind="dance"), "cannot do jobs of kind 'dance'"),
        (job("redo_scene", payload="{}"), "no readable storyboard"),
        (job("redo_scene", payload="nonsense"), "no readable payload"),
        (job("redo_scene", payload={"storyboard": {"title": 1}}), "cannot be read"),
    ],
)
def test_bad_jobs_fail_with_a_reason(jobs: Jobs, worker, bad: dict, message: str) -> None:
    worker.jobs = [bad]
    assert jobs.run(once=True) is False
    assert message in worker.fails[0]["error"] and "retry_at" not in worker.fails[0]
    assert "permanent" not in worker.fails[0]


def test_wrong_facts_fail_the_job(jobs: Jobs, worker, script: Script) -> None:
    script.answers["factcheck"] = verdicts(s2_b3="no")
    script.answers["rewrite"] = {
        "scenes": [{"id": "s2", "beats": [{"id": "s2.b3", "say": "Still wrong.", "sources": ["s1.p1"]}]}]
    }
    worker.jobs = [job()]
    assert jobs.run(once=True) is False
    assert "person needs to look" in worker.fails[0]["error"] and worker.videos == []
    assert worker.fails[0]["permanent"] is True


def test_unexpected_errors_do_not_stop_the_queue(jobs: Jobs, worker, renderer) -> None:
    renderer.speak = lambda *_: 1 / 0
    worker.jobs = [job()]
    assert jobs.run(once=True) is False
    assert "ZeroDivisionError" in worker.fails[0]["error"]


def test_ctrl_c_gives_the_job_back(jobs: Jobs, worker, renderer) -> None:
    def stop(*_):
        raise KeyboardInterrupt

    renderer.speak = stop
    worker.jobs = [job()]
    with pytest.raises(KeyboardInterrupt):
        jobs.run()
    # A retry time means the attempt is not counted against the paper.
    assert worker.fails[0]["error"] == "stopped by the user" and worker.fails[0]["retry_at"]
    assert not any(t.name == "heartbeat" for t in threading.enumerate())


def test_a_broken_computer_does_not_take_jobs(jobs: Jobs, worker, renderer) -> None:
    renderer.problem = "Docker is not running"
    worker.jobs = [job()]
    with pytest.raises(ConfigError):
        jobs.run()
    assert len(worker.jobs) == 1


def test_a_computer_that_breaks_during_a_job_gives_it_back(jobs: Jobs, worker, renderer) -> None:
    def broken(*_):
        raise ConfigError("Docker stopped")

    renderer.speak = broken
    worker.jobs = [job()]
    with pytest.raises(ConfigError):
        jobs.run()
    assert worker.fails[0]["retry_at"]


def test_the_loop_rests_until_the_limits_reset(api, maker, worker, script: Script, tmp_path) -> None:
    def no(_):
        raise RateLimited(None)

    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        raise KeyboardInterrupt

    script.answers["understand"] = no
    worker.jobs = [job(), job()]
    now = datetime.fromtimestamp(maker.llm._now(), UTC)
    with pytest.raises(KeyboardInterrupt):
        Jobs(api, maker, tmp_path, "mac", say=lambda _: None, sleep=sleep, now=lambda: now).run()
    assert slept[0] > 60 and len(worker.jobs) == 1  # it did not take a second job


# --- heartbeat ---


def wait_for(condition) -> None:
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def test_heartbeat_runs_and_stops(api: Api, worker: StandInWorker) -> None:
    with Heartbeat(api, "j1", "mac", lease_seconds=0.06) as beat:
        wait_for(lambda: worker.beats >= 2)
        beat.check()
    count = worker.beats
    time.sleep(0.1)
    assert worker.beats == count


def test_lost_jobs_are_noticed(api: Api, worker: StandInWorker) -> None:
    worker.heartbeat_status = 409
    with Heartbeat(api, "j1", "mac", lease_seconds=0.06) as beat:
        wait_for(lambda: beat._lost.is_set())
        with pytest.raises(LeaseLost):
            beat.check()


def test_a_short_network_break_is_not_a_lost_job(api: Api, worker: StandInWorker) -> None:
    worker.heartbeat_status = 503
    with Heartbeat(api, "j1", "mac", lease_seconds=0.06) as beat:
        wait_for(lambda: worker.beats >= 2)
        beat.check()


def test_a_lost_job_is_not_published(api, maker, worker, renderer, tmp_path) -> None:
    worker.heartbeat_status = 409
    real = renderer.speak

    def slow(*args):
        wait_for(lambda: worker.beats >= 1)
        time.sleep(0.05)
        return real(*args)

    renderer.speak = slow
    worker.jobs = [job()]
    jobs = Jobs(api, maker, tmp_path, "mac", say=lambda _: None, lease_seconds=0.06)
    assert jobs.run(once=True) is False
    assert worker.videos == [] and worker.fails == []
