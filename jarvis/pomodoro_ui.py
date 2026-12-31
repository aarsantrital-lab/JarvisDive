"""The pixel pomodoro: a small always-on-top widget with a tomato that blinks while you focus. Never takes focus."""
import random
import time

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter

from . import pixel
from .notch import Overlay

CHEERS = ["YOU GOT THIS!", "ONE THING AT A TIME", "PHONE DOWN :)", "DEEP FOCUS", "KEEP GOING!"]
RESTS = ["STRETCH A BIT", "DRINK WATER", "LOOK FAR AWAY", "BREATHE", "WALK AROUND"]


class PomodoroWidget(Overlay):
    command = Signal(str)       # pause | resume | skip | stop | hide
    W, H = 252, 330

    def __init__(self, pomodoro):
        super().__init__(False)
        self.p, self.buttons, self.hover, self.drag_from = pomodoro, {}, "", None
        self.blink_until, self.next_blink, self.message = 0.0, time.monotonic() + 3, (0, "")
        self.setMouseTracking(True)
        self.resize(self.W, self.H)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.W - 24, screen.bottom() - self.H - 24)
        self.timer = QTimer(self, interval=100, timeout=self.animate)

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()

    def animate(self):
        now = time.monotonic()
        if now > self.next_blink:
            self.blink_until, self.next_blink = now + 0.15, now + random.uniform(2.5, 6)
        self.update()

    def _line(self):
        phase = self.p.phase
        stamp, text = self.message
        bucket = (int(time.time() // 30), phase)
        if stamp != bucket:
            text = random.choice(CHEERS if phase == "focus" else RESTS if "break" in phase else ["READY WHEN YOU ARE"])
            if not self.p.running and phase != "idle":
                text = "PAUSED"
            self.message = (bucket, text)
        return "PAUSED" if not self.p.running and phase != "idle" else text

    def paintEvent(self, _):
        p = QPainter(self)
        pixel.crisp(p)
        resting = "break" in self.p.phase
        pixel.box(p, QRect(0, 0, self.W - 4, self.H - 4), pixel.CREAM, u=4)
        band = pixel.MINT if resting else pixel.TOMATO
        p.fillRect(8, 8, self.W - 20, 28, band)
        title = {"idle": "POMODORO", "focus": "FOCUS", "break": "BREAK", "long break": "LONG BREAK"}[self.p.phase]
        pixel.text(p, 18, 15, title, 2, pixel.CREAM)
        close = QRect(self.W - 40, 10, 24, 24)
        pixel.button(p, close, icon="close", fill=pixel.CREAM, hover=self.hover == "hide")

        now = time.monotonic()
        bob = 3 if self.p.running and int(now * 2) % 2 else 0
        if resting:
            pixel.sprite(p, 76, 44 + bob, pixel.CUP_STEAM if int(now * 2) % 2 else pixel.CUP, 6)
        else:
            blink = now < self.blink_until or not self.p.running and self.p.phase != "idle"
            pixel.sprite(p, 76, 44 + bob, pixel.TOMATO_BLINK if blink else pixel.TOMATO_OPEN, 6)

        left = self.p.left()
        clock = f"{left // 60:02d}:{left % 60:02d}"
        pixel.text(p, self.W // 2 - 2, 148, clock, 7 if len(clock) <= 5 else 5, pixel.INK, "center")

        done = 1 - left / max(1, self.p.total) if self.p.phase != "idle" else 0
        for i in range(20):
            p.fillRect(24 + i * 10, 208, 8, 12, band if i < done * 20 else pixel.PAPER)
        for i in range(4):                                  # sessions towards the long break
            filled = i < self.p.done % 4 or (self.p.done and self.p.done % 4 == 0 and self.p.phase == "long break")
            pixel.sprite(p, self.W // 2 - 46 + i * 24, 228, [".g.", "rrr", "rrr"], 4, None if filled else pixel.MUTED.lighter(150))
        pixel.text(p, self.W // 2 - 2, 250, self._line(), 1, pixel.MUTED, "center")

        self.buttons = {"hide": close}
        play = "pause" if self.p.running else "resume" if self.p.phase != "idle" else "start"
        for i, (name, icon) in enumerate(((play, "pause" if self.p.running else "play"), ("skip", "skip"), ("stop", "stop"))):
            rect = QRect(24 + i * 70, 272, 62, 38)
            self.buttons[name] = rect
            fill = pixel.GOLD if i == 0 else pixel.PAPER
            pixel.button(p, rect, icon=icon, fill=fill, hover=self.hover == name, scale=3)

    def _at(self, pos):
        return next((name for name, rect in self.buttons.items() if rect.contains(pos)), "")

    def mousePressEvent(self, event):
        name = self._at(event.position().toPoint())
        if name:
            self.command.emit(name)
        else:
            self.drag_from = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.drag_from is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_from)
        else:
            hover = self._at(event.position().toPoint())
            if hover != self.hover:
                self.hover = hover
                self.setCursor(Qt.PointingHandCursor if hover else Qt.ArrowCursor)
                self.update()

    def mouseReleaseEvent(self, _):
        self.drag_from = None
        self.update()
