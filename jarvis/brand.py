"""The logo: the notch with its green dot and voice bars. `python -m jarvis.brand` redraws the pictures in docs/assets."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath

from . import config, theme
from .notch import content_width, paint_notch


def backdrop(p, rect, radius):
    fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
    fill.setColorAt(0, QColor("#14532D"))
    fill.setColorAt(1, QColor("#07150D"))
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)
    p.fillPath(shape, fill)
    p.setClipPath(shape)


def mark(p, size, colour="#4ADE80"):
    """Draw the logo into a size x size square."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    backdrop(p, QRectF(0, 0, 64, 64), 15)
    notch = QPainterPath(QPointF(3, 0))
    notch.lineTo(61, 0)
    notch.lineTo(57, 28)
    notch.quadTo(55, 42, 41, 42)
    notch.lineTo(23, 42)
    notch.quadTo(9, 42, 7, 28)
    notch.closeSubpath()
    p.fillPath(notch, QColor("#000"))
    p.setPen(Qt.NoPen)
    glow = QColor(colour)
    for radius, alpha in ((11, 30), (8.5, 70), (6.5, 255)):
        glow.setAlpha(alpha)
        p.setBrush(glow)
        p.drawEllipse(QPointF(21, 21), radius, radius)
    p.setBrush(QColor("white"))
    for i, height in enumerate((10, 20, 14, 24)):
        p.drawRoundedRect(QRectF(34 + i * 5.6, 21 - height / 2, 3.4, height), 1.7, 1.7)
    p.restore()


def render():
    out = config.ROOT / "docs" / "assets"
    out.mkdir(parents=True, exist_ok=True)

    image = QImage(512, 512, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    mark(p, 512)
    p.end()
    image.save(str(out / "logo.png"))

    image = QImage(1280, 420, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    backdrop(p, QRectF(0, 0, 1280, 420), 32)
    look = dict(theme.DEFAULTS, motion=False)
    p.save()
    p.scale(3.4, 3.4)
    paint_notch(p, look, theme.build("jarvis", True, "liquid"), 1280 / 3.4, content_width("classic", "Listening", True),
                "Listening", True, False, 0.0)
    p.restore()
    p.setClipping(False)
    for text, size, colour, top, bold in (("JarvisDive", 92, "#FFFFFF", 185, True),
                                          ("Talk to your Windows PC. It acts while you're still speaking.", 30, "#A7F3C5", 310, False)):
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(colour))
        p.drawText(QRectF(0, top, 1280, size * 1.35), Qt.AlignHCenter | Qt.AlignTop, text)
    p.end()
    image.save(str(out / "banner.png"))


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    render()
