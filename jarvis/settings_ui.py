"""The settings window: a glass sidebar, a live preview, themes, tools, and everything that used to be in tabs."""
import os

import yaml
from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea,
                               QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import config, decor, system, theme
from .widgets import Card, Logo, NavButton, Preview, Segmented, Swatches, Tile, Toggle
from .windows import KEYS, save_keys

PAGES = [("appearance", "\uE790", "Appearance"), ("tools", "\uE90F", "Tools"), ("behavior", "\uE9E9", "Behavior"),
         ("voice", "\uE720", "Voice"), ("shortcuts", "\uE734", "Shortcuts"), ("models", "\uE950", "Models"),
         ("keys", "\uE192", "Keys"), ("health", "\uE95E", "Health")]


def stylesheet(c):
    text, muted, field, edge = (theme.rgba(x) for x in (c.text, c.muted, c.field, c.edge))
    accent = c.accent.name()
    popup = c.surface.name()
    return f"""
QLabel {{ color: {text}; font: 13px 'Segoe UI'; background: transparent; }}
QLabel#title {{ font: 600 24px 'Segoe UI'; }}
QLabel#brand {{ font: 700 19px 'Segoe UI'; }}
QLabel#head {{ font: 600 14px 'Segoe UI'; }}
QLabel#muted {{ color: {muted}; font: 12px 'Segoe UI'; }}
QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{ background: transparent; border: 0; }}
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {{ background: {field}; color: {text}; border: 1px solid {edge};
    border-radius: 11px; padding: 7px 10px; font: 13px 'Segoe UI'; selection-background-color: {accent}; selection-color: {c.on_accent.name()}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {accent}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: 0; }}
QPushButton {{ background: {field}; color: {text}; border: 1px solid {edge}; border-radius: 14px; padding: 6px 15px; font: 500 12.5px 'Segoe UI'; }}
QPushButton:hover, QPushButton:focus {{ border-color: {accent}; }}
QPushButton:hover {{ background: {edge}; }}
QPushButton:pressed {{ background: {theme.rgba(theme.alpha(c.accent, 70))}; }}
QPushButton#primary {{ background: {accent}; color: {c.on_accent.name()}; border: 0; font: 600 13px 'Segoe UI'; padding: 8px 22px; }}
QPushButton#primary:hover {{ background: {c.accent.lighter(118).name()}; }}
QPushButton#primary:pressed {{ background: {c.accent.darker(118).name()}; }}
QPushButton#window {{ background: transparent; border: 0; border-radius: 11px; padding: 0; font: 11px 'Segoe MDL2 Assets'; color: {muted}; }}
QPushButton#window:hover {{ background: {field}; color: {text}; }}
QPushButton#window:pressed {{ background: {edge}; color: {text}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px 0; }}
QScrollBar::handle:vertical {{ background: {theme.rgba(theme.alpha(c.muted, 80))}; border-radius: 4px; min-height: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; width: 0; background: none; }}
QToolTip {{ background: {popup}; color: {text}; border: 1px solid {edge}; }}
"""


def label(text, name="", wrap=False):
    out = QLabel(text, objectName=name)
    out.setWordWrap(wrap)
    return out


def row(title, control, hint=""):
    line = QHBoxLayout()
    words = QVBoxLayout()
    words.setSpacing(1)
    words.addWidget(label(title))
    if hint:
        words.addWidget(label(hint, "muted", True))
    line.addLayout(words, 1)
    line.addSpacing(10)
    line.addWidget(control, 0, Qt.AlignRight | Qt.AlignVCenter)
    return line


def pairs(box):
    split = (line.partition("=") for line in box.toPlainText().splitlines())
    return {a.strip().lower(): b.strip() for a, _, b in split if a.strip() and b.strip()}


def toolbox():
    """[(category, name, what, example)] for the Tools page."""
    built_in = [
        ("Study", "Pomodoro", "A pixel focus timer with breaks and stats.", "start a pomodoro"),
        ("Study", "Quiz me", "Questions from the page you're reading.", "quiz me on this page"),
        ("Study", "Flashcards", "Make cards and review them when due.", "review flashcards"),
        ("Study", "Ask anything", "Answers, searching the web when needed.", "what is photosynthesis"),
        ("Everyday", "Reminders", "Timers, alarms and reminders.", "set a timer for 5 minutes"),
        ("Everyday", "Money ledger", "Spending, lending and a monthly budget.", "show khata"),
        ("Everyday", "Price check", "Compare Daraz and Hamrobazaar.", "price of a wireless mouse"),
        ("Computer", "Why so slow", "Find what is eating the laptop.", "why is my laptop slow"),
        ("Computer", "Number the screen", "Click anything by saying its number.", "show numbers"),
        ("Computer", "Draw", "Sketches in Paint.", "draw a cat"),
        ("Computer", "Explain screen", "Says what you're looking at.", "explain my screen"),
    ]
    extra = []
    for module in ("jarvis.features.clock", "jarvis.features.tools", "jarvis.games"):
        try:
            import importlib
            extra += list(getattr(importlib.import_module(module), "TOOLBOX", []))
        except ImportError:
            pass
    return extra + built_in


class SettingsWindow(QWidget):
    W, H = 900, 660

    def __init__(self, pipeline=None, page="appearance"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.pipeline = pipeline
        self.setWindowTitle("JARVIS settings")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.drag = None
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(self.W, screen.width() - 40), min(self.H, screen.height() - 40))
        self.move(screen.center() - QPoint(self.width() // 2, self.height() // 2))
        self.settings = config.load("settings")
        self.terms = config.load("keyterms")

        outer = QHBoxLayout(self)
        outer.setContentsMargins(15, 15, 22, 15)
        outer.setSpacing(22)

        side = Card(radius=25, spacing=5, margins=(12, 16, 12, 14))
        side.setFixedWidth(184)
        brand = QHBoxLayout()
        brand.addWidget(Logo(40))
        brand.addWidget(label("JARVIS", "brand"), 1)
        side.add(brand)
        side.layout_.addSpacing(12)
        self.nav = {}
        for key, glyph, title in PAGES:
            button = side.add(NavButton(glyph, title))
            button.clicked.connect(lambda _=False, k=key: self.open_page(k))
            self.nav[key] = button
        side.layout_.addStretch(1)
        summon = self.settings.get("hotkeys", {}).get("spotlight", "ctrl+alt+space").title()
        side.add(label(f"Say \u201chey jarvis\u201d, or press {summon}.", "muted", True))
        outer.addWidget(side)

        main = QVBoxLayout()
        main.setSpacing(10)
        head = QHBoxLayout()
        self.title = label("", "title")
        head.addWidget(self.title, 1)
        self.reset = QPushButton("\u21ba  Reset")
        self.reset.clicked.connect(self.reset_look)
        head.addWidget(self.reset)
        head.addSpacing(8)
        for glyph, action, tip in (("\uE921", self.showMinimized, "Minimise"), ("\uE8BB", self.close, "Close")):
            button = QPushButton(glyph, objectName="window")
            button.setFixedSize(30, 30)
            button.setToolTip(tip)
            button.clicked.connect(action)
            head.addWidget(button)
        main.addLayout(head)
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        self.save_bar = QWidget()
        bar = QHBoxLayout(self.save_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        self.note = label("", "muted", True)
        bar.addWidget(self.note, 1)
        save = QPushButton("Save", objectName="primary")
        save.clicked.connect(self.save)
        bar.addWidget(save)
        main.addWidget(self.save_bar)
        outer.addLayout(main, 1)

        self.pages = {}
        for key, _, _ in PAGES:
            content = QWidget()
            layout = QVBoxLayout(content)
            layout.setContentsMargins(2, 2, 10, 8)
            layout.setSpacing(13)
            getattr(self, "page_" + key)(layout)
            layout.addStretch(1)
            area = QScrollArea(widgetResizable=True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setWidget(content)
            area.viewport().setStyleSheet("background: transparent")
            self.stack.addWidget(area)
            self.pages[key] = area
        for button in self.findChildren(QPushButton):
            button.setCursor(Qt.PointingHandCursor)
        self.restyle()
        self.open_page(page)
        theme.listeners.append(self.restyle)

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
        decor.particles(p, box, colours.particles, 7.0, count=46)      # still: a settings window shouldn't fidget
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
        if self.restyle in theme.listeners:
            theme.listeners.remove(self.restyle)
        event.accept()

    def restyle(self):
        look = theme.look()                 # a voice command can change the look while the window is open
        for key, control in self.controls.items():
            if isinstance(control, Toggle):
                control.setChecked(look[key])
            elif control.value != look[key]:
                control.set(look[key])
        self.swatches.value = look["palette"]
        self.setStyleSheet(stylesheet(theme.current()))
        for widget in [self, *self.findChildren(QWidget)]:
            widget.update()

    def open_page(self, key):
        title = next(t for k, _, t in PAGES if k == key)
        self.title.setText(title)
        self.nav[key].setChecked(True)
        self.nav[key].setFocus()            # else Qt focuses the first one, which then looks selected too
        self.stack.setCurrentWidget(self.pages[key])
        self.reset.setVisible(key == "appearance")
        self.save_bar.setVisible(key in ("behavior", "voice", "shortcuts", "models", "keys"))
        self.note.setText("Keys stay in .env on this laptop. Model and hotkey changes apply after a restart.")

    # ---- appearance: applies at once
    def page_appearance(self, layout):
        look = theme.look()
        layout.addWidget(Preview())
        self.swatches = Swatches(look["palette"])
        self.swatches.changed.connect(lambda v: theme.change(palette=v))
        layout.addWidget(self.swatches)
        card = Card()
        self.controls = {}

        def choose(title, key, options, hint=""):
            control = Segmented([(o, o.title()) for o in options], look[key], width=max(300, 66 * len(options)))
            control.changed.connect(lambda v, k=key: theme.change(**{k: v}))
            self.controls[key] = control
            card.add(row(title, control, hint))

        def switch(title, key, hint=""):
            control = Toggle(look[key])
            control.toggled.connect(lambda on, k=key: theme.change(**{k: on}))
            self.controls[key] = control
            card.add(row(title, control, hint))
        choose("Appearance", "mode", theme.CHOICES["mode"])
        choose("Glass finish", "finish", theme.CHOICES["finish"])
        choose("Notch", "notch", theme.CHOICES["notch"], "A Dynamic Island: hover to open.")
        choose("Notch size", "size", theme.CHOICES["size"])
        choose("Cursor", "cursor", theme.CHOICES["cursor"])
        choose("Cursor speed", "speed", theme.CHOICES["speed"])
        switch("Cursor trail", "trail", "A tail that disappears behind it.")
        switch("Keep cursor on screen", "keep_cursor", "It waits where it last clicked.")
        switch("Animations", "motion")
        layout.addWidget(card)

    def reset_look(self):
        theme.change(**theme.DEFAULTS)      # restyle() then brings the controls in line

    # ---- tools
    def page_tools(self, layout):
        layout.addWidget(label("Say these out loud, or click one to try it.", "muted"))
        groups = {}
        for category, name, what, say in toolbox():
            groups.setdefault(category, []).append((name, what, say))
        for category, tools in groups.items():
            layout.addWidget(label(category, "head"))
            grid = QGridLayout()
            grid.setSpacing(10)
            for i, (name, what, say) in enumerate(tools):
                tile = Tile(name, what, say)
                tile.clicked.connect(lambda _=False, s=say: self.try_tool(s))
                grid.addWidget(tile, i // 2, i % 2)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            layout.addLayout(grid)

    def try_tool(self, say):
        if not self.pipeline:
            return
        self.showMinimized()
        QTimer.singleShot(400, lambda: self.pipeline.submit(say, "typed"))

    # ---- behavior
    def page_behavior(self, layout):
        listening = Card()
        hands = Toggle(bool(config.read_json("handsfree.json", {}).get("on")))
        hands.toggled.connect(self.set_hands_free)
        listening.add(row("Hands-free", hands, "Listen without the wake word whenever nothing else is playing."))
        self.idle = QSpinBox(minimum=5, maximum=600, value=self.settings.get("session_idle_seconds", 30), suffix=" s")
        self.duck = QSpinBox(minimum=0, maximum=100, value=round(self.settings.get("duck_volume", 0.25) * 100), suffix=" %")
        listening.add(row("Keep listening after silence", self.idle))
        listening.add(row("Other apps' volume while listening", self.duck))
        autostart = Toggle(system.autostart_enabled())
        autostart.toggled.connect(system.set_autostart)
        listening.add(row("Start with Windows", autostart))
        layout.addWidget(listening)

        daily = Card()
        saved = config.read_json("pomodoro.json", {})
        self.focus = QSpinBox(minimum=1, maximum=180, value=saved.get("focus", 25), suffix=" min")
        self.rest = QSpinBox(minimum=1, maximum=60, value=saved.get("rest", 5), suffix=" min")
        self.city = QLineEdit(self.settings.get("city", "Kathmandu"))
        self.city.setFixedWidth(180)
        daily.add(row("Pomodoro focus", self.focus))
        daily.add(row("Pomodoro break", self.rest))
        daily.add(row("Your city", self.city, "For the weather."))
        layout.addWidget(daily)

        keys = Card()
        keys.add(label("Shortcuts", "head"))
        self.hotkeys = {}
        for name, value in self.settings["hotkeys"].items():
            self.hotkeys[name] = QLineEdit(value)
            self.hotkeys[name].setFixedWidth(180)
            keys.add(row(name.title(), self.hotkeys[name]))
        layout.addWidget(keys)

    def set_hands_free(self, on):
        setter = getattr(getattr(self.pipeline, "executor", None), "set_hands_free", None)
        if setter:
            setter(on)
        else:
            config.write_json("handsfree.json", {"on": on})

    # ---- text pages
    def _box(self, layout, title, hint, text, height=150):
        card = Card()
        card.add(label(title, "head"))
        card.add(label(hint, "muted", True))
        box = QPlainTextEdit(text)
        box.loaded = box.toPlainText()
        box.setMinimumHeight(height)
        card.add(box)
        layout.addWidget(card)
        return box

    def page_voice(self, layout):
        self.words = self._box(layout, "Words to listen for", "One per line: names, apps, places.",
                               "\n".join(self.terms.get("pinned", []) + self.terms.get("added", [])), 190)
        self.fixes = self._box(layout, "Repeated mishearings", "One per line: what it heard = what you meant.",
                               "\n".join(f"{k} = {v}" for k, v in (self.terms.get("corrections") or {}).items()))

    def page_shortcuts(self, layout):
        self.aliases = self._box(layout, "Your own commands", "phrase = what to do",
                                 "\n".join(f"{k} = {v}" for k, v in config.read_json("aliases.json", {}).items()))
        self.sites = self._box(layout, "Sites you can open by name", "name = address",
                               "\n".join(f"{k} = {v}" for k, v in self.settings.get("sites", {}).items()), 220)

    def page_models(self, layout):
        self.models = self._box(layout, "Providers", "The first entry that works wins. Each role can list several.",
                                (config.CONFIG / "models.yaml").read_text(encoding="utf-8"), 300)
        self.models.setStyleSheet("font: 12px 'Consolas'")
        self.models.setLineWrapMode(QPlainTextEdit.NoWrap)
        card = Card()
        self.spins = {}
        for name, low in (("default", 0.6), ("margin", 0.05), ("consequential", 0.97)):
            spin = QDoubleSpinBox(minimum=low, maximum=1.0, singleStep=0.01, decimals=2, value=self.settings["thresholds"][name])
            self.spins[name] = spin
            card.add(row(f"Confidence: {name}", spin))
        layout.addWidget(card)

    def page_keys(self, layout):
        card = Card()
        self.keys = {}
        for name, what in KEYS.items():
            edit = QLineEdit(echoMode=QLineEdit.Normal if name == "GMAIL_ADDRESS" else QLineEdit.Password,
                             placeholderText="saved" if os.environ.get(name) else "not set")
            edit.setFixedWidth(280)
            self.keys[name] = edit
            card.add(row(what, edit))
        layout.addWidget(card)

    def page_health(self, layout):
        report = QPlainTextEdit(readOnly=True)
        report.setMinimumHeight(380)
        check = QPushButton("Run health check")

        def run_check():
            from .doctor import report as doctor
            report.setPlainText("Checking...")
            QTimer.singleShot(50, lambda: report.setPlainText(doctor(live=False)))
        check.clicked.connect(run_check)
        layout.addWidget(check, 0, Qt.AlignLeft)
        layout.addWidget(report)

    def save(self):
        try:
            models = yaml.safe_load(self.models.toPlainText())
            assert all(models[r]["chain"] for r in ("wake", "stt", "intent", "planner", "vision", "ocr"))
            for edit in self.hotkeys.values():
                system.parse_hotkey(edit.text())
        except Exception as e:
            self.note.setText(f"Not saved. Check the models file and shortcuts: {e}"[:200])
            return False
        save_keys({k: e.text() for k, e in self.keys.items()})
        # only what was edited here: voice commands may have changed the files while the window sat open
        def edited(box):
            return box.toPlainText() != box.loaded
        if edited(self.models):
            (config.CONFIG / "models.yaml").write_text(self.models.toPlainText(), encoding="utf-8")
        if edited(self.words) or edited(self.fixes):
            terms = config.load("keyterms")
            if edited(self.words):
                words = [w.strip() for w in self.words.toPlainText().splitlines() if w.strip()]
                added = [w for w in terms.get("added", []) if w in words]
                terms.update(pinned=[w for w in words if w not in added], added=added)
            if edited(self.fixes):
                terms["corrections"] = pairs(self.fixes)
            config.save("keyterms", terms)
        if edited(self.aliases):
            config.write_json("aliases.json", pairs(self.aliases))
        config.write_json("pomodoro.json", {"focus": self.focus.value(), "rest": self.rest.value()})
        settings = config.load("settings")          # keep what the appearance page saved in the meantime
        settings["hotkeys"] = {k: e.text().strip() for k, e in self.hotkeys.items()}
        if edited(self.sites):
            settings["sites"] = pairs(self.sites)
        settings["session_idle_seconds"] = self.idle.value()
        settings["duck_volume"] = self.duck.value() / 100
        settings["city"] = self.city.text().strip() or "Kathmandu"
        settings["thresholds"].update({k: round(s.value(), 2) for k, s in self.spins.items()})
        config.save("settings", settings)
        for box in (self.models, self.words, self.fixes, self.aliases, self.sites):
            box.loaded = box.toPlainText()
        self.note.setText("Saved.")
        return True
