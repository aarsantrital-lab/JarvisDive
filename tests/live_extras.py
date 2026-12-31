"""Follow-ups, undo, dictation and aliases through the real pipeline, in a Notepad it opens. Run: python tests/live_extras.py"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psutil
import win32gui

from jarvis import config, winio
from jarvis.adapters.base import Chain
from jarvis.executor import Executor
from jarvis.pipeline import Pipeline, UI
from jarvis.router import Router

config.DATA = Path(tempfile.mkdtemp(prefix="jarvis-test-data-"))      # your notes and history stay untouched
settings = config.load("settings")
halt = threading.Event()
ex = Executor(halt, settings)
model = Chain("intent")
said = []


class Screen(UI):
    def status(self, state, label="", detail=""):
        said.append(label)

    def ask(self, question, options, marks=()):
        said.append(question)


router = Router(lambda t: model.call("classify", t), settings["thresholds"], lambda: False, [*settings["sites"], *settings["apps"]])
p = Pipeline(router, ex, Screen(), halt)
results = []


def check(name, ok, note=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {ascii(note)[:160]}", flush=True)


def say(*clauses):
    for clause in clauses:
        p.submit(clause, "typed")
        p.wait_idle()
        time.sleep(0.4)


def text():
    return (winio.focused_text() or "").replace("\r", "").replace("\n", "|")


def pids():
    return {x.pid for x in psutil.process_iter(["name"]) if (x.info["name"] or "").lower() == "notepad.exe"}


before, volume = pids(), winio.get_volume()
try:
    say("open notepad")
    mine = pids() - before
    hwnd = winio.foreground()
    if not mine or winio.process_name(hwnd) != "notepad.exe":
        check("notepad opened in front", False, said[-2:])
    else:
        say("type hello there")
        check("type", "hello there" in text(), text())
        say("undo that")
        check("undo typing", "hello there" not in text(), text())
        say("start dictation", "open the window and shut down", "new line", "second line", "stop dictation")
        check("dictation types commands as words", "shut down" in text() and "second line" in text(), text())
        say("delete everything")
        check("delete everything waits for yes", "second line" in text() and bool(p.pending), said[-1])
        say("yes")
        check("delete everything clears", text() == "", text())
        say("undo that")
        check("undo brings the text back", "second line" in text(), text())
        config.write_json("aliases.json", {"greet me": "type good morning"})
        say("greet me")
        check("alias runs", "good morning" in text(), text())
        say("set volume to 23%")
        check("set volume", abs(winio.get_volume() - 0.23) < 0.02, said[-1])
        say("undo that")
        check("undo volume", abs(winio.get_volume() - volume) < 0.02, winio.get_volume())
        say("minimize this window")
        check("minimize", win32gui.IsIconic(hwnd))
        say("undo that")
        check("undo minimize", not win32gui.IsIconic(hwnd))
        winio.focus(hwnd)
        winio.press("ctrl+a")
        winio.press("delete")           # an empty Notepad closes without a save prompt
        say("close it")
        check("close it closes the app just opened", not win32gui.IsWindow(hwnd), said[-1])
    say("show history")
    check("history", any("recent actions" in s for s in said), said[-1])
finally:
    winio.set_volume(volume)
    for pid in pids() - before:
        psutil.Process(pid).kill()
    print(f"{sum(results)}/{len(results)} passed")
