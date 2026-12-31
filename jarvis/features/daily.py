"""Reminders, timers, alarms, notes, to-dos, khata and budget. All local JSON, no network."""
import datetime as dt
import html
import re
import threading
import time

from .. import config
from ..results import Result
from ..router import act
from ..text import digits

LOCK = threading.RLock()
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45, "half an": 0.5}
NUM = r"(\d+(?:\.\d+)?|half an|forty five|a|an|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty)"
UNIT = r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)"
CLOCK = r"(\d{1,2})(?:[: ](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?"


SHORT = {"jan": "january", "feb": "february", "mar": "march", "apr": "april", "jun": "june", "jul": "july", "aug": "august",
         "sep": "september", "sept": "september", "oct": "october", "nov": "november", "dec": "december"}


def spoken(text):
    """Spoken time words as figures: 'an hour and a half', 'two and a half minutes', 'half past six', '5 mar'."""
    t = digits(text)
    t = re.sub(r"(?i)\b(?:an?|1) hour and a half\b", "1.5 hours", t)
    t = re.sub(r"(?i)\b(\d+) and a half (hour|minute)s?\b", lambda m: f"{int(m[1]) + 0.5} {m[2]}s", t)
    t = re.sub(r"(?i)\b(\d+) (hour|minute)s? and a half\b", lambda m: f"{int(m[1]) + 0.5} {m[2]}s", t)
    t = re.sub(r"(?i)\bhalf past (\d{1,2})\b", r"\1:30", t)
    short = "|".join(SHORT)
    t = re.sub(rf"(?i)\b(\d{{1,2}}(?:st|nd|rd|th)?) ({short})\b", lambda m: f"{m[1]} {SHORT[m[2].lower()]}", t)
    return re.sub(rf"(?i)\bon ({short}) (\d{{1,2}})", lambda m: f"on {SHORT[m[1].lower()]} {m[2]}", t)


def duration(text):
    """Seconds in '1 hour and 30 minutes', or None."""
    total = 0
    for number, unit in re.findall(rf"\b{NUM} {UNIT}\b", text.lower()):
        value = float(number) if number[0].isdigit() else WORDS[number]
        total += value * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit[0]]
    return total or None


DAYS = "monday tuesday wednesday thursday friday saturday sunday"
MONTHS = "january february march april may june july august september october november december"
DAY = (rf"(?:(?:on |this |next )?(?:{DAYS.replace(' ', '|')})|day after tomorrow|tomorrow(?: (?:morning|afternoon|evening|night))?|"
       rf"today|tonight|this (?:morning|afternoon|evening)|"
       rf"on (?:the )?\d{{1,2}}(?:st|nd|rd|th)?(?: (?:of )?(?:{MONTHS.replace(' ', '|')}))?|on (?:{MONTHS.replace(' ', '|')}) \d{{1,2}}(?:st|nd|rd|th)?)")
PARTS = {"tonight": 20, "morning": 9, "afternoon": 14, "evening": 18, "night": 21}      # "tonight" before "night"


def _day(phrase, today):
    """(date, default hour or None) for a day phrase."""
    from .learn import parse_date
    part = next((h for name, h in PARTS.items() if name in phrase), None)
    if "day after tomorrow" in phrase:
        return today + dt.timedelta(days=2), part
    if "tomorrow" in phrase:
        return today + dt.timedelta(days=1), part
    if phrase in ("today", "tonight") or phrase.startswith("this ") and phrase.split()[1] in PARTS:
        return today, part
    name = next((d for d in DAYS.split() if d in phrase), None)
    if name:
        ahead = (DAYS.split().index(name) - today.weekday()) % 7
        return today + dt.timedelta(days=ahead or 7), part
    return parse_date(re.sub(r"^on ", "", phrase), today), part


def when(text, now=None):
    """('in 5 minutes' | 'on friday at 5 pm' | 'tomorrow morning') -> (datetime, the text without the time) or (None, text)."""
    now = now or dt.datetime.now()
    day, rest = None, text
    if m := re.search(rf"\s*\b({DAY})\b", text, re.I):
        day, rest = m[1].lower(), (text[:m.start()] + text[m.end():]).strip()
    clock = re.search(rf"\s*\bat {CLOCK}", rest, re.I)
    if not clock and day:
        clock = re.search(rf"\s*\bfor {CLOCK}(?!\s*(?:minutes?|mins?|hours?|hrs?|seconds?|days?))", rest, re.I)
    if not clock and not day:
        m = re.search(rf"\s*\b(?:in|after) ((?:{NUM} {UNIT}(?: and |,? )?)+)(?: from now)?", text, re.I) or \
            re.match(rf"\s*for ((?:{NUM} {UNIT}(?: and |,? )?)+)", text, re.I)
        if m:
            seconds = duration(m[1]) or 0
            if not 0 < seconds <= 366 * 86400:
                return None, text
            return now + dt.timedelta(seconds=seconds), (text[:m.start()] + text[m.end():]).strip()
        clock = re.search(rf"\s*\bfor {CLOCK}(?!\s*(?:minutes?|mins?|hours?|hrs?|seconds?|days?))", rest, re.I)
    if not clock and not day:
        return None, text
    date, part = _day(day, now.date()) if day else (None, None)
    if day and not date:
        return None, text
    if clock:
        hour, minute, half = int(clock[1]), int(clock[2] or 0), (clock[3] or "").replace(".", "").lower()
        if hour > 23 or minute > 59:
            return None, text
        rest = (rest[:clock.start()] + rest[clock.end():]).strip()
        if half:
            hour = hour % 12 + (12 if half == "pm" else 0)
        elif part is not None and part >= 12 and hour < 12:
            hour += 12                              # "tomorrow evening at 7"
    elif part is not None:
        hour, minute, half = part, 0, "fixed"
    else:
        hour, minute, half = 9, 0, "fixed"
    target = dt.datetime.combine(date or now.date(), dt.time(hour, minute))
    if target <= now:
        if day and date and not (not half and hour < 12 and target + dt.timedelta(hours=12) > now):
            return None, text                       # a named day whose time has gone: ask, don't move it
        if not half and hour < 12 and target + dt.timedelta(hours=12) > now:
            target += dt.timedelta(hours=12)        # "at 5" said at 3 pm means 5 pm
        else:
            target += dt.timedelta(days=1)
    return target, rest


def money(number):
    """'1,200' or 'Rs. 500' -> float. ValueError (with a plain message) if there is no amount in it."""
    found = re.search(r"\d[\d,]*(?:\.\d+)?", str(number))
    if not found:
        raise ValueError(f"'{number}' isn't an amount")
    value = float(found[0].replace(",", ""))
    if not 0 < value <= 1e10:
        raise ValueError("that amount is out of range")
    return value


def rows(items):
    return [html.escape(i) for i in items]


class Daily:
    # reminders
    def do_remind(self, text, kind="reminder"):
        at, what = when(spoken(text))
        if not at:
            def then(said):
                said = spoken(said.strip(" .?!"))
                if not re.match(r"(?i)(?:in|at|on|after|tomorrow|tonight|today|next)\b", said):
                    said = ("at " if re.search(r"(?i)\b[ap]\.?m\b|o'clock|\d:\d", said) else "in ") + said
                return act("remind", f"Setting {kind}", text=f"{text} {re.sub(r'(?i)^after ', 'in ', said)}".strip(), kind=kind)
            return Result(False, f"When should the {kind} go off?", question=True, then=then)
        what = re.sub(r"^(?:to|that|about|called|named) ", "", what.strip(" ,.")) or kind.title()
        with LOCK:
            items = config.read_json("reminders.json", [])
            made = max([time.time(), *(r.get("made", 0) + 0.001 for r in items)])          # also the id: never the same twice
            items.append({"at": at.timestamp(), "text": what, "kind": kind, "made": made})
            config.write_json("reminders.json", sorted(items, key=lambda r: r["at"]))
        day = "" if at.date() == dt.date.today() else at.strftime(" on %a %d %b")
        note = "" if what.lower() == kind else f": {what}"
        return Result(True, f"{kind.title()} set for {at.strftime('%I:%M %p').lstrip('0')}{day}{note}")

    def do_reminders(self, cancel="", every=False, made=None, confirmed=False):
        with LOCK:
            items = config.read_json("reminders.json", [])
            label = lambda r: f"{dt.datetime.fromtimestamp(r['at']):%a %I:%M %p}  {r['kind']}: {r['text']}"
            if made is not None:
                keep = [r for r in items if r.get("made") != made]
                config.write_json("reminders.json", keep)
                return Result(True, "Cancelled" if len(keep) < len(items) else "It had already gone")
            if cancel:
                kinds = [r for r in items if cancel == "all" or r["kind"] == cancel]
                if not kinds:
                    if cancel == "timer" and getattr(self, "_pomodoro", None) and self._pomodoro.phase != "idle":
                        return self.do_pomodoro("stop")
                    return Result(False, f"There's no {cancel if cancel != 'all' else 'reminder'} set")
                if len(kinds) > 1 and not confirmed:
                    if every or cancel == "all":
                        yes = act("reminders", "Cancelling", cancel=cancel, every=True, confirmed=True)
                        return Result(False, f"Cancel all {len(kinds)}? Choose 1", [(f"Cancel all {len(kinds)}", yes)])
                    return Result(False, "Which one?", [(label(r)[:48], act("reminders", "Cancelling", made=r.get("made"))) for r in kinds[:5]])
                keep = [r for r in items if r not in kinds]
                config.write_json("reminders.json", keep)
                one = f"the {kinds[0]['kind']}" if len(kinds) == 1 else f"{len(kinds)} {cancel + 's' if cancel != 'all' else 'reminders'}"
                return Result(True, f"Cancelled {one}")
        return Result(True, f"{len(items)} pending", panel=("Reminders", rows(map(label, items)) or ["Nothing set"]))

    def due_reminders(self, now=None):
        """Removes and returns reminders whose time has come."""
        now = now or time.time()
        with LOCK:
            items = config.read_json("reminders.json", [])
            due = [r for r in items if r["at"] <= now]
            if due:
                config.write_json("reminders.json", [r for r in items if r["at"] > now])
        return due

    # notes and to-dos
    def do_note(self, text, kind="note"):
        with LOCK:
            items = config.read_json("notes.json", [])
            items.append({"t": time.time(), "text": text, "kind": kind, "done": False})
            config.write_json("notes.json", items)
        return Result(True, f"Saved {kind}: {text[:60]}")

    def do_notes(self, kind="todo"):
        items = [n for n in config.read_json("notes.json", []) if n["kind"] == kind and not n["done"]]
        lines = rows(f"{i}. {n['text']}" for i, n in enumerate(items, 1))
        return Result(True, f"{len(items)} {kind}s", panel=(f"{kind.title()}s", lines or ["Nothing here"]))

    def do_todo_clear(self):
        with LOCK:
            items = config.read_json("notes.json", [])
            todos = [n for n in items if n["kind"] == "todo" and not n["done"]]
            for n in todos:
                n["done"] = True                # kept in the file, so nothing is lost
            config.write_json("notes.json", items)
        return Result(True, f"Cleared {len(todos)} to-dos" if todos else "Your to-do list is already empty")

    def do_note_done(self, which):
        with LOCK:
            items = config.read_json("notes.json", [])
            todos = [n for n in items if n["kind"] == "todo" and not n["done"]]
            if which.isdigit():
                found = todos[int(which) - 1:int(which)] if int(which) > 0 else []
            else:
                found = [n for n in todos if which.lower() in n["text"].lower()]
            if len(found) != 1:
                return Result(False, "Which to-do? Say its number", panel=("To-dos", rows(f"{i}. {n['text']}" for i, n in enumerate(todos, 1))))
            found[0]["done"] = True             # kept in the file, so nothing is lost
            config.write_json("notes.json", items)
        return Result(True, f"Done: {found[0]['text'][:60]}")

    # khata: kind is "spent", "lent" (they owe me), "borrowed" (I owe them), "got" or "paid"
    def do_khata_add(self, kind, amount, who="", what=""):
        with LOCK:
            book = config.read_json("khata.json", {"entries": [], "budget": 0})
            book["entries"].append({"t": time.time(), "kind": kind, "amount": money(amount), "who": who.title(), "what": what})
            config.write_json("khata.json", book)
        value = f"Rs. {money(amount):,.0f}"
        said = {"spent": f"Spent {value}" + (f" on {what}" if what else ""), "lent": f"{who.title()} owes you {value}",
                "borrowed": f"You owe {who.title()} {value}", "got": f"{who.title()} paid you {value}",
                "paid": f"You paid {who.title()} {value}"}[kind]
        message = f"Khata: {said}"
        if kind == "spent" and book["budget"]:
            left = book["budget"] - _month_spent(book)
            message += f". Rs. {left:,.0f} of budget left" if left >= 0 else f". Over budget by Rs. {-left:,.0f}"
        return Result(True, message)

    def do_khata_budget(self, amount):
        with LOCK:
            book = config.read_json("khata.json", {"entries": [], "budget": 0})
            book["budget"] = money(amount)
            config.write_json("khata.json", book)
        return Result(True, f"Monthly budget Rs. {money(amount):,.0f}")

    def do_khata_show(self, who=""):
        book = config.read_json("khata.json", {"entries": [], "budget": 0})
        balance = {}
        for e in book["entries"]:
            if e["who"]:
                sign = {"lent": 1, "got": -1, "borrowed": -1, "paid": 1}.get(e["kind"], 0)
                balance[e["who"]] = balance.get(e["who"], 0) + sign * e["amount"]

        def line(name, value):
            return f"{name} owes you Rs. {value:,.0f}" if value > 0 else f"You owe {name} Rs. {-value:,.0f}" if value < 0 else f"{name}: settled"
        if who:
            message = line(who.title(), balance.get(who.title(), 0))
            history = [f"{dt.datetime.fromtimestamp(e['t']):%d %b}  {e['kind']}  Rs. {e['amount']:,.0f}" for e in book["entries"] if e["who"] == who.title()]
            return Result(True, message, panel=(f"Khata: {who.title()}", rows([message, *history[-15:]])))
        spent = _month_spent(book)
        summary = f"Spent Rs. {spent:,.0f} this month" + (f" of Rs. {book['budget']:,.0f}" if book["budget"] else "")
        lines = [summary, *(line(n, v) for n, v in balance.items() if v),
                 *(f"{dt.datetime.fromtimestamp(e['t']):%d %b}  {e['kind']}  Rs. {e['amount']:,.0f}  {e['who'] or e['what']}" for e in book["entries"][-10:])]
        return Result(True, summary, panel=("Khata", rows(lines)))

    def do_khata_undo(self):
        with LOCK:
            book = config.read_json("khata.json", {"entries": [], "budget": 0})
            if not book["entries"]:
                return Result(False, "The khata is empty")
            e = book["entries"].pop()
            config.write_json("khata.json", book)
        return Result(True, f"Removed {e['kind']} Rs. {e['amount']:,.0f} {e['who'] or e['what']}")


def _month_spent(book):
    month = dt.date.today().strftime("%Y-%m")
    return sum(e["amount"] for e in book["entries"] if e["kind"] == "spent" and dt.datetime.fromtimestamp(e["t"]).strftime("%Y-%m") == month)
