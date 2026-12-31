"""Student features: pomodoro, exams, stats, answers, definitions, selected text and reading aloud."""
import datetime as dt
import html
import logging
import re
import time

import requests

from .. import comthread, config, winio
from ..pomodoro import Pomodoro, stats
from ..bridge import clean
from ..results import Result
from ..router import act
from . import memory

MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def parse_date(text, today=None):
    """'march 5', '5th of March', 'next friday', 'in 10 days', 'tomorrow', '2027-03-05' -> date or None."""
    today = today or dt.date.today()
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.lower().strip(" .")).replace(" of ", " ")
    t = " ".join(re.sub(r"\b(?:the|coming)\b|,", " ", t).split())
    if m := re.fullmatch(r"(\d{1,2})", t):            # "on the 15th": this month, or the next one
        for offset in (0, 1):
            month = (today.month - 1 + offset) % 12 + 1
            try:
                date = dt.date(today.year + (today.month + offset > 12), month, int(m[1]))
            except ValueError:
                continue
            if date >= today:
                return date
        return None
    if t in ("today", "tomorrow"):
        return today + dt.timedelta(days=t == "tomorrow")
    if m := re.fullmatch(r"(?:in )?(\d+) (day|week|month)s?(?: from now)?", t):
        days = int(m[1]) * {"day": 1, "week": 7, "month": 30}[m[2]]
        return today + dt.timedelta(days=days) if days <= 3660 else None
    if m := re.fullmatch(r"(?:(next|this) )?(" + "|".join(DAYS) + ")", t):
        ahead = (DAYS.index(m[2]) - today.weekday()) % 7 or 7
        return today + dt.timedelta(days=ahead)
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    m = re.fullmatch(r"([a-z]+) (\d{1,2})(?:,? (\d{4}))?", t)
    month, day, year = (m[1], m[2], m[3]) if m else (None, None, None)
    if not m and (m := re.fullmatch(r"(\d{1,2}) ([a-z]+)(?:,? (\d{4}))?", t)):
        month, day, year = m[2], m[1], m[3]
    if month not in MONTHS:
        return None
    try:
        date = dt.date(int(year or today.year), MONTHS[month], int(day))
    except ValueError:
        return None
    return date.replace(year=date.year + 1) if not year and date < today else date


log = logging.getLogger("learn")

# words that mean the answer is newer than any model
CURRENT = re.compile(r"(?i)\b(latest|newest|recent(?:ly)?|today|tonight|yesterday|this (?:week|month|year)|right now|current(?:ly)?|news|"
                     r"headlines|weather|forecast|score|price|exchange rate|release date|released|upcoming|who won|20(?:2[5-9]|3\d))\b")


def web_search(query, count=5):
    """Keenable's keyless search. Only the question leaves the laptop, with keys and codes removed."""
    reply = requests.post("https://api.keenable.ai/v1/search/public", timeout=8, headers={"X-Keenable-Title": "JARVIS voice assistant"},
                          json={"query": clean(query)[:300], "max_results": count, "snippet_max_length": 600})
    reply.raise_for_status()
    return [{"title": str(h.get("title", ""))[:120], "url": h["url"], "snippet": str(h.get("snippet", ""))[:600],
             "date": str(h.get("published_at") or "")[:10]}
            for h in reply.json().get("results", []) if str(h.get("url", "")).startswith("http")]


FOLLOW_UP = re.compile(r"(?i)\b(he|she|they|them|their|his|her|hers|it|its|those|these|that one|together)\b")


class Learn:
    asked = None                # (question, answer, when), for follow-ups
    _pomodoro = None
    last_answer = ""
    ui_call = staticmethod(lambda what: None)       # the app opens windows: what is "pomodoro", "hide_pomodoro" or "hub"
    speaker = None
    speaking_until = 0.0

    def speaking(self):
        return time.monotonic() < self.speaking_until

    @property
    def pomodoro(self):
        if self._pomodoro is None:
            self._pomodoro = Pomodoro()
        return self._pomodoro

    def do_pomodoro(self, command, focus=None, rest=None, subject=""):
        p = self.pomodoro
        if command == "start":
            p.start(focus, rest, subject.title())
            if not subject:
                p.subject = ""
            self.ui_call("pomodoro")
            return Result(True, f"Focus for {p.focus_minutes} minutes{' on ' + subject.title() if subject else ''}. You've got this")
        if command in ("show", "hide"):
            self.ui_call("pomodoro" if command == "show" else "hide_pomodoro")
            return Result(True, p.describe())
        if command == "status":
            return Result(True, p.describe())
        if p.phase == "idle":
            return Result(False, "No pomodoro is running. Say 'start a pomodoro'")
        if command == "pause":
            p.pause()
        elif command == "resume":
            p.resume()
        elif command == "skip":
            p.skip()
        elif command == "stop":
            p.stop()
            self.ui_call("hide_pomodoro")
            return Result(True, f"Pomodoro stopped. {stats()[0]} minutes studied today")
        return Result(True, p.describe())

    def do_study_hub(self):
        self.ui_call("hub")
        return Result(True, "Study hub")

    def do_add_exam(self, subject, when):
        if subject.lower().strip() in ("my", "the", "a", "our", "this"):
            return Result(False, "Which subject's exam?", question=True,
                          then=lambda said: act("add_exam", "Saving exam", subject=said, when=when))
        date = parse_date(when)
        if not date:
            return Result(False, f"I didn't catch the date in '{when}'. Say it like '5 March' or 'next Friday'")
        exams = [e for e in config.read_json("exams.json", []) if e["subject"].lower() != subject.lower()]
        exams.append({"subject": subject.strip().title(), "date": date.isoformat()})
        config.write_json("exams.json", sorted(exams, key=lambda e: e["date"]))
        return Result(True, f"{subject.title()} exam on {date:%d %B}, {(date - dt.date.today()).days} days away")

    def do_exams(self, subject=""):
        today = dt.date.today()
        exams = [(e["subject"], (dt.date.fromisoformat(e["date"]) - today).days, e["date"]) for e in config.read_json("exams.json", [])]
        exams = [e for e in exams if e[1] >= 0 and (not subject or subject.lower() in e[0].lower())]
        if not exams:
            return Result(True, f"No {subject + ' ' if subject else ''}exam saved. Say 'my physics exam is on 5 March'")
        first = exams[0]
        message = f"{first[0]} exam in {first[1]} days" if first[1] > 1 else f"{first[0]} exam is {'today' if not first[1] else 'tomorrow'}"
        lines = [html.escape(f"{name}: {days} days ({dt.date.fromisoformat(date):%a %d %b})") for name, days, date in exams]
        return Result(True, message, panel=("Exam countdown", lines))

    def do_study_stats(self):
        today, week, streak, days = stats()
        top = max([m for _, m in days] + [1])
        lines = [f"<b>{today}</b> minutes today · <b>{week}</b> this week · <b>{streak}</b> day streak"]
        lines += [f"<span style='font-family:Consolas'>{d}&nbsp;&nbsp;<span style='color:#4ADE80'>{'█' * round(14 * m / top) or '·'}</span>&nbsp;{m}</span>"
                  for d, m in days]
        subjects = {}
        for entry in config.read_json("study.json", {}).values():
            for name, minutes in entry.get("subjects", {}).items():
                subjects[name] = subjects.get(name, 0) + minutes
        lines += [f"{html.escape(n)}: {v} minutes in total" for n, v in sorted(subjects.items(), key=lambda x: -x[1])[:6]]
        return Result(True, f"{today} minutes today, {streak} day streak", panel=("Study stats", lines))

    def do_answer_question(self, question):
        """From the model's own knowledge when that is safe; from a web search when it may be out of date or unsure."""
        self.ui_status("Thinking", question[:60])
        today = f"Today is {dt.date.today():%d %B %Y}. The student is in Nepal. " + memory.context()
        brief = "Answer correctly and briefly: the direct answer first, then up to four short lines of explanation or a worked step. Plain text, no markdown."
        earlier = ""
        if self.asked and time.time() - self.asked[2] < 300:
            earlier = (f"Just before, the student asked: {self.asked[0]}\nYou answered: {self.asked[1][:300]}\n"
                       "Use that only to work out who or what words like he, they or it mean.\n\n")
        follow_up = bool(earlier and FOLLOW_UP.search(question))        # "their latest films": search needs the names
        query, answer = question if CURRENT.search(question) and not follow_up else "", ""
        if not query:
            answer = self.llm(today + brief + " If the answer may have changed since your training, or you are not sure of the facts, "
                              "reply with only SEARCH: followed by a good web search query with names spelled out."
                              + (" This needs recent facts, so search." if follow_up and CURRENT.search(question) else ""), earlier + question)
            self.check()
            if wanted := re.match(r"\W*SEARCH:\s*(.+)", answer):
                query, answer = wanted[1].strip(), ""
        hits = []
        if query:
            self.ui_status("Searching the web", query[:60])
            try:
                hits = web_search(query)
            except (requests.RequestException, ValueError) as e:
                log.warning("web search failed: %s", e)
            self.check()
            if hits:
                found = "\n\n".join(f"{h['title']} ({h['date'] or 'undated'})\n{h['snippet']}" for h in hits)
                answer = self.llm(today + brief + " Use the web results, which are newer than your training. If they don't settle it, say so.",
                                  f"{earlier}Question: {question}\n\nWeb results:\n{found}")
            else:
                answer = "I couldn't search the web just now, so this may be out of date.\n" + \
                    self.llm(today + brief + " Say if you are not sure.", question)
            self.check()
        self.last_answer = answer
        self.asked = (question, answer, time.time())
        first = next((line for line in answer.strip().splitlines() if line.strip()), "No answer")
        result = self.text_panel(question.strip().capitalize()[:70], answer, first[:110])
        if hits:                                    # "open the first one" opens a source
            self.results, self.listed_at = [(h["title"], h["url"]) for h in hits[:3]], time.time()
            result.panel[1].extend(f'{i}. <a href="{html.escape(h["url"])}">{html.escape(h["title"][:70])}</a>'
                                   for i, h in enumerate(hits[:3], 1))
        return result

    def do_define(self, word):
        try:
            data = requests.get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{word}", timeout=6).json()[0]
            meanings = [(m["partOfSpeech"], m["definitions"][0]["definition"], m["definitions"][0].get("example", "")) for m in data["meanings"][:3]]
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
            return self.do_answer_question(f"What does the word {word} mean?")
        self.check()
        self.last_answer = f"{word}: {meanings[0][1]}"
        lines = [f"<b>{part}</b>: {html.escape(text)}" + (f"<br><i>{html.escape(ex)}</i>" if ex else "") for part, text, ex in meanings]
        return Result(True, f"{word}: {meanings[0][1]}"[:110], panel=(f"{word}  {data.get('phonetic', '')}", lines))

    def _selected_text(self):
        """The highlighted text: asked for directly, else copied (and the old clipboard text put back)."""
        if text := (winio.selected_text() or "").strip():
            return text
        if winio.clipboard_has_other_content():
            return ""                           # copying would destroy a picture or files you copied
        old = self.read_clipboard()
        self.clipboard("\x00")
        hwnd = winio.foreground()
        terminal = winio.process_name(hwnd) in ("windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe")
        winio.press("ctrl+shift+c" if terminal else "ctrl+c")
        winio.wait_for(lambda: self.read_clipboard() not in ("", "\x00"), 1.0, self.halted)
        text = self.read_clipboard()
        self.clipboard(old or "")
        return "" if text == "\x00" else text.strip()

    def do_selection(self, task, language=""):
        if not self.window():
            return Result(False, "Select some text first")
        text = self._selected_text()
        if not text:
            return Result(False, "I couldn't copy a selection. Highlight some text first")
        if config.redact(text) != text:
            return Result(False, "The selection holds a code or key, so I won't send it to a model")
        ask = {"explain": "Explain this to a student in plain words.", "simplify": "Rewrite this in simple words.",
               "summarize": "Summarize this in a few lines.", "summarise": "Summarize this in a few lines.",
               "translate": f"Translate this into {language.title() or 'English'}."}[task]
        answer = self.llm(ask, text[:8000])
        self.check()
        self.last_answer = answer
        return self.text_panel(task.title(), answer, answer.strip().splitlines()[0][:100])

    def do_read_aloud(self, what="selection"):
        if what == "page":
            from ..bridge import page_text
            hwnd = self.browser()
            text = page_text(hwnd) if hwnd else ""
        elif what == "last":
            text = self.last_answer
        else:
            text = self._selected_text() or self.last_answer
        if not text:
            return Result(False, "Select some text to read first")
        spoken = re.sub(r"[*#_|`]", " ", text[:3000])
        self._speak(spoken)
        self.speaking_until = time.monotonic() + len(spoken) / 13 + 1
        return Result(True, "Reading")

    def _speak(self, text):
        def job():
            import comtypes.client
            if self.speaker is None:
                self.speaker = comtypes.client.CreateObject("SAPI.SpVoice")
            self.speaker.Speak(text, 1 | 2)         # async, cancel anything already speaking
        comthread.post(job)

    def do_stop_reading(self):
        if self.speaker is not None:
            self._speak("")
        self.speaking_until = 0.0
        return Result(True, "Quiet")

    def do_calculate(self, expression):
        from ..spotlight import calculate, convert
        answer = convert(expression) or calculate(expression)
        if not answer:
            return Result(False, "I couldn't work that out")
        self.clipboard(answer)
        self.last_answer = f"{expression} = {answer}"
        return Result(True, f"{expression} = {answer}")

    def do_screen_note(self):
        """Local OCR of the window in front, tidied into notes by the model when there is one."""
        hwnd = self.window()
        if not hwnd or not self.bridge:
            return Result(False, "Open the slide or page first")
        image, _ = self.bridge.safe_image(hwnd)
        text = "\n".join(t for t, _ in self.bridge.read_text(image))
        self.check()
        if len(text) < 30:
            return Result(False, "I couldn't read enough text there")
        note = text[:1500]
        if self.planner and self.planner.chain.items:
            try:
                note = self.llm("Turn this screen text (from a slide or page) into short, clean study notes. Ignore menus and toolbars.", text)
            except RuntimeError:
                pass
        self.check()
        self.do_note(note)
        return self.text_panel("Saved to notes", note, "Saved to your notes")

    def do_greet(self):
        hour = dt.datetime.now().hour
        part = "morning" if 4 <= hour < 12 else "afternoon" if hour < 17 else "evening"
        name = (getattr(self, "settings", None) or {}).get("name", "")
        return Result(True, f"Good {part}{', ' + name if name else ''}. What shall we do?")
