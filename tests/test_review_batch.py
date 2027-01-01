import pytest

from jarvis import config
from jarvis.features import match, teach
from jarvis.pipeline import Pipeline
from jarvis.results import Result
from jarvis.router import Router


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)


class Executor:
    def __init__(self):
        self.ran = []

    def run(self, action, args):
        self.ran.append(action)
        return Result(True, "")

    def panic(self):
        pass


def pipeline():
    executor = Executor()
    return Pipeline(Router(lambda t: [("chat", 0), ("chat", 0)], {}), executor), executor


def test_tapping_no_drops_the_rest_of_a_routine():
    p, executor = pipeline()
    p.submit("empty the recycle bin", "routine")
    p.submit("new tab", "routine")
    p.choose(1)
    p.wait_idle()
    assert executor.ran == [] and p.backlog == []


def test_stop_yes_and_no_stay_themselves():
    config.write_json(teach.FILE, {"stop": {}, "no": {}})
    assert teach.match("stop") is None and teach.match("no") is None
    assert not teach.Teach().do_teach_target("stop").ok


def test_overheard_talk_saves_nothing():
    p, executor = pipeline()
    p.submit("if i say no, do i get a refund", "ambient")
    p.submit("this is the blue one", "ambient")
    p.wait_idle()
    assert executor.ran == []


def test_a_routine_cannot_start_a_routine():
    p, executor = pipeline()
    config.write_json("aliases.json", {"focus": "run work macro"})
    p.submit("run work macro", "routine")
    p.submit("focus", "routine")
    p.wait_idle()
    assert executor.ran == []


@pytest.mark.parametrize("said", ["drag the window to the left", "search video for cats", "remember that this is the best day"])
def test_older_commands_keep_their_meaning(said):
    route = match(said) or teach.match(said)
    assert not route or route.action not in ("drag", "video_find", "teach_target")
