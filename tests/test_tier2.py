import time
from collections import namedtuple

import pytest

from jarvis import config
from jarvis.features import care, files, gadgets, match
from jarvis.pipeline import Pipeline
from jarvis.results import Result


@pytest.mark.parametrize("said,action", [
    ("what's the contrast with this", "contrast"), ("compare this colour", "contrast"),
    ("regex for nepali phone numbers", "regex"), ("make me a regular expression to match emails", "regex"),
    ("test it with 9841234567", "regex_test"),
    ("command to list files bigger than 100 mb", "command_for"), ("how do i find my ip in powershell", "command_for"),
    ("watch the jarvis log", "watch_log"), ("monitor log file server", "watch_log"), ("stop watching the log", "unwatch_log"),
    ("what's my cpu temperature", "thermal"), ("how hot is my laptop", "thermal"),
    ("set chrome volume to 30", "app_volume"), ("volume of discord to 50 percent", "app_volume"), ("mute spotify", "app_mute"),
    ("youtube volume down", "youtube_volume_step"), ("increase youtube volume by 20", "youtube_volume_step"),
    ("save this layout as work", "save_layout"), ("save these windows as study layout", "save_layout"),
    ("restore the work layout", "restore_layout"), ("switch to my study layout", "restore_layout"), ("list layouts", "layouts"),
    ("if i say focus time, start a pomodoro", "alias"), ("create a command called focus that does open notepad", "alias"),
    ("list my custom commands", "aliases"),
    ("create a routine called morning: open chrome then open spotify", "define_routine"), ("run my morning macro", "run_routine"),
    ("organize my downloads", "organize_plan"), ("sort out the desktop by date", "organize_plan"),
])
def test_phrasings(said, action):
    route = match(said)
    assert route and route.action == action, (said, route)


@pytest.mark.parametrize("said,action", [("youtube volume to 40", "volume"), ("youtube volume down", "youtube_volume_step"),
                                          ("restore the work layout", "restore_layout")])
def test_the_router_gives_these_to_the_new_features(said, action):
    from jarvis.router import Router
    assert Router(lambda t: [("chat", 0), ("chat", 0)], {}).route(said).action == action


def test_nepali_phone_regex():
    g = gadgets.Gadgets()
    g.clipboard = lambda text: None
    assert "matches 9841234567" in g.do_regex("nepali phone numbers", "call 984 1234567").message
    assert "doesn't" in g.do_regex_test("12345").message


def test_contrast_of_black_on_white():
    assert round(gadgets.contrast_ratio((0, 0, 0), (255, 255, 255)), 1) == 21.0


def test_log_tail_reports_each_new_error_once(tmp_path):
    log = tmp_path / "a.log"
    log.write_text("old error\n")
    tail = gadgets.LogTail(log)
    with open(log, "a") as f:
        f.write("fine\nERROR 1 disk\nERROR 2 disk\nTraceback (most recent call last)\npartial err")
    assert tail.poll() == ["ERROR 1 disk", "Traceback (most recent call last)"]
    assert tail.poll() == []


def test_battery_and_heat_warnings():
    Battery = namedtuple("Battery", "percent power_plugged")
    w = care.Watch()
    assert w.battery(Battery(50, True)) == []
    assert "On battery" in w.battery(Battery(19, False))[0] and w.battery(Battery(18, False)) == []
    assert "Plug in" in w.battery(Battery(9, False))[0]
    assert [bool(w.heat(c)) for c in (95, 95, 95, 95, 60, 95)] == [False, False, True, False, False, False]


def test_organize_lists_first_and_moves_only_when_confirmed(tmp_path, monkeypatch):
    for name in ("a.jpg", "b.pdf", "c.xyz", "desktop.ini"):
        (tmp_path / name).write_text("x")
    monkeypatch.setattr(files, "folder", lambda name: tmp_path)
    f = files.Files()
    f.check, undo = lambda: None, []
    f.remember_undo = lambda label, fn: undo.append(fn)
    plan = f.do_organize_plan("downloads")
    assert (tmp_path / "a.jpg").exists() and plan.options[0][0] == "Move 3 files"
    assert not f.do_organize_apply().ok
    f.do_organize_plan("downloads")
    assert f.do_organize_apply(confirmed=True).message == "Moved 3 files"
    assert (tmp_path / "Images" / "a.jpg").exists() and (tmp_path / "desktop.ini").exists()
    undo[0]()
    assert (tmp_path / "a.jpg").exists()


def test_a_routine_waits_at_a_confirmation_and_continues(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    from jarvis.router import Router
    ran = []

    class Executor:
        def run(self, action, args):
            ran.append(action)
            return Result(True, "")

        def panic(self):
            pass

    pipeline = Pipeline(Router(lambda t: [("chat", 0), ("chat", 0)], {}), Executor())
    for step in ("empty the recycle bin", "new tab"):
        pipeline.submit(step, "routine")
    assert pipeline.pending and len(pipeline.backlog) == 1
    pipeline.submit("yes", "voice")
    for _ in range(50):
        if len(ran) == 2:
            break
        time.sleep(0.02)
    assert ran == ["empty_bin", "press_key"]
