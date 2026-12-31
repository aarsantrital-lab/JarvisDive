"""Spotlight: one box for apps, open windows, files, commands, sums, conversions and questions."""
import ast
import difflib
import math
import operator
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QLabel, QLineEdit, QListWidget, QListWidgetItem, QStyledItemDelegate,
                               QStyle, QVBoxLayout, QWidget)

from . import config, theme, winio

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCTIONS = {"sqrt": math.sqrt, "sin": lambda d: math.sin(math.radians(d)), "cos": lambda d: math.cos(math.radians(d)),
             "tan": lambda d: math.tan(math.radians(d)), "log": math.log10, "ln": math.log, "abs": abs, "round": round,
             "fact": lambda n: math.factorial(int(n)) if 0 <= n <= 170 and n == int(n) else float("nan")}


def calculate(text):
    expr = text.replace("^", "**").replace("×", "*").replace("÷", "/").replace(",", "")
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*% of\s*", r"\1/100*", expr)
    expr = re.sub(r"(\d+)!", r"fact(\1)", expr)
    if not re.fullmatch(r"[\d.\s()+\-*/%a-z]+", expr) or not re.search(r"\d|pi", expr) or not re.search(r"[+\-*/%(]", expr):
        return None

    def ev(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp):
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and (abs(b) > 100 or abs(a) > 1e9):
                raise ValueError("too large")
            return OPS[type(node.op)](a, b)
        if isinstance(node, ast.UnaryOp):
            return OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Name) and node.id in ("pi", "e"):
            return math.pi if node.id == "pi" else math.e
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in FUNCTIONS and len(node.args) == 1:
            return FUNCTIONS[node.func.id](ev(node.args[0]))
        raise ValueError("not arithmetic")

    try:
        value = ev(ast.parse(expr.strip(), mode="eval").body)
        return None if value != value else f"{value:,.10g}"
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, KeyError, TypeError):
        return None


UNITS = {"km": ("m", 1000), "m": ("m", 1), "cm": ("m", .01), "mm": ("m", .001), "mi": ("m", 1609.344), "mile": ("m", 1609.344),
         "miles": ("m", 1609.344), "ft": ("m", .3048), "feet": ("m", .3048), "in": ("m", .0254), "inch": ("m", .0254),
         "inches": ("m", .0254), "kg": ("g", 1000), "g": ("g", 1), "lb": ("g", 453.59237), "lbs": ("g", 453.59237),
         "oz": ("g", 28.349523), "l": ("l", 1), "ml": ("l", .001), "gallon": ("l", 3.785412), "gallons": ("l", 3.785412),
         "gb": ("b", 1024**3), "mb": ("b", 1024**2), "kb": ("b", 1024), "tb": ("b", 1024**4),
         "tola": ("g", 11.6638), "ropani": ("m2", 508.72), "aana": ("m2", 31.795), "sqft": ("m2", .092903), "m2": ("m2", 1),
         "bigha": ("m2", 6772.63), "kattha": ("m2", 338.63), "h": ("s", 3600), "hr": ("s", 3600), "hours": ("s", 3600),
         "min": ("s", 60), "minutes": ("s", 60), "s": ("s", 1), "seconds": ("s", 1), "days": ("s", 86400)}


def convert(text):
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*°?([a-z0-9]+)\s+(?:to|in)\s+°?([a-z0-9]+)\s*", text.lower())
    if not m:
        return None
    try:
        value = float(m[1])
    except ValueError:
        return None
    a, b = m[2], m[3]
    if {a, b} == {"c", "f"}:
        return f"{value * 9 / 5 + 32 if a == 'c' else (value - 32) * 5 / 9:,.2f} °{b.upper()}"
    if a in UNITS and b in UNITS and UNITS[a][0] == UNITS[b][0]:
        return f"{value * UNITS[a][1] / UNITS[b][1]:,.6g} {b}"
    return None


class Files:
    """Names under Desktop, Documents and Downloads, indexed in the background."""

    def __init__(self):
        self.items, self.indexed = [], 0.0
        self.reindex()

    def reindex(self, older_than=0):
        """Walk the folders again in the background if the list is older than this many seconds."""
        if not self.indexed or time.monotonic() - self.indexed >= older_than:
            self.indexed = time.monotonic()
            threading.Thread(target=self._index, daemon=True).start()

    def _index(self):
        home = Path.home()
        roots = [home / "Desktop", home / "Documents", home / "Downloads", home / "OneDrive" / "Desktop", home / "OneDrive" / "Documents"]
        found = []
        for root in filter(Path.is_dir, roots):
            for folder, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith((".", "$", "__")) and d.lower() not in ("node_modules", "site-packages", "venv", "target", "dist-packages")]
                found += [(name, os.path.join(folder, name)) for name in files + dirs]
                if len(found) > 30000:
                    break
        self.items = found


# shown when the box is empty, and completed with Tab
EXAMPLES = ["open my planner", "what's on today", "play chess", "play 2048", "what's the weather", "christmas theme",
            "open jarvis settings", "start a pomodoro", "open study hub", "set a timer for 5 minutes", "take a note ", "add  to my to-do list", "remind me to  at 6 pm",
            "my physics exam is on 5 March", "quiz me on this page", "explain my screen", "what can you do", "play lofi on Spotify",
            "price of wireless mouse on Daraz", "why is my laptop slow", "show numbers", "draw a smiley", "open downloads",
            "summarize this page", "review flashcards", "make flashcards about ", "define ", "I spent 100 on lunch", "show history"]
ICONS = {"answer": "\uE8EF", "command": "\uE756", "app": "\uE71D", "window": "\uE737", "file": "\uE8A5", "web": "\uE774",
         "recent": "\uE81C", "example": "\uEA80", "ask": "\uE897", "quick": "\uE945", "status": "\uE823"}
LABELS = {"answer": "Copy", "command": "Command", "app": "App", "window": "Open window", "file": "File", "web": "Web",
          "recent": "Recent", "example": "Try", "ask": "Ask AI", "quick": "Quick", "status": "Now"}


def score(query, name, fuzzy=True):
    n = name.lower()
    if n == query:
        return 4
    if n.startswith(query):
        return 3
    if re.search(rf"\b{re.escape(query)}", n):
        return 2.5
    if query in n:
        return 2
    parts = query.split()
    if len(parts) > 1 and all(part in n for part in parts):
        return 1.5
    initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", n))
    if len(query) > 1 and initials.startswith(query):
        return 1.6
    if not fuzzy:               # too slow across tens of thousands of files on every keystroke
        return 0
    r = difflib.SequenceMatcher(None, query, n[:len(query) + 3]).ratio()
    return r if r > 0.75 else 0


QUICK = [
    (r"(?:timer )?(\d+(?:\.\d+)?) ?(s|sec|m|min|h|hr)s?", lambda m: (f"Start a {m[1]} {UNIT_NAMES[m[2][0]]} timer", f"set a timer for {m[1]} {UNIT_NAMES[m[2][0]]}s")),
    (r"(?:t|todo|to-do) (.+)", lambda m: (f"Add to-do: {m[1]}", f"add {m[1]} to my to-do list")),
    (r"n (.+)", lambda m: (f"Save note: {m[1]}", f"take a note {m[1]}")),
    (r"s (.+)", lambda m: (f"Add to shopping list: {m[1]}", f"add {m[1]} to my shopping list")),
    (r"r (.+)", lambda m: (f"Remind me: {m[1]}", f"remind me to {m[1]}")),
    (r"a (\d{1,2}(?::\d\d)? ?(?:am|pm)?.*)", lambda m: (f"Set an alarm for {m[1]}", f"set an alarm for {m[1]}")),
]
UNIT_NAMES = {"s": "second", "m": "minute", "h": "hour"}


def quick_entries(text):
    """Shorthand: "5m", "t buy milk", "r call mom at 6 pm"."""
    out = []
    for pattern, make in QUICK:
        if m := re.fullmatch(pattern, text.strip(), re.I):
            label, command = make(m)
            out.append((label, "Quick action", "quick", command))
    return out


def status_rows():
    """What's going on right now, for the empty box."""
    from .features import clock
    rows = [(f"{clock.span(clock.remaining(r))} left: {r['text']}", "Timer running", "status", "open my planner")
            for r in clock.countdowns()[:2]]
    later = [r for r in clock.read() if r.get("kind") != "timer" and not r.get("every")]
    if later:
        rows.append((f"{clock.clock_time(later[0]['at'])}: {later[0]['text']}", "Next reminder", "status", "open my planner"))
    todos = [n for n in config.read_json("notes.json", []) if n.get("kind") == "todo" and not n.get("done")]
    if todos:
        rows.append((f"{len(todos)} to-do{'s' if len(todos) != 1 else ''}: {todos[0]['text']}", "Open your day", "status", "open my planner"))
    return rows


def search(query, apps, files, windows=(), recent=()):
    """[(label, detail, kind, value)] for a query."""
    q = query.strip().lower()
    if not q:
        out = [(r, "Run again", "recent", r) for r in list(recent)[::-1][:4]]
        seen = {r[0] for r in out}
        return status_rows() + out + [(e.strip(), "Enter to run, Tab to edit", "example", e) for e in EXAMPLES if e.strip() not in seen][:8]
    from .features.extras import convert_money_cached, parse_money     # late: features imports this module
    out = quick_entries(query)
    money = None
    if parsed := parse_money(q):
        money = convert_money_cached(*parsed)          # saved rates only: a fetch would stall every keystroke
    if result := (money or convert(q) or calculate(q)):
        out.append((f"= {result}", "Enter copies the result", "answer", result))
    if q.startswith("?"):
        return [(query.strip()[1:].strip() or "Type your question", "Answered by the AI model", "ask", query.strip()[1:].strip())]
    command = (f"{query.strip()}", "Run as a JARVIS command", "command", query.strip())
    ranked = sorted(((score(q, n), n) for n in apps if "uninstall" not in n.lower()), key=lambda x: (-x[0], len(x[1])))
    app_hits = [(n, "Application", "app", n) for s, n in ranked[:5] if s]
    window_hits = [(t, p, "window", h) for h, t, p in windows if score(q, t, False) or score(q, p)][:3]
    # a name that clearly means an app or window goes first; a sentence is a command
    strong = bool(app_hits) and ranked[0][0] >= 2.5 and len(q.split()) <= 3
    out += app_hits[:1] + [command] + app_hits[1:] if strong else [command] + app_hits
    out += window_hits
    out += [(e.strip(), "Suggestion", "example", e) for e in EXAMPLES if score(q, e, False) >= 2 and e.strip().lower() != q][:3]
    hits = sorted(((score(q, n, False), n, p) for n, p in files), key=lambda x: (-x[0], len(x[1])))
    out += [(n, p, "file", p) for s, n, p in hits[:6] if s >= 1.5]
    out.append((f"Search the web for {query.strip()}", "Opens your browser", "web", query.strip()))
    if len(q.split()) > 2:
        out.append((f"Ask: {query.strip()}", "Answered by the AI model", "ask", query.strip()))
    return out


# Opening a script or program found on disk runs it, so Spotlight reveals those in Explorer instead.
RUNNABLE = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".msi", ".scr", ".com", ".reg", ".hta", ".wsf", ".jar", ".py", ".lnk",
            ".pyw", ".pif", ".cpl", ".msc", ".msp", ".vbe", ".jse", ".wsh", ".url", ".appref-ms"}


class Entrance(QParallelAnimationGroup):
    """A 160 ms fade and slide for a window. play() restarts it from wherever it was; stop() interrupts it."""

    def __init__(self, widget, offset):
        super().__init__(widget)
        self.widget, self.offset = widget, offset
        self.fade, self.slide = QPropertyAnimation(widget, b"windowOpacity", self), QPropertyAnimation(widget, b"pos", self)
        for animation in (self.fade, self.slide):
            animation.setDuration(160)
            animation.setEasingCurve(QEasingCurve.OutCubic)
            self.addAnimation(animation)
        self.fade.setStartValue(0.0)
        self.fade.setEndValue(1.0)

    def play(self, end):
        self.stop()
        if not theme.look()["motion"]:
            self.widget.setWindowOpacity(1.0)
            self.widget.move(end)
            return
        self.slide.setStartValue(end + self.offset)
        self.slide.setEndValue(end)
        self.widget.setWindowOpacity(0.0)
        self.widget.move(end + self.offset)
        self.start()


class Row(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(0, 46)

    def paint(self, p, option, index):
        kind, detail = index.data(Qt.UserRole), index.data(Qt.UserRole + 1)
        r = option.rect.adjusted(8, 2, -8, -2)
        selected = option.state & QStyle.State_Selected
        colours = theme.current()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if selected:
            p.setPen(Qt.NoPen)
            p.setBrush(theme.alpha(colours.leaf, 46))
            p.drawRoundedRect(r, 10, 10)
            p.setBrush(colours.leaf)
            p.drawRoundedRect(QRect(r.left(), r.top() + 10, 3, r.height() - 20), 1.5, 1.5)
        elif option.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(theme.alpha(colours.leaf, 20))
            p.drawRoundedRect(r, 10, 10)
        icon = QFont("Segoe MDL2 Assets")
        icon.setPixelSize(17)
        p.setFont(icon)
        p.setPen(colours.accent if selected else colours.muted)
        p.drawText(QRect(r.left() + 12, r.top(), 24, r.height()), Qt.AlignVCenter | Qt.AlignLeft, ICONS.get(kind, ""))
        font = QFont("Segoe UI")
        font.setPixelSize(11)
        number = f"   Ctrl+{index.row() + 1}" if index.row() < 9 else ""
        right = LABELS.get(kind, "") + number
        width = r.width() - 46 - 24 - QFontMetrics(font).horizontalAdvance(right)     # titles stop before the right label
        font.setPixelSize(14)
        p.setFont(font)
        p.setPen(colours.text)
        p.drawText(QRect(r.left() + 46, r.top() + 4, width, 20), Qt.AlignVCenter, p.fontMetrics().elidedText(index.data(), Qt.ElideRight, width))
        font.setPixelSize(11)
        p.setFont(font)
        p.setPen(colours.muted)
        p.drawText(QRect(r.left() + 46, r.top() + 23, width, 16), Qt.AlignVCenter, p.fontMetrics().elidedText(detail or "", Qt.ElideMiddle, width))
        p.drawText(r.adjusted(0, 0, -12, 0), Qt.AlignVCenter | Qt.AlignRight, right)
        p.restore()


class Spotlight(QWidget):
    W, H = 660, 470

    def __init__(self, pipeline):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.pipeline, self.files, self.results, self.previous, self.windows = pipeline, Files(), [], None, []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(2)
        self.edit = QLineEdit(placeholderText="Search apps, files, or tell JARVIS what to do")
        self.list = QListWidget()
        self.list.setItemDelegate(Row(self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setFocusPolicy(Qt.NoFocus)        # a click on a row leaves typing, the arrows and Esc working
        self.list.setMouseTracking(True)
        self.list.viewport().setAttribute(Qt.WA_Hover)
        self.list.viewport().setCursor(Qt.PointingHandCursor)
        hint = QLabel("5m timer   t to-do   r reminder    ↑↓ choose    Enter run    Tab complete    ? ask AI    Esc close")
        for widget in (self.edit, self.list, hint):
            layout.addWidget(widget)
        self.edit.textChanged.connect(self.refresh)
        self.edit.returnPressed.connect(self.activate)
        self.edit.installEventFilter(self)
        self.list.itemClicked.connect(lambda _: self.activate())
        self.entrance = Entrance(self, QPoint(0, -8))
        self.resize(self.W, self.H)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = self.rect().adjusted(16, 16, -16, -16)
        for i in range(1, 9):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 9))
            p.drawRoundedRect(card.adjusted(-i * 2, -i * 2 + 6, i * 2, i * 2), 18 + i * 2, 18 + i * 2)
        path = QPainterPath()
        path.addRoundedRect(card, 18, 18)
        colours = theme.current()
        p.fillPath(path, theme.alpha(colours.surface, 248))
        wash = QLinearGradient(card.topLeft(), card.bottomRight())
        wash.setColorAt(0, theme.alpha(colours.leaf, 34))
        wash.setColorAt(0.55, theme.alpha(colours.leaf, 0))
        wash.setColorAt(1, theme.alpha(colours.glint, 22))
        p.fillPath(path, wash)
        p.setPen(QPen(QColor(255, 255, 255, 50) if colours.dark else theme.alpha(colours.leaf, 170), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.drawLine(card.left() + 14, card.top() + 56, card.right() - 14, card.top() + 56)

    def style_now(self):
        colours = theme.current()
        self.setStyleSheet(f"QLineEdit{{background:transparent;border:0;color:{theme.rgba(colours.text)};padding:14px 18px;"
                           "font:19px 'Segoe UI'}QListWidget{background:transparent;border:0;outline:0}"
                           "QScrollBar:vertical{background:transparent;width:6px;margin:4px 0}"
                           f"QScrollBar::handle:vertical{{background:{theme.rgba(theme.alpha(colours.muted, 80))};border-radius:3px;min-height:28px}}"
                           "QScrollBar::add-line,QScrollBar::sub-line,QScrollBar::add-page,QScrollBar::sub-page{height:0;background:none}"
                           f"QLabel{{color:{theme.rgba(colours.muted)};font:11px 'Segoe UI';padding:6px 18px;background:transparent}}")

    def toggle(self):
        if self.isVisible():
            return self.close_()
        self.previous = winio.foreground()
        self.windows = [(h, winio.title(h), winio.process_name(h).removesuffix(".exe")) for h in winio.windows()]
        self.files.reindex(older_than=120)          # files saved or deleted since the last time
        self.style_now()
        self.edit.clear()
        self.refresh("")
        self.entrance.play(self.place(QGuiApplication.primaryScreen().availableGeometry()))
        self.show()
        winio.focus(int(self.winId()))
        self.activateWindow()
        self.edit.setFocus()

    def place(self, area):
        """Size to fit the screen and return the top-left corner: centred, a sixth of the way down."""
        self.resize(min(self.W, area.width()), min(self.H, area.height()))
        return QPoint(area.x() + (area.width() - self.width()) // 2,
                      area.y() + min(area.height() // 6, area.height() - self.height()))

    def refresh(self, text):
        recent = list(getattr(self.pipeline.executor, "recent", ()) or config.read_json("recent.json", []))
        self.results = search(text, self.pipeline.executor._apps or {}, self.files.items, self.windows, recent)
        self.list.clear()
        for label, detail, kind, _ in self.results:
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, kind)
            item.setData(Qt.UserRole + 1, detail)
            self.list.addItem(item)
        if self.results:
            self.list.setCurrentRow(0)

    def eventFilter(self, watched, event):
        if watched is self.edit and event.type() == event.Type.KeyPress:
            step = {Qt.Key_Down: 1, Qt.Key_Up: -1}.get(event.key())
            if event.modifiers() & Qt.ControlModifier and Qt.Key_1 <= event.key() <= Qt.Key_9:
                if event.key() - Qt.Key_1 < len(self.results):
                    self.list.setCurrentRow(event.key() - Qt.Key_1)
                    self.activate()
                return True
            if step and self.results:
                self.list.setCurrentRow((self.list.currentRow() + step) % len(self.results))
                return True
            if event.key() == Qt.Key_Tab and 0 <= self.list.currentRow() < len(self.results):
                label, _, kind, value = self.results[self.list.currentRow()]
                if value:                           # the bare "?" row has nothing to complete
                    self.edit.setText(value if kind in ("example", "recent", "command") else label)
                return True
            if event.key() == Qt.Key_Escape:
                self.close_()
                return True
        return super().eventFilter(watched, event)

    def event(self, event):
        if event.type() == event.Type.WindowDeactivate:
            self.hide()
        return super().event(event)

    def close_(self):
        self.hide()
        if self.previous:
            winio.focus(self.previous)

    def activate(self):
        row = self.list.currentRow()
        if not 0 <= row < len(self.results):
            return
        _, _, kind, value = self.results[row]
        if kind == "ask" and not value:             # only "?" so far: wait for the question
            return
        if kind == "file" and not os.path.exists(value):        # moved or deleted since it was indexed
            self.files.items = [(n, p) for n, p in self.files.items if p != value]
            self.refresh(self.edit.text())
            return
        if kind == "example" and (value.endswith(" ") or "  " in value):       # a template: let the user fill the blank
            self.edit.setText(value)
            self.edit.setCursorPosition(value.index("  ") + 1 if "  " in value else len(value))
            return
        self.hide()
        if kind == "window":
            return winio.focus(value)
        if self.previous:
            winio.focus(self.previous)
        if kind == "answer":
            QApplication.clipboard().setText(value)
        elif kind == "file":
            if Path(value).suffix.lower() in RUNNABLE:
                subprocess.Popen(["explorer", "/select,", value])
            else:
                os.startfile(value)
        else:
            text = {"command": value, "recent": value, "example": value, "quick": value, "status": value,
                    "app": f"open {value}", "web": f"search for {value}",
                    "ask": f"tell me {value}"}[kind]
            QTimer.singleShot(150, lambda: self.pipeline.submit(text, "typed"))
