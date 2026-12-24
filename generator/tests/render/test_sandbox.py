"""The second gate. These run hostile Python directly in the container, as if the first gate had failed."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from scrollxiv_gen.render import render_storyboard, sandbox, speak
from scrollxiv_gen.render.sandbox import SandboxError, SandboxTimeout, run_docker, run_job

from .conftest import CUSTOM, make_board, make_scene

pytestmark = pytest.mark.slow


@pytest.fixture
def inside(tmp_path):
    """Run Python code in the same container that scenes get."""
    job, out = tmp_path / "job", tmp_path / "out"
    job.mkdir()
    out.mkdir()
    (job / "job.json").write_text("{}")

    def run(code: str, timeout: float = 60):
        done = run_docker(job, out, ["python", "-c", code], timeout)
        return SimpleNamespace(
            code=done.returncode, out=done.stdout.strip(), err=done.stderr.strip(), dir=out, job=job
        )

    return run


def test_the_container_itself_works(inside):
    done = inside("import manim, numpy; print('ok')")
    assert (done.code, done.out) == (0, "ok"), done.err


@pytest.mark.parametrize("host", ["1.1.1.1", "172.17.0.1"])
def test_no_network(inside, host):
    done = inside(
        "import socket\n"
        "try:\n socket.create_connection((HOST, 443), 5); print('connected')\n"
        "except OSError as e: print('blocked', e.errno)".replace("HOST", repr(host))
    )
    assert done.out == "blocked 101"  # network is unreachable


def test_no_names_and_only_loopback(inside):
    done = inside(
        "import socket\nprint([n for _, n in socket.if_nameindex()])\n"
        "try:\n socket.getaddrinfo('example.com', 80); print('found')\nexcept OSError: print('blocked')"
    )
    assert done.out.splitlines()[-1] == "blocked"
    assert "eth0" not in done.out


def test_no_secrets_from_our_environment(inside, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-canary-123")
    monkeypatch.setenv("SCROLLXIV_TOKEN", "secret-canary-456")
    done = inside("import os, json; print(json.dumps(dict(os.environ)))")
    env = json.loads(done.out)
    assert "secret-canary" not in done.out
    assert not [k for k in env if any(w in k for w in ("KEY", "TOKEN", "SECRET", "PROXY", "proxy"))]
    done = inside(
        "import glob; print(any(b'secret-canary' in open(p,'rb').read() for p in glob.glob('/proc/[0-9]*/environ')))"
    )
    assert done.out == "False"


def test_local_scene_processes_get_no_secrets_either(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-canary-123")
    monkeypatch.setenv("SCROLLXIV_TOKEN", "x")
    for env in (sandbox._local_env(), sandbox._docker_env()):
        assert not [k for k in env if "KEY" in k or "TOKEN" in k]


def test_not_root_and_no_powers(inside):
    done = inside(
        "import os\nprint(os.getuid(), os.getgid())\n"
        "s = open('/proc/self/status').read()\n"
        "print([l.split()[1] for l in s.splitlines() if l.startswith(('CapEff', 'CapPrm', 'CapBnd', 'NoNewPrivs'))])\n"
        "try:\n os.setuid(0); print('root')\nexcept OSError: print('refused')"
    )
    user, powers, root = done.out.splitlines()
    assert "0" not in user.split()
    assert powers == "['0000000000000000', '0000000000000000', '0000000000000000', '1']"
    assert root == "refused"


def test_cannot_write_outside_its_own_folder(inside):
    done = inside(
        "for p in ('/app/scrollxiv_gen/x', '/app/scrollxiv_gen/schema.py', '/job/job.json', '/job/x', '/etc/passwd',\n"
        "          '/opt/venv/x', '/usr/bin/x', '/x', '/home/x', '/var/tmp/x', '/dev/shm/x'):\n"
        " try:\n  open(p, 'a').write('x'); print('WROTE', p)\n except OSError: pass\n"
        "open('/out/fine', 'w').write('x'); open('/tmp/fine', 'w').write('x'); print('done')"
    )
    assert done.out == "done", done.out
    assert (done.dir / "fine").exists()
    assert (done.job / "job.json").read_text() == "{}"


def test_cannot_see_our_files(inside, tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    done = inside(
        f"import os; print(os.path.exists({str(tmp_path / 'secret.txt')!r}), os.path.exists('/var/run/docker.sock'))"
    )
    assert done.out == "False False"


def test_cannot_run_a_program_it_wrote(inside):
    done = inside(
        "import os, subprocess\nopen('/tmp/a', 'w').write('#!/bin/sh\\necho ran')\nos.chmod('/tmp/a', 0o755)\n"
        "try: print(subprocess.check_output(['/tmp/a']).decode())\nexcept PermissionError: print('blocked')"
    )
    assert done.out == "blocked"


def test_a_fork_bomb_hits_the_limit(inside):
    done = inside(
        "import subprocess\nn = 0\n"
        "try:\n while n < 400: subprocess.Popen(['sleep', '20']); n += 1\n"
        "except OSError: pass\nprint(n)"
    )
    assert int(done.out) < 128


def test_memory_is_limited(inside):
    done = inside("a = bytearray(4 * 1024**3); print(len(a))")
    assert done.code != 0
    assert not done.out


def test_tex_cannot_run_programs_or_read_other_files(inside):
    done = inside(
        "import subprocess, os\nos.chdir('/tmp')\n"
        "open('a.tex', 'w').write(r'\\documentclass{article}\\begin{document}\\immediate\\write18{touch /tmp/ran}x\\end{document}')\n"
        "subprocess.run(['latex', '-interaction=batchmode', 'a.tex'], capture_output=True)\n"
        "print(os.path.exists('/tmp/a.dvi'), os.path.exists('/tmp/ran'))\n"
        "open('b.tex', 'w').write(r'\\documentclass{article}\\begin{document}\\input{/etc/passwd}\\end{document}')\n"
        "subprocess.run(['latex', '-interaction=batchmode', 'b.tex'], capture_output=True)\n"
        "print('root:' in open('b.log', errors='replace').read(), 'Emergency stop' in open('b.log', errors='replace').read())"
    )
    assert done.out.splitlines() == ["True False", "False True"], done.err


def test_the_timeout_really_kills_the_container(tmp_path, monkeypatch):
    monkeypatch.setattr(
        sandbox.uuid, "uuid4", lambda: SimpleNamespace(hex="timeouttest" + str(os.getpid()).zfill(8))
    )
    name = f"scrollxiv-{sandbox.uuid.uuid4().hex[:16]}"

    def names() -> str:
        return subprocess.check_output(["docker", "ps", "-a", "--format", "{{.Names}}"], text=True)

    seen = []

    def watch():
        for _ in range(40):
            if name in names():
                seen.append(True)
                return
            time.sleep(0.2)

    (tmp_path / "job").mkdir()
    (tmp_path / "out").mkdir()
    watcher = threading.Thread(target=watch)
    watcher.start()
    code = (
        "import signal, time\nfor s in (2, 15): signal.signal(s, signal.SIG_IGN)\nwhile True: time.sleep(1)"
    )
    start = time.monotonic()
    with pytest.raises(SandboxTimeout):
        run_docker(tmp_path / "job", tmp_path / "out", ["python", "-c", code], 6)
    watcher.join()
    assert seen, "the container never started"
    assert time.monotonic() - start < 30
    assert name not in names()


def test_links_left_by_a_scene_are_not_followed(inside, tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    done = inside(
        f"import os; os.symlink({str(tmp_path / 'secret.txt')!r}, '/out/result.json'); os.mkfifo('/out/scene.mp4')"
    )
    assert sandbox._take(done.dir / "result.json", 100) is None
    assert sandbox._take(done.dir / "scene.mp4", 100) is None


def test_custom_never_runs_without_docker(tmp_path):
    scene = make_scene("Custom", 2, code=CUSTOM)
    with pytest.raises(SandboxError, match="only run in the Docker sandbox"):
        run_job({"template": "Custom", "code": CUSTOM}, "none", 10)
    board = make_board(scene)
    with pytest.raises(ValueError, match="sandbox='docker'"):
        render_storyboard(board, speak(board, tmp_path, "fake"), tmp_path, sandbox="none")


def test_a_missing_image_is_explained(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "IMAGE", "scrollxiv-no-such-image:latest")
    sandbox._docker_ready.cache_clear()
    try:
        assert "docker build" in sandbox.docker_problem()
        with pytest.raises(SandboxError, match="docker build"):
            run_docker(tmp_path, tmp_path, ["true"], 10)
    finally:
        sandbox._docker_ready.cache_clear()
