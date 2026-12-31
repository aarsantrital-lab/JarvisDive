"""Phase 2 against the real desktop and real models, in a throwaway Edge profile showing a local fake chat page.
Run: python tests/live_bridge.py [steps|vision|youtube]   (hands off the keyboard; uses a few Groq and Holo calls)"""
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
from jarvis.grounding import Grounder
from jarvis.planner import Planner

PAGE = """<title>JTEST chat</title><style>body{font:18px Segoe UI;margin:30px}.chat{padding:14px;border:1px solid #999;width:300px;cursor:pointer}
canvas{display:block;margin:30px 0}</style>
<div class=chat role=button onclick="pick('Ram')">Ram</div><div class=chat role=button onclick="pick('Sam')">Sam</div>
<p id=who>No chat open</p><textarea id=box rows=3 cols=40 aria-label="Message"></textarea>
<button onclick="document.title='JTEST SENT'">Send</button><canvas id=c width=600 height=160></canvas>
<script>function pick(n){who.textContent='Chat with '+n;document.title='JTEST chat '+n;box.focus()}
const g=c.getContext('2d');g.fillStyle='#d33';g.beginPath();g.arc(470,80,22,0,7);g.fill();
c.onclick=e=>{if(Math.hypot(e.offsetX-470,e.offsetY-80)<=24)document.title='JTEST DOT'}</script>"""


def main(parts):
    halt, results = threading.Event(), []
    settings = config.load("settings")
    ex = Executor(halt, settings)
    vision = Chain("vision")
    ex.bridge, ex.planner = Bridge(Chain("ocr"), vision), Planner(Chain("planner"), settings["sites"])

    def check(name, ok, note=""):
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {ascii(note)}", flush=True)

    tmp = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
    (tmp / "chat.html").write_text(PAGE, encoding="utf-8")
    edge = guard.Browser.EXE
    subprocess.Popen([edge, f"--user-data-dir={tmp / 'profile'}", "--no-first-run", "--no-default-browser-check",
                      "--start-maximized", "--new-window", (tmp / "chat.html").as_uri()])

    def ours():
        return next((w for w in winio.windows() if "JTEST" in winio.title(w)), None)

    def run(action, args):
        if winio.foreground() != hwnd and not winio.focus(hwnd):
            raise RuntimeError("test window lost focus")
        t = time.time()
        result = getattr(ex, "do_" + action)(**args)
        print(f"    {action} {time.time() - t:.1f}s -> {ascii(result.message)}")
        return result

    try:
        hwnd = winio.wait_for(ours, 15)
        time.sleep(3)
        if not hwnd or not winio.focus(hwnd):
            return check("test window in front", False)
        if "steps" in parts:
            state = ex.bridge.packet(hwnd, "reply to Sam")
            check("state packet has page controls", any("Sam" in c for c in state["controls"]), state["controls"][:8])
            run("plan", {"goal": "reply something nice to Sam"})
            value = winio.focused_text() or ""
            check("plan opens Sam and leaves an unsent draft", "Sam" in winio.title(hwnd) and "SENT" not in winio.title(hwnd) and bool(ex.draft) and ex.draft in value and len(ex.draft.split()) >= 3 and "message" != ex.draft.lower().split()[-1], value)
            run("amend", {"change": "say see you tomorrow instead"})
            value = (winio.focused_text() or "").lower()
            check("barge-in edits the draft", "tomorrow" in value and "instead" not in value, value)
            r = run("click", {"target": "send"})
            check("clicking Send asks first", not r.ok and bool(r.options) and "SENT" not in winio.title(hwnd), r.message)
            r = run("click", {"target": "the delete button"})
            check("absent target is not clicked", not r.ok and not r.options, r.message)
        if "vision" in parts:
            r = run("click", {"target": "the red dot"})
            check("Holo grounding with hover-verify clicks a canvas target", bool(winio.wait_for(lambda: "DOT" in winio.title(hwnd), 2)), r.message)
        if "youtube" in parts:
            r = run("latest_video", {"channel": "bijan bowen"})
            check("latest video by channel", r.ok and "Bijan" in r.message, r.message)
    finally:
        if hwnd := ours():
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        time.sleep(2)
        guard.close_browsers(tmp)
        print(f"{sum(results)}/{len(results)} passed")


if __name__ == "__main__":
    main(sys.argv[1:] or ["steps", "vision"])