"""Phase 4: follow-ups, undo, history, aliases, dictation, help, currency."""
import datetime as dt
import html
import json
import re
import threading
import time

import requests
import win32con
import win32gui

from .. import config, winio
from ..results import Result

CURRENCIES = {"usd": "USD", "dollar": "USD", "dollars": "USD", "$": "USD", "npr": "NPR", "rupee": "NPR", "rupees": "NPR", "rs": "NPR",
              "nepali rupees": "NPR", "inr": "INR", "indian rupees": "INR", "ic": "INR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
              "gbp": "GBP", "pound": "GBP", "pounds": "GBP", "aud": "AUD", "cad": "CAD", "jpy": "JPY", "yen": "JPY", "cny": "CNY",
              "yuan": "CNY", "krw": "KRW", "won": "KRW", "aed": "AED", "dirham": "AED", "qar": "QAR", "sar": "SAR", "riyal": "SAR", "myr": "MYR"}
MONEY_QUERY = re.compile(r"(?:convert |how much is |what(?:\'s| is) )?(\$)?\s*([\d,]+(?:\.\d+)?)\s*([a-z$ ]+?)?\s+(?:to|in|into)\s+([a-z ]+?)")


def parse_money(text):
    """'10 usd to npr' -> (10.0, 'USD', 'NPR') or None."""
    m = MONEY_QUERY.fullmatch(text.lower().strip(" .?"))
    if not m:
        return None
    source = CURRENCIES.get("$" if m[1] else (m[3] or "").strip())
    target = CURRENCIES.get(m[4].strip())
    return (float(m[2].replace(",", "")), source, target) if source and target and source != target else None


def rates():
    """Units per US dollar from a free, keyless service, cached for a day."""
    cache = config.read_json("rates.json", {})
    if time.time() - cache.get("t", 0) > 86400:
        try:
            cache = {"t": time.time(), "rates": requests.get("https://open.er-api.com/v6/latest/USD", timeout=8).json()["rates"]}
            config.write_json("rates.json", cache)
        except (requests.RequestException, KeyError, ValueError):
            if "rates" not in cache:
                raise RuntimeError("I couldn't fetch exchange rates")
    return cache["rates"]


def undo_list(name, before, after):
    """A function that takes back the change from before to after, keeping whatever was edited since."""
    added = [x for x in after if x not in before]
    removed = [x for x in before if x not in after]

    def undo():
        items = config.read_json(name, [])
        for new, old in zip(added, removed):                # changed in place, e.g. marked done
            items = [old if x == new else x for x in items]
        items = [x for x in items if x not in added[len(removed):]] + removed[len(added):]
        config.write_json(name, items)
    return undo


def convert_money_cached(amount, source, target):
    """For as-you-type: today's saved rates or None, fetching them in the background."""
    cache = config.read_json("rates.json", {})
    if time.time() - cache.get("t", 0) > 86400 and not any(t.name == "rates" for t in threading.enumerate()):
        def fetch():
            try:
                rates()
            except RuntimeError:
                pass
        threading.Thread(target=fetch, name="rates", daemon=True).start()
    table = cache.get("rates")
    return f"{amount:,.2f} {source} = {amount / table[source] * table[target]:,.2f} {target}" if table and source in table and target in table else None


def convert_money(amount, source, target):
    table = rates()
    return f"{amount:,.2f} {source} = {amount / table[source] * table[target]:,.2f} {target}"


HELP = [
    ("Time and your day", "open my planner \u00b7 what's on today \u00b7 alarm for 6 am on weekdays \u00b7 pause the music in 20 minutes \u00b7 make it 10 minutes \u00b7 snooze"),
    ("Games", "play chess (against a computer) \u00b7 play 2048 \u00b7 stop playing"),
    ("Daily life", "weather \u00b7 news \u00b7 today's Nepali date \u00b7 add milk to my shopping list \u00b7 mark reading habit done"),
    ("Tools", "start water reminders \u00b7 split 1800 between 4 \u00b7 make a QR code \u00b7 generate a password \u00b7 run a speed test"),
    ("Look", "christmas theme \u00b7 light mode \u00b7 pill notch \u00b7 candy cane cursor \u00b7 open jarvis settings"),
    ("Windows and tabs", "open notepad · close this tab · close the 2nd duplicate tab · minimize everything else · snap left"),
    ("Screen", "click on … · type … · scroll down · explain my screen · copy the screen text · fill this form"),
    ("Web", "open youtube · search for … · latest video by … · summarize this page · compare these tabs · price of … on Daraz"),
    ("Music and sound", "play … on Spotify · pause · set volume to 30% · what's playing"),
    ("Everyday", "set a timer for 5 minutes · take a note … · I spent 300 on lunch · check my email · why is my laptop slow"),
    ("Follow-ups", "close it · the second one · undo that · no wait, tomorrow"),
    ("Handy", "check my internet \u00b7 copy that answer \u00b7 move this to the other screen \u00b7 show the island"),
    ("Memory", "remember that my bus is number 7 · what do you know about me · forget about my bus"),
    ("Your own", "when I say work time, open notepad and open spotify · save the last 2 commands as study routine"),
    ("Can't say a name?", "show chats \u00b7 show numbers \u00b7 then say the number \u00b7 open the first chat"),
    ("Study", "teach me \u2026 \u00b7 quiz me on this page \u00b7 make flashcards about \u2026 \u00b7 review flashcards"),
    ("Clipboard", "translate my clipboard to Nepali \u00b7 make the copied text more polite \u00b7 fix the grammar"),
    ("Dictation", "start dictation · new line · stop dictation"),
    ("Money", "convert 100 dollars to rupees"),
    ("Stop", "stop · cancel · never mind · Ctrl+Alt+X"),
    ("Pomodoro and study", "start a pomodoro · pause the timer · open study hub · my physics exam is on 5 March · study stats"),
    ("Answers", "what is osmosis · define entropy · explain this selection · read that aloud"),
    ("By position", "click the first video · open the second result · third tab · the first reel"),
    ("Plan and keep", "make a study plan for physics \u00b7 save this page for later \u00b7 show my reading list \u00b7 show clipboard history"),
    ("Layout", "put notepad and youtube side by side"),
    ("AI tools", "ask chatgpt how mitosis works \u00b7 tell antigravity to add tests \u00b7 then say send"),
    ("Save", "save a screenshot \u00b7 make a folder called Physics in documents"),
    ("Apps and files", "switch to notepad · save it as essay in documents · run git status · draw a house"),
]


class Extras:
    last_opened = ("", None)        # ("window", hwnd) or ("tab", hwnd): what "it" means
    undo_stack = ()

    def remember_undo(self, label, fn):
        self.undo_stack = [*self.undo_stack[-19:], (label, fn)]

    def state_before(self, action, args):
        """Call before an action; returns a function that records how to reverse it."""
        hwnd = winio.foreground()
        notes = lambda name, key=None: config.read_json(name, {} if key else [])
        volume = winio.get_volume() if action == "volume" and not args.get("app") else None

        files = {"study_plan": "notes.json", "note_done": "notes.json", "add_exam": "exams.json", "khata_budget": "khata.json"}
        saved = config.read_json(files[action], None) if action in files else None

        def record(result):
            if not result.ok:
                return
            if action in files:
                if action == "khata_budget":
                    self.remember_undo("khata budget", lambda: config.write_json(files[action], saved if saved is not None else {}))
                else:
                    self.remember_undo(action.replace("_", " "), undo_list(files[action], saved or [], config.read_json(files[action], [])))
            elif action in ("draw", "draw_text", "save_file", "save_dialog", "send", "terminal", "dialog_button", "fill_form", "mail_draft"):
                what = action.replace("_", " ")
                self.remember_undo(what, lambda: f"I can't undo a {what}. Use Ctrl+Z in that app if it offers it")
            now = winio.foreground()
            if action in ("open", "launch") and now and not winio.is_own(now):
                kind = "tab" if winio.process_name(now) in winio.BROWSERS else "window"
                self.last_opened = (kind, now)
            elif action in ("open_url", "search_web", "latest_video"):
                self.last_opened = ("tab", now)
            if action == "type_text" and hwnd:
                self.remember_undo("typing", lambda: winio.focus(hwnd) and winio.press("ctrl+z"))
            elif action == "close_tab" and hwnd:
                self.remember_undo("closing a tab", lambda: self._focus_browser() and winio.press("ctrl+shift+t"))
            elif action == "window" and args.get("op") in ("minimize", "maximize") and hwnd:
                self.remember_undo(args["op"], lambda: win32gui.ShowWindow(hwnd, win32con.SW_RESTORE))
            elif action == "window" and args.get("op") == "desktop":
                self.remember_undo("show desktop", lambda: winio.press("win+d"))
            elif action == "clear_canvas":
                self.remember_undo("clearing the canvas", lambda: winio.press("ctrl+z"))
            elif volume is not None:
                self.remember_undo("volume change", lambda: winio.set_volume(volume))
            elif action == "scroll" and args.get("where") in ("up", "down"):
                other = "down" if args["where"] == "up" else "up"
                self.remember_undo("scrolling", lambda: self.do_scroll(other))
            elif action == "note":
                items = notes("notes.json")
                self.remember_undo("that note", undo_list("notes.json", items[:-1], items))
            elif action == "khata_add":
                self.remember_undo("that khata entry", self.do_khata_undo)
            elif action == "remind":
                added = max(notes("reminders.json"), key=lambda r: r.get("made", 0), default=None)
                self.remember_undo("that reminder", lambda: config.write_json("reminders.json", [r for r in notes("reminders.json") if r != added]))
        return record

    def _focus_browser(self):
        hwnd = self.browser()
        return bool(hwnd) and winio.focus(hwnd)

    def do_undo(self):
        if not self.undo_stack:
            return Result(False, "Nothing I can undo. Sent messages and purchases can't be undone")
        label, fn = self.undo_stack[-1]
        self.undo_stack = self.undo_stack[:-1]
        outcome = fn()
        if isinstance(outcome, str):
            return Result(False, outcome)
        return Result(True, f"Undid {label}")

    def do_close_it(self):
        kind, hwnd = self.last_opened
        if not hwnd or not win32gui.IsWindow(hwnd) or not winio.focus(hwnd):
            return Result(False, "Close what?", question=True)
        self.last_opened = ("", None)
        if kind == "tab":
            return self.do_close_tab()
        return self._close([hwnd], "it")

    def do_history(self):
        try:
            lines = (config.DATA / "history.jsonl").read_text(encoding="utf-8").splitlines()[-20:]
        except OSError:
            lines = []
        out = []
        for line in reversed(lines):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            detail = next((str(v) for k, v in e["args"].items() if k in ("name", "target", "query", "url", "goal", "keys", "where")), "")
            out.append(html.escape(f"{dt.datetime.fromtimestamp(e['t']):%H:%M}  {'✓' if e['ok'] else '✗'}  {e['action']} {detail[:40]}"))
        return Result(True, f"{len(out)} recent actions", panel=("History", out or ["Nothing yet"]))

    def do_help(self):
        return Result(True, "Here's what I can do", panel=("What can you do", [f"<b>{a}</b><br>{html.escape(b)}" for a, b in HELP]))

    def do_alias(self, phrase, command):
        aliases = config.read_json("aliases.json", {})
        if not command:
            found = aliases.pop(phrase, None)
            config.write_json("aliases.json", aliases)
            return Result(bool(found), f"Forgot {phrase}" if found else f"No alias called {phrase}")
        from ..router import NO, STOP, YES
        if phrase.lower().strip(" .") in STOP | YES | NO:
            return Result(False, f"\u201c{phrase}\u201d already means something to me. Pick another phrase")
        aliases[phrase] = command
        config.write_json("aliases.json", aliases)
        return Result(True, f"When you say {phrase}, I'll {command}"[:120])

    def do_aliases(self):
        lines = [html.escape(f"{k}  →  {v}") for k, v in config.read_json("aliases.json", {}).items()]
        return Result(True, f"{len(lines)} aliases", panel=("Aliases", lines or ["None yet"]))

    def do_dictation(self, on):
        self.dictating = on
        return Result(True, "Dictating. Say 'stop dictation' to finish" if on else "Dictation off")

    def do_currency(self, amount, source, target):
        codes = [CURRENCIES.get(c.lower().strip(), c.upper().strip()) for c in (source, target)]
        if any(c not in rates() for c in codes):
            return Result(False, "I don't know that currency")
        text = convert_money(float(amount), *codes)
        return Result(True, text, panel=("Currency", [text]))

    def do_clear_text(self):
        hwnd = self.window()
        focus = winio.focused_name() or ""
        if not hwnd or not focus.startswith(("edit", "document", "combobox")):
            return Result(False, "Click into a text box first; I won't select-all anywhere else")
        winio.press("ctrl+a")
        winio.press("backspace")
        self.draft = ""
        self.remember_undo("clearing the text", lambda: winio.focus(hwnd) and winio.press("ctrl+z"))
        return Result(True, "Cleared. 'Undo that' brings it back")
