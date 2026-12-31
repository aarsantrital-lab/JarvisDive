"""The notch as a Dynamic Island: it morphs on springs, shows live activities (timers, stopwatch, pomodoro, music,
charging) and the volume while it changes, and opens into controls when the pointer rests on it.

It stays click-through until it is open, so the browser tabs under it keep working. The window is only ever as big
as what is drawn, because our own window rectangles are ignored by screen reading."""
import ctypes
import logging
import math
import re
import threading
import time

import psutil
import win32gui
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen

from . import config, theme, winio
from .features import clock
from .notch import Overlay, content_width, font, paint_notch, shell_rect, SIZES

log = logging.getLogger("island")
PILL = {"classic": (0, 40), "pill": (8, 38), "bar": (14, 42), "dot": (8, 36), "pixel": (0, 40)}      # y, height
CARD_W, ROW, QUICK = 400, 60, 46
DWELL, LINGER = 0.3, 0.5
HUD_SECONDS, HUD_W = 1.5, 108        # the volume HUD: how long, and the width of its speaker and bar


class Spring:
    """A damped spring that keeps its velocity when the target changes, so a morph can be turned round mid-way."""

    def __init__(self, value=0.0, response=0.36, damping=0.82):
        self.value = self.target = value
        self.speed = 0.0
        self.k = (2 * math.pi / response) ** 2
        self.c = 2 * damping * math.sqrt(self.k)

    def step(self, dt):
        for _ in range(max(1, int(dt / 0.008))):
            h = dt / max(1, int(dt / 0.008))
            self.speed += (self.k * (self.target - self.value) - self.c * self.speed) * h
            self.value += self.speed * h
        if self.settled():
            self.value, self.speed = self.target, 0.0

    def settled(self):
        return abs(self.target - self.value) < 0.002 * max(1, abs(self.target)) and abs(self.speed) < 0.02 * max(1, abs(self.target))

    def snap(self):
        self.value, self.speed = self.target, 0.0


def music_title(title, app):
    """A window title -> the track, or "" when that window isn't playing anything nameable."""
    if app == "spotify.exe":
        return title if " - " in title else ""
    if " - YouTube" not in title:
        return ""
    return re.sub(r"^\(\d+\)\s*", "", title.split(" - YouTube")[0]).strip()


_LENGTHS = {}           # a timer's "made" -> (full length, "at", seconds left while paused)


def timer_length(r, left):
    """What a full ring stands for. Pausing and resuming rewrite "at", so the length is remembered from before."""
    made, at, paused = r.get("made"), r["at"], "left" in r
    length, was_at, was_left = _LENGTHS.get(made) or ((left, at, left) if paused else (at - made, at, None))
    if paused and was_left is not None:
        length += left - was_left                   # "+1" while paused
    elif not paused and was_left is None:
        length += at - was_at                       # "+1" while running
    _LENGTHS[made] = (length, at, left if paused else None)
    return max(1.0, length, left)


def activities(executor, media, playing):
    """What is going on now, most urgent first. Each is a dict the island can draw and control."""
    now, out = time.time(), []
    if r := getattr(executor, "ringing", None):
        out.append({"kind": "ring", "id": r.get("made"), "title": r["text"], "big": "Time's up", "short": "\u23f0 Time's up",
                    "fraction": 1.0, "buttons": [("Stop", "stop"), ("Snooze", "snooze")]})
    for r in clock.countdowns()[:3]:
        made, left, paused = r.get("made"), max(0, clock.remaining(r, now)), "left" in r
        total = timer_length(r, left)
        out.append({"kind": "timer", "id": made, "title": r["text"] + (" (paused)" if paused else ""), "big": clock.span(left),
                    "short": f"\u23f1 {clock.span(left)}", "fraction": left / total,
                    "buttons": [("play" if paused else "pause", "pause"), ("+1", "more"), ("close", "cancel")]})
    pomodoro = getattr(executor, "pomodoro", None)
    if pomodoro and pomodoro.phase != "idle":
        left = pomodoro.left()
        name = f"{pomodoro.phase.title()} {pomodoro.subject}".strip()
        out.append({"kind": "pomodoro", "id": 0, "title": name + ("" if pomodoro.running else " (paused)"), "big": clock.span(left),
                    "short": f"{pomodoro.phase.title()} {clock.span(left)}", "fraction": left / max(1, pomodoro.total),
                    "buttons": [("pause" if pomodoro.running else "play", "toggle"), ("next", "skip"), ("close", "stop")]})
    watch = config.read_json("stopwatch.json", {"since": 0, "total": 0})
    since = watch["since"]
    if since or watch["total"]:
        spent = clock.span(int(watch["total"] + (now - since if since else 0)))
        out.append({"kind": "watch", "id": 0, "title": "Stopwatch" if since else "Stopwatch (stopped)", "big": spent,
                    "short": f"\u23f1 {spent}" if since else "", "fraction": None,
                    "buttons": [("pause" if since else "play", "stop" if since else "start"), ("close", "reset")]})
    if media:
        source, title = media
        out.append({"kind": "media", "id": 0, "title": source, "big": title, "short": title if playing else "", "fraction": None,
                    "buttons": [("previous", "prevtrack"), ("pause" if playing else "play", "playpause"), ("next", "nexttrack")]})
    return out


def press(executor, item, command):
    """A button on an activity."""
    kind = item["kind"]
    if kind == "ring":
        executor.do_ring(command)
    elif kind == "watch":
        executor.do_stopwatch(command)
    elif kind == "media":
        winio.press(command)
    elif kind == "pomodoro":
        p = executor.pomodoro
        {"toggle": p.pause if p.running else p.resume, "skip": p.skip, "stop": p.stop}[command]()
    else:
        with clock.LOCK:
            items = clock.read()
            for r in [r for r in items if r.get("made") == item["id"]]:
                if command == "cancel":
                    items.remove(r)
                elif command == "more":
                    r["left" if "left" in r else "at"] += 60
                elif "left" in r:
                    r["at"] = time.time() + r.pop("left")
                else:
                    r["left"], r["at"] = clock.remaining(r), clock.PAUSED
            clock.write(items)


def read_volume():
    """The master volume, 0..1, and 0 while muted. Like winio.get_volume, but that also reads every property of the
    device and costs about 27 ms of CPU a call: too much for three polls a second. This costs about 0.3 ms."""
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    speakers = AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(0, 1)       # playback, multimedia
    face = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
    return 0.0 if face.GetMute() else face.GetMasterVolumeLevelScalar()


def hud_width(style):
    """Unscaled width of the pill while it shows the volume."""
    return content_width(style, "", False) + 9 + HUD_W + (16 if style == "dot" else 0)


def paint_volume(p, x, cy, level, shown, colour, square=False):
    """A speaker and a level bar, HUD_W wide from x, centred on cy. `shown` is the bar's animated level."""
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(colour)
    speaker = QPainterPath(QPointF(x, cy - 2.5))
    for dx, dy in ((3, -2.5), (7.5, -6.5), (7.5, 6.5), (3, 2.5), (0, 2.5)):
        speaker.lineTo(x + dx, cy + dy)
    speaker.closeSubpath()
    p.drawPath(speaker)
    p.setPen(QPen(colour, 1.5, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    if level <= 0:                                          # silent: a cross where the waves were
        for dy in (-3, 3):
            p.drawLine(QPointF(x + 10.5, cy - dy), QPointF(x + 16.5, cy + dy))
    for i, r in enumerate((3, 6, 9)):
        if level > i / 3:
            p.drawArc(QRectF(x + 8 - r, cy - r, 2 * r, 2 * r), -48 * 16, 96 * 16)
    bar = QRectF(x + 25, cy - 3, HUD_W - 25, 6)
    radius = 0 if square else 3
    p.setPen(Qt.NoPen)
    p.setBrush(theme.alpha(colour, 60))
    p.drawRoundedRect(bar, radius, radius)
    if shown > 0.005:
        bar.setWidth(max(bar.height(), bar.width() * min(1.0, shown)))
        p.setBrush(colour)
        p.drawRoundedRect(bar, radius, radius)
    p.restore()


class Island(Overlay):
    def __init__(self):
        super().__init__(False)
        self.click_through = True                   # until it opens
        self.label, self.waveform, self.acting = "", False, False
        self.executor, self.actions = None, []      # set by the app
        self.blocked = lambda: False                # a question card or number badges are up
        self.media, self.playing, self.flash = None, False, ("", 0.0)
        self.items, self.buttons = [], []
        self.armed, self.covered = True, False
        self.width_now = Spring(damping=0.8)
        self.open = Spring(0.0, response=0.34, damping=0.84)
        self.expanded, self.since_hover, self.since_left = False, 0.0, 0.0
        self.asked, self.peek_until = None, 0.0     # a peek waiting its turn: (seconds, give up at)
        self.level, self.hud_until = None, 0.0      # system volume 0..1, and until when the pill shows it
        self.level_now = Spring(response=0.28, damping=1.0)
        self.battery = None                         # (percent, plugged in), from the watch thread
        self.over = None                            # the button under the pointer
        self.setMouseTracking(True)
        self.pressed, self.state, self.last_tick, self.polled = None, None, time.monotonic(), 0.0
        self.timer = QTimer(self, timeout=self.tick)
        self.place()
        self.timer.start(33)

    # what to show
    def view(self):
        """(label, waveform, acting) of the pill: JARVIS's own state wins, then a live activity."""
        if self.flash[0] and time.monotonic() < self.flash[1] and not self.acting:
            return self.flash[0], False, False
        live = next((a["short"] for a in self.items if a["short"] and not (self.covered and a["kind"] == "media")), "")
        if live and not self.acting and self.label in ("", "Listening"):
            media = next(a for a in self.items if a["short"] == live)["kind"] == "media"
            return (live if len(live) <= 30 else live[:29] + "\u2026"), self.waveform or media, False
        return self.label, self.waveform, self.acting

    def place(self):
        self.width_now.value = self.width_now.target = 0.0
        self.state = None
        self.tick()

    def say(self, text, seconds=3):
        self.flash = (text, time.monotonic() + seconds)

    def heard_volume(self, level):
        """A reading of the system volume. A change shows the HUD; the first reading is only remembered."""
        if level is not None:
            level = round(max(0.0, min(1.0, level)), 2)
            if self.level is not None and level != self.level:
                self.hud_until = time.monotonic() + HUD_SECONDS
        self.level = level

    def hud(self):
        """The volume the pill is showing right now, or None."""
        level = self.level
        return level if level is not None and time.monotonic() < self.hud_until else None

    # geometry, all in screen coordinates
    def rects(self):
        look = theme.look()
        style, s = look["notch"], SIZES[look["size"]]
        screen = QGuiApplication.primaryScreen()
        base = shell_rect(style, look["size"], screen.geometry(), screen.availableGeometry())
        top, height = PILL[style]
        width = max(1.0, self.width_now.value) * s
        x = base.right() + 1 - width - 10 * s if style == "dot" else base.center().x() - width / 2
        pill = QRectF(x, base.y() + top * s, width, height * s)
        t = self.open.value
        rows = len(self.items) * ROW + (QUICK if self.actions else 0) + 8
        w = pill.width() + (CARD_W * s - pill.width()) * t
        h = pill.height() + rows * s * max(0.0, t)
        left = pill.right() - w if style == "dot" else pill.center().x() - w / 2
        card = QRectF(left, pill.bottom() - h if style == "bar" else pill.y(), w, h)
        bubble = None
        second = [a for a in self.items if a["short"]][1:2]
        if second and t < 0.05 and not self.acting and not (self.covered and second[0]["kind"] == "media"):
            bx = pill.left() - 42 * s if style == "dot" else pill.right() + 8 * s       # "dot" sits at the screen's edge
            bubble = QRectF(bx, pill.y() + (pill.height() - 34 * s) / 2 - (3 * s if style == "classic" else 0), 34 * s, 34 * s)
        return base, pill, card, bubble, s, style

    def fullscreen(self):
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd or win32gui.GetClassName(hwnd) in ("Progman", "WorkerW"):
            return False
        if win32gui.GetWindowLong(hwnd, -16) & 0x00C00000 == 0x00C00000:      # has a title bar: maximised, not full screen
            return False
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        size = ctypes.windll.user32.GetSystemMetrics
        return left <= 0 and top <= 0 and right >= size(0) and bottom >= size(1)

    def peek(self, seconds=6):
        """Open the card without the pointer (a voice command). It waits while JARVIS is still acting or asking, then
        stays for `seconds`, or for as long as the pointer is on it."""
        self.asked = (seconds, time.monotonic() + seconds)

    def hover(self, now, pill, card):
        cursor = QPointF(QCursor.pos())
        blocked = self.acting or self.blocked()
        if self.asked and (now > self.asked[1] or not blocked):
            (seconds, give_up), self.asked = self.asked, None
            if now <= give_up and not self.fullscreen():
                self.expanded, self.since_left, self.peek_until = True, now, now + seconds
        if self.expanded:
            if card.adjusted(-14, -14, 14, 14).contains(cursor) and not blocked:
                self.since_left = now
            elif blocked or (now >= self.peek_until and now - self.since_left > LINGER):
                self.expanded, self.since_hover, self.peek_until = False, 0.0, 0.0
        elif not pill.contains(cursor):
            self.since_hover, self.armed = 0.0, self.armed or not self.acting
        elif self.executor and self.armed and not self.acting and not self.blocked() \
                and not ctypes.windll.user32.GetAsyncKeyState(1) & 0x8000:      # not while dragging
            self.since_hover = self.since_hover or now
            if now - self.since_hover > DWELL and not self.fullscreen():
                self.expanded, self.since_left = True, now
        else:
            self.since_hover = 0.0

    def set_click_through(self, on):
        if on == self.click_through:
            return
        self.click_through = on
        if on:
            self.point_at(None)             # a click-through window gets no leave event
        user32, hwnd = ctypes.windll.user32, int(self.winId())
        style = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, style | 0x20 | 0x80000 if on else style & ~0x20)

    def tick(self):
        now = time.monotonic()
        dt, self.last_tick = min(0.05, now - self.last_tick), now
        if now - self.polled > 0.2:
            self.polled = now
            try:
                self.items = activities(self.executor, self.media, self.playing) if self.executor else []
                self.covered = bool(self.media) and self.fullscreen()
            except Exception:                       # a bad data file must not stop the notch
                log.warning("activities failed", exc_info=True)
                self.items = []
        look = theme.look()
        if self.isVisible() and not win32gui.IsWindowVisible(int(self.winId())):
            self.expanded = False
            self.set_click_through(True)
            self.hide()
            self.show()
        label, waveform, acting = self.view()
        level = self.hud()
        self.width_now.target = content_width(look["notch"], label, waveform) if level is None else hud_width(look["notch"])
        self.level_now.target = self.level or 0.0
        if level is None:
            self.level_now.snap()           # so the bar slides from the old level when the HUD appears
        _, pill, card, _, _, _ = self.rects()
        self.hover(now, pill, card)
        self.open.target = 1.0 if self.expanded else 0.0
        for spring in (self.width_now, self.open, self.level_now):
            spring.step(dt) if look["motion"] else spring.snap()
        self.set_click_through(not (self.expanded and self.open.value > 0.6))
        base, pill, card, bubble, _, _ = self.rects()
        area = card.united(pill).adjusted(-10, -8, 10, 10)
        if bubble:
            area = area.united(bubble.adjusted(-4, -4, 4, 4))
        target = area.toAlignedRect()
        if look["notch"] == "classic" or look["notch"] == "pixel":
            target.setTop(max(target.top(), base.y()))
        if self.geometry() != target:
            self.setGeometry(target)
        moving = not (self.width_now.settled() and self.open.settled() and self.level_now.settled())
        busy = moving or (waveform or acting or self.expanded) and look["motion"]
        state = (label, waveform, acting, round(self.width_now.value), round(self.open.value, 3), self.pressed, self.over,
                 tuple((a["kind"], a["big"], a["title"], str(a["buttons"])) for a in self.items), look["notch"], look["palette"],
                 level, round(self.level_now.value, 3), self.covered,
                 (time.strftime("%H:%M"), self.battery) if self.expanded else None)
        if busy or state != self.state:
            self.state = state
            self.update()
        interval = 16 if moving else 33 if busy else 80
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)

    # painting
    def skin(self, style, colours):
        if style == "classic":
            return QColor("#000"), QColor("white"), QColor(255, 255, 255, 22)
        if style == "pixel":
            ink, paper = QColor("#1B1020"), QColor("#FFF4E6")
            return (ink, paper, paper) if colours.dark else (paper, QColor("#221628"), ink)
        return theme.alpha(colours.surface, 248), colours.text, theme.alpha(colours.leaf, 190)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        look, colours = theme.look(), theme.current()
        base, pill, card, bubble, s, style = self.rects()
        origin = self.geometry().topLeft()
        p.translate(-origin.x(), -origin.y())
        t = max(0.0, min(1.0, self.open.value))
        fill, text, edge = self.skin(style, colours)
        label, waveform, acting = self.view()
        if t > 0.01:
            radius = 4 if style == "pixel" else pill.height() / 2 + (26 * s - pill.height() / 2) * t
            box = QRectF(card)
            if style == "classic":
                box.setTop(card.top() - radius)             # square at the screen edge, round below
            shape = QPainterPath()
            shape.addRoundedRect(box, radius, radius)
            p.setPen(Qt.NoPen)
            for i in range(1, 7):                           # soft shadow
                p.setBrush(QColor(0, 0, 0, int(9 * t)))
                p.drawRoundedRect(box.adjusted(-i, -i + 3, i, i + 3), radius + i, radius + i)
            p.fillPath(shape, fill)
            p.setPen(QPen(edge, 3 if style == "pixel" else 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(shape)
        p.save()
        p.translate(base.x(), base.y())
        p.scale(s, s)
        width = max(1.0, self.width_now.value)
        level = self.hud()
        square = style == "pixel"
        if t < 0.5:
            if level is None:
                paint_notch(p, look, colours, base.width() / s, width, label, waveform, acting, time.monotonic())
            else:           # an invisible label puts the dot on the left; the speaker and bar take the label's place
                paint_notch(p, look, colours, base.width() / s, width, "\u200b", False, False, time.monotonic())
                top, height = PILL[style]
                x = base.width() / s - width - 10 if style == "dot" else (base.width() / s - width) / 2
                cy = top + 10 + (height - 23) / 2 if style == "classic" else top + height / 2
                p.setClipRect(QRectF(x, top, width - 8, height))        # nothing spills out while it widens
                paint_volume(p, x + (18 if style == "dot" else 38) + 13, cy, level, self.level_now.value, text, square)
        else:                                               # open: the pill's contents sit straight on the card
            p.setOpacity((t - 0.5) * 2)
            top, height = PILL[style]
            left, right = (card.left() - base.x()) / s + 18, (card.right() - base.x()) / s - 18
            line = QRectF(left, top + 2, right - left, height - 4)
            if level is None:
                self.paint_header(p, line, text, colours)
            else:
                paint_volume(p, line.center().x() - HUD_W / 2, line.center().y(), level, self.level_now.value, text, square)
        p.restore()
        if bubble:
            self.paint_bubble(p, bubble, [a for a in self.items if a["short"]][1], fill, edge, colours, s)
        self.buttons = []
        if t > 0.05:
            p.setOpacity(t * t)
            clip = QPainterPath()
            clip.addRect(card)
            p.setClipPath(clip)
            self.paint_rows(p, pill, card, text, colours, s, style, origin)

    def paint_header(self, p, line, text, colours):
        """The open card's top line: what JARVIS is saying, otherwise the time, date and battery."""
        flashing = self.flash[0] and time.monotonic() < self.flash[1] and not self.acting
        if said := self.flash[0] if flashing else self.label:
            p.setPen(text)
            p.setFont(font(13, True))
            p.drawText(line, Qt.AlignCenter, p.fontMetrics().elidedText(said, Qt.ElideRight, int(line.width())))
            return
        left = Qt.AlignLeft | Qt.AlignVCenter
        now = clock.clock_time(time.time())
        p.setPen(text)
        p.setFont(font(13, True))
        p.drawText(line, left, now)
        after = p.fontMetrics().horizontalAdvance(now) + 8
        p.setPen(theme.alpha(text, 150))
        p.setFont(font(12))
        p.drawText(line.adjusted(after, 0, 0, 0), left, time.strftime("%a %#d %b"))
        if not self.battery:
            return
        percent, plugged = self.battery
        cell = QRectF(line.right() - 22, line.center().y() - 5.5, 19, 11)
        p.drawText(line.adjusted(0, 0, -28, 0), Qt.AlignRight | Qt.AlignVCenter, f"{percent}%")
        p.setPen(QPen(theme.alpha(text, 110), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(cell, 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.alpha(text, 110))
        p.drawRoundedRect(QRectF(cell.right() + 1.5, cell.center().y() - 2, 2, 4), 1, 1)
        p.setBrush(colours.leaf if plugged else QColor("#FF453A") if percent <= 20 else text)
        p.drawRoundedRect(QRectF(cell.x() + 2, cell.y() + 2, max(1.5, (cell.width() - 4) * percent / 100), cell.height() - 4), 1.5, 1.5)

    def paint_bubble(self, p, rect, item, fill, edge, colours, s):
        p.setPen(QPen(edge, 1.2))
        p.setBrush(fill)
        p.drawEllipse(rect)
        inner = rect.adjusted(7 * s, 7 * s, -7 * s, -7 * s)
        if item["kind"] == "media":
            p.setPen(Qt.NoPen)
            p.setBrush(colours.leaf)
            moving = self.playing and theme.look()["motion"]
            for i in range(4):
                beat = 0.45 + 0.5 * abs(math.sin(time.monotonic() * 4 + i * 1.3)) if moving else (0.4, 0.7, 0.5, 0.8)[i]
                h = inner.height() * beat
                p.drawRoundedRect(QRectF(inner.x() + i * inner.width() / 4, inner.center().y() - h / 2, inner.width() / 7, h), 1.5, 1.5)
        else:
            self.ring(p, inner, item["fraction"], colours, 3 * s)

    def ring(self, p, rect, fraction, colours, width):
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(128, 128, 128, 80), width, Qt.SolidLine, Qt.RoundCap))
        p.drawEllipse(rect)
        p.setPen(QPen(colours.accent, width, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, 90 * 16, int(-360 * 16 * (1.0 if fraction is None else max(0.0, min(1.0, fraction)))))

    def paint_rows(self, p, pill, card, text, colours, s, style, origin):
        muted = theme.alpha(text, 150)
        x, w = card.x() + 18 * s, card.width() - 36 * s
        y = card.y() + (6 * s if style == "bar" else pill.height() + 2 * s)
        radius = 3 if style == "pixel" else 15 * s
        for item in self.items:
            icon = QRectF(x, y + 12 * s, 34 * s, 34 * s)
            if item["kind"] == "media":
                self.paint_bubble(p, icon, item, QColor(128, 128, 128, 30), Qt.transparent, colours, s)
            else:
                self.ring(p, icon.adjusted(3 * s, 3 * s, -3 * s, -3 * s), item["fraction"], colours, 3.5 * s)
            buttons = item["buttons"]
            sizes = [62 * s if len(name) > 5 and name in ("Stop", "Snooze") else 30 * s for name, _ in buttons]
            sizes = [max(size, 56 * s) if name in ("Stop", "Snooze") else size for size, (name, _) in zip(sizes, buttons)]
            bx = x + w - sum(sizes) - 6 * s * (len(sizes) - 1)
            words = QRectF(icon.right() + 12 * s, y + 8 * s, bx - icon.right() - 20 * s, 18 * s)
            media = item["kind"] == "media"
            p.setPen(muted)
            p.setFont(font(round(11 * s)))
            p.drawText(words, Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(item["title"], Qt.ElideRight, int(words.width())))
            p.setPen(text)
            p.setFont(font(round((13 if media else 22) * s), True))
            big = words.translated(0, 20 * s).adjusted(0, -2, 0, 10 * s)
            p.drawText(big, Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(item["big"], Qt.ElideRight, int(big.width())))
            for (name, command), size in zip(buttons, sizes):
                button = QRectF(bx, y + 15 * s, size, 30 * s)
                key = (item["kind"], item["id"], command)
                self.paint_button(p, button, name, text, colours, s, radius, key)
                self.buttons.append((button.translated(-origin), item, command, key))
                bx += size + 6 * s
            y += ROW * s
        if self.actions:
            size = (w - 6 * s * (len(self.actions) - 1)) / len(self.actions)
            for i, (name, run) in enumerate(self.actions):
                button = QRectF(x + i * (size + 6 * s), y + 6 * s, size, 30 * s)
                key = ("action", i, name)
                self.paint_button(p, button, name, text, colours, s, radius, key)
                self.buttons.append((button.translated(-origin), None, run, key))

    def paint_button(self, p, rect, name, text, colours, s, radius, key):
        down = self.pressed == key
        p.setPen(Qt.NoPen)
        p.setBrush(theme.alpha(colours.leaf, 150) if down else theme.alpha(text, 58 if self.over == key else 30))
        p.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5) if down else rect, radius, radius)
        p.setBrush(text)
        c, u = rect.center(), 5 * s

        def triangle(x, direction):
            path = QPainterPath(QPointF(x - u * 0.7 * direction, c.y() - u))
            path.lineTo(x + u * 0.8 * direction, c.y())
            path.lineTo(x - u * 0.7 * direction, c.y() + u)
            path.closeSubpath()
            p.drawPath(path)
        if name == "play":
            triangle(c.x() + 1, 1)
        elif name == "pause":
            for dx in (-u * 0.8, u * 0.25):
                p.drawRoundedRect(QRectF(c.x() + dx, c.y() - u, u * 0.55, 2 * u), 1, 1)
        elif name in ("next", "previous"):
            d = 1 if name == "next" else -1
            triangle(c.x() - u * 0.5 * d, d)
            p.drawRect(QRectF(c.x() + u * 0.7 * d - 1, c.y() - u, 2, 2 * u))
        elif name == "close":
            p.setPen(QPen(text, 1.8 * s, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(c.x() - u * 0.7, c.y() - u * 0.7), QPointF(c.x() + u * 0.7, c.y() + u * 0.7))
            p.drawLine(QPointF(c.x() - u * 0.7, c.y() + u * 0.7), QPointF(c.x() + u * 0.7, c.y() - u * 0.7))
        else:
            p.setPen(text)
            p.setFont(font(round(12 * s), True))
            p.drawText(rect, Qt.AlignCenter, p.fontMetrics().elidedText(name, Qt.ElideRight, int(rect.width() - 8 * s)))

    def button_at(self, pos):
        return next((button for button in self.buttons if button[0].contains(pos)), None)

    def point_at(self, key):
        """Highlight the button under the pointer and show the hand cursor over it."""
        if key == self.over:
            return
        self.over = key
        if key:
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.unsetCursor()
        self.update()

    def mouseMoveEvent(self, event):
        button = self.button_at(event.position())
        self.point_at(button[3] if button else None)

    def leaveEvent(self, _):
        self.point_at(None)

    def mousePressEvent(self, event):
        button = self.button_at(event.position()) if event.button() == Qt.LeftButton else None
        if not button:
            return
        _, item, command, self.pressed = button
        self.repaint()                  # show the press before the action runs, however slow that is
        try:
            press(self.executor, item, command) if item else command()
        except Exception:
            log.exception("island button")
        self.polled = 0.0
        QTimer.singleShot(150, self.released)

    def released(self):
        self.pressed, self.polled = None, 0.0
        self.update()

    # things only the machine can tell us, off the UI thread
    def watch(self):
        threading.Thread(target=self._watch, daemon=True, name="island").start()

    def _watch(self):
        import comtypes
        from .audio import others_playing
        comtypes.CoInitialize()
        plugged, heard, slow = None, 0.0, 0.0
        while True:
            try:
                self.heard_volume(read_volume())
            except Exception:                       # no speaker: forget the level, so plugging one in shows nothing
                self.heard_volume(None)
                log.debug("volume read failed", exc_info=True)
            if time.monotonic() < slow:
                time.sleep(0.3)
                continue
            slow = time.monotonic() + 1.5
            try:
                sound = others_playing()
                found = None
                for hwnd in winio.windows():
                    app = winio.process_name(hwnd)
                    if app == "spotify.exe" or app in winio.BROWSERS:
                        if title := music_title(winio.title(hwnd), app):
                            found = ("Spotify" if app == "spotify.exe" else "YouTube", title)
                            break
                if found and sound:
                    heard = time.monotonic()
                self.playing = bool(found and sound)
                self.media = found if found and time.monotonic() - heard < 60 else None      # paused: stays a minute
                battery = psutil.sensors_battery()
                self.battery = (round(battery.percent), bool(battery.power_plugged)) if battery else None
                if battery:
                    if plugged is False and battery.power_plugged:
                        self.say(f"\u26a1 Charging {battery.percent:.0f}%")
                    plugged = battery.power_plugged
            except Exception:
                log.debug("island watch failed", exc_info=True)
            time.sleep(0.3)
