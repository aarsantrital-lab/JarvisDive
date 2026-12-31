"""Timers, alarms, later-commands, birthdays, the Today window, Spotlight shorthand and misheard words."""
import datetime as dt
import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from jarvis import config, executor, router, spotlight      # noqa: E402
from jarvis.features import clock                           # noqa: E402

R = router.Router(lambda t: [("chat", 0.1), ("chat", 0.0)], {}, lambda: True)


@pytest.fixture
def ex(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    return executor.Executor(threading.Event(), {})


@pytest.mark.parametrize("said,action,args", [
    ("check the timer", "timer", {"command": "left"}),
    ("add 5 more minutes", "timer", {"command": "extend", "seconds": 300}),
    ("snooze", "ring", {"command": "snooze"}),
    ("set an alarm for 6 am on weekdays", "alarm_repeat", {"days": "on weekdays"}),
    ("wake me up at 6:30 am every day", "alarm_repeat", {"days": "every day"}),
    ("remind me every 30 minutes to stretch", "repeat", {"text": "stretch", "minutes": 30}),
    ("remind me to journal every day at 9 pm", "repeat", {"text": "journal", "at": "9 pm"}),
    ("pause the music in 20 minutes", "later", {"command": "pause the music"}),
    ("in 1 hour lock the pc", "later", {"command": "lock the pc"}),
    ("at 10 pm close spotify", "later", {"command": "close spotify"}),
    ("shut down the pc in 30 minutes", "shutdown_in", {"minutes": 30}),
    ("make it 10 minutes", "adjust", {"change": "10 minutes"}),
    ("Ram's birthday is 5 March", "birthday", {"name": "Ram"}),
    ("what's on today", "agenda", {}),
    ("keep my screen on", "keep_awake", {"on": True}),
    ("turn off the screen", "screen_off", {}),
    ("windows dark mode", "windows_theme", {"mode": "dark"}),
    ("open my planner", "open_desk", {}),
    ("set a timmer for 5 minutes", "remind", {"kind": "timer"}),
    ("check the wether", "weather", {}),
])
def test_routes(said, action, args):
    got = R.route(said)
    assert got.action == action and {k: got.args.get(k) for k in args} == args, got


@pytest.mark.parametrize("said", ["set a timer for 5 minutes", "search for how to cook rice in 5 minutes", "type see you in 5 minutes",
                                  "play 5 minute crafts", "dark mode", "how many times did i study"])
def test_not_stolen(said):
    assert R.route(said).action not in ("later", "windows_theme", "timer", "alarm_repeat", "repeat"), R.route(said)


def test_timer_pause_extend_and_adjust(ex):
    ex.do_remind("in 10 minutes", "timer")
    assert "left on the timer" in ex.do_pomodoro("status").message          # "how much time is left"
    assert "9:5" in ex.do_timer("left").message or "10:00" in ex.do_timer("left").message
    assert ex.do_timer("pause").ok and ex.do_timer("extend", seconds=60).ok
    assert clock.read()[0]["at"] == clock.PAUSED and 650 < clock.read()[0]["left"] <= 660
    assert not ex.due_reminders()
    assert ex.do_timer("resume").ok and ex.do_adjust("5 minutes").ok and clock.remaining(clock.read()[0]) <= 300
    assert ex.do_drop_last().ok and not clock.read()


def test_repeating_alarm_comes_back(ex):
    ex.do_alarm_repeat(time_="6 am", days="every day")
    first = clock.read()[0]["at"]
    due = ex.due_reminders(now=first + 1)
    assert [r["kind"] for r in due] == ["alarm"] and 23 * 3600 < clock.read()[0]["at"] - first <= 25 * 3600


def test_ringing_stop_snooze_and_panic(ex):
    ex.ringing = {"text": "Timer", "kind": "timer"}
    assert ex.do_ring("snooze", 5).ok and ex.ringing is None and clock.read()[0]["kind"] == "timer"
    ex.ringing = {"text": "x", "kind": "alarm"}
    ex.panic()
    assert ex.ringing is None


def test_later_runs_as_a_task_and_shutdown_asks(ex, monkeypatch):
    assert ex.do_later("pause the music", delay="20 minutes").ok
    assert [r["run"] for r in ex.due_reminders(now=time.time() + 1300)] == ["pause the music"]
    monkeypatch.setattr(clock.subprocess, "run", lambda *a, **k: pytest.fail("must ask first"))
    result = ex.do_shutdown_in(30)
    assert not result.ok and result.options


def test_birthdays_and_agenda(ex):
    soon = dt.date.today() + dt.timedelta(days=2)
    assert ex.do_birthday("ram", soon.strftime("%d %B")).ok
    assert ex.birthdays_soon(7)[0][:2] == (2, "Ram")
    ex.do_note("revise physics", "todo")
    lines = " ".join(ex.do_agenda().panel[1])
    assert "revise physics" in lines and "Ram" in lines


def test_spotlight_shorthand(ex):
    assert spotlight.search("5m", {}, [])[0][3] == "set a timer for 5 minutes"
    assert spotlight.search("t buy milk", {}, [])[0][3] == "add buy milk to my to-do list"
    for said in ("remind me to call mom at 6 pm", "note to self", "alarm 6 am"):
        assert spotlight.search(said, {}, [])[0][2] == "command", said
    ex.do_remind("in 10 minutes", "timer")
    assert spotlight.search("", {}, [])[0][2] == "status"


def test_today_window_builds_and_edits(ex):
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication, QLineEdit
    QApplication.instance() or QApplication([])
    from jarvis import desk
    ex.do_remind("in 10 minutes", "timer")
    window = desk.Desk(ex)
    window.render(QPixmap(window.size()))
    box = QLineEdit("call mom at 6 pm")
    window.add("alarms", box)
    window.add("todos", QLineEdit("milk"))
    made = next(r["made"] for r in clock.read() if r["kind"] == "timer")
    window.change(made, pause=True)
    window.remove(made)
    window.tick()
    assert [r["text"] for r in clock.read()] == ["call mom"]
    window.close()
