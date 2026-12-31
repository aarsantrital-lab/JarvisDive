import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402

from jarvis import config, island, theme  # noqa: E402
from jarvis.features import clock  # noqa: E402

PILL, CARD = QRectF(150, 0, 100, 40), QRectF(0, 0, 400, 200)
AWAY = QPointF(-500, -500)


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def shell(app, tmp_path, monkeypatch):
    """An island that never looks at the real pointer, windows or data."""
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(theme, "_look", dict(theme.DEFAULTS))
    monkeypatch.setattr(theme, "_cache", {})
    pointer = [AWAY]
    monkeypatch.setattr(island, "QCursor", type("Cursor", (), {"pos": staticmethod(lambda: pointer[0].toPoint())}))
    w = island.Island()
    w.pointer, w.fullscreen = pointer, lambda: False
    yield w
    w.timer.stop()
    w.deleteLater()


def test_spring_settles_and_keeps_speed_when_turned_round():
    s = island.Spring()
    s.target = 1.0
    for _ in range(6):
        s.step(1 / 60)
    speed = s.speed
    s.target = 0.0
    assert speed > 0 and s.speed == speed           # no velocity cut on reversal
    for _ in range(240):
        s.step(1 / 60)
    assert s.settled() and s.value == 0.0


def test_music_titles():
    assert island.music_title("(3) Lofi beats - YouTube - Brave", "brave.exe") == "Lofi beats"
    assert island.music_title("The Weeknd - Timeless", "spotify.exe") == "The Weeknd - Timeless"
    assert not island.music_title("Spotify Free", "spotify.exe") and not island.music_title("GitHub - Brave", "brave.exe")


def test_activities_in_order_of_urgency(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    clock.write([{"made": time.time(), "at": time.time() + 90, "kind": "timer", "text": "Tea"}])
    executor = type("Ex", (), {"ringing": {"made": 1, "text": "Alarm"}, "pomodoro": None})()
    items = island.activities(executor, ("Spotify", "Song"), True)
    assert [a["kind"] for a in items] == ["ring", "timer", "media"]
    assert items[1]["big"] in ("1:30", "1:29") and items[2]["short"] == "Song"
    assert island.activities(executor, ("Spotify", "Song"), False)[2]["short"] == ""        # paused music leaves the pill


def test_timer_ring_keeps_its_length_through_pause_and_resume():
    made = 12345.0
    paused = {"made": made, "at": clock.PAUSED}
    assert island.timer_length({"made": made, "at": made + 100}, 100) == 100
    assert island.timer_length({**paused, "left": 60}, 60) == 100
    assert island.timer_length({**paused, "left": 120}, 120) == 160             # "+1" while paused
    assert island.timer_length({"made": made, "at": made + 500}, 120) == 160    # resumed later
    assert island.timer_length({"made": made, "at": made + 560}, 180) == 220    # "+1" while running


def test_volume_hud_shows_on_a_change_only(shell):
    shell.heard_volume(0.4)
    assert shell.hud() is None                      # nothing on startup
    shell.heard_volume(0.4001)
    assert shell.hud() is None
    shell.heard_volume(0.55)
    shell.tick()
    assert shell.hud() == 0.55 and shell.width_now.target == island.hud_width("classic")
    shell.hud_until = 0
    assert shell.hud() is None
    shell.heard_volume(None)                        # the speaker went away, then another one came
    shell.heard_volume(0.9)
    assert shell.hud() is None


def test_peek_opens_and_closes_by_itself(shell):
    shell.peek(6)
    now = time.monotonic()
    shell.hover(now, PILL, CARD)
    assert shell.expanded
    shell.hover(now + 5.9, PILL, CARD)
    assert shell.expanded
    shell.hover(now + 6.1, PILL, CARD)
    assert not shell.expanded


def test_peek_stays_while_the_pointer_is_on_it(shell):
    shell.peek(6)
    now = time.monotonic()
    shell.hover(now, PILL, CARD)
    shell.pointer[0] = QPointF(50, 100)
    shell.hover(now + 8, PILL, CARD)
    assert shell.expanded
    shell.pointer[0] = AWAY
    shell.hover(now + 9, PILL, CARD)
    assert not shell.expanded


def test_peek_respects_the_hover_blockers(shell):
    shell.acting = True
    shell.peek(6)
    now = time.monotonic()
    shell.hover(now, PILL, CARD)
    assert not shell.expanded                       # it waits while JARVIS is still acting
    shell.acting = False
    shell.hover(now + 1, PILL, CARD)
    assert shell.expanded
    shell.blocked = lambda: True                    # a question card closes it
    shell.hover(now + 2, PILL, CARD)
    assert not shell.expanded
    shell.blocked, shell.fullscreen = lambda: False, lambda: True
    shell.peek(6)
    shell.hover(time.monotonic(), PILL, CARD)
    assert not shell.expanded and not shell.asked


def test_only_a_left_click_presses_a_button(shell):
    ran = []
    shell.buttons = [(QRectF(0, 0, 50, 30), None, lambda: ran.append(1), ("action", 0, "Mic"))]
    for button in (Qt.RightButton, Qt.LeftButton):
        at = QPointF(10, 10)
        shell.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, at, at, button, button, Qt.NoModifier))
    assert ran == [1] and shell.pressed == ("action", 0, "Mic")


def test_every_style_paints_the_hud_and_the_open_card(shell, capfd):
    shell.hover = lambda *a: None
    shell.battery, shell.actions = (50, False), [("Mic", print)]
    shell.heard_volume(0.2)
    shell.heard_volume(0.7)
    for style in theme.CHOICES["notch"]:
        theme._look["notch"] = style
        for expanded, until in ((False, time.monotonic() + 60), (True, time.monotonic() + 60), (True, 0)):
            shell.expanded, shell.hud_until = expanded, until
            for _ in range(40):
                shell.last_tick -= 0.05
                shell.tick()
            assert not shell.grab().isNull()
    assert "Traceback" not in capfd.readouterr().err
