import pytest

from jarvis import grounding, router
from jarvis.features import match
from jarvis.screen_actions import HOME


@pytest.mark.parametrize("said, action", [("clear all the numbers", "hide_numbers"), ("open 2,048 game", "open_url"), ("open the 2048 game", "open_url")])
def test_phrases(said, action):
    assert match(said).action == action


def test_tab_heard_as_time():
    assert router.respell("Switch to the first time") == "Switch to the first tab"


def test_articles_do_not_hide_an_exact_label():
    assert grounding.score("choose owner", "Choose an owner") == 4


@pytest.mark.parametrize("said, site", [("the youtube logo", "youtube"), ("youtube home page", "youtube"), ("homepage", None), ("the logo", None)])
def test_home_names(said, site):
    assert HOME.fullmatch(said)[1] == site


def test_home_leaves_other_targets():
    assert not HOME.fullmatch("home") and not HOME.fullmatch("the logo design course")


@pytest.mark.parametrize("said", ["how are you doing", "hey, jarvis. how are you doing"])
def test_small_talk_stays_local(said):
    from jarvis.features import commands
    assert commands.match(said).action == "greet"


def test_actually_one_answers_the_question():
    from jarvis.pipeline import Pipeline
    answered = []
    fake = type("P", (), {})()
    import threading, time
    fake.lock, fake.executor, fake.pending = threading.RLock(), object(), ("q", [], time.monotonic() + 30)
    fake._answer = lambda said: answered.append(said) or True
    Pipeline.submit(fake, "Actually, one.")
    assert answered == ["one"]


@pytest.mark.parametrize("said, action", [("turn on captions", "youtube_key"), ("skip forward 10 seconds", "youtube_key"), ("next video", "youtube_key"),
                                          ("open my subscriptions", "open_url"), ("copy the url", "copy_url"), ("go to the home page", "site_home"),
                                          ("say that again", "say_again"), ("save this page", "press_key"), ("open file explorer", "press_key")])
def test_everyday_requests_stay_local(said, action):
    assert match(said).action == action


def test_overheard_words_cannot_start_a_game():
    from jarvis import planner
    reply = {"steps": [{"action": "2048", "args": {"command": "start"}}]}
    with pytest.raises(planner.PlanError):
        planner.validate(reply, "48 game", set())
    assert planner.validate(reply, "play 2048 for me", set())[0] == "steps"


@pytest.mark.parametrize("override, host", [("wss://eu.example.test/v1/listen", "eu.example.test"), ("", "api.deepgram.com")])
def test_deepgram_address_keeps_its_settings(monkeypatch, override, host):
    from jarvis.adapters import stt_deepgram
    monkeypatch.setenv("DEEPGRAM_URL", override)
    monkeypatch.setattr(stt_deepgram.threading.Thread, "start", lambda self: None)
    url = stt_deepgram.Stream({"model": "nova-3"}, [], lambda event: None).url
    assert url.startswith(f"wss://{host}/v1/listen?model=nova-3&")


@pytest.mark.parametrize("said", ["set the volume to a 50%", "set my windows volume to 100%", "set my volume to 100%"])
def test_volume_phrasings(said):
    assert router.exact(said).action == "volume"


def test_small_fixes():
    from jarvis import pipeline
    from jarvis.features import commands
    assert commands.match("click on my last tab").action == "switch_tab"
    assert not pipeline.UNFINISHED.search("click on like") and pipeline.UNFINISHED.search("search for something like")
    assert pipeline.ADDRESSED.match("open notepad") and pipeline.ADDRESSED.match("hey jarvis, mute")
    assert not pipeline.ADDRESSED.match("the suspect has round eyes")
    assert router.exact("close one") is None or router.exact("close one").action != "close_app"


def test_spoken_timer_and_its_follow_up(tmp_path, monkeypatch):
    from jarvis import config
    from jarvis.features.daily import Daily
    monkeypatch.setattr(config, "DATA", tmp_path)
    assert Daily().do_remind("in twenty five seconds", "timer").ok
    asked = Daily().do_remind("tea", "timer")
    route = asked.then("twelve minutes")
    assert Daily().do_remind(**route.args).ok


@pytest.mark.parametrize("said, addressed", [("tab 3", True), ("the first tab", True), ("right click the file", True), ("summarize this page", True),
                                             ("gonna open it", False), ("good click there", False), ("iss a nice day", False)])
def test_hands_free_knows_commands(said, addressed):
    from jarvis import pipeline
    assert bool(pipeline.ADDRESSED.match(said)) == addressed
