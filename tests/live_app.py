"""Starts the real app and drives it through Spotlight with the keyboard. Run: python tests/live_app.py"""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guard
import psutil
import win32gui
import win32process

from jarvis import config, winio

check = guard.Checks()
env = dict(os.environ, JARVIS_NO_SETUP="1")
log = config.DATA / "jarvis.log"
start_size = log.stat().st_size if log.exists() else 0
keep = {n: (config.DATA / n).read_bytes() for n in ("recent.json", "history.jsonl", "study.json", "pomodoro.json", "exams.json", "notes.json")
        if (config.DATA / n).exists()}
app = subprocess.Popen([sys.executable, "-m", "jarvis"], cwd=config.ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
pads = set()


def tree():
    return {app.pid} | {p.pid for p in psutil.Process(app.pid).children(recursive=True)}


def ours():
    ids, found = tree(), []

    def each(h, _):
        if win32gui.IsWindowVisible(h) and win32process.GetWindowThreadProcessId(h)[1] in ids:
            left, top, right, bottom = win32gui.GetWindowRect(h)
            found.append((win32gui.GetWindowText(h), right - left, bottom - top, h))

    win32gui.EnumWindows(each, None)
    return found


def spotlight(command, wait=2.0):
    winio.focus(pad)
    winio.press("ctrl+alt+space")
    if not winio.wait_for(lambda: win32process.GetWindowThreadProcessId(winio.foreground())[1] in tree(), 4):
        raise RuntimeError("spotlight did not open")
    time.sleep(0.3)
    winio.type_text(command, lambda: False)
    time.sleep(0.4)
    winio.press("enter")
    time.sleep(wait)


try:
    time.sleep(8)
    check("app is running", app.poll() is None)
    before = {p.pid for p in psutil.process_iter()}
    os.startfile(r"shell:AppsFolder\{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\notepad.exe")
    pad = winio.wait_for(lambda: next((w for w in winio.windows() if winio.process_name(w) == "notepad.exe" and w not in guard._existing), None), 10)
    pads = {p.pid for p in psutil.process_iter(["name"]) if p.info["name"] == "notepad.exe" and p.pid not in before}

    spotlight("type written from spotlight")
    winio.focus(pad)
    check("spotlight types into the window you were in", "written from spotlight" in (winio.focused_text() or ""), winio.focused_text())
    spotlight("start a 25 minute pomodoro")
    check("pixel pomodoro appears", any(w == 252 and h == 330 for _, w, h, _ in ours()), [(t, w, h) for t, w, h, _ in ours()])
    spotlight("pause the pomodoro")
    spotlight("open study hub", 3)
    hub = next((h for t, _, _, h in ours() if t == "JARVIS Study Hub"), None)
    check("study hub opens", bool(hub), [t for t, *_ in ours()])
    if hub:
        winio.window_image(hub)[0].save(config.DATA / "live_hub.png")
        win32gui.PostMessage(hub, 0x10, 0, 0)
        time.sleep(0.5)
    spotlight("what can you do", 2)
    check("help panel shows", any(w == 440 for _, w, _, _ in ours()), [(t, w, h) for t, w, h, _ in ours()])
    winio.window_image(next(h for _, w, _, h in ours() if w == 440))[0].save(config.DATA / "live_panel.png") if any(w == 440 for _, w, _, _ in ours()) else None
    spotlight("close panel", 1)
    check("panel closes", not any(w == 440 for _, w, _, _ in ours()))
    spotlight("stop the pomodoro")
    check("pomodoro hides on stop", not any(w == 252 and h == 330 for _, w, h, _ in ours()))
    spotlight("set a timer for 3 seconds", 7)
    reminded = config.read_json("reminders.json", [])
    check("timer fires in the running app", not any(r["text"] == "Timer" for r in reminded), reminded)
    spotlight("shut down the pc", 2)
    check("shutdown asks first", any(w > 400 and h > 100 and w < 600 for _, w, h, _ in ours()), [(w, h) for _, w, h, _ in ours()])
    winio.press("ctrl+alt+x")
    time.sleep(1)
    second = subprocess.run([sys.executable, "-m", "jarvis"], cwd=config.ROOT, env=env, timeout=30)
    check("second instance exits", second.returncode == 0 and app.poll() is None)
    shown = winio.wait_for(lambda: any(w == 660 and h == 470 for _, w, h, _ in ours()), 3)
    check("launching again shows Spotlight in the running copy", shown, [(w, h) for _, w, h, _ in ours()])
    winio.press("esc")
    time.sleep(0.5)
    with open(log, encoding="utf-8", errors="replace") as f:
        f.seek(start_size)
        errors = [line[:160] for line in f if " ERROR " in line or "CRITICAL" in line or line.startswith("Traceback")]
    check("no errors logged", not errors, errors[:3])
except Exception as e:
    import traceback
    traceback.print_exc()
    check("run", False, repr(e))
finally:
    try:
        for p in psutil.Process(app.pid).children(recursive=True):
            p.kill()
        app.kill()
    except psutil.Error:
        pass
    for pid in pads:
        try:
            psutil.Process(pid).kill()
        except psutil.Error:
            pass
    for name in ("recent.json", "history.jsonl", "study.json", "pomodoro.json", "exams.json", "notes.json"):
        if name in keep:
            (config.DATA / name).write_bytes(keep[name])
        else:
            (config.DATA / name).unlink(missing_ok=True)
    check.summary()
