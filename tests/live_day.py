"""The real app: a ringing timer, the Today window and Spotlight, driven by typing. Data is put back afterwards.
Run: python tests/live_day.py"""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guard                                           # noqa: E402
import mss
import psutil
import win32gui
import win32process
from PIL import Image

from jarvis import config, winio

check = guard.Checks()
env = dict(os.environ, JARVIS_NO_SETUP="1")
log = config.DATA / "jarvis.log"
start_size = log.stat().st_size if log.exists() else 0
NAMES = ("recent.json", "history.jsonl", "shopping.json", "reminders.json", "notes.json")
keep = {n: (config.DATA / n).read_bytes() for n in NAMES if (config.DATA / n).exists()}
settings = (config.CONFIG / "settings.yaml").read_bytes()
shots, pads = [], set()
app = subprocess.Popen([sys.executable, "-m", "jarvis"], cwd=config.ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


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
    winio.focus(pad)                    # the hotkey must never be typed into one of the user's own windows
    winio.press("ctrl+alt+space")
    if not winio.wait_for(lambda: win32process.GetWindowThreadProcessId(winio.foreground())[1] in tree(), 4):
        raise RuntimeError("spotlight did not open")
    time.sleep(0.3)
    winio.type_text(command, lambda: False)
    time.sleep(0.4)
    winio.press("enter")
    time.sleep(wait)


def shot():
    with mss.mss() as s:
        grab = s.grab(s.monitors[1])
    shots.append(Image.frombytes("RGB", grab.size, grab.bgra, "raw", "BGRX").resize((960, 540)))


def named(title):
    return next((h for t, _, _, h in ours() if t == title), None)


def panel():
    return any(w == 440 for _, w, _, _ in ours())


try:
    time.sleep(8)
    before = {p.pid for p in psutil.process_iter()}
    os.startfile(r"shell:AppsFolder\{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\notepad.exe")
    pad = winio.wait_for(lambda: next((w for w in winio.windows() if winio.process_name(w) == "notepad.exe" and w not in guard._existing), None), 10)
    pads = {p.pid for p in psutil.process_iter(["name"]) if p.info["name"] == "notepad.exe" and p.pid not in before}
    spotlight("set a timer for 4 seconds", 6)
    check("timer rings with stop and snooze", any(380 < w < 520 and 100 < h < 220 for _, w, h, _ in ours()), [(w, h) for _, w, h, _ in ours()])
    shot()
    spotlight("stop the alarm", 2)
    spotlight("set a timer for 10 minutes", 4)
    spotlight("add buy milk to my to-do list", 3)
    spotlight("remind me to call mom at 11 pm", 3)
    shot()
    spotlight("open my planner", 3)
    check("today window opens", bool(named("JARVIS today")), [t for t, *_ in ours()])
    shot()
    spotlight("close my planner", 2)
    check("today window closes by voice", not named("JARVIS today"))
    winio.focus(pad)
    winio.press("ctrl+alt+space")
    time.sleep(1.2)
    shot()
    winio.press("esc")
    spotlight("cancel all timers", 2)
    check("app still running", app.poll() is None)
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
    (config.CONFIG / "settings.yaml").write_bytes(settings)
    for name in NAMES:
        if name in keep:
            (config.DATA / name).write_bytes(keep[name])
        else:
            (config.DATA / name).unlink(missing_ok=True)
    if shots:
        sheet = Image.new("RGB", (1920, 540 * ((len(shots) + 1) // 2)), "white")
        for i, image in enumerate(shots):
            sheet.paste(image, (960 * (i % 2), 540 * (i // 2)))
        sheet.save(config.DATA / "day.png")
    check.summary()
