"""Runs one scene job in a separate process: plain for our own templates, Docker for written code."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from typing import Literal

PACKAGE = Path(__file__).resolve().parents[1]  # .../scrollxiv_gen
IMAGE = os.environ.get("SCROLLXIV_RENDER_IMAGE", "scrollxiv-render:latest")

# TeX may not run programs, and may not read or write outside its own folder.
TEX_SAFE = {"shell_escape": "f", "openin_any": "p", "openout_any": "p"}

Sandbox = Literal["docker", "none"]


class SandboxError(RuntimeError):
    """The job could not run at all, or was stopped."""


class SandboxTimeout(SandboxError):
    pass


def can_run_locally() -> bool:
    return find_spec("manim") is not None


@lru_cache(maxsize=1)
def _docker_ready() -> str | None:
    """None when Docker and the image are ready, otherwise what to do about it."""
    if shutil.which("docker") is None:
        return "Docker is not installed"
    done = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, text=True, timeout=60)
    if done.returncode == 0:
        return None
    if "No such image" in done.stderr or "not found" in done.stderr.lower():
        return f"the image {IMAGE} is missing; build it with: docker build -t {IMAGE} render-image"
    return f"Docker is not running: {done.stderr.strip()[:200]}"


def docker_problem() -> str | None:
    problem = _docker_ready()
    if problem:
        _docker_ready.cache_clear()  # it may be fixed before the next try
    return problem


def docker_command(name: str, job_dir: Path, out_dir: Path, command: list[str]) -> list[str]:
    """Every lock we rely on is on this one line-up, and each has a test."""
    uid = os.getuid() if hasattr(os, "getuid") else 0
    user = f"{uid}:{os.getgid()}" if uid else "10001:10001"  # never root
    env = {
        "HOME": "/tmp",
        "PYTHONPATH": "/app",
        "PYTHONDONTWRITEBYTECODE": "1",
        "XDG_CACHE_HOME": "/tmp/cache",
    }
    env |= TEX_SAFE
    return [
        "docker", "run", "--rm", "--name", name,
        "--pull", "never",
        "--network", "none",
        "--user", user,
        "--read-only",
        "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=1g,mode=1777",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--ipc", "none",
        "--pids-limit", "128",
        "--memory", "3g", "--memory-swap", "3g",
        "--cpus", "2",
        "--ulimit", "fsize=600000000",
        "--ulimit", "core=0",
        "--log-driver", "none",
        *[x for k, v in env.items() for x in ("--env", f"{k}={v}")],
        "--mount", f"type=bind,src={PACKAGE},dst=/app/scrollxiv_gen,readonly",
        "--mount", f"type=bind,src={job_dir},dst=/job,readonly",
        "--mount", f"type=bind,src={out_dir},dst=/out",
        "--workdir", "/tmp",
        IMAGE, *command,
    ]  # fmt: skip


def run_docker(
    job_dir: Path, out_dir: Path, command: list[str], timeout: float
) -> subprocess.CompletedProcess:
    problem = docker_problem()
    if problem:
        raise SandboxError(problem)
    name = f"scrollxiv-{uuid.uuid4().hex[:16]}"
    out_dir.chmod(0o777)  # the container user is not us
    job_dir.chmod(0o755)
    try:
        return subprocess.run(
            docker_command(name, job_dir, out_dir, command),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=_docker_env(),
        )
    except subprocess.TimeoutExpired as error:
        raise SandboxTimeout(f"stopped after {timeout:.0f} s") from error
    finally:
        # Stopping the docker command does not stop the container, so always remove it by name.
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, timeout=60)


def _docker_env() -> dict[str, str]:
    keep = (
        "PATH",
        "HOME",
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "DOCKER_CONFIG",
        "DOCKER_CERT_PATH",
        "DOCKER_TLS_VERIFY",
    )
    return {k: os.environ[k] for k in keep if k in os.environ}


def _local_env() -> dict[str, str]:
    """Only what manim and LaTeX need. No tokens or keys."""
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "FONTCONFIG_PATH", "FONTCONFIG_FILE",
            "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH", "SYSTEMROOT")  # fmt: skip
    env = {k: os.environ[k] for k in keep if k in os.environ}
    return env | TEX_SAFE | {"PYTHONPATH": str(PACKAGE.parent), "PYTHONDONTWRITEBYTECODE": "1"}


def _run_local(job_file: Path, out_dir: Path, timeout: float) -> subprocess.CompletedProcess:
    if not can_run_locally():
        raise SandboxError("manim is not installed here; use the Docker image or `uv sync --extra render`")
    command = [sys.executable, "-m", f"{__package__}.runner", str(job_file), str(out_dir)]
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        env=_local_env(),
        cwd=out_dir,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        os.killpg(process.pid, signal.SIGKILL)  # latex and friends too
        process.communicate()
        raise SandboxTimeout(f"stopped after {timeout:.0f} s") from error
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def run_job(job: dict, sandbox: Sandbox, timeout: float) -> tuple[dict, bytes | None]:
    """Returns the runner's result and, for render jobs, the mp4 bytes."""
    if job["template"] == "Custom" and sandbox != "docker":
        raise SandboxError("Custom scenes only run in the Docker sandbox")
    with tempfile.TemporaryDirectory(prefix="scrollxiv-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp).resolve()
        job_dir, out_dir = root / "job", root / "out"
        job_dir.mkdir()
        out_dir.mkdir()
        job_file = job_dir / "job.json"
        job_file.write_text(json.dumps(job))
        job_file.chmod(0o644)
        if sandbox == "docker":
            command = ["python", "-m", "scrollxiv_gen.render.runner", "/job/job.json", "/out"]
            done = run_docker(job_dir, out_dir, command, timeout)
        else:
            done = _run_local(job_file, out_dir, timeout)
        raw = _take(out_dir / "result.json", 2_000_000)
        if raw is None:
            why = "ran out of memory" if done.returncode == 137 else (done.stderr or "").strip()[-600:]
            raise SandboxError(f"the scene process stopped with code {done.returncode}: {why}")
        try:
            result = json.loads(raw)
            result = {"issues": list(result["issues"]), "frames": int(result["frames"])}
        except (ValueError, KeyError, TypeError) as error:
            raise SandboxError("the scene process wrote an unreadable result") from error
        return result, _take(out_dir / "scene.mp4", 600_000_000)


def _take(path: Path, limit: int) -> bytes | None:
    """Read a file the sandbox made. A link could point at our own files, so links are refused."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        import stat

        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return None
        return f.read(limit)
