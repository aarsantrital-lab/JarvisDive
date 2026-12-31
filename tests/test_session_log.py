"""Phrases from the user's own session that went wrong."""
import threading

import pytest

from jarvis import audio, config, executor, planner, router, winio
from jarvis.features import pick
from jarvis.bridge import Element


def route(said):
    r = router.Router(lambda t: [("chat", 0.1), ("chat", 0.0)], {}, lambda: True, lambda: ["paint", "notepad", "excalidraw"])
    return r.route(said)


@pytest.mark.parametrize("said,action,args", [
    ("Click on the first chat first chat.", "open_row", {"n": 1}),
    ("Click on the first Instagram chat.", "open_row", {"n": 1}),
    ("open the second chat in instagram", "open_row", {"n": 2}),
    ("click on the top chat", "open_row", {"n": 1}),
    ("click on a chat", "open_row", {"n": None}),
    ("Go to messages tab.", "messages", {}),
    ("Now go to my messages tab.", "messages", {}),
    ("Bookmarkers as well.", "bookmark", {}),
    ("save it to my bookmarks or something", "bookmark", {}),
    ("Save this video to my playlist.", "save_playlist", {"name": ""}),
    ("save this video to watch later", "save_playlist", {"name": "watch later"}),
    ("Close those.", "close_recent", {}),
    ("Reopen it with CTRL safety.", "press_key", {"keys": "ctrl+shift+t"}),
    ("scroll down a bit", "scroll", {"where": "down", "size": "small"}),
    ("scroll down", "scroll", {"where": "down"}),
    ("hands free mode", "hands_free", {"on": True}),
    ("stop listening", "hands_free", {"on": False}),
    ("OpenExcalidraw.", "open", {"name": "excalidraw"}),
])
def test_route(said, action, args):
    got = route(said)
    assert (got.action, {k: got.args.get(k) for k in args}) == (action, args), got


def test_an_unmatched_save_is_not_turned_into_a_youtube_search():
    assert router.from_model("search_web", "save this video to my playlist") is None


def test_a_guessed_enter_is_dropped():
    with pytest.raises(planner.PlanError):
        planner.validate({"steps": [{"action": "press_key", "args": {"keys": "enter"}}]}, "Hey", set())


def test_side_panel_is_not_the_page(monkeypatch):
    side, page = Element("", "document", (1500, 0, 400, 900)), Element("", "document", (0, 100, 1400, 900))
    copilot = Element("Chat", "button", (1860, 40, 40, 40))
    row = Element("Sita", "button", (80, 300, 300, 70))
    monkeypatch.setattr(pick, "elements", lambda hwnd: [side, copilot, page, row])
    monkeypatch.setattr(winio, "process_name", lambda h: "msedge.exe")
    inside, outside = pick.page_elements(1)
    assert row in inside and copilot in outside


def test_closing_a_panel_is_not_looking_for_a_program(monkeypatch):
    ex = executor.Executor(threading.Event(), {})
    pressed = []
    monkeypatch.setattr(winio, "windows", lambda: [])
    monkeypatch.setattr(ex, "window", lambda: 5)
    monkeypatch.setattr(executor.Executor, "browser", lambda self: None)
    monkeypatch.setattr("jarvis.features.browse.page_elements", lambda h: ([], []))
    monkeypatch.setattr(winio, "press", pressed.append)
    assert ex.do_close_app("eye button").ok and pressed == ["esc"]


def test_hands_free_waits_while_something_is_playing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    listener = audio.Listener(None, None, type("P", (), {"busy": False, "pending": None})(), None, None, None, {}, 0.5)
    listener.hands_free, began = True, []
    monkeypatch.setattr(listener, "begin", lambda ambient=False: began.append(ambient))
    monkeypatch.setattr(audio, "others_playing", lambda: True)
    listener._hands_free_tick()
    assert not began
    monkeypatch.setattr(audio, "others_playing", lambda: False)
    listener.noisy_at = -1e9
    listener._hands_free_tick()
    assert began == [True]




def test_scroll_distance_ignores_the_lines_per_notch_setting():
    assert winio.wheel_delta(400, lines=3) == 480           # four ordinary notches
    assert winio.wheel_delta(400, lines=20) == 72           # this laptop: less than one notch


@pytest.mark.parametrize("said,action,name", [
    ("Open another YouTube tab.", "open", "youtube"),
    ("Open YouTube in another tab.", "open", "youtube"),
    ("Open YouTube in another window.", "new_window", "youtube"),
    ("open a new youtube tab", "open", "youtube"),
    ("Switch to a YouTube app.", "focus", "youtube"),
])
def test_new_tabs_and_windows(said, action, name):
    got = route(said)
    assert (got.action, got.args.get("name")) == (action, name), got


def test_nothing_speaks_unless_asked():
    assert route("Hear all of this.").action != "read_aloud"
    with pytest.raises(planner.PlanError):
        planner.validate({"steps": [{"action": "read_aloud", "args": {}}]}, "clear all of this", set())
    assert planner.validate({"steps": [{"action": "read_aloud", "args": {}}]}, "read this to me", set())


def test_a_name_that_finds_nothing_goes_to_the_planner(tmp_path, monkeypatch):
    from jarvis import pipeline
    from jarvis.results import Result
    monkeypatch.setattr(config, "DATA", tmp_path)
    ran = []

    class Ex:
        planner = type("P", (), {"chain": type("C", (), {"items": [1]})})

        def run(self, action, args):
            ran.append((action, args))
            return Result(False, "No tab matching x", missed=True) if action == "switch_tab" else Result(True, "Done")

        def panic(self):
            pass

    p = pipeline.Pipeline(router.Router(lambda t: [("chat", 0.1), ("chat", 0.0)], {}, lambda: True), Ex())
    p.submit("switch to the lofi music tab")
    p.wait_idle()
    assert [a for a, _ in ran] == ["switch_tab", "plan"] and "lofi" in ran[1][1]["goal"]


@pytest.mark.parametrize("said,button,count", [("right click", "right", 1), ("double click", "left", 2), ("double click on it", "left", 2),
                                              ("Right click here.", "right", 1)])
def test_clicking_where_the_pointer_is(said, button, count):
    got = route(said)
    assert (got.action, got.args["button"], got.args["count"]) == ("click_here", button, count), got


@pytest.mark.parametrize("spoken", ["Microsoft Edge", "Microsoft Edge Edge", "edge"])
def test_switching_finds_the_open_edge_window(monkeypatch, spoken):
    ex = executor.Executor(threading.Event(), config.load("settings"))
    monkeypatch.setattr(winio.win32gui, "GetWindowText", lambda h: "YouTube - Personal - Microsoft\u200b Edge")
    monkeypatch.setattr(winio, "windows", lambda: [7])
    monkeypatch.setattr(winio, "process_name", lambda h: "msedge.exe")
    monkeypatch.setattr(winio, "focus", lambda h: True)
    monkeypatch.setattr(ex, "do_open", lambda name: pytest.fail("opened a second copy"))
    assert ex.do_focus(spoken).ok


@pytest.mark.parametrize("question,replies,searched", [
    ("what is marvel's latest movie", ["Doomsday"], "what is marvel's latest movie"),
    ("what is photosynthesis", ["Plants make food from light."], None),
    ("who is the mayor of Kathmandu", ["SEARCH: Kathmandu mayor", "Someone"], "Kathmandu mayor"),
])
def test_questions_search_the_web_only_when_needed(monkeypatch, question, replies, searched):
    from jarvis.features import learn
    ex = executor.Executor(threading.Event(), {})
    asked, queries = iter(replies), []
    monkeypatch.setattr(ex, "llm", lambda instruction, text: next(asked))
    monkeypatch.setattr(learn, "web_search", lambda q: queries.append(q) or [{"title": "T", "url": "https://x.test", "snippet": "s", "date": ""}])
    result = ex.do_answer_question(question)
    assert result.ok and queries == ([searched] if searched else [])
    assert ("x.test" in " ".join(result.panel[1])) == bool(searched)


def test_weather_is_answered_not_just_opened():
    assert route("what is the weather in Kathmandu").action == "weather"


@pytest.mark.parametrize("said,action,args", [
    ("React hard to the latest message.", "react", {"emoji": "\u2764"}),
    ("React to a heart emoji.", "react", {"emoji": "\u2764"}),
    ("Like this post.", "like", {}),
    ("Close this post.", "close_app", {"name": "popup"}),
    ("No close on notifications tab.", "close_app", {"name": "popup"}),
    ("What did Priya send to me?", "read_chat", {"name": "priya"}),
    ("tell me what it is sent to me.", "read_chat", {"name": ""}),
    ("Click on the set... Second listing.", "open_item", {"kind": "product", "n": 2}),
])
def test_second_session(said, action, args):
    got = route(said)
    assert (got.action, {k: str(got.args.get(k)).lower() if k == "name" else got.args.get(k) for k in args}) == (action, args), got


def test_half_a_question_waits():
    from jarvis.pipeline import HALF_ASKED, UNFINISHED
    assert HALF_ASKED.search("What is the name of the spouse of")
    for said in ("what is this used for", "who is that message to"):
        assert not UNFINISHED.search(said) and not HALF_ASKED.search(said), said


def test_spoken_numbers_match_printed_ones():
    from jarvis import grounding
    name = "4gb DDR4 PC4 desktop RAM with one year warranty"
    for said in ("the four gb one", "four gb", "the four gs with ddr for pc for desktop ram with one year warranty"):
        assert grounding.rank(said, [(name, "link", (1, 1), "uia")]), said
    assert grounding.rank("one dance", [("One Dance", "link", (1, 1), "uia")])


def test_follow_up_question_keeps_its_subject(monkeypatch):
    ex = executor.Executor(threading.Event(), {})
    seen = []
    monkeypatch.setattr(ex, "llm", lambda instruction, text: seen.append(text) or "Susan Downey")
    ex.do_answer_question("who is Robert Downey Junior's wife")
    ex.do_answer_question("what films did they make together")
    assert "Robert Downey" in seen[-1] and "Susan" in seen[-1]


@pytest.mark.parametrize("said", ["type why does my heart react to caffeine", "search for how to react to a sad message",
                                  "what did Einstein say", "check the screen and tell me what's wrong"])
def test_review_phrases_are_not_hijacked(said):
    assert route(said).action not in ("react", "read_chat", "answer_question") or said.startswith("what did")
    assert route(said).action not in ("react", "read_chat")


def test_stop_listening_stops_mid_dictation(tmp_path, monkeypatch):
    from jarvis import pipeline
    from jarvis.results import Result
    monkeypatch.setattr(config, "DATA", tmp_path)
    ran = []

    class Ex:
        dictating = True

        def run(self, action, args):
            ran.append((action, args))
            return Result(True, "ok")

        def panic(self):
            pass
    p = pipeline.Pipeline(router.Router(lambda t: [("chat", 0.1), ("chat", 0.0)], {}), Ex())
    p.submit("Stop listening.")
    p.wait_idle()
    assert ran == [("hands_free", {"on": False})] and not p.executor.dictating


def test_double_click_on_a_risky_button_asks(monkeypatch):
    import win32api
    import win32gui
    ex = executor.Executor(threading.Event(), {})
    clicked = []
    monkeypatch.setattr(win32api, "GetCursorPos", lambda: (5, 5))
    monkeypatch.setattr(win32gui, "WindowFromPoint", lambda p: 1)
    monkeypatch.setattr(win32gui, "GetAncestor", lambda h, f: 1)
    monkeypatch.setattr(winio, "is_own", lambda h: False)
    monkeypatch.setattr(winio, "name_at", lambda p: "Send")
    monkeypatch.setattr(winio, "click", lambda *a, **k: clicked.append(a))
    result = ex.do_click_here()
    assert not result.ok and result.options and not clicked
    assert ex.do_click_here(confirmed=True).ok and clicked


def test_clearing_the_shopping_list_asks(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    ex = executor.Executor(threading.Event(), {})
    ex.do_shopping("add", "milk")
    result = ex.do_shopping("clear")
    assert not result.ok and result.options and config.read_json("shopping.json", []) == ["milk"]


def test_private_clipboard_never_becomes_a_qr(monkeypatch):
    ex = executor.Executor(threading.Event(), {})
    monkeypatch.setattr(ex, "read_clipboard", lambda: "hunter2")
    monkeypatch.setattr(winio, "clipboard_is_private", lambda: True)
    assert not ex.do_qr().ok


def test_hands_free_ignores_what_the_speakers_say(tmp_path, monkeypatch):
    import time as clock
    monkeypatch.setattr(config, "DATA", tmp_path)
    heard = []
    pipe = type("P", (), {"busy": False, "pending": ("x",), "submit": lambda self, c, *a: heard.append(c), "halt": lambda self: None,
                          "executor": None})()
    listener = audio.Listener(None, None, pipe, type("K", (), {"correct": staticmethod(lambda t: t)})(), None,
                              type("U", (), {"status": lambda *a: None})(), {}, 0.5)
    listener.hands_free = listener.ambient = listener.in_session = True
    listener.noisy_at = clock.monotonic()
    listener.on_event(("final", "yes", True))
    assert not heard


def test_a_running_game_does_not_hold_up_other_commands(tmp_path, monkeypatch):
    import time as clock

    from jarvis import pipeline
    from jarvis.results import Result
    monkeypatch.setattr(config, "DATA", tmp_path)
    ran, halt = [], threading.Event()

    class Ex:
        def run(self, action, args):
            ran.append(action)
            if action == "chess":
                for _ in range(400):
                    if halt.is_set():
                        raise pipeline.Halted
                    clock.sleep(0.01)
            return Result(True, "ok")

        def panic(self):
            pass
    p = pipeline.Pipeline(router.Router(lambda t: [("chat", 0.1), ("chat", 0.0)], {}, lambda: True), Ex(), halt=halt)

    def wait_for(test):
        end = clock.monotonic() + 3
        while not test() and clock.monotonic() < end:
            clock.sleep(0.01)
        return test()
    p.submit("play chess")
    assert wait_for(lambda: p.running == "chess")
    p.submit("volume up")                                   # runs beside the game
    assert wait_for(lambda: "media" in ran) and p.running == "chess"
    p.submit("tell me something interesting about owls please")
    assert p.running == "chess"                             # chatter doesn't end it
    p.submit("scroll down")                                 # needs the screen: the game gives way
    assert wait_for(lambda: "scroll" in ran) and p.running != "chess"
