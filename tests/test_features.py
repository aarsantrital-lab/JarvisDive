import datetime as dt

import pytest

from jarvis import config, router
from jarvis.features import daily, desktop, mail, match, web
from test_bridge import ROUTER


@pytest.mark.parametrize("clause,action", [
    ("set a timer for 5 minutes", "remind"), ("remind me to call mom at 6 pm", "remind"), ("set an alarm for 6:30 am", "remind"),
    ("cancel all timers", "reminders"), ("take a note: buy milk", "note"), ("add milk to my to do list", "note"),
    ("show my to do list", "notes"), ("I spent 300 on lunch", "khata_add"), ("Ram owes me 500", "khata_add"),
    ("Ram paid me back 200", "khata_add"), ("set my budget to 20000", "khata_budget"), ("how much did I spend this month", "khata_show"),
    ("check the price of wireless mouse on Daraz", "price_check"), ("how much is an iPhone 15 on Hamrobazaar", "price_check"),
    ("open the second link", "open_item"), ("check my email", "mail_triage"), ("what's my OTP from Daraz", "mail_code"),
    ("find receipts from Daraz", "mail_search"), ("draft a reply to Sita saying I will come", "mail_draft"),
    ("summarize my unread messages", "unread_chats"), ("compare these tabs", "research"), ("explain my screen", "explain_screen"),
    ("copy the text on my screen", "copy_text"), ("set brightness to 40%", "brightness"), ("why is my laptop so slow", "diagnose"),
    ("show my downloads", "browse"), ("find file resume in documents", "find_file"), ("fill this form", "fill_form"),
    ("play Sailor Song on Spotify", "spotify_play"), ("play one dance", "play"), ("run study routine", "run_routine"),
    ("save the last 2 commands as study routine", "save_routine"), ("empty the recycle bin", "empty_bin"),
])
def test_feature_phrases(clause, action):
    route = ROUTER.route(clause)
    assert (route.kind, route.action) == ("act", action), route


@pytest.mark.parametrize("clause", ["pause", "play the music", "open notepad", "type remind me later", "close tab",
                                    "search for bijan bowen", "set the volume to 30%", "scroll down", "shut down"])
def test_features_do_not_steal_core_commands(clause):
    assert match(clause) is None


def test_destructive_ones_confirm():
    assert ROUTER.route("empty the recycle bin").confirm and ROUTER.route("put the laptop to sleep").confirm


def test_times():
    now = dt.datetime(2026, 12, 30, 15, 0)
    assert daily.when("call mom in 1 hour and 30 minutes", now) == (now + dt.timedelta(minutes=90), "call mom")
    assert daily.when("study at 5", now)[0].hour == 17
    assert daily.when("wake at 6:30 am", now)[0] == dt.datetime(2026, 12, 31, 6, 30)
    assert daily.when("tomorrow at 9 pay rent", now)[0] == dt.datetime(2026, 12, 31, 9, 0)
    assert daily.when("no time here", now)[0] is None


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)

    class Box(daily.Daily):
        pass
    return Box()


def test_khata_and_budget(box):
    box.do_khata_budget("1,000")
    assert "Rs. 700 of budget left" in box.do_khata_add("spent", "300", what="lunch").message
    box.do_khata_add("lent", "500", who="ram")
    box.do_khata_add("got", "200", who="ram")
    assert box.do_khata_show("ram").message == "Ram owes you Rs. 300"


def test_reminders_fire_once_and_notes_complete(box):
    box.do_remind("in 1 second stretch")
    assert box.due_reminders(now=dt.datetime.now().timestamp() + 5)[0]["text"] == "stretch"
    assert box.due_reminders(now=dt.datetime.now().timestamp() + 5) == []
    box.do_note("milk", "todo")
    assert box.do_note_done("1").ok and "Nothing here" in box.do_notes().panel[1]


def test_shop_parsing():
    page = ('<a href="/detail/x/iphone/AA"><h2>iPhone 15</h2></a><span>Like new</span><span>1,12,999</span>'
            '<a href="/detail/x/iphone/AA">again</a>')
    assert web.parse_hamrobazaar(page) == [("iPhone 15", 112999.0, "https://hamrobazaar.com/detail/x/iphone/AA")]


def test_one_time_codes_and_form_fields():
    assert mail.find_code("Your Daraz code", "Use OTP 482913 to log in") == "482913"
    assert mail.find_code("Order 2026", "Thanks for shopping") is None
    assert desktop.field_for("Email address *") == "email" and desktop.field_for("Full Name") == "name"
    assert desktop.field_for("Password") is None and desktop.field_for("OTP code") is None


def test_chained_daily_commands_split():
    from jarvis.segment import split
    assert split("open spotify and set a timer for 5 minutes") == ["open spotify", "set a timer for 5 minutes"]


def test_gmail_draft_is_saved_not_sent_and_otp_mail_stays_local(monkeypatch):
    monkeypatch.setenv("GMAIL_ADDRESS", "me@example.com")
    saved, asked = [], []

    class Box:
        def append(self, folder, flags, when, raw):
            saved.append((folder, raw))
            return "OK", []

        def logout(self): ...

    class Fake(mail.Mail):
        def _imap(self): return Box()
        def check(self): ...
        def llm(self, instruction, text):
            asked.append(text)
            return "I will come."

        def fetch_mail(self, search, limit=10):
            return [{"from": "Sita <s@x.com>", "subject": self.subject, "date": "", "id": "<1>", "body": self.body}]

    fake = Fake()
    fake.subject, fake.body = "Party", "Are you coming?"
    assert fake.do_mail_draft("sita", "I will come").ok and saved[0][0] == '"[Gmail]/Drafts"'
    fake.subject, fake.body, asked[:] = "Your OTP", "OTP is 551122", []
    assert not fake.do_mail_draft("bank", "ok").ok and asked == []


def test_spoken_dates_and_arithmetic():
    from jarvis.features.learn import parse_date
    from jarvis.features.commands import arithmetic
    today = dt.date(2026, 12, 31)
    for said in ("the March 15", "15th of March", "March 15th", "15 march 2027"):
        assert parse_date(said, today) == dt.date(2027, 3, 15), said
    assert parse_date("the 15th", today) == dt.date(2027, 1, 15)
    assert parse_date("next friday", today) == dt.date(2027, 1, 1)
    assert parse_date("banana", today) is None
    assert arithmetic("what is 25 times 16") and arithmetic("what's 15 percent of 2400") == "15% of 2400"
    assert arithmetic("5 km to miles") == "5 km to miles"
    assert arithmetic("what is photosynthesis") is None and arithmetic("who won in 2011") is None


def test_only_an_address_to_jarvis_is_trimmed():
    from jarvis.text import tidy
    assert tidy("open notepad, jarvis.") == "open notepad"
    assert tidy("run echo hello from jarvis") == "run echo hello from jarvis"
    assert tidy("scroll down please thank you") == "scroll down"
