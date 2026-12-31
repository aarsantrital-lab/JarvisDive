"""First-run setup, and saving keys (the settings window is settings_ui.py)."""
import os
import time

import numpy as np
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QVBoxLayout,
                               QWidget)

from . import config, theme

KEYS = {"DEEPGRAM_API_KEY": "Voice (console.deepgram.com)", "GEMINI_API_KEY": "Planner (aistudio.google.com)",
        "GROQ_API_KEY": "Planner backup (console.groq.com)", "OPENROUTER_API_KEY": "Planner backup (openrouter.ai)",
        "FREELLMAPI_API_KEY": "Planner (FreeLLMAPI on this laptop)",
        "HAI_API_KEY": "Screen vision (hub.hcompany.ai)", "GMAIL_ADDRESS": "Mail: your address",
        "GMAIL_APP_PASSWORD": "Mail: app password (needs 2-Step Verification)"}

def save_keys(values):
    """Write non-empty values to the gitignored .env and the running process."""
    from dotenv import set_key
    for name, value in values.items():
        if value := value.strip():
            config.ENV.touch()
            set_key(str(config.ENV), name, value)
            os.environ[name] = value


def key_form():
    page = QWidget()
    form = QFormLayout(page)
    form.setSpacing(10)
    edits = {}
    for name, what in KEYS.items():
        edits[name] = QLineEdit(echoMode=QLineEdit.Normal if name == "GMAIL_ADDRESS" else QLineEdit.Password,
                                placeholderText="saved" if os.environ.get(name) else "not set")
        form.addRow(what, edits[name])
    return page, edits


def _note(text):
    label = QLabel(text, objectName="muted")
    label.setWordWrap(True)
    return label


class Setup(QDialog):
    """First run: keys, a mic level check and a wake word check. listener is None if audio failed to start."""

    def __init__(self, listener, wake):
        super().__init__()
        self.setWindowTitle("Welcome to JARVIS")
        from .settings_ui import stylesheet       # late: settings_ui imports this module
        colours = theme.current()
        self.setStyleSheet(f"QDialog {{ background: {colours.base.name()}; }} QProgressBar {{ background: {theme.rgba(colours.field)}; "
                           f"border-radius: 6px; height: 12px; }} QProgressBar::chunk {{ background: {colours.accent.name()}; border-radius: 6px; }}"
                           + stylesheet(colours))
        self.resize(640, 560)
        self.listener, self.wake = listener, wake
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(QLabel("Three quick steps", objectName="head"))
        layout.addWidget(_note("1. Paste your keys. Only Deepgram is needed for voice; typing with Ctrl+Alt+Space works without any."))
        page, self.keys = key_form()
        layout.addWidget(page)
        layout.addWidget(_note("2. Speak: the bar should move."))
        self.level = QProgressBar(maximum=100, textVisible=False)
        layout.addWidget(self.level)
        layout.addWidget(_note("3. Say \u201chey jarvis\u201d."))
        self.result = QLabel("Waiting for the wake word...")
        layout.addWidget(self.result, 0, Qt.AlignLeft)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Save).setDefault(True)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.stream, self.peak, self.best = None, 0, 0.0
        try:
            import sounddevice as sd
            if listener:
                listener.set_muted(True)
            self.stream = sd.InputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1280, callback=self.frame)
            self.stream.start()
        except Exception as e:
            self.result.setText(f"Microphone failed: {e}")
        self.timer = QTimer(self, timeout=self.tick)
        self.timer.start(80)
        self.finished.connect(self.done_)

    def frame(self, data, *_):
        pcm = data[:, 0]
        self.peak = int(np.abs(pcm.astype(int)).max())
        if self.wake:
            self.best = max(self.best, self.wake.score(pcm.copy()))

    def tick(self):
        self.level.setValue(min(100, self.peak // 200))
        if self.best >= 0.5:
            self.result.setText(f"\u2714 Heard \u201chey jarvis\u201d (score {self.best:.2f}). Wake works.")

    def save(self):
        save_keys({k: e.text() for k, e in self.keys.items()})
        config.write_json("setup.json", {"done": time.time()})
        QMessageBox.information(self, "Saved", "Saved. Quit and start JARVIS again if you added a key.")

    def done_(self, _):
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        self.timer.stop()
        config.write_json("setup.json", {"done": time.time()})
        if self.listener:
            self.listener.set_muted(False)
