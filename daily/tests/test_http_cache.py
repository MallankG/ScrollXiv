import os
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from scrollxiv_daily import cache as cache_module
from scrollxiv_daily.cache import RawCache, write_atomic
from scrollxiv_daily.http import HttpError


def replies(*responses):
    left = list(responses)

    def reply(_request):
        item = left.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    reply.left = left
    return reply


def test_retries_with_growing_waits(fake_http, clock):
    reply = replies(
        httpx.Response(503), httpx.ConnectError("no"), httpx.Response(500), httpx.Response(200, text="ok")
    )
    assert fake_http(reply, base_delay=2).request("GET", "https://a.test/").text == "ok"
    assert 1.5 <= clock.sleeps[0] <= 2.5 and 3 <= clock.sleeps[1] <= 5 and 6 <= clock.sleeps[2] <= 10


def test_honours_retry_after_seconds_and_date(fake_http, clock):
    later = format_datetime(datetime.now(UTC) + timedelta(seconds=50), usegmt=True)
    reply = replies(
        httpx.Response(429, headers={"Retry-After": "37"}),
        httpx.Response(429, headers={"Retry-After": later}),
        httpx.Response(200),
    )
    fake_http(reply).request("GET", "https://a.test/")
    assert clock.sleeps[0] == 37
    assert 45 <= clock.sleeps[1] <= 50


def test_gives_up_when_asked_to_wait_too_long(fake_http, clock):
    reply = replies(httpx.Response(429, headers={"Retry-After": "3600"}))
    with pytest.raises(HttpError) as caught:
        fake_http(reply).request("GET", "https://a.test/")
    assert caught.value.status == 429 and clock.sleeps == []


@pytest.mark.parametrize("first", [httpx.Response(404), httpx.ProxyError("403 Forbidden")])
def test_does_not_retry_what_cannot_get_better(fake_http, clock, first):
    with pytest.raises(HttpError):
        fake_http(replies(first)).request("GET", "https://a.test/")
    assert clock.sleeps == []


def test_stops_after_the_last_attempt(fake_http, clock):
    with pytest.raises(HttpError, match="after 3 attempts"):
        fake_http(lambda _: httpx.Response(502), attempts=3).request("GET", "https://a.test/")
    assert len(clock.sleeps) == 2


def test_errors_do_not_show_the_query(fake_http):
    with pytest.raises(HttpError) as caught:
        fake_http(lambda _: httpx.Response(404)).request("GET", "https://a.test/x?key=secret")
    assert "secret" not in str(caught.value)


def test_raw_cache_lasts_a_day_and_not_past_midnight(tmp_path):
    now = [datetime(2026, 12, 24, 6, tzinfo=UTC).timestamp()]
    cache = RawCache(tmp_path / "raw", now=lambda: now[0])
    cache.put("k", b"v")
    assert cache.get("k") == b"v" and cache.get("other") is None
    now[0] += 17 * 3600  # 23:00 the same day
    assert cache.get("k") == b"v"
    now[0] += 6.9 * 3600  # 05:54 the next day: under 24 hours, but yesterday's votes
    assert cache.get("k") is None
    cache.prune()
    assert len(list(cache.folder.iterdir())) == 1
    now[0] += 3600
    cache.prune()
    assert list(cache.folder.iterdir()) == []


def test_write_atomic_keeps_the_old_file_on_failure(tmp_path, monkeypatch):
    path = tmp_path / "deep" / "file"
    write_atomic(path, b"old")

    def broken(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(cache_module.os, "replace", broken)
    with pytest.raises(OSError, match="disk full"):
        write_atomic(path, b"new")
    monkeypatch.undo()
    assert path.read_bytes() == b"old"
    assert os.listdir(path.parent) == ["file"]
