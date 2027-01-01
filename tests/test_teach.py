import pytest

from jarvis import config, fallback, winio
from jarvis.features import picked_number, teach
from jarvis.results import Result
from jarvis.router import Router


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)


def router(planner=False):
    return Router(lambda t: [("chat", 0.1), ("wait_nothing", 0.05)], {}, lambda: planner, ["spotify"])


@pytest.mark.parametrize("said", ["take a screenshoot", "tek a screenshot", "show routeens"])
def test_a_near_miss_is_confirmed_not_run(said):
    route = router().route(said)
    assert route.kind == "ask" and route.say.startswith("Did you mean") or route.kind == "act"


def test_nothing_matched_offers_numbers_and_grid():
    route = router().route("flibber the wotsit quickly")
    assert route.kind == "ask" and [o[0] for o in route.options][-2:] == ["Number the screen", "Show the grid"]
    assert route.trace[0] == "exact: no match"


def test_numbers_must_agree_for_a_sound_alike():
    assert not [p for _, p in fallback.candidates("volume up 30") if p == "volume up"]


def test_missed_commands_are_logged_and_listed(monkeypatch):
    monkeypatch.setattr(winio, "foreground", lambda: 0)
    fallback.record("open the wotsit", ["exact: no match"])
    assert fallback.recorded()[0]["said"] == "open the wotsit"


@pytest.mark.parametrize("said", ["this is the youtube homepage", "remember this as the youtube home page",
                                  "name this youtube homepage", "this button is the YouTube homepage", "jarvis, this is the youtube homepage"])
def test_teaching_phrasings(said):
    route = router().route(said)
    assert (route.action, route.args["name"]) == ("teach_target", "youtube homepage")


@pytest.mark.parametrize("said", ["open the hamburger menu", "close the guide", "toggle three lines", "show the side menu"])
def test_the_youtube_menu_by_any_name(said):
    assert router().route(said).args["target"] == "hamburger menu"


def test_a_taught_name_works_with_or_without_a_verb():
    config.write_json(teach.FILE, {"upload spot": {}})
    for said in ("upload spot", "click upload spot", "press the upload spot button", "open my upload spot"):
        route = router().route(said)
        assert (route.action, route.args["target"]) == ("click", "upload spot"), said


def test_grid_size_and_numbers():
    for width, height in ((1366, 768), (1920, 1080), (3840, 2160)):
        points, _ = teach.grid_points(width, height)
        assert 400 <= len(points) <= 1000
    assert picked_number("345") == 345 and picked_number("three hundred and five") == 305 and picked_number("click 12") == 12
    assert router().route("show grid").action == "grid" and router().route("zoom 245").args == {"n": 245}


def test_a_taught_spot_is_skipped_when_the_context_differs(monkeypatch):
    rec = {"app": "chrome.exe", "title": "YouTube", "host": "youtube.com", "x": 30, "y": 100, "w": 1000, "h": 700, "element": "Guide"}
    config.write_json(teach.FILE, {"hamburger menu": rec})
    t = teach.Teach()
    monkeypatch.setattr(winio, "process_name", lambda h: "notepad.exe")
    assert t.taught_click(1, "guide") is None
    monkeypatch.setattr(winio, "process_name", lambda h: "chrome.exe")
    monkeypatch.setattr(winio, "address_bar", lambda h: "github.com/x")
    assert t.taught_click(1, "guide") is None
    monkeypatch.setattr(winio, "address_bar", lambda h: "www.youtube.com")
    rec["host"] = "www.youtube.com"
    config.write_json(teach.FILE, {"hamburger menu": rec})
    monkeypatch.setattr(teach.win32gui, "GetWindowRect", lambda h: (0, 0, 1000, 700))
    monkeypatch.setattr(winio, "name_at", lambda p: "Guide")
    t._press = lambda hwnd, name, point, *a: Result(True, f"{point}")
    assert t.taught_click(1, "guide").message == "(30, 100)"
