"""Drives the real desktop, touching only windows it opens (new Notepad, throwaway Edge profile).
Run: python tests/live_check.py   (keep hands off the keyboard for about a minute). Never runs shutdown."""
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

import psutil
import win32con
import win32gui

from jarvis import config, winio
from jarvis.executor import Executor

halt = threading.Event()
ex = Executor(halt, config.load("settings"))
results = []


def check(name, ok, note=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {ascii(note)}", flush=True)


def pids(name):
    return {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == name}


def notepad():
    before = pids("notepad.exe")
    r = ex.run("open", {"name": "notepad"})
    mine = pids("notepad.exe") - before
    try:
        check("open notepad", r.ok and bool(mine), r.message)
        if not mine or winio.process_name(winio.foreground()) != "notepad.exe":
            return check("notepad in front", False, "skipped typing")
        r = ex.run("type_text", {"text": "Hello from JARVIS, namaste 123."})
        check("notepad typing end to end", r.ok and r.message == "Typed", r.message)
        winio.press("ctrl+a")
        winio.press("delete")
        threading.Timer(0.4, lambda: (halt.set(), ex.panic())).start()
        try:
            ex.run("type_text", {"text": "abcdefghij" * 60})
            check("panic stops typing", False, "typing finished")
        except Exception as e:
            typed = len(winio.focused_text() or "")
            check("panic stops typing mid-action", type(e).__name__ == "Halted" and 0 < typed < 300, f"{typed} of 600 chars")
        halt.clear()
    finally:
        for pid in mine:
            psutil.Process(pid).kill()


def browser():
    edge = guard.Browser.EXE
    if not edge:
        return check("test browser available", False)
    tmp = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
    pages = []
    for i, name in enumerate(["JTEST long", "JTEST dup", "JTEST other", "JTEST dup"]):
        page = tmp / f"p{i}.html"
        page.write_text(f"<title>{name}</title><body>{''.join(f'<p>line {n}</p>' for n in range(400))}"
                        "<script>addEventListener('keydown',e=>{if(e.key=='f')document.title='JTEST fkey'})</script>", encoding="utf-8")
        pages.append(page.as_uri())
    proc = subprocess.Popen([str(edge), f"--user-data-dir={tmp / 'profile'}", "--no-first-run", "--no-default-browser-check", "--new-window", *pages])

    def ours():
        return next((w for w in winio.windows() if "JTEST" in winio.title(w)), None)
    try:
        hwnd = winio.wait_for(ours, 15)
        if not hwnd:
            return check("test browser window", False)
        time.sleep(3)
        if not winio.focus(hwnd):
            return check("test browser in front", False)
        names = [n for n, _ in winio.tabs(hwnd)]
        check("reads tab names", sum("JTEST" in n for n in names) == 4, str(names))
        if sum("JTEST" in n for n in names) != 4:
            return
        def run(action, args):
            """Never act unless the test window is the one in front."""
            fg = winio.foreground()
            if fg != hwnd and not winio.focus(hwnd):
                raise RuntimeError(f"test window lost focus to {winio.process_name(fg)}: {winio.title(fg)!r}")
            print("    front:", winio.process_name(winio.foreground()), ascii(winio.title(winio.foreground())), "tabs:", len(winio.tabs(hwnd)))
            return ex.run(action, args)
        run("press_key", {"keys": "f"})
        check("F reaches the page", bool(winio.wait_for(lambda: "fkey" in winio.title(hwnd), 2)), winio.title(hwnd))
        r = run("switch_tab", {"name": "other"})
        check("switch tab by name", r.ok, r.message)
        # click inside the page so keys and wheel reach it
        winio.set_cursor_over(hwnd)
        time.sleep(0.5)
        r = run("scroll", {"where": "down"})
        check("scroll down", r.message == "Scrolled down", r.message)
        r = run("scroll", {"where": "up"})
        check("scroll up returns", r.message == "Scrolled up", r.message)
        run("switch_tab", {"name": "fkey"})
        import uiautomation as auto
        check("page keeps keyboard focus after switching to another tab", auto.GetFocusedControl().ControlTypeName != "TabItemControl", auto.GetFocusedControl().ControlTypeName)
        r = run("close_tab", {"duplicate": True, "n": 2})
        names = [n for n, _ in winio.tabs(hwnd)]
        check("close 2nd duplicate tab", r.ok and len(names) == 3 and names[1].startswith("JTEST dup") and names[2].startswith("JTEST other"), f"{r.message} {names}")
        r = run("close_tab", {})
        check("close tab leaves the window", r.ok and win32gui.IsWindow(hwnd) and len(winio.tabs(hwnd)) == 2, r.message)
        r = run("window", {"op": "maximize"})
        check("maximize", r.ok, r.message)
        r = run("window", {"op": "snap_left"})
        check("snap left", r.ok, r.message)
        r = run("close_window", {})
        if r.options:                   # "close all tabs?": answer with the first non-cancel button
            route = next(route for label, route in r.options if label.lower() not in ("cancel", "no"))
            ex.run(route.action, route.args)
        check("close window closes the window (answering its dialog)", bool(winio.wait_for(lambda: not win32gui.IsWindow(hwnd), 3)),
              [label for label, _ in r.options] or r.message)
    finally:
        if hwnd := ours():
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        time.sleep(2)
        proc.poll()
        guard.close_browsers(tmp)


def system():
    for action, name in (("open_settings", "Settings opens (no vision)"), ("open_search", "Search opens (no vision)")):
        r = ex.run(action, {})
        check(name, r.ok, r.message)
        if r.ok:
            if action == "open_settings":
                win32gui.PostMessage(winio.foreground(), win32con.WM_CLOSE, 0, 0)
            else:
                winio.press("esc")
        time.sleep(1.5)


if __name__ == "__main__":
    for part in (sys.argv[1:] or ["notepad", "browser", "system"]):
        try:
            globals()[part]()
        except Exception as e:
            check(part, False, repr(e))
    print(f"{sum(results)}/{len(results)} passed")
