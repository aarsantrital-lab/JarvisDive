import time

import pytest

from jarvis import planner, router, timer_ui
from jarvis.features import clock, match


@pytest.mark.parametrize("said, action", [
    ("number all of the things", "show_numbers"), ("so numbers for the bottom on this page", "show_numbers"),
    ("number the youtube logos", "show_numbers"), ("no. there is no chat. like, number everything", "show_numbers"),
    ("unlike the video", "like"), ("cancel the stopwatch", "stopwatch"), ("clear my to do list", "todo_clear"),
    ("what else do you know about me", "memory")])
def test_phrases(said, action):
    assert match(said).action == action


def test_mishearings():
    assert router.respell("Click on the first ad") == "Click on the first chat"
    assert router.respell("Switch to the YouTube dev") == "Switch to the YouTube tab"


def test_turn_it_off_is_not_a_shutdown():
    reply = {"steps": [{"action": "shutdown", "args": {}}]}
    with pytest.raises(planner.PlanError):
        planner.validate(reply, "Actually, can you turn it off?", set())
    assert planner.validate(reply, "turn off the laptop", set())[0] == "steps"


def test_timer_card_buttons(tmp_path, monkeypatch):
    from jarvis import config
    monkeypatch.setattr(config, "DATA", tmp_path)
    clock.write([{"made": 1.0, "at": time.time() + 30, "kind": "timer", "text": "Tea"}])
    cards = type("Cards", (), {"refresh": lambda self: None})()
    press = lambda command: timer_ui.TimerCards.press(cards, "timer", 1.0, command)
    press("pause")
    assert 28 < clock.read()[0]["left"] <= 30
    press("more")
    press("pause")
    assert 88 < clock.read()[0]["at"] - time.time() <= 90
    press("cancel")
    assert clock.read() == []
