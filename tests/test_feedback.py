"""Regressions from the first live voice test."""
import time

from jarvis import config, grounding, router
from jarvis.pipeline import Pipeline
from jarvis.results import Result
from test_bridge import ROUTER
from test_core import Fake, Recorder


def make(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    fake = Fake()
    fake.goals = []
    run = fake.run
    fake.run = lambda action, args: (fake.goals.append(args.get("goal")), run(action, args))[1]
    return Pipeline(ROUTER, fake, Recorder(), fake.halt), fake


def test_answer_to_a_planner_question_keeps_its_context(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    p.followup = ("open the ASMR video", "Which one?", time.monotonic() + 30, None)
    p.submit("the first one you see")
    p.wait_idle()
    assert "open the ASMR video" in fake.goals[0] and "first one you see" in fake.goals[0]


def test_actually_plus_a_command_is_a_new_command(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    fake.goal, fake.draft = "earlier request", ""
    p.submit("Actually, can we switch to the last YouTube tab")
    p.wait_idle()
    assert fake.ran == ["switch_tab"]


def test_unfinished_sentence_waits_for_the_rest(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    p.submit("search for something like")
    p.wait_idle()
    assert fake.ran == []
    p.submit("one dance")
    p.wait_idle()
    assert fake.ran and fake.ran[0] in ("search_web", "plan")


def test_wake_words_and_minimize_phrases():
    assert router.normalize("Hey, Jarvis.").strip(" .") == ""
    assert ROUTER.route("Minimize everything else.").args["op"] == "others"
    assert ROUTER.route("minimize everything").args["op"] == "desktop"
    assert ROUTER.route("Minimize this window as well.").args.get("op") == "minimize"


def test_hamburger_and_log_redaction():
    assert grounding.rank("the hamburger menu", [("Main menu", "button", (10, 10), "uia")])
    assert config.redact('{"t": 1798649447.123456}') == '{"t": 1798649447.123456}'
    assert "123456" not in config.redact("code 123456.")


def test_later_findings():
    assert ROUTER.route("set the volume to 30%").args == {"level": 30, "app": ""}
    assert ROUTER.route("Set the YouTube song volume to 30%.").args["app"] == "youtube"
    for clause in ("close this", "close this one as well"):
        assert [o[0] for o in ROUTER.route(clause).options] == ["Close tab", "Close window"]
    assert ROUTER.route("open wikipedia").action == "open"


def test_answering_a_choice_by_word_or_indifference(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    p.submit("close this")
    p.submit("tab")
    p.submit("close this")
    p.submit("just click on it")
    p.wait_idle()
    assert fake.ran == ["close_tab", "close_tab"]
