import pytest

from jarvis import config, grounding
from jarvis.adapters import base
from jarvis.features import extras, match
from jarvis.pipeline import Pipeline
from jarvis.segment import split
from test_bridge import ROUTER
from test_core import Fake, Recorder


@pytest.mark.parametrize("clause,action", [
    ("close it", "close_it"), ("undo that", "undo"), ("show history", "history"), ("what can you do", "help"),
    ("when I say work time, open notepad", "alias"), ("start dictation", "dictation"), ("convert 100 dollars to rupees", "currency"),
    ("pause this video", "media"), ("make the volume 100%", "volume"), ("delete everything", "clear_text"),
    ("click CTRL plus a", "press_key"), ("see the screen", "explain_screen"),
])
def test_phrases(clause, action):
    route = ROUTER.route(clause)
    assert (route.kind, route.action) == ("act", action), route


def test_clearing_asks_and_stray_numbers_do_nothing():
    assert ROUTER.route("delete everything").confirm
    assert ROUTER.route("One.").kind == "ignore"


def test_identical_links_are_one_target():
    items = [("My video", "link", (100, 100), "uia"), ("My video", "link", (600, 400), "uia")]
    assert len(grounding.rank("my video", items)) == 1


def make(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    fake = Fake()
    fake.args = []
    run = fake.run
    fake.run = lambda action, args: (fake.args.append(args), run(action, args))[1]
    return Pipeline(ROUTER, fake, Recorder(), fake.halt), fake


def test_alias_runs_its_commands(tmp_path, monkeypatch):
    assert split("when I say work time, open notepad and open spotify") == ["when I say work time, open notepad and open spotify"]
    p, fake = make(tmp_path, monkeypatch)
    config.write_json("aliases.json", {"work time": "scroll down and scroll up"})
    p.submit("work time")
    p.wait_idle()
    assert fake.ran == ["scroll", "scroll"]


def test_dictation_types_words_and_never_runs_them(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    fake.dictating = True
    p.submit("Shut down the computer.")
    p.submit("stop dictation")
    p.wait_idle()
    assert fake.ran == ["type_text", "dictation"] and fake.args[0]["text"] == "Shut down the computer. "


def test_planner_out_of_quota_is_skipped():
    chain = base.Chain("planner", {"chain": [{"adapter": "mock"}, {"adapter": "mock", "reply": "second"}]})
    calls = []

    def limited(*a, **k):
        calls.append(1)
        raise RuntimeError("HTTP 429: limit")
    chain.items[0][1].complete = limited
    assert chain.call("complete", []) == "second" and chain.call("complete", []) == "second" and len(calls) == 1


def test_money(monkeypatch):
    monkeypatch.setattr(extras, "rates", lambda: {"USD": 1, "NPR": 140})
    assert extras.parse_money("$5 in npr") == (5.0, "USD", "NPR")
    assert extras.parse_money("5 km to miles") is None
    assert extras.convert_money(2, "USD", "NPR") == "2.00 USD = 280.00 NPR"
    assert match("how much is an iphone").action == "price_check"


def test_select_all_then_delete_asks_first():
    route = ROUTER.route("Click CTRL plus a and add backspace.")
    assert route.action == "clear_text" and route.confirm
    from jarvis.router import parse_keys
    assert parse_keys("control a backspace") is None and parse_keys("control shift t") == "ctrl+shift+t"


def test_ocr_ignores_our_own_windows(monkeypatch):
    from jarvis import winio
    from jarvis.bridge import Bridge

    class OCR:
        def call(self, method, image):
            return [("click x", (110, 10, 20, 10)), ("Submit", (500, 500, 40, 10))]
    monkeypatch.setattr(winio, "own_rects", lambda: [(100, 0, 300, 60)])
    assert [t for t, _ in Bridge(OCR(), None).read_text(None)] == ["Submit"]
