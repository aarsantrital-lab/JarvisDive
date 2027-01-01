"""Battery and heat warnings, per-app volume by voice, saved window layouts, custom commands and routines."""
import html
import re
import subprocess

import psutil
import win32con
import win32gui

from .. import config, winio
from ..results import Result
from ..router import act

APPS = {"chrome": "chrome.exe", "edge": "msedge.exe", "brave": "brave.exe", "firefox": "firefox.exe", "spotify": "spotify.exe",
        "discord": "discord.exe", "vlc": "vlc.exe", "whatsapp": "whatsapp.exe", "zoom": "zoom.exe", "teams": "ms-teams.exe",
        "steam": "steam.exe", "telegram": "telegram.exe"}
APP = f"({'|'.join(APPS)})"
PCT = r"(\d{1,3}) ?(?:%|percent)?"
HOT, COOL = 90, 80


def match(body):
    t = body.lower().replace("\u2019", "'")

    def m(pattern):
        return re.fullmatch(pattern, t)

    # volume
    change = r"(?:(?:set|change|put|turn|make) )?(?:the )?"
    if x := m(rf"{change}{APP}(?:'s)? volume (?:to |at )?{PCT}") or m(rf"{change}volume (?:of|for|on) {APP} (?:to |at )?{PCT}"):
        if int(x[2]) <= 100:
            return act("app_volume", f"{x[1].title()} volume", app=x[1], level=int(x[2]))
    if x := m(rf"(mute|unmute|silence) (?:the )?{APP}"):
        return act("app_mute", f"{x[1].title()} {x[2]}", app=x[2], on=x[1] != "unmute")
    if x := m(rf"{change}youtube(?: video)? volume (?:(?:down |up )?(?:to |at ))?{PCT}"):
        if int(x[1]) <= 100:
            return act("volume", f"Volume {x[1]}%", level=int(x[1]), app="youtube")
    if x := m(rf"(?:turn )?(?:the )?youtube volume (up|down)(?: by)?(?: {PCT})?") or \
            m(rf"(increase|raise|decrease|reduce|lower) (?:the )?youtube volume(?: by)?(?: {PCT})?"):
        down = x[1] in ("down", "decrease", "reduce", "lower")
        amount = int(x[2] or 15)
        return act("youtube_volume_step", "YouTube volume", delta=-amount if down else amount)

    # temperature
    if m(r"(?:what(?:'s| is)|check|show)(?: me)?(?: my| the)? (?:cpu|laptop|pc|computer|system) temp(?:erature)?|"
         r"how hot is (?:my |the |this )?(?:cpu|laptop|pc|computer)|is (?:my |the )?(?:laptop|pc|cpu|computer) (?:over)?heating"):
        return act("thermal", "Checking the temperature")

    # window layouts
    if x := m(r"save (?:this |my |the |these |current )?(?:window )?(?:layout|windows)(?: layout)?(?: as| called| named)? (.+?)(?: layout)?") or \
            m(r"save (?:this|these|the current windows?) as (?:the |my |a )?(.+?) (?:window )?layout"):
        return act("save_layout", "Saving the layout", name=x[1])
    if x := m(r"(?:restore|load|apply|switch to|bring back) (?:the |my )?(?:window )?layout (?:called |named )?(.+)") or \
            m(r"(?:restore|load|apply|open|use|switch to|bring back) (?:the |my )?(.+?) (?:window )?layout"):
        return act("restore_layout", "Restoring the layout", name=x[1])
    if m(r"(?:show|list)(?: me)?(?: my| the)?(?: saved)?(?: window)? layouts"):
        return act("layouts", "Layouts")
    if x := m(r"(?:delete|remove|forget) (?:the |my )?(.+?) (?:window )?layout"):
        return act("forget_layout", "Forgetting the layout", name=x[1])

    # custom commands and routines
    if x := m(r"(?:create|add|define|make) (?:a |an )?(?:new )?(?:custom |voice )?command(?: called| named)? (.+?)(?: that does| which does| to do|:| that will) (.+)") or \
            m(r"if i say (.+?)(?:,| then| you should| do) (.+)"):
        return act("alias", "Saving command", phrase=x[1].strip(" \"'"), command=re.sub(r"^(?:do |to )", "", body[x.start(2):x.end(2)], flags=re.I))
    if m(r"(?:show|list)(?: me)?(?: my| the)? (?:custom|voice) commands"):
        return act("aliases", "Custom commands")
    if x := m(r"(?:create|add|define|make)(?: a| an)?(?: new)? (?:routine|macro)(?: called| named)? (.+?)(?:\s*:| that does| which does| to do| that will|, ) ?(.+)") or \
            m(r"(?:create|define|make) (?:a |an |my )?(.+?) (?:routine|macro)(?:\s*:| that does| which does| to|,) ?(.+)"):
        return act("define_routine", "Saving routine", name=x[1].strip(" \"'"), steps=body[x.start(2):x.end(2)])
    if x := m(r"(?:run|start|do) (?:my |the )?(.+?) macro"):
        return act("run_routine", "Running routine", name=x[1])
    if x := m(r"(?:delete|remove|forget) (?:the |my )?(.+?) (?:routine|macro)"):
        return act("forget_routine", "Forgetting routine", name=x[1])
    return None


def steps_of(text):
    return [s.strip(" .") for s in re.split(r"\s*(?:\band then\b|\bthen\b|;|,(?: and\b)?)\s*", text) if s.strip(" .")]


def temperature():
    """CPU thermal zone in Celsius, or None where Windows doesn't expose it."""
    script = ("(Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation | "
              "Sort-Object @{e={$_.Name -notmatch 'CPU'}}, @{e={-$_.HighPrecisionTemperature}} | Select-Object -First 1).HighPrecisionTemperature")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                             timeout=15, creationflags=0x08000000).stdout.strip()
        celsius = int(out) / 10 - 273.15
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return celsius if 0 < celsius < 130 else None


class Watch:
    """Turns battery and temperature readings into the few warnings worth hearing."""

    def __init__(self):
        self.plugged, self.warned, self.hot, self.heat_warned = None, set(), 0, False

    def battery(self, b):
        if not b:
            return []
        out = []
        if self.plugged is not None and b.power_plugged != self.plugged:
            out.append(f"{'Charger connected' if b.power_plugged else 'On battery'}, {b.percent:.0f}%")
        self.plugged = b.power_plugged
        if b.power_plugged or b.percent > 25:
            self.warned.clear()
        else:
            for level in (10, 20):
                if b.percent <= level and level not in self.warned:
                    self.warned.update({level, 20})
                    out.append(f"Battery {b.percent:.0f}%. Plug in the charger")
                    break
        return out

    def heat(self, celsius):
        if celsius is None:
            return []
        self.hot = self.hot + 1 if celsius >= HOT else 0
        if celsius < COOL:
            self.heat_warned = False
        if self.hot >= 3 and not self.heat_warned:      # three minutes in a row
            self.heat_warned = True
            return [f"The CPU has stayed at {celsius:.0f}\u00b0C. Close something heavy or lift the laptop"]
        return []


class Care:
    def do_thermal(self):
        celsius = temperature()
        load = psutil.cpu_percent(0.3)
        if celsius is None:
            return Result(True, f"Windows doesn't report the temperature here. CPU load {load:.0f}%")
        return Result(True, f"CPU {celsius:.0f}\u00b0C at {load:.0f}% load")

    def do_app_volume(self, app, level):
        got = winio.set_volume(level / 100, {APPS[app]})
        if got is None:
            return Result(False, f"{app.title()} isn't playing anything")
        return Result(abs(got * 100 - level) <= 2, f"{app.title()} volume {round(got * 100)}%")

    def do_app_mute(self, app, on=True):
        import comtypes
        from pycaw.pycaw import AudioUtilities
        comtypes.CoInitialize()
        sessions = [s for s in AudioUtilities.GetAllSessions() if s.Process and s.Process.name().lower() == APPS[app]]
        for session in sessions:
            session.SimpleAudioVolume.SetMute(int(on), None)
        if not sessions:
            return Result(False, f"{app.title()} isn't playing anything")
        return Result(True, f"{app.title()} {'muted' if on else 'unmuted'}")

    def do_youtube_volume_step(self, delta):
        return self.youtube_volume(None, delta) or Result(False, "I can't find a YouTube player")

    # layouts
    def _open_windows(self):
        for hwnd in winio.windows():
            if not winio.is_own(hwnd) and winio.title(hwnd):
                yield hwnd, winio.process_name(hwnd), winio.title(hwnd)

    def do_save_layout(self, name):
        layouts = config.read_json("layouts.json", {})
        saved = []
        for hwnd, app, title in self._open_windows():
            shown = win32gui.GetWindowPlacement(hwnd)[1]
            state = "max" if shown == win32con.SW_SHOWMAXIMIZED else "min" if shown == win32con.SW_SHOWMINIMIZED else "normal"
            saved.append({"app": app, "title": title, "state": state, "rect": win32gui.GetWindowRect(hwnd)})
        if not saved:
            return Result(False, "There are no windows to save")
        layouts[name.lower()] = saved
        config.write_json("layouts.json", layouts)
        return Result(True, f"Saved the {name} layout, {len(saved)} windows")

    def do_restore_layout(self, name):
        saved = config.read_json("layouts.json", {}).get(name.lower())
        if not saved:
            return Result(False, f"No layout called {name}")
        free, placed, missing = list(self._open_windows()), 0, []
        for want in saved:
            same = [w for w in free if w[1] == want["app"]]
            hit = next((w for w in same if w[2] == want["title"]), same[0] if same else None)
            if not hit:
                missing.append(want["app"].removesuffix(".exe"))
                continue
            free.remove(hit)
            self.check()
            try:
                if want["state"] == "min":
                    win32gui.ShowWindow(hit[0], win32con.SW_MINIMIZE)
                else:
                    win32gui.ShowWindow(hit[0], win32con.SW_RESTORE)
                    left, top, right, bottom = want["rect"]
                    if want["state"] == "max":
                        win32gui.ShowWindow(hit[0], win32con.SW_MAXIMIZE)
                    else:
                        win32gui.SetWindowPos(hit[0], win32con.HWND_TOP, left, top, right - left, bottom - top, win32con.SWP_NOACTIVATE)
                placed += 1
            except win32gui.error:              # an elevated window can't be moved
                missing.append(want["app"].removesuffix(".exe"))
        note = f". Not open: {', '.join(dict.fromkeys(missing))}" if missing else ""
        return Result(bool(placed), f"Restored {placed} windows{note}")

    def do_layouts(self):
        layouts = config.read_json("layouts.json", {})
        rows = [html.escape(f"{n}: {len(w)} windows") for n, w in layouts.items()]
        return Result(True, f"{len(rows)} layouts", panel=("Layouts", rows or ["None yet"]))

    def do_forget_layout(self, name):
        layouts = config.read_json("layouts.json", {})
        if not layouts.pop(name.lower(), None):
            return Result(False, f"No layout called {name}")
        config.write_json("layouts.json", layouts)
        return Result(True, f"Forgot the {name} layout")

    # routines defined in one sentence
    def do_define_routine(self, name, steps):
        from ..bridge import OTP_CONTEXT, clean
        parts = steps_of(steps)
        name = re.sub(r"(?i)\s*\b(?:routine|macro)\b", "", name).strip()
        if not name or not parts:
            return Result(False, "Say the name, then the steps separated by 'then'")
        settings = config.load("settings")
        others = [r for r in settings.get("routines", []) if r.get("name", "").lower() != name.lower()]
        settings["routines"] = others + [{"name": name, "steps": [clean(s, bool(OTP_CONTEXT.search(s))) for s in parts]}]
        config.save("settings", settings)
        return Result(True, f"Saved {name}: {', '.join(parts)}"[:120])

    def do_forget_routine(self, name):
        settings = config.load("settings")
        others = [r for r in settings.get("routines", []) if r.get("name", "").lower() != name.lower()]
        if len(others) == len(settings.get("routines", [])):
            return Result(False, f"No routine called {name}")
        settings["routines"] = others
        config.save("settings", settings)
        return Result(True, f"Forgot the {name} routine")
