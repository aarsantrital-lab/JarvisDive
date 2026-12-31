import pytest

from jarvis.features import match, memory


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "MEMORY", tmp_path / "memory.md")
    monkeypatch.setattr(memory, "SOUL", tmp_path / "soul.md")


@pytest.mark.parametrize("said, action", [("remember that my locker is 12", "remember"), ("remember I like tea", "remember"),
                                          ("what do you know about me", "memory"), ("forget about tea", "forget")])
def test_phrases(said, action):
    assert match(said).action == action


@pytest.mark.parametrize("said", ["remember the word Kathmandu", "forget about it", "forget the alias work", "forget it"])
def test_other_phrases_left_alone(said):
    route = match(said)
    assert not route or route.action not in ("remember", "forget")


def test_remember_forget_and_context():
    m = memory.Memory()
    memory.SOUL.write_text("Be brief.", encoding="utf-8")
    assert m.do_remember("my locker is 12").ok and m.do_remember("my bus is 7").ok
    assert "Be brief." in memory.context() and "locker is 12" in memory.context()
    assert not m.do_forget("my").ok
    assert m.do_forget("locker").ok
    assert "locker" not in memory.context() and "bus is 7" in memory.context()


def test_secrets_are_refused():
    assert not memory.Memory().do_remember("my password is hunter2").ok
    assert not memory.MEMORY.exists()


def test_router_sends_them_here():
    from jarvis.router import Router
    router = Router(lambda text: ("unknown", 0.0), {})
    assert router.rules("remember that my bus is 7", "remember that my bus is 7").action == "remember"
    assert router.rules("what do you know about me", "what do you know about me").action == "memory"
