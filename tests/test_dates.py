import datetime as dt

import pytest

from jarvis import config, router
from jarvis.features import extras, match
from jarvis.features.daily import duration, spoken, when

NOW = dt.datetime(2026, 12, 31, 23, 30)


@pytest.mark.parametrize("said, seconds", [("an hour and a half", 5400), ("one and a half hours", 5400), ("two and a half minutes", 150),
                                           ("twenty five minutes", 1500)])
def test_spoken_durations(said, seconds):
    assert duration(spoken(said)) == seconds


@pytest.mark.parametrize("said", ["today at 9 pm", "on 31 december at 6 pm"])
def test_a_named_day_that_has_passed_is_not_moved(said):
    assert when(said, NOW)[0] is None


def test_short_month_and_tonight():
    assert when(spoken("on 5 mar to pay fees"), NOW)[0].month == 3
    assert when("tonight", dt.datetime(2026, 12, 31, 9))[0].hour == 20
    assert when("at 5", dt.datetime(2026, 12, 31, 15))[0].hour == 17


def test_delayed_shutdown_is_never_offered_now():
    for said in ("shut down at 11 pm", "shut down in forty minutes", "shut down in 1 and a half hours"):
        route = match(said) or router.exact(said)
        assert not route or route.action != "shutdown" and not any(o[1].action == "shutdown" for o in route.options)
    assert match("shut down in forty minutes").action == "shutdown_in"


def test_undo_keeps_later_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    before = [{"t": 1, "text": "old", "done": False}]
    after = before + [{"t": 2, "text": "milk", "done": False}]
    undo = extras.undo_list("notes.json", before, after)
    config.write_json("notes.json", after + [{"t": 3, "text": "added in the window", "done": False}])
    undo()
    assert [n["text"] for n in config.read_json("notes.json", [])] == ["old", "added in the window"]
    done = [dict(before[0], done=True)]
    undo = extras.undo_list("notes.json", before, done)
    config.write_json("notes.json", done + [{"t": 4, "text": "new", "done": False}])
    undo()
    assert config.read_json("notes.json", [])[0]["done"] is False and len(config.read_json("notes.json", [])) == 2
