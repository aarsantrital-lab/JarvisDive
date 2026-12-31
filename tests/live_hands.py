"""In-page search, scroll size and closing a panel, in a throwaway Brave window. Run: python tests/live_hands.py"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard  # noqa: E402  (protects every window that is already open)

from jarvis import config, winio
from jarvis.bridge import elements
from jarvis.executor import Executor

PAGE = """<title>JTEST video site</title><body style="font:18px Segoe UI;margin:0">
<form onsubmit="document.title='JTEST searched '+q.value;return false"><input id=q aria-label="Search" style="width:500px;font-size:20px;margin:12px"></form>
<div id=panel style="margin:12px">Details panel <button onclick="panel.remove();document.title='JTEST closed'">Close</button></div>
%s<script>addEventListener('scroll',()=>document.title='JTEST at '+Math.round(scrollY))</script>""" % "".join(f"<p>line {i}</p>" for i in range(300))

check = guard.Checks()
tmp = Path(__import__("tempfile").mkdtemp(prefix="jarvis-page-"))
(tmp / "page.html").write_text(PAGE, encoding="utf-8")
browser = guard.Browser((tmp / "page.html").as_uri())
ex = Executor(threading.Event(), config.load("settings"))
try:
    time.sleep(4)
    browser.focus()
    elements(browser.hwnd)
    count = len(winio.tabs(browser.hwnd))

    r = ex.run("search_web", {"query": "bijan bowen"})
    check("searches in the page's own box", winio.wait_for(lambda: "searched bijan bowen" in winio.title(browser.hwnd), 3), r.message)
    check("no new tab", len(winio.tabs(browser.hwnd)) == count, len(winio.tabs(browser.hwnd)))

    def position():
        title = winio.title(browser.hwnd)
        return int(title.split("JTEST at ")[1].split()[0]) if "JTEST at " in title else 0

    moved = {}
    for size in ("small", "", "large"):
        browser.focus()
        start = position()
        ex.run("scroll", {"where": "down", "size": size})
        time.sleep(1.0)
        moved[size or "normal"] = position() - start
    check("scroll sizes grow", 0 < moved["small"] < moved["normal"] < moved["large"], moved)
    check("a normal scroll is under half the screen", 200 < moved["normal"] < 600, moved)

    browser.focus()
    ex.run("scroll", {"where": "top"})
    time.sleep(1.0)
    r = ex.run("close_app", {"name": "details panel"})
    check("closes a panel on the page", winio.wait_for(lambda: "closed" in winio.title(browser.hwnd), 3), r.message)
finally:
    browser.close()
    check.summary()
