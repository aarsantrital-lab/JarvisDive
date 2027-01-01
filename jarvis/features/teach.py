"""Taught targets ("this is the YouTube homepage"), the number grid and the rejected-command list."""
import html
import math
import re
import time
import urllib.parse

import win32api
import win32gui

from .. import config, fallback, winio
from ..bridge import elements
from ..grounding import risky
from ..results import Result
from ..router import NO, STOP, YES, act
from ..segment import split

FILE = "targets.json"
SAME = [(r"\bhamburger(?: menu| button| icon)?\b|\bthree lines\b|\bside ?(?:bar )?menu\b|\byoutube menu\b|\bguide\b", "hamburger menu"),
        (r"\bhome (?:page|screen)\b", "homepage")]
THIS = r"this(?: (?:button|spot|icon|link|one|place|box|field))?"
MENU = r"(?:the |my )?(?:youtube )?(?:hamburger(?: menu| button| icon)?|guide(?: button| menu)?|three lines|side menu|youtube menu)"


def norm(name):
    name = " ".join(re.sub(r"[^\w\s']", " ", name.lower()).split())
    name = re.sub(r"^(?:(?:the|my|a|an) )+", "", name)
    for pattern, word in SAME:
        name = re.sub(pattern, word, name)
    return re.sub(r"(?<=\S) (?:button|icon)$", "", name)


def targets():
    return config.read_json(FILE, {})


def match(body):
    t = body.lower().replace("\u2019", "'")

    def m(pattern):
        return re.fullmatch(pattern, t)

    if x := m(rf"{THIS} is (?:called |named |the |my )(?:the )?(.+)") or \
            m(rf"(?:remember|save|mark|teach) {THIS} (?:as )(?:the )?(.+)") or m(rf"(?:name|call) {THIS} (?:the )?(.+)"):
        name = norm(x[1])
        if name and len(name.split()) <= 5:
            return act("teach_target", f"Learning {name}", name=name)
    if x := m(r"forget (?:the |my )?(?:taught |saved )?(?:spot|target|button) (?:called |for )?(.+)") or m(r"forget where (?:the |my )?(.+?) is"):
        return act("forget_target", f"Forgetting {x[1]}", name=norm(x[1]))
    if m(r"(?:show|list)(?: me)?(?: my| the)? (?:taught|saved) (?:targets|spots|buttons)|what have i taught you"):
        return act("taught_targets", "Taught targets")
    if m(r"(?:(?:show|open|start|use|turn on)(?: me)?(?: the| a)? )?(?:number )?grid(?: mode| numbers| view)?|"
         r"(?:number|grid) the (?:whole |entire )?screen"):
        return act("grid", "Grid")
    if m(r"(?:hide|close|remove|turn off)(?: the)? grid(?: mode)?"):
        return act("hide_numbers", "Hiding")
    if x := m(r"zoom (?:in )?(?:on |into |to )?(?:(?:cell|number) )?(\d{1,4})"):
        return act("grid_zoom", f"Zooming {x[1]}", n=int(x[1]))
    if m(r"(?:show|list|read|open)(?: me)?(?: my| the)? (?:rejected|missed|failed|misunderstood) (?:commands|phrases)(?: log)?|"
         r"what did(?:n't| not)? you (?:not )?(?:understand|miss)"):
        return act("rejected", "Missed commands")
    if m(rf"(?:open|show|close|toggle|hide|expand|collapse) {MENU}"):
        return act("click", "Click the menu", target="hamburger menu")
    if m(r"(?:go to|open|click|show)(?: on)?(?: the)? youtube (?:home ?page|home screen|home|logo)"):
        return act("youtube_home", "YouTube home")
    known = targets()
    if known and t not in STOP | YES | NO:
        said = norm(t)
        if x := re.fullmatch(r"(?:(?:click|tap|press|open|hit|go to|show)(?: on)? )?(.+)", t):
            for name in (said, norm(x[1])):
                if name in known:
                    return act("click", f"Click {name}", target=name)
    return None


def _host(url):
    return urllib.parse.urlsplit("https://" + re.sub(r"^https?://", "", url or "")).hostname or ""


def _window_at(point):
    return win32gui.GetAncestor(win32gui.WindowFromPoint(point), 2)


def _anchored(rec, rect):
    """The taught spot in a window that may have moved or resized: measured from the edge it was nearest."""
    left, top, right, bottom = rect
    x = left + rec["x"] if rec["x"] <= rec["w"] / 2 else right - (rec["w"] - rec["x"])
    y = top + rec["y"] if rec["y"] <= rec["h"] / 2 else bottom - (rec["h"] - rec["y"])
    return x, y


def grid_points(width, height, left=0, top=0):
    """400 to 1000 equally spaced cell centres, and the cell size."""
    size = max(40.0, math.sqrt(width * height / 640))
    cols, rows = max(1, round(width / size)), max(1, round(height / size))
    while cols * rows < 400:
        cols, rows = cols + 1, rows + 1
    while cols * rows > 1000:
        cols, rows = cols - 1, rows - 1
    cw, ch = width / cols, height / rows
    return [(int(left + (c + .5) * cw), int(top + (r + .5) * ch)) for r in range(rows) for c in range(cols)], (cw, ch)


class Teach:
    grid_cell = None        # (width, height) of a grid cell while the grid is up

    def do_teach_target(self, name):
        if name in STOP | YES | NO:
            return Result(False, f"\u201c{name}\u201d already means something to me. Pick another name")
        point = win32api.GetCursorPos()
        hwnd = _window_at(point)
        if not hwnd or winio.is_own(hwnd):
            return Result(False, "Put the mouse on the thing first, not on my window")
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        app = winio.process_name(hwnd)
        known = targets()
        known[name] = {"app": app, "title": winio.title(hwnd), "host": _host(winio.address_bar(hwnd)) if app in winio.BROWSERS else "",
                       "x": point[0] - left, "y": point[1] - top, "w": right - left, "h": bottom - top,
                       "element": (winio.name_at(point) or "")[:80]}
        config.write_json(FILE, known)
        return Result(True, f"Got it. That's {name}")

    def do_forget_target(self, name):
        known = targets()
        if not known.pop(name, None):
            return Result(False, f"I haven't been taught {name}")
        config.write_json(FILE, known)
        return Result(True, f"Forgot {name}")

    def do_taught_targets(self):
        rows = [f"<b>{html.escape(n)}</b> in {html.escape(r.get('host') or r['app'])}" for n, r in targets().items()]
        return Result(True, f"{len(rows)} taught" if rows else "Nothing taught yet. Point at something and say 'this is the ...'",
                      panel=("Taught targets", rows))

    def do_rejected(self):
        rows = [f"<b>{html.escape(r['said'])}</b><br>{html.escape(r['t'])} in {html.escape(r['app'])}" for r in reversed(fallback.recorded())]
        return Result(True, f"{len(rows)} missed commands" if rows else "Nothing missed yet", panel=("Missed commands", rows))

    def taught_click(self, hwnd, target, button="left", count=1, confirmed=False):
        """Click a taught spot, or None when the context no longer matches and the normal search should run."""
        name = norm(target)
        rec = targets().get(name)
        if not rec or winio.process_name(hwnd) != rec["app"]:
            return None
        if rec["app"] in winio.BROWSERS and _host(winio.address_bar(hwnd)) != rec["host"]:
            return None
        rect = win32gui.GetWindowRect(hwnd)
        point = _anchored(rec, rect)
        element = rec.get("element", "")
        if element and (winio.name_at(point) or "")[:80] != element:
            same = [e.center for e in elements(hwnd) if e.name[:80] == element]
            if not same:
                return None
            point = min(same, key=lambda c: math.dist(c, point))
        elif not element and (abs(rect[2] - rect[0] - rec["w"]) > rec["w"] / 10 or
                              winio.title(hwnd).rsplit(" - ", 1)[-1] != rec["title"].rsplit(" - ", 1)[-1]):
            return None
        under = winio.name_at(point) or element
        return self._press(hwnd, name, point, name, button, count, confirmed, False, len(under) <= 40 and risky(under), "taught")

    def do_alias_run(self, phrase):
        for step in split(config.read_json("aliases.json", {}).get(phrase, "")):
            self.submit(step, "alias")
        return Result(True, "")

    def do_youtube_home(self):
        hwnd = self.window()
        if hwnd and "youtube" in winio.title(hwnd).lower():
            return self.do_click("youtube homepage")
        return self.do_open_url("youtube.com")

    # the grid: the last resort when names, OCR and taught spots all miss
    def do_grid(self):
        points, cell = grid_points(win32api.GetSystemMetrics(0), win32api.GetSystemMetrics(1))
        return self._grid(points, cell, "Say a number to click it, or 'zoom' and the number")

    def do_grid_zoom(self, n):
        if not self.grid_cell or not 0 < n <= len(self.numbers):
            return Result(False, "Say 'show grid' first" if not self.grid_cell else f"There's no number {n}")
        x, y = self.numbers[n - 1][:2]
        cw, ch = self.grid_cell
        cw, ch = cw * 1.8, ch * 1.8           # wider than the cell, so the sub numbers don't overlap
        points = [(int(x + (c - 1) * cw / 3), int(y + (r - 1) * ch / 3)) for r in range(3) for c in range(3)]
        return self._grid(points, (cw / 3, ch / 3), "Say 1 to 9")

    def _grid(self, points, cell, message):
        self.numbers = [(x, y, "") for x, y in points]
        self.grid_cell = cell
        self.numbered = (0, time.monotonic())
        return Result(True, message, badges=points)

    def pick_cell(self, n, button="left", count=1):
        x, y = self.numbers[n - 1][:2]
        self.numbers, self.grid_cell = (), None
        winio.move(x, y)
        result = self.do_click_here(button, count)
        result.badges = []
        return result
