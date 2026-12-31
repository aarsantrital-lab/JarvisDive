"""The Today window: clock, timers that count down, alarms and reminders, to-dos, notes and the shopping list."""
import datetime as dt
import html
import time

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import config, decor, theme
from .features import clock
from .features.daily import LOCK
from .settings_ui import label, stylesheet
from .widgets import Card

QUICK = [("1 min", 60), ("5 min", 300), ("10 min", 600), ("25 min", 1500)]


def nepali_date():
    try:
        import nepali_datetime
        today = nepali_datetime.date.today()
        months = "Baisakh Jestha Ashadh Shrawan Bhadra Ashwin Kartik Mangsir Poush Magh Falgun Chaitra".split()
        return f"{today.day} {months[today.month - 1]} {today.year} BS"
    except Exception:
        return ""


def small(text, action, tip=""):
    button = QPushButton(text)
    button.setToolTip(tip)
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(action)
    return button


class Desk(QWidget):
    W, H = 860, 640

    def __init__(self, executor):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.executor, self.drag, self.seen = executor, None, None
        self.setWindowTitle("JARVIS today")
        self.setAttribute(Qt.WA_TranslucentBackground)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(self.W, screen.width() - 40), min(self.H, screen.height() - 40))
        self.move(screen.center() - QPoint(self.width() // 2, self.height() // 2))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 20)
        head = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(0)
        self.clock = label("", "title")
        self.date = label("", "muted")
        words.addWidget(self.clock)
        words.addWidget(self.date)
        head.addLayout(words, 1)
        for glyph, action in (("\uE921", self.showMinimized), ("\uE8BB", self.close)):
            button = QPushButton(glyph, objectName="window")
            button.setFixedSize(30, 30)
            button.clicked.connect(action)
            head.addWidget(button, 0, Qt.AlignTop)
        outer.addLayout(head)

        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 6, 6, 0)
        grid.setSpacing(12)
        self.lists = {}
        for i, (key, title) in enumerate((("timers", "Timers"), ("todos", "To-do"), ("alarms", "Alarms and reminders"),
                                          ("notes", "Notes"), ("shopping", "Shopping"), ("coming", "Coming up"))):
            card = Card()
            card.add(label(title, "head"))
            if key == "timers":
                row = QHBoxLayout()
                for name, seconds in QUICK:
                    row.addWidget(small(name, lambda _=False, s=seconds: self.start_timer(s)))
                row.addStretch(1)
                card.add(row)
            box = QVBoxLayout()
            box.setSpacing(5)
            card.add(box)
            self.lists[key] = box
            if key in ("todos", "alarms", "shopping", "notes"):
                edit = QLineEdit(placeholderText={"todos": "Add a to-do and press Enter", "alarms": "e.g. call mom at 6 pm",
                                                  "shopping": "Add an item", "notes": "Jot something down"}[key])
                edit.returnPressed.connect(lambda k=key, e=edit: self.add(k, e))
                card.add(edit)
            card.layout_.addStretch(1)
            grid.addWidget(card, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        area = QScrollArea(widgetResizable=True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(content)
        area.viewport().setStyleSheet("background: transparent")
        outer.addWidget(area, 1)

        self.restyle()
        self.timer = QTimer(self, interval=500, timeout=self.tick)
        self.timer.start()
        theme.listeners.append(self.restyle)
        self.tick()

    def restyle(self):
        colours = theme.current()
        self.setStyleSheet(stylesheet(colours) + f"QCheckBox {{ color: {theme.rgba(colours.text)}; font: 13px 'Segoe UI'; spacing: 8px; }}")
        self.seen = None
        self.update()

    # ---- data
    def snapshot(self):
        notes = config.read_json("notes.json", [])
        return (clock.read(), [n for n in notes if n["kind"] == "todo" and not n["done"]],
                [n for n in notes if n["kind"] == "note"][-6:][::-1], config.read_json("shopping.json", []),
                self.executor.birthdays_soon(30), config.read_json("exams.json", []))

    def tick(self):
        now = dt.datetime.now()
        self.clock.setText(now.strftime("%I:%M:%S %p").lstrip("0"))
        self.date.setText(f"{now:%A, %d %B %Y}   {nepali_date()}")
        data = self.snapshot()
        key = repr(data)
        if key != self.seen:
            self.seen = key
            self.rebuild(*data)
        for timer, text in getattr(self, "counting", []):
            text.setText(clock.span(clock.remaining(timer)))

    def fill(self, key, rows, empty):
        box = self.lists[key]
        while box.count():
            item = box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for widgets in rows or [[label(empty, "muted")]]:
            line = QWidget()
            layout = QHBoxLayout(line)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            for i, widget in enumerate(widgets):
                layout.addWidget(widget, 1 if i == len(widgets) - 1 and len(widgets) == 1 else 0)
                if i == 0 and len(widgets) > 1:
                    layout.addSpacing(2)
            box.addWidget(line)

    def rebuild(self, reminders, todos, notes, shopping, birthdays, exams):
        self.counting = []
        rows = []
        for r in clock.countdowns(reminders):
            left = label(clock.span(clock.remaining(r)), "title")
            self.counting.append((r, left))
            paused = "left" in r
            name = label(html.escape(r["text"]), "muted")
            name.setMinimumWidth(80)
            rows.append([left, name, small("+1 min", lambda _=False, i=r["made"]: self.change(i, extend=60)),
                         small("Resume" if paused else "Pause", lambda _=False, i=r["made"]: self.change(i, pause=True)),
                         small("\u2715", lambda _=False, i=r["made"]: self.remove(i), "Cancel")])
        self.fill("timers", rows, "No timers. Pick one above or say \u201cset a timer\u201d.")

        rows = []
        for r in reminders:
            if r.get("kind") == "timer" and not r.get("every"):
                continue
            at = dt.datetime.fromtimestamp(r["at"])
            stamp = clock.clock_time(r["at"]) + ("" if at.date() == dt.date.today() else at.strftime(" %a %d"))
            extra = f" \u00b7 {clock.day_label(r['days'])}" if r.get("days") else f" \u00b7 every {r['every'] / 60:g} min" if r.get("every") else ""
            text = QLabel(f"<b>{stamp}</b>&nbsp; {html.escape(r['text'])}<span style='color:#888'>{extra}</span>")
            text.setWordWrap(True)
            text.setMinimumWidth(240)
            rows.append([text, small("\u2715", lambda _=False, i=r["made"]: self.remove(i), "Delete")])
        self.fill("alarms", rows[:8], "Nothing scheduled.")

        rows = []
        for n in todos[:10]:
            check = QCheckBox(n["text"])
            check.toggled.connect(lambda on, t=n["t"]: on and QTimer.singleShot(250, lambda: self.done(t)))
            rows.append([check])
        self.fill("todos", rows, "All done.")
        self.fill("notes", [[label("\u2022 " + html.escape(n["text"]), wrap=True)] for n in notes], "No notes yet.")
        rows = [[label("\u2022 " + html.escape(item)), small("\u2715", lambda _=False, x=item: self.drop_item(x))] for item in shopping[:10]]
        self.fill("shopping", rows, "The list is empty.")

        coming = [f"\U0001F382 {html.escape(n)}: {'today' if not away else f'in {away} days'}" for away, n, _ in birthdays[:4]]
        for exam in exams:
            try:
                away = (dt.date.fromisoformat(exam["date"]) - dt.date.today()).days
            except (KeyError, ValueError, TypeError):
                continue
            if 0 <= away <= 60:
                coming.append(f"\U0001F4DA {html.escape(str(exam.get('subject', 'Exam')))}: in {away} days")
        self.fill("coming", [[label(c)] for c in coming[:8]], "No birthdays or exams soon.")

    # ---- actions (each rewrites its file; the next tick redraws)
    def start_timer(self, seconds):
        self.executor.do_remind(f"in {seconds // 60} minutes", "timer")
        self.tick()

    def add(self, key, edit):
        text = edit.text().strip()
        if not text:
            return
        if key == "todos":
            self.executor.do_note(text, "todo")
        elif key == "notes":
            self.executor.do_note(text, "note")
        elif key == "shopping":
            self.executor.do_shopping("add", text)
        else:
            result = self.executor.do_remind(text, "reminder")
            if not result.ok:
                edit.setPlaceholderText("Add a time, like: call mom at 6 pm")
                edit.clear()
                return
        edit.clear()
        self.tick()

    def change(self, made, extend=0, pause=False):
        with LOCK:
            items = clock.read()
            for r in items:
                if r.get("made") != made:
                    continue
                if pause and "left" in r:
                    r["at"] = time.time() + r.pop("left")
                elif pause:
                    r["left"], r["at"] = r["at"] - time.time(), clock.PAUSED
                elif "left" in r:
                    r["left"] += extend
                else:
                    r["at"] += extend
            clock.write(items)
        self.tick()

    def remove(self, made):
        with LOCK:
            clock.write([r for r in clock.read() if r.get("made") != made])
        self.tick()

    def done(self, stamp):
        with LOCK:
            items = config.read_json("notes.json", [])
            for n in items:
                if n["t"] == stamp:
                    n["done"] = True
            config.write_json("notes.json", items)
        self.tick()

    def drop_item(self, item):
        config.write_json("shopping.json", [i for i in config.read_json("shopping.json", []) if i != item])
        self.tick()

    # ---- frame
    def paintEvent(self, _):
        colours = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(box, 28, 28)
        p.setClipPath(shape)
        decor.backdrop(p, box, colours)
        decor.particles(p, box, colours.particles, 5.0, count=36)
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 46) if colours.dark else theme.alpha(colours.leaf, 120), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(shape)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.drag is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, _):
        self.drag = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def closeEvent(self, event):
        self.timer.stop()
        if self.restyle in theme.listeners:
            theme.listeners.remove(self.restyle)
        event.accept()
