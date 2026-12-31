"""Spotlight, the results panel and the Today window. Nothing is shown, focused or opened."""
import threading

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea

from jarvis import config, desk, executor, panel, spotlight, theme, winio
from jarvis.features import extras

app = QApplication.instance() or QApplication([])
LONG = "Submit the tax & insurance forms before Mom's office closes on Friday, then call the bank " * 3


@pytest.fixture(autouse=True)
def safe(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(winio, "focus", lambda *a: True)


@pytest.fixture
def box(monkeypatch, tmp_path):
    class NoFiles:
        items = [("gone.txt", str(tmp_path / "gone.txt"))]

        def reindex(self, older_than=0):
            pass

    class Pipe:
        class executor:
            recent, _apps = [], {}

        def submit(self, *a):
            raise AssertionError("nothing should run")

    monkeypatch.setattr(spotlight, "Files", NoFiles)
    return spotlight.Spotlight(Pipe())


def press(box, key):
    return box.eventFilter(box.edit, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))


def test_spotlight_keys_and_clicks_keep_typing(box):
    box.refresh("")
    assert box.list.focusPolicy() == Qt.NoFocus             # a click must not take Esc and typing away from the box
    press(box, Qt.Key_Up)
    assert box.list.currentRow() == len(box.results) - 1
    press(box, Qt.Key_Down)
    assert box.list.currentRow() == 0
    hidden = []
    box.hide = lambda: hidden.append(True)
    press(box, Qt.Key_Escape)
    assert hidden


def test_spotlight_opens_on_screen(box, monkeypatch):
    monkeypatch.setattr(winio, "foreground", lambda: 0)
    monkeypatch.setattr(winio, "windows", lambda: [])
    box.show = box.activateWindow = lambda: None
    box.toggle()
    box.entrance.stop()
    box.entrance.play(box.place(app.primaryScreen().availableGeometry()))
    box.entrance.setCurrentTime(box.entrance.duration())
    assert box.results and box.windowOpacity() == 1.0
    assert app.primaryScreen().availableGeometry().contains(box.geometry())
    box.entrance.stop()


def test_spotlight_bare_question_mark_and_missing_file_stay_open(box):
    box.hide = lambda: pytest.fail("closed")
    box.edit.setText("?")
    press(box, Qt.Key_Tab)
    assert box.edit.text() == "?"
    box.activate()
    box.edit.setText("gone")
    box.list.setCurrentRow([r[2] for r in box.results].index("file"))
    box.activate()
    assert "file" not in [r[2] for r in box.results]


@pytest.mark.parametrize("width,height", [(1920, 1050), (911, 480), (640, 360)])
def test_spotlight_fits_the_screen(box, width, height):
    area = QRect(0, 0, width, height)
    corner = box.place(area)
    assert area.contains(QRect(corner, box.size()))


def test_spotlight_money_never_fetches_while_typing(monkeypatch):
    monkeypatch.setattr(extras, "rates", lambda: pytest.fail("fetched on the typing thread"))
    monkeypatch.setattr(extras, "convert_money_cached", lambda *a: "10.00 USD = 1,400.00 NPR")
    assert spotlight.search("10 usd to npr", {}, [])[0][3] == "10.00 USD = 1,400.00 NPR"


def test_no_motion_means_no_animation(box, monkeypatch):
    monkeypatch.setattr(theme, "look", lambda: {**theme.DEFAULTS, "motion": False})
    box.entrance.play(QPoint(10, 20))
    assert box.pos() == QPoint(10, 20) and box.entrance.state() == box.entrance.State.Stopped
    assert box.entrance.fade.duration() < 180


@pytest.mark.parametrize("link", [r"C:\Users\x\Downloads\setup.exe", r"C:\x\run.BAT", "C:\\x\\sneaky.exe. ",
                                  "file:///C:/x/my%20tool.cmd"])
def test_panel_never_runs_a_program_from_a_link(monkeypatch, link):
    shown = []
    monkeypatch.setattr(panel.subprocess, "Popen", shown.append)
    monkeypatch.setattr(panel.os, "startfile", lambda p: pytest.fail(f"ran {p}"), raising=False)
    assert panel.open_link(link)
    assert shown[0][:2] == ["explorer", "/select,"]


def test_panel_opens_pages_and_documents(monkeypatch):
    opened = []
    monkeypatch.setattr(panel.os, "startfile", opened.append, raising=False)
    for link in ("https://example.com/get.exe", r"C:\x\notes.txt"):
        assert panel.open_link(link)
    assert opened == ["https://example.com/get.exe", r"C:\x\notes.txt"]


def test_long_words_wrap_without_breaking_markup():
    line = f'<a href="https://example.com/{"q" * 60}">{"w" * 60} &amp; more</a>'
    out = panel.breakable_html(line)
    assert "\u200b" in out and out.replace("\u200b", "") == line
    assert f'href="https://example.com/{"q" * 60}"' in out and "&amp;" in out


def test_panel_keeps_its_width_and_stays_while_hovered(monkeypatch):
    monkeypatch.setattr(panel.Panel, "show", lambda self: None)
    window = panel.Panel()
    window.display("Supercalifragilisticexpialidocious" * 3, ["X" * 300] * 40)
    assert window.minimumSizeHint().width() <= panel.Panel.W and window.width() == panel.Panel.W
    assert window.height() <= app.primaryScreen().availableGeometry().height()
    hidden = []
    window.hide = lambda: hidden.append(True)
    window.underMouse = lambda: True
    window.expire()
    assert not hidden and window.hide_timer.isActive()
    window.hide_timer.stop()


def test_today_window_wraps_long_words_and_shows_text_as_written():
    config.write_json("notes.json", [{"t": 1, "kind": "todo", "text": LONG, "done": False},
                                     {"t": 2, "kind": "note", "text": "Ram's idea & " + "n" * 200, "done": False}])
    config.write_json("shopping.json", ["Mom's biscuits & tea"] + [f"item {i}" for i in range(40)])
    window = desk.Desk(executor.Executor(threading.Event(), {}))
    content = window.findChild(QScrollArea).widget()
    assert content.minimumSizeHint().width() <= window.width() - 40         # nothing pushed off the right edge
    words = [w.text().replace("\u200b", "") for w in content.findChildren(QLabel)]
    assert "\u2022 Mom's biscuits & tea" in words and LONG in words and "+11 more" in words
    tick = window.findChild(desk.Tick)
    tick.box.blockSignals(True)                 # ticking for real would save 250 ms later
    at = QPointF(2, 2)
    tick.resize(100, 20)
    tick.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, at, at, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    assert tick.box.isChecked()
    area = QRect(0, 0, 1280, 720)
    moved = window.kept_on_screen(QPoint(-5000, -300), area)
    assert moved.y() == 0 and moved.x() + window.width() > 0
    window.close()
