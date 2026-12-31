"""The logo: the notch with its green dot and voice bars. `python -m jarvis.brand` redraws the pictures in docs/assets."""
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from . import config, pixel

# 16x16 art: k = plum, c = cream, o = the status dot
MARK = [
    "..kkkkkkkkkkkk..",
    ".kcccccccccccck.",
    "kkcccccccccccckk",
    "kkcccccccccccckk",
    "kkcccccccckccckk",
    "kkccoocckckckckk",
    "kkcoooockckckckk",
    "kkcoooockckckckk",
    "kkccoocckckckckk",
    "kkcccccccckccckk",
    "kkkcccccccccckkk",
    "kkkkcccccccckkkk",
    "kkkkkkkkkkkkkkkk",
    "kkkkkkkkkkkkkkkk",
    ".kkkkkkkkkkkkkk.",
    "..kkkkkkkkkkkk..",
]


def mark(p, size, colour="#4ADE80"):
    """Draw the logo into a size x size square."""
    p.save()
    pixel.crisp(p)
    cell = size // 16
    for row, line in enumerate(MARK):
        for col, ch in enumerate(line):
            if ch != ".":
                p.fillRect(col * cell, row * cell, cell, cell, {"k": pixel.INK, "c": pixel.CREAM, "o": QColor(colour)}[ch])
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
    pixel.crisp(p)
    pixel.box(p, QRect(8, 8, 1256, 396), pixel.CREAM, u=8)
    # the pixel notch, listening
    pixel.box(p, QRect(400, 8, 480, 104), pixel.INK, u=8, shadow=False)
    p.fillRect(400, 8, 480, 32, pixel.INK)
    for rect in (QRect(448, 40, 16, 32), QRect(440, 48, 32, 16)):
        p.fillRect(rect, pixel.LEAF)
    pixel.text(p, 496, 42, "listening", 4, pixel.CREAM)
    for i, height in enumerate((24, 48, 32, 56)):
        p.fillRect(744 + i * 24, 56 - height // 2, 12, height, pixel.CREAM)
    pixel.text(p, 646, 184, "jarvisdive", 14, pixel.GOLD, "center")
    pixel.text(p, 640, 178, "jarvisdive", 14, pixel.INK, "center")
    pixel.text(p, 640, 320, "talk to your windows pc. it acts while you're still speaking.", 3, pixel.INK, "center")
    p.end()
    image.save(str(out / "banner.png"))


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    render()
