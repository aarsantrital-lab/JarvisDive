"""Pixel-art kit: palette, a 5x7 bitmap font, sprites, and pixel-cornered boxes and buttons."""
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter

INK = QColor("#3B1F2B")
CREAM = QColor("#FFF4E6")
PAPER = QColor("#FFE8D1")
TOMATO = QColor("#E5484D")
LEAF = QColor("#4ADE80")
MINT = QColor("#2F9E66")
SKY = QColor("#5BA8E0")
GOLD = QColor("#F5B942")
MUTED = QColor("#A8867A")

_FONT = """
A .###. #...# #...# ##### #...# #...# #...#
B ####. #...# #...# ####. #...# #...# ####.
C .###. #...# #.... #.... #.... #...# .###.
D ####. #...# #...# #...# #...# #...# ####.
E ##### #.... #.... ####. #.... #.... #####
F ##### #.... #.... ####. #.... #.... #....
G .###. #...# #.... #.### #...# #...# .###.
H #...# #...# #...# ##### #...# #...# #...#
I .###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.
J ..### ...#. ...#. ...#. ...#. #..#. .##..
K #...# #..#. #.#.. ##... #.#.. #..#. #...#
L #.... #.... #.... #.... #.... #.... #####
M #...# ##.## #.#.# #.#.# #...# #...# #...#
N #...# ##..# #.#.# #..## #...# #...# #...#
O .###. #...# #...# #...# #...# #...# .###.
P ####. #...# #...# ####. #.... #.... #....
Q .###. #...# #...# #...# #.#.# #..#. .##.#
R ####. #...# #...# ####. #.#.. #..#. #...#
S .#### #.... #.... .###. ....# ....# ####.
T ##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..
U #...# #...# #...# #...# #...# #...# .###.
V #...# #...# #...# #...# #...# .#.#. ..#..
W #...# #...# #...# #.#.# #.#.# #.#.# .#.#.
X #...# #...# .#.#. ..#.. .#.#. #...# #...#
Y #...# #...# .#.#. ..#.. ..#.. ..#.. ..#..
Z ##### ....# ...#. ..#.. .#... #.... #####
0 .###. #...# #..## #.#.# ##..# #...# .###.
1 ..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.
2 .###. #...# ....# ...#. ..#.. .#... #####
3 ####. ....# ....# .###. ....# ....# ####.
4 ...#. ..##. .#.#. #..#. ##### ...#. ...#.
5 ##### #.... ####. ....# ....# #...# .###.
6 ..##. .#... #.... ####. #...# #...# .###.
7 ##### ....# ...#. ..#.. .#... .#... .#...
8 .###. #...# #...# .###. #...# #...# .###.
9 .###. #...# #...# .#### ....# ...#. .##..
: ..... ..#.. ..#.. ..... ..#.. ..#.. .....
! ..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..
? .###. #...# ....# ...#. ..#.. ..... ..#..
. ..... ..... ..... ..... ..... .##.. .##..
' ..#.. ..#.. .#... ..... ..... ..... .....
- ..... ..... ..... ##### ..... ..... .....
/ ....# ....# ...#. ..#.. .#... #.... #....
% ##..# ##.#. ...#. ..#.. .#... .#.## #..##
"""
GLYPHS = {line[0]: line[2:].split() for line in _FONT.strip().splitlines()}

PALETTE = {"r": TOMATO, "d": QColor("#B8323A"), "g": LEAF, "G": MINT, "k": INK, "w": QColor("#FFFFFF"), "p": QColor("#FF9AA2"),
           "c": CREAM, "b": QColor("#8B5A44"), "s": SKY, "y": GOLD, "m": MUTED}

TOMATO_OPEN = [
    "......GG........", "...GG.GG.GG.....", "....GggggGG.....", "..rrrGggGrrrr...", ".rrrrrGGrrrrrr..", "rrwwrrrrrrrrrrr.",
    "rrwrrrrrrrrrrrd.", "rrrrkkrrrrkkrrd.", "rrrrkwrrrrkwrrd.", "rrpprrrkkrrrpprd", "rrrrrrrrrrrrrrrd", ".rrrrrrrrrrrrrd.",
    ".drrrrrrrrrrrrd.", "..drrrrrrrrrrd..", "...ddrrrrrrdd...", ".....dddddd....."]
TOMATO_BLINK = TOMATO_OPEN[:7] + ["rrrrrrrrrrrrrrd.", "rrrrkkrrrrkkrrd."] + TOMATO_OPEN[9:]
CUP = [
    "................", "....m...m.......", "...m...m........", "....m...m.......", "................", "..kkkkkkkkkk....",
    "..kccccccccck...", "..kbbbbbbbbkkkk.", "..kccccccccck.k.", "..kcckccckcck.k.", "..kccccccccckkk.", "..kcpckkkcpck...",
    "...kcccccccck...", "....kkkkkkkk....", "..kkkkkkkkkkkk..", "................"]
CUP_STEAM = CUP[:1] + ["...m...m........", "....m...m.......", "...m...m........"] + CUP[4:]
ICONS = {
    "play": ["k....", "kkk..", "kkkkk", "kkk..", "k...."],
    "pause": ["kk.kk", "kk.kk", "kk.kk", "kk.kk", "kk.kk"],
    "skip": ["k..kk", "kk.kk", "kkkkk", "kk.kk", "k..kk"],
    "stop": ["kkkkk", "kkkkk", "kkkkk", "kkkkk", "kkkkk"],
    "close": ["k...k", ".k.k.", "..k..", ".k.k.", "k...k"],
}


def text_width(text, scale):
    return max(0, len(text) * 6 * scale - scale)


def text(p: QPainter, x, y, value, scale, color=INK, align="left"):
    value = value.upper()
    if align != "left":
        x -= text_width(value, scale) // (2 if align == "center" else 1)
    for ch in value:
        for row, bits in enumerate(GLYPHS.get(ch, [])):
            for col, bit in enumerate(bits):
                if bit == "#":
                    p.fillRect(x + col * scale, y + row * scale, scale, scale, color)
        x += 6 * scale


def sprite(p: QPainter, x, y, grid, scale, color=None):
    for row, line in enumerate(grid):
        for col, ch in enumerate(line):
            if ch != ".":
                p.fillRect(x + col * scale, y + row * scale, scale, scale, color or PALETTE[ch])


def box(p: QPainter, rect: QRect, fill, border=INK, u=3, shadow=True):
    """A rectangle with stepped pixel corners, a border of one pixel unit and a drop shadow."""
    def shape(r, color):
        p.fillRect(r.adjusted(2 * u, 0, -2 * u, 0), color)
        p.fillRect(r.adjusted(u, u, -u, -u), color)
        p.fillRect(r.adjusted(0, 2 * u, 0, -2 * u), color)
    if shadow:
        shape(rect.translated(u, u), QColor(59, 31, 43, 70))
    shape(rect, border)
    shape(rect.adjusted(u, u, -u, -u), fill)


def button(p: QPainter, rect: QRect, label="", icon="", fill=PAPER, color=INK, hover=False, scale=2):
    box(p, rect.translated(0, -1 if hover else 0), fill.lighter(106) if hover else fill, u=2)
    cy = rect.center().y() - (1 if hover else 0)
    if icon:
        size = 5 * scale
        width = size + (8 + text_width(label, scale) if label else 0)
        x = rect.center().x() - width // 2
        sprite(p, x, cy - size // 2, ICONS[icon], scale, color)
        if label:
            text(p, x + size + 8, cy - 7 * scale // 2, label, scale, color)
    else:
        text(p, rect.center().x(), cy - 7 * scale // 2, label, scale, color, "center")


def crisp(p: QPainter):
    p.setRenderHint(QPainter.Antialiasing, False)
    p.setRenderHint(QPainter.SmoothPixmapTransform, False)
    p.setPen(Qt.NoPen)
