import io
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from scrollxiv_gen.pipeline.config import MODELS, Settings, load_settings, read_env_file
from scrollxiv_gen.pipeline.errors import ConfigError, ModelError, QuotaExhausted
from scrollxiv_gen.pipeline.llm import (
    LLM,
    FakeLLM,
    Gemini,
    Hiccup,
    Image,
    Ledger,
    Problems,
    RateLimited,
    Refused,
    Reply,
    Request,
    Zai,
    parse_json,
)

from .conftest import Clock

ASK = Request("rules", "question")
KEY = "very-secret-key-123"


class Shape(BaseModel):
    x: int


def client(status: int, body: object, seen: list[httpx.Request] | None = None, headers: dict | None = None):
    def answer(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body, headers=headers)

    return httpx.Client(transport=httpx.MockTransport(answer))


def fake(settings: Settings, clock: Clock, handler) -> FakeLLM:
    return FakeLLM(settings, handler, now=clock.now, sleep=clock.sleep)


# --- request formats ---


def test_gemini_request() -> None:
    seen: list[httpx.Request] = []
    body = {
        "candidates": [
            {
                "content": {"parts": [{"text": "hidden", "thought": True}, {"text": '{"x":1}'}]},
                "finishReason": "STOP",
            }
        ]
    }
    request = Request("rules", "question", (Image("Scene s1", b"jpg"),), 123, 0.5)
    reply = Gemini(KEY, client(200, body, seen)).send("gemini-3.8-flash", request)
    assert reply == Reply('{"x":1}')
    sent = json.loads(seen[0].content)
    assert str(seen[0].url).endswith("/v1beta/models/gemini-3.8-flash:generateContent")
    assert seen[0].headers["x-goog-api-key"] == KEY and KEY not in str(seen[0].url)
    assert sent["systemInstruction"]["parts"][0]["text"] == "rules"
    assert sent["contents"][0]["parts"][2]["inlineData"] == {"mimeType": "image/jpeg", "data": "anBn"}
    config = sent["generationConfig"]
    assert config["maxOutputTokens"] == 123 and config["responseMimeType"] == "application/json"
    assert "tools" not in sent


def test_zai_request() -> None:
    seen: list[httpx.Request] = []
    body = {"choices": [{"message": {"content": '{"x":1}'}, "finish_reason": "length"}]}
    reply = Zai(KEY, client(200, body, seen)).send("glm-4.7-flash", ASK)
    assert reply == Reply('{"x":1}', cut_off=True)
    sent = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://api.z.ai/api/paas/v4/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert sent["model"] == "glm-4.7-flash" and sent["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in sent["messages"]] == ["system", "user"]
    assert "tools" not in sent


def test_zai_images() -> None:
    seen: list[httpx.Request] = []
    body = {"choices": [{"message": {"content": "{}"}}]}
    Zai(KEY, client(200, body, seen)).send("glm-4.6v-flash", Request("r", "q", (Image("one", b"jpg"),)))
    content = json.loads(seen[0].content)["messages"][1]["content"]
    assert content[0] == {"type": "text", "text": "q"}
    assert content[2]["image_url"]["url"] == "data:image/jpeg;base64,anBn"


# --- errors from the companies ---


def gemini_429(quota: str, delay: str = "4s") -> dict:
    return {
        "error": {
            "code": 429,
            "message": "You exceeded your current quota",
            "status": "RESOURCE_EXHAUSTED",
            "details": [
                {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota}]},
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay},
            ],
        }
    }


def test_gemini_daily_limit() -> None:
    body = gemini_429("GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    with pytest.raises(RateLimited) as error:
        Gemini(KEY, client(429, body)).send("gemini-3.8-flash", ASK)
    assert error.value.seconds is None


def test_gemini_minute_limit() -> None:
    body = gemini_429("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "17.5s")
    with pytest.raises(RateLimited) as error:
        Gemini(KEY, client(429, body)).send("gemini-3.8-flash", ASK)
    assert error.value.seconds == 17.5


def test_gemini_limit_without_details() -> None:
    with pytest.raises(RateLimited) as error:
        Gemini(KEY, client(429, {"error": {"message": "Resource has been exhausted"}})).send("m", ASK)
    assert error.value.seconds == 60


@pytest.mark.parametrize(("code", "seconds"), [("1302", 30), ("1113", None), ("1308", None)])
def test_zai_limits(code: str, seconds: float | None) -> None:
    body = {"error": {"code": code, "message": "no"}}
    with pytest.raises(RateLimited) as error:
        Zai(KEY, client(429, body)).send("glm-4.7-flash", ASK)
    assert error.value.seconds == seconds


def test_other_errors_never_contain_the_key() -> None:
    body = {"error": {"code": 400, "message": f"bad key {KEY}"}}
    for provider in (Gemini(KEY, client(400, body)), Zai(KEY, client(401, body))):
        with pytest.raises(Refused) as error:
            provider.send("m", ASK)
        assert KEY not in str(error.value) and "[key]" in str(error.value)
        assert KEY not in repr(provider)
    with pytest.raises(Hiccup):
        Gemini(KEY, client(503, {})).send("m", ASK)


def test_keys_are_never_logged_or_saved(
    settings: Settings, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    stream = io.StringIO()
    logging.getLogger().addHandler(handler := logging.StreamHandler(stream))
    caplog.set_level(logging.DEBUG)
    try:
        body = {"choices": [{"message": {"content": '{"x":1}'}}]}
        said: list[str] = []
        llm = LLM(
            settings, {"zai": Zai(KEY, client(200, body))}, now=clock.now, sleep=clock.sleep, say=said.append
        )
        llm.ask("factcheck", "v1", ASK, Shape)
        bad = LLM(settings, {"zai": Zai(KEY, client(401, {"error": {"message": KEY}}))}, say=said.append)
        with pytest.raises(ModelError) as error:
            bad.ask("factcheck", "v2", ASK, Shape)
    finally:
        logging.getLogger().removeHandler(handler)
    everything = stream.getvalue() + caplog.text + "".join(said) + str(error.value)
    everything += "".join(p.read_text() for p in settings.cache_dir.rglob("*") if p.is_file())
    assert KEY not in everything


# --- settings ---


def test_keys_leave_the_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    env = {"GEMINI_API_KEY": KEY, "ZAI_API_KEY": " ", "WORKER_TOKEN": "t", "PATH": "/bin"}
    settings = load_settings(env)
    assert env == {"PATH": "/bin"}
    assert settings.key("GEMINI_API_KEY") == KEY and settings.key("ZAI_API_KEY") is None
    assert KEY not in repr(settings)


def test_env_file(tmp_path: Path) -> None:
    file = tmp_path / ".env"
    file.write_text("# note\nA=1\nexport B='two words'\n\nbroken\nC=x=y\n")
    assert read_env_file(file) == {"A": "1", "B": "two words", "C": "x=y"}


def test_the_example_env_file_is_valid() -> None:
    example = read_env_file(Path(__file__).parents[2] / ".env.example")
    assert {"GEMINI_API_KEY", "ZAI_API_KEY", "WORKER_TOKEN", "SCROLLXIV_API"} <= set(example)
    assert Settings.load(example).keys == {}


def test_limits_and_routes_from_the_environment() -> None:
    s = Settings.load(
        {"SCROLLXIV_LIMITS": "gemini-3.8-flash=7/2", "SCROLLXIV_MODELS_STORYBOARD": "glm-4.7-flash"}
    )
    assert (s.spec("gemini-3.8-flash").per_day, s.spec("gemini-3.8-flash").per_minute) == (7, 2)
    assert s.routes["storyboard"] == ("glm-4.7-flash",)


@pytest.mark.parametrize(
    "env",
    [
        {"SCROLLXIV_MODELS_STORYBOARD": "gpt-9-paid"},
        {"SCROLLXIV_MODELS_REVIEW": "glm-4.7-flash"},
        {"SCROLLXIV_LIMITS": "gemini-3.8-flash=lots"},
        {"SCROLLXIV_LIMITS": "gemini-3.8-pro=1/1"},
    ],
)
def test_bad_settings_are_refused(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        Settings.load(env)


def test_paid_models_are_refused_even_from_code(settings: Settings, clock: Clock) -> None:
    settings.routes["factcheck"] = ("gemini-3.8-pro",)
    llm = fake(settings, clock, lambda *_: {"x": 1})
    with pytest.raises(ConfigError, match="free"):
        llm.ask("factcheck", "v", ASK, Shape)
    assert llm.sent == []


def test_the_fact_checker_is_never_the_writer_by_default() -> None:
    from scrollxiv_gen.pipeline.config import ROUTES

    for writer in ("storyboard", "rewrite", "redo", "custom_scene"):
        assert set(ROUTES["factcheck"]) - set(ROUTES[writer]), "at least one checker must be left"


# --- choosing, repairing, caching ---


def test_first_model_wins_and_the_answer_is_reused(settings: Settings, clock: Clock) -> None:
    llm = fake(settings, clock, lambda *_: {"x": 1})
    first = llm.ask("storyboard", "v1", ASK, Shape)
    again = llm.ask("storyboard", "v1", ASK, Shape)
    assert (first.model, first.cached, again.cached) == ("gemini-3.8-flash", False, True)
    assert llm.call_count == 1 and llm.cache_hits == 1
    llm.ask("storyboard", "v2", ASK, Shape)  # a new prompt version is a new question
    llm.ask("storyboard", "v1", Request("rules", "other"), Shape)
    assert llm.call_count == 3


def test_excluded_models_are_not_used_even_from_the_cache(settings: Settings, clock: Clock) -> None:
    llm = fake(settings, clock, lambda *_: {"x": 1})
    assert llm.ask("factcheck", "v", ASK, Shape).model == "glm-4.7-flash"
    other = llm.ask("factcheck", "v", ASK, Shape, exclude={"glm-4.7-flash"})
    assert other.model == "gemini-3.5-flash-lite" and not other.cached


def test_nobody_left_to_check(settings: Settings, clock: Clock) -> None:
    llm = fake(settings, clock, lambda *_: {"x": 1})
    with pytest.raises(ConfigError, match="differ"):
        llm.ask("factcheck", "v", ASK, Shape, exclude=set(MODELS))


def test_missing_keys_are_explained(settings: Settings) -> None:
    with pytest.raises(ConfigError, match="GEMINI_API_KEY or ZAI_API_KEY"):
        LLM(settings).ask("storyboard", "v", ASK, Shape)


def test_bad_answers_are_repaired(settings: Settings, clock: Clock) -> None:
    answers = iter(["not json", '{"x":"many"}', '{"x":5}'])
    llm = fake(settings, clock, lambda *_: next(answers))
    assert llm.ask("storyboard", "v", ASK, Shape).value.x == 5
    assert "not valid JSON" not in llm.sent[0][1].user
    assert "no JSON object" in llm.sent[1][1].user
    assert "x: Input should be a valid integer" in llm.sent[2][1].user
    assert llm.sent[2][1].system == "rules"


def test_own_checks_are_part_of_the_repair(settings: Settings, clock: Clock) -> None:
    answers = iter([{"x": 1}, {"x": 9}])
    llm = fake(settings, clock, lambda *_: next(answers))
    got = llm.ask(
        "storyboard", "v", ASK, Shape, check=lambda s: Problems(["x is too small"] if s.x < 5 else [])
    )
    assert got.value.x == 9 and "x is too small" in llm.sent[1][1].user


def test_soft_problems_are_accepted_in_the_end(settings: Settings, clock: Clock) -> None:
    llm = fake(settings, clock, lambda *_: {"x": 1})
    got = llm.ask("storyboard", "v", ASK, Shape, check=lambda _: Problems(soft=["a bit short"]))
    assert got.warnings == ("a bit short",) and llm.call_count == 3
    assert llm.ask("storyboard", "v", ASK, Shape, check=lambda _: Problems(soft=["a bit short"])).cached


def test_hopeless_answers_move_on_to_the_backup(settings: Settings, clock: Clock) -> None:
    llm = fake(settings, clock, lambda m, _: {"x": 1} if m == "glm-4.7-flash" else "sorry")
    assert llm.ask("storyboard", "v", ASK, Shape).model == "glm-4.7-flash"
    llm = fake(settings, clock, lambda *_: "sorry")
    with pytest.raises(ModelError, match=r"gemini-3\.8-flash.*glm-4\.7-flash"):
        llm.ask("storyboard", "w", ASK, Shape)


def test_hiccups_are_retried(settings: Settings, clock: Clock) -> None:
    tries = iter([Hiccup("timeout"), Hiccup("503"), None])

    def handler(*_):
        if error := next(tries):
            raise error
        return {"x": 1}

    llm = fake(settings, clock, handler)
    assert llm.ask("storyboard", "v", ASK, Shape).model == "gemini-3.8-flash"
    assert llm.call_count == 3


def test_damaged_cache_files_are_ignored(settings: Settings, clock: Clock) -> None:
    llm = fake(settings, clock, lambda *_: {"x": 1})
    llm.ask("storyboard", "v", ASK, Shape)
    for path in llm.cache.rglob("*.json"):
        path.write_text("{broken")
    assert not llm.ask("storyboard", "v", ASK, Shape).cached


# --- limits ---


def test_daily_limit_moves_to_the_backup_then_stops(settings: Settings, clock: Clock) -> None:
    settings.limits = {"gemini-3.8-flash": (2, 99), "glm-4.7-flash": (1, 99)}
    llm = fake(settings, clock, lambda *_: {"x": 1})
    models = [llm.ask("storyboard", f"v{i}", ASK, Shape).model for i in range(3)]
    assert models == ["gemini-3.8-flash", "gemini-3.8-flash", "glm-4.7-flash"]
    with pytest.raises(QuotaExhausted) as error:
        llm.ask("storyboard", "v9", ASK, Shape)
    assert llm.call_count == 3  # nothing more was sent anywhere
    now = datetime.fromtimestamp(clock.t, UTC)
    assert error.value.retry_at > now
    assert error.value.task == "storyboard"
    # the counters survive a restart
    again = fake(settings, clock, lambda *_: {"x": 1})
    with pytest.raises(QuotaExhausted):
        again.ask("storyboard", "v9", ASK, Shape)
    assert again.call_count == 0
    # and the next day it works again
    clock.t = error.value.retry_at.timestamp() + 1
    assert again.ask("storyboard", "v9", ASK, Shape).value.x == 1


def test_gemini_days_start_at_midnight_in_california(tmp_path: Path, clock: Clock) -> None:
    clock.t = datetime(2026, 12, 24, 20, 0, tzinfo=UTC).timestamp()
    spec = Settings(limits={"gemini-3.8-flash": (1, 9)}).spec("gemini-3.8-flash")
    ledger = Ledger(tmp_path / "use.json", clock.now)
    assert ledger.take(spec) == 0
    assert ledger.take(spec) == 12 * 3600  # 08:00 UTC is midnight in winter


def test_minute_limit_waits(settings: Settings, clock: Clock) -> None:
    settings.limits = {"gemini-3.8-flash": (99, 2)}
    llm = fake(settings, clock, lambda *_: {"x": 1})
    for i in range(3):
        assert llm.ask("storyboard", f"v{i}", ASK, Shape).model == "gemini-3.8-flash"
    assert len(clock.slept) == 1 and 59 < clock.slept[0] < 61


def test_daily_429_blocks_the_model_until_its_day_ends(settings: Settings, clock: Clock) -> None:
    def handler(model: str, _: Request):
        if model.startswith("gemini"):
            raise RateLimited(None)
        return {"x": 1}

    llm = fake(settings, clock, handler)
    assert llm.ask("storyboard", "v1", ASK, Shape).model == "glm-4.7-flash"
    llm.ask("storyboard", "v2", ASK, Shape)
    assert [m for m, _ in llm.sent].count("gemini-3.8-flash") == 1


def test_everything_429(settings: Settings, clock: Clock) -> None:
    def handler(*_):
        raise RateLimited(None)

    llm = fake(settings, clock, handler)
    with pytest.raises(QuotaExhausted) as error:
        llm.ask("storyboard", "v", ASK, Shape)
    assert llm.call_count == 2
    assert error.value.retry_at.timestamp() > clock.t


def test_repeated_short_limits_do_not_loop_forever(settings: Settings, clock: Clock) -> None:
    def handler(*_):
        raise RateLimited(5)

    llm = fake(settings, clock, handler)
    with pytest.raises(QuotaExhausted):
        llm.ask("storyboard", "v", ASK, Shape)
    assert llm.call_count == 6


def test_damaged_counter_file(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "use.json"
    path.write_text("{oops")
    ledger = Ledger(path, clock.now)
    assert ledger.take(MODELS["glm-4.7-flash"]) == 0
    assert ledger.used_today(MODELS["glm-4.7-flash"]) == 1
    assert path.with_suffix(".broken").exists()


# --- reading JSON ---


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('Sure! {"a": 1} Hope this helps.', {"a": 1}),
        ('<think>{"no": 1}</think>{"a": 1}', {"a": 1}),
        (r'{"t": "\frac{1}{2}\theta\sqrt{d}"}', {"t": r"\frac{1}{2}\theta\sqrt{d}"}),
        (r'{"t": "\\frac{1}{2}"}', {"t": r"\frac{1}{2}"}),
        (r'{"t": "\beta\nabla\right)\times\upsilon"}', {"t": r"\beta\nabla\right)\times\upsilon"}),
        (r'{"t": "one\nTwo\ttab \"q\" \u00e9"}', {"t": 'one\nTwo\ttab "q" é'}),
        (r'{"t": "first\nnumber\ntotal"}', {"t": "first\nnumber\ntotal"}),
        ('{"t": "real\nnewline"}', {"t": "real\nnewline"}),
    ],
)
def test_parse_json(text: str, want: dict) -> None:
    assert parse_json(text) == want


@pytest.mark.parametrize("text", ["", "no", "[1]", '{"a": '])
def test_parse_json_fails(text: str) -> None:
    with pytest.raises(ValueError):
        parse_json(text)
