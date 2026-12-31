"""Clocks and the day: running timers, repeating alarms and reminders, ringing and snooze, commands for later,
birthdays, the agenda, and a few Windows switches. Everything timed lives in data/reminders.json.

Clock must come before Tools and Daily in Features' bases: its due_reminders reschedules repeating alarms."""
import ctypes
import datetime as dt
import html
import os
import re
import subprocess
import time
import winreg

from .. import config, winio
from ..results import Result
from ..router import act
from .daily import CLOCK, LOCK, NUM, UNIT, duration, spoken, when
from .learn import parse_date

PAUSED = 4_000_000_000.0                    # "not due": a paused timer keeps its remaining seconds in "left"
DAY_NAMES = "monday tuesday wednesday thursday friday saturday sunday".split()
FILE = "reminders.json"
LATER_VERBS = r"(?:pause|play|stop|close|open|lock|mute|unmute|turn|set|minimi[sz]e|dim|sleep|restart|shut ?down|start)"


def read():
    return config.read_json(FILE, [])


def write(items):
    config.write_json(FILE, sorted(items, key=lambda r: r["at"]))


def span(seconds):
    seconds = max(0, int(round(seconds)))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def clock_time(stamp):
    return dt.datetime.fromtimestamp(stamp).strftime("%I:%M %p").lstrip("0")


def parse_days(words):
    """'every day' | 'weekdays' | 'on monday and friday' -> [0..6]."""
    w = words.lower()
    if re.search(r"every ?day|daily|each day", w):
        return list(range(7))
    if "weekday" in w or "school day" in w:
        return [6, 0, 1, 2, 3, 4]           # Nepal works Sunday to Friday
    if "weekend" in w:
        return [5]
    return [i for i, name in enumerate(DAY_NAMES) if name in w]


def next_time(hhmm, days, after=None):
    after = after or dt.datetime.now()
    hour, minute = map(int, hhmm.split(":"))
    for ahead in range(8):
        day = after.date() + dt.timedelta(days=ahead)
        at = dt.datetime.combine(day, dt.time(hour, minute))
        if at > after and (not days or day.weekday() in days):
            return at
    return after + dt.timedelta(days=1)


def day_label(days):
    if len(days) == 7:
        return "every day"
    if sorted(days) == [0, 1, 2, 3, 4, 6]:
        return "Sunday to Friday"
    return ", ".join(DAY_NAMES[d].title()[:3] for d in sorted(days))


def countdowns(items=None):
    """Running and paused timers, soonest first."""
    return [r for r in (read() if items is None else items) if r.get("kind") == "timer" and not r.get("every")]


def remaining(r, now=None):
    return r["left"] if "left" in r else r["at"] - (now or time.time())


def next_id(items):
    return max([time.time(), *(r.get("made", 0) + 0.001 for r in items)])


class Clock:
    ringing = None              # the reminder that is sounding now
    last_made = None            # (id, when) of the newest timer/alarm/reminder, for "make it 10 minutes"

    def _add(self, **item):
        with LOCK:
            items = read()
            item["made"] = next_id(items)
            write([*items, item])
        self.last_made = (item["made"], time.time())
        return item

    def do_remind(self, text, kind="reminder"):
        before = {r.get("made") for r in read()}
        result = super().do_remind(text, kind)
        new = [r for r in read() if r.get("made") not in before]
        if new:
            self.last_made = (new[0]["made"], time.time())
        return result

    def due_reminders(self, now=None):
        now = now or time.time()
        with LOCK:
            due = super().due_reminders(now)
            again = [{**r, "at": next_time(r["time"], r["days"], dt.datetime.fromtimestamp(now)).timestamp()} for r in due if r.get("days")]
            if again:
                write(read() + again)
        return due

    # ---- timers
    def do_timer(self, command="left", seconds=0, label=""):
        with LOCK:
            items = read()
            timers = countdowns(items)
            if label:
                timers = [r for r in timers if label.lower() in r["text"].lower()]
            if not timers:
                return Result(False, "No timer is running")
            timer = min(timers, key=lambda r: remaining(r))
            left = remaining(timer)
            if command == "extend":
                if "left" in timer:
                    timer["left"] = max(1, left + seconds)
                else:
                    timer["at"] = max(time.time() + 1, timer["at"] + seconds)
                write(items)
                return Result(True, f"Timer now {span(remaining(timer))}")
            if command == "pause":
                if "left" in timer:
                    return Result(True, f"Already paused at {span(left)}")
                timer["left"], timer["at"] = left, PAUSED
                write(items)
                return Result(True, f"Timer paused at {span(left)}")
            if command == "resume":
                if "left" not in timer:
                    return Result(True, f"Already running: {span(left)} left")
                timer["at"] = time.time() + timer.pop("left")
                write(items)
                return Result(True, f"Timer running, {span(left)} left")
        lines = [f"<b>{span(remaining(r))}</b>  {html.escape(r['text'])}{' (paused)' if 'left' in r else ''}" for r in timers]
        return Result(True, f"{span(left)} left on the timer", panel=("Timers", lines) if len(timers) > 1 else None)

    def do_pomodoro(self, command, focus=None, rest=None, subject=""):
        # "pause the timer" means the countdown when there is one and no pomodoro
        if command in ("pause", "resume", "status") and not subject and self.pomodoro.phase == "idle" and countdowns():
            return self.do_timer("left" if command == "status" else command)
        return super().do_pomodoro(command, focus, rest, subject)

    # ---- alarms and repeating reminders
    def do_alarm_repeat(self, time_="", days="every day", label="", **kw):
        time_ = time_ or kw.get("time", "")
        at, _ = when(f"at {time_}")
        if not at:
            return Result(False, "What time should the alarm ring?", question=True,
                          then=lambda said: act("alarm_repeat", "Setting alarm", time_=said, days=days, label=label))
        chosen = parse_days(days) or list(range(7))
        hhmm = at.strftime("%H:%M")
        self._add(at=next_time(hhmm, chosen).timestamp(), text=label or "Alarm", kind="alarm", time=hhmm, days=chosen)
        return Result(True, f"Alarm at {clock_time(next_time(hhmm, chosen).timestamp())}, {day_label(chosen)}")

    def do_repeat(self, text, minutes=0, at="", days="every day"):
        text = text.strip(" .") or "Reminder"
        if minutes:
            if minutes < 1:
                return Result(False, "Once a minute at most")
            self._add(at=time.time() + minutes * 60, text=text, kind="reminder", every=minutes * 60)
            return Result(True, f"Every {minutes:g} min: {text}"[:110])
        when_, _ = when(f"at {at}")
        if not when_:
            return Result(False, "At what time each day?", question=True,
                          then=lambda said: act("repeat", "Saving", text=text, at=said, days=days))
        chosen = parse_days(days) or list(range(7))
        hhmm = when_.strftime("%H:%M")
        first = next_time(hhmm, chosen)
        self._add(at=first.timestamp(), text=text, kind="reminder", time=hhmm, days=chosen)
        return Result(True, f"{clock_time(first.timestamp())} {day_label(chosen)}: {text}"[:110])

    # ---- commands for later
    def do_later(self, command, delay="", at=""):
        command = command.strip(" .")
        if delay:
            seconds = duration(delay)
            due = dt.datetime.now() + dt.timedelta(seconds=seconds) if seconds and seconds <= 7 * 86400 else None
        else:
            due, _ = when(f"at {at}")
        if not due or not command:
            return Result(False, "When should I do that?")
        self._add(at=due.timestamp(), text=command, kind="task", run=command)
        ask = "I'll ask before I" if re.match(r"(?i)(?:restart|sleep|shut)", command) else "I'll"
        return Result(True, f"At {clock_time(due.timestamp())} {ask} {command}"[:110])

    def do_shutdown_in(self, minutes, confirmed=False):
        minutes = float(minutes)
        if not 1 <= minutes <= 720:
            return Result(False, "Choose between 1 minute and 12 hours")
        if not confirmed:
            yes = act("shutdown_in", "Scheduling shutdown", minutes=minutes, confirmed=True)
            return Result(False, f"Shut down the PC in {minutes:g} minutes?", [(f"Shut down in {minutes:g} min", yes)])
        done = subprocess.run(["shutdown", "/s", "/t", str(int(minutes * 60))], capture_output=True)
        ok = done.returncode == 0
        return Result(ok, f"Shutting down in {minutes:g} min. Say 'cancel shutdown' to stop it" if ok
                      else "Windows refused (is a shutdown already scheduled?)")

    def do_cancel_shutdown(self):
        done = subprocess.run(["shutdown", "/a"], capture_output=True)
        self.power_pending = False
        return Result(True, "Shutdown cancelled" if done.returncode == 0 else "No shutdown was scheduled")

    # ---- ringing
    def do_ring(self, command="stop", minutes=5):
        item = self.ringing
        self.ringing = None
        if not item:
            return Result(False, "Nothing is ringing", missed=command == "stop")
        if command == "snooze":
            self._add(at=time.time() + minutes * 60, text=item["text"], kind=item["kind"])
            return Result(True, f"Snoozed for {minutes:g} minutes")
        return Result(True, "Stopped")

    def do_reminders(self, cancel="", every=False, made=None, confirmed=False):
        if cancel in ("alarm", "timer") and self.ringing and made is None:      # "turn off the alarm" while it sounds
            return self.do_ring("stop")
        return super().do_reminders(cancel, every, made, confirmed)

    def do_adjust(self, change):
        """"make it 10 minutes" / "make it 7 pm" about the timer or reminder just made."""
        made, stamp = self.last_made or (None, 0)
        with LOCK:
            items = read()
            found = next((r for r in items if r.get("made") == made), None)
            if not found or time.time() - stamp > 600:
                return Result(False, "Change what?", missed=True)
            seconds = duration(change)
            if seconds:
                found["at"] = time.time() + seconds
                found.pop("left", None)
            else:
                due, _ = when(f"at {change.removeprefix('at ')}")
                if not due:
                    return Result(False, "I didn't get the new time")
                found["at"] = due.timestamp()
                if found.get("days"):
                    found["time"] = due.strftime("%H:%M")
            write(items)
        return Result(True, f"Changed to {clock_time(found['at'])}: {found['text']}"[:110])

    def do_drop_last(self):
        made, stamp = self.last_made or (None, 0)
        with LOCK:
            items = read()
            found = next((r for r in items if r.get("made") == made), None)
            if not found or time.time() - stamp > 600:
                return Result(False, "Nothing recent to remove", missed=True)
            write([r for r in items if r is not found])
        self.last_made = None
        return Result(True, f"Removed the {found['kind']}: {found['text']}"[:110])

    # ---- birthdays and the day
    def do_birthday(self, name, date=""):
        people = config.read_json("birthdays.json", {})
        key = name.strip(" .'").title()
        if date:
            when_ = parse_date(date)
            if not when_:
                return Result(False, "I didn't catch the date")
            people[key] = when_.strftime("%m-%d")
            config.write_json("birthdays.json", people)
            return Result(True, f"{key}'s birthday: {when_.strftime('%d %B')}. I'll remind you")
        if key not in people:
            return Result(False, f"I don't know {key}'s birthday yet")
        nice = dt.datetime.strptime("2000-" + people[key], "%Y-%m-%d").strftime("%d %B")
        return Result(True, f"{key}'s birthday is {nice}")

    def birthdays_soon(self, days=30):
        """[(days away, name, date)] soonest first."""
        today, out = dt.date.today(), []
        for name, md in config.read_json("birthdays.json", {}).items():
            month, day = map(int, md.split("-"))
            for year in (today.year, today.year + 1):
                try:
                    date = dt.date(year, month, day)
                except ValueError:
                    date = dt.date(year, 3, 1)          # 29 February
                if date >= today:
                    break
            if (date - today).days <= days:
                out.append(((date - today).days, name, date))
        return sorted(out)

    def do_birthdays(self):
        lines = [f"<b>{html.escape(n)}</b>  {d.strftime('%d %B')} ({'today' if not away else f'in {away} days'})"
                 for away, n, d in self.birthdays_soon(366)]
        return Result(True, f"{len(lines)} birthdays", panel=("Birthdays", lines or ["Say: Ram's birthday is 5 March"]))

    def do_agenda(self):
        now = time.time()
        end = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time()).timestamp()
        lines = []
        for r in read():
            if r["at"] <= end or "left" in r:
                when_ = f"{span(remaining(r, now))} left" if r.get("kind") == "timer" else clock_time(r["at"])
                lines.append(f"<b>{when_}</b>  {html.escape(r['text'])}")
        todos = [n for n in config.read_json("notes.json", []) if n["kind"] == "todo" and not n["done"]]
        lines += [f"\u2610 {html.escape(n['text'])}" for n in todos[:8]]
        lines += [f"\U0001F382 {html.escape(n)}{'' if not away else f' in {away} days'}" for away, n, _ in self.birthdays_soon(7)]
        for exam in config.read_json("exams.json", []):
            try:
                away = (dt.date.fromisoformat(exam["date"]) - dt.date.today()).days
            except (KeyError, ValueError, TypeError):
                continue
            if 0 <= away <= 14:
                lines.append(f"\U0001F4DA {html.escape(str(exam.get('subject', 'Exam')))} exam in {away} days")
        head = f"{dt.date.today():%A %d %B}: {len(lines)} thing{'s' if len(lines) != 1 else ''}"
        return Result(True, head, panel=("Today", lines or ["A clear day"]))

    def do_lap(self):
        watch = config.read_json("stopwatch.json", {"since": 0, "total": 0})
        if not watch["since"]:
            return Result(False, "The stopwatch isn't running", missed=True)
        elapsed = watch["total"] + time.time() - watch["since"]
        laps = watch.get("laps", [])
        previous = laps[-1] if laps else 0
        watch["laps"] = [*laps, elapsed]
        config.write_json("stopwatch.json", watch)
        lines = [f"Lap {i}: {span(t - (watch['laps'][i - 2] if i > 1 else 0))}  (at {span(t)})" for i, t in enumerate(watch["laps"], 1)]
        return Result(True, f"Lap {len(watch['laps'])}: {span(elapsed - previous)}", panel=("Stopwatch laps", lines))

    # ---- Windows switches
    def do_keep_awake(self, on=True):
        from .. import comthread
        flags = 0x80000000 | (0x00000002 | 0x00000001 if on else 0)     # ES_CONTINUOUS | display | system
        comthread.post(lambda: ctypes.windll.kernel32.SetThreadExecutionState(flags))    # one thread owns the state
        return Result(True, "Keeping the screen on until you say otherwise" if on else "The screen may sleep again")

    def do_screen_off(self):
        winio.wait_for(lambda: False, 1.0, self.halted)         # let the voice command finish before the screen goes
        self.check()
        ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)
        return Result(True, "Screen off. Move the mouse to wake it")

    def do_windows_theme(self, mode):
        value = 0 if mode == "dark" else 1
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0, winreg.KEY_SET_VALUE) as key:
            for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 500, None)
        return Result(True, f"Windows is in {mode} mode")

    def do_open_desk(self):
        self.ui_call("desk")
        return Result(True, "Here's your day")


SPAN = rf"(?:{NUM} {UNIT}(?: and |,? )?)+"
DAYS_PHRASE = (r"(?:every ?day|daily|each day|(?:on |every )?(?:week ?days|weekends?|school days)|every (?:" + "|".join(DAY_NAMES) +
               r")(?: and (?:" + "|".join(DAY_NAMES) + r"))*)")


def match(body):
    """body: a normalized clause without trailing punctuation. Returns a Route or None."""
    body = body.replace("\u2019", "'")
    t = body.lower()
    if re.search(r"shut ?down|turn off|power off", t) and (spelled := spoken(t)) != t:     # "in forty minutes"
        body = t = spelled

    def m(*patterns):
        return next((x for p in patterns if (x := re.fullmatch(p, t))), None)

    def orig(x, group):
        return body[x.start(group):x.end(group)]

    def timer(n):
        return rf"(?: (?:the |my )?(?:(?P<label{n}>[a-z]+) )?timer)"
    if x := m(rf"(?:how (?:much|long)(?: time)?(?: is)?(?: there)?(?: left| remaining)(?: (?:on|in){timer(1)})?|(?:check|show)(?: me)?{timer(2)}|"
              rf"(?:time|how much is) left(?: on{timer(3)})?|how(?:'s| is){timer(4)}(?: doing| going)?)"):
        label = next((g for g in x.groupdict().values() if g), "")
        return act("timer", "Timer", command="left", label="" if label in ("the", "my", "a") else label)
    if x := m(rf"(?:add|extend(?: it| the timer)?(?: by)?|increase(?: the timer)?(?: by)?) (?P<d>{SPAN})(?: more)?(?: (?:to|on) (?:the |my )?timer)?",
              rf"(?:give me |add )?(?P<e>{SPAN}) more(?: (?:on|to) (?:the |my )?timer)?"):
        said = x.groupdict().get("d") or x.groupdict().get("e")
        if "more" in t or "timer" in t or "extend" in t:
            return act("timer", "Adding time", command="extend", seconds=int(duration(said)))
    if m(r"(?:pause|hold)(?: the| my)? (?:\w+ )?countdown"):
        return act("timer", "Pausing", command="pause")
    if x := m(r"(?:give me |add )?(?P<n>\d+) more (?P<u>minutes?|mins?|hours?)"):
        return act("timer", "Adding time", command="extend", seconds=int(duration(f"{x['n']} {x['u']}")))
    if x := m(r"snooze(?: (?:it|the alarm|that))?(?: for (?P<d>.+))?"):
        seconds = duration(spoken(x["d"])) if x["d"] else 300
        return act("ring", "Snoozing", command="snooze", minutes=round((seconds or 300) / 60, 1))
    if m(r"(?:stop|silence|shut off|quiet|dismiss)(?: the| this| that)? (?:alarm|ringing)(?: ringing| sound)?|i'?m (?:up|awake)|shut up (?:the )?alarm"):
        return act("ring", "Stopping", command="stop")

    if x := m(rf"(?:set |create |make )?(?:an? )?(?:alarm|wake ?up call)(?: for| at)? (?P<t>{CLOCK}) (?P<d>{DAYS_PHRASE})",
              rf"(?:set |create )?(?:an? )?(?P<d2>daily|weekday|weekend) alarm(?: for| at)? (?P<t2>{CLOCK})",
              rf"wake me(?: up)? (?:at )?(?P<t3>{CLOCK}) (?P<d3>{DAYS_PHRASE})"):
        g = x.groupdict()
        return act("alarm_repeat", "Setting alarm", time_=g.get("t") or g.get("t2") or g.get("t3"), days=g.get("d") or g.get("d2") or g.get("d3"))
    if x := m(rf"wake me(?: up)? (?:at )?(?P<t>{CLOCK})(?: tomorrow(?: morning)?)?"):
        return act("remind", "Setting alarm", text=f"at {x['t']}", kind="alarm")

    # repeating reminders
    every = rf"every (?P<n>{NUM} )?(?P<u>minutes?|mins?|hours?)"
    if x := m(rf"remind me {every}(?: to| that)? (?P<w>.+)", rf"remind me(?: to)? (?P<w>.+?) {every}"):
        count = duration(f"{(x['n'] or '1 ').strip()} {x['u']}")
        return act("repeat", "Saving", text=orig(x, "w"), minutes=round(count / 60, 1))
    daily = rf"(?P<d>{DAYS_PHRASE})(?: at (?P<t>{CLOCK}))?"
    if x := m(rf"remind me(?: to)? (?P<w>.+?) {daily}", rf"remind me {daily}(?: to)? (?P<w>.+)", rf"{daily} remind me(?: to)? (?P<w>.+)"):
        return act("repeat", "Saving", text=orig(x, "w"), at=x["t"] or "", days=x["d"])

    # shutdown later, then any other command later
    if x := m(rf"(?:shut ?down|turn off)(?: the| my)?(?: pc| computer| laptop)? (?:in|after) (?P<d>{SPAN})",
              rf"(?:in|after) (?P<d>{SPAN})[, ]+(?:shut ?down|turn off)(?: the| my)?(?: pc| computer| laptop)?"):
        return act("shutdown_in", "Scheduling shutdown", minutes=round(duration(x["d"]) / 60, 1))
    if x := m(rf"(?:shut ?down|turn off|power off)(?: the| my)?(?: pc| computer| laptop)? at (?P<t>{CLOCK})"):
        due, _ = when(f"at {x['t']}")
        if due:
            return act("shutdown_in", "Scheduling shutdown", minutes=round((due - dt.datetime.now()).total_seconds() / 60))
    if m(r"(?:cancel|stop|abort)(?: the)? (?:scheduled )?(?:shut ?down|restart)"):
        return act("cancel_shutdown", "Cancelling")
    if not re.search(r"\b(?:timer|alarm|reminder|remind)\b", t):
        if x := m(rf"(?:in|after) (?P<d>{SPAN})[, ]+(?P<c>{LATER_VERBS}\b.+)", rf"(?P<c>{LATER_VERBS}\b.+?) (?:in|after) (?P<d>{SPAN})(?: from now)?"):
            return act("later", "Scheduling", command=orig(x, "c"), delay=x["d"])
        if x := m(rf"at (?P<t>\d{{1,2}}(?:[: ]\d\d)? ?[ap]\.?m\.?)[, ]+(?P<c>{LATER_VERBS}\b.+)",
                  rf"(?P<c>(?:lock|sleep|restart|shut ?down|mute|close|pause)\b.+?) at (?P<t>\d{{1,2}}(?:[: ]\d\d)? ?[ap]\.?m\.?)"):
            return act("later", "Scheduling", command=orig(x, "c"), at=x["t"])

    if x := m(rf"(?:no,? )?(?:make|change)(?: it| that)(?: to| for)? (?P<v>{SPAN}|(?:at )?\d{{1,2}}(?:[: ]\d\d)? ?[ap]\.?m\.?)(?: instead)?"):
        return act("adjust", "Changing it", change=x["v"])
    if m(r"(?:cancel|delete|remove|scrap)(?: that| the last| this)(?: new)? (?:timer|alarm|reminder)"):
        return act("drop_last", "Removing it")

    if x := m(r"(?:remember (?:that )?)?(?P<n>[a-z]+(?: [a-z]+)?)(?:'s|s') (?:birthday|birth day|bday) is (?:on )?(?P<d>.+)",
              r"my (?P<n>mom|dad|mum|sister|brother|friend)(?:'s)? (?:birthday|bday) is (?:on )?(?P<d>.+)"):
        return act("birthday", "Saving birthday", name=orig(x, "n"), date=x["d"])
    if x := m(r"when(?:'s| is) (?P<n>[a-z]+)(?:'s|s') (?:birthday|bday)"):
        return act("birthday", "Birthday", name=x["n"])
    if m(r"(?:show |list )?(?:me )?(?:upcoming |my )?birthdays|whose birthday is (?:next|coming(?: up)?)"):
        return act("birthdays", "Birthdays")

    if m(r"(?:what(?:'s| is) )?(?:on )?(?:my )?(?:agenda|schedule|plan for (?:today|the day))(?: today| for today)?|what(?:'s| is) (?:on|up) today|"
         r"what do i have (?:on )?today|(?:how(?:'s| is)|what(?:'s| is)) my day(?: looking(?: like)?)?"):
        return act("agenda", "Your day")
    if m(r"(?:new |stopwatch )?lap(?: time)?"):
        return act("lap", "Lap")

    if m(r"(?:keep|leave)(?: my| the)? (?:screen|laptop|pc|computer|display) (?:on|awake)|(?:don't|do not) (?:let (?:my |the )?(?:screen|laptop|pc) )?(?:sleep|turn off)(?: the screen)?|stay awake|caffeine mode(?: on)?"):
        return act("keep_awake", "Keeping awake", on=True)
    if m(r"(?:stop keeping(?: my| the)? (?:screen|laptop|pc|computer|it) (?:on|awake)|let (?:my |the )?(?:screen|laptop|pc|it) sleep(?: again)?|caffeine mode off|allow sleep)"):
        return act("keep_awake", "Allowing sleep", on=False)
    if m(r"(?:turn|switch) off (?:the |my )?(?:screen|display|monitor)|(?:screen|display|monitor) off"):
        return act("screen_off", "Screen off")
    if x := m(r"(?:(?:turn on|switch to|enable|set|use) )?windows (dark|light)(?: mode| theme)?(?: on)?|(?:make|set|turn) windows (?:to )?(dark|light)(?: mode)?"):
        return act("windows_theme", "Windows theme", mode=x[1] or x[2])

    if m(r"(?:open|show)(?: me)?(?: my| the)? (?:planner|dashboard|desk|today(?: view| window)?|clock(?:s)?(?: app| window)?|to ?-?do window|organi[sz]er)"):
        return act("open_desk", "Opening your day")
    return None


CATALOG = {
    "timer": ("how long is left on a timer, or extend/pause/resume it", {"command": ["left", "extend", "pause", "resume"], "seconds": "int?", "label": "str?"}),
    "alarm_repeat": ("an alarm that repeats, e.g. time '6:30 am', days 'weekdays'", {"time_": "str", "days": "str?", "label": "str?"}),
    "repeat": ("a reminder that repeats: minutes, or at a clock time on days", {"text": "str", "minutes": "int?", "at": "str?", "days": "str?"}),
    "later": ("do a command later: delay like '20 minutes' or at like '10 pm'", {"command": "str", "delay": "str?", "at": "str?"}),
    "shutdown_in": ("shut down the PC after some minutes", {"minutes": "int"}),
    "cancel_shutdown": ("cancel a scheduled shutdown", {}),
    "ring": ("stop or snooze a ringing timer or alarm", {"command": ["stop", "snooze"], "minutes": "int?"}),
    "adjust": ("change the time of the timer or reminder just made, e.g. '10 minutes' or '7 pm'", {"change": "str"}),
    "drop_last": ("remove the timer or reminder just made", {}),
    "birthday": ("save or tell someone's birthday", {"name": "str", "date": "str?"}),
    "birthdays": ("upcoming birthdays", {}),
    "agenda": ("what is on today: reminders, timers, to-dos, birthdays, exams", {}),
    "lap": ("stopwatch lap", {}),
    "keep_awake": ("keep the screen on, or let it sleep", {"on": "bool"}),
    "screen_off": ("turn the display off", {}),
    "windows_theme": ("Windows dark or light mode", {"mode": ["dark", "light"]}),
    "open_desk": ("open the Today window: clock, timers, alarms, to-dos, notes", {}),
}

TOOLBOX = [
    ("Time", "Today window", "Clock, timers, alarms, to-dos and notes in one place.", "open my planner"),
    ("Time", "Agenda", "Everything on your plate today.", "what's on today"),
    ("Time", "Repeating alarms", "Daily, weekdays or chosen days, with snooze.", "set an alarm for 6 am on weekdays"),
    ("Time", "Do it later", "Run any command after a while or at a time.", "pause the music in 20 minutes"),
    ("Time", "Recurring reminders", "Every few minutes or every day.", "remind me every 30 minutes to stretch"),
    ("Time", "Birthdays", "Saved, and reminded when close.", "Ram's birthday is 5 March"),
    ("Windows", "Stay awake", "Keep the screen on while you read.", "keep my screen on"),
    ("Windows", "Screen off", "Turn the display off without sleeping.", "turn off the screen"),
    ("Windows", "Dark mode", "Switch Windows between dark and light.", "windows dark mode"),
]
