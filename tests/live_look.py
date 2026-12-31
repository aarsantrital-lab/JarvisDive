"""The real app: themes, settings window, notch styles and new tools, driven by typing. Settings are put back afterwards.
Run: python tests/live_look.py"""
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
NAMES = ("recent.json", "history.jsonl", "shopping.json")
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
    check("app is running", app.poll() is None)
    before = {p.pid for p in psutil.process_iter()}
    os.startfile(r"shell:AppsFolder\{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\notepad.exe")
    pad = winio.wait_for(lambda: next((w for w in winio.windows() if winio.process_name(w) == "notepad.exe" and w not in guard._existing), None), 10)
    pads = {p.pid for p in psutil.process_iter(["name"]) if p.info["name"] == "notepad.exe" and p.pid not in before}
    spotlight("christmas theme")
    check("theme is saved", config.load("settings")["look"]["palette"] == "christmas")
    spotlight("use the pill notch", 1.5)
    spotlight("open jarvis settings", 3)
    window = named("JARVIS settings")
    check("settings window opens", bool(window), [t for t, *_ in ours()])
    shot()
    spotlight("close jarvis settings", 2)
    check("settings window closes by voice", not named("JARVIS settings"))
    spotlight("open tools", 3)
    check("tools page opens", bool(named("JARVIS settings")))
    shot()
    spotlight("close jarvis settings", 2)
    spotlight("what's the weather", 8)
    check("weather shows a panel", panel())
    shot()
    spotlight("close panel", 1)
    spotlight("what's today's nepali date", 3)
    spotlight("add milk and eggs to my shopping list", 3)
    check("shopping list saved", config.read_json("shopping.json", [])[-2:] == ["milk", "eggs"], config.read_json("shopping.json", []))
    shot()
    spotlight("close panel", 1)
    spotlight("tide theme", 1)
    spotlight("light mode", 1)
    spotlight("bar notch", 1)
    spotlight("what can you do", 3)
    shot()
    spotlight("close panel", 1)
    spotlight("halloween theme", 1)
    spotlight("dark mode", 1)
    spotlight("pixel notch", 1)
    spotlight("roll two dice", 1.2)
    shot()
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
        sheet.save(config.DATA / "look.png")
    check.summary()
