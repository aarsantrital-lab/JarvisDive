"""Phase 2 actions, mixed into Executor: click/hover by name, plans, draft corrections, latest video."""
import html
import logging
import re
import time
import urllib.parse

import requests

from . import winio
from .bridge import OTP_CONTEXT, clean
from .grounding import ORDINALS, Grounder, risky
from .features.commands import ITEMS
from .catalog import CONFIRM
from .planner import PlanError
from .pipeline import Halted
from .results import Result
from .router import act

log = logging.getLogger("screen")


class ScreenActions:
    bridge = planner = None      # set by the app; without them these actions explain what is missing
    draft = ""                   # last text typed and not sent
    goal = ""                    # goal of the last plan
    last_query = ""
    last_target = ""

    def do_click(self, target, button="left", count=1, pick=None, confirmed=False, hover=False):
        hwnd = self.window()
        if not hwnd or not self.bridge:
            return Result(False, "No window to click in")
        if target.lower() in ("it", "that", "this", "that one", "this one", "them"):
            if not self.last_target:
                return Result(False, "Click what?", question=True)
            target = self.last_target
        self.last_target = target
        if not hover and (taught := self.taught_click(hwnd, target, button, count, confirmed)):
            return taught
        if not hover and (n := re.fullmatch(r"(?i)(?:number )?(\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten)", target)):
            words = "one two three four five six seven eight nine ten".split()
            number = int(n[1]) if n[1].isdigit() else words.index(n[1].lower()) + 1
            if number < 100 or number <= len(self.numbers):        # "click 2025" is text on the screen
                return self.do_pick(number, button, count) if self.numbers else self.do_show_numbers()
        if not hover and re.fullmatch(r"(?i)(?:(?:a|the|my) )?(?:instagram )?(?:chats?|conversations?)", target):
            return self.do_open_row(None)
        if not hover and winio.process_name(hwnd) in winio.BROWSERS:
            if "youtube" in winio.title(hwnd).lower():          # YouTube calls its hamburger "Guide"
                target = re.sub(r"(?i)\b(?:hamburger(?: menu)?|three lines|youtube menu)\b", "guide", target)
            if (home := HOME.fullmatch(target)) and self._go_home(hwnd, (home[1] or "homepage").replace(" ", "")):
                return Result(True, "Went to the home page")
        if re.fullmatch(r"(?:the )?(?:windows )?desktop", target.lower()):
            return self._click_desktop(button)
        if (button, count) != ("left", 1):          # "double click the first file"
            if found_item := self._nth_item(hwnd, target):
                return self._press(hwnd, found_item.name or target, found_item.center, target, button, count, confirmed, hover, False, "item")
        began = time.perf_counter()
        grounder = Grounder(self.bridge, self.check)
        try:
            found = grounder.find(hwnd, target)
        except (RuntimeError, ValueError, OSError) as e:        # no vision model: still offer numbers and the grid
            log.warning("grounding failed: %s", e)
            found = []
        self.check()
        if pick:
            found = [t for t in found if abs(t.center[0] - pick[0]) < 30 and abs(t.center[1] - pick[1]) < 30]
            if not found:
                return Result(False, "The screen changed. Ask again")
        if not found:
            if not hover and winio.process_name(hwnd) in winio.BROWSERS and self._go_home(hwnd, target):
                return Result(True, "Went to the home page")
            if not hover and not self.planning:     # not found by name: number everything so it can be picked
                numbered = self.do_show_numbers()
                if not numbered.ok:
                    numbered = self.do_grid()
                    numbered.message = f"I can't see {target}. Say a number on the grid"
                else:
                    numbered.message = f"I can't see {target}. Say a number, or 'show grid'"
                numbered.ok = False                 # so "click the box and type hi" doesn't type into the wrong place
                numbered.rejected = f"click {target!r}: not in the accessibility tree, OCR or vision"
                return numbered
            return Result(False, f"I can't see {target}")
        verb = "Hover" if hover else "Click"
        if len(found) > 1:
            found = found[:5]
            options = [(f"{' '.join(t.name.split())[:30]} ({_where(t.center, hwnd)})",
                        act("click_at", f"{verb} {t.name[:30]}", name=t.name, point=t.center)) if t.source != "none" else
                       ("None of these: number everything", act("show_numbers", "Numbering")) for t in found]
            return Result(False, f"Which one: {target}?", options, marks=[t.center for t in found])
        t = found[0]
        if t.source == "holo":
            t = grounder.hover_verify(hwnd, t)
            if not t:
                return Result(False, f"I couldn't pin down {target}, so I didn't click")
        result = self._press(hwnd, t.name, t.center, target, button, count, confirmed, hover, t.consequential, t.source)
        log.info("click %r took %.2fs, ok=%s", target, time.perf_counter() - began, result.ok)
        return result

    def _nth_item(self, hwnd, target):
        m = re.fullmatch(r"(?i)(?:the )?(first|second|third|fourth|fifth|last) (\w+)", target)
        kind = m and ITEMS.get(m[2].lower(), "item" if m[2].lower() in ("chat", "message", "row") else None)
        if not kind:
            return None
        items = self._items(hwnd, kind)
        n = ORDINALS[m[1].lower()]
        return items[n] if -len(items) <= n < len(items) else None

    def do_click_here(self, button="left", count=1, confirmed=False):
        """Click wherever the pointer is, which is where the last click landed."""
        import win32api
        import win32gui
        x, y = win32api.GetCursorPos()
        top = win32gui.GetAncestor(win32gui.WindowFromPoint((x, y)), 2)
        if winio.is_own(top):
            return Result(False, "The pointer is over my own window")
        name = winio.name_at((x, y)) or ""
        if not confirmed and button == "left" and len(name) <= 40 and risky(name):
            yes = act("click_here", f"Click {name[:30]}", button=button, count=count, confirmed=True)
            return Result(False, f"Clicking {name[:30]} may send, delete or buy", [(f"Click {name[:30]}", yes)], marks=[(x, y)])
        winio.click(x, y, button=button, count=count)
        return Result(True, "Right-clicked" if button == "right" else "Double-clicked" if count == 2 else "Clicked")

    def click_at(self, name, point, confirmed=False):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window to click in")
        return self._press(hwnd, name, tuple(point), name, "left", 1, confirmed, False, False, "number")

    def do_click_at(self, name, point, confirmed=False):
        return self.click_at(name, point, confirmed)

    def _press(self, hwnd, name, point, target, button, count, confirmed, hover, flagged, source):
        short = " ".join(name.split())[:30]
        if winio.foreground() != hwnd:
            return Result(False, "The window changed, so I didn't click")
        if not winio.uncover(hwnd, point):
            return Result(False, f"Something is covering {short}, so I didn't click")
        if hover:
            winio.move(*point)
            return Result(True, f"Hovering {short}")
        label = name if len(name) <= 40 else ""     # long names are rows of content (a message preview), not button labels
        if not confirmed and (flagged or risky(label) or risky(target[:60])):
            yes = act("click_at", f"Click {short}", name=name, point=point, confirmed=True)
            return Result(False, f"Clicking {short} may send, delete or buy", [(f"Click {short}", yes)], marks=[point])

        def state():
            return winio.title(hwnd), winio.focused_name(), winio.area_hash(*point)
        winio.point_at(*point, "right" if button == "right" else "double" if count == 2 else "left")          # our pointer arrives, then holds still for the before/after comparison
        winio.move(*point)
        winio.wait_for(lambda: False, 0.25, self.halted)        # let hover styles settle before comparing
        before = state()
        self.check()
        log.info("click %s via %s at %s", button, source, point)
        winio.click(*point, button=button, count=count)
        self.draft = ""
        changed = self.wait(lambda: winio.foreground() != hwnd or state() != before, 2.5)
        return Result(True, f"Clicked {short}" if changed else f"I clicked {short} but nothing changed. Try 'show numbers'")

    def _click_desktop(self, button):
        import win32api
        import win32gui
        if win32gui.GetClassName(winio.foreground()) not in ("Progman", "WorkerW"):
            winio.press("win+d")
            winio.wait_for(lambda: False, 0.6, self.halted)
        self.check()
        width, height = win32api.GetSystemMetrics(0), win32api.GetSystemMetrics(1)
        for x, y in ((0.75, 0.5), (0.6, 0.3), (0.9, 0.7), (0.5, 0.15)):
            point = (int(width * x), int(height * y))
            if winio.is_empty_desktop(point):
                winio.click(*point, button=button)
                return Result(True, f"{button.title()}-clicked the desktop")
        return Result(False, "I couldn't find an empty spot on the desktop")

    def do_hover(self, target):
        return self.do_click(target, hover=True)

    # plans
    def do_plan(self, goal, steps=None, replans=0):
        if steps is None and not replans and self.has_brain():         # a brain is set in .env: see, think, act
            self.goal = goal
            if (result := self.do_agent(goal)) is not None:
                return result
        if not self.planner or not self.planner.chain.items:
            return Result(False, "I didn't get that, and no planner key is set")
        self.goal, last = goal, ""
        while True:
            try:
                if steps is None:
                    try:
                        state = self.bridge.packet(self.window(), goal, last=last, summary=False) if self.bridge else {}
                    except Exception as e:          # a screen we can't read must not stop a request that doesn't need it
                        log.warning("state packet failed: %s", e)
                        state = {"last": last}
                    self.check()
                    kind, value = self.planner.plan(goal, state)
                    self.check()
                    if kind == "none":
                        return Result(True, "")
                    if kind == "ask":
                        return Result(False, value, question=True)
                    steps = value
                message = "Done"
                panel = badges = None
                for i, (action, args) in enumerate(steps):
                    self.check()
                    rest = steps[i + 1:]
                    label = f"{action.replace('_', ' ')} {next(iter(args.values()), '')}"[:60]
                    self.ui_status(label, f"Step {i + 1} of {len(steps)}" if len(steps) > 1 else "")
                    if action in CONFIRM and not args.get("confirmed"):
                        first = act(action, CONFIRM[action])
                        yes = act("chain", CONFIRM[action], first=first, goal=goal, steps=rest) if rest else first
                        return Result(False, f"{CONFIRM[action]}? Choose 1 to do it", [(CONFIRM[action], yes)])
                    self.planning = True
                    try:
                        result = self.run(action, args)
                    finally:
                        self.planning = False
                    if result.options:          # pause the plan: the chosen option runs first, then the rest
                        options = result.options if not rest else [
                            (label_, act("chain", route.say, first=route, goal=goal, steps=rest)) for label_, route in result.options]
                        return Result(False, result.message, options, result.marks)
                    if result.question:
                        return result
                    if not result.ok:
                        raise PlanError(result.message)
                    message, panel, badges = result.message or message, result.panel or panel, result.badges if result.badges is not None else badges
                    if rest:
                        winio.wait_for(lambda: False, 0.4, self.halted)     # let the screen settle between steps
                return Result(True, message, panel=panel, badges=badges)
            except Halted:
                raise
            except (PlanError, ValueError, RuntimeError, KeyError, TypeError, OSError) as e:
                log.warning("plan step failed: %s", e)
                if replans >= 1 or "all planner adapters failed" in str(e):
                    reason = "I couldn't reach the planner. Check the internet" if "adapters failed" in str(e) else str(e)
                    return Result(False, reason[:160])
                replans, last, steps = replans + 1, clean(str(e), bool(OTP_CONTEXT.search(str(e))))[:200], None

    def do_chain(self, first, goal, steps):
        result = self.run(first.action, first.args)
        if result.options or not result.ok:
            return result
        return self.do_plan(goal, steps=steps)

    # barge-in corrections: "no wait, tomorrow"
    def do_amend(self, change):
        if not self.planner or not self.planner.chain.items:
            return Result(False, "I need a planner key to apply corrections")
        if not self.draft:
            if self.goal:
                return self.do_plan(f"{self.goal}. Correction: {change}")
            return Result(False, "Nothing to correct")
        hwnd = self.window()
        value = (winio.focused_text() or "").replace("\r", "").rstrip("\n")
        if re.fullmatch(r"(?i)(?:clear|delete|remove|erase|scrap) ?(?:that|it|this|everything|the (?:message|draft|text))?", change.strip(" .")):
            if not hwnd or not value.endswith(self.draft):
                return Result(False, "I can't safely erase that draft. Clear it by hand")
            for _ in range(len(self.draft)):
                self.check()
                winio.press("backspace")
            self.draft = ""
            return Result(True, "Erased")
        if not hwnd or not value.endswith(self.draft) or clean(self.draft) != self.draft:
            return Result(False, "I can't safely edit that draft. Change it by hand")
        try:
            new = self.planner.rewrite(self.draft, change)
        except PlanError as e:
            return Result(False, f"I left the draft alone: {e}")
        self.check()
        if not new or len(new) > 2000:
            return Result(False, "The correction didn't work")
        for _ in range(len(self.draft)):
            self.check()
            winio.press("shift+left")
        self.draft = ""
        return self.do_type_text(new)

    # YouTube: the channel's public feed, so any phrasing gets the same answer
    def do_latest_video(self, channel=""):
        channel = channel or self.last_query
        if not channel:
            return Result(False, "Whose latest video?")
        headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en", "Cookie": "CONSENT=YES+1"}
        page = requests.get("https://www.youtube.com/results", params={"search_query": channel, "sp": "EgIQAg=="}, headers=headers, timeout=10).text
        self.check()
        m = re.search(r'"channelRenderer":\{"channelId":"(UC[\w-]{22})","title":\{"simpleText":"((?:[^"\\]|\\.)*)"', page)
        if not m:
            return self.do_search_web(f"{channel} latest video", "youtube")
        channel_id, name = m[1], m[2]
        if re.sub(r"\W", "", channel.lower()) not in re.sub(r"\W", "", name.lower()):
            url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(channel)
            return Result(False, f"The closest channel is {name}. Is that right?",
                          [(f"Yes, {name}", act("latest_video", "Latest video", channel=name)), ("Just search", act("open_url", "Searching", url=url))])
        feed = requests.get("https://www.youtube.com/feeds/videos.xml", params={"channel_id": channel_id}, headers=headers, timeout=10)
        entry = re.search(r"<entry>.*?<yt:videoId>([\w-]+)</yt:videoId>.*?<title>(.*?)</title>.*?<published>([\d-]+)", feed.text, re.S)
        if not entry:
            return self.do_search_web(f"{channel} latest video", "youtube")
        self.check()
        opened = self.do_open_url(f"https://www.youtube.com/watch?v={entry[1]}")
        return Result(opened.ok, f"{name}: {html.unescape(entry[2])} ({entry[3]})" if opened.ok else opened.message)


HOME = re.compile(r"(?i)(?:the )?(?:([\w.]+?)(?:'s)? )?(?:home ?page|home screen|main page|logo)(?: button| icon)?")


def _where(center, hwnd):
    import win32gui
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    x = (center[0] - left) / max(1, right - left)
    y = (center[1] - top) / max(1, bottom - top)
    v, h = ["top", "middle", "bottom"][min(2, int(y * 3))], ["left", "centre", "right"][min(2, int(x * 3))]
    return f"{v} {h}"
