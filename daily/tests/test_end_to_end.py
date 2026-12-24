"""The real command against a small local server that plays Hugging Face, arXiv and the worker."""

import json
import logging
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import FIXTURES, fake_embed

from scrollxiv_daily import arxiv, cli, huggingface

TOKEN = "worker-secret-123"
FAST = {"sleep": lambda _seconds: None, "pause": 0}


class Server(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.posts, self.gets = [], []
        self.trouble = []  # replies to give before behaving
        self.refuse = set()  # paper ids the worker finds invalid
        self.refresh_status = 200
        self.sources_up = {"hf": True, "arxiv": True}
        self.url = f"http://127.0.0.1:{self.server_port}"

    def batches(self):
        return [
            body["papers"]
            for path, _, body, status in self.posts
            if path.endswith("papers") and status == 200
        ]

    def refreshes(self):
        return [p for p in self.posts if p[0] == "/api/worker/refresh"]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def reply(self, status, body=b"{}", headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, query = urlsplit(self.path).path, parse_qs(urlsplit(self.path).query)
        self.server.gets.append(self.path)
        source = path.strip("/")
        if not self.server.sources_up.get(source):
            return self.reply(404)
        if source == "arxiv":
            return self.reply(200, (FIXTURES / "arxiv.xml").read_bytes())
        name = "hf_trending.json" if "sort" in query else "hf_day.json"
        return self.reply(200, (FIXTURES / name).read_bytes())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        auth, server = self.headers.get("Authorization"), self.server
        headers = ()
        if auth != f"Bearer {TOKEN}":
            status, text = (
                401,
                json.dumps({"error": {"code": "unauthorized", "message": f"bad token {auth}"}}),
            )
        elif server.trouble:
            status, headers = server.trouble.pop(0)
            text = "{}"
        elif self.path == "/api/worker/refresh":
            status, text = server.refresh_status, "{}"
        elif self.path == "/api/worker/papers":
            bad = len(body["papers"]) > 50 or server.refuse & {p["id"] for p in body["papers"]}
            status, text = (400 if bad else 200), "{}"
        else:
            status, text = 404, "{}"
        server.posts.append((self.path, auth, body, status))
        self.reply(status, text.encode(), headers)


@pytest.fixture
def server(monkeypatch):
    with Server() as running:
        thread = threading.Thread(target=running.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setattr(huggingface, "BASE", f"{running.url}/hf")
        monkeypatch.setattr(arxiv, "BASE", f"{running.url}/arxiv")
        monkeypatch.setenv("WORKER_TOKEN", TOKEN)
        monkeypatch.setenv("HF_TOKEN", "hf-secret-456")
        yield running
        running.shutdown()
        thread.join()


def go(server, tmp_path, *more):
    args = cli.parser().parse_args(
        ["run", "--api", server.url, "--days", "1", "--cache-dir", str(tmp_path / "cache"), *more]
    )
    return cli.run(args, make_embedder=lambda: fake_embed, http_options=FAST)


def test_full_run(server, tmp_path, caplog):
    server.trouble = [(500, ()), (429, (("Retry-After", "1"),))]
    assert go(server, tmp_path) == 0

    batches = server.batches()
    ids = [p["id"] for batch in batches for p in batch]
    assert [len(b) for b in batches] == [50, 28]
    assert len(set(ids)) == 78  # 60 + 20 - 5 shared, plus 3 only on arXiv
    assert [p[3] for p in server.posts[:3]] == [500, 429, 200]  # the first batch, tried three times
    assert server.posts[0][2] == server.posts[2][2]
    assert all(auth == f"Bearer {TOKEN}" for _, auth, _, _ in server.posts)
    assert len(server.refreshes()) == 1 and server.posts[-1][0] == "/api/worker/refresh"

    paper = next(p for b in batches for p in b if p["id"] == "2612.90001")
    assert paper["version"] == 2 and paper["code_url"] == "https://github.com/example-lab/pi-tiny"
    assert paper["topics"][0] == "efficiency"
    assert paper["summary"] == (
        "We propose π₁-Tiny, a 4-bit quantization scheme that keeps the busiest experts in fast memory "
        "(Lee et al. 2025). It runs 2.5× faster than the baseline & loses only 0.4% accuracy."
    )
    assert "votes" not in paper and "featured_at" not in paper
    everything = [p for b in batches for p in b]
    assert sum("featured_at" in p for p in everything) == 73  # two trending ones were never featured
    assert all(score >= 0.8 for p in everything for _, score in p.get("similar", []))

    # The next run on the same day asks the sources nothing and embeds nothing again
    asked = len(server.gets)
    args = cli.parser().parse_args(
        ["run", "--api", server.url, "--days", "1", "--cache-dir", str(tmp_path / "cache")]
    )
    embedded = []
    assert cli.run(args, lambda: lambda texts: embedded.extend(texts) or fake_embed(texts), FAST) == 0
    assert len(server.gets) == asked
    assert len(embedded) == 14  # only the topic descriptions


@pytest.mark.parametrize(("down", "count"), [("hf", 4), ("arxiv", 75)])
def test_one_source_down_does_not_stop_the_run(server, tmp_path, down, count):
    server.sources_up[down] = False
    assert go(server, tmp_path) == 0
    assert sum(map(len, server.batches())) == count


def test_no_source_at_all_fails(server, tmp_path):
    server.sources_up = {}
    assert go(server, tmp_path) == 1
    assert server.posts == []


def test_wrong_token_fails_at_once_and_stays_out_of_the_log(server, tmp_path, monkeypatch, capfd):
    monkeypatch.setenv("WORKER_TOKEN", "wrong-secret-789")
    monkeypatch.setattr(cli, "_embedder", lambda: fake_embed)
    code = cli.main(["run", "--api", server.url, "--days", "1", "--cache-dir", str(tmp_path), "--verbose"])
    output = "".join(capfd.readouterr())
    assert code == 1 and len(server.posts) == 1
    assert "bad token" in output and "***" in output  # the server echoed the token, we hid it
    assert "wrong-secret-789" not in output and "hf-secret-456" not in output


def test_one_bad_paper_does_not_hold_back_the_others(server, tmp_path):
    server.refuse = {"2612.37874"}
    assert go(server, tmp_path) == 0
    sent = {p["id"] for b in server.batches() for p in b}
    assert len(sent) == 77 and "2612.37874" not in sent


def test_worker_down_fails(server, tmp_path):
    server.trouble = [(503, ())] * 1000
    assert go(server, tmp_path) == 1
    assert server.refreshes() == []


def test_failed_refresh_is_not_fatal(server, tmp_path):
    server.refresh_status = 500
    assert go(server, tmp_path) == 0
    assert len(server.refreshes()) == 5


def test_dry_run_sends_nothing(server, tmp_path):
    out = tmp_path / "out.json"
    assert go(server, tmp_path, "--dry-run", "--out", str(out)) == 0
    assert server.posts == []
    assert len(json.loads(out.read_text("utf-8"))["papers"]) == 78


def command(*args, **env):
    clean = {k: v for k, v in os.environ.items() if k not in ("WORKER_TOKEN", "SCROLLXIV_API")}
    return subprocess.run(
        [sys.executable, "-m", "scrollxiv_daily", *args],
        env=clean | env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_command_refuses_bad_settings():
    missing = command("run", "--api", "https://a.example")
    assert missing.returncode == 2 and "WORKER_TOKEN is not set" in missing.stderr
    insecure = command("run", "--api", "http://a.example", WORKER_TOKEN="t0ken-value")
    assert insecure.returncode == 2 and "https" in insecure.stderr and "t0ken-value" not in insecure.stderr
    assert command("run", "--days", "0").returncode == 2
    assert command("run", "--help").returncode == 0


@pytest.fixture(autouse=True)
def restore_logging():
    root = logging.getLogger()
    before = root.handlers[:], root.level
    yield
    root.handlers[:], root.level = before
