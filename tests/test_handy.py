import pytest

from jarvis.features import handy, match


@pytest.mark.parametrize("said, action", [("check my internet", "net_check"), ("am i online", "net_check"), ("why is the internet not working", "net_check"),
                                          ("copy that answer", "copy_answer"), ("move this window to the other screen", "other_screen"),
                                          ("move it to the other monitor", "other_screen"), ("show the island", "island")])
def test_phrases(said, action):
    assert match(said).action == action


@pytest.mark.parametrize("said", ["copy that", "check my speed", "open notepad", "why is my laptop slow"])
def test_others_left_alone(said):
    route = handy.match(said)
    assert route is None


@pytest.mark.parametrize("ping, dns, speech, network, part", [
    (None, False, False, None, "isn't connected"), (None, False, False, ("Home", "80%"), "offline"),
    (30, False, False, ("Home", "80%"), "1.1.1.1"), (None, True, True, None, "router"),
    (30, True, False, None, "speech server"), (30, True, True, ("Home", "20%"), "weak"), (900, True, True, None, "slow"),
    (30, True, True, ("Home", "90%"), "fine")])
def test_diagnosis(ping, dns, speech, network, part):
    assert part in handy.diagnose(ping, dns, speech, network)


@pytest.mark.parametrize("said, action, level", [("max volume", "volume", 100), ("set the volume to half", "volume", 50),
                                                 ("turn brightness all the way down", "brightness", 0), ("increase brightness to max", "brightness", 100)])
def test_levels_by_word(said, action, level):
    route = match(said)
    assert route.action == action and route.args["level"] == level


def test_unmute_never_toggles():
    from jarvis.features import commands
    assert commands.match("unmute").args == {"on": False} and commands.match("mute the sound").args == {"on": True}


def test_latest_download_skips_partial_files(tmp_path, monkeypatch):
    import os
    for name, age in (("old.pdf", 100), ("new.txt", 10), ("half.crdownload", 1)):
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (1e9 - age, 1e9 - age))
    monkeypatch.setattr(handy, "folder", lambda name: tmp_path)
    opened = []
    box = handy.Handy()
    box.do_open_path = opened.append
    box.do_latest_download()
    assert opened == [str(tmp_path / "new.txt")]


def test_open_edge_said_as_one_word():
    from jarvis import router
    assert router.respell("OpenEdge") == "open Edge"


@pytest.mark.parametrize("said, action", [("what day is 5 march", "day_of"), ("what is the date tomorrow", "day_of"), ("what did i do today", "history"),
                                          ("pause everything", "media"), ("copy everything", "copy_all"), ("open my email", "open_url"),
                                          ("what is eating my cpu", "diagnose"), ("turn on bluetooth", "settings_page"), ("open the run dialog", "press_key"),
                                          ("go to the address bar", "press_key"), ("delete the last word", "press_key"),
                                          ("set a study timer for 45 minutes", "remind"), ("duplicate this tab", "duplicate_tab"),
                                          ("read my screen", "explain_screen"), ("zoom to 100%", "press_key"), ("reset zoom", "press_key"), ("restart the song", "media")])
def test_local_routes(said, action):
    assert match(said).action == action


def test_day_of_a_date():
    box = handy.Handy()
    assert "March" in box.do_day_of("5 march").message and box.do_day_of("tomorrow").ok and not box.do_day_of("banana").ok


def test_restarting_jarvis_is_not_restarting_the_pc():
    from jarvis import router
    assert match("restart yourself").action == "restart_jarvis" and match("restart jarvis").action == "restart_jarvis"
    assert router.exact("restart the pc").action == "restart" and match("restart the pc") is None
    asked = []
    box = handy.Handy()
    box.ui_call = asked.append
    assert box.do_restart_jarvis().ok and asked == ["restart"]


@pytest.mark.parametrize("said, delta", [("volume up by 20", 20), ("lower the volume by 30 percent", -30), ("turn volume down 10", -10)])
def test_volume_by_an_amount(said, delta):
    from jarvis import router
    assert router.exact(said).args["delta"] == delta


def test_volume_step_stays_in_range(monkeypatch):
    set_ = []
    monkeypatch.setattr(handy.winio, "get_volume", lambda: 0.9)
    monkeypatch.setattr(handy.winio, "set_volume", lambda level: set_.append(level) or level)
    assert handy.Handy().do_volume_step(20).message == "Volume 100%" and set_ == [1.0]


@pytest.mark.parametrize("said, step", [("increase brightness by 30", 30), ("lower the brightness by 10 percent", -10), ("turn brightness up by 5", 5)])
def test_brightness_by_an_amount(said, step):
    assert match(said).args["step"] == step
