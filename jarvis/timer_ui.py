"""Floating cards for running timers, the stopwatch and whatever is ringing. Top right, only while there is something to show."""
import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen

from . import config, theme
from .features import clock
from .notch import Overlay, font

W, H, GAP = 300, 92, 8


class TimerCards(Overlay):
    def __init__(self, executor):
        super().__init__(False)
        self.executor, self.cards, self.buttons, self.totals = executor, [], [], {}
        self.timer = QTimer(self, timeout=self.refresh)
        self.timer.start(250)

    def collect(self):
        """[(kind, id, title, big text, fraction or None, [(button, command)])]"""
        now, out = time.time(), []
        if r := self.executor.ringing:
            out.append(("ring", r.get("made"), r["text"], "Time's up", 1.0, [("Stop", "stop"), ("Snooze 5 min", "snooze")]))
        for r in clock.countdowns()[:4]:
            made, left, paused = r.get("made"), max(0, clock.remaining(r, now)), "left" in r
            total = self.totals[made] = max(self.totals.get(made, 0), left, 0 if paused else r["at"] - made, 1)
            out.append(("timer", made, r["text"] + (" (paused)" if paused else ""), clock.span(left), left / total,
                        [("Resume" if paused else "Pause", "pause"), ("+1 min", "more"), ("Cancel", "cancel")]))
        watch = config.read_json("stopwatch.json", {"since": 0, "total": 0})
        since = watch["since"]
        if since or watch["total"]:
            spent = watch["total"] + (now - since if since else 0)
            out.append(("watch", 0, "Stopwatch" if since else "Stopwatch (stopped)", clock.span(int(spent)), None,
                        [("Stop", "stop") if since else ("Start", "start"), ("Reset", "reset")]))
        return out

    def refresh(self):
        cards = self.collect()
        if not cards:
            self.cards = []
            return self.hide()
        if cards != self.cards:
            self.cards = cards
            area = QGuiApplication.primaryScreen().availableGeometry()
            height = len(cards) * (H + GAP)
            self.setGeometry(area.right() - W - 12, area.top() + 56, W, height)
            self.update()
        if not self.isVisible():
            self.show()

    def press(self, kind, made, command):
        if kind == "ring":
            self.executor.do_ring(command)
        elif kind == "watch":
            self.executor.do_stopwatch(command)
        else:
            with clock.LOCK:
                items = clock.read()
                for r in [r for r in items if r.get("made") == made]:
                    if command == "cancel":
                        items.remove(r)
                    elif command == "more":
                        r["left" if "left" in r else "at"] += 60
                    elif "left" in r:
                        r["at"] = time.time() + r.pop("left")
                    else:
                        r["left"], r["at"] = clock.remaining(r), clock.PAUSED
                clock.write(items)
        self.refresh()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        colours, self.buttons = theme.current(), []
        for i, (kind, made, title, big, fraction, buttons) in enumerate(self.cards):
            box = QRectF(1, i * (H + GAP) + 1, W - 2, H - 2)
            shape = QPainterPath()
            shape.addRoundedRect(box, 18, 18)
            p.fillPath(shape, theme.alpha(colours.surface, 244))
            p.setPen(QPen(colours.accent if kind == "ring" else colours.leaf, 1.4))
            p.drawPath(shape)
            p.setPen(colours.text)
            p.setFont(font(12))
            p.drawText(QRectF(box.x() + 16, box.y() + 8, box.width() - 32, 16), Qt.AlignLeft, p.fontMetrics().elidedText(title, Qt.ElideRight, W - 40))
            p.setFont(font(28, True))
            p.drawText(QRectF(box.x() + 16, box.y() + 24, box.width() - 32, 34), Qt.AlignLeft | Qt.AlignVCenter, big)
            if fraction is not None:
                track = QRectF(box.x() + 16, box.y() + 60, box.width() - 32, 4)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(128, 128, 128, 60))
                p.drawRoundedRect(track, 2, 2)
                p.setBrush(colours.accent)
                p.drawRoundedRect(QRectF(track.x(), track.y(), track.width() * min(1.0, fraction), 4), 2, 2)
            x = box.x() + 12
            p.setFont(font(12, True))
            for label, command in buttons:
                pill = QRectF(x, box.y() + 68, p.fontMetrics().horizontalAdvance(label) + 20, 18)
                p.setPen(Qt.NoPen)
                p.setBrush(theme.alpha(colours.leaf, 60))
                p.drawRoundedRect(pill, 9, 9)
                p.setPen(colours.text)
                p.drawText(pill, Qt.AlignCenter, label)
                self.buttons.append((pill, kind, made, command))
                x = pill.right() + 6

    def mousePressEvent(self, event):
        for rect, kind, made, command in self.buttons:
            if rect.contains(event.position()):
                return self.press(kind, made, command)
