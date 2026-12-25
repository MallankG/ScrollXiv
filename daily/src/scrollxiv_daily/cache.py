"""Raw replies on disk for 24 hours, so a repeated run on the same day asks the sources nothing."""

import hashlib
import os
import tempfile
import time
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

DAY = 24 * 3600


def write_atomic(path: Path, data: bytes) -> None:
    """Write beside the target, then swap. A crash leaves the old file, never half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(temp)
        raise


class RawCache:
    """The UTC date is part of the key: a job that starts a few minutes earlier than yesterday's
    must not be handed yesterday's votes."""

    def __init__(self, folder: Path, ttl: float = DAY, now: Callable[[], float] = time.time):
        self.folder, self.ttl, self.now = folder, ttl, now

    def _path(self, key: str) -> Path:
        day = datetime.fromtimestamp(self.now(), UTC).strftime("%Y%m%d")
        return self.folder / f"{day}-{hashlib.sha256(key.encode()).hexdigest()[:32]}"

    def get(self, key: str) -> bytes | None:
        path = self._path(key)
        try:
            if self.now() - path.stat().st_mtime > self.ttl:
                return None
            return path.read_bytes()
        except FileNotFoundError:
            return None

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        write_atomic(path, data)
        os.utime(path, (self.now(), self.now()))

    def prune(self) -> None:
        if not self.folder.is_dir():
            return
        for path in self.folder.iterdir():
            with suppress(FileNotFoundError):
                if path.is_file() and self.now() - path.stat().st_mtime > self.ttl:
                    path.unlink()
