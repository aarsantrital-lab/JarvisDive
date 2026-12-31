"""Global hotkeys, single instance, autostart."""
import ctypes
import logging
import subprocess
import sys
import threading
import winreg
from ctypes import wintypes

from . import config, winio

log = logging.getLogger("system")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def parse_hotkey(spec):
    *mods, key = spec.lower().replace(" ", "").split("+")
    flags = 0x4000                                          # no repeat
    for m in mods:
        flags |= {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}[m]
    return flags, winio.VK.get(key) or ord(key.upper())


class Hotkeys(threading.Thread):
    """RegisterHotKey on its own thread, so panic works while the UI or an action is busy."""

    def __init__(self, bindings):
        super().__init__(daemon=True, name="hotkeys")
        self.bindings = bindings        # [(spec, callback)]
        self.failed = []

    def run(self):
        user32 = ctypes.windll.user32
        for i, (spec, _) in enumerate(self.bindings):
            try:
                flags, vk = parse_hotkey(spec)
                if not user32.RegisterHotKey(None, i + 1, flags, vk):
                    raise OSError("already in use")
            except (OSError, KeyError, TypeError) as e:
                self.failed.append(spec)
                log.warning("hotkey %s not registered: %s", spec, e)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:
                try:
                    self.bindings[msg.wParam - 1][1]()
                except Exception:
                    log.exception("hotkey")


def single_instance():
    """Returns a handle to keep alive, or None if JARVIS already runs."""
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\JarvisAssistant")
    return None if ctypes.windll.kernel32.GetLastError() == 183 else handle


def show_event():
    """A named event a second launch sets, so the running copy can show itself."""
    return ctypes.windll.kernel32.CreateEventW(None, False, False, "Local\\JarvisShow")


def asked_to_show(event):
    return ctypes.windll.kernel32.WaitForSingleObject(event, 0) == 0


def signal_show():
    ctypes.windll.kernel32.SetEvent(show_event())


def launch_command():
    pythonw = sys.executable.replace("python.exe", "pythonw.exe")
    return subprocess.list2cmdline([pythonw, str(config.ROOT / "run.pyw")])


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, "JARVIS")
        return True
    except OSError:
        return False


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, "JARVIS", 0, winreg.REG_SZ, launch_command())
        elif autostart_enabled():
            winreg.DeleteValue(key, "JARVIS")
