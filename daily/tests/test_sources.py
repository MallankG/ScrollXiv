import fcntl
import json
import time
from datetime import date

import httpx
import pytest
from conftest import FIXTURES, load

from scrollxiv_daily import arxiv, huggingface
from scrollxiv_daily.cache import RawCache
from scrollxiv_daily.http import HttpError
from scrollxiv_daily.models import iso_utc, repo_url, split_id

TODAY = date(2026, 12, 24)
HF, ARXIV = "https://hf.test/api", "https://arxiv.test/api"


@pytest.fixture
def cache(tmp_path):
    return RawCache(tmp_path / "raw")


# --- Small helpers


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1706.03762", ("1706.03762", None)),
        ("http://arxiv.org/abs/2412.00001v12", ("2412.00001", 12)),
        ("hep-th/9901001v3", ("hep-th/9901001", 3)),
        ("math.GT/0309136", ("math.GT/0309136", None)),
        ("1706.03762/../x", None),
        ("hello", None),
    ],
)
def test_split_id(raw, expected):
    assert split_id(raw) == expected


def test_iso_utc():
    assert iso_utc("2026-12-22T00:00:00.000Z") == "2026-12-22T00:00:00Z"
    assert iso_utc("2026-12-22T01:00:00+05:00") == "2026-12-21T20:00:00Z"
    with pytest.raises(ValueError):
        iso_utc("yesterday")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://github.com/a/b.git", "https://github.com/a/b"),
        ("http://www.github.com/a/b/tree/main?x=1", "https://github.com/a/b"),
        ("https://github.com/a/b.", "https://github.com/a/b"),
        ("https://github.com/a", None),
        ("https://github.com.evil.org/a/b", None),
        ("javascript:alert(1)//github.com/a/b", None),
        ("https://[bad/a/b", None),
        (None, None),
    ],
)
def test_repo_url(raw, expected):
    assert repo_url(raw) == expected


# --- Hugging Face


def test_hf_parse_recorded_reply():
    papers = huggingface.parse((FIXTURES / "hf_day.json").read_bytes())
    assert len(papers) == 60
    paper = next(p for p in papers if p.id == "2612.37874")
    raw = next(x for x in load("hf_day.json") if x["paper"]["id"] == "2612.37874")
    assert paper.title == "Neural Cellular Automata for Combinatorial Optimization"
    assert paper.authors == ["Idriss Malek", "Abdessalam Ed-dib"]
    assert paper.published_at == "2026-12-22T00:00:00Z"
    assert paper.wire()["featured_at"] == "2026-12-24T00:00:00Z"
    assert paper.code_url == "https://github.com/Idriss-Malek/NCACO"
    assert (paper.votes, paper.stars, paper.comments) == (1, 1, raw["numComments"])


def test_hf_parse_skips_malformed_papers():
    good = load("hf_day.json")[0]
    bad = [{}, {"paper": None}, {"paper": {**good["paper"], "id": "not-an-id"}}, "x"]
    bad.append({"paper": {**good["paper"], "publishedAt": "soon"}})
    assert [p.id for p in huggingface.parse(json.dumps([*bad, good]).encode())] == [good["paper"]["id"]]


@pytest.mark.parametrize("value", [None, "soon", 5])
def test_hf_bad_featured_date_does_not_lose_the_paper(value):
    item = load("hf_day.json")[0]
    item["paper"]["submittedOnDailyAt"] = value
    assert huggingface.parse(json.dumps([item]).encode())[0].featured_at is None


def test_hf_missing_counts_stay_unknown():
    item = load("hf_day.json")[0]
    for name in ("upvotes", "githubStars", "githubRepo"):
        item["paper"].pop(name, None)
    item.pop("numComments")
    paper = huggingface.parse(json.dumps([item]).encode())[0]
    assert not {"votes", "comments", "stars", "code_url"} & paper.wire().keys()


def test_hf_asks_each_day_and_trending_then_uses_the_cache(fake_http, cache):
    asked = []

    def reply(request):
        asked.append(str(request.url.query, "ascii"))
        return httpx.Response(200, content=(FIXTURES / "hf_trending.json").read_bytes())

    papers = huggingface.fetch(fake_http(reply), cache, TODAY, 2, HF)
    assert asked == ["date=2026-12-24&limit=100", "date=2026-12-23&limit=100", "sort=trending&limit=100"]
    assert len(papers) == 60
    assert len(huggingface.fetch(fake_http(reply), cache, TODAY, 2, HF)) == 60
    assert len(asked) == 3


def test_hf_one_bad_day_is_skipped_and_not_cached(fake_http, cache):
    def reply(request):
        if b"2026-12-24" in request.url.query:
            return httpx.Response(400, json={"error": "no such day"})
        if b"2026-12-23" in request.url.query:
            return httpx.Response(200, text="<html>oops</html>")
        return httpx.Response(200, content=(FIXTURES / "hf_trending.json").read_bytes())

    assert len(huggingface.fetch(fake_http(reply), cache, TODAY, 2, HF)) == 20
    assert len(list(cache.folder.iterdir())) == 1


def test_hf_stops_asking_when_limited(fake_http, cache):
    asked = []

    def reply(request):
        asked.append(request.url)
        if len(asked) == 1:
            return httpx.Response(200, content=(FIXTURES / "hf_day.json").read_bytes())
        return httpx.Response(429)

    papers = huggingface.fetch(fake_http(reply, attempts=2), cache, TODAY, 5, HF)
    assert len(papers) == 60
    assert len(asked) == 3  # one good, then one request tried twice


def test_hf_total_failure_raises(fake_http, cache):
    with pytest.raises(HttpError):
        huggingface.fetch(fake_http(lambda _: httpx.Response(500), attempts=1), cache, TODAY, 2, HF)


# --- arXiv


def test_arxiv_parse():
    papers, total = arxiv.parse((FIXTURES / "arxiv.xml").read_bytes())
    assert total == 4
    first = papers[0]
    assert (first.id, first.version) == ("2612.90001", 2)
    assert first.title == r"$\pi_{1}$-Tiny: Quantization of Mixture-of-Experts Language Models on Phones"
    assert first.wire()["title"] == "π₁-Tiny: Quantization of Mixture-of-Experts Language Models on Phones"
    assert first.authors == ["Zoë Müller", "Wei Chen"]
    assert first.published_at == "2026-12-23T17:59:58Z"
    assert first.categories == ["cs.LG", "cs.DC"]
    assert first.code_url == "https://github.com/example-lab/pi-tiny"
    assert "baseline & loses" in first.abstract and "\n" not in first.abstract
    assert first.votes is None
    assert papers[2].code_url == "https://github.com/example-lab/rooms"  # from the comment field
    assert (papers[3].id, papers[3].version) == ("hep-th/9901001", 3)


def test_arxiv_error_feed_and_garbage():
    with pytest.raises(arxiv.ArxivError, match="max_results must be an integer"):
        arxiv.parse((FIXTURES / "arxiv_error.xml").read_bytes())
    with pytest.raises(arxiv.ArxivError):
        arxiv.parse(b"Rate exceeded.")


def page(ids, total):
    entry = (
        "<entry><id>http://arxiv.org/abs/{0}v1</id><published>2026-12-23T00:00:00Z</published>"
        "<title>T {0}</title><summary>A {0}</summary></entry>"
    )
    return (
        '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:o="http://a9.com/-/spec/opensearch/1.1/">'
        f"<o:totalResults>{total}</o:totalResults>{''.join(entry.format(i) for i in ids)}</feed>"
    ).encode()


def arxiv_server(total, seen, empty_first=False):
    def reply(request):
        query = request.url.params
        start, size = int(query["start"]), int(query["max_results"])
        seen.append((start, size, query["search_query"]))
        if empty_first and len(seen) == 1:
            return httpx.Response(200, content=page([], total))
        ids = [f"2612.{n:05d}" for n in range(start, min(start + size, total))]
        return httpx.Response(200, content=page(ids, total))

    return reply


def test_arxiv_pages_with_three_seconds_between_requests(fake_http, cache, clock):
    seen = []
    http = fake_http(arxiv_server(1000, seen), pause=arxiv.PAUSE)
    papers = arxiv.fetch(http, cache, ["cs.CL", "cs.CV"], TODAY, 3, 450, ARXIV)
    assert [s[:2] for s in seen] == [(0, 200), (200, 200), (400, 50)]
    assert len({p.id for p in papers}) == 450
    assert seen[0][2] == "(cat:cs.CL OR cat:cs.CV) AND submittedDate:[202612210000 TO 202612242359]"
    assert len(clock.sleeps) == 2 and all(s >= 3 for s in clock.sleeps)


def test_arxiv_stops_at_the_last_page_and_caches(fake_http, cache):
    seen = []
    http = fake_http(arxiv_server(230, seen))
    assert len(arxiv.fetch(http, cache, ["cs.CL"], TODAY, 3, 600, ARXIV)) == 230
    assert len(arxiv.fetch(http, cache, ["cs.CL"], TODAY, 3, 600, ARXIV)) == 230
    assert len(seen) == 2


def test_arxiv_empty_page_is_asked_again(fake_http, cache):
    seen = []
    http = fake_http(arxiv_server(5, seen, empty_first=True))
    assert len(arxiv.fetch(http, cache, ["cs.CL"], TODAY, 3, 600, ARXIV)) == 5
    assert len(seen) == 2


def test_arxiv_keeps_earlier_pages_when_a_later_one_fails(fake_http, cache):
    good = arxiv_server(1000, [])

    def reply(request):
        return good(request) if request.url.params["start"] == "0" else httpx.Response(500)

    assert len(arxiv.fetch(fake_http(reply, attempts=2), cache, ["cs.CL"], TODAY, 3, 600, ARXIV)) == 200


def test_arxiv_shares_its_waiting_time_with_the_video_generator(fake_http, cache, arxiv_waits):
    arxiv.LOCK.parent.mkdir()
    arxiv.LOCK.write_text(str(time.time()))  # the generator has just finished a request
    arxiv.fetch(fake_http(arxiv_server(5, [])), cache, ["cs.CL"], TODAY, 3, 600, ARXIV)
    assert len(arxiv_waits) == 1 and 2 < arxiv_waits[0] <= arxiv.PAUSE
    assert abs(time.time() - float(arxiv.LOCK.read_text())) < 5  # and the generator will wait for us


@pytest.mark.parametrize("left", ["", "nonsense", "12.5"])
def test_arxiv_does_not_wait_without_a_recent_request(fake_http, cache, arxiv_waits, left):
    arxiv.LOCK.parent.mkdir()
    arxiv.LOCK.write_text(left)
    arxiv.fetch(fake_http(arxiv_server(5, [])), cache, ["cs.CL"], TODAY, 3, 600, ARXIV)
    assert arxiv_waits == []


def test_arxiv_holds_the_lock_during_the_request_and_frees_it_after_a_failure(fake_http, cache):
    taken = []

    def reply(request):
        with open(arxiv.LOCK) as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                taken.append(True)
        return httpx.Response(404)

    with pytest.raises(HttpError):
        arxiv.fetch(fake_http(reply), cache, ["cs.CL"], TODAY, 3, 600, ARXIV)
    assert taken == [True]
    with open(arxiv.LOCK) as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert float(other.read()) > 0
