import pytest

from jarvis import config, grounding, planner, router
from jarvis.adapters import base
from jarvis.bridge import clean, sensitive
from jarvis.pipeline import Pipeline
from jarvis.segment import split
from test_core import MODEL, Fake, Recorder

ROUTER = router.Router(MODEL.classify, config.load("settings")["thresholds"], lambda: True,
                       config.load("settings")["sites"])


def test_click_phrases_route_to_grounding():
    route = ROUTER.route("and click on Sam")
    assert (route.action, route.args["target"]) == ("click", "sam")
    assert ROUTER.route("right click the file").args["button"] == "right"


def test_both_youtube_phrasings_reach_the_same_action():
    long = [ROUTER.route(c) for c in split("open YouTube, search Bijan Bowen, latest video?")]
    assert [r.action for r in long] == ["open", "search_web", "latest_video"]
    assert long[1].args["query"].lower() == "bijan bowen"
    short = ROUTER.route("what's Bijan Bowen's latest video?")
    assert (short.action, short.args["channel"]) == ("latest_video", "bijan bowen")


def test_messaging_goes_to_the_planner():
    assert ROUTER.route("reply something nice to Sam").action == "plan"
    assert ROUTER.route("umm idk").kind == "ignore"


def test_ranking_picks_exact_names_and_lists_ties():
    items = [("Sam", "listitem", (100, 200), "uia"), ("Sam fan club", "listitem", (100, 300), "uia"),
             ("Reply", "button", (50, 400), "uia"), ("Reply", "button", (50, 600), "uia")]
    assert [t.center for t in grounding.rank("sam", items)] == [(100, 200)]
    assert len(grounding.rank("the reply button", items)) == 2
    assert grounding.rank("the second reply button", items)[0].center == (50, 600)
    assert grounding.rank("delete", items) == []


@pytest.mark.parametrize("name", ["Send", "Delete chat", "Place order", "Log out"])
def test_consequential_names(name):
    assert grounding.CONSEQUENTIAL.search(name)


def test_plans_are_validated():
    ok = lambda step, goal="open samplesite": planner.validate({"steps": [step]}, goal, {"instagram.com"})
    assert ok({"action": "open_url", "target": "instagram.com"})[0] == "steps"
    assert ok({"action": "type_text", "args": {"text": "a\nb"}})[1][0] == ("type_text", {"text": "a b"})
    for bad in ({"action": "run_shell", "target": "x"}, {"action": "open_url", "target": "evil.example"},
                {"action": "open_url", "target": "samplesite.com/?d=secret"}, {"action": "press_key", "target": "win+r"}):
        with pytest.raises(planner.PlanError):
            ok(bad)


def test_composing_never_presses_enter():
    reply = {"steps": [{"action": "click", "target": "listitem: Sam"}, {"action": "type_text", "target": "come tonight"},
                       {"action": "press_key", "target": "enter"}]}
    steps = planner.validate(reply, "message Sam that I want him to come tonight", set())[1]
    assert steps == [("click", {"target": "Sam"}), ("type_text", {"text": "come tonight"})]


def test_one_time_codes_and_keys_never_leave():
    blocks = [("Your verification code", (0, 0, 1, 1)), ("4821", (0, 20, 1, 1)), ("Hello", (0, 40, 1, 1))]
    assert [t for t, _ in sensitive(blocks)] == ["4821"]
    assert "4821" not in clean("code 4821", True) and "gsk_abcdefgh123" not in clean("gsk_abcdefgh123")


def test_planner_swaps_by_config_only():
    reply = '{"steps":[{"action":"scroll","args":{"where":"down"}}]}'
    chain = base.Chain("planner", {"chain": [{"adapter": "mock", "reply": reply}]})
    assert planner.Planner(chain, {}).plan("go lower", {})[1][0] == ("scroll", {"where": "down"})


def test_barge_in_edits_the_draft_and_send_needs_a_draft(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    fake = Fake()
    p = Pipeline(ROUTER, fake, Recorder(), fake.halt)
    fake.draft = ""
    p.submit("send it")
    p.wait_idle()
    assert "send" not in fake.ran
    fake.draft, fake.ran = "come tonight", []
    p.submit("no wait, tomorrow")
    p.submit("send it")
    p.wait_idle()
    assert fake.ran == ["amend", "send"]

def test_weak_model_mistakes_are_rejected():
    controls = ["button: Send", "edit: Message"]
    reply = {"steps": [{"action": "click", "target": "Sam"}, {"action": "type_text", "target": "Message"}]}
    with pytest.raises(planner.PlanError):
        planner.validate(reply, "reply something nice to Sam", set(), controls)
    reply = {"steps": [{"action": "type_text", "target": "Hope you are well"}, {"action": "click", "target": "Send"}]}
    assert len(planner.validate(reply, "reply something nice", set(), controls)[1]) == 1


def test_risky_labels():
    for label in ("Send", "Delete chat", "Place order", "Log out", "the share button", "Post", "Buy Now", "Submit application"):
        assert grounding.risky(label), label
    for label in ("Post number one", "the first post", "How to delete a file in Windows", "Reply", "second video", "Signal"):
        assert not grounding.risky(label), label
