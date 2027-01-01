import sqlite3
import time

import pytest

from jarvis.features import more
from jarvis.pipeline import punctuate
from jarvis.router import Router


@pytest.mark.parametrize("said,action", [
    ("translate this to nepali", "translate"), ("how do you say good morning in japanese", "translate"), ("review this code", "review_code"),
    ("look up the person Alan Turing", "wikipedia"), ("start a voice note", "voice_note"), ("stop taking notes", "voice_note"),
    ("jump to where they say gradient descent", "video_find"), ("extract the table from this page", "extract"),
    ("save the prices to a file", "extract"), ("read my notifications", "notifications"), ("what did i miss", "notifications"),
    ("drag photo to downloads", "drag"), ("drag 3 onto 12", "drag"), ("extend the display", "display"),
    ("second screen only", "display"), ("list bluetooth devices", "bluetooth_devices"),
])
def test_phrasings(said, action):
    route = Router(lambda t: [("chat", 0), ("chat", 0)], {}, lambda: True).route(said)
    assert route.action == action, (said, route)


def test_spoken_punctuation():
    assert punctuate("hello comma how are you question mark") == "hello, how are you?"
    assert punctuate("a period of time") == "a period of time"
    assert punctuate("done period") == "done."
    assert punctuate("one new line two") == "one\ntwo"


def test_a_phrase_is_found_across_caption_lines():
    xml = '<timedtext><body><p t="1000"><s>the gradient</s></p><p t="4000">descent step</p></body></timedtext>'
    assert more.find_spoken(more.captions(xml), "gradient descent") == [1]
    assert more.find_spoken(more.captions('<transcript><text start="7.5">Hello there</text></transcript>'), "hello") == [7]


def test_extracted_cells_cannot_become_formulas():
    assert more.csv_safe('name,value\n"=cmd()",-5') == [["name", "value"], ["'=cmd()", "-5"]]


def test_notifications_are_read_from_a_copy_and_redacted(tmp_path):
    path = tmp_path / "w.db"
    db = sqlite3.connect(path)
    db.execute("create table NotificationHandler(RecordId, PrimaryId)")
    db.execute("create table Notification(HandlerId, Type, Payload, ArrivalTime)")
    db.execute("insert into NotificationHandler values (1, 'Microsoft.Teams_8wek!app')")
    db.execute("insert into Notification values (1, 'toast', ?, ?)",
               ("<toast><visual><binding><text>Code</text><text>123456</text></binding></visual></toast>", int((time.time() + 11_644_473_600) * 1e7)))
    db.commit()
    db.close()
    [(app, title, body, _)] = more.toasts(path)
    assert (app, title, body) == ("Teams", "Code", "[redacted]")


def test_a_voice_note_keeps_clauses_until_told_to_stop():
    from jarvis.pipeline import Pipeline
    from jarvis.results import Result
    ran = []

    class Executor:
        transcript = []

        def run(self, action, args):
            ran.append((action, args))
            return Result(True, "")

        def panic(self):
            pass

    executor = Executor()
    pipeline = Pipeline(Router(lambda t: [("chat", 0), ("chat", 0)], {}), executor)
    pipeline.submit("open the meeting with the budget")
    pipeline.submit("stop taking notes")
    pipeline.wait_idle()
    assert executor.transcript == ["open the meeting with the budget"] and ran == [("voice_note", {"on": False})]
