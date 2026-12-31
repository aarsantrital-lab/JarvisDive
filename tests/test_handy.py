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
