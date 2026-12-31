"""Drawing in MS Paint with real brush strokes. Common shapes are computed; anything else is sketched by the model."""
import json
import math
import re

from .. import winio
from ..grounding import parse_json
from ..results import Result
from ..router import act


def ellipse(cx, cy, rx, ry, start=0, end=360, steps=48):
    return [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))
            for a in (start + (end - start) * i / steps for i in range(steps + 1))]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


def star(cx, cy, r):
    points = [(cx + (r if i % 2 == 0 else r * 0.42) * math.cos(math.radians(-90 + i * 36)),
               cy + (r if i % 2 == 0 else r * 0.42) * math.sin(math.radians(-90 + i * 36))) for i in range(10)]
    return points + points[:1]


def heart():
    out = []
    for i in range(61):
        t = 2 * math.pi * i / 60
        out.append((500 + 25 * 16 * math.sin(t) ** 3, 470 - 25 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))))
    return out


# strokes on a 1000 x 1000 board
SHAPES = {
    "circle": [ellipse(500, 500, 350, 350)],
    "square": [box(200, 200, 800, 800)],
    "rectangle": [box(100, 300, 900, 700)],
    "triangle": [[(500, 150), (850, 800), (150, 800), (500, 150)]],
    "star": [star(500, 500, 400)],
    "heart": [heart()],
    "line": [[(150, 500), (850, 500)]],
    "arrow": [[(150, 500), (850, 500)], [(680, 350), (850, 500), (680, 650)]],
    "smiley": [ellipse(500, 500, 380, 380), ellipse(370, 390, 45, 60), ellipse(630, 390, 45, 60), ellipse(500, 520, 210, 180, 20, 160, 30)],
    "house": [box(220, 450, 780, 880), [(180, 450), (500, 150), (820, 450), (180, 450)], box(430, 640, 570, 880),
              box(280, 540, 390, 650), box(610, 540, 720, 650), [(335, 540), (335, 650)], [(665, 540), (665, 650)]],
    "tree": [[(450, 900), (460, 640)], [(550, 900), (540, 640)], [(450, 900), (550, 900)], ellipse(500, 420, 260, 250), ellipse(390, 360, 30, 30), ellipse(600, 470, 30, 30)],
    "sun": [ellipse(500, 500, 190, 190)] + [[(500 + 240 * math.cos(math.radians(a)), 500 + 240 * math.sin(math.radians(a))),
                                             (500 + 380 * math.cos(math.radians(a)), 500 + 380 * math.sin(math.radians(a)))] for a in range(0, 360, 45)],
    "flower": [ellipse(500, 380, 75, 75)] + [ellipse(500 + 150 * math.cos(math.radians(a)), 380 + 150 * math.sin(math.radians(a)), 80, 80) for a in range(0, 360, 60)]
              + [[(500, 610), (505, 930)], ellipse(590, 780, 90, 40)],
    "tomato": [ellipse(500, 560, 330, 300), [(500, 260), (505, 150)], [(500, 270), (380, 210), (430, 300), (330, 330), (500, 320),
                                                                     (670, 330), (570, 300), (620, 210), (500, 270)]],
}
SHAPES.update({
    "cat": [ellipse(500, 420, 210, 180), [(330, 315), (300, 130), (440, 255)], [(670, 315), (700, 130), (560, 255)],
            ellipse(420, 390, 28, 40), ellipse(580, 390, 28, 40), [(475, 470), (525, 470), (500, 500), (475, 470)],
            [(500, 500), (460, 535), (430, 520)], [(500, 500), (540, 535), (570, 520)], [(380, 470), (180, 440)], [(380, 500), (190, 520)],
            [(620, 470), (820, 440)], [(620, 500), (810, 520)], ellipse(500, 750, 200, 165), ellipse(410, 900, 60, 30), ellipse(590, 900, 60, 30),
            [(690, 800), (820, 780), (860, 660), (810, 600), (790, 630), (820, 670), (790, 740), (690, 750)]],
    "dog": [ellipse(500, 400, 200, 190), ellipse(285, 390, 80, 170), ellipse(715, 390, 80, 170), ellipse(430, 360, 25, 32), ellipse(570, 360, 25, 32),
            ellipse(500, 460, 55, 38), [(500, 498), (500, 540), (450, 555)], [(500, 540), (550, 555)], ellipse(500, 740, 190, 160),
            ellipse(420, 890, 55, 30), ellipse(580, 890, 55, 30), [(680, 700), (820, 600)]],
    "car": [[(120, 650), (130, 520), (260, 500), (360, 350), (650, 350), (760, 500), (880, 530), (890, 650), (120, 650)],
            [(375, 380), (300, 500), (490, 500), (490, 380), (375, 380)], [(530, 380), (530, 500), (710, 500), (630, 380), (530, 380)],
            ellipse(280, 660, 85, 85), ellipse(280, 660, 30, 30), ellipse(730, 660, 85, 85), ellipse(730, 660, 30, 30)],
    "fish": [ellipse(460, 500, 280, 160), [(730, 500), (900, 360), (900, 640), (730, 500)], ellipse(300, 460, 30, 30),
             [(200, 540), (290, 560)], [(430, 345), (520, 250), (580, 355)]],
    "rocket": [[(500, 80), (620, 260), (620, 700), (380, 700), (380, 260), (500, 80)], ellipse(500, 370, 75, 75),
               [(380, 520), (250, 720), (380, 700)], [(620, 520), (750, 720), (620, 700)], [(420, 700), (460, 860), (500, 760), (540, 900), (580, 700)]],
})
ALIASES = {"kitten": "cat", "kitty": "cat", "puppy": "dog", "doggy": "dog", "smiley face": "smiley", "smile": "smiley", "happy face": "smiley", "face": "smiley", "love": "heart", "box": "square",
           "oval": "circle", "home": "house", "pomodoro": "tomato"}


def validate_strokes(reply):
    """Model output -> strokes inside the board, bounded in size. Raises ValueError."""
    strokes = reply.get("strokes")
    if not isinstance(strokes, list) or not 0 < len(strokes) <= 60:
        raise ValueError("no usable strokes")
    out, total = [], 0
    for stroke in strokes:
        points = [(max(0, min(1000, float(x))), max(0, min(1000, float(y)))) for x, y in stroke]
        total += len(points)
        if len(points) >= 2:
            out.append(points)
    if not out or total > 1500:
        raise ValueError("the drawing is empty or too large")
    return out


class Draw:
    def _canvas(self):
        """(paint window, drawable rect), opening Paint if needed."""
        def paint():
            return next((w for w in winio.windows() if winio.process_name(w) == "mspaint.exe"), None)
        hwnd = paint()
        if not hwnd:
            opened = self.do_open("paint")
            if opened.options:
                opened = self.do_launch("Paint")
            hwnd = self.wait(paint, 8)
        if not hwnd or not winio.focus(hwnd):
            return None, None
        self.target = hwnd
        winio.wait_for(lambda: False, 0.4, self.halted)
        view = winio.child_rect(hwnd, "MSPaintView")
        if not view:                        # a different Paint: keep well inside the window
            import win32gui
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            view = (left + 20, top + 200, right - 20, bottom - 60)
        self._tool(hwnd, "Brushes")         # the Select or Text tool may still be active
        left, top, right, bottom = view
        # the default sheet sits at the top left of the view
        return hwnd, (left + 30, top + 30, min(right - 20, left + 30 + 760), min(bottom - 20, top + 30 + 520))

    def _tool(self, hwnd, name):
        from ..bridge import elements
        found = [e for e in elements(hwnd) if e.name == name and e.role in ("splitbutton", "button")]
        tool = min(found, key=lambda e: e.rect[1], default=None)       # the upper half selects; the lower half opens a menu
        if tool:
            winio.click(*tool.center)
            winio.wait_for(lambda: False, 0.2, self.halted)
        return bool(tool)

    def _ink(self, rect):
        """How much of the drawing area isn't white."""
        import mss
        left, top, right, bottom = rect
        side = min(right - left, bottom - top)
        with winio.hidden_pointer(), mss.mss() as s:
            shot = s.grab({"left": left, "top": top, "width": side, "height": side})
        from PIL import Image
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX").convert("L")
        return sum(image.histogram()[:200])

    def _free_spot(self, hwnd, rect):
        """Don't scribble over what's there: use the blank square to the right if there is one."""
        left, top, right, bottom = rect
        side = min(right - left, bottom - top)
        view = winio.child_rect(hwnd, "MSPaintView")
        limit = view[2] if view else right
        spots = [(x, top, x + side, top + side) for x in (left, left + 560) if x + side <= limit]
        return min(spots or [rect], key=self._ink)

    def _stroke(self, hwnd, rect, strokes):
        left, top, right, bottom = rect
        side = min(right - left, bottom - top)
        for stroke in strokes:
            self.check()
            if winio.foreground() != hwnd:
                return False
            winio.drag([(int(left + x * side / 1000), int(top + y * side / 1000)) for x, y in stroke], step=0.002)
        return True

    def do_draw(self, what=None, shape=None, clear=False):
        name = (what or shape or "").lower().strip(" .")
        name = ALIASES.get(name, name)
        strokes = SHAPES.get(name)
        if strokes is None:
            if not self.planner or not self.planner.chain.items:
                return Result(False, f"I can draw {', '.join(SHAPES)}. Anything else needs a planner key")
            self.ui_status(f"Sketching {name}", "Planning the strokes")
            reply = self.llm('You are a line artist. Reply with only JSON {"strokes":[[[x,y],[x,y],...],...]}: a clear, recognisable line '
                             "drawing of the subject on a 1000x1000 board, y downwards, 5 to 40 strokes, smooth curves as many points, "
                             "parts correctly placed and proportioned.", name)
            try:
                strokes = validate_strokes(parse_json(reply))
            except (ValueError, TypeError, KeyError):
                return Result(False, f"I couldn't work out how to draw {name}")
        self.check()
        hwnd, rect = self._canvas()
        if not hwnd:
            return Result(False, "Paint didn't come up")
        if clear:
            self.do_clear_canvas()
            self._tool(hwnd, "Brushes")
        rect = self._free_spot(hwnd, rect)
        before = self._ink(rect)
        if before > 400:
            return Result(False, "The canvas is full. Choose 1 to clear it and draw",
                          [(f"Clear and draw {name}", act("draw", f"Drawing {name}", what=name, clear=True))])
        if not self._stroke(hwnd, rect, strokes):
            return Result(False, "Paint lost focus, so I stopped drawing")
        winio.move(rect[2] + 40, rect[3])            # keep the pointer out of the measurement
        changed = self.wait(lambda: self._ink(rect) > before + 80, 2)
        return Result(bool(changed), f"Drew {name}" if changed else "Nothing appeared on the canvas")

    def do_clear_canvas(self):
        hwnd, rect = self._canvas()
        if not hwnd:
            return Result(False, "Paint didn't come up")
        winio.press("ctrl+a")
        winio.press("delete")
        winio.press("esc")
        self._tool(hwnd, "Pencil")
        return Result(True, "Canvas cleared. 'Undo that' brings it back")

    def do_draw_text(self, text):
        from ..bridge import elements
        hwnd, rect = self._canvas()
        if not hwnd:
            return Result(False, "Paint didn't come up")
        tool = next((e for e in elements(hwnd) if e.name == "Text" and e.role == "button"), None)
        if not tool:
            return Result(False, "I can't find Paint's text tool")
        winio.click(*tool.center)
        winio.wait_for(lambda: False, 0.3, self.halted)
        left, top, right, bottom = rect
        winio.drag([(left + 20, top + 40), (min(right, left + 620), top + 200)])
        winio.wait_for(lambda: False, 0.4, self.halted)
        size = next((e for e in elements(hwnd) if e.role in ("combobox", "edit") and "size" in e.name.lower()), None)
        if size:                                     # the default 11 pt is too small to read on a drawing
            winio.click(*size.center)
            winio.press("ctrl+a")
            winio.type_text("36", self.halted)
            winio.press("enter")
            winio.wait_for(lambda: False, 0.3, self.halted)
        if not winio.type_text(text, self.halted):
            self.check()
        winio.wait_for(lambda: False, 0.2, self.halted)
        winio.click(left + 60, min(bottom - 10, top + 420))        # click outside to set the text
        pencil = next((e for e in elements(hwnd) if e.name == "Pencil"), None)
        if pencil:
            winio.click(*pencil.center)
        return Result(True, f"Wrote {text[:40]} in Paint")
