"""Study plans, reading list, clipboard history and side-by-side windows."""
import collections
import datetime as dt
import html
import re
import time
import urllib.parse

import win32api
import win32con
import win32gui

from .. import config, winio
from ..bridge import elements
from ..grounding import parse_json
from ..results import Result
from ..router import act
from .desktop import folder


def looks_secret(text):
    """A single token mixing cases, digits and symbols is probably a password."""
    return (8 <= len(text) <= 64 and not re.search(r"\s|://|\\", text) and
            all(re.search(p, text) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]")))


class Organize:
    clips = None        # recent clipboard texts, newest first; memory only, never written to disk

    def remember_clip(self, text):
        """Called by the app when the clipboard changes. Anything that looks like a code or key is skipped."""
        if self.clips is None:
            self.clips = collections.deque(maxlen=15)
        text = (text or "").strip()
        if not text or "\x00" in text or len(text) > 20_000 or config.redact(text) != text or looks_secret(text) or winio.clipboard_is_private():
            return
        if text in self.clips:
            self.clips.remove(text)
        self.clips.appendleft(text)

    def do_clipboard_history(self):
        items = list(self.clips or ())
        lines = [f"{i}. {html.escape(' '.join(c.split())[:90])}" for i, c in enumerate(items, 1)]
        return Result(True, f"{len(items)} copied items", panel=("Clipboard history", lines or ["Nothing copied since JARVIS started"]))

    def do_clip_pick(self, n, paste=False):
        items = list(self.clips or ())
        if not -len(items) <= n <= len(items) or n == 0:
            return Result(False, f"I have {len(items)} copied items")
        self.clipboard(items[n - 1 if n > 0 else n])
        if paste and self.window():
            winio.press("ctrl+v")
            return Result(True, "Pasted")
        return Result(True, "Back on your clipboard")

    # prompts for AI tools: typed into their box as a draft, sent only when you say "send"
    def do_prompt_ai(self, app, text):
        sites = {"chatgpt": "https://chatgpt.com", "gemini": "https://gemini.google.com/app", "claude": "https://claude.ai/new",
                 "perplexity": "https://www.perplexity.ai"}
        host = urllib.parse.urlsplit(sites.get(app, "")).hostname or ""

        def is_tool(w):
            process = winio.process_name(w)
            if process.removesuffix(".exe") == app:
                return True                     # its own desktop app
            if process not in winio.BROWSERS or not host or app not in winio.title(w).lower():
                return False
            address = winio.address_bar(w)
            return (urllib.parse.urlsplit(address if "://" in address else "https://" + address).hostname or "") == host
        found = [w for w in winio.windows() if is_tool(w)]
        if found and winio.focus(found[0]):
            self.target = found[0]
        else:
            opened = self.do_open_url(sites[app]) if app in sites else self.do_open(app)
            if not opened.ok:
                return opened
            winio.wait_for(lambda: False, 2.5, self.halted)
        self.check()
        hwnd = self.window()

        def box():
            import win32gui
            top, bottom = win32gui.GetWindowRect(hwnd)[1::2]
            edits = [e for e in elements(hwnd) if e.role in ("edit", "combobox", "document", "group") and not e.password
                     and re.search(r"(?i)message|prompt|ask|chat|type|reply|anything", e.name) and e.rect[2] > 200
                     and e.center[1] > top + (bottom - top) * 0.3]
            return max(edits, key=lambda e: (e.role in ("edit", "combobox"), e.center[1]), default=None)
        target = self.wait(box, 6)
        if not target:
            return Result(False, f"I couldn't find the message box in {app}. Click into it and say 'type ...'")
        winio.click(*target.center)
        winio.wait_for(lambda: False, 0.3, self.halted)
        result = self.do_type_text(text)
        if not result.ok:
            return result
        self.draft = text
        return Result(True, f"Typed into {app}. Say send, or tell me what to change")

    # screenshots to a file, and new folders
    def do_save_screenshot(self):
        import mss
        import mss.tools
        target = folder("pictures") / "Screenshots"
        target.mkdir(parents=True, exist_ok=True)
        path = target / f"JARVIS {dt.datetime.now():%Y-%m-%d %H%M%S}.png"
        with winio.hidden_pointer(), mss.mss() as s:
            shot = s.grab(s.monitors[1])
            mss.tools.to_png(shot.rgb, shot.size, output=str(path))
        return self.listing("Screenshot", "Saved to Pictures, Screenshots", [(path.name, str(path))])

    def do_new_folder(self, name, where="documents"):
        name = re.sub(r"(?i)^(?:for|called|named)\s+(?:my |the )?", "", name.strip())
        if re.match(r"(?i)(?:in|inside|on|to)\b", name) or name.lower() in ("", "my", "the"):
            return Result(False, "What should the folder be called?", question=True,
                          then=lambda said: act("new_folder", f"Creating folder {said}", name=said, where=where))
        name = re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")[:80]
        if not name or name.upper() in ("CON", "PRN", "AUX", "NUL"):
            return Result(False, "That isn't a usable folder name")
        path = folder(where or "documents") / name
        if path.exists():
            return Result(False, f"{name} already exists in {path.parent.name}")
        path.mkdir()
        self.remember_undo(f"creating {name}", lambda: path.rmdir())     # only removes it while it's still empty
        return Result(True, f"Created {name} in {path.parent.name}")

    # reading list
    def do_read_later(self):
        hwnd = self.browser()
        if not hwnd:
            return Result(False, "Open the page you want to save")
        url = winio.address_bar(hwnd)
        if not url:
            return Result(False, "I couldn't read the page address")
        if re.match(r"[A-Za-z]:[\\/]", url):
            url = "file:///" + url
        elif "://" not in url:
            url = "https://" + url
        title = winio.title(hwnd).rsplit(" - ", 1)[0].split(" and ")[0]
        items = [i for i in config.read_json("reading.json", []) if i["url"] != url]
        items.append({"t": time.time(), "title": title[:120], "url": url})
        config.write_json("reading.json", items[-200:])
        return Result(True, f"Saved to your reading list: {title[:60]}")

    def do_reading_list(self):
        items = config.read_json("reading.json", [])[::-1][:20]
        if not items:
            return Result(True, "Your reading list is empty. Say 'save this page for later'")
        return self.listing("Reading list", f"{len(items)} saved pages. Say 'open the first one'", [(i["title"], i["url"]) for i in items])

    # study plan
    def do_study_plan(self, subject, topics=""):
        if subject.lower().strip() in ("my", "the", "a", "our", "this"):
            return Result(False, "For which subject?", question=True,
                          then=lambda said: act("study_plan", "Making a study plan", subject=said))
        today = dt.date.today()
        exam = next((e for e in config.read_json("exams.json", []) if subject.lower() in e["subject"].lower() and e["date"] >= today.isoformat()), None)
        days = max(1, min(21, (dt.date.fromisoformat(exam["date"]) - today).days)) if exam else 7
        self.ui_status("Planning your study", f"{subject}, {days} days")
        reply = self.llm('Reply only JSON {"days":[{"day":1,"task":"short concrete study task"}]}. One or two tasks per day, '
                         "spaced repetition, the last day is light revision.", f"Subject: {subject}\nDays available: {days}\nTopics: {topics or 'typical syllabus'}")
        tasks = [(int(d["day"]), str(d["task"])[:140]) for d in parse_json(reply)["days"] if d.get("task")][:40]
        self.check()
        if not tasks:
            return Result(False, "I couldn't make a plan")
        notes = config.read_json("notes.json", [])
        lines = []
        for day, task in tasks:
            date = today + dt.timedelta(days=max(0, min(days - 1, day - 1)))
            text = f"{date:%a %d %b}: {subject.title()} - {task}"
            notes.append({"t": time.time() + len(lines) * 1e-3, "text": text, "kind": "todo", "done": False})
            lines.append(html.escape(text))
        config.write_json("notes.json", notes)
        head = f"Exam in {(dt.date.fromisoformat(exam['date']) - today).days} days" if exam else "No exam date saved, so I planned a week"
        return Result(True, f"{len(tasks)} tasks added to your to-do list", panel=(f"Study plan: {subject.title()}", [head, *lines]))

    # two windows next to each other
    def do_side_by_side(self, left, right):
        windows = []
        for name in (left, right):
            if name in ("this", "this window", "it", "current", "current window"):
                found = [self.window()]
            else:
                found = [w for w in winio.windows_named(self.settings.get("apps", {}).get(name, name)) if w not in windows]
                if not found:           # a site: the browser showing it
                    found = [w for w in winio.windows() if name.lower() in winio.title(w).lower() and w not in windows]
            if not found or not found[0]:
                return Result(False, f"{name} doesn't seem to be open")
            windows.append(found[0])
        monitor = win32api.GetMonitorInfo(win32api.MonitorFromWindow(windows[0], win32con.MONITOR_DEFAULTTONEAREST))["Work"]
        x0, y0, x1, y1 = monitor
        half = (x1 - x0) // 2
        for i, hwnd in enumerate(windows):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetWindowPos(hwnd, win32con.HWND_TOP, x0 + i * half - 7, y0, half + 14, y1 - y0 + 7, win32con.SWP_SHOWWINDOW)
            winio.focus(hwnd)
        return Result(True, f"{left} and {right} side by side")
