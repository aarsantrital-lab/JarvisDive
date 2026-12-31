"""Supervisor: starts JARVIS and restarts it if it crashes (at most 3 times in a minute)."""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
crashes = []
while True:
    code = subprocess.call([sys.executable, "-m", "jarvis"], cwd=ROOT, creationflags=0x08000000)
    if code == 0:
        break
    crashes = [t for t in crashes if time.time() - t < 60] + [time.time()]
    if len(crashes) > 3:
        break
    time.sleep(2)
