import json

import pytest

from jarvis import config
from jarvis.bridge import Element
from jarvis.features import pick, picked_number, study
from jarvis.pipeline import Pipeline
from test_bridge import ROUTER
from test_core import Fake, Recorder


@pytest.mark.parametrize("clause,action", [
    ("show numbers", "show_numbers"), ("show chats", "show_numbers"), ("click on the first chat", "open_row"),
    ("open the second conversation", "open_row"), ("teach me photosynthesis", "teach"), ("quiz me on this page", "quiz"),
    ("make flashcards about Nepal", "make_cards"), ("review flashcards", "review"), ("translate my clipboard to Nepali", "transform_clipboard"),
    ("make the copied text more polite", "transform_clipboard"), ("minimize notepad", "window"),
])
def test_phrases(clause, action):
    route = ROUTER.route(clause)
    assert (route.kind, route.action) == ("act", action), route


def test_numbers_as_spoken():
    assert [picked_number(x) for x in ("7", "number seven", "click on 12", "open three", "open notepad")] == [7, 7, 12, 3, None]


def test_nepali_names_match_by_sound():
    names = [("Aarzu Thapa", 1), ("Sushil Rai", 2), ("Bibek Shrestha", 3), ("Copilot", 4)]
    for said, expected in (("arzu", 1), ("susil", 2), ("vivek", 3)):
        assert pick.alike(said, names)[0][1][1] == expected, said


def test_chat_rows_beat_toolbar_buttons():
    rows = [Element(f"Person {i} hello", "button", (80, 200 + 72 * i, 320, 72)) for i in range(4)]
    others = [Element("Chat", "button", (1800, 80, 40, 40)), Element("Send", "button", (900, 900, 80, 40))]
    assert [r.name for r in pick.list_rows(others + rows)] == [r.name for r in rows]


class Student(study.Study):
    def __init__(self, replies): self.replies = iter(replies)
    def llm(self, *a): return next(self.replies)
    def check(self): ...


def test_quiz_runs_and_scores(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    cards = json.dumps({"cards": [{"q": "Capital?", "a": "Kathmandu"}, {"q": "2+2?", "a": "4"}]})
    s = Student([cards, '{"correct": true}'])
    assert s.do_quiz("Nepal").ok and s.awaiting_answer
    s.do_answer("kathmandu")
    assert s.do_answer("skip").message == "You got 1 of 2" and not s.awaiting_answer
    s = Student([cards])
    s.do_make_cards("Nepal")
    s.do_review()
    assert "got it" in s.do_answer("show answer").panel[1][-1]
    s.do_answer("got it")
    assert sum(c["box"] for c in config.read_json("flashcards.json", [])) == 1


def test_numbers_and_quiz_answers_are_routed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    fake = Fake()
    p = Pipeline(ROUTER, fake, Recorder(), fake.halt)
    fake.numbers = [(1, 1, "x")] * 9
    p.submit("seven")
    fake.numbers, fake.awaiting_answer = [], True
    p.submit("Kathmandu")
    p.submit("open notepad")
    p.wait_idle()
    assert fake.ran[:2] == ["pick", "answer"] and fake.ran[2] in ("open", "plan")    # a command, not a quiz answer


def test_real_instagram_names():
    from jarvis import grounding
    fancy = "\U0001d4e1\U0001d4ea\U0001d4ff\U0001d4f2 You sent an attachment."
    items = [(fancy, "button", (1, 1), "uia"), ("Active Expert gamers(alex excluded) You sent", "button", (1, 90), "uia")]
    assert grounding.rank("ravi", items)[0].center == (1, 1)
    assert grounding.score("expert gamers", items[1][0]) == 3
    assert ROUTER.route("open Alex's chat").args["target"] == "alex"
    assert ROUTER.route("open the chat with Maya").args["target"] == "maya"
    assert ROUTER.route("open the first chat").action == "open_row"


def test_row_title_drops_the_preview():
    row = Element("Alex Sharma You: I knew where to send this", "button", (72, 700, 399, 72))
    texts = [Element("Alex Sharma", "text", (160, 715, 150, 20)), Element("You: I knew where to send this", "text", (160, 740, 250, 18))]
    assert pick.row_title(row, texts) == "Alex Sharma"
