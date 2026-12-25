"""HTTP with polite retries. Used for reading the sources and for writing to the worker."""

import logging
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

log = logging.getLogger(__name__)

USER_AGENT = "scrollxiv-daily/0.1"
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}


class HttpError(Exception):
    """A request that failed for good. `status` is None when there was no reply at all."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def retry_after(response: httpx.Response) -> float | None:
    """Seconds the server asked us to wait, from Retry-After (seconds or a date)."""
    raw = response.headers.get("retry-after", "").strip()
    if not raw:
        return None
    if raw.isdigit():
        return float(raw)
    try:
        when = parsedate_to_datetime(raw)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


class Http:
    """One connection, a minimum pause between requests, and retries with growing waits."""

    def __init__(
        self,
        *,
        token: str | None = None,
        pause: float = 0.0,
        attempts: int = 5,
        base_delay: float = 2.0,
        max_wait: float = 120.0,
        timeout: float = 60.0,
        follow_redirects: bool = False,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        transport: httpx.BaseTransport | None = None,
    ):
        headers = {"User-Agent": USER_AGENT}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(
            headers=headers,
            timeout=timeout,
            follow_redirects=follow_redirects,
            limits=httpx.Limits(max_connections=1),
            transport=transport,
        )
        self._pause, self._attempts, self._base, self._max_wait = pause, attempts, base_delay, max_wait
        self._sleep, self._clock = sleep, clock
        self._last_end: float | None = None

    def __enter__(self) -> "Http":
        return self

    def __exit__(self, *_exc) -> None:
        self._client.close()

    def _wait_turn(self) -> None:
        if self._last_end is not None:
            left = self._pause - (self._clock() - self._last_end)
            if left > 0:
                self._sleep(left)

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        where = f"{method} {httpx.URL(url).copy_with(query=None, userinfo=b'')}"
        for attempt in range(1, self._attempts + 1):
            self._wait_turn()
            wait = self._base * 2 ** (attempt - 1) * random.uniform(0.75, 1.25)  # noqa: S311
            status = None
            try:
                response = self._client.request(method, url, **kwargs)
            except httpx.ProxyError as error:  # the network rules refuse this host, waiting does not help
                raise HttpError(f"{where}: blocked by the proxy ({error})") from error
            except httpx.TransportError as error:
                problem = type(error).__name__
            else:
                if response.is_success:
                    return response
                status = response.status_code
                problem = f"HTTP {status}"
                if status not in RETRY_STATUS:
                    raise HttpError(f"{where}: {problem} {response.text[:300]!r}", status)
                asked = retry_after(response)
                if asked is not None:
                    if asked > self._max_wait:
                        raise HttpError(f"{where}: {problem}, asked to wait {asked:.0f}s, giving up", status)
                    wait = max(wait, asked)
            finally:
                self._last_end = self._clock()
            if attempt == self._attempts:
                raise HttpError(f"{where}: {problem} after {attempt} attempts", status)
            wait = min(wait, self._max_wait)
            log.warning(
                "%s: %s, trying again in %.0fs (%d/%d)", where, problem, wait, attempt, self._attempts
            )
            self._sleep(wait)
        raise AssertionError("unreachable")
