"""Chat picking and clicks on a local fake chat page in a throwaway Edge window. Run: python tests/live_pick.py"""
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard  # noqa: E402  (protects every window that is already open)

import win32con
import win32gui

from jarvis import config, winio
from jarvis.adapters.base import Chain
from jarvis.bridge import Bridge
from jarvis.executor import Executor

PAGE = """<title>JTEST messenger</title><style>body{font:18px Segoe UI;margin:0}.row{width:320px;height:72px;border-bottom:1px solid #999;cursor:pointer}
#copilot{position:fixed;top:8px;right:8px}</style><button id=copilot onclick="document.title='JTEST COPILOT'">Chat</button>
%s<script>function pick(n){document.title='JTEST messenger opened '+n}</script>""" % "".join(
    f'<div class=row role=button onclick="pick(\'{n.split()[0]}\')">{n}<br><small>see you</small></div>'
    for n in ("Aarzu Thapa", "Sushil Rai", "Bibek Shrestha", "Prakriti Limbu"))

ex = Executor(threading.Event(), config.load("settings"))
ex.bridge = Bridge(Chain("ocr"), Chain("vision"))
results = []


def check(name, ok, note=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {ascii(note)[:200]}", flush=True)


tmp = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
(tmp / "list.html").write_text(PAGE, encoding="utf-8")
subprocess.Popen([guard.Browser.EXE, f"--user-data-dir={tmp / 'p'}", "--no-first-run",
                  "--no-default-browser-check", "--start-maximized", "--new-window", (tmp / "list.html").as_uri()])


def ours():
    return next((w for w in winio.windows() if "JTEST" in winio.title(w)), None)


try:
    hwnd = winio.wait_for(ours, 15)
    time.sleep(5)

    def step(name, action, args, expect):
        if winio.foreground() != hwnd and not winio.focus(hwnd):
            raise RuntimeError("test window lost focus")
        t = time.time()
        r = getattr(ex, "do_" + action)(**args)
        ok = bool(winio.wait_for(lambda: expect in winio.title(hwnd), 2)) if expect else r.ok
        check(f"{name} ({time.time() - t:.1f}s)", ok, f"{r.message} | {winio.title(hwnd)}")
        return r

    if not hwnd or not winio.focus(hwnd):
        check("test window in front", False)
    else:
        winio.window_image(hwnd)[0].resize((960, 510)).save(config.DATA / "page.png")
        step("first chat, not the Chat button", "open_row", {"n": 1}, "opened Aarzu")
        step("third chat by position", "open_row", {"n": 3}, "opened Bibek")
        r = step("show chats numbers the list", "show_numbers", {"rows": True}, "")
        check("four badges", bool(r.badges) and len(r.badges) == 4, str(r.badges))
        step("pick number two", "pick", {"n": 2}, "opened Sushil")
        step("click a name as spelled", "click", {"target": "prakriti limbu"}, "opened Prakriti")
        r = step("sound-alike name offers or opens", "click", {"target": "arzu"}, "")
        if r.options:
            route = r.options[0][1]
            step("choosing the offer opens it", route.action, route.args, "opened Aarzu")
        else:
            check("sound-alike opened directly", bool(winio.wait_for(lambda: "opened Aarzu" in winio.title(hwnd), 3)), winio.title(hwnd))
finally:
    if w := ours():
        win32gui.PostMessage(w, win32con.WM_CLOSE, 0, 0)
    time.sleep(2)
    guard.close_browsers(tmp)
    print(f"{sum(results)}/{len(results)} passed")
