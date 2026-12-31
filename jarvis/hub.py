"""Study hub: today's focus, the week, exams, to-dos, flashcards and a box to ask or command."""
import datetime as dt
import html
import time

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import config, pixel
from .pomodoro import stats

STYLE = """
QDialog { background: #FFF4E6; }
QLabel { color: #3B1F2B; font: 13px 'Segoe UI'; background: transparent; }
QLabel#head { font: bold 13px 'Consolas'; color: #E5484D; }
QPushButton { background: #FFE8D1; color: #3B1F2B; border: 3px solid #3B1F2B; padding: 6px 12px; font: bold 12px 'Consolas'; }
QPushButton:hover { background: #F5B942; }
QPushButton:pressed { background: #E5484D; color: #FFF4E6; }
QLineEdit { background: white; color: #3B1F2B; border: 3px solid #3B1F2B; padding: 8px; font: 13px 'Segoe UI'; }
QCheckBox { color: #3B1F2B; font: 13px 'Segoe UI'; spacing: 8px; }
QCheckBox::indicator { width: 12px; height: 12px; border: 3px solid #3B1F2B; background: white; }
QCheckBox::indicator:checked { background: #4ADE80; }
QWidget#card { background: #FFFFFF; border: 3px solid #3B1F2B; }
QScrollArea { border: 0; background: transparent; }
"""


class Banner(QWidget):
    """Tomato, title, three stat tiles and the week chart, all in pixels."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(236)

    def paintEvent(self, _):
        p = QPainter(self)
        pixel.crisp(p)
        today, week, streak, days = stats()
        pixel.sprite(p, 4, 6, pixel.TOMATO_OPEN, 4)
        pixel.text(p, 82, 16, "STUDY HUB", 4)
        pixel.text(p, 84, 54, dt.date.today().strftime("%A %d %B"), 2, pixel.MUTED)
        width = (self.width() - 24) // 3
        for i, (value, label, color) in enumerate(((today, "MIN TODAY", pixel.TOMATO), (week, "MIN THIS WEEK", pixel.SKY),
                                                   (streak, "DAY STREAK", pixel.MINT))):
            rect = QRect(i * (width + 12), 80, width - 4, 62)
            pixel.box(p, rect, pixel.PAPER)
            pixel.text(p, rect.center().x(), rect.top() + 11, str(value), 4, color, "center")
            pixel.text(p, rect.center().x(), rect.top() + 45, label, 1, pixel.INK, "center")
        top = max([m for _, m in days] + [30])
        slot = self.width() // 7
        for i, (name, minutes) in enumerate(days):
            x = i * slot + slot // 2 - 14
            blocks = round(8 * minutes / top)
            for b in range(8):
                p.fillRect(x, 208 - b * 7, 28, 5, (pixel.LEAF if i < 6 else pixel.TOMATO) if b < blocks else pixel.PAPER)
            pixel.text(p, x + 14, 220, name, 1, pixel.INK, "center")


class Hub(QDialog):
    def __init__(self, pipeline):
        super().__init__(None, Qt.Window)
        self.pipeline = pipeline
        self.setWindowTitle("JARVIS Study Hub")
        self.setStyleSheet(STYLE)
        self.resize(640, 700)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        self.banner = Banner()
        layout.addWidget(self.banner)

        buttons = QHBoxLayout()
        for label, command in (("FOCUS 25/5", "start a 25 5 pomodoro"), ("DEEP 50/10", "start a 50 10 pomodoro"),
                               ("REVIEW CARDS", "review flashcards"), ("QUIZ THIS PAGE", "quiz me on this page"), ("WHAT CAN YOU DO", "what can you do")):
            b = QPushButton(label)
            b.setAutoDefault(False)             # Enter in the text box must not press a button
            b.clicked.connect(lambda _=False, c=command: self.run(c))
            buttons.addWidget(b)
        layout.addLayout(buttons)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.lists = {}
        for i, (key, title) in enumerate((("exams", "EXAMS"), ("todos", "TO-DO"), ("cards", "FLASHCARDS"), ("notes", "LATEST NOTES"))):
            card = QWidget(objectName="card")
            column = QVBoxLayout(card)
            head = QLabel(title, objectName="head")
            column.addWidget(head)
            body = QWidget()
            inner = QVBoxLayout(body)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.setAlignment(Qt.AlignTop)
            scroll = QScrollArea(widgetResizable=True)
            scroll.setWidget(body)
            scroll.viewport().setStyleSheet("background: white")
            body.setStyleSheet("background: white")
            column.addWidget(scroll)
            self.lists[key] = inner
            grid.addWidget(card, i // 2, i % 2)
        layout.addLayout(grid, 1)

        self.ask = QLineEdit(placeholderText="Ask anything or give a command: 'my maths exam is on 5 March', 'what is osmosis'")
        self.ask.returnPressed.connect(lambda: (self.run(self.ask.text()), self.ask.clear()))
        layout.addWidget(self.ask)
        self.timer = QTimer(self, interval=3000, timeout=self.refresh)
        self.seen = None

    def run(self, command):
        if command.strip():
            self.pipeline.submit(command, "typed")
            QTimer.singleShot(600, self.refresh)

    def showEvent(self, event):
        self.seen = None
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()

    def _label(self, key, text):
        label = QLabel(text)
        label.setWordWrap(True)
        self.lists[key].addWidget(label)

    def refresh(self):
        exams = config.read_json("exams.json", [])
        notes = config.read_json("notes.json", [])
        deck = config.read_json("flashcards.json", [])
        self.banner.update()
        state = (str(exams), str(notes), str(deck))
        if state == self.seen:
            return
        self.seen = state
        for inner in self.lists.values():
            while inner.count():
                inner.takeAt(0).widget().deleteLater()
        today = dt.date.today()
        upcoming = [(e["subject"], (dt.date.fromisoformat(e["date"]) - today).days) for e in exams]
        for subject, days in [u for u in upcoming if u[1] >= 0][:8]:
            color = "#E5484D" if days <= 7 else "#3B1F2B"
            self._label("exams", f"<b style='color:{color}'>{days}d</b>&nbsp;&nbsp;{html.escape(subject)}")
        if not any(d >= 0 for _, d in upcoming):
            self._label("exams", "Say “my physics exam is on 5 March”")
        todos = [n for n in notes if n["kind"] == "todo" and not n["done"]]
        for n in todos[:12]:
            box = QCheckBox(n["text"][:60])
            box.toggled.connect(lambda on, stamp=n["t"]: self.finish(stamp, on))
            self.lists["todos"].addWidget(box)
        if not todos:
            self._label("todos", "All clear. “add revise chapter 3 to my to-do list”")
        due = sum(c["due"] <= time.time() for c in deck)
        self._label("cards", f"<span style='font-size:26px'><b>{due}</b></span> due of {len(deck)}" if deck else
                    "Say “make flashcards about photosynthesis”")
        topics = {}
        for c in deck:
            topics[c.get("topic", "")] = topics.get(c.get("topic", ""), 0) + 1
        for topic, count in list(topics.items())[:6]:
            self._label("cards", f"{html.escape(topic)}: {count}")
        latest = [n for n in notes if n["kind"] == "note"][-5:]
        for n in reversed(latest):
            self._label("notes", html.escape(n["text"][:160]))
        if not latest:
            self._label("notes", "Say “take a note …”")

    def finish(self, stamp, on):
        notes = config.read_json("notes.json", [])
        for n in notes:
            if n["t"] == stamp:
                n["done"] = on
        config.write_json("notes.json", notes)
