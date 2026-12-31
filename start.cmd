@echo off
cd /d "%~dp0"
if not exist .venv (
  python -m venv --system-site-packages .venv && .venv\Scripts\python -m pip install -r requirements.txt || exit /b 1
)
start "" .venv\Scripts\pythonw.exe run.pyw
