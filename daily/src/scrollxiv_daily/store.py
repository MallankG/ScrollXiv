"""Embeddings kept between runs in one .npz file, and the search for similar papers."""

import hashlib
import io
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from .cache import write_atomic
from .embed import DIM, MODEL, REVISION

log = logging.getLogger(__name__)

FORMAT = f"1:{MODEL}@{REVISION}"
MAX_ENTRIES = 20_000  # about 9 MB
MAX_AGE_DAYS = 365
MIN_SIMILAR = 0.80  # unrelated papers still score about 0.75


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


@dataclass
class Entry:
    key: str  # hash of the embedded text
    vector: np.ndarray  # int8
    seen: int  # day number of the last run that had this paper
    sent: bool  # the worker has accepted it at least once


class Store:
    def __init__(self, path: Path, max_entries: int = MAX_ENTRIES, max_age_days: int = MAX_AGE_DAYS):
        self.path, self.max_entries, self.max_age = path, max_entries, max_age_days
        self.entries: dict[str, Entry] = {}

    def load(self) -> None:
        """A missing, damaged or outdated file only means everything is embedded again."""
        self.entries = {}
        try:
            with np.load(self.path, allow_pickle=False) as data:
                if str(data["format"]) != FORMAT:
                    log.info("Embeddings file is from another model or format, starting fresh")
                    return
                ids, keys, seen, sent, vectors = (data[k] for k in ("ids", "keys", "seen", "sent", "vectors"))
            if vectors.dtype != np.int8 or vectors.shape != (len(ids), DIM):
                raise ValueError("wrong shape")
            if not len(ids) == len(keys) == len(seen) == len(sent):
                raise ValueError("columns differ in length")
        except FileNotFoundError:
            return
        except Exception as error:  # np.load raises many kinds for a damaged file
            log.warning("Embeddings file is unreadable (%s), starting fresh", type(error).__name__)
            return
        for i, paper_id in enumerate(ids.tolist()):
            self.entries[paper_id] = Entry(str(keys[i]), vectors[i], int(seen[i]), bool(sent[i]))

    def save(self, today: date) -> None:
        oldest = today.toordinal() - self.max_age
        keep = sorted(
            ((i, e) for i, e in self.entries.items() if e.seen >= oldest),
            key=lambda pair: (-pair[1].seen, pair[0]),
        )[: self.max_entries]
        dropped = len(self.entries) - len(keep)
        self.entries = dict(keep)
        buffer = io.BytesIO()
        np.savez_compressed(
            buffer,
            format=np.array(FORMAT),
            ids=np.array([i for i, _ in keep], dtype=str),
            keys=np.array([e.key for _, e in keep], dtype=str),
            seen=np.array([e.seen for _, e in keep], dtype=np.int32),
            sent=np.array([e.sent for _, e in keep], dtype=bool),
            vectors=np.array([e.vector for _, e in keep], dtype=np.int8).reshape(-1, DIM),
        )
        write_atomic(self.path, buffer.getvalue())
        log.info("Embeddings file: %d papers, %d old ones dropped", len(keep), dropped)

    def get(self, paper_id: str, key: str) -> np.ndarray | None:
        entry = self.entries.get(paper_id)
        return entry.vector if entry and entry.key == key else None

    def put(self, paper_id: str, key: str, vector: np.ndarray, today: date) -> None:
        old = self.entries.get(paper_id)
        self.entries[paper_id] = Entry(key, vector, today.toordinal(), bool(old and old.sent))

    def mark_sent(self, paper_ids: list[str]) -> None:
        for paper_id in paper_ids:
            if paper_id in self.entries:
                self.entries[paper_id].sent = True

    def similar(
        self, wanted: list[str], count: int = 20, least: float = MIN_SIMILAR
    ) -> dict[str, list[tuple[str, float]]]:
        """Closest papers scoring `least` or more, from this run or already known to the worker."""
        now = set(wanted)
        known = [i for i, e in self.entries.items() if e.sent or i in now]
        if len(known) < 2:
            return {i: [] for i in wanted}
        matrix = np.array([self.entries[i].vector for i in known], dtype=np.float32)
        matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-9)
        place = {paper_id: n for n, paper_id in enumerate(known)}
        count = min(count, len(known) - 1)
        out = {}
        for at in range(0, len(wanted), 256):
            part = wanted[at : at + 256]
            rows = [place[i] for i in part]
            scores = matrix[rows] @ matrix.T
            scores[np.arange(len(rows)), rows] = -np.inf  # not itself
            top = np.argpartition(-scores, count - 1, axis=1)[:, :count]
            for n, paper_id in enumerate(part):
                best = sorted(top[n].tolist(), key=lambda j: (-scores[n, j], known[j]))
                out[paper_id] = [
                    (known[j], round(float(scores[n, j]), 4)) for j in best if scores[n, j] >= least
                ]
        return out
