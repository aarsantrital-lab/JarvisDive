"""Choosing things you can't pronounce: numbered badges, chat rows by position, and sound-alike names."""
import difflib
import logging
import re
import time
import unicodedata

from .. import winio
from ..bridge import CLICKABLE, Element, elements
from ..results import Result

log = logging.getLogger("pick")
NUMBERABLE = CLICKABLE | {"slider", "spinner", "image", "hyperlink", "headeritem", "menu"}
LIST_WORDS = r"(?:chat|conversation|dm|person|contact|row)"
NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                      "sixteen seventeen eighteen nineteen twenty".split())}


def sound(name):
    """Fold the spellings speech-to-text swaps in Nepali names: Aarzu/Arzu, Sushil/Susil, Bibek/Vivek."""
    s = re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKC", name).lower().replace("_", " ").replace("-", " "))
    for a, b in (("aa", "a"), ("ee", "i"), ("oo", "u"), ("ph", "f"), ("sh", "s"), ("chh", "c"), ("ch", "c"), ("th", "t"), ("dh", "d"),
                 ("bh", "b"), ("kh", "k"), ("gh", "g"), ("w", "b"), ("v", "b"), ("y", "i"), ("z", "j")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1", r"\1", s)


def alike(spoken, items, limit=3):
    """[(score, item)] where item[0] is an on-screen name that sounds like what was said. Best first."""
    want = sound(spoken).replace(" ", "")
    if len(want) < 3:
        return []
    scored = []
    for item in items:
        words = sound(item[0]).split()[:6]
        spans = words + ["".join(words[i:i + 2]) for i in range(len(words) - 1)]
        best = max((difflib.SequenceMatcher(None, want, w).ratio() for w in spans), default=0)
        if best >= 0.6:
            scored.append((best, item))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for score, item in scored:
        if item[0] not in seen:
            seen.add(item[0])
            out.append((score, item))
    return out[:limit]


def page_elements(hwnd):
    """In a browser only the web page, so a toolbar or sidebar button (Copilot's "Chat") is not mistaken for page content."""
    els = elements(hwnd)
    if winio.process_name(hwnd) not in winio.BROWSERS:
        return els, []
    # the first document that isn't a small one is the page; a side panel such as Copilot is small
    docs = [e.rect for e in els if e.role == "document"]
    biggest = max((r[2] * r[3] for r in docs), default=0)
    page = next((r for r in docs if r[2] * r[3] >= biggest / 2), None)
    if not page:
        return els, []
    x, y, w, h = page
    inside = [e for e in els if x <= e.center[0] <= x + w and y <= e.center[1] <= y + h]
    return inside, [e for e in els if e not in inside]


def row_title(row, els):
    """The first line of a row (the person's name), without the message preview."""
    x, y, w, h = row.rect
    inside = [e for e in els if e.role == "text" and e.name and x <= e.center[0] <= x + w and y <= e.center[1] <= y + h]
    name = min(inside, key=lambda e: (e.rect[1], e.rect[0])).name if inside else row.name
    return " ".join(unicodedata.normalize("NFKC", name).split()).removeprefix("Active ")[:40]


def list_rows(els):
    """The longest column of similar rows: a chat list or a list of results."""
    groups = {}
    for e in els:
        x, y, w, h = e.rect
        if e.role in ("listitem", "button", "link") and e.name and 40 <= h <= 120 and 150 <= w <= 700:
            groups.setdefault((round(x / 16), round(w / 32)), []).append(e)
    best = []
    for members in groups.values():
        rows = []
        for e in sorted(members, key=lambda e: e.rect[1]):
            if not rows or e.rect[1] - rows[-1].rect[1] >= rows[-1].rect[3] * 0.7:
                rows.append(e)
        if len(rows) >= 3 and (len(rows), -rows[0].rect[0]) > (len(best), -(best[0].rect[0] if best else 0)):
            best = rows
    return best


class Pick:
    numbers = ()            # [(x, y, name)] behind the badges on screen
    numbered = (0, 0.0)     # (window, time) they belong to
    seen_names = ()         # names read from lists, offered to speech recognition
    vocabulary_changed = staticmethod(lambda: None)

    def _numbered(self, els, what, page=()):
        self.numbers, self.grid_cell = [(*e.center, e.name) for e in els], None
        self.numbered = (winio.foreground(), time.monotonic())
        titles = [row_title(e, page) if page else e.name for e in els]
        self.seen_names = [n for t in titles if 2 < len(n := re.split(r"[,:(\n]| {2}", t)[0].strip()) <= 30][:30]
        self.vocabulary_changed()
        return Result(True, f"{len(els)} {what}. Say a number", badges=[(x, y) for x, y, _ in self.numbers])

    def do_show_numbers(self, rows=False):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window to number")
        els, _ = page_elements(hwnd)
        if rows:
            found = list_rows(els)
            if not found:
                return Result(False, "I can't pick out a list here. Say 'show numbers' instead")
            return self._numbered(found, "chats", els)
        found, seen = [], []
        for e in els:
            if e.role in NUMBERABLE and not e.password and not any(abs(e.center[0] - x) < 24 and abs(e.center[1] - y) < 18 for x, y in seen):
                seen.append(e.center)
                found.append(e)
        if len(found) < 40 and self.bridge:         # a thin accessibility tree: number the text on screen too
            try:
                image, rect = winio.window_image(hwnd)      # local OCR only, so no redaction needed
                for text, r in self.bridge.read_text(image, rect[:2]):
                    e = Element(text, "text", r, source="ocr")
                    x, y, w, h = r
                    if not any(x - 12 <= a <= x + w + 12 and y - 8 <= b <= y + h + 8 for a, b in seen):
                        seen.append(e.center)
                        found.append(e)
            except Exception as exc:
                log.warning("couldn't read the screen for numbering: %s", exc)
        if not found:
            return Result(False, "I can't see anything clickable")
        return self._numbered(found[:150], "things")

    def do_hide_numbers(self):
        self.numbers, self.grid_cell = (), None
        return Result(True, "", badges=[])

    def do_pick(self, n, button="left", count=1):
        if not 0 < n <= len(self.numbers):
            return Result(False, f"There's no number {n}")
        if self.grid_cell:
            if time.monotonic() - self.numbered[1] > 60:
                return self.do_grid()
            return self.pick_cell(n, button, count)
        x, y, name = self.numbers[n - 1]
        window, shown = self.numbered
        self.numbers = ()
        if winio.foreground() != window or time.monotonic() - shown > 60:
            return self.do_show_numbers()          # the screen moved on: number it afresh
        result = self.click_at(name, (x, y))
        result.badges = []
        return result

    def do_open_row(self, n=None):
        hwnd = self.chat_window()
        if not hwnd:
            return Result(False, "I couldn't get your chats on screen")
        rows, els = self.chat_rows(hwnd)
        if not rows:
            if n is None:
                return Result(False, "Which chat? I can't read the list, so say the name")
            return self.do_click(f"the {['last', 'first', 'second', 'third', 'fourth', 'fifth'][max(min(n, 5), 0)]} chat in the list")
        if n is None:
            result = self._numbered(rows, "chats", els)
            result.message = "Which chat? Say a number or a name"
            return result
        if not -1 <= n <= len(rows) or n == 0:
            return Result(False, f"I only see {len(rows)}")
        row = rows[n - 1 if n > 0 else -1]
        return self.click_at(row_title(row, els), row.center)
