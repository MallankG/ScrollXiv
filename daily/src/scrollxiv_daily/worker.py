"""Sends papers to the worker in batches."""

import json
import logging
from dataclasses import dataclass, field

from .http import Http, HttpError

log = logging.getLogger(__name__)

BATCH = 50
MAX_REFUSED = 10  # papers refused one by one before we conclude that the batches themselves are wrong


@dataclass
class Sent:
    ids: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    failed: int = 0


def send(http: Http, api: str, papers: list[dict]) -> Sent:
    """A batch refused because of its content is halved until the bad paper is alone, so one bad
    paper does not hold back 49 good ones."""
    result = Sent()
    todo = [papers[at : at + BATCH] for at in range(0, len(papers), BATCH)][::-1]
    while todo:
        batch = todo.pop()
        body = json.dumps({"papers": batch}, ensure_ascii=False, separators=(",", ":")).encode()
        try:
            http.request(
                "POST", f"{api}/api/worker/papers", content=body, headers={"Content-Type": "application/json"}
            )
        except HttpError as error:
            if error.status in (401, 403, 404):  # wrong token or address, every batch would fail
                log.error("The worker refused us: %s", error)
                result.failed += len(batch) + sum(map(len, todo))
                break
            if error.status in (400, 413, 422) and len(result.refused) < MAX_REFUSED:
                if len(batch) > 1:
                    half = len(batch) // 2
                    todo += [batch[half:], batch[:half]]
                else:
                    log.error("The worker refused paper %s: %s", batch[0]["id"], error)
                    result.refused.append(batch[0]["id"])
                continue
            log.error("A batch of %d papers was not sent: %s", len(batch), error)
            result.failed += len(batch)
            continue
        result.ids += [p["id"] for p in batch]
        log.info("Sent %d of %d papers", len(result.ids), len(papers))
    return result


def refresh(http: Http, api: str) -> bool:
    try:
        http.request("POST", f"{api}/api/worker/refresh", json={})
    except HttpError as error:
        log.error("Refresh failed, the worker's hourly refresh will catch up: %s", error)
        return False
    return True
