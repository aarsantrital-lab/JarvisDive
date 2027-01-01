"""Selected-text translation and code review, voice notes, video word search, page data to a file,
notifications, drag and drop, display switching and Bluetooth."""
import collections
import csv
import datetime as dt
import html
import io
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

from .. import config, winio
from ..results import Result
from ..router import act

LANGUAGES = "nepali|english|hindi|japanese|korean|chinese|french|german|spanish|arabic|russian|bengali|urdu"
NOTIFICATIONS = Path.home() / "AppData/Local/Microsoft/Windows/Notifications/wpndatabase.db"
MODES = {"extend": "/extend", "duplicate": "/clone", "second": "/external", "pc": "/internal"}


def match(body):
    t = body.lower().replace("\u2019", "'")

    def m(pattern):
        return re.fullmatch(pattern, t)

    def orig(x, group):
        return body[x.start(group):x.end(group)]

    if x := m(rf"translate (?:this|that|it|this text)(?: (?:to|into|in) ({LANGUAGES}))?"):
        return act("translate", "Translating", language=x[1] or "english", text="")
    if x := m(rf"translate (?!.*\b(?:selection|selected|highlighted)\b|(?:my |the )?clipboard|what i copied|(?:this )?(?:to|into) (?:a )?(?:terminal |powershell )?command)(.+?) (?:to|into) ({LANGUAGES})") or \
            m(rf"how do (?:you|i) say (.+?) in ({LANGUAGES})"):
        return act("translate", "Translating", language=x[2], text=orig(x, 1))
    if m(r"(?:review|refactor|improve|suggest (?:a )?refactor(?:ing)? (?:for|of))(?: this| the| my)?(?: selected)? code|suggest (?:code )?improvements(?: (?:to|for) this(?: code)?)?"):
        return act("review_code", "Reading the code")
    if x := m(r"(?:look up|background on|who(?:'s| is)) (?:the )?person (?:called |named )?(.+)") or m(r"(?:look up|tell me about) (.+) with sources"):
        return act("wikipedia", "Looking up", topic=orig(x, 1))
    if m(r"(?:start|begin|record|take)(?: a| the)? voice note|start (?:transcribing|taking notes|recording (?:a )?note)|transcribe (?:this|what i say)(?: and take notes)?"):
        return act("voice_note", "Taking notes", on=True)
    if m(r"(?:stop|end|finish)(?: the)? (?:voice note|transcribing|taking notes)|save (?:the )?(?:voice note|transcript)"):
        return act("voice_note", "Saving the note", on=False)
    if x := m(r"(?:jump|skip|go|seek) to (?:where|when|the (?:part|bit|moment) (?:where|when|about)) (?:(?:he|she|they|it) (?:says?|said|talks? about|mentions?) )?(.+?)(?: is (?:said|mentioned))?") or \
            m(r"(?:find|search) (?:the|this) video for (.+)"):
        return act("video_find", "Searching the video", phrase=x[1].strip(" \"'"))
    if x := m(r"(?:extract|export|save|pull)(?: out)?(?: the| all(?: the)?)? (table|data|prices|emails|links|list)(?: (?:from|on|of) (?:this|the) (?:page|screen|window))?"
              r"(?: (?:to|into|as) (?:a )?(?:file|csv|table|spreadsheet))?"):
        if x[1] in ("table", "data") or re.search(r"\b(?:from|on|of|to|into|as)\b", t):
            return act("extract", "Reading the page", what=x[1])
    if m(r"(?:read|show|check|summari[sz]e|triage)(?: me)?(?: my| the)?(?: new| recent| latest)? notifications|(?:any )?(?:new )?notifications|what did i miss"):
        return act("notifications", "Checking notifications")
    if x := m(r"drag (?:the )?(.+?) (?:and (?:drop|put)(?: it)? )?(?:to|onto|into|on|in) (?:the )?(.+)"):
        if re.fullmatch(r"(?:(?:this |that )?window|it|this|that)", x[1]) or re.fullmatch(r"(?:left|right)(?: side| half)?", x[2]):
            return None             # "drag the window to the left" snaps it
        return act("drag", f"Dragging {x[1]}", source=x[1], target=x[2])
    if x := m(r"(extend|duplicate|mirror)(?: the| my)? (?:display|screen)s?|(?:use )?(second screen|pc screen|laptop screen) only"):
        mode = x[1] or x[2].split()[0]
        mode = {"mirror": "duplicate", "laptop": "pc"}.get(mode, mode)
        # a screen you can't see is hard to undo, so that one asks first
        return act("display", "Switch to the second screen only" if mode == "second" else "Switching screens", confirm=mode == "second", mode=mode)
    if m(r"(?:list|show|what are)(?: me)?(?: my| the)?(?: connected| paired)? bluetooth devices"):
        return act("bluetooth_devices", "Checking Bluetooth")
    return None


def video_id(url):
    m = re.search(r"(?:[?&]v=|youtu\.be/|/shorts/)([\w-]{11})", url or "")
    return m[1] if m else ""


def captions(xml):
    """[(seconds, text)] from either caption format."""
    out = []
    for node in ET.fromstring(xml).iter():
        start = node.get("t") if node.tag == "p" else node.get("start") if node.tag == "text" else None
        words = " ".join(html.unescape("".join(node.itertext())).split())
        if start is not None and words:
            out.append((int(float(start) / (1000 if node.tag == "p" else 1)), words))
    return out


def find_spoken(lines, phrase):
    """Seconds where the phrase starts, also when it runs over two caption lines."""
    want = re.sub(r"[^\w ]", "", phrase.lower()).split()
    words, times = [], []
    for seconds, text in lines:
        for word in re.sub(r"[^\w ]", "", text.lower()).split():
            words.append(word)
            times.append(seconds)
    return [times[i] for i in range(len(words) - len(want) + 1) if words[i:i + len(want)] == want] if want else []


def csv_safe(text):
    """Model CSV as rows, with cells a spreadsheet would run as formulas quoted."""
    rows = [r for r in csv.reader(io.StringIO(text.strip().strip("`").removeprefix("csv").strip())) if r]
    return [["'" + c if c[:1] in "=+-@" and not re.fullmatch(r"[+-]?[\d.,]+", c) else c for c in r] for r in rows]


def toasts(path=NOTIFICATIONS, hours=24):
    """[(app, title, body, when)] from the Windows notification database, newest first. Reads a copy."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        for suffix in ("", "-wal"):
            if (source := Path(f"{path}{suffix}")).exists():
                shutil.copyfile(source, Path(temp) / f"n.db{suffix}")
        db = sqlite3.connect(Path(temp) / "n.db")
        try:
            rows = db.execute("select h.PrimaryId, n.Payload, n.ArrivalTime from Notification n join NotificationHandler h "
                              "on n.HandlerId = h.RecordId where n.Type = 'toast' order by n.ArrivalTime desc").fetchall()
        finally:
            db.close()
    out = []
    for app, payload, arrived in rows:
        when = arrived / 1e7 - 11_644_473_600           # Windows FILETIME to Unix seconds
        if when < time.time() - hours * 3600:
            continue
        try:
            texts = [" ".join(t.text.split()) for t in ET.fromstring(payload).iter("text") if t.text and t.text.strip()]
        except (ET.ParseError, TypeError):
            continue
        if texts:
            parts = [x for x in re.split(r"[!_]", app)[0].split(".") if x.lower() not in ("desktop", "app", "notification", "exe")]
            name = parts[-1] if parts else app
            out.append((name, config.redact(texts[0])[:80], config.redact(" ".join(texts[1:]))[:160], when))
    return out


def _save(folder_name, name, text):
    from .desktop import folder
    target = (folder("documents") or Path.home()) / folder_name
    target.mkdir(parents=True, exist_ok=True)
    path = target / name
    path.write_text(text, encoding="utf-8-sig")
    return path


class More:
    transcript = None       # lines of the voice note being taken

    def _selection(self):
        text = (winio.selected_text() or "").strip() if self.window() else ""
        if not text:
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                text = str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)).strip()
            except (TypeError, OSError):
                text = ""
            finally:
                win32clipboard.CloseClipboard()
        return text

    def do_translate(self, language, text=""):
        text = text or self._selection()
        if not text:
            return Result(False, "Select or copy the text first")
        out = self.llm(f"Translate the text into {language.title()}. Reply with only the translation.", text)
        self.last_answer = out
        return Result(True, out[:200], panel=(f"In {language.title()}", [html.escape(out), f"<i>{html.escape(text[:300])}</i>"]))

    def do_review_code(self):
        code = self._selection()
        if not code:
            return Result(False, "Select or copy the code first")
        out = self.llm("Review this code. List bugs first, then at most five refactoring suggestions with short snippets. Change nothing.", code)
        return Result(True, "Suggestions only. Nothing was changed", panel=("Code review", [f"<pre>{html.escape(out)}</pre>"]))

    def do_voice_note(self, on=True):
        if on:
            self.transcript = []
            return Result(True, "Taking notes. Say 'stop taking notes' when you're done")
        lines = self.transcript
        if lines is None:
            return Result(False, "I wasn't taking notes")
        if not lines:
            self.transcript = None
            return Result(True, "Nothing was said, so nothing was saved")
        now = dt.datetime.now()
        path = _save("JARVIS notes", f"{now:%Y-%m-%d %H%M%S}.md", f"# Voice note, {now:%d %B %Y %H:%M}\n\n" + "\n".join(lines) + "\n")
        self.transcript = None
        return self.listing("Voice note", f"Saved {len(lines)} lines to Documents, JARVIS notes", [(path.name, str(path))])

    def do_video_find(self, phrase):
        hwnd = self.browser()
        found = video_id(winio.address_bar(hwnd)) if hwnd else ""
        if not found:
            return Result(False, "Open the YouTube video first")
        data = requests.post("https://www.youtube.com/youtubei/v1/player", timeout=10, json={
            "context": {"client": {"clientName": "ANDROID", "clientVersion": "20.10.38"}}, "videoId": found}).json()
        self.check()
        tracks = data.get("captions", {}).get("playerCaptionsTracklistRenderer", {}).get("captionTracks", [])
        if not tracks:
            return Result(False, "This video has no captions to search")
        track = min(tracks, key=lambda t: (not t.get("languageCode", "").startswith("en"), t.get("kind") == "asr"))
        if urllib.parse.urlsplit(track["baseUrl"]).hostname != "www.youtube.com":
            return Result(False, "I couldn't read the captions")
        hits = find_spoken(captions(requests.get(track["baseUrl"], timeout=10).text), phrase)
        self.check()
        if not hits:
            return Result(False, f"I don't hear \u201c{phrase}\u201d in the captions")
        self._go(hwnd, f"https://www.youtube.com/watch?v={found}&t={max(0, hits[0] - 2)}s")
        times = ", ".join(f"{s // 60}:{s % 60:02}" for s in hits[:8])
        return Result(True, f"Jumped to {times.split(',')[0]}", panel=(f"\u201c{phrase}\u201d is said at", [times]))

    def do_extract(self, what="table"):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window to read")
        text = (winio.page_text(hwnd) or "").strip()
        if not text and self.bridge:
            image, rect = winio.window_image(hwnd)
            text = "\n".join(t for t, _ in self.bridge.read_text(image, rect[:2]))
        if not text:
            return Result(False, "I couldn't read any text here")
        self.ui_status("Extracting", what)
        rows = csv_safe(self.llm(f"Extract the {what} from the material as CSV with a header row. Reply with only the CSV.", text))
        self.check()
        if len(rows) < 2:
            return Result(False, f"I found no {what} to extract")
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(rows)
        path = _save("JARVIS exports", f"{what} {dt.datetime.now():%Y-%m-%d %H%M%S}.csv", buffer.getvalue())
        return self.listing("Extracted", f"{len(rows) - 1} rows saved to Documents, JARVIS exports", [(path.name, str(path))],
                            [" | ".join(r)[:120] for r in rows[:6]])

    def do_notifications(self):
        try:
            found = toasts()
        except (OSError, sqlite3.Error):
            return Result(False, "I couldn't read the Windows notifications")
        if not found:
            return Result(True, "No notifications in the last day")
        groups = collections.defaultdict(list)
        for app, title, body, _ in found:
            if (title, body) not in groups[app]:
                groups[app].append((title, body))
        lines = []
        for app, items in sorted(groups.items(), key=lambda g: -len(g[1])):
            lines.append(f"<b>{html.escape(app)}</b> ({len(items)})")
            lines += [html.escape(f"{title}: {body}" if body else title) for title, body in items[:3]]
        summary = ", ".join(f"{len(v)} from {k}" for k, v in list(groups.items())[:3])
        return Result(True, summary, panel=("Notifications", lines))

    def do_erase_typed(self, count):
        if not self.window():
            return Result(False, "No window to erase in")
        for _ in range(min(int(count), 2000)):
            self.check()
            winio.press("backspace")
        return Result(True, "Scratched")

    # drag and drop: by screen name, by number from 'show numbers' or the grid, or onto another app's window
    def _spot(self, hwnd, name):
        if (n := re.fullmatch(r"(?:number )?(\d{1,4})", name)) and 0 < int(n[1]) <= len(self.numbers):
            return tuple(self.numbers[int(n[1]) - 1][:2]), hwnd
        from ..grounding import Grounder
        found = Grounder(self.bridge, self.check).find(hwnd, name)
        if len(found) == 1 and found[0].source != "none":
            return found[0].center, hwnd
        app = re.sub(r" (?:window|app|folder)$", "", name)
        import win32gui
        other = next((w for w in winio.windows() if w != hwnd and app in winio.title(w).lower()), None)
        if other:
            left, top, right, bottom = win32gui.GetWindowRect(other)
            return ((left + right) // 2, (top + bottom) // 2), other
        return None, None

    def do_drag(self, source, target, confirmed=False):
        hwnd = self.window()
        if not hwnd or not self.bridge:
            return Result(False, "No window to drag in")
        start, _ = self._spot(hwnd, source)
        end, over = self._spot(hwnd, target)
        self.check()
        if not start or not end:
            return Result(False, f"I can't pin down {source if not start else target}. Say 'show numbers', then 'drag 3 to 12'")
        under = winio.name_at(end) or ""
        unnamed_number = not under and re.fullmatch(r"(?:number )?\d+", target)
        if not confirmed and (unnamed_number or re.search(r"(?i)recycle|trash|\bbin\b|delete|send", f"{target} {under[:60]}")):
            yes = act("drag", "Dragging", source=source, target=target, confirmed=True)
            return Result(False, f"Dragging {source} to {target} may delete or send it", [(f"Drag {source[:20]}", yes)], marks=[end])
        if over != hwnd:
            winio.focus(hwnd)
        winio.drag([start, (start[0] + 12, start[1] + 12), end], step=0.004)
        self.numbers = ()
        return Result(True, f"Dragged {source} to {target}", badges=[])

    def do_display(self, mode):
        subprocess.Popen(["DisplaySwitch.exe", MODES[mode]])
        return Result(True, {"extend": "Extending the screen", "duplicate": "Mirroring the screen",
                             "second": "Second screen only", "pc": "Laptop screen only"}[mode])

    def do_bluetooth_devices(self):
        script = "Get-PnpDevice -Class Bluetooth -PresentOnly | Where-Object {$_.InstanceId -like 'BTHENUM\\DEV_*' -or $_.InstanceId -like 'BTHLE\\DEV_*'} | ForEach-Object {$_.FriendlyName}"
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                             timeout=20, creationflags=0x08000000).stdout
        names = list(dict.fromkeys(n.strip() for n in out.splitlines() if n.strip()))
        rows = [html.escape(n) for n in names] or ["None paired, or Bluetooth is off"]
        return Result(True, f"{len(names)} paired devices. Connecting them is done in Bluetooth settings", panel=("Bluetooth", rows))
