"""The settings window's controls, drawn after PetalPilot: glass cards, pill selectors, switches, swatches."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QVBoxLayout, QWidget

from . import decor, theme
from .cursor import draw_pointer, path as arc
from .notch import content_width, paint_notch


def font(px, weight=400):
    f = QFont("Segoe UI")
    f.setPixelSize(int(px))
    f.setWeight(QFont.Weight(weight))
    return f


def logo(p, rect, colours):
    """A six-lobed glass orb with a small pointer in it."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    c, w = rect.center(), min(rect.width(), rect.height())
    shape = QPainterPath()
    for i in range(73):
        a = 2 * math.pi * i / 72
        r = w * (0.463 - 0.037 * math.cos(6 * a))
        point = QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a))
        shape.moveTo(point) if i == 0 else shape.lineTo(point)
    fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
    for at, colour in ((0, colours.mist), (0.35, colours.tip), (0.7, colours.leaf), (1, colours.glint)):
        fill.setColorAt(at, colour)
    p.fillPath(shape, fill)
    core = QRadialGradient(c, w * 0.42)
    core.setColorAt(0, theme.alpha(colours.ink, 130))
    core.setColorAt(1, theme.alpha(colours.ink, 0))
    p.fillPath(shape, core)
    p.setPen(QPen(theme.alpha("#FFFFFF", 200), max(1.0, w * 0.03)))
    p.setBrush(Qt.NoBrush)
    p.drawPath(shape)
    draw_pointer(p, QPointF(c.x() - w * 0.16, c.y() - w * 0.18), "arrow", colours, w / 72)
    p.restore()


class Logo(QWidget):
    def __init__(self, size=40):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        logo(QPainter(self), QRectF(self.rect()).adjusted(1, 1, -1, -1), theme.current())


class Card(QWidget):
    """A rounded glass panel holding rows."""

    def __init__(self, radius=20, spacing=10, margins=(16, 14, 16, 14)):
        super().__init__()
        self.radius = radius
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(*margins)
        self.layout_.setSpacing(spacing)

    def add(self, item):
        self.layout_.addLayout(item) if hasattr(item, "addStretch") else self.layout_.addWidget(item)
        return item

    def paintEvent(self, _):
        colours = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        p.setPen(Qt.NoPen)
        p.setBrush(colours.card)
        p.drawRoundedRect(box, self.radius, self.radius)
        sheen = QLinearGradient(box.topLeft(), QPointF(box.left(), box.center().y()))
        sheen.setColorAt(0, QColor(255, 255, 255, 18 if colours.dark else 70))
        sheen.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(sheen)
        p.setPen(QPen(colours.edge, 1))
        p.drawRoundedRect(box, self.radius, self.radius)


class Segmented(QWidget):
    """One choice out of a few, as a pill that slides to it."""
    changed = Signal(str)

    def __init__(self, options, value, width=330):
        super().__init__()
        self.options = options              # [(value, label)]
        self.value = value
        self.pos = float(self._index())
        self.setFixedSize(width, 31)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.hover = -1
        self.timer = QTimer(self, interval=15, timeout=self._slide)

    def _index(self):
        return next((i for i, (v, _) in enumerate(self.options) if v == self.value), 0)

    def set(self, value):
        self.value = value
        self.timer.start()

    def _slide(self):
        target = self._index()
        self.pos += (target - self.pos) * (0.3 if theme.look()["motion"] else 1)
        if abs(target - self.pos) < 0.01:
            self.pos = float(target)
            self.timer.stop()
        self.update()

    def _at(self, x):
        return max(0, min(len(self.options) - 1, int(x / (self.width() / len(self.options)))))

    def mouseMoveEvent(self, event):
        self.hover = self._at(event.position().x())
        self.update()

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pick(self._at(event.position().x()))

    def keyPressEvent(self, event):
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(event.key())
        if step:
            self._pick((self._index() + step) % len(self.options))
        else:
            super().keyPressEvent(event)

    def _pick(self, i):
        if self.options[i][0] != self.value:
            self.set(self.options[i][0])
            self.changed.emit(self.value)

    def paintEvent(self, _):
        colours = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(colours.accent, 1.2) if self.hasFocus() else Qt.NoPen)
        p.setBrush(colours.field)
        p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        w = (box.width() - 6) / len(self.options)
        pill = QRectF(box.left() + 3 + w * self.pos, box.top() + 3, w, box.height() - 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 30))
        p.drawRoundedRect(pill.translated(0, 1.5), pill.height() / 2, pill.height() / 2)
        p.setPen(QPen(theme.alpha("#FFFFFF", 80), 1))
        p.setBrush(theme.alpha("#FFFFFF", 38 if colours.dark else 225))
        p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        if self.hover >= 0 and self.options[self.hover][0] != self.value:
            p.setPen(Qt.NoPen)
            p.setBrush(theme.alpha(colours.accent, 40))
            p.drawRoundedRect(QRectF(box.left() + 3 + w * self.hover, pill.top(), w, pill.height()), pill.height() / 2, pill.height() / 2)
        for i, (value, label) in enumerate(self.options):
            active = value == self.value
            p.setFont(font(12.5, 600 if active else 400))
            p.setPen(colours.text if active or i == self.hover else colours.muted)
            p.drawText(QRectF(box.left() + 3 + w * i, box.top(), w, box.height()), Qt.AlignCenter, label)


class Toggle(QAbstractButton):
    def __init__(self, on):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.pos = 1.0 if on else 0.0
        self.timer = QTimer(self, interval=15, timeout=self._slide)
        self.toggled.connect(lambda _: self.timer.start())

    def _slide(self):
        target = 1.0 if self.isChecked() else 0.0
        self.pos += (target - self.pos) * 0.35
        if abs(target - self.pos) < 0.02:
            self.pos = target
            self.timer.stop()
        self.update()

    def paintEvent(self, _):
        colours = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(1, 1, 44, 24)
        p.setPen(QPen(colours.accent, 1.2) if self.hasFocus() else Qt.NoPen)
        track = theme.mix(theme.mix(colours.surface, colours.muted, 0.35), colours.leaf, self.pos)
        p.setBrush(theme.mix(track, colours.text, 0.15) if self.underMouse() else track)
        p.drawRoundedRect(box, 12, 12)
        p.setPen(Qt.NoPen)
        stretch = 4 if self.isDown() else 0                 # the knob squashes while pressed
        knob = QRectF(4 + (20 - stretch) * self.pos, 3.5, 18 + stretch, 18)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawRoundedRect(knob.translated(0, 1), 9, 9)
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(knob, 9, 9)


class NavButton(QAbstractButton):
    def __init__(self, glyph, text):
        super().__init__()
        self.glyph, self.label = glyph, text
        self.setText(text)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(37)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)

    def paintEvent(self, _):
        colours = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -2)
        radius = box.height() / 2
        if self.isChecked():
            fill = QLinearGradient(box.topLeft(), box.bottomRight())
            fill.setColorAt(0, theme.mix(colours.leaf, colours.ink, 0.25))
            fill.setColorAt(1, colours.ink)
            p.setPen(Qt.NoPen)
            p.setBrush(theme.alpha(colours.ink, 60))
            p.drawRoundedRect(box.translated(0, 2), radius, radius)
            p.setBrush(fill)
            p.setPen(QPen(theme.alpha("#FFFFFF", 90), 0.8))
            p.drawRoundedRect(box, radius, radius)
        elif self.underMouse() or self.hasFocus():
            p.setPen(Qt.NoPen)
            p.setBrush(theme.alpha(colours.accent, 60) if self.isDown() else colours.field)
            p.drawRoundedRect(box, radius, radius)
        p.setPen(QColor("white") if self.isChecked() else colours.text)
        icons = QFont("Segoe MDL2 Assets")
        icons.setPixelSize(15)
        p.setFont(icons)
        p.drawText(QRectF(box.left() + 12, box.top(), 22, box.height()), Qt.AlignVCenter, self.glyph)
        p.setFont(font(14, 600 if self.isChecked() else 400))
        p.drawText(QRectF(box.left() + 40, box.top(), box.width() - 44, box.height()), Qt.AlignVCenter, self.label)


class Swatches(QWidget):
    """Round palette buttons, two rows of them."""
    changed = Signal(str)
    COLUMNS = 6

    def __init__(self, value):
        super().__init__()
        self.value = value
        self.keys = [*theme.PALETTES, "season"]
        self.setMinimumHeight(154)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.hover = None

    def _cell(self, i):
        w = self.width() / self.COLUMNS
        return QRectF(w * (i % self.COLUMNS), 77 * (i // self.COLUMNS), w, 76)

    def _key_at(self, point):
        return next((key for i, key in enumerate(self.keys) if self._cell(i).contains(point)), None)

    def mouseMoveEvent(self, event):
        self.hover = self._key_at(event.position())
        self.setCursor(Qt.PointingHandCursor if self.hover else Qt.ArrowCursor)
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, event):
        key = self._key_at(event.position())
        if key and event.button() == Qt.LeftButton:
            self._pick(key)

    def keyPressEvent(self, event):
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -self.COLUMNS, Qt.Key_Down: self.COLUMNS}.get(event.key())
        if step:
            self._pick(self.keys[(self.keys.index(self.value) + step) % len(self.keys)])
        else:
            super().keyPressEvent(event)

    def _pick(self, key):
        if key != self.value:
            self.value = key
            self.update()
            self.changed.emit(key)

    def paintEvent(self, _):
        now = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, key in enumerate(self.keys):
            cell = self._cell(i)
            colours = theme.build(theme.season() if key == "season" else key, dark=now.dark)
            name = "By season" if key == "season" else colours.name
            orb = QRectF(cell.center().x() - 21, cell.top() + 5, 42, 42)
            logo(p, orb, colours)
            if key == "season":
                decor.particles(p, orb, "snow" if colours.particles == "" else colours.particles, 3.0, count=5)
            elif colours.particles:
                decor.particles(p, orb, colours.particles, 2.0, count=6)
            active = key == self.value
            if key == self.hover and not active:
                p.setPen(QPen(theme.alpha(now.accent, 130), 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(orb.adjusted(-4, -4, 4, 4))
            if active:
                p.setPen(QPen(now.accent, 1.8))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(orb.adjusted(-4, -4, 4, 4))
                badge = QRectF(orb.right() - 9, orb.bottom() - 9, 16, 16)
                p.setPen(QPen(QColor("white"), 1.5))
                p.setBrush(colours.ink)
                p.drawEllipse(badge)
                p.setPen(QPen(QColor("white"), 1.8, Qt.SolidLine, Qt.RoundCap))
                x, y = badge.center().x(), badge.center().y()
                p.drawLine(QPointF(x - 3.5, y), QPointF(x - 1, y + 2.8))
                p.drawLine(QPointF(x - 1, y + 2.8), QPointF(x + 3.8, y - 2.4))
            p.setFont(font(12, 600 if active else 400))
            p.setPen(now.accent if active else now.text)
            p.drawText(QRectF(cell.left(), cell.top() + 52, cell.width(), 18), Qt.AlignCenter, name)


class Preview(QWidget):
    """The chosen wallpaper, notch and pointer, moving."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(176)
        self.timer = QTimer(self, interval=33, timeout=self.update)

    def showEvent(self, _):
        self.timer.start()

    def hideEvent(self, _):
        self.timer.stop()

    def paintEvent(self, _):
        colours, look = theme.current(), theme.look()
        now = time.monotonic() if look["motion"] else 0.0
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        decor.wallpaper(p, box, colours, drift=now)
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(box, 22, 22)
        p.setClipPath(clip)
        decor.particles(p, box, colours.particles, now, count=34)
        scale = {"compact": 0.86, "regular": 1.0, "wide": 1.18}[look["size"]]
        label = "Listening"
        p.save()
        p.translate(0, box.height() - 74 * scale if look["notch"] == "bar" else 0)
        p.scale(scale, scale)
        paint_notch(p, look, colours, box.width() / scale, content_width(look["notch"], label, True), label, True, False, now or 1.0)
        p.restore()
        if look["cursor"] != "off":
            loop = (now % 2.6) / 2.6
            spots = ((box.width() * 0.16, box.height() * 0.72), (box.width() * 0.74, box.height() * 0.52))
            start, end = spots if int(now / 2.6) % 2 == 0 else spots[::-1]
            here = arc(start, end, min(1.0, loop / 0.3)) if look["motion"] else end
            if look["trail"] and 0 < loop < 0.36:
                for i in range(1, 14):
                    t0, t1 = max(0, loop / 0.3 - 0.05 * i), max(0, loop / 0.3 - 0.05 * (i - 1))
                    if t0 < 1:
                        p.setPen(QPen(theme.alpha("#FFFFFF", 200 - 14 * i), 9 - i * 0.6, Qt.SolidLine, Qt.RoundCap))
                        p.drawLine(QPointF(*arc(start, end, min(1, t0))), QPointF(*arc(start, end, min(1, t1))))
            tip = QPointF(*here)
            if 0.3 <= loop < 0.45:
                k = (loop - 0.3) / 0.15
                p.setPen(QPen(QColor("white"), 2.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(tip, 34 - 22 * k, 34 - 22 * k)
            draw_pointer(p, tip, look["cursor"], colours)
        p.restore()
        p.setPen(QPen(theme.alpha("#FFFFFF", 100), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box, 22, 22)


class Tile(QAbstractButton):
    """A tool: name, what it does, and what to say. Click to try it."""

    def __init__(self, name, what, say):
        super().__init__()
        self.name, self.what, self.say = name, what, say
        self.setText(name)
        self.setFixedHeight(88)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)

    def sizeHint(self):
        return QSize(250, 88)

    def paintEvent(self, _):
        colours = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hot = self.underMouse() or self.hasFocus()
        p.setPen(QPen(colours.accent if hot else colours.edge, 1.4 if hot else 1))
        p.setBrush(colours.card)
        p.drawRoundedRect(box, 16, 16)
        if hot:
            p.setBrush(theme.alpha(colours.accent, 55 if self.isDown() else 22))
            p.drawRoundedRect(box, 16, 16)
        inner = box.adjusted(13, 9, -13, -8)
        for text, px, weight, colour, y, h in ((self.name, 13.5, 600, colours.text, 0, 18), (self.what, 11.5, 400, colours.muted, 19, 32),
                                               (f"\u201c{self.say}\u201d", 11.5, 600, colours.accent, 52, 18)):
            f = font(px, weight)
            p.setFont(f)
            p.setPen(colour)
            area = QRectF(inner.left(), inner.top() + y, inner.width(), h)
            if h > 20:
                p.drawText(area, Qt.TextWordWrap, text)
            else:
                p.drawText(area, Qt.AlignVCenter, QFontMetricsF(f).elidedText(text, Qt.ElideRight, area.width()))
