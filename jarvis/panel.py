"""Results panel: lists, summaries and links, top right. Never takes focus; click a link, or say its number."""
import os

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout

from . import theme
from .notch import Overlay

def style(colours):
    text, muted = theme.rgba(colours.text), theme.rgba(colours.muted)
    return f"""
QLabel {{ color: {text}; font: 13px 'Segoe UI'; background: transparent; }}
QLabel#title {{ font: 600 14px 'Segoe UI'; }}
QLabel#hint {{ color: {muted}; font: 11px 'Segoe UI'; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ border: 0; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px 0; }}
QScrollBar::handle:vertical {{ background: {theme.rgba(theme.alpha(colours.muted, 90))}; border-radius: 4px; min-height: 28px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ height: 0; background: none; }}
QPushButton {{ color: {muted}; background: transparent; border: 0; font: 14px 'Segoe UI'; padding: 0 4px; }}
QPushButton:hover {{ color: {text}; }}
"""


class Panel(Overlay):
    W, M = 440, 14

    def __init__(self):
        super().__init__(False)
        self.setStyleSheet(style(theme.current()))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.M + 18, self.M + 14, self.M + 8, self.M + 12)
        outer.setSpacing(8)
        head = QHBoxLayout()
        self.title = QLabel(objectName="title", wordWrap=True)
        close = QPushButton("\u2715")
        close.clicked.connect(self.hide)
        close.setCursor(Qt.PointingHandCursor)
        head.addWidget(self.title, 1)
        head.addWidget(close, 0, Qt.AlignTop)
        outer.addLayout(head)
        self.area = QScrollArea(widgetResizable=True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.label = QLabel(wordWrap=True, textFormat=Qt.RichText, textInteractionFlags=Qt.LinksAccessibleByMouse)
        self.label.setAlignment(Qt.AlignTop)
        self.label.linkActivated.connect(os.startfile)
        self.area.setWidget(self.label)
        self.area.viewport().setStyleSheet("background: transparent")
        outer.addWidget(self.area, 1)
        hint = QLabel("say \u201cclose panel\u201d", objectName="hint")
        outer.addWidget(hint)
        self.hide_timer = QTimer(self, singleShot=True, timeout=self.hide)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = QRectF(self.rect()).adjusted(self.M, self.M, -self.M, -self.M)
        p.setPen(Qt.NoPen)
        for i in range(1, 7):
            p.setBrush(QColor(0, 0, 0, 10))
            p.drawRoundedRect(card.adjusted(-i * 2, -i * 2 + 5, i * 2, i * 2), 16 + i * 2, 16 + i * 2)
        path = QPainterPath()
        path.addRoundedRect(card, 16, 16)
        colours = theme.current()
        p.fillPath(path, theme.alpha(colours.surface, 246))
        p.setPen(QPen(QColor(255, 255, 255, 52) if colours.dark else theme.alpha(colours.leaf, 160), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(colours.leaf)
        p.drawRoundedRect(QRectF(card.left() + 8, card.top() + 18, 3, 16), 1.5, 1.5)

    def display(self, title, lines):
        width = self.W - 2 * self.M - 36
        body = "".join(f"<p style='margin:0 0 9px 0'>{line}</p>" for line in lines)
        accent = theme.current().accent.name()
        self.setStyleSheet(style(theme.current()))
        self.title.setText(title)
        self.label.setText(f"<style>a{{color:{accent};text-decoration:none}} pre{{white-space:pre-wrap}}</style>{body}")
        self.label.setFixedWidth(width - 4)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        wanted = self.label.heightForWidth(width - 4) + 124
        height = max(130, min(int(screen.height() * 0.72), wanted))
        self.setGeometry(screen.right() - self.W - 4, screen.top() + (92 if theme.look()["notch"] == "dot" else 46), self.W, height)
        self.area.verticalScrollBar().setValue(0)
        self.show()
        self.update()
        self.hide_timer.start(90_000)
