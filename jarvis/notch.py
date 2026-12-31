"""The notch and what hangs from it. Qt logical pixels equal CSS px; Qt applies DPI scaling.

Two windows: the shell is fully click-through; the card takes taps. Neither takes focus.
"classic" at "regular" size is the spec sheet's notch, unchanged; the other styles are the user's choice."""
import ctypes
import math
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import decor, theme

FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
SIZES = {"compact": 0.86, "regular": 1.0, "wide": 1.18}


def no_activate(widget, click_through):
    user32 = ctypes.windll.user32
    hwnd = int(widget.winId())
    style = user32.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80        # NOACTIVATE | TOOLWINDOW
    if click_through:
        style |= 0x80000 | 0x20                                          # LAYERED | TRANSPARENT
    user32.SetWindowLongW(hwnd, -20, style)


def font(px, bold=False, family="Segoe UI"):
    f = QFont(family)
    f.setPixelSize(px)
    f.setBold(bold)
    return f


class Overlay(QWidget):
    def __init__(self, click_through):
        super().__init__(None, FLAGS | (Qt.WindowTransparentForInput if click_through else Qt.Widget))
        self.click_through = click_through
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def showEvent(self, event):
        no_activate(self, self.click_through)


def shell_rect(style, size, screen, available):
    """Where the notch window sits for a style and size."""
    s = SIZES[size]
    w, h = round(660 * s), round(72 * s)
    if style == "bar":
        return QRect(screen.x() + (screen.width() - w) // 2, available.y() + available.height() - h - 2, w, h)
    if style == "dot":
        return QRect(screen.x() + screen.width() - w - 6, screen.y(), w, h)
    return QRect(screen.x() + (screen.width() - w) // 2, screen.y(), w, h)


def content_width(style, label, waveform):
    """Unscaled width of the notch's body."""
    metrics = QFontMetricsF(font(13, style == "pixel", "Consolas" if style == "pixel" else "Segoe UI"))
    w = 34 + 8 + 34
    if style == "dot":
        w = 36
    if label:
        w += 9 + min(360, metrics.horizontalAdvance(label)) + (16 if style == "dot" else 0)
    if waveform:
        w += 9 + 4 * 3 + 3 * 2 + (16 if style == "dot" and not label else 0)
    return w


def paint_notch(p, look, colours, area_width, width, label, waveform, acting, now):
    """Draw a notch of the given style into a logical area area_width wide, anchored at its top. Used by the preview too."""
    style = look["notch"]
    moving = look["motion"]
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    w = width
    h = {"classic": 40, "pill": 38, "bar": 42, "dot": 36, "pixel": 40}[style]
    y = {"classic": 0, "pill": 8, "bar": 14, "dot": 8, "pixel": 0}[style]
    x = area_width - w - 10 if style == "dot" else (area_width - w) / 2
    if acting and moving:                                   # silent shudder: 1.5 px shake, slight pulse
        mid = x + w / 2
        p.translate(mid + 1.5 * math.sin(now * 38), 0)
        scale = 1 + 0.012 * math.sin(now * 12)
        p.scale(scale, scale)
        p.translate(-mid, 0)
    box = QRectF(x, y, w, h)
    text_colour, bars = QColor("white"), QColor("white")
    shape = QPainterPath()
    if style == "classic":
        rounded = QPainterPath()
        rounded.addRoundedRect(QRectF(x, -24, w, h + 24), 24, 24)
        trapezoid = QPainterPath()
        trapezoid.addPolygon([QPointF(x, 0), QPointF(x + w, 0), QPointF(x + w * 0.94, h), QPointF(x + w * 0.06, h)])
        shape = rounded.intersected(trapezoid)
        p.fillPath(shape, QColor("#000"))
    elif style == "pixel":
        ink, paper = (QColor("#1B1020"), QColor("#FFF4E6"))
        if colours.dark:
            ink, paper = paper, QColor("#221628")
        p.setRenderHint(QPainter.Antialiasing, False)
        for rect, colour in ((box.adjusted(4, -4, -4, 0), ink), (box.adjusted(0, -4, 0, -4), ink),
                             (box.adjusted(7, -4, -7, -3), paper), (box.adjusted(3, -4, -3, -7), paper)):
            p.fillRect(rect, colour)
        p.setRenderHint(QPainter.Antialiasing)
        shape.addRect(box)
        text_colour = bars = ink
    else:
        shape.addRoundedRect(box, h / 2, h / 2)
        p.setPen(Qt.NoPen)
        for i in range(1, 6):
            p.setBrush(QColor(0, 0, 0, 11))
            p.drawRoundedRect(box.adjusted(-i, -i + 2, i, i + 2), h / 2 + i, h / 2 + i)
        fill = QLinearGradient(box.topLeft(), box.bottomRight())
        fill.setColorAt(0, theme.alpha(theme.mix(colours.surface, colours.leaf, 0.10), 246))
        fill.setColorAt(1, theme.alpha(colours.surface, 246))
        p.fillPath(shape, fill)
        edge = QLinearGradient(box.topLeft(), box.bottomRight())
        flow = (now * 0.35) % 1 if moving and (waveform or acting) else 0.5
        edge.setColorAt(0, colours.tip)
        edge.setColorAt(min(0.98, max(0.02, flow)), theme.alpha(colours.leaf, 235))
        edge.setColorAt(1, colours.glint)
        p.setPen(QPen(edge, 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(shape)
        text_colour, bars = colours.text, colours.accent

    if moving and colours.particles and (waveform or acting):
        p.save()
        p.setClipPath(shape)
        decor.particles(p, box, colours.particles, now, count=int(w / 18) + 3, scale=0.8)
        p.restore()

    cy = y + 10 + (h - 23) / 2 if style == "classic" else y + h / 2
    cx = x + 34 + 4 if (label or waveform) and style != "dot" else x + w / 2 if not (label or waveform) else x + 18
    dot = colours.leaf
    p.setPen(Qt.NoPen)
    breathe = 1 + (0.12 * math.sin(now * 5) if moving and waveform else 0)
    for r, a in ((9, 18), (7, 34), (5.5, 60)):                   # 10 px glow
        p.setBrush(theme.alpha(dot, a))
        p.drawEllipse(QPointF(cx, cy), r * breathe, r * breathe)
    p.setBrush(dot)
    if style == "pixel":
        p.drawRect(QRectF(cx - 4, cy - 4, 8, 8))
    else:
        p.drawEllipse(QPointF(cx, cy), 4, 4)
    if colours.key == "christmas":
        decor.hat(p, QPointF(cx, cy), 5)
    elif colours.key == "tihar":                                # a diyo flame
        flame = QPainterPath(QPointF(cx, cy - 13 - (math.sin(now * 9) if moving else 0)))
        flame.quadTo(cx + 5, cy - 6, cx, cy - 4)
        flame.quadTo(cx - 5, cy - 6, cx, cy - 13)
        p.setBrush(QColor("#FFD166"))
        p.drawPath(flame)

    tx = cx + 4 + 9
    p.setClipPath(shape, Qt.IntersectClip)          # while the notch is still widening, nothing spills out
    if label:
        label_font = font(13, style == "pixel", "Consolas" if style == "pixel" else "Segoe UI")
        metrics = QFontMetricsF(label_font)
        text = metrics.elidedText(label, Qt.ElideRight, 360)
        p.setFont(label_font)
        p.setPen(text_colour)
        p.drawText(QRectF(tx, cy - 10, 372, 20), Qt.AlignVCenter | Qt.AlignLeft, text)
        tx += metrics.horizontalAdvance(text) + 9
    if waveform:
        p.setPen(Qt.NoPen)
        p.setBrush(bars)
        for i, base in enumerate((7, 13, 9, 15)):
            phase = 0.5 - 0.5 * math.cos(2 * math.pi * (now - i * 0.15)) if moving else 0.5
            bar = base * (0.55 + 0.70 * phase)
            p.drawRoundedRect(QRectF(tx + i * 5, cy - bar / 2, 3, bar), 0 if style == "pixel" else 1.5, 0 if style == "pixel" else 1.5)
    p.restore()


class Shell(Overlay):
    def __init__(self):
        super().__init__(True)
        self.label, self.waveform, self.acting = "", False, False
        self.width_now = 0.0
        self.place()
        self.timer = QTimer(self, timeout=self.tick)
        self.timer.start(33)
        self.last = None

    def place(self):
        screen = QGuiApplication.primaryScreen()
        look = theme.look()
        self.setGeometry(shell_rect(look["notch"], look["size"], screen.geometry(), screen.availableGeometry()))
        self.width_now, self.last = 0.0, None
        self.update()

    def target_width(self):
        return content_width(theme.look()["notch"], self.label, self.waveform)

    def tick(self):
        target = self.target_width()
        if theme.look()["motion"]:
            self.width_now += (target - self.width_now) * 0.25          # about 0.35 s to settle
        else:
            self.width_now = target
        state = (round(self.width_now), self.label, self.waveform, self.acting)
        if self.waveform or self.acting or state != self.last:
            self.last = state
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        look = theme.look()
        scale = SIZES[look["size"]]
        p.scale(scale, scale)
        paint_notch(p, look, theme.current(), self.width() / scale, self.width_now or self.target_width(), self.label,
                    self.waveform, self.acting, time.monotonic())


def stroke_path(rect):
    """CSS border-radius 255px 15px 225px 15px / 15px 225px 15px 255px, with CSS overflow scaling."""
    tl, tr, br, bl = (255, 15), (15, 225), (225, 15), (15, 255)
    w, h = rect.width(), rect.height()
    f = min(1, w / (tl[0] + tr[0]), w / (bl[0] + br[0]), h / (tl[1] + bl[1]), h / (tr[1] + br[1]))
    tl, tr, br, bl = [(a * f, b * f) for a, b in (tl, tr, br, bl)]
    x, y, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    path = QPainterPath(QPointF(x + tl[0], y))
    path.lineTo(r - tr[0], y)
    path.arcTo(QRectF(r - 2 * tr[0], y, 2 * tr[0], 2 * tr[1]), 90, -90)
    path.lineTo(r, b - br[1])
    path.arcTo(QRectF(r - 2 * br[0], b - 2 * br[1], 2 * br[0], 2 * br[1]), 0, -90)
    path.lineTo(x + bl[0], b)
    path.arcTo(QRectF(x, b - 2 * bl[1], 2 * bl[0], 2 * bl[1]), 270, -90)
    path.lineTo(x, y + tl[1])
    path.arcTo(QRectF(x, y, 2 * tl[0], 2 * tl[1]), 180, -90)
    path.closeSubpath()
    return path


class Card(Overlay):
    chosen = Signal(int)
    M = 30     # room for the shadow
    W = 430

    def __init__(self):
        super().__init__(False)
        self.text, self.sub, self.options, self.question, self.rows, self.backdrop = "", "", [], False, [], None
        self.hide_timer = QTimer(self, singleShot=True, timeout=self.hide)

    def place(self, height, question):
        """(x, y) of the card's content: under a top notch, above the bottom bar."""
        screen = QGuiApplication.primaryScreen()
        geo, look = screen.geometry(), theme.look()
        shell = shell_rect(look["notch"], look["size"], geo, screen.availableGeometry())
        x = geo.x() + geo.width() - self.W - 14 if look["notch"] == "dot" else geo.x() + (geo.width() - self.W) // 2
        if look["notch"] == "bar":
            return x, shell.y() - height - 4
        if look["notch"] == "classic" and look["size"] == "regular":
            return x, geo.y() + (58 if question else 52)
        return x, geo.y() + round(58 * SIZES[look["size"]])

    def display(self, text, sub="", options=(), question=False, seconds=0):
        screen = QGuiApplication.primaryScreen()
        geo = screen.geometry()
        self.text, self.sub, self.options, self.question = text, sub, list(options), question
        metrics = QFontMetricsF(font(13))
        body = metrics.boundingRect(QRectF(0, 0, self.W - 32, 400), Qt.TextWordWrap, text).height()
        height = int(28 + len(self.options) * 30 + 16 if question else 26 + body + (20 if sub else 0) + 8)
        x, top = self.place(height, question)
        was_visible = self.isVisible()
        if not question and not was_visible:                          # backdrop blur: capture before we cover it
            shot = screen.grabWindow(0, x - geo.x(), top - geo.y(), self.W, height).toImage()
            self.backdrop = shot.scaled(max(1, shot.width() // 14), max(1, shot.height() // 14),
                                        Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self.setGeometry(x - self.M, top - self.M, self.W + 2 * self.M, height + 2 * self.M)
        self.show()
        self.update()
        self.hide_timer.stop()
        if seconds:
            self.hide_timer.start(int(seconds * 1000))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        inner = QRectF(self.M, self.M, self.W, self.height() - 2 * self.M)
        self.rows = []
        if self.question:
            self._paint_question(p, inner)
        else:
            self._paint_glass(p, inner)

    def _paint_glass(self, p, rect):
        colours = theme.current()
        p.setPen(Qt.NoPen)
        for i in range(1, 12):                                        # soft shadow 0 18px 44px
            p.setBrush(QColor(0, 0, 0, 5))
            p.drawRoundedRect(rect.adjusted(-i * 2, -i * 2 + 18, i * 2, i * 2), 20 + i * 2, 20 + i * 2)
        shape = QPainterPath()
        shape.addRoundedRect(rect, 20, 20)
        p.save()
        p.setClipPath(shape)
        if isinstance(self.backdrop, QImage):
            p.drawImage(rect, self.backdrop)
        strength = {"liquid": 133, "tinted": 190, "frosted": 232}[theme.look()["finish"]] if colours.dark else 236
        p.fillPath(shape, theme.alpha(colours.surface, strength))
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, int(0.34 * 255)) if colours.dark else theme.alpha(colours.leaf, 170), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect.adjusted(.5, .5, -.5, -.5), 20, 20)
        body = rect.adjusted(16, 13, -16, -13)
        p.setFont(font(13))
        p.setPen(colours.text)
        p.drawText(body, Qt.TextWordWrap | Qt.AlignTop, self.text)
        if self.sub:
            p.setPen(theme.alpha(colours.text, int(0.72 * 255)))
            p.drawText(body, Qt.AlignBottom | Qt.AlignLeft, self.sub)

    def _paint_question(self, p, rect):
        p.setFont(font(12))
        metrics = QFontMetricsF(font(12))
        colours, classic = theme.current(), theme.look()["notch"] == "classic"

        def pill(text, y, angle, head=False):
            w = min(self.W - 12, metrics.horizontalAdvance(text) + 36)
            box = QRectF(rect.center().x() - w / 2, y, w, 26)
            p.save()
            p.translate(box.center())
            p.rotate(angle)
            p.translate(-box.center())
            if classic:
                p.fillPath(stroke_path(box), QColor("#000"))
                p.setPen(QColor("white"))
            else:
                p.setPen(QPen(theme.alpha(colours.leaf, 220), 1.4))
                p.setBrush(colours.leaf if head else theme.alpha(colours.surface, 250))
                p.drawRoundedRect(box, 13, 13)
                p.setPen(colours.on_accent if head and colours.leaf.lightness() > 140 else QColor("white") if head else colours.text)
            p.drawText(box, Qt.AlignCenter, metrics.elidedText(text, Qt.ElideRight, w - 24))
            p.restore()
            return box

        pill(self.text, rect.top() + 1, -1, head=True)
        for i, option in enumerate(self.options):
            self.rows.append(pill(f"{i + 1}.  {option}", rect.top() + 36 + i * 30, 0))

    def mousePressEvent(self, event):
        for i, box in enumerate(self.rows):
            if box.contains(event.position()):
                self.chosen.emit(i)


class Arrows(Overlay):
    """Curved arrows from the question to each candidate, with numbered badges. Click-through."""

    def __init__(self):
        super().__init__(True)
        self.lines = []
        self.hide_timer = QTimer(self, singleShot=True, timeout=self.hide)

    def point(self, card, marks):
        screen = QGuiApplication.primaryScreen()
        geo, ratio = screen.geometry(), screen.devicePixelRatio()
        self.setGeometry(geo)
        rows = len(marks)
        self.lines = []
        for i, (x, y) in enumerate(marks):
            end = QPointF(x / ratio, y / ratio)
            edge = card.y() + card.M if end.y() < card.y() else card.y() + card.height() - card.M
            start = QPointF(card.x() + card.width() / 2 + (i - (rows - 1) / 2) * 34 - geo.x(), edge - geo.y())
            self.lines.append((start, end))
        self.show()
        self.update()
        self.hide_timer.start(30000)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        colours = theme.current()
        for i, (start, end) in enumerate(self.lines):
            bend = QPointF((start.x() + end.x()) / 2 + (40 if end.x() >= start.x() else -40), start.y() + (end.y() - start.y()) * 0.25)
            path = QPainterPath(start)
            path.quadTo(bend, end)
            p.setPen(QPen(colours.leaf, 2.5, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            angle = math.atan2(end.y() - bend.y(), end.x() - bend.x())
            for side in (-0.45, 0.45):
                p.drawLine(end, end - QPointF(math.cos(angle + side), math.sin(angle + side)) * 12)
            badge = end + QPointF(16, -16)
            p.setPen(Qt.NoPen)
            p.setBrush(colours.leaf)
            p.drawEllipse(badge, 11, 11)
            p.setPen(QColor("black"))
            p.setFont(font(13))
            p.drawText(QRectF(badge.x() - 11, badge.y() - 11, 22, 22), Qt.AlignCenter, str(i + 1))


class Badges(Overlay):
    """A number on everything that can be picked. Click-through."""

    def __init__(self):
        super().__init__(True)
        self.points = []
        self.hide_timer = QTimer(self, singleShot=True, timeout=self.hide)

    def show_points(self, points):
        if not points:
            return self.hide()
        screen = QGuiApplication.primaryScreen()
        ratio = screen.devicePixelRatio()
        self.setGeometry(screen.geometry())
        self.points = [QPointF(x / ratio, y / ratio) for x, y in points]
        self.show()
        self.update()
        self.hide_timer.start(45000)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(font(12))
        colours = theme.current()
        for i, point in enumerate(self.points, 1):
            box = QRectF(point.x() - 11, point.y() - 9, 22, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(colours.leaf)
            p.drawRoundedRect(box, 9, 9)
            p.setPen(QColor("black"))
            p.drawText(box, Qt.AlignCenter, str(i))


class Notch:
    def __init__(self):
        self.shell, self.card, self.arrows = Shell(), Card(), Arrows()
        self.numbers = Badges()
        self.badges = self.numbers.show_points
        self.in_session = lambda: False
        self.shell.show()
        theme.listeners.append(self.apply_look)

    def apply_look(self):
        self.shell.place()
        self.card.hide()

    def status(self, state, label="", detail=""):
        s = self.shell
        s.waveform, s.acting = state == "listening", state == "acting"
        s.label = {"listening": "Listening", "acting": label, "asking": "Need you"}.get(state, label)
        if state != "asking":
            self.arrows.hide()
        if state == "listening":
            if detail:
                self.card.display(detail)
        elif state == "acting":
            if self.card.isVisible() and not self.card.question:
                self.card.display(label, detail)
        elif state == "asking":
            self.arrows.hide()
            self.card.display(label, question=True, seconds=6)
        elif state == "draft":
            s.label = "Draft ready"
            self.card.display(label, detail, seconds=60)
        else:
            self.card.hide()
            self.arrows.hide()
            if label:
                QTimer.singleShot(2000, lambda: self._clear(label))
            elif self.in_session():
                s.waveform, s.label = True, "Listening"

    def _clear(self, label):
        if self.shell.label == label:
            self.shell.label = ""
            if self.in_session():
                self.shell.waveform, self.shell.label = True, "Listening"

    def ask(self, question, options, marks=()):
        self.arrows.hide()
        self.shell.waveform, self.shell.acting, self.shell.label = False, False, "Need you"
        self.card.hide()
        self.card.display(question, options=options, question=True, seconds=30)
        if marks:
            self.arrows.point(self.card, marks)
