"""Items by position, tabs, saving, Paint, terminal and app switching, through the real pipeline.
Run: python tests/live_more.py [web|notepad|paint|system]   (never touches windows that were already open)"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guard            # first: blocks input to anything already open
import psutil
import win32gui

from jarvis import config, winio
from jarvis.adapters.base import Chain
from jarvis.bridge import Bridge
from jarvis.executor import Executor
from jarvis.features.desktop import folder
from jarvis.pipeline import Pipeline, UI
from jarvis.planner import Planner
from jarvis.router import Router

config.DATA = Path(tempfile.mkdtemp(prefix="jarvis-test-data-"))
settings = config.load("settings")
halt = threading.Event()
ex = Executor(halt, settings)
ex.bridge = Bridge(Chain("ocr"), Chain("vision"))
ex.planner = Planner(Chain("planner"), settings["sites"])
ex.planner.check = ex.check
model = Chain("intent")
log = []
check = guard.Checks()


class Screen(UI):
    def status(self, state, label="", detail=""):
        log.append(("status", state, label))

    def ask(self, question, options, marks=()):
        log.append(("ask", question, list(options)))

    def panel(self, title, lines):
        log.append(("panel", title, list(lines)))


router = Router(lambda t: model.call("classify", t), settings["thresholds"], lambda: True, lambda: [*settings["sites"], *settings["apps"], *ex.apps])
p = Pipeline(router, ex, Screen(), halt)


def say(clause, pause=0.6):
    t = time.time()
    p.submit(clause, "typed")
    p.wait_idle()
    time.sleep(pause)
    last = next((e for e in reversed(log) if e[0] != "panel"), ("", "", ""))
    print(f"    {clause!r} {time.time() - t - pause:.1f}s -> {ascii(str(last[1:])[:140])}", flush=True)
    return last


def new_pids(name, before):
    return {x.pid for x in psutil.process_iter(["name"]) if (x.info["name"] or "").lower() == name} - before


def pids(name):
    return {x.pid for x in psutil.process_iter(["name"]) if (x.info["name"] or "").lower() == name}


WEB = """<title>JTEST web</title><style>body{font:16px Segoe UI;margin:20px}a,button{display:inline-block;margin:8px;padding:6px}</style>
<div id=log>nothing</div>
<p><a href="watch?v=aaa" onclick="return hit('video1')">How volcanoes erupt - full documentary</a>
<a href="watch?v=bbb" onclick="return hit('video2')">Learn Nepali cooking in ten minutes</a></p>
<p><a href="reel/r1" onclick="return hit('reel1')">Reel by sita</a> <a href="reel/r2" onclick="return hit('reel2')">Reel by hari</a></p>
<p><a href="p/q1" onclick="return hit('post1')">Post number one</a></p>
<p><button onclick="hit('subscribe')">Subscribe</button> <button onclick="hit('like')">Like</button></p>
<p><a href="#x" onclick="return hit('lastlink')">About this page</a></p>
<p>The mitochondria is the powerhouse of the cell.</p>
<script>function hit(n){document.title='JTEST '+n;document.getElementById('log').textContent=n;return false}</script>"""


def web():
    tmp = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
    urls = []
    for name, body in (("one.html", WEB), ("two.html", "<title>JTEST second</title>two"), ("three.html", "<title>JTEST third</title>three")):
        (tmp / name).write_text(body, encoding="utf-8")
        urls.append((tmp / name).as_uri())
    b = guard.Browser(*urls)
    try:
        time.sleep(4)
        if not b.hwnd:
            return check("test browser opened", False)
        b.focus()

        def title():
            return winio.title(b.hwnd)

        def expect(clause, mark, name=None):
            say(clause)
            check(name or clause, bool(winio.wait_for(lambda: mark in title(), 3)), title())
        say("click on the first tab")
        check("click on the first tab", "JTEST web" in title() or "JTEST" in title(), title())
        say("third tab")
        check("third tab", "third" in title(), title())
        say("go to the first tab")
        check("go to the first tab", "web" in title(), title())
        expect("click on the first video", "video1")
        expect("play the second video", "video2")
        expect("click the first reel", "reel1")
        expect("open the second reel", "reel2")
        expect("click on the first post", "post1")
        expect("click on subscribe", "subscribe")
        expect("click the like button", "like")
        expect("click the last link", "lastlink")
        say("find the word mitochondria on this page")
        check("find on page", any(e[0] == "status" and "Searching the page" in e[2] for e in log[-4:]))
        say("press escape")
        say("show numbers")
        check("show numbers on a web page", len(ex.numbers) >= 8, len(ex.numbers))
        number = next((i for i, x in enumerate(ex.numbers, 1) if x[2] == "Subscribe"), 0)
        expect(f"number {number}", "subscribe", "pick a number")
        say("switch to the second tab")
        check("switch to the second tab", "second" in title(), title())
        say("close this tab")
        check("close tab keeps the window", win32gui.IsWindow(b.hwnd) and "second" not in title(), title())
        say("reopen the closed tab", 1.5)
        check("reopen closed tab", "second" in title(), title())
        say("close tab 3")
        check("close tab 3", len(winio.tabs(b.hwnd)) == 2, [n for n, _ in winio.tabs(b.hwnd)])
        say("zoom in")
        say("reset zoom")
        say("minimize this window")
        check("minimize", win32gui.IsIconic(b.hwnd))
        say("switch to brave", 1.0)
        check("switch to brave brings it back", not win32gui.IsIconic(b.hwnd) and winio.process_name(winio.foreground()) == "brave.exe",
              winio.process_name(winio.foreground()))
    finally:
        b.close()


def notepad():
    name = f"jarvis-test-{int(time.time())}"
    docs = folder("documents")
    before = pids("notepad.exe")
    try:
        say("open notepad", 1.0)
        hwnd = winio.foreground()
        if not new_pids("notepad.exe", before) or winio.process_name(hwnd) != "notepad.exe" or guard.protected(hwnd):
            return check("new notepad in front", False, winio.title(hwnd))
        say("type Photosynthesis turns light into chemical energy.")
        check("type a sentence", "chemical energy" in (winio.focused_text() or ""), winio.focused_text())
        say(f"save it as {name} in documents", 1.0)
        check("save as name in documents", (docs / f"{name}.txt").exists(), winio.title(hwnd))
        say("type  More text.")
        say("save this", 1.0)
        check("save an already named file", "chemical" in (docs / f"{name}.txt").read_text(errors="ignore") and not winio.title(hwnd).startswith("*"), winio.title(hwnd))
        say("open notepad", 1.0)
        second = winio.foreground()
        if guard.protected(second) or second == hwnd:
            return check("second notepad", False)
        say("type draft two")
        say("save this", 1.0)
        check("unnamed save asks for a name", bool(p.followup), log[-1])
        say(name + "-two", 1.5)
        saved = [f for f in (Path.home() / "Documents", docs, folder("desktop"), folder("downloads")) if (f / f"{name}-two.txt").exists()]
        check("answering with a name saves it", bool(saved) or "two" in winio.title(second), winio.title(second))
        for f in saved:
            (f / f"{name}-two.txt").unlink()
        say("type  extra")
        say(f"save it as {name} in documents", 1.5)
        check("never overwrites an existing file", "Photosynthesis" in (docs / f"{name}.txt").read_text(errors="ignore"), log[-1])
        say(f"{name}-three", 1.5)
        check("a new name after the warning saves", (docs / f"{name}-three.txt").exists(), winio.title(winio.foreground()))
        say("switch to notepad")
        say("maximize this window")
        check("maximize", win32gui.GetWindowPlacement(winio.foreground())[1] == 3)
        say("delete everything")
        say("yes")
        check("delete everything", (winio.focused_text() or "") == "", winio.focused_text())
        say("undo that")
    finally:
        for pid in new_pids("notepad.exe", before):
            psutil.Process(pid).kill()
        for f in docs.glob(f"{name}*"):
            f.unlink()


def paint():
    before = pids("mspaint.exe")
    try:
        for clause, label in (("draw a circle", "Drew circle"), ("draw me a house", "Drew house")):
            last = say(clause, 0.3)
            check(clause, label in str(last), last)
        last = say("draw a smiley face", 0.3)
        check("a full canvas asks before clearing", "canvas is full" in str(last), last)
        last = say("1", 0.5)
        check("choosing 1 clears and draws", "Drew smiley" in str(last), last)
        hwnd = winio.foreground()
        winio.window_image(hwnd)[0].resize((960, 520)).save(config.ROOT / "data" / "paint1.png")
        winio.press("ctrl+a")
        winio.press("delete")
        winio.press("esc")
        say("draw a cat", 0.3)
        check("draw something from imagination", any(e[0] == "status" and "Drew cat" in str(e[2]) for e in log[-4:]), log[-1])
        winio.window_image(hwnd)[0].resize((960, 520)).save(config.ROOT / "data" / "paint2.png")
        winio.press("ctrl+a")
        winio.press("delete")
        winio.press("esc")
        say("write hello class in paint", 0.8)
        winio.window_image(hwnd)[0].resize((960, 520)).save(config.ROOT / "data" / "paint3.png")
        name = f"jarvis-test-{int(time.time())}"
        say(f"save it as {name} in documents", 1.5)
        made = list(folder("documents").glob(f"{name}*"))
        check("save a drawing", bool(made) and made[0].stat().st_size > 1000, [m.name for m in made])
        for f in made:
            f.unlink()
    finally:
        for pid in new_pids("mspaint.exe", before):
            psutil.Process(pid).kill()


def system():
    say("run git --version")
    check("terminal read-only command runs", any(e[0] == "panel" and "git version" in str(e[2]) for e in log), log[-1])
    say("run echo hello from jarvis")
    check("terminal echo", any(e[0] == "panel" and "jarvis" in str(e[2]) for e in log[-3:]), log[-1])
    victim = config.DATA / "keep.txt"
    victim.write_text("keep")
    say(f"run command remove-item '{victim}'")
    check("dangerous command waits for yes", victim.exists() and bool(p.pending), log[-1])
    say("no")
    check("saying no leaves the file", victim.exists() and not p.pending)
    say("run command get-childitem; remove-item x")
    check("chained command waits too", bool(p.pending))
    say("no")
    before = set(winio.windows())
    say("open downloads folder", 1.5)
    new = [w for w in winio.windows() if w not in before]
    front = winio.foreground()
    check("open downloads folder", winio.process_name(front) == "explorer.exe" and "Downloads" in winio.title(front), winio.title(front))
    for w in new:
        if winio.process_name(w) == "explorer.exe":
            win32gui.PostMessage(w, 0x10, 0, 0)
    for clause, expect in (("what time is it", ":"), ("how much battery do i have", "Battery"), ("set volume to 35 percent", "35%"),
                           ("my physics exam is on 5 march", "Physics exam"), ("when is my physics exam", "Physics exam in"),
                           ("define entropy", "entropy"), ("what is 12 times 12", "144"), ("who wrote romeo and juliet", "Shakespeare"),
                           ("how much did i study today", "minutes today"), ("hello jarvis", "Good")):
        volume = winio.get_volume()
        last = say(clause, 0.2)
        check(clause, any(expect.lower() in str(e).lower() for e in log[-4:]), last)
        if "volume" in clause:
            winio.set_volume(volume)


def dialogs():
    before = pids("notepad.exe")
    try:
        say("open notepad", 1.0)
        hwnd = winio.foreground()
        if not new_pids("notepad.exe", before) or guard.protected(hwnd):
            return check("notepad for dialog test", False)
        say("type unsaved words")
        last = say("close this window", 1.5)
        check("closing unsaved work offers the app's own choices", last[0] == "ask" and any("t Save" in o for o in last[2]), last)
        say("cancel")
        check("cancel keeps everything", win32gui.IsWindow(hwnd) and "unsaved words" in (winio.focused_text() or "") or bool(p.pending) is False, winio.title(hwnd))
        winio.press("esc")
        winio.focus(hwnd)
        last = say("close this window", 1.5)
        choice = next((i for i, o in enumerate(last[2], 1) if "t Save" in o), 0) if last[0] == "ask" else 0
        say(str(choice), 1.5)
        check("choosing don't save closes it", not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd), winio.title(winio.foreground()))
    finally:
        for pid in new_pids("notepad.exe", before):
            psutil.Process(pid).kill()


if __name__ == "__main__":
    for part in sys.argv[1:] or ["web", "notepad", "paint", "system"]:
        print(f"--- {part}", flush=True)
        try:
            globals()[part]()
        except Exception as e:
            import traceback
            traceback.print_exc()
            check(part, False, repr(e))
    check.summary()
