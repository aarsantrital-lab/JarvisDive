"""Regressions from the independent safety review."""
import datetime as dt
import threading

import pytest

from jarvis import config, router
from jarvis.audio import Listener
from jarvis.features.apps import is_read_only
from jarvis.features.daily import when
from jarvis.grounding import risky
from jarvis.pipeline import Pipeline, UI
from jarvis.results import Result
from jarvis.segment import split
from test_bridge import ROUTER
from test_core import Fake, Recorder


def make(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    fake = Fake()
    return Pipeline(ROUTER, fake, Recorder(), fake.halt), fake


def test_second_stop_is_never_swallowed():
    halts = []

    class P:
        busy, pending = False, None
        def submit(self, c): ...
        def halt(self): halts.append(1)

    class K:
        def correct(self, t): return t

    listener = Listener(None, None, P(), K(), None, UI(), {}, 0.5)
    listener.in_session = True
    listener.on_event(("partial", "Stop"))
    listener.on_event(("final", "Stop the video.", True))
    listener.on_event(("partial", "Stop"))
    assert len(halts) == 2


@pytest.mark.parametrize("command", ["git branch -d feature", "git branch -D main", "git diff --output=essay.docx",
                                     "git status\nRemove-Item -Recurse x", "git status; rm x", "remove-item x", "git push"])
def test_changing_commands_need_a_yes(command):
    assert not is_read_only(command)


def test_plain_looking_commands_still_run_at_once():
    for command in ("git status", "git log --oneline -5", "git branch -a", "ipconfig", "dir", "get-process", "ping google.com"):
        assert is_read_only(command), command


def test_a_stray_word_never_approves_something_risky(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    for reply in ("the", "bin", "recycle", "any", "just click it"):
        p._dispatch(router.Route("ask", say="?", options=[("Permanently empty the recycle bin", router.act("empty_bin", "x"))]))
        p.submit(reply)
        p.wait_idle()
    assert "empty_bin" not in fake.ran
    fake.ran.clear()                    # unrelated replies were taken as new commands
    p._dispatch(router.Route("ask", say="?", options=[("Permanently empty the recycle bin", router.act("empty_bin", "x"))]))
    p.submit("yes")
    p.wait_idle()
    assert fake.ran == ["empty_bin"]


def test_steps_behind_a_question_wait_for_the_answer(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    ran, gate = [], threading.Event()

    def run(action, args):
        ran.append(action)
        if action == "open":
            gate.wait(2)
            return Result(False, "Which app?", [("Code", router.act("launch", "Code", name="Code")), ("Codex", router.act("launch", "Codex", name="Codex"))])
        return Result(True, "ok")
    fake.run = run
    monkeypatch.setattr(p.router, "names", lambda: ["code"])      # the router is shared between test files
    p.submit("open code")
    p.submit("type hello world")
    gate.set()
    p.wait_idle()
    assert ran == ["open"]
    p.submit("one")
    p.wait_idle()
    assert ran == ["open", "launch", "type_text"]


@pytest.mark.parametrize("label", ["Delete 3 items", "pay rs 500", "Place order (3)", "Send 2 files", "Buy 1 get 1"])
def test_risky_labels_with_numbers(label):
    assert risky(label)


def test_reminder_times():
    monday = dt.datetime(2027, 1, 4, 15, 0)
    assert when("call Ram on friday at 5 pm", monday)[0] == dt.datetime(2027, 1, 8, 17, 0)
    assert when("tomorrow morning at 9 pay rent", monday)[0] == dt.datetime(2027, 1, 5, 9, 0)
    assert when("at 5 to practice piano for 30 minutes", monday)[0] == dt.datetime(2027, 1, 4, 17, 0)
    assert when("tomorrow evening at 7", monday)[0] == dt.datetime(2027, 1, 5, 19, 0)
    assert when("submit homework tomorrow", monday)[0] == dt.datetime(2027, 1, 5, 9, 0)


def test_reminder_sentences_stay_whole():
    assert len(split("remind me to save my work and close notepad")) == 1
    assert len(split("remind me to stretch and lock the laptop")) == 1
    assert len(split("add open the lab report to my to do list")) == 1
    assert split("set a timer for 5 minutes then open notepad")[-1] == "open notepad"


def test_dictated_actually_is_typed(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    fake.dictating, fake.draft = True, "earlier words"
    p.submit("Actually the meeting is on Friday.")
    p.wait_idle()
    assert fake.ran == ["type_text"]


def test_cancel_one_reminder_asks_which(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    from jarvis.features.daily import Daily
    box = Daily()
    for i in range(3):
        box.do_remind(f"in {i + 1} hours thing {i}")
    result = box.do_reminders(cancel="reminder")
    assert len(result.options) == 3 and len(config.read_json("reminders.json", [])) == 3
    assert box.do_reminders(cancel="reminder", every=True).options and len(config.read_json("reminders.json", [])) == 3
    box.do_reminders(**result.options[0][1].args)
    assert len(config.read_json("reminders.json", [])) == 2


@pytest.mark.parametrize("clause", ["don't close this tab", "do not close the window", "how to shut down a linux server?",
                                    "why did you close the tab?", "don't shut down"])
def test_negations_and_questions_never_act(clause):
    route = ROUTER.route(clause)
    assert route.action not in ("close_tab", "close_window", "close_app", "shutdown") and not (route.options and "Shut" in route.options[0][0]), route


@pytest.mark.parametrize("clause,action", [
    ("close the tab of youtube", "close_tab"), ("cancel the shutdown", "cancel_shutdown"), ("skip the ad", "click"), ("volume down 10", "volume_step"),
    ("search this page for osmosis", "find_on_page"), ("search in downloads for resume", "find_file"), ("write down buy eggs", "note"),
    ("put buy milk in my to do list", "note"), ("read my to do list to me", "notes"), ("i borrowed 500 from ram", "khata_add"),
    ("click the 3rd one", "open_result"), ("open the gmail tab", "switch_tab"), ("how many rupees is 20 dollars", "currency"),
    ("where is my resume file", "find_file"), ("i have a maths test on sunday", "add_exam"), ("stop everything", ""),
    ("cancel my alarm for 6 am", "reminders"), ("exit dictation", "dictation"), ("tell me the time", "clock"),
])
def test_edge_phrasings(clause, action):
    assert ROUTER.route(clause).action == action


@pytest.mark.parametrize("sentence", ["how do I copy and paste?", "what is a read and write operation?",
                                      "google how to shut down and restart a server", "in terminal, run pip list"])
def test_verb_pairs_are_not_two_commands(sentence):
    assert len(split(sentence)) == 1, split(sentence)


def test_type_then_press_enter_splits():
    assert split("type Kathmandu and press enter") == ["type Kathmandu", "press enter"]


@pytest.mark.parametrize("clause,action", [
    ("why is my pc lagging so much?", "diagnose"), ("what's 37 celsius in fahrenheit?", "calculate"), ("convert 70 kg to pounds", "calculate"),
    ("put chrome on the left side", "window"), ("show me the youtube tab", "switch_tab"), ("open one new tab", "press_key"),
    ("mute the video", "press_key"), ("find my resume", "find_file"), ("read this page to me", "read_aloud"),
    ("start focus mode for 45 minutes", "pomodoro"), ("remember that i left my charger in the library", "remember"),
])
def test_more_edge_phrasings(clause, action):
    assert ROUTER.route(clause).action == action


def test_fillers_between_commas_are_dropped():
    assert len(split("Uh, can you, like, open Spotify?")) == 1


def test_every_action_the_router_can_produce_has_a_handler():
    import inspect
    import re

    from jarvis import catalog, executor
    source = "".join(p.read_text(encoding="utf-8") for p in (config.ROOT / "jarvis").rglob("*.py"))
    named = set(re.findall(r"""\bact\(\s*["'](\w+)["']""", source)) | set(catalog.CATALOG)
    missing = sorted(n for n in named if not callable(getattr(executor.Executor, "do_" + n, None)))
    assert not missing, missing


def test_abandoned_steps_never_run_later(tmp_path, monkeypatch):
    p, fake = make(tmp_path, monkeypatch)
    typed = []
    fake.run = lambda action, args: (typed.append((action, args.get("text"))), Result(True, "ok"))[1]
    p.held = [(p.generation, router.act("type_text", "x", text="old words"))]
    p.pending = (None, [("a", router.act("lock", "a"))], 10 ** 9)
    p.submit("scroll down then")
    p.submit("take a screenshot")
    p._dispatch(router.Route("ask", say="?", options=[("Lock", router.act("lock", "Lock"))]))
    p.submit("one")
    p.wait_idle()
    assert ("type_text", "old words") not in typed


@pytest.mark.parametrize("reply", ["no", "nothing", "thank you", "don't save", "okay"])
def test_declining_a_name_question_saves_nothing(tmp_path, monkeypatch, reply):
    p, fake = make(tmp_path, monkeypatch)
    named = []
    p.followup = ("Saving", "What should I call it?", 10 ** 9, lambda said: named.append(said) or router.act("lock", "x"))
    p.submit(reply)
    p.wait_idle()
    assert named == [] and fake.ran == []


def test_spoken_commands_keep_their_dots():
    from jarvis.features.apps import spoken_command
    assert spoken_command("git add dot") == "git add ."
    assert spoken_command("git add .") == "git add ."
    assert spoken_command("cd dot dot") == "cd .."
    assert spoken_command("Python main dot py.") == "python main.py"
    assert spoken_command("git log dash dash one line") == "git log --oneline"


def test_stop_the_timer_is_about_timers():
    assert ROUTER.route("stop the timer").action == "reminders"
    assert ROUTER.route("pause the timer").action == "pomodoro"


def test_passwords_stay_out_of_clipboard_history(monkeypatch):
    from jarvis import winio
    from jarvis.features.organize import Organize
    monkeypatch.setattr(winio, "clipboard_is_private", lambda: False)
    box = Organize()
    for text in ("Sup3r$ecretPw", "Chapter 3: Optics", "https://example.com/A1?b=2"):
        box.remember_clip(text)
    assert "Sup3r$ecretPw" not in box.clips and len(box.clips) == 2
    monkeypatch.setattr(winio, "clipboard_is_private", lambda: True)
    box.remember_clip("from a password manager")
    assert len(box.clips) == 2


def test_restarting_a_pomodoro_keeps_the_minutes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    from jarvis.pomodoro import Pomodoro
    clock = [1_800_000_000.0]
    p = Pomodoro(clock=lambda: clock[0])
    p.start(25, 5)
    clock[0] += 20 * 60
    p.start(25, 5)
    assert sum(d["minutes"] for d in config.read_json("study.json", {}).values()) == 20


def test_no_junk_from_a_missing_name():
    from jarvis.features.learn import Learn
    from jarvis.features.organize import Organize
    assert Learn().do_add_exam("my", "friday").question
    assert Organize().do_study_plan("my").question
    assert Organize().do_new_folder("in documents").question
