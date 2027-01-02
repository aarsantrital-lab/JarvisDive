"""Wires everything together and owns the tray icon."""
import html
import logging
import os
import re
import sys
import threading
import time
import datetime as dt

import psutil

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import config, system, theme, winio
from .adapters.base import Chain
from .audio import Listener, Sounds
from .cursor import Cursor
from .brand import mark
from .desk import Desk
from .features import care, clock
from .bridge import Bridge as ScreenBridge
from .executor import Executor
from .hub import Hub
from .pomodoro_ui import PomodoroWidget
from .keyterms import Keyterms
from .notch import Notch
from .panel import Panel
from .pipeline import UI, Pipeline
from .planner import Planner
from .router import Route, Router, act
from .spotlight import Spotlight
from .settings_ui import SettingsWindow
from .windows import Setup

log = logging.getLogger("app")


class Bridge(QObject, UI):
    """Carries calls from worker threads onto the Qt thread."""
    status_ = Signal(str, str, str)
    ask_ = Signal(str, list, list)
    call_ = Signal(object)
    panel_ = Signal(str, list)
    badges_ = Signal(list)
    on_hush = staticmethod(lambda: None)

    def __init__(self, notch, sounds, panel):
        super().__init__()
        self.panel_.connect(lambda title, lines: panel.display(title, lines) if lines else panel.hide())
        self.sounds = sounds
        self.status_.connect(notch.status)
        self.ask_.connect(notch.ask)
        self.badges_.connect(notch.badges)
        self.call_.connect(lambda f: f())

    def status(self, state, label="", detail=""):
        self.status_.emit(state, label, detail)

    def ask(self, question, options, marks=()):
        self.ask_.emit(question, list(options), list(marks))

    def sound(self, name):
        self.sounds.play(name)

    def hush(self):
        self.on_hush()

    def badges(self, points):
        self.badges_.emit(list(points))

    def panel(self, title, lines):
        self.panel_.emit(title, list(lines))


def accent():
    return theme.current().leaf.name()


def icon(color):
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    mark(p, 64, color)
    p.end()
    return QIcon(pix)


class Vocabulary:
    """Dynamic keyterm sources, refreshed off the UI and audio threads."""

    def __init__(self, settings, executor):
        self.settings, self.executor, self.titles = settings, executor, []

    def __call__(self):
        s = self.settings
        routines = [r if isinstance(r, str) else r.get("name", "") for r in s.get("routines", [])]
        return list(self.executor.seen_names) + self.titles + list(s.get("contacts", [])) + list(s.get("aliases", {})) + list(config.read_json("aliases.json", {})) + routines + list(self.executor._apps or {})

    def refresh(self):
        titles = []
        for hwnd in winio.windows():
            names = [winio.title(hwnd)]
            if winio.process_name(hwnd) in winio.BROWSERS:
                try:
                    names += [n for n, _ in winio.tabs(hwnd)]
                except Exception as e:
                    log.debug("tabs: %s", e)
            for name in names:
                head = re.split(r" [-–—|•] ", name)[0].strip()
                if 2 < len(head) <= 30 and config.redact(head) == head and "@" not in head:
                    titles.append(head)
        self.titles = titles


def run():
    config.setup_logging()
    guard = system.single_instance()
    if not guard:
        system.signal_show()
        return 0
    sys.excepthook = lambda *e: log.critical("unhandled", exc_info=e)
    threading.excepthook = lambda a: log.critical("unhandled in %s", a.thread.name, exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    settings = config.load("settings")
    halt = threading.Event()
    notch, sounds = Notch(), Sounds()
    ui = Bridge(notch, sounds, Panel())

    executor = Executor(halt, settings)
    vocabulary = Vocabulary(settings, executor)
    stt, wake, intent, vision = Chain("stt"), Chain("wake"), Chain("intent"), Chain("vision")
    keyterms = Keyterms(vocabulary, lambda terms: stt.items and stt.primary.set_keyterms(terms))
    executor.keyterms = keyterms
    executor.vocabulary_changed = lambda: stt.items and stt.primary.set_keyterms(keyterms.current())
    executor.bridge = ScreenBridge(Chain("ocr"), vision)
    executor.planner = Planner(Chain("planner"), settings.get("sites", {}))
    executor.planner.check = executor.check
    router = Router(lambda text: intent.call("classify", text), settings["thresholds"], lambda: bool(executor.planner.chain.items) or executor.has_brain(),
                    lambda: [*settings.get("sites", {}), *settings.get("apps", {}), *(executor._apps or {})])
    pipeline = Pipeline(router, executor, ui, halt)
    notch.card.chosen.connect(pipeline.choose)
    spotlight = Spotlight(pipeline)
    listener = Listener(wake, stt, pipeline, keyterms, sounds, ui, settings, wake.items[0][0]["threshold"] if wake.items else 0.5)

    def background():
        try:
            executor.apps
        except Exception:
            log.exception("could not list apps")
        vocabulary.refresh()
    threading.Thread(target=background, daemon=True).start()

    executor.set_hands_free = listener.set_hands_free
    winio.pointer = Cursor()
    winio.pointer.apply_look()
    notch.in_session = lambda: listener.in_session
    ui.on_hush = listener.end
    mic_error = ""
    try:
        wake.primary
        listener.start()
    except Exception as e:
        mic_error = str(e)
        log.error("voice unavailable: %s", e)

    app.setWindowIcon(icon(accent()))
    tray = QSystemTrayIcon(icon(accent()))
    theme.listeners.append(lambda: tray.setIcon(icon("#f87171" if listener.muted else accent())))
    menu = QMenu()
    quota = menu.addAction("")
    quota.setEnabled(False)
    menu.addSeparator()

    def listen():
        vocab = threading.Thread(target=vocabulary.refresh, daemon=True)
        vocab.start()
        listener.begin()

    def toggle_mute():
        listener.set_muted(not listener.muted)
        mute.setChecked(listener.muted)
        tray.setIcon(icon("#f87171" if listener.muted else accent()))
        ui.status("idle", "Mic muted" if listener.muted else "Mic on")

    def panic():
        listener.segmenter.reset()      # panic discards half-heard clauses
        pipeline.halt()
        listener.end()

    dialogs = {}

    def show(name, make):
        dialogs[name] = make()
        dialogs[name].show()
        dialogs[name].activateWindow()

    def open_settings(page="appearance"):
        current = dialogs.get("settings")
        if current and current.isVisible():
            current.open_page(page)
            current.showNormal()
        else:
            show("settings", lambda: SettingsWindow(pipeline, page))
        winio.focus(int(dialogs["settings"].winId()))

    def setup():
        show("setup", lambda: Setup(listener if not mic_error else None, wake.items[0][1] if wake.items else None))

    def doctor():
        from .doctor import report
        QMessageBox.information(None, "JARVIS doctor", report(live=False))

    menu.addAction("Listen now", listen)
    menu.addAction("Spotlight", spotlight.toggle)
    menu.addAction("Today", lambda: executor.ui_call("desk"))
    menu.addAction("Study hub", lambda: executor.ui_call("hub"))
    menu.addAction("Pomodoro timer", lambda: executor.ui_call("pomodoro"))
    mute = menu.addAction("Mute microphone", toggle_mute)
    mute.setCheckable(True)
    quiet = menu.addAction("Mute sounds")
    quiet.setCheckable(True)
    quiet.toggled.connect(lambda on: setattr(sounds, "muted", on))
    menu.addAction("Stop everything", panic)
    menu.addAction("What can you do", lambda: pipeline.submit("what can you do", "tray"))
    menu.addAction("Action history", lambda: pipeline.submit("show history", "tray"))
    menu.addSeparator()
    menu.addAction("Settings", lambda: open_settings())
    menu.addAction("Tools", lambda: open_settings("tools"))
    menu.addAction("Setup and mic test", setup)
    menu.addAction("Health check", doctor)
    auto = menu.addAction("Start with Windows")
    auto.setCheckable(True)
    auto.setChecked(system.autostart_enabled())
    auto.toggled.connect(system.set_autostart)
    menu.addSeparator()
    menu.addAction("Quit", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: spotlight.toggle() if reason == QSystemTrayIcon.Trigger else None)

    def meter():
        minutes = config.read_json("deepgram.json", {"seconds": 0})["seconds"] / 60
        price = stt.items[0][0].get("usd_per_minute", 0.0077) if stt.items else 0.0077
        left = settings.get("deepgram_credit_usd", 200) - minutes * price
        used = vision.items[0][2].used() if vision.items and vision.items[0][2] else 0
        quota.setText(f"Deepgram ~${left:.2f} left ({minutes:.0f} min) | Holo {used}/10 this minute")
        tray.setToolTip(quota.text())
    menu.aboutToShow.connect(meter)
    meter()
    tray.show()

    ringer = QTimer(interval=1800)
    rang = [0.0]

    def keep_ringing():
        if not executor.ringing or time.monotonic() - rang[0] > 60:
            executor.ringing = None
            return ringer.stop()
        sounds.play("wake")
    ringer.timeout.connect(keep_ringing)

    def reminders():
        for r in executor.due_reminders():
            title = r["kind"].title()
            if r["kind"] == "task":             # "pause the music in 20 minutes": run it now, with the usual confirmations
                notch.status("asking", f"Now: {r['run']}")
                pipeline.submit(r["run"], "scheduled")
                continue
            sounds.play("wake")
            ui.panel(title, [html.escape(r["text"])])
            tray.showMessage(f"JARVIS {r['kind']}", r["text"])
            if r["kind"] in ("timer", "alarm"):
                executor.ringing, rang[0] = r, time.monotonic()
                ringer.start()
                said = f"{title} done" if r["text"] == title else f"{title}: {r['text']}"
                pipeline._dispatch(Route("ask", say=said, options=[
                    ("Stop", act("ring", "Stopping", command="stop")), ("Snooze 5 minutes", act("ring", "Snoozing", command="snooze"))]))
            else:
                notch.status("asking", f"{title}: {r['text']}")
        today = str(dt.date.today())
        if config.read_json("told.json", "") != today and dt.datetime.now().hour >= 8:
            config.write_json("told.json", today)
            if names := [n for away, n, _ in executor.birthdays_soon(0)]:
                notch.status("asking", f"Birthday today: {', '.join(names)}")
                tray.showMessage("JARVIS", f"Birthday today: {', '.join(names)}")

    reminder_timer = QTimer(interval=1000, timeout=reminders)
    reminder_timer.start()

    # the island's live activities and the controls it opens with
    island = notch.shell
    island.executor = executor
    island.actions = [("Mic", lambda: toggle_mute()), ("Today", lambda: executor.ui_call("desk")),
                      ("Settings", lambda: open_settings()), ("Type", spotlight.toggle)]
    island.watch()

    # study windows: created on first use, always on the Qt thread
    windows = {}

    def widget():
        if "pomodoro" not in windows:
            windows["pomodoro"] = w = PomodoroWidget(executor.pomodoro)
            w.command.connect(pomodoro_button)
        return windows["pomodoro"]

    def pomodoro_button(name):
        p = executor.pomodoro
        if name == "hide":
            return widget().hide()
        {"pause": p.pause, "resume": p.resume, "skip": p.skip, "stop": p.stop, "start": p.start}[name]()
        widget().update()

    def open_ui(what):
        if what == "pomodoro":
            widget().show()
        elif what == "hide_pomodoro" and "pomodoro" in windows:
            windows["pomodoro"].hide()
        elif what in ("settings", "tools"):
            open_settings("tools" if what == "tools" else "appearance")
        elif what == "restart":
            QTimer.singleShot(800, lambda: app.exit(3))     # run.pyw starts a fresh copy when the exit code isn't 0
        elif what == "island":
            notch.shell.peek()
        elif what == "desk":
            if "desk" not in windows or not windows["desk"].isVisible():
                windows["desk"] = Desk(executor)
            windows["desk"].showNormal()
            winio.focus(int(windows["desk"].winId()))
        elif what == "hub":
            if "hub" not in windows:
                windows["hub"] = Hub(pipeline)
            windows["hub"].show()
            winio.focus(int(windows["hub"].winId()))
    executor.ui_call = lambda what: ui.call_.emit(lambda: open_ui(what))
    executor.ui_run = lambda job: ui.call_.emit(job)

    def pomodoro_tick():
        phase = executor.pomodoro.tick()
        if phase:
            sounds.play("done" if phase == "break" else "wake")
            message = "Break time. Stretch and drink water" if phase == "break" else "Back to focus"
            notch.status("asking", message)
            tray.showMessage("Pomodoro", message)
            open_ui("pomodoro")
    study_timer = QTimer(interval=500, timeout=pomodoro_tick)
    study_timer.start()

    watch, heat = care.Watch(), [None]

    def warn(messages):
        for message in messages:
            sounds.play("error")
            notch.status("asking", message)
            tray.showMessage("JARVIS", message)

    def health():
        warn(watch.battery(psutil.sensors_battery()) + watch.heat(heat[0]))
        threading.Thread(target=lambda: heat.__setitem__(0, care.temperature()), daemon=True).start()     # read for the next round
    health_timer = QTimer(interval=60_000, timeout=health)
    health_timer.start()
    health()

    def surface(title, lines):
        sounds.play("error")
        notch.status("asking", title)
        ui.panel(title, [html.escape(line) for line in lines])
    executor.notify = lambda title, lines: ui.call_.emit(lambda: surface(title, lines))

    clipboard = app.clipboard()
    clipboard.dataChanged.connect(lambda: executor.remember_clip(clipboard.text()))

    keys = settings["hotkeys"]
    # panic is called directly on the hotkey thread; the others touch widgets, so they hop to the Qt thread
    hotkeys = system.Hotkeys([(keys["spotlight"], lambda: ui.call_.emit(spotlight.toggle)),
                              (keys["panic"], panic),
                              (keys["mute"], lambda: ui.call_.emit(toggle_mute))])
    hotkeys.start()

    show_me = system.show_event()
    show_timer = QTimer(interval=500, timeout=lambda: system.asked_to_show(show_me) and not spotlight.isVisible() and spotlight.toggle())
    show_timer.start()

    def startup_notes():
        notes = []
        if mic_error:
            notes.append(f"Voice is off: {mic_error}")
        if not stt.items:
            from .adapters import stt_vosk
            notes.append("No Deepgram key: using offline speech" if stt_vosk.model_path().is_dir()
                         else "No Deepgram key: voice commands are off, Spotlight works")
        if hotkeys.failed:
            notes.append("Hotkeys in use elsewhere: " + ", ".join(hotkeys.failed))
        if notes:
            tray.showMessage("JARVIS", "\n".join(notes))
        else:
            tray.showMessage("JARVIS is ready", f"Say \u201chey jarvis\u201d, or press {keys['spotlight'].title()}")
    QTimer.singleShot(800, startup_notes)
    if not config.read_json("setup.json", None) and not os.environ.get("JARVIS_NO_SETUP"):
        QTimer.singleShot(400, setup)
    code = app.exec()
    listener.end()
    return code
