"""Form filling and screen reading against a local test window. Run: python tests/live_form.py (uses one Holo call)."""
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

APP = """
from PySide6.QtWidgets import QApplication, QFormLayout, QLabel, QLineEdit, QPushButton, QWidget
app = QApplication([]); w = QWidget(); w.setWindowTitle("JTEST form"); f = QFormLayout(w)
f.addRow(QLabel("The Kathmandu tech meetup is on Saturday at 2 pm. Lunch costs Rs 200."))
for name in ("Full name", "Email", "Phone", "Password"):
    e = QLineEdit(); e.setAccessibleName(name)
    if name == "Password": e.setEchoMode(QLineEdit.Password)
    f.addRow(name, e)
b = QPushButton("Submit"); b.clicked.connect(lambda: w.setWindowTitle("JTEST SUBMITTED")); f.addRow(b)
w.resize(700, 400); w.show(); app.exec()
"""

from jarvis import config, winio
from jarvis.adapters.base import Chain
from jarvis.bridge import Bridge, elements
from jarvis.executor import Executor

ex = Executor(threading.Event(), config.load("settings"))
ex.bridge = Bridge(Chain("ocr"), Chain("vision"))
results = []


def check(name, ok, note=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {ascii(note)[:160]}")


proc = subprocess.Popen([sys.executable, "-c", APP])
try:
    hwnd = winio.wait_for(lambda: next((w for w in winio.windows() if "JTEST" in winio.title(w)), None), 15)
    time.sleep(1.5)
    if not hwnd or not winio.focus(hwnd):
        check("test window in front", False)
    else:
        r = ex.do_fill_form({"name": "Test Person", "email": "test@example.com", "phone": "9800000000"})
        check("form filled", r.ok and len(r.panel[1]) >= 3 and "Filled 3" in r.message, r.message)
        check("form not submitted", "SUBMITTED" not in winio.title(hwnd))
        check("password left empty", not any("Password:" in line for line in (r.panel[1] if r.panel else [])))
        r = ex.do_copy_text()
        check("screen text copied", r.ok, r.message)
        if winio.foreground() == hwnd:
            r = ex.do_explain_screen()
            check("screen explained", r.ok and any(w in " ".join(r.panel[1]).lower() for w in ("meetup", "form")), r.message)
finally:
    proc.kill()
    print(f"{sum(results)}/{len(results)} passed")