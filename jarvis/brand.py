"""The logo is the app's own Pixel notch. `python -m jarvis.brand` redraws the pictures in docs/assets."""
import dataclasses

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from . import config, pixel, theme
from .notch import content_width, paint_notch

LOOK = dict(theme.DEFAULTS, notch="pixel", motion=False)


def notch(p, scale, area_width, label="", waveform=True, width=None, colour="#4ADE80"):
    """The Pixel notch exactly as the app paints it, centred in area_width with its top at the current origin."""
    colours = dataclasses.replace(theme.build("jarvis", False, "liquid"), leaf=QColor(colour))
    p.save()
    p.scale(scale, scale)
    paint_notch(p, LOOK, colours, area_width / scale, width or content_width("pixel", label, waveform), label, waveform, False, 0.0)
    p.restore()


def mark(p, size, colour="#4ADE80"):
    """The logo in a size x size square: a short notch with just the dot, so it still reads at tray size."""
    p.save()
    p.translate(0, size * 4 / 48)
    notch(p, size / 48, size, waveform=False, width=48, colour=colour)
    p.restore()


def render():
    out = config.ROOT / "docs" / "assets"
    out.mkdir(parents=True, exist_ok=True)

    image = QImage(512, 512, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.translate(0, 166)
    notch(p, 4.5, 512)
    p.end()
    image.save(str(out / "logo.png"))

    image = QImage(1280, 420, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    pixel.crisp(p)
    pixel.box(p, QRect(8, 8, 1256, 396), pixel.INK, border=pixel.GOLD, u=8)
    p.save()
    p.translate(0, 28)
    notch(p, 3, 1280, label="Listening")
    p.restore()
    pixel.crisp(p)
    pixel.text(p, 646, 196, "jarvisdive", 14, pixel.GOLD, "center")
    pixel.text(p, 640, 190, "jarvisdive", 14, pixel.CREAM, "center")
    pixel.text(p, 640, 330, "talk to your windows pc. it acts while you're still speaking.", 3, pixel.CREAM, "center")
    p.end()
    image.save(str(out / "banner-pixel.png"))


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    render()
