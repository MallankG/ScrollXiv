"""The commands as a person types them, end to end where possible."""

import json
import re
from pathlib import Path

import pytest

from scrollxiv_gen import cli
from scrollxiv_gen.pipeline import doctor
from scrollxiv_gen.pipeline.config import Settings
from scrollxiv_gen.pipeline.evaluate import Metrics, evaluate, load_papers, measure, report, summary
from scrollxiv_gen.pipeline.llm import RateLimited
from scrollxiv_gen.pipeline.run import Maker, Options

from .conftest import PAPER_ID, Script, StandInWorker
from .test_factcheck import verdicts

ROOT = Path(__file__).parents[3]


@pytest.fixture
def typed(monkeypatch: pytest.MonkeyPatch, llm, renderer, downloader, worker: StandInWorker, tmp_path):
    """Runs a command with the pretend model, renderer and arXiv, and the local worker."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SCROLLXIV_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCROLLXIV_API", worker.url)
    for name in ("GEMINI_API_KEY", "ZAI_API_KEY", "HF_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    get = downloader()
    monkeypatch.setattr(cli, "make_llm", lambda _: llm)
    monkeypatch.setattr(cli, "make_renderer", lambda: renderer)
    monkeypatch.setattr(cli, "make_downloader", lambda _: get)

    def run(*args: str) -> int:
        monkeypatch.setenv("WORKER_TOKEN", worker.token)
        return cli.main(args)

    return run


def test_make_then_publish(typed, worker: StandInWorker, capsys) -> None:
    """The end-to-end path: paper, script, checks, video, upload, database record."""
    assert typed("make", PAPER_ID, "--voice", "fake") == 0
    out = capsys.readouterr().out
    assert "[9/9] Rendering the video (final)" in out and "Cost: 4 model calls" in out
    assert typed("publish", f"out/{PAPER_ID}") == 0
    assert worker.problems == [] and len(worker.videos) == 1 and len(worker.media) == 3
    assert worker.videos[0]["prompt_version"].startswith("p-")
    assert worker.token not in capsys.readouterr().out


def test_work_once(typed, worker: StandInWorker, capsys) -> None:
    worker.jobs = [{"id": "j9", "kind": "make_video", "paper_id": PAPER_ID, "payload": "{}"}]
    assert typed("work", "--once", "--voice", "fake", "--name", "mac") == 0
    assert worker.videos[0]["job_id"] == "j9"
    assert typed("work", "--once", "--voice", "fake") == 0
    assert "nothing to do" in capsys.readouterr().out


def test_ctrl_c_ends_cleanly(typed, worker: StandInWorker, renderer, capsys) -> None:
    def stop(*_):
        raise KeyboardInterrupt

    renderer.speak = stop
    worker.jobs = [{"id": "j9", "kind": "make_video", "paper_id": PAPER_ID, "payload": "{}"}]
    assert typed("work", "--voice", "fake") == cli.EXIT_STOPPED
    assert "saved" in capsys.readouterr().out and worker.fails


def test_render_a_storyboard_file(typed, renderer, llm, tmp_path) -> None:
    typed("make", PAPER_ID, "--voice", "fake")
    calls = llm.call_count
    folder = tmp_path / "out" / PAPER_ID
    args = ("render", str(folder / "storyboard.json"), "--passages", str(folder / "paper.json"))
    assert typed(*args, "--voice", "fake", "--quality", "draft", "--out", "hand") == 0
    video = json.loads((tmp_path / "hand" / "storyboard" / "video.json").read_text())
    assert video["result"]["timeline"][0]["sources"] and llm.call_count == calls


def test_limit_message(typed, script: Script, capsys) -> None:
    def no(_):
        raise RateLimited(None)

    script.answers["storyboard"] = no
    assert typed("make", PAPER_ID, "--voice", "fake") == cli.EXIT_LATER
    assert "Your progress is saved" in capsys.readouterr().out


def test_needs_person_message(typed, script: Script, capsys) -> None:
    script.answers["factcheck"] = verdicts(s2_b3="no")
    script.answers["rewrite"] = {
        "scenes": [{"id": "s2", "beats": [{"id": "s2.b3", "say": "Still wrong.", "sources": ["s1.p1"]}]}]
    }
    assert typed("make", PAPER_ID, "--voice", "fake") == cli.EXIT_NEEDS_PERSON
    assert "s2.b3" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "code", "message"),
    [
        (("make", "nonsense"), 1, "not an arXiv id"),
        (("render", "missing.json"), 1, "Cannot open missing.json"),
        (("publish", "."), 1, "has no video.json"),
        (("publish", ".", "--api", "http://example.com"), 2, "must start with https"),
        (("eval", "--only", "none"), 1, "No test papers match"),
    ],
)
def test_mistakes_get_plain_answers(typed, capsys, args, code: int, message: str) -> None:
    assert typed(*args) == code
    assert message in capsys.readouterr().err


def test_every_command_has_help(capsys) -> None:
    for command in ("make", "render", "publish", "work", "doctor", "eval"):
        with pytest.raises(SystemExit) as stop:
            cli.main([command, "--help"])
        assert stop.value.code == 0
    assert "Ctrl-C" in capsys.readouterr().out


# --- doctor ---


def test_doctor(typed, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        doctor, "docker_problem", lambda: "the image is missing; build it with: docker build x"
    )
    monkeypatch.setattr(doctor, "_runs", lambda *_: True)
    monkeypatch.setattr(doctor.shutil, "which", lambda _: "/bin/x")
    assert typed("doctor") == 1
    out = capsys.readouterr().out
    assert "FIX  Docker: the image is missing" in out
    assert "FIX  Google Gemini key: not set" in out and "aistudio.google.com" in out
    assert "ok   ScrollXiv address: answers" in out and "ok   Worker token: set" in out


def test_doctor_all_good() -> None:
    lines: list[str] = []
    assert doctor.tell(
        [doctor.Check("A", True, "fine"), doctor.Check("B", False, "no", "do x", False)], lines.append
    )
    assert lines == ["ok   A: fine", "note B: no", "       do x", "", "Ready to make videos."]


def test_doctor_never_shows_keys(tmp_path) -> None:
    settings = Settings.load({"GEMINI_API_KEY": "secret-1", "ZAI_API_KEY": "secret-2"})
    settings.cache_dir = tmp_path
    text = "".join(c.detail + c.fix for c in doctor.examine(settings, tmp_path))
    assert "secret" not in text.replace("the secret in Cloudflare", "").replace(
        "same value as the secret", ""
    )
    assert "gemini-3.8-flash 0 of 20 used today" in text


# --- eval ---


def test_the_twenty_papers() -> None:
    papers = load_papers(ROOT / "evals" / "papers.json")
    assert len({p["id"] for p in papers}) == 20
    assert all(p["title"] and len(p["why"]) > 30 for p in papers)
    scores = (ROOT / "evals" / "scores.csv").read_text().splitlines()
    assert [line.split(",")[0] for line in scores[1:]] == [p["id"] for p in papers]
    columns = scores[0].split(",")
    guide = (ROOT / "evals" / "scoring.md").read_text()
    for column in columns[4:]:
        assert f"`{column}`" in guide


def test_eval_command(typed, tmp_path, capsys) -> None:
    papers = tmp_path / "papers.json"
    papers.write_text(json.dumps({"papers": [{"id": PAPER_ID, "title": "T", "why": "x"}]}))
    assert typed("eval", "--papers", str(papers), "--voice", "fake") == 0
    out = capsys.readouterr().out
    assert re.search(rf"{PAPER_ID}\s+made\s+290\s+6", out)
    saved = json.loads(next((tmp_path / "out").glob("eval-*.json")).read_text())
    assert saved["summary"]["made"] == 1 and saved["summary"]["unsupported_claims"] == 0
    assert saved["videos"][0]["misses"] == []


def test_measuring_catches_a_wrong_number(llm, renderer, downloader, tmp_path) -> None:
    made = Maker(llm, renderer, downloader(), Options("fake"), lambda _: None).make(PAPER_ID, tmp_path)
    assert measure(made.folder).unsupported_claims == 0
    file = made.folder / "video.json"
    file.write_text(file.read_text().replace("twenty-eight point four", "ninety-nine"))
    got = measure(made.folder)
    assert got.unsupported_claims == 1 and "facts" in got.misses


def test_eval_pauses_at_a_limit(llm, renderer, downloader, script: Script, tmp_path) -> None:
    def no(_):
        raise RateLimited(None)

    script.answers["understand"] = no
    maker = Maker(llm, renderer, downloader(), Options("fake"), lambda _: None)
    papers = [{"id": PAPER_ID, "title": "a"}, {"id": "2101.00002", "title": "b"}]
    rows, paused = evaluate(papers, tmp_path, maker, lambda _: None)
    assert paused and [r.status for r in rows] == ["not_made", "not_made"]


def test_summary_counts(tmp_path) -> None:
    rows = [
        Metrics(
            paper_id="a", status="made", words=300, scenes=6, seconds=110, plain_scenes=3, model_calls=10
        ),
        Metrics(paper_id="b", status="needs_person"),
    ]
    s = summary(rows)
    assert (s["made"], s["need_a_person"], s["plain_scene_share"], s["model_calls_per_video"]) == (
        1,
        1,
        0.5,
        10,
    )
    assert "needs_person" in report(rows, tmp_path / "r.json")
