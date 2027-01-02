"""What needs your yes before it runs, and stopping with Esc pressed twice.

The safety rules are adapted from Skyhop (safety.py, monitor.py), MIT, see NOTICE."""
import os
import re
import threading
import time
import urllib.parse

RISKY = re.compile(r"(?i)\b(?:send|delete|remove|erase|discard|pay|buy|purchase|order|check ?out|submit|post|publish|share|transfer|"
                   r"uninstall|format|reset|sign out|log ?out|shut ?down|restart|power off|without saving|don.?t save|"
                   r"(?:move to|empty) (?:the )?(?:trash|(?:recycle )?bin))\b")
AGREES = re.compile(r"(?i)\W*(?:ok(?:ay)?|yes|continue|confirm|allow|always allow|agree|i agree|accept(?: all)?|proceed|apply|"
                    r"finish|done|replace|overwrite|grant|install|update)\W*")
WARNS = re.compile(r"(?i)\b(?:replace\w*|delet\w+|remov\w+|eras\w+|discard|unsaved|permanent\w*|overwrit\w+|already exists|uninstall\w*|"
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


MAILS = re.compile(r"(?i)\b(?:gmail|outlook|inbox)\b|mail\.")
MESSAGE_FIELD = re.compile(r"(?i)\b(?:message|reply|comment|chat|compose|post|prompt)")
ADDRESS = re.compile(r"(?i)address|\burl\b|omnibox")
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe"}
WINDOWS_KEYS = {"d", "e", "left", "right", "up", "down"}        # win + these only move windows about


def visits(value, goal, hosts):
    """Why going to this address needs a yes: a page must not be able to send your data somewhere you never named."""
    url = value if "://" in value else "https://" + value
    host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    said = goal.lower()
    named = host in hosts or re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.\w)", said) or \
        re.fullmatch(r"[\w-]+\.(?:com|org|net|io|com\.np|edu\.np|np)", host) and re.search(rf"\b{re.escape(host.split('.')[0])}\b", said)
    return "" if named and "?" not in url else f"This visits {host}, which you didn't name"


def review(tool, args, target="", page=None, goal="", hosts=(), typed=""):
    """Why this call needs your yes, or "" when it may just run. `target` is the name of what it acts on,
    `typed` is what the planner typed last."""
    if args.get("sensitive") is True:
        return "The planner marked this as hard to undo"
    app = (page.app if page else "").lower()
    focused = page.focused if page else ""
    kind, _, held = focused.partition(": ") if ": " in focused else ("", "", focused)
    writing = kind in ("edit", "document", "combobox") or not kind and bool(focused)
    text = " ".join([page.title, *page.texts, *(c.name for c in page.controls if c.role == "seen text")]) if page else ""
    where = f"{page.title} {page.url}" if page else ""
    terminal = app in TERMINALS or bool(re.search(r"(?i)\bterminal\b", focused))
    run_box = bool(page) and page.title.strip() == "Run"
    keys = set(str(args.get("keys", "")).lower().replace(" ", "").split("+")) - {""} if tool == "press_keys" else set()
    enter = "enter" in keys or tool == "type_text" and bool(args.get("enter"))
    if run_box and (tool == "click" or enter):
        return "This runs a program"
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
        if any(combo <= keys for combo in RISKY_KEYS):
            return "This closes or deletes"
        if "win" in keys and keys - {"win"} - WINDOWS_KEYS:
            return "This opens Windows tools"
        if "delete" in keys and (not writing or app == "explorer.exe"):
            return "This deletes what is selected"
        if keys >= {"ctrl", "d"} and app not in BROWSERS or "alt" in keys and any(len(k) == 1 for k in keys):
            return "This shortcut may delete or send"
        if keys & {"enter", "space"} and not writing:
            if risky(held) or AGREES.fullmatch(held or "") and WARNS.search(text):
                return "This presses the selected button"
        if not writing and len(keys) == 1 and len(next(iter(keys))) == 1 and MAILS.search(where):
            return "Single keys are mail shortcuts here"
        return _enter(app, focused, "ctrl" in keys, typed, goal, hosts, terminal) if "enter" in keys and "shift" not in keys else ""
    if tool == "type_text":
        words = str(args.get("text", ""))
        if terminal or re.search(r"(?i)\bterminal\b", target or ""):
            return "This runs a command" if args.get("enter") or "\n" in words else ""
        field = target or str(args.get("field") or "") or focused
        if not writing and not target and MAILS.search(where):
            return "Typing here would act as mail shortcuts"
        return _enter(app, field, False, words, goal, hosts, False) if args.get("enter") else ""
    if tool == "open":
        value = str(args.get("target", "")).strip()
        if re.match(r"(?i)[a-z][a-z0-9+.-]+:(?!//)|[a-z]:\\|\\\\|(?!https?:)[a-z]+://", value):
            return "This opens a file or a program link"
        if re.match(r"(?i)(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:[/?#:]|$)", value):
            return visits(value, goal, hosts)
    return ""


def _enter(app, field, with_ctrl, typed, goal, hosts, terminal):
    if terminal:
        return "This runs a command"
    if with_ctrl or app in CHATS or MESSAGE_FIELD.search(field or ""):
        return "This may send what was typed"
    if ADDRESS.search(field or ""):
        value = typed.strip()
        if app == "explorer.exe":
            return "" if os.path.isdir(value) else "This may run a program"
        if re.match(r"(?i)(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:[/?#:]|$)", value) and " " not in value:
            return visits(value, goal, hosts)
        return "This opens a file or a program link" if re.match(r"(?i)[a-z][a-z0-9+.-]+:|[a-z]:\\", value) else ""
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
