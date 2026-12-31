"""Windows primitives: SendInput, windows, screen change detection, browser tabs (UIA), Start menu apps."""
import contextlib
import ctypes
import hashlib
import json
import os
import re
import subprocess
import time
from ctypes import wintypes

import psutil
import win32api
import win32con
import win32gui
import win32process

user32 = ctypes.windll.user32
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))     # physical pixels everywhere
except OSError:
    pass


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ["u"]
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(inp):
    if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise OSError("Windows blocked the input (is the target running as administrator?)")


def _key(vk=0, scan=0, flags=0):
    _send(INPUT(type=1, ki=KEYBDINPUT(vk, scan, flags, 0, 0)))


VK = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20,
      "backspace": 0x08, "delete": 0x2E, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF, "nexttrack": 0xB0,
      "prevtrack": 0xB1, "playpause": 0xB3, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
EXTENDED = {0x2E, 0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x5B}


def press(combo):
    codes = [VK.get(k) or (user32.VkKeyScanW(ord(k)) & 0xFF) for k in combo.split("+")]
    # the hardware scan code too: pages that read the physical key (event.code) ignore presses without one
    for vk in codes:
        _key(vk, user32.MapVirtualKeyW(vk, 0), 1 if vk in EXTENDED else 0)
    for vk in reversed(codes):
        _key(vk, user32.MapVirtualKeyW(vk, 0), 2 | (1 if vk in EXTENDED else 0))


def release_modifiers():
    for name in ("ctrl", "alt", "shift", "win"):
        if user32.GetAsyncKeyState(VK[name]) & 0x8000 and name != "win":
            _key(VK[name], flags=2)


def type_text(text, halted):
    """Unicode typing, one character at a time so a stop lands mid-word."""
    for ch in text:
        if halted():
            return False
        if ch == "\n":
            press("shift+enter")
        else:
            data = ch.encode("utf-16-le")
            for i in range(0, len(data), 2):
                unit = int.from_bytes(data[i:i+2], "little")
                _key(scan=unit, flags=4)
                _key(scan=unit, flags=6)
        time.sleep(0.008)
    return True


def wheel(delta):
    _send(INPUT(type=0, mi=MOUSEINPUT(0, 0, delta & 0xFFFFFFFF, 0x0800, 0, 0)))


def _tolerant(read):
    """UIA raises COMError while an app is redrawing; a failed read means "unknown", not a crash."""
    def wrapped(*args):
        import comtypes
        try:
            return read(*args)
        except (OSError, comtypes.COMError):
            return None
    return wrapped


def wheel_delta(pixels, lines=None):
    """Wheel movement for about this many pixels, whatever "lines per notch" the user has set (a notch is 100 px per 3 lines)."""
    if lines is None:
        value = wintypes.UINT(3)
        user32.SystemParametersInfoW(0x68, 0, ctypes.byref(value), 0)      # SPI_GETWHEELSCROLLLINES
        lines = value.value
    return max(1, min(120 * 8, round(120 * pixels * 3 / (100 * max(1, min(lines, 100))))))


pointer = None              # JARVIS's animated cursor, set by the app


def point_at(x, y, kind="left"):
    """Show our pointer travelling to what is about to be clicked."""
    if pointer:
        pointer.point(x, y, kind)


@contextlib.contextmanager
def hidden_pointer():
    """For screenshots that get analysed or saved: ours must not be in them."""
    if not pointer:
        yield
        return
    pointer.conceal()
    try:
        yield
    finally:
        pointer.reveal()


@contextlib.contextmanager
def turbo_pointer():
    """Games: the pointer still shows every move, just much faster."""
    if pointer:
        pointer.turbo += 1
    try:
        yield
    finally:
        if pointer:
            pointer.turbo -= 1


def scroll_hint(direction):
    if pointer:
        pointer.chevrons(*win32api.GetCursorPos(), direction)


def key_hint(combo):
    """A keycap beside the pointer: "Ctrl + T"."""
    if pointer and "+" in combo:
        pointer.keycap(" + ".join(k.title() for k in combo.split("+") if k))


def move(x, y):
    win32api.SetCursorPos((int(x), int(y)))


def click(x, y, button="left", count=1):
    point_at(x, y, "right" if button == "right" else "double" if count == 2 else "left")
    move(x, y)
    for dx in (1, -1):              # real movement: many web apps ignore a press they never saw the pointer arrive for
        _send(INPUT(type=0, mi=MOUSEINPUT(dx, 0, 0, 0x0001, 0, 0)))
    move(x, y)
    time.sleep(0.08)
    down, up = (0x0002, 0x0004) if button == "left" else (0x0008, 0x0010)
    for _ in range(count):
        _send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, down, 0, 0)))
        time.sleep(0.05)            # an instant press is missed by some apps
        _send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, up, 0, 0)))


@_tolerant
def page_text(hwnd):
    """Visible and off-screen text of the page in a browser window."""
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        page = auto.ControlFromHandle(hwnd).DocumentControl(searchDepth=12)
        if not page.Exists(2, 0.2):
            return ""
        pattern = page.GetPattern(auto.PatternId.TextPattern)
        return pattern.DocumentRange.GetText(20000).strip() if pattern else ""


@_tolerant
def name_at(point):
    """What the control under a point calls itself."""
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        control = auto.ControlFromPoint(*point)
        return control.Name if control else ""


def is_empty_desktop(point):
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        control = auto.ControlFromPoint(*point)
        return bool(control) and control.ControlTypeName in ("ListControl", "PaneControl") and \
            win32gui.GetClassName(win32gui.GetAncestor(win32gui.WindowFromPoint(point), 2)) in ("Progman", "WorkerW")


def drag(points, step=0.004):
    """Press at the first point, move through the rest, release. Used for drawing."""
    move(*points[0])
    time.sleep(0.05)
    _send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, 0x0002, 0, 0)))
    try:
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            hops = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / 6))
            for i in range(1, hops + 1):
                move(x0 + (x1 - x0) * i / hops, y0 + (y1 - y0) * i / hops)
                _send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, 0x0001, 0, 0)))     # a move event so the app draws
                time.sleep(step)
    finally:
        _send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, 0x0004, 0, 0)))


def child_rect(hwnd, class_name):
    """(left, top, right, bottom) of the first visible child window of a class, or None."""
    found = []

    def each(child, _):
        if not found and win32gui.IsWindowVisible(child) and win32gui.GetClassName(child) == class_name:
            found.append(win32gui.GetWindowRect(child))

    try:
        win32gui.EnumChildWindows(hwnd, each, None)
    except win32gui.error:
        pass
    return found[0] if found else None


def windows_named(name):
    """Open windows whose program or title matches a spoken name, best first."""
    key = name.lower().replace(" ", "")
    key = PROGRAMS.get(key, key)
    ranked = []
    for hwnd in windows():
        proc, text = process_name(hwnd).removesuffix(".exe"), title(hwnd).lower()
        if key == proc or key == text.replace(" ", ""):
            ranked.append((0, hwnd))
        elif proc.startswith(key) or (len(key) > 3 and key in proc):
            ranked.append((1, hwnd))
        elif text.endswith(name.lower()) or re.search(rf"\b{re.escape(name.lower())}\b", text) and proc + ".exe" not in BROWSERS:
            ranked.append((2, hwnd))
    return [h for _, h in sorted(ranked, key=lambda x: x[0])]


def clipboard_is_private():
    """Password managers mark what they copy so clipboard histories leave it alone."""
    import win32clipboard
    try:
        excluded = win32clipboard.RegisterClipboardFormat("ExcludeClipboardContentFromMonitorProcessing")
        history = win32clipboard.RegisterClipboardFormat("CanIncludeInClipboardHistory")
        if win32clipboard.IsClipboardFormatAvailable(excluded):
            return True
        if not win32clipboard.IsClipboardFormatAvailable(history):
            return False
        win32clipboard.OpenClipboard()
        try:
            value = win32clipboard.GetClipboardData(history)
        finally:
            win32clipboard.CloseClipboard()
        return not value or not any(bytes(value)[:4])
    except Exception:                   # if we can't tell, don't keep it
        return True


def clipboard_has_other_content():
    """Something that isn't text (a picture, copied files) is on the clipboard."""
    import win32clipboard
    text = win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT)
    return not text and win32clipboard.CountClipboardFormats() > 0


@_tolerant
def selected_text():
    """The highlighted text of the focused control, without touching the clipboard."""
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        control = auto.GetFocusedControl()
        pattern = control.GetPattern(auto.PatternId.TextPattern) if control else None
        ranges = pattern.GetSelection() if pattern else []
        return "".join(r.GetText(20000) for r in ranges)


def own_rects():
    """Screen rectangles of JARVIS's visible windows, except the see-through full-screen arrow layer."""
    out, screen = [], win32api.GetSystemMetrics(0) * win32api.GetSystemMetrics(1)

    def each(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and is_own(hwnd) and title(hwnd) != "JARVIS pointer":
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            if 0 < (right - left) * (bottom - top) < screen // 2:
                out.append((left, top, right, bottom))

    win32gui.EnumWindows(each, None)
    return out


MY_WINDOWS = ("JARVIS today", "JARVIS settings", "Study hub", "Welcome to JARVIS")


def close_mine(only=0):
    """Close JARVIS's own settings or study windows (just `only`, if given). Returns how many."""
    found = []

    def each(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and is_own(hwnd) and title(hwnd).startswith(MY_WINDOWS) and only in (0, hwnd):
            found.append(hwnd)

    win32gui.EnumWindows(each, None)
    for hwnd in found:
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
    return len(found)


def uncover(hwnd, point):
    """True if a click at point reaches hwnd. Our own cards are hidden out of the way first."""
    for _ in range(3):
        top = win32gui.GetAncestor(win32gui.WindowFromPoint(point), 2)
        if not is_own(top):
            break
        win32gui.ShowWindow(top, win32con.SW_HIDE)
        time.sleep(0.05)
    return top == hwnd or win32process.GetWindowThreadProcessId(top)[1] == win32process.GetWindowThreadProcessId(hwnd)[1]


def area_hash(x, y, half=220):
    """Pixels around a click, so a video playing elsewhere doesn't count as a change."""
    import mss
    with mss.mss() as s:
        shot = s.grab({"left": x - half, "top": y - half, "width": 2 * half, "height": 2 * half})
    return hashlib.md5(shot.bgra).hexdigest()


def window_image(hwnd, hide=True):
    """(PIL image, (x, y, w, h)) of the on-screen part of a window."""
    import mss
    from PIL import Image
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    with hidden_pointer() if hide else contextlib.nullcontext(), mss.mss() as s:
        v = s.monitors[0]
        left, top = max(left, v["left"]), max(top, v["top"])
        right, bottom = min(right, v["left"] + v["width"]), min(bottom, v["top"] + v["height"])
        shot = s.grab({"left": left, "top": top, "width": max(1, right - left), "height": max(1, bottom - top)})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX"), (left, top, shot.width, shot.height)


def data_url(image, width=1280):
    import base64
    import io
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


@_tolerant
def focused_name():
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        control = auto.GetFocusedControl()
        return f"{control.ControlTypeName.removesuffix('Control').lower()}: {control.Name[:60]}" if control else ""


def address_bar(hwnd):
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        box = auto.ControlFromHandle(hwnd).EditControl(searchDepth=12, RegexName=r"(?i).*address.*")
        if not box.Exists(0.3, 0.1):
            return ""
        pattern = box.GetPattern(auto.PatternId.ValuePattern)
        return pattern.Value if pattern else ""


def get_volume():
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    return AudioUtilities.GetSpeakers().EndpointVolume.GetMasterVolumeLevelScalar()


def _speakers():
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    return AudioUtilities.GetSpeakers().EndpointVolume


def set_mute(on):
    _speakers().SetMute(int(on), None)


def get_mute():
    return bool(_speakers().GetMute())


def set_volume(fraction, processes=()):
    """Master volume, or only the sessions of the named processes. Returns the level read back, or None."""
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    if not processes:
        endpoint = AudioUtilities.GetSpeakers().EndpointVolume
        endpoint.SetMasterVolumeLevelScalar(fraction, None)
        return endpoint.GetMasterVolumeLevelScalar()
    level = None
    for session in AudioUtilities.GetAllSessions():
        if session.Process and session.Process.name().lower() in processes:
            session.SimpleAudioVolume.SetMasterVolume(fraction, None)
            level = session.SimpleAudioVolume.GetMasterVolume()
    return level


def is_chromium(hwnd):
    """Chromium-based windows (browsers, Electron apps, Spotify) share this window class."""
    try:
        return win32gui.GetClassName(hwnd).startswith("Chrome_WidgetWin")
    except win32gui.error:
        return False


def process_name(hwnd):
    try:
        return psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower()
    except (psutil.Error, OSError):
        return ""


INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")       # Edge puts one inside its own name
# spoken names that differ from the program's file name
PROGRAMS = {"microsoftedge": "msedge", "edge": "msedge", "googlechrome": "chrome", "vscode": "code", "visualstudiocode": "code",
            "fileexplorer": "explorer", "files": "explorer", "word": "winword", "powerpoint": "powerpnt", "paint": "mspaint",
            "terminal": "windowsterminal", "taskmanager": "taskmgr", "vlcmediaplayer": "vlc"}


def title(hwnd):
    return INVISIBLE.sub("", win32gui.GetWindowText(hwnd))


def is_own(hwnd):
    return win32process.GetWindowThreadProcessId(hwnd)[1] == os.getpid()


def foreground():
    return win32gui.GetForegroundWindow()


def windows():
    """Visible top-level app windows, excluding ours."""
    found = []

    def each(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or not title(hwnd) or is_own(hwnd):
            return
        if win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW:
            return
        cloaked = ctypes.c_int()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
        if not cloaked.value and title(hwnd) != "Program Manager":
            found.append(hwnd)

    win32gui.EnumWindows(each, None)
    return found


def focus(hwnd):
    """Bring a window forward without pressing keys in the app you're using (an Alt tap can open its menu)."""
    if not win32gui.IsWindow(hwnd):
        return False
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    if foreground() == hwnd:
        return True

    def attempt():
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            pass
        return wait_for(lambda: foreground() == hwnd, 0.4, step=0.03)

    _send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, 0x0001, 0, 0)))      # an empty mouse move: we produced the last input
    if attempt():
        return True
    kernel32 = ctypes.windll.kernel32
    mine, theirs = kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(foreground(), None)
    attached = theirs and mine != theirs and user32.AttachThreadInput(mine, theirs, True)
    try:
        user32.BringWindowToTop(hwnd)
        if attempt():
            return True
    finally:
        if attached:
            user32.AttachThreadInput(mine, theirs, False)
    _key(VK["alt"])                                                   # last resort
    _key(VK["alt"], flags=2)
    return bool(attempt())


def wait_for(check, seconds, halted=lambda: False, step=0.1):
    end = time.monotonic() + seconds
    while True:
        value = check()
        if value or halted() or time.monotonic() > end:
            return value
        time.sleep(step)


def snapshot(hwnd):
    """Coarse hash of a window's pixels, for change detection."""
    import mss
    from PIL import Image
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    with mss.mss() as s:
        shot = s.grab({"left": left, "top": top, "width": max(1, right - left), "height": max(1, bottom - top)})
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX").convert("L").resize((160, 90))
    return hashlib.md5(img.tobytes()).hexdigest()


def screenshot_to_clipboard():
    import io

    import mss
    import win32clipboard
    from PIL import Image
    with hidden_pointer(), mss.mss() as s:
        shot = s.grab(s.monitors[1])
    out = io.BytesIO()
    Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX").save(out, "BMP")
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_DIB, out.getvalue()[14:])
    finally:
        win32clipboard.CloseClipboard()


def set_cursor_over(hwnd):
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    win32api.SetCursorPos(((left + right) // 2, (top + bottom) // 2))


def start_apps():
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                         capture_output=True, encoding="utf-8", errors="replace", creationflags=0x08000000, timeout=30).stdout
    items = json.loads(out or "[]")
    return {a["Name"]: a["AppID"] for a in (items if isinstance(items, list) else [items])}


BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe"}


def tabs(hwnd):
    """[(name, control)] for a browser window, in strip order. Page content is not searched."""
    import comtypes
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        found = []

        def walk(control, depth):
            if depth > 12:
                return
            for child in control.GetChildren():
                kind = child.ControlTypeName
                if kind == "TabItemControl":
                    found.append((child.Name, child))
                elif kind != "DocumentControl":
                    walk(child, depth + 1)

        for attempt in range(4):
            try:
                walk(auto.ControlFromHandle(hwnd), 0)
                return found
            except (OSError, comtypes.COMError):   # COMError: the tree changed while we walked it
                if attempt == 3:
                    raise
                found.clear()
                time.sleep(0.25)


def select_tab(control):
    """Known gap: keyboard focus stays on the tab strip afterwards (see STATUS.md)."""
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        pattern = control.GetPattern(auto.PatternId.SelectionItemPattern)
        if pattern:
            pattern.Select()
        else:
            control.Click(simulateMove=False)


@_tolerant
def focused_text():
    """Text of the focused control, or None when it cannot be read or is a password field."""
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        control = auto.GetFocusedControl()
        if not control or control.Element.CurrentIsPassword:
            return None
        for pid in (auto.PatternId.ValuePattern, auto.PatternId.TextPattern):
            pattern = control.GetPattern(pid)
            if pattern:
                value = pattern.Value if pid == auto.PatternId.ValuePattern else pattern.DocumentRange.GetText(20000)
                if value:
                    return value
        return None


def focused_is_password():
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        control = auto.GetFocusedControl()
        return bool(control and control.Element.CurrentIsPassword)
