"""The planner layer: a see-think-act loop for what no phrase matched. Off until a brain is set in .env."""
import html
import logging
import time

from .. import winio
from ..grounding import abandonable
from ..results import Result
from ..router import act, parse_keys
from . import guard, page
from .brains import from_env
from .loop import Agent

log = logging.getLogger("agent")


class Unreachable(RuntimeError):
    """The brain didn't answer."""


class Desk:
    """The real computer, through the executor's own actions."""

    def __init__(self, executor):
        self.x, self.rect, self.esc = executor, (0, 0, 1, 1), None
        self.shot_rect = None           # what the last picture showed

    def check(self):
        self.x.check()

    def sleep(self, seconds):
        winio.wait_for(lambda: False, seconds, self.x.halted)
        self.x.check()

    def cursor(self):
        import win32api
        return win32api.GetCursorPos()

    def _window(self):
        import win32gui
        hwnd = self.x.window()
        if hwnd:
            self.rect = win32gui.GetWindowRect(hwnd)
            if guard.PASSWORD_APPS.search(f"{winio.process_name(hwnd)} {winio.title(hwnd)}"):
                raise RuntimeError("a password manager is in front, and I don't read those")
        return hwnd

    def page(self):
        from ..bridge import elements
        hwnd = self._window()
        if not hwnd:
            return page.Page()
        app = winio.process_name(hwnd)
        found = elements(hwnd)
        ocr = []
        if sum(e.role != "text" and bool(e.name) for e in found) < page.ENOUGH and self.x.bridge:
            try:
                image, rect = winio.window_image(hwnd)          # read locally, and redacted by page.build
                ocr = self.x.bridge.read_text(image, rect[:2])
            except Exception as e:
                log.warning("couldn't read the screen text: %s", e)
        try:
            selection = winio.selected_text() or ""
        except Exception:
            selection = ""
        return page.build(found, app, winio.title(hwnd), winio.address_bar(hwnd) if app in winio.BROWSERS else "",
                          winio.focused_name() or "", selection, ocr)

    def picture(self):
        hwnd = self._window()
        if not hwnd or not self.x.bridge:
            raise RuntimeError("there is no window to look at")
        image, rect = self.x.bridge.safe_image(hwnd)            # passwords, keys and codes painted over
        self.shot_rect = (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
        return winio.data_url(image), page.fingerprint(image)

    def scale(self, x, y):
        """0..1000 of the window to screen pixels, never outside it."""
        left, top, right, bottom = self.shot_rect or self.rect
        fx, fy = (max(0, min(1000, float(v))) / 1000 for v in (x, y))
        return int(left + fx * (right - left - 1)), int(top + fy * (bottom - top - 1))

    def name_at(self, point):
        return (winio.name_at(point) or "")[:60]

    def click(self, point, button, count):
        hwnd = self.x.window()
        if not hwnd or not winio.uncover(hwnd, point):
            return False, "Something is covering that spot, so nothing was clicked"
        winio.click(*point, button=button, count=count)
        return True, "Clicked"

    def secret_focus(self):
        return winio.focused_is_password()

    def type(self, text):
        result = self.x.do_type_text(text[:4000])
        return result.ok, result.message

    def press(self, keys):
        combo = parse_keys(keys.replace("+", " "))
        if not combo or not self.x.window():
            return False, f"I can't press {keys!r}"
        if "esc" in combo and self.esc:
            self.esc.own = time.monotonic()
        winio.key_hint(combo)
        winio.press(combo)
        return True, f"Pressed {combo}"

    def scroll(self, direction):
        result = self.x.do_scroll(direction if direction in ("up", "down", "top", "bottom") else "down")
        return result.ok, result.message

    def open(self, target):
        result = self.x.do_open(target.strip())
        return result.ok, result.message

    def settle(self, before, seconds):
        """Wait until the page has changed and holds still, or the time is up."""
        start, last, now = time.monotonic(), None, before
        while time.monotonic() - start < seconds:
            self.sleep(0.3)
            now = self.page()
            if now.signature() == last and (now.signature() != before.signature() or time.monotonic() - start > 1.5):
                break
            last = now.signature()
        return now

    def ask(self, brain, messages, tools, max_tokens):
        for attempt in (1, 2):
            try:
                return abandonable(lambda: brain.complete(messages, tools, max_tokens), self.x.check)
            except (OSError, RuntimeError) as e:
                if attempt == 2 or not any(code in str(e) for code in ("429", "HTTP 5", "timed out", "Connection")):
                    raise Unreachable(str(e)[:160]) from e
                self.sleep(2)


class Planner:
    """Executor mixin: runs the loop, and asks through the notch before anything hard to undo."""
    brains = None           # read from .env on first use
    agent = None

    def has_brain(self):
        if self.brains is None:
            self.brains = from_env()
        return bool(self.brains)

    def do_agent(self, goal):
        desk = Desk(self)
        hosts = {u.split("//")[-1].split("/")[0].removeprefix("www.") for u in self.settings.get("sites", {}).values()}
        self.agent = Agent(self.brains, desk, hosts, self.ui_status)
        return self._drive(desk, lambda: self.agent.run(goal))

    def do_agent_resume(self, confirmed=False):
        if not confirmed or not self.agent or not self.agent.pending:
            return Result(False, "There is nothing waiting for your yes")
        return self._drive(self.agent.desk, self.agent.resume)

    def _drive(self, desk, step):
        was, self.planning = self.planning, True
        try:
            with guard.EscWatch(lambda: self.submit("stop", "panic")) as desk.esc:
                kind, message = step()
        except Unreachable as e:
            log.warning("the brain didn't answer: %s", e)
            if self.agent.turns == 1 and self.planner and self.planner.chain.items:
                return None             # nothing has run yet: the one-shot planner takes it
            return Result(False, f"The planner didn't answer: {e}"[:160])
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as e:
            log.warning("planner loop failed: %s", e)
            return Result(False, f"The planner failed: {e}"[:160])
        finally:
            self.planning = was
        if kind == "review":
            yes = act("agent_resume", "Doing it", confirmed=True)
            return Result(False, f"{message}. Choose 1 to do it", [("Do it", yes)],
                          panel=("Check before saying yes", [html.escape(line) for line in self.agent.details]))
        panel = ("Answer", [html.escape(message)]) if len(message) > 90 else None
        return Result(kind == "done", message[:200], panel=panel)
