"""Safety net for live tests. Import first. Windows that existed before the test (the user's Edge, the terminal
running the agent, anything else of theirs) can never receive input, be closed, moved or killed."""
import ctypes
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psutil
import win32con
import win32gui

from jarvis import winio

_existing = set()
win32gui.EnumWindows(lambda h, _: _existing.add(h) or True, None)
_pids = set(psutil.pids())


class Blocked(AssertionError):
    pass


def protected(hwnd):
    return bool(hwnd) and win32gui.GetAncestor(hwnd, 2) in _existing and win32gui.GetClassName(win32gui.GetAncestor(hwnd, 2)) not in (
        "Progman", "WorkerW", "Shell_TrayWnd")


def _guard_input(inp):
    system = inp.type == 1 and (inp.ki.wVk == 0x5B or ctypes.windll.user32.GetAsyncKeyState(0x5B) & 0x8000)   # Windows-key shortcuts
    if inp.type == 1 and not system:                    # keyboard goes to the foreground window
        target = win32gui.GetForegroundWindow()
        if protected(target):
            raise Blocked(f"keystroke into protected window {win32gui.GetWindowText(target)[:40]!r}")
    elif inp.type == 0 and inp.mi.dwFlags & ~0x0001:                      # buttons and wheel go to the window under the pointer
        target = win32gui.WindowFromPoint(win32gui.GetCursorPos())
        if protected(target):
            raise Blocked(f"mouse into protected window {win32gui.GetWindowText(win32gui.GetAncestor(target, 2))[:40]!r}")
    return _send(inp)


def _wrap(name, check):
    real = getattr(win32gui, name)

    def safe(hwnd, *args):
        if check(hwnd, args):
            raise Blocked(f"{name} on protected window {win32gui.GetWindowText(hwnd)[:40]!r}")
        return real(hwnd, *args)
    setattr(win32gui, name, safe)


_send, winio._send = winio._send, _guard_input
_wrap("PostMessage", lambda h, a: a[0] == win32con.WM_CLOSE and protected(h))
_wrap("ShowWindow", lambda h, a: a[0] in (win32con.SW_MINIMIZE, win32con.SW_HIDE, win32con.SW_MAXIMIZE) and protected(h))
_wrap("MoveWindow", lambda h, a: protected(h))
_wrap("SetWindowPos", lambda h, a: protected(h))
_kill = psutil.Process.kill
psutil.Process.kill = lambda self: _kill(self) if self.pid not in _pids else (_ for _ in ()).throw(Blocked(f"kill {self.pid}"))


class Browser:
    """A throwaway Brave window. Closing it cannot touch the user's browsers."""

    EXE = next((p for p in (r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
                            r"C:\Program Files\Google\Chrome\Application\chrome.exe") if Path(p).exists()), None)

    def __init__(self, *urls, mark="JTEST"):
        import subprocess
        self.mark = mark
        self.dir = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
        self.proc = subprocess.Popen([self.EXE, f"--user-data-dir={self.dir / 'profile'}", "--no-first-run", "--no-default-browser-check",
                                      "--start-maximized", "--new-window", *urls])
        self.hwnd = winio.wait_for(self.find, 25)

    def page(self, name, html):
        path = self.dir / name
        path.write_text(html, encoding="utf-8")
        return path.as_uri()

    def find(self):
        return next((w for w in winio.windows() if w not in _existing and winio.process_name(w) in ("brave.exe", "chrome.exe")
                     and self.mark.lower() in winio.title(w).lower()), None)

    def focus(self):
        if winio.foreground() != self.hwnd and not winio.focus(self.hwnd):
            raise Blocked("test window lost focus")

    def close(self):
        import shutil
        import time
        # Kill by profile folder: a polite close can stop at "close all tabs?" and leave the window behind.
        for p in psutil.process_iter(["name", "cmdline"]):
            if (p.info["name"] or "").lower() in ("brave.exe", "chrome.exe") and str(self.dir) in " ".join(p.info["cmdline"] or []):
                try:
                    _kill(p)
                except psutil.Error:
                    pass
        time.sleep(1.5)
        shutil.rmtree(self.dir, ignore_errors=True)


def close_browsers(folder):
    """Kill the test browser that was started with a profile under this folder."""
    b = Browser.__new__(Browser)
    b.dir = Path(folder)
    b.close()


class Checks:
    def __init__(self):
        self.results = []

    def __call__(self, name, ok, note=""):
        self.results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {ascii(str(note))[:220]}", flush=True)

    def summary(self):
        print(f"{sum(self.results)}/{len(self.results)} passed")
