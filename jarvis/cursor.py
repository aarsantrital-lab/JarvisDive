"""JARVIS's own pointer. It stays on screen, arcs to whatever it is about to touch leaving a fading trail, presses with
rings, and shows chevrons when scrolling and a keycap for shortcuts.

The window is see-through to the mouse and is only as large as the current movement. Every animation is over before the
caller carries on, so "did the screen change?" checks compare two identical, motionless pointers. It is taken off the
screen for the instant of any screenshot that is analysed or saved."""
import ctypes
import math
import time

import win32api
import win32con
import win32gui
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import theme

TITLE = "JARVIS pointer"
ARROW = """
X.........
XX........
XoX.......
XooX......
XoooX.....
XooooX....
XoooooX...
XooooooX..
XoooooooX.
XooooXXXXX
XooXoX....
XoX.XoX...
XX..XoX...
X....XoX..
.....XX...
""".split()
REST = 80                   # half the size of the window while the pointer is still
SPEEDS = {"relaxed": (0.44, 0.22), "normal": (0.27, 0.17), "snappy": (0.14, 0.09)}
TURBO = (0.08, 0.05)        # while playing a game
TRAIL = 0.20                # how long the tail takes to disappear
SCROLL = 0.30
LABEL = 0.30


def ease(t):
    return 1 - (1 - t) ** 3


def path(start, end, t):
    """A gentle arc from start to end; t in 0..1."""
    e = ease(t)
    dx, dy = end[0] - start[0], end[1] - start[1]
    bend = math.sin(math.pi * e) * 0.12
    return start[0] + dx * e - dy * bend, start[1] + dy * e + dx * bend


def draw_pointer(p, tip, style, colours, scale=1.0, now=0.0):
    """One pointer, hot spot at tip. Also used by the settings preview."""
    x, y = tip.x(), tip.y()
    light = QColor("#FFF9F0")
    dark = QColor("#1B1020")
    p.save()
    p.setRenderHint(QPainter.Antialiasing, style != "pixel")
    if style == "pixel":
        cell = 3 * scale
        p.setPen(Qt.NoPen)
        for row, line in enumerate(ARROW):          # a light edge so the dark outline shows on dark pages too
            for col, mark in enumerate(line):
                if mark != ".":
                    p.fillRect(QRectF(x + col * cell - 2, y + row * cell - 2, cell + 4, cell + 4), light)
        for row, line in enumerate(ARROW):
            for col, mark in enumerate(line):
                if mark != ".":
                    colour = dark if mark == "X" else light if col < 2 else colours.leaf if row < 9 else colours.ink
                    p.fillRect(QRectF(x + col * cell, y + row * cell, cell + 0.5, cell + 0.5), colour)
    elif style == "arrow":
        s = 34 * scale
        shape = QPainterPath(QPointF(x, y))
        shape.cubicTo(x + s * 0.02, y - s * 0.02, x + s * 0.92, y + s * 0.36, x + s * 0.90, y + s * 0.50)
        shape.cubicTo(x + s * 0.88, y + s * 0.60, x + s * 0.62, y + s * 0.56, x + s * 0.55, y + s * 0.66)
        shape.cubicTo(x + s * 0.48, y + s * 0.76, x + s * 0.48, y + s * 0.98, x + s * 0.36, y + s * 0.96)
        shape.cubicTo(x + s * 0.24, y + s * 0.94, x, y, x, y)
        fill = QLinearGradient(x, y, x + s, y + s)
        fill.setColorAt(0, colours.leaf)
        fill.setColorAt(1, colours.shadow)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 55))
        p.drawPath(shape.translated(2, 3))
        p.setPen(QPen(light, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(fill)
        p.drawPath(shape)
    elif style == "comet":
        glow = QRadialGradient(tip, 18 * scale)
        glow.setColorAt(0, theme.alpha(colours.tip, 235))
        glow.setColorAt(0.45, theme.alpha(colours.leaf, 150))
        glow.setColorAt(1, theme.alpha(colours.leaf, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(tip, 18 * scale, 18 * scale)
        p.setBrush(light)
        p.drawEllipse(tip, 4.5 * scale, 4.5 * scale)
    elif style == "ring":
        for width, colour in ((5, dark), (2.6, colours.leaf)):
            p.setPen(QPen(colour, width * scale, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(tip, 13 * scale, 13 * scale)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                p.drawLine(QPointF(x + dx * 9 * scale, y + dy * 9 * scale), QPointF(x + dx * 18 * scale, y + dy * 18 * scale))
        p.setPen(Qt.NoPen)
        p.setBrush(light)
        p.drawEllipse(tip, 2.5 * scale, 2.5 * scale)
    elif style == "candy":                          # a candy cane whose end points at the target
        cane = QPainterPath(QPointF(x, y))
        cane.lineTo(x + 20 * scale, y + 30 * scale)
        cane.cubicTo(x + 29 * scale, y + 44 * scale, x + 46 * scale, y + 34 * scale, x + 38 * scale, y + 22 * scale)
        for width, colour in ((12, dark), (9, light)):
            p.setPen(QPen(colour, width * scale, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(cane)
        stripes = QPen(QColor("#E5484D"), 9 * scale, Qt.CustomDashLine, Qt.FlatCap)
        stripes.setDashPattern([0.55, 0.75])
        p.setPen(stripes)
        p.drawPath(cane)
    p.restore()


class Cursor(QWidget):
    go = Signal(int, int, str)
    wheel = Signal(int, int, str)
    keys = Signal(str)
    refresh = Signal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus)
        self.setWindowTitle(TITLE)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        screen = win32api.GetSystemMetrics(0), win32api.GetSystemMetrics(1)
        self.start = self.end = (screen[0] // 2 + 150, 66)       # it waits just under the notch
        self.origin = (0, 0)
        self.began, self.trail, self.kind, self.effect, self.text = 0.0, [], "left", "", ""
        self.turbo = 0              # games set this
        self.concealed = 0
        self.timer = QTimer(self, interval=12)
        self.timer.timeout.connect(self._tick)
        self.go.connect(self._go)
        self.wheel.connect(self._wheel)
        self.keys.connect(self._keys)
        self.refresh.connect(self.apply_look)
        theme.listeners.append(self.refresh.emit)

    def durations(self):
        look = theme.look()
        if self.turbo:
            return TURBO
        return SPEEDS[look["speed"]] if look["motion"] else (0.01, 0.04)

    # ---- called from the actions thread
    def point(self, x, y, kind="left"):
        x, y = int(x), int(y)
        if theme.look()["cursor"] == "off" or (self.end == (x, y) and self.kind == kind and time.monotonic() - self.began < 2):
            return
        glide, press = self.durations()
        self.go.emit(x, y, kind)
        time.sleep(glide + max(press * (2 if kind == "double" else 1), TRAIL if theme.look()["trail"] else 0) + 0.03)

    def chevrons(self, x, y, direction):
        if theme.look()["cursor"] == "off" or self.turbo:
            return
        self.wheel.emit(int(x), int(y), direction)
        time.sleep(self.durations()[0] + SCROLL + 0.04)

    def keycap(self, text):
        if theme.look()["cursor"] == "off" or self.turbo:
            return
        self.keys.emit(text)
        time.sleep(LABEL + 0.04)

    def conceal(self):
        """Take the pointer off the screen for a screenshot. Pair with reveal()."""
        self.concealed += 1
        if self.concealed == 1 and self.isVisible():
            self._place(-32000, -32000)     # hiding it outright would stop Qt repainting it
            ctypes.windll.dwmapi.DwmFlush()

    def reveal(self):
        self.concealed = max(0, self.concealed - 1)
        if not self.concealed and self.isVisible():
            self._place(*self.origin)

    def _place(self, x, y):
        win32gui.SetWindowPos(int(self.winId()), win32con.HWND_TOPMOST, x, y, 0, 0, win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)

    # ---- interface thread
    def apply_look(self):
        look = theme.look()
        if look["cursor"] == "off" or not look["keep_cursor"]:
            self.timer.stop()
            self.hide()
        else:
            self._rest()

    def _fit(self, points, margin=REST):
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        left, top = int(min(xs)) - margin, int(min(ys)) - margin
        width, height = int(max(xs)) - left + margin, int(max(ys)) - top + margin
        self.origin = (left, top)
        if self.concealed:
            left, top = -32000, -32000
        win32gui.SetWindowPos(int(self.winId()), win32con.HWND_TOPMOST, left, top, width, height, win32con.SWP_NOACTIVATE)

    def _rest(self):
        self.effect, self.trail = "", []
        self._fit([self.end])
        if not self.isVisible():
            self.show()
            self._fit([self.end])
        self.setWindowOpacity(1.0)
        self.repaint()

    def _animate(self, x, y):
        self.start = self.end
        self.end, self.began, self.trail = (x, y), time.monotonic(), []
        self.setWindowOpacity(1.0)
        self._fit([path(self.start, self.end, i / 12) for i in range(13)])
        if not self.isVisible():
            self.show()
        self.timer.start()
        self.repaint()

    def _go(self, x, y, kind):
        self.kind, self.effect = kind, "press"
        self._animate(x, y)

    def _wheel(self, x, y, direction):
        self.kind, self.effect, self.text = "left", "scroll", direction
        self._animate(x, y)

    def _keys(self, text):
        self.effect, self.text, self.began, self.start = "keys", text, time.monotonic(), self.end
        self._fit([self.end], 190)
        self.show()
        self.timer.start()
        self.repaint()

    def _tick(self):
        age = time.monotonic() - self.began
        glide, press = self.durations()
        if self.effect == "keys":
            if age >= LABEL:
                self.timer.stop()
                self._rest()
            return
        if age < glide:
            here = path(self.start, self.end, age / glide)
            self.trail.append((*here, time.monotonic()))
        total = glide + (SCROLL if self.effect == "scroll" else max(press * (2 if self.kind == "double" else 1), TRAIL))
        if age >= total:
            self.timer.stop()
            self._rest()
            if not theme.look()["keep_cursor"]:
                QTimer.singleShot(1500, self._maybe_hide)
            return
        self.repaint()

    def _maybe_hide(self):
        if not self.timer.isActive():
            self.hide()

    def paintEvent(self, _):
        look, colours = theme.look(), theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ratio = self.devicePixelRatioF()

        def local(point):
            return QPointF((point[0] - self.origin[0]) / ratio, (point[1] - self.origin[1]) / ratio)
        now = time.monotonic()
        age = now - self.began
        glide, press = self.durations()
        moving = self.timer.isActive() and self.effect != "keys" and age < glide
        here = path(self.start, self.end, age / glide) if moving else self.end
        tip = local(here)

        if look["trail"] and self.timer.isActive():                 # a tail that thins and fades behind the pointer
            alive = [t for t in self.trail if now - t[2] < TRAIL]
            for i in range(1, len(alive)):
                left = 1 - (now - alive[i][2]) / TRAIL
                p.setPen(QPen(theme.alpha(colours.leaf, 190 * left), 2 + 9 * left, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(local(alive[i - 1][:2]), local(alive[i][:2]))
            p.setPen(Qt.NoPen)
            for i, (x, y, born) in enumerate(alive[::2]):
                left = 1 - (now - born) / TRAIL
                p.setBrush(theme.alpha(colours.tip if i % 2 else colours.glint, 230 * left))
                size = 2 + 3 * left
                p.drawEllipse(local((x + 9 * math.sin(i * 2.3), y + 9 * math.cos(i * 1.7))), size, size)

        first, second = {"right": (QColor("#38BDF8"), QColor("#F87171")),
                         "double": (QColor("#FBBF24"), colours.leaf)}.get(self.kind, (colours.leaf, QColor("#FBBF24")))
        presses = 2 if self.kind == "double" else 1
        pressing = self.effect == "press" and glide <= age < glide + press * presses and self.timer.isActive()
        if pressing:                            # rings closing in on the target; a double click does it twice
            k = ((age - glide) % press) / press
            for radius, colour in ((36 - 23 * k, first), (24 - 15 * k, second)):
                p.setPen(QPen(colour, 3))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(tip, radius, radius)
        elif self.effect == "press" or (not self.effect and self.began):     # a still ring marking what was touched
            p.setPen(QPen(theme.alpha(first, 140), 2))
            p.setBrush(Qt.NoBrush)
            if not moving:
                p.drawEllipse(tip, 12, 12)
                if self.kind == "double":
                    p.drawEllipse(tip, 17, 17)

        if self.effect == "scroll" and not moving and self.timer.isActive():
            way = -1 if self.text in ("up", "top") else 1
            phase = min(1.0, (age - glide) / SCROLL)
            for i in range(3):
                k = (phase * 1.6 + i / 3) % 1
                cy = tip.y() + way * (-22 + 52 * k)
                cx = tip.x() - 26
                p.setPen(QPen(theme.alpha(colours.leaf, 255 * (1 - abs(k - 0.5) * 1.6)), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(QPointF(cx - 9, cy - way * 6), QPointF(cx, cy + way * 3))
                p.drawLine(QPointF(cx, cy + way * 3), QPointF(cx + 9, cy - way * 6))

        draw_pointer(p, tip, look["cursor"], colours, 0.86 if pressing else 1.0, now)

        if self.effect == "keys" and self.timer.isActive():
            font = QFont("Segoe UI")
            font.setPixelSize(14)
            font.setBold(True)
            p.setFont(font)
            pop = min(1.0, age / 0.08)
            width = QFontMetricsF(font).horizontalAdvance(self.text) + 24
            box = QRectF(tip.x() + 30, tip.y() + 26 + 8 * (1 - pop), width, 28)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 90))
            p.drawRoundedRect(box.translated(0, 3), 8, 8)
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(box, 8, 8)
            p.setPen(QColor("#14151C"))
            p.drawText(box, Qt.AlignCenter, self.text)
