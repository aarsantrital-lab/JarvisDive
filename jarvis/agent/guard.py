"""What needs your yes before it runs, and stopping with Esc pressed twice.

The safety rules are adapted from Skyhop (safety.py, monitor.py), MIT, see NOTICE."""
import re
import threading
import time
import urllib.parse

RISKY = re.compile(r"(?i)\b(?:send|delete|remove|erase|discard|pay|buy|purchase|order|check ?out|submit|post|publish|share|transfer|"
                   r"uninstall|format|reset|sign out|log ?out|shut ?down|restart|power off|without saving|don.?t save|"
                   r"(?:move to|empty) (?:the )?(?:trash|(?:recycle )?bin))\b")
AGREES = re.compile(r"(?i)\W*(?:ok(?:ay)?|yes|continue|confirm|allow|always allow|agree|i agree|accept(?: all)?|proceed|apply|"
                    r"finish|done|replace|overwrite|grant|install|update)\W*")
WARNS = re.compile(r"(?i)\b(?:delet\w+|remov\w+|eras\w+|discard|unsaved|permanent\w*|overwrit\w+|already exists|uninstall\w*|"
                   r"cannot be undone|payment|purchase|charged?|subscri\w+|shut down|restart|log out|sign out|send(?:ing)?)\b")
SEARCHES = re.compile(r"(?i)search|\bfind\b|address|\burl\b|location|filter|go to|query|omnibox")
CHATS = {"whatsapp.exe", "discord.exe", "telegram.exe", "slack.exe", "teams.exe", "ms-teams.exe", "messenger.exe", "signal.exe"}
EDITORS = {"notepad.exe", "winword.exe", "code.exe", "excel.exe", "powerpnt.exe"}
TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "wsl.exe"}
PASSWORD_APPS = re.compile(r"(?i)keepass|1password|bitwarden|lastpass|dashlane|nordpass|proton ?pass|enpass")
MESSAGING = re.compile(r"(?i)\b(?:message|reply|respond|text|e-?mail|mail|tell|comment|dm)\b")
RUNS = re.compile(r"(?i)\.(?:exe|msi|bat|cmd|ps1|vbs|js|jar|scr|lnk|reg)\b")
RISKY_KEYS = [{"shift", "delete"}, {"ctrl", "shift", "delete"}, {"alt", "f4"}]


def risky(name):
    return bool(name) and len(name) <= 60 and bool(RISKY.search(name))


def review(tool, args, target="", page=None, goal="", hosts=()):
    """Why this call needs your yes, or "" when it may just run. `target` is the name of what it acts on."""
    if args.get("sensitive") is True:
        return "The planner marked this as hard to undo"
    app = (page.app if page else "").lower()
    focused = page.focused if page else ""
    text = " ".join(page.texts) if page else ""
    if tool == "click":
        if risky(target):
            return "This may send, delete, pay or shut something down"
        if AGREES.fullmatch(target or "") and WARNS.search(text):
            return "Read what the window says first"
        if args.get("double") and RUNS.search(target or ""):
            return "This runs a program"
        if not target and (args.get("double") or RISKY.search(goal) or MESSAGING.search(goal)):
            return "I can't tell what is under that point"
        return ""
    if tool == "press_keys":
        keys = set(str(args.get("keys", "")).lower().replace(" ", "").split("+"))
        if any(combo <= keys for combo in RISKY_KEYS):
            return "This closes or deletes"
        if "delete" in keys and app == "explorer.exe":
            return "This deletes the selected files"
        if keys & {"enter", "space"}:
            if risky(focused) or AGREES.fullmatch(focused or "") and WARNS.search(text):
                return "This presses the selected button"
            if "enter" in keys and "shift" not in keys:
                return _enter(app, focused, "ctrl" in keys)
        return ""
    if tool == "type_text":
        typed = str(args.get("text", ""))
        if app in TERMINALS and (args.get("enter") or "\n" in typed):
            return "This runs a command"
        return _enter(app, str(args.get("field") or target or focused), False) if args.get("enter") else ""
    if tool == "open":
        value = str(args.get("target", "")).strip()
        if re.match(r"(?i)[a-z][a-z0-9+.-]+:(?!//)|[a-z]:\\|\\\\|(?!https?:)[a-z]+://", value):
            return "This opens a file or a program link"
        if re.match(r"(?i)(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:[/?#:]|$)", value):
            url = value if "://" in value else "https://" + value
            host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
            # a page must not be able to send the browser, with your data in the address, somewhere you never named
            if "?" in url or host not in hosts and host.split(".")[0] not in goal.lower():
                return f"This visits {host}, which you didn't name"
    return ""


def _enter(app, field, with_ctrl):
    if app in TERMINALS:
        return "This runs a command"
    if with_ctrl:
        return "This may send what was typed"
    if SEARCHES.search(field or "") or app in EDITORS:
        return ""
    return "This may send or submit"


class DoubleTap:
    """True on the second press of a key within `window` seconds."""

    def __init__(self, window=1.0):
        self.window, self.last, self.down = window, -10.0, False

    def feed(self, down, now):
        pressed, self.down = down and not self.down, down
        if not pressed:
            return False
        twice, self.last = now - self.last <= self.window, now
        if twice:
            self.last = -10.0
        return twice


class EscWatch:
    """Esc twice stops the task, while one is running. Our own Esc presses don't count."""

    def __init__(self, on_stop):
        self.on_stop, self.own, self.done = on_stop, 0.0, threading.Event()

    def __enter__(self):
        import win32api

        def watch():
            tap = DoubleTap()
            while not self.done.wait(0.02):
                now = time.monotonic()
                if tap.feed(bool(win32api.GetAsyncKeyState(0x1B) & 0x8000) and now - self.own > 0.3, now):
                    self.on_stop()
        self.done.clear()
        threading.Thread(target=watch, daemon=True, name="esc").start()
        return self

    def __exit__(self, *exc):
        self.done.set()
