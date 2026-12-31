"""Pomodoro state machine and study log. No UI here; the pixel widget just reads it."""
import datetime as dt
import threading
import time

from . import config


class Pomodoro:
    LONG_EVERY = 4

    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.RLock()
        saved = config.read_json("pomodoro.json", {})
        self.focus_minutes = saved.get("focus", 25)
        self.rest_minutes = saved.get("rest", 5)
        self.phase = "idle"             # idle | focus | break | long break
        self.remaining = self.focus_minutes * 60
        self.total = self.remaining
        self.ends = None                # running while set
        self.done = 0                   # focus sessions finished since start
        self.subject = ""

    @property
    def running(self):
        return self.ends is not None

    def left(self):
        return max(0, round(self.ends - self.clock())) if self.ends else self.remaining

    def _enter(self, phase, run=True):
        minutes = {"focus": self.focus_minutes, "break": self.rest_minutes, "long break": self.rest_minutes * 3}[phase]
        self.phase, self.total = phase, int(minutes * 60)
        self.remaining = self.total
        self.ends = self.clock() + self.total if run else None

    def start(self, focus=None, rest=None, subject=""):
        with self.lock:
            if focus:
                self.focus_minutes = max(1, min(180, focus))
            if rest:
                self.rest_minutes = max(1, min(60, rest))
            if focus or rest:
                config.write_json("pomodoro.json", {"focus": self.focus_minutes, "rest": self.rest_minutes})
            if self.phase == "focus":
                self._log(self.total - self.left(), finished=False)
            self.subject = subject or self.subject
            self.done = 0
            self._enter("focus")

    def pause(self):
        with self.lock:
            if self.ends:
                self.remaining, self.ends = self.left(), None
                return True
            return False

    def resume(self):
        with self.lock:
            if self.phase == "idle" or self.ends:
                return False
            self.ends = self.clock() + self.remaining
            return True

    def stop(self):
        with self.lock:
            if self.phase == "focus":
                self._log(self.total - self.left(), finished=False)
            self.phase, self.ends = "idle", None
            self.remaining = self.total = self.focus_minutes * 60

    def skip(self):
        with self.lock:
            if self.phase != "idle":
                self._advance(skipped=True)

    def _advance(self, skipped=False):
        if self.phase == "focus":
            self._log(self.total - self.left() if skipped else self.total, finished=not skipped)
            if not skipped:
                self.done += 1
            self._enter("long break" if self.done and self.done % self.LONG_EVERY == 0 else "break")
        else:
            self._enter("focus")

    def tick(self):
        """Returns "break" or "focus" when a new phase has just begun, else None."""
        with self.lock:
            if not self.ends or self.clock() < self.ends:
                return None
            self._advance()
            return "focus" if self.phase == "focus" else "break"

    def describe(self):
        if self.phase == "idle":
            return "No pomodoro running"
        m, s = divmod(self.left(), 60)
        return f"{self.phase.title()}: {m}:{s:02d} left" + ("" if self.running else " (paused)") + f", {self.done} done"

    def _log(self, seconds, finished):
        if seconds < 60:
            return
        day = dt.date.fromtimestamp(self.clock()).isoformat()
        log = config.read_json("study.json", {})
        entry = log.setdefault(day, {"minutes": 0, "sessions": 0, "subjects": {}})
        entry["minutes"] += round(seconds / 60)
        entry["sessions"] += int(finished)
        if self.subject:
            entry["subjects"][self.subject] = entry["subjects"].get(self.subject, 0) + round(seconds / 60)
        config.write_json("study.json", log)


def stats(today=None):
    """(minutes today, minutes in the last 7 days, streak in days, [(weekday, minutes)] oldest first)"""
    today = today or dt.date.today()
    log = config.read_json("study.json", {})
    minutes = lambda day: log.get(day.isoformat(), {}).get("minutes", 0)
    week = [today - dt.timedelta(days=i) for i in range(6, -1, -1)]
    streak, day = 0, today if minutes(today) else today - dt.timedelta(days=1)
    while minutes(day):
        streak, day = streak + 1, day - dt.timedelta(days=1)
    return minutes(today), sum(map(minutes, week)), streak, [(d.strftime("%a"), minutes(d)) for d in week]
