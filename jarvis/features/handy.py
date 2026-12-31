"""Small daily helpers: an internet check that says what is wrong, copying the last answer, sending a window to
the other screen and opening the island by voice. All local."""
import html
import re
import socket
import subprocess
import threading
import time

import win32api
import win32clipboard

from .. import winio
from ..results import Result
from ..router import act
from .desktop import folder

NET = r"(?:internet|network|connection|wi-?fi)"


LEVELS = {"max": 100, "full": 100, "maximum": 100, "half": 50, "medium": 50, "min": 0, "minimum": 0, "zero": 0, "lowest": 0, "highest": 100}


def match(body):
    t = body.lower().replace("\u2019", "'")
    words = "|".join(LEVELS)
    if x := re.fullmatch(rf"(?:(?:set|put|turn|make|increase|decrease)(?: the| my)? )?(?:({words}) (volume|brightness)|(volume|brightness) (?:to |at )?(?:the )?({words})|"
                         rf"(volume|brightness) all the way (up|down))", t):
        level, what = (x[1], x[2]) if x[1] else (x[4], x[3]) if x[3] else ("max" if x[6] == "up" else "min", x[5])
        if what == "volume":
            return act("volume", f"Volume {LEVELS[level]}%", level=LEVELS[level], app="")
        return act("brightness", "Brightness", level=LEVELS[level])
    if re.fullmatch(r"(?:open|show)(?: me)?(?: my| the)? (?:latest|last|newest|most recent|recent)(?: downloaded)? (?:download|file)(?: (?:in|from) (?:my )?downloads)?|"
                    r"(?:open|show)(?: me)? (?:what i (?:just )?downloaded|the (?:last|latest) (?:thing|file) i downloaded)", t):
        return act("latest_download", "Opening your last download")
    if re.fullmatch(rf"(?:check|test|diagnose|fix)(?: on)?(?: my| the)? {NET}(?: connection)?|am i (?:online|offline|connected)(?: to the {NET})?|"
                    rf"is (?:my |the )?{NET} (?:working|down|okay|ok|connected|on)|(?:why is|why's) (?:my |the )?{NET} (?:not working|down|so slow|slow)|"
                    rf"(?:(?:what(?:'s| is)) )?(?:my )?{NET} (?:name|status|signal)", t):
        return act("net_check", "Checking the internet")
    if re.fullmatch(r"copy (?:that |the |your |this )?(?:last )?(?:answer|reply|response)(?: to (?:my |the )?clipboard)?", t):
        return act("copy_answer", "Copying")
    if re.fullmatch(r"(?:move|send|throw|put) (?:this|it|that|the|this window|the window) (?:window )?(?:to|on|onto) (?:the |my )?"
                    r"(?:other|next|second) (?:screen|monitor|display)", t):
        return act("other_screen", "Moving it")
    if re.fullmatch(r"(?:show|open|expand)(?: me)?(?: the)? (?:island|notch)", t):
        return act("island", "Opening the island")
    return None


def _bounded(call, seconds=4):
    """A name lookup can hang far longer than anyone waits; give up after a few seconds."""
    box = []

    def run():
        try:
            box.append(call())
        except OSError:
            pass
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    return box[0] if box else None


def reach(host="1.1.1.1", port=443):
    """Milliseconds to open a connection, or None."""
    started = time.perf_counter()

    def call():
        with socket.create_connection((host, port), timeout=3):
            return round((time.perf_counter() - started) * 1000)
    return _bounded(call)


def resolves(name):
    return bool(_bounded(lambda: socket.getaddrinfo(name, 443)))


def wifi():
    """('name', 'signal %') of the current Wi-Fi, or None."""
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, timeout=4,
                             creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    name = re.search(r"(?m)^\s*SSID\s*:\s*(.+)$", out)
    signal = re.search(r"(?m)^\s*Signal\s*:\s*(\d+%)", out)
    return (name[1].strip(), signal[1] if signal else "") if name else None


def diagnose(ping, dns, speech, network):
    """One plain sentence for what the four checks found."""
    where = f" on {network[0]} ({network[1]})" if network else ""
    if ping is None and not dns:
        return f"You're offline{where}. Check the Wi-Fi or router" if network else "You're offline: Wi-Fi isn't connected"
    if not dns:
        return "Connected, but website names don't resolve. Set DNS to 1.1.1.1"
    if ping is None:
        return f"Names resolve but connections fail{where}. Restart the router"
    if not speech:
        return f"Internet works ({ping} ms), but the speech server can't be found"
    weak = network and network[1].rstrip("%").isdigit() and int(network[1].rstrip("%")) < 40
    return f"Internet is fine: {ping} ms{where}" + (". The Wi-Fi signal is weak" if weak else ". It's slow right now" if ping > 400 else "")


class Handy:
    def do_mute(self, on=True):
        winio.set_mute(on)
        return Result(winio.get_mute() == on, "Muted" if on else "Sound on")

    def do_latest_download(self):
        downloads = folder("downloads")
        files = [p for p in downloads.iterdir() if p.is_file() and p.suffix.lower() not in (".tmp", ".crdownload", ".part", ".ini")] \
            if downloads.is_dir() else []
        if not files:
            return Result(False, "Your Downloads folder is empty")
        return self.do_open_path(str(max(files, key=lambda p: p.stat().st_mtime)))      # programs are only shown, never run

    def do_net_check(self):
        self.ui_status("Checking the internet", "")
        ping, dns, speech, network = reach(), resolves("www.google.com"), resolves("api.deepgram.com"), wifi()
        verdict = diagnose(ping, dns, speech, network)
        rows = [f"<b>{label}</b>  {html.escape(value)}" for label, value in (
            ("Wi-Fi", f"{network[0]} {network[1]}" if network else "not connected (or wired)"),
            ("Connection", f"{ping} ms" if ping is not None else "failed"),
            ("DNS", "working" if dns else "failing"), ("Speech server", "found" if speech else "not found"))]
        return Result(bool(ping is not None and dns), verdict, panel=("Internet", [html.escape(verdict), *rows]))

    def do_copy_answer(self):
        text = getattr(self, "last_answer", "")
        if not text:
            return Result(False, "I haven't answered anything yet")
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        return Result(True, "Answer copied")

    def do_other_screen(self):
        if len(win32api.EnumDisplayMonitors()) < 2:
            return Result(False, "Only one screen is connected")
        hwnd = self.window()
        if not hwnd or not winio.focus(hwnd):
            return Result(False, "No window to move")
        before = win32api.MonitorFromWindow(hwnd, 2)
        winio.press("win+shift+right")
        moved = winio.wait_for(lambda: win32api.MonitorFromWindow(hwnd, 2) != before, 2, self.halted)
        return Result(bool(moved), "Moved to the other screen" if moved else "That window wouldn't move")

    def do_island(self):
        self.ui_call("island")
        return Result(True, "")


CATALOG = {
    "mute": ("mute or unmute the sound", {"on": "bool"}),
    "latest_download": ("open the newest file in Downloads", {}),
    "net_check": ("check whether the internet works and what is wrong", {}),
    "copy_answer": ("copy your last answer to the clipboard", {}),
    "other_screen": ("move the window in front to the other monitor", {}),
}
