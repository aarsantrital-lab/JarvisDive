import time

from jarvis import config, island
from jarvis.features import clock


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
