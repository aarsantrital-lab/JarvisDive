"""Painted decorations shared by the notch, settings preview and cursor: festive particles and PetalPilot's waves."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from .theme import alpha


def _spread(i, salt):
    """A steady pseudo-random number in 0..1 for particle i."""
    return (math.sin(i * 127.1 + salt * 311.7) * 43758.5453) % 1


def particles(p, rect, kind, now, count=14, scale=1.0):
    """Snow, petals, bats or festival sparks drifting inside rect."""
    if not kind:
        return
    p.save()
    p.setPen(Qt.NoPen)
    for i in range(count):
        speed = 0.04 + 0.08 * _spread(i, 1)
        down = (_spread(i, 2) + now * speed * (-1 if kind == "sparks" else 1)) % 1
        x = rect.left() + ((_spread(i, 3) + 0.03 * math.sin(now * 1.3 + i)) % 1) * rect.width()
        y = rect.top() + down * rect.height()
        r = (1.2 + 1.8 * _spread(i, 4)) * scale
        if kind == "snow":
            p.setBrush(QColor(255, 255, 255, 190))
            p.drawEllipse(QPointF(x, y), r, r)
        elif kind == "petals":
            p.setBrush(QColor(255, 170, 190, 170))
            p.save()
            p.translate(x, y)
            p.rotate((now * 40 + i * 47) % 360)
            p.drawEllipse(QPointF(0, 0), r * 1.9, r)
            p.restore()
        elif kind == "sparks":
            glow = 120 + 110 * math.sin(now * 3 + i)
            p.setBrush(QColor(255, 200, 80, int(max(30, glow))))
            p.drawEllipse(QPointF(x, y), r, r)
        elif kind == "bats":
            if i % 3:
                continue
            flap = math.sin(now * 9 + i) * r
            path = QPainterPath(QPointF(x, y))
            path.quadTo(x - r * 2, y - r * 2 + flap, x - r * 4, y + flap)
            path.quadTo(x - r * 2, y + r * 0.4, x, y + r)
            path.quadTo(x + r * 2, y + r * 0.4, x + r * 4, y + flap)
            path.quadTo(x + r * 2, y - r * 2 + flap, x, y)
            p.setBrush(QColor(190, 130, 255, 200))
            p.drawPath(path)
    p.restore()


def hat(p, centre, size):
    """A small Santa hat sitting on a dot."""
    x, y = centre.x(), centre.y()
    p.save()
    p.setPen(Qt.NoPen)
    cone = QPainterPath(QPointF(x - size, y - size * 0.55))
    cone.quadTo(x - size * 0.2, y - size * 2.3, x + size * 1.5, y - size * 1.3)
    cone.lineTo(x + size, y - size * 0.55)
    p.setBrush(QColor("#E5484D"))
    p.drawPath(cone)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(x - size * 1.1, y - size * 0.8, size * 2.2, size * 0.5), size * 0.25, size * 0.25)
    p.drawEllipse(QPointF(x + size * 1.55, y - size * 1.25), size * 0.33, size * 0.33)
    p.restore()


def _wave(rect, height):
    w, h, x, y = rect.width(), rect.height(), rect.left(), rect.top()
    path = QPainterPath(QPointF(x, y + h * height))
    path.cubicTo(x + w * 0.23, y + h * (height - 0.85), x + w * 0.37, y + h * 0.86, x + w * 0.54, y + h * 0.64)
    path.cubicTo(x + w * 0.70, y + h * 0.43, x + w * 0.77, y + h * (0.7 - height), x + w, y + h * (0.82 - height))
    path.lineTo(x + w, y + h * 2)
    path.lineTo(x, y + h * 2)
    path.closeSubpath()
    return path


def wallpaper(p, rect, theme, radius=22, drift=0.0):
    """The layered abstract wallpaper behind the live preview."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    p.setClipPath(clip)

    def gradient(a, b, colours):
        g = QLinearGradient(a, b)
        for i, c in enumerate(colours):
            g.setColorAt(i / (len(colours) - 1), c)
        return g
    p.fillRect(rect, gradient(rect.topLeft(), rect.bottomRight(), (theme.tip, theme.leaf, theme.ink, theme.shadow)))
    layers = ((0.42, (alpha(theme.mist, 128), theme.tip, theme.glint), 0),
              (0.77, (alpha(theme.ink, 215), theme.leaf, theme.glint, theme.mist), 6))
    for height, colours, shift in layers:
        path = _wave(rect.adjusted(-40, 0, 40, 0).translated(math.sin(drift * 0.5 + shift) * 14, 0), height)
        p.setPen(QPen(alpha("#FFFFFF", 110), 1.1))
        p.setBrush(gradient(rect.topLeft(), rect.bottomRight(), colours))
        p.drawPath(path)
    if theme.dark:
        p.fillRect(rect, QColor(0, 0, 0, 46))
    glow = QRadialGradient(QPointF(rect.left() + rect.width() * 0.07, rect.bottom()), rect.height() * 1.2)
    glow.setColorAt(0, alpha(theme.mist, 170))
    glow.setColorAt(1, alpha(theme.mist, 0))
    p.fillRect(rect, glow)
    p.restore()


def backdrop(p, rect, theme):
    """Soft fixed light behind the settings controls."""
    p.fillRect(rect, theme.base)
    g = QLinearGradient(rect.topLeft(), rect.bottomRight())
    g.setColorAt(0, alpha(theme.leaf, 62 if theme.dark else 40))
    g.setColorAt(0.5, alpha(theme.leaf, 0))
    g.setColorAt(1, alpha(theme.glint, 36))
    p.fillRect(rect, g)
    for x, y, radius, colour, strength in ((0.02, 0.82, 340, theme.glint, 60 if theme.dark else 118),
                                           (0.32, 0.06, 280, theme.tip, 34 if theme.dark else 118)):
        glow = QRadialGradient(QPointF(rect.width() * x, rect.height() * y), radius)
        glow.setColorAt(0, alpha(colour, strength))
        glow.setColorAt(1, alpha(colour, 0))
        p.fillRect(rect, glow)
