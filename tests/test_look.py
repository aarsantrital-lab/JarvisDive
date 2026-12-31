"""Themes, notch styles, cursors and the settings window, painted offscreen. Nothing is shown or saved."""
import datetime as dt
import itertools
import os
import threading

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from jarvis import config, router, theme      # noqa: E402


@pytest.fixture(autouse=True)
def fresh_look(monkeypatch):
    monkeypatch.setattr(theme, "_look", dict(theme.DEFAULTS))
    monkeypatch.setattr(theme, "_cache", {})


def test_default_theme_keeps_the_spec_colours():
    assert theme.current().leaf.name().upper() == "#4ADE80" and theme.look()["notch"] == "classic"


def test_change_saves_and_rejects_rubbish(monkeypatch):
    stored = {"look": {}}
    monkeypatch.setattr(config, "load", lambda name: dict(stored))
    monkeypatch.setattr(config, "save", lambda name, value: stored.update(value))
    theme.change(palette="christmas", notch="banana", trail="yes")
    assert stored["look"]["palette"] == "christmas" and stored["look"]["notch"] == "classic" and stored["look"]["trail"] is True


def test_season():
    assert theme.season(dt.date(2026, 12, 31)) == "christmas" and theme.season(dt.date(2027, 11, 3)) == "tihar"


@pytest.mark.parametrize("said,args", [
    ("christmas theme", {"palette": "christmas"}), ("change the theme to purple", {"palette": "iris"}),
    ("switch to light mode", {"mode": "light"}), ("use the pill notch", {"notch": "pill"}),
    ("make the notch bigger", {"size": "wide"}), ("candy cane cursor", {"cursor": "candy"}),
    ("change the cursor to comet", {"cursor": "comet"}), ("go dark", {"mode": "dark"}),
])
def test_look_phrases(said, args):
    from jarvis.features import match
    got = match(said)
    assert got and got.action == "look" and got.args == args, got


@pytest.mark.parametrize("said", ["open settings", "open youtube", "click on dark souls", "play christmas songs",
                                  "switch to the pink floyd tab", "turn on dark mode in youtube"])
def test_look_does_not_steal(said):
    from jarvis.features import look
    assert look.match(said) is None


def test_voice_change_runs_on_the_interface_thread(monkeypatch):
    from jarvis import executor
    ex = executor.Executor(threading.Event(), {})
    jobs, seen = [], []
    ex.ui_run = jobs.append
    monkeypatch.setattr(theme, "change", lambda **kw: seen.append(kw))
    assert ex.do_look(palette="rose").ok and not seen
    jobs[0]()
    assert seen == [{"palette": "rose"}]


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_every_theme_notch_and_cursor_paints(app):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QImage, QPainter

    from jarvis import cursor, notch
    image = QImage(700, 120, QImage.Format_ARGB32)
    for palette, mode in itertools.product(theme.PALETTES, ("dark", "light")):
        colours = theme.build(palette, dark=mode == "dark")
        p = QPainter(image)
        for style in theme.CHOICES["notch"]:
            look = dict(theme.DEFAULTS, notch=style)
            notch.paint_notch(p, look, colours, 700, notch.content_width(style, "Working it out", True), "Working it out", True, True, 3.3)
        for style in theme.CHOICES["cursor"]:
            cursor.draw_pointer(p, QPointF(50, 50), style, colours)
        p.end()


def test_settings_window_builds_every_page(app, monkeypatch):
    from PySide6.QtGui import QPixmap

    from jarvis import settings_ui
    saved = []
    monkeypatch.setattr(config, "save", lambda *a: saved.append(a))
    monkeypatch.setattr(config, "write_json", lambda *a: saved.append(a))
    window = settings_ui.SettingsWindow()
    for key, _, _ in settings_ui.PAGES:
        window.open_page(key)
        window.render(QPixmap(window.size()))
    assert not saved                        # just looking changes nothing
    window.close()


def test_cursor_path_starts_and_ends_on_target():
    from jarvis import cursor
    assert cursor.path((10, 20), (400, 300), 0) == (10, 20)
    end = cursor.path((10, 20), (400, 300), 1)
    assert end == pytest.approx((400, 300))


def test_router_never_routes_a_look_phrase_elsewhere():
    r = router.Router(lambda t: [("chat", 0.1), ("chat", 0.0)], {}, lambda: True)
    assert r.route("Christmas theme.").action == "look" and r.route("open jarvis settings").action == "my_settings"
