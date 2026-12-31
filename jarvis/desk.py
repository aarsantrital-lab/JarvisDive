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
from .panel import breakable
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
    button = QPushButton(text, objectName="mini")
    button.setToolTip(tip)
    button.setCursor(Qt.PointingHandCursor)
    button.setFocusPolicy(Qt.TabFocus)          # a click leaves no focus ring behind
    button.clicked.connect(action)
    return button


def words_of(text, name=""):
    """A wrapping label that shows what the user wrote as written: apostrophes and "&" are not HTML."""
    out = label(breakable(text), name, wrap=True)
    out.setTextFormat(Qt.PlainText)
    return out


class Tick(QLabel):
    """A to-do's words. A click ticks its box; a QCheckBox's own text cannot wrap."""

    def __init__(self, text, box):
        super().__init__(breakable(text), wordWrap=True, textFormat=Qt.PlainText)
        self.box = box
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        event.accept()                          # not the start of a window drag

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.box.toggle()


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
        for glyph, action, tip in (("\uE921", self.showMinimized, "Minimise"), ("\uE8BB", self.close, "Close (Esc)")):
            button = QPushButton(glyph, objectName="window")
            button.setFixedSize(30, 30)
            button.setToolTip(tip)
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.TabFocus)
            button.clicked.connect(action)
            head.addWidget(button, 0, Qt.AlignTop)
        outer.addLayout(head)

        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 6, 6, 0)
        grid.setSpacing(12)
        self.lists = {}
        columns = 2 if self.width() >= 740 else 1           # two cards don't fit side by side on a small screen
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
            grid.addWidget(card, i // columns, i % columns)
        for column in range(columns):
            grid.setColumnStretch(column, 1)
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
        hover, pressed = theme.rgba(colours.field), theme.rgba(theme.alpha(colours.leaf, 80))
        muted, accent = theme.rgba(colours.muted), colours.accent.name()
        self.setStyleSheet(stylesheet(colours) + f"QPushButton#mini {{ padding: 5px 11px; }}"
                           f"QPushButton:pressed, QPushButton#window:pressed {{ background: {pressed}; }}"
                           f"QWidget#tick {{ border-radius: 8px; }} QWidget#tick:hover {{ background: {hover}; }}"
                           # drawn here: the native box does not show on this translucent window
                           f"QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {muted}; border-radius: 8px; }}"
                           f"QCheckBox::indicator:hover {{ border-color: {accent}; background: {hover}; }}"
                           f"QCheckBox::indicator:pressed {{ background: {pressed}; }}"
                           f"QCheckBox::indicator:checked {{ border-color: {accent}; background: {accent}; }}")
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
        key = repr((now.date(), data))          # "in 3 days" and day names change at midnight
        if key != self.seen:
            self.seen = key
            self.rebuild(*data)
        for timer, text in getattr(self, "counting", []):
            text.setText(clock.span(clock.remaining(timer)))

    def fill(self, key, rows, empty, grow=0, hidden=0):
        """Replace a card's rows. The widget at index "grow" takes the spare width and wraps."""
        box = self.lists[key]
        while box.count():
            item = box.takeAt(0)
            if item.widget():
                item.widget().hide()            # deleteLater alone leaves it painted until the next loop
                item.widget().deleteLater()
        if hidden > 0:
            rows = rows + [[words_of(f"+{hidden} more", "muted")]]
        for widgets in rows or [[words_of(empty, "muted")]]:
            line = QWidget()
            layout = QHBoxLayout(line)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            if isinstance(widgets[0], QCheckBox):       # the whole to-do row is clickable, so it lights up
                line.setObjectName("tick")
                line.setAttribute(Qt.WA_StyledBackground)
                layout.setContentsMargins(4, 3, 4, 3)
            for i, widget in enumerate(widgets):
                stretch = 1 if i == min(grow, len(widgets) - 1) else 0
                if isinstance(widget, QCheckBox):
                    layout.addWidget(widget, 0, Qt.AlignTop)
                else:
                    layout.addWidget(widget, stretch)
            box.addWidget(line)

    def rebuild(self, reminders, todos, notes, shopping, birthdays, exams):
        self.counting = []
        rows = []
        for r in clock.countdowns(reminders):
            left = label(clock.span(clock.remaining(r)), "title")
            self.counting.append((r, left))
            paused = "left" in r
            name = words_of(r["text"], "muted")
            name.setMinimumWidth(56)
            rows.append([left, name, small("+1 min", lambda _=False, i=r["made"]: self.change(i, extend=60)),
                         small("Resume" if paused else "Pause", lambda _=False, i=r["made"]: self.change(i, pause=True)),
                         small("\u2715", lambda _=False, i=r["made"]: self.remove(i), "Cancel")])
        self.fill("timers", rows, "No timers. Pick one above or say \u201cset a timer\u201d.", grow=1)

        rows = []
        for r in reminders:
            if r.get("kind") == "timer" and not r.get("every"):
                continue
            at = dt.datetime.fromtimestamp(r["at"])
            stamp = clock.clock_time(r["at"]) + ("" if at.date() == dt.date.today() else at.strftime(" %a %d"))
            extra = f" \u00b7 {clock.day_label(r['days'])}" if r.get("days") else f" \u00b7 every {r['every'] / 60:g} min" if r.get("every") else ""
            text = QLabel(f"<b>{stamp}</b>&nbsp; {html.escape(breakable(r['text']))}<span style='color:#888'>{extra}</span>")
            text.setTextFormat(Qt.RichText)
            text.setWordWrap(True)
            text.setMinimumWidth(150)
            rows.append([text, small("\u2715", lambda _=False, i=r["made"]: self.remove(i), "Delete")])
        self.fill("alarms", rows[:20], "Nothing scheduled.", hidden=len(rows) - 20)

        rows = []
        for n in todos[:30]:
            check = QCheckBox()
            check.setCursor(Qt.PointingHandCursor)
            check.setAccessibleName(n["text"])
            check.toggled.connect(lambda on, t=n["t"]: on and QTimer.singleShot(250, lambda: self.done(t)))
            rows.append([check, Tick(n["text"], check)])
        self.fill("todos", rows, "All done.", grow=1, hidden=len(todos) - 30)
        self.fill("notes", [[words_of("\u2022 " + n["text"])] for n in notes], "No notes yet.")
        rows = [[words_of("\u2022 " + item), small("\u2715", lambda _=False, x=item: self.drop_item(x), "Remove")]
                for item in shopping[:30]]
        self.fill("shopping", rows, "The list is empty.", hidden=len(shopping) - 30)

        coming = [f"\U0001F382 {n}: {'today' if not away else f'in {away} days'}" for away, n, _ in birthdays[:4]]
        for exam in exams:
            try:
                away = (dt.date.fromisoformat(exam["date"]) - dt.date.today()).days
            except (KeyError, ValueError, TypeError):
                continue
            if 0 <= away <= 60:
                coming.append(f"\U0001F4DA {exam.get('subject', 'Exam')}: {'today' if not away else f'in {away} days'}")
        self.fill("coming", [[words_of(c)] for c in coming[:8]], "No birthdays or exams soon.")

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
            pointer = event.globalPosition().toPoint()
            self.move(self.kept_on_screen(pointer - self.drag, (QGuiApplication.screenAt(pointer) or self.screen()).availableGeometry()))

    def kept_on_screen(self, pos, area):
        """There is no title bar to grab from outside, so the top edge and part of the width stay reachable."""
        return QPoint(max(area.left() - self.width() + 140, min(pos.x(), area.right() - 140)),
                      max(area.top(), min(pos.y(), area.bottom() - 80)))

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
