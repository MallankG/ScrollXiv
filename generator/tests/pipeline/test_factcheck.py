import json

import pytest

from scrollxiv_gen.pipeline.errors import ConfigError, NeedsHuman
from scrollxiv_gen.pipeline.factcheck import check_facts, code_problems
from scrollxiv_gen.pipeline.script import Draft, to_storyboard
from scrollxiv_gen.schema import Storyboard

from .conftest import PAPER_ID, Script, all_yes, data_block, draft

WRITER = {"gemini-3.8-flash"}


def board(change=lambda d: None) -> Storyboard:
    d = draft()
    change(d)
    return to_storyboard(Draft.model_validate(d), PAPER_ID)


def say(scene: int, beat: int, text: str):
    return lambda d: d["scenes"][scene]["beats"][beat].update(say=text)


def verdicts(**special: str):
    """Yes to everything except the given ids (written s5_b3)."""

    def answer(request):
        out = all_yes(request)
        for item in out["items"]:
            if v := special.get(item["id"].replace(".", "_")):
                item.update(verdict=v, reason="the paper says something else")
        return out

    return answer


def rewrite_beat(beat: str, text: str, sources: list[str]):
    scene = beat.split(".")[0]
    return {"scenes": [{"id": scene, "beats": [{"id": beat, "say": text, "sources": sources}]}]}


def test_a_good_script_passes_in_one_call(llm, paper, renderer, script: Script) -> None:
    report = check_facts(llm, paper, board(), WRITER, renderer)
    assert report.rewrites == 0 and report.storyboard == board()
    assert script.models == [("factcheck", "glm-4.7-flash")]
    items = {i["id"] for i in json.loads(data_block(llm.sent[0][1], "items"))}
    assert {"s1.b1", "s5.screen", "title", "one_idea", "takeaway"} <= items


def test_the_checker_is_never_the_writer(llm, paper, renderer) -> None:
    report = check_facts(llm, paper, board(), {"glm-4.7-flash"}, renderer)
    assert report.checkers == {"gemini-3.5-flash-lite"}
    with pytest.raises(ConfigError, match="differ"):
        check_facts(llm, paper, board(), {"glm-4.7-flash", "gemini-3.5-flash-lite"}, renderer)


@pytest.mark.parametrize(
    ("change", "where", "what"),
    [
        (say(4, 2, "The gated model scores twenty-nine."), "s5.b3", "twenty-nine"),
        (say(4, 3, "It needs ninety percent less compute."), "s5.b4", "ninety percent"),
        (lambda d: d["scenes"][4]["params"].update(callout="50% less compute"), "s5.screen", "50%"),
        (lambda d: d["scenes"][5]["params"].update(takeaway="3x faster"), "s6.screen", "3"),
        (lambda d: d.update(title="Ten times faster"), "title", "Ten"),
    ],
)
def test_code_finds_wrong_numbers(paper, change, where: str, what: str) -> None:
    problems = code_problems(board(change), paper)
    assert list(problems) == [where]
    assert f"'{what}'" in problems[where][0]


@pytest.mark.parametrize("verdict", ["no", "partly", "Partly."])
def test_unsupported_sentences_are_rewritten(llm, paper, renderer, script: Script, verdict: str) -> None:
    asked = []

    def judge(request):
        ids = [i["id"] for i in json.loads(data_block(request, "items"))]
        asked.append(ids)
        return verdicts(s2_b3=verdict)(request) if len(asked) == 1 else all_yes(request)

    script.answers["factcheck"] = judge
    script.answers["rewrite"] = rewrite_beat(
        "s2.b3", "Easy words rarely change after the first few layers.", ["s1.p1"]
    )
    report = check_facts(llm, paper, board(), WRITER, renderer)
    assert report.rewrites == 1
    assert report.storyboard.scenes[1].beats[2].say.startswith("Easy words rarely")
    assert asked[1] == ["s2.b3"]  # only what changed is asked again
    assert "the paper says something else" in data_block(llm.sent[1][1], "problems")


def test_a_wrong_number_never_reaches_the_checker_model(llm, paper, renderer, script: Script) -> None:
    script.answers["rewrite"] = rewrite_beat(
        "s5.b3", "The gated model scores twenty-eight point four.", ["s3.p1"]
    )
    report = check_facts(llm, paper, board(say(4, 2, "The gated model scores ninety.")), WRITER, renderer)
    assert report.rewrites == 1
    first = [i["id"] for i in json.loads(data_block(llm.sent[0][1], "items"))]
    assert "s5.b3" not in first


def test_after_two_rewrites_a_person_is_asked(llm, paper, renderer, script: Script) -> None:
    script.answers["factcheck"] = verdicts(s2_b3="no")
    texts = iter(["Easy words rarely change.", "Easy words hardly change."])
    script.answers["rewrite"] = lambda _: rewrite_beat("s2.b3", next(texts), ["s1.p1"])
    with pytest.raises(NeedsHuman) as error:
        check_facts(llm, paper, board(), WRITER, renderer)
    assert script.count("rewrite") == 2 and script.count("factcheck") == 3
    assert "s2.b3" in error.value.reasons[0]


def test_a_backup_writer_cannot_check_itself(llm, paper, renderer, script: Script, settings) -> None:
    """If the backup had to do the rewrite, the next check goes to a third model."""
    settings.limits = {"gemini-3.8-flash": (0, 1)}
    script.answers["factcheck"] = lambda r: (
        verdicts(s2_b3="no") if script.count("rewrite") == 0 else all_yes
    )(r)
    script.answers["rewrite"] = rewrite_beat("s2.b3", "Easy words rarely change.", ["s1.p1"])
    report = check_facts(llm, paper, board(), WRITER, renderer)
    assert [m for t, m in script.models] == ["glm-4.7-flash", "glm-4.7-flash", "gemini-3.5-flash-lite"]
    assert report.writers == {"gemini-3.8-flash", "glm-4.7-flash"}


def test_rewrites_cannot_touch_anything_else(llm, paper, renderer, script: Script) -> None:
    script.answers["factcheck"] = lambda r: (
        verdicts(s2_b3="no") if script.count("rewrite") == 0 else all_yes
    )(r)
    answer = rewrite_beat("s2.b3", "Easy words rarely change.", ["s1.p1"])
    answer["title"] = "Buy my course"
    answer["scenes"][0]["params"] = {"title": "Changed", "layers": [1, 1]}
    answer["scenes"][0]["beats"].append({"id": "s2.b1", "say": "Something else.", "sources": ["s1.p1"]})
    answer["scenes"].append({"id": "s4", "beats": [{"id": "s4.b1", "say": "More.", "sources": ["s1.p1"]}]})
    script.answers["rewrite"] = answer
    new = check_facts(llm, paper, board(), WRITER, renderer).storyboard
    old = board()
    assert new.title == old.title and new.scenes[1].params == old.scenes[1].params
    assert new.scenes[1].beats[:2] == old.scenes[1].beats[:2] and new.scenes[3] == old.scenes[3]


def test_wrong_screen_text_gets_new_params(llm, paper, renderer, script: Script) -> None:
    good = draft()["scenes"][4]["params"]
    script.answers["rewrite"] = {"scenes": [{"id": "s5", "params": good}]}
    bad = board(lambda d: d["scenes"][4]["params"].update(callout="99% less compute"))
    report = check_facts(llm, paper, bad, WRITER, renderer)
    assert report.storyboard.scenes[4].params["callout"] == "41.8% less compute"


def test_headlines_are_rewritten(llm, paper, renderer, script: Script) -> None:
    script.answers["rewrite"] = {"takeaway": "A tiny gate can save work."}
    report = check_facts(
        llm, paper, board(lambda d: d.update(takeaway="A gate saves 77%.")), WRITER, renderer
    )
    assert report.storyboard.takeaway == "A tiny gate can save work."


def test_missing_verdicts_are_asked_for(llm, paper, renderer, script: Script) -> None:
    def judge(request):
        out = all_yes(request)
        return {"items": out["items"][1:]} if script.count("factcheck") == 1 else out

    script.answers["factcheck"] = judge
    check_facts(llm, paper, board(), WRITER, renderer)
    assert "no verdict for s1.b1" in llm.sent[1][1].user


def test_the_worse_of_two_verdicts_counts(llm, paper, renderer, script: Script) -> None:
    def judge(request):
        out = all_yes(request)
        if script.count("rewrite") == 0:
            out["items"].insert(0, {"id": "s2.b3", "verdict": "no", "reason": "wrong"})
        return out

    script.answers["factcheck"] = judge
    script.answers["rewrite"] = rewrite_beat("s2.b3", "Easy words rarely change.", ["s1.p1"])
    assert check_facts(llm, paper, board(), WRITER, renderer).rewrites == 1


def test_only_one_scene(llm, paper, renderer) -> None:
    check_facts(llm, paper, board(), WRITER, renderer, only={"s3"})
    items = [i["id"] for i in json.loads(data_block(llm.sent[0][1], "items"))]
    assert items == ["s3.b1", "s3.b2", "s3.b3", "s3.b4", "s3.screen"]
