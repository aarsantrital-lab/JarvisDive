"""The free daily tools. No network, no real clipboard, screen or data files."""
import datetime as dt
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import catalog, config, router            # noqa: E402  (router first: features import it)
from jarvis.features import Features, tools           # noqa: E402
from jarvis.features.daily import Daily               # noqa: E402
from jarvis.text import digits, normalize, tidy       # noqa: E402
from router_eval import cases                         # noqa: E402


class Halted(Exception):
    pass


class Box(tools.Tools, Daily):
    def __init__(self):
        self.settings, self.copied, self.clip, self.stopped = {}, [], "", False

    def check(self):
        if self.stopped:
            raise Halted

    def ui_status(self, label, detail=""):
        pass

    def clipboard(self, text):
        self.copied.append(text)

    def read_clipboard(self):
        return self.clip


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)

    def offline(*a, **k):
        raise AssertionError("unmocked network call")
    monkeypatch.setattr(tools.requests, "get", offline)
    monkeypatch.setattr(tools.requests, "Session", offline)
    return Box()


class Reply:
    def __init__(self, data=None, content=b""):
        self.data, self.content = data, content

    def raise_for_status(self):
        pass

    def json(self):
        return self.data

    def iter_content(self, size):
        return iter([b"x" * size] * 20)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def said(clause):
    """What the router would hand match(): normalized and tidied, then with number words as digits."""
    body = tidy(normalize(clause))
    return tools.match(body) or tools.match(digits(body))


def fine(result):
    assert len(result.message) <= 110, result.message
    return result


PHRASES = [
    ("what's the weather", "weather", {"place": "", "day": "", "rain": False}),
    ("what is the weather in Kathmandu", "weather", {"place": "kathmandu"}),
    ("how's the weather in Kathmandu tomorrow", "weather", {"place": "kathmandu", "day": "tomorrow"}),
    ("weather tomorrow in Pokhara", "weather", {"place": "pokhara", "day": "tomorrow"}),
    ("will it rain tomorrow", "weather", {"day": "tomorrow", "rain": True}),
    ("is it going to rain today?", "weather", {"day": "today", "rain": True}),
    ("do I need an umbrella", "weather", {"rain": True}),
    ("what's the temperature outside", "weather", {}),
    ("weather forecast for Dharan", "weather", {"place": "dharan"}),
    ("what's the news", "news", {"scope": ""}),
    ("show me today's headlines", "news", {"scope": ""}),
    ("nepal news", "news", {"scope": "nepal"}),
    ("news from around the world", "news", {"scope": "world"}),
    ("what's today's nepali date", "nepali_date", {}),
    ("aaja kati gate ho", "nepali_date", {}),
    ("convert 15 March 2027 to BS", "nepali_date", {"to": "bs", "date": "15 march 2027"}),
    ("what is 1 Baisakh 2083 in AD", "nepali_date", {"to": "ad", "date": "1 baisakh 2083"}),
    ("nepali date for 25 April 2015", "nepali_date", {"to": "bs"}),
    ("what time is it in Tokyo", "world_clock", {"place": "tokyo"}),
    ("time in New York", "world_clock", {"place": "new york"}),
    ("london time", "world_clock", {"place": "london"}),
    ("tell me about Mount Everest from Wikipedia", "wikipedia", {"topic": "Mount Everest"}),
    ("wikipedia Alan Turing", "wikipedia", {"topic": "Alan Turing"}),
    ("add milk and eggs to my shopping list", "shopping", {"command": "add", "item": "milk and eggs"}),
    ("show my shopping list", "shopping", {"command": "show"}),
    ("remove milk from the shopping list", "shopping", {"command": "remove", "item": "milk"}),
    ("clear my shopping list", "shopping", {"command": "clear"}),
    ("mark reading habit done", "habit", {"command": "done", "habit": "reading"}),
    ("add habit exercise", "habit", {"command": "add", "habit": "exercise"}),
    ("show my habits", "habit", {"command": "show"}),
    ("delete my exercise habit", "habit", {"command": "remove", "habit": "exercise"}),
    ("journal: Finished the Physics chapter", "journal", {"command": "add", "text": "Finished the Physics chapter"}),
    ("write in my journal that I slept well", "journal", {"command": "add", "text": "I slept well"}),
    ("show my journal", "journal", {"command": "show"}),
    ("start water reminders", "breaks", {"command": "start", "kind": "water", "minutes": 0}),
    ("remind me to drink water every twenty minutes", "breaks", {"kind": "water", "minutes": 20}),
    ("remind me every half an hour to rest my eyes", "breaks", {"kind": "eyes", "minutes": 30}),
    ("turn on posture reminders every hour", "breaks", {"kind": "posture", "minutes": 60}),
    ("stop break reminders", "breaks", {"command": "stop", "kind": "all"}),
    ("turn off water reminders", "breaks", {"command": "stop", "kind": "water"}),
    ("split 1800 between 4 with 10% tip", "bill", {"amount": "1800", "people": 4, "tip": "10"}),
    ("split the bill of 1,500 between three people", "bill", {"amount": "1,500", "people": 3}),
    ("what's a 15 percent tip on 800", "bill", {"amount": "800", "tip": "15", "people": 1}),
    ("emi for 5 lakh at 12% for 5 years", "emi", {"amount": "5 lakh", "rate": "12", "months": 60}),
    ("calculate emi on 200000 for 24 months at 13.5 percent", "emi", {"amount": "200000", "rate": "13.5", "months": 24}),
    ("make a QR code for https://example.com/Abc", "qr", {"text": "https://example.com/Abc"}),
    ("make a qr code from my clipboard", "qr", {"text": ""}),
    ("generate a password", "password", {"length": 16, "symbols": True}),
    ("make me a 20 character strong password without symbols", "password", {"length": 20, "symbols": False}),
    ("run a speed test", "speed_test", {}),
    ("how fast is my internet", "speed_test", {}),
    ("what color is this", "pixel_color", {}),
    ("pick the colour under my mouse", "pixel_color", {}),
    ("what's my IP address", "system_info", {"what": "ip"}),
    ("how much disk space is left", "system_info", {"what": "disk"}),
    ("how much RAM do I have", "system_info", {"what": "ram"}),
    ("how long has my laptop been on", "system_info", {"what": "uptime"}),
    ("system info", "system_info", {"what": "all"}),
    ("start the stopwatch", "stopwatch", {"command": "start"}),
    ("stop the stop watch", "stopwatch", {"command": "stop"}),
    ("how many days until Christmas", "countdown", {"date": "christmas"}),
    ("countdown to 25 march", "countdown", {"date": "25 march"}),
    ("flip a coin", "coin_flip", {}),
    ("roll two dice", "roll_dice", {"count": 2, "sides": 6}),
    ("roll a d20", "roll_dice", {"sides": 20}),
    ("random number between 1 and 50", "random_number", {"low": 1, "high": 50}),
    ("pick one of momo, chowmein or pizza", "pick_one", {"options": "momo, chowmein or pizza"}),
    ("choose between tea and coffee", "pick_one", {}),
]

# things JARVIS already does (or a model should answer) that must not be taken over
NOT_MINE = [
    "what time is it", "what's the date today", "google the weather in kathmandu", "search for the news", "open wikipedia",
    "remind me to drink water in 10 minutes", "remind me to call mom at 6 pm", "set a timer for 10 minutes",
    "show my reminders", "cancel all reminders", "stop the timer", "add revise chapter three to my to do list", "take a note buy milk",
    "i spent 300 on lunch", "i bought momo for 200", "ram owes me 500", "convert 100 dollars to rupees", "5 km to miles",
    "what is 15 percent of 2400", "how much battery do i have", "why is my laptop so slow", "how many days until my exam",
    "how much time is left", "what's my study streak", "price of wireless mouse on daraz", "what is water in nepali",
    "translate my clipboard to nepali", "what's on my clipboard", "open storage settings", "what color is the sky",
    "choose 3", "pick the second one", "change my password", "what is the temperature of my laptop", "what is a habit",
    "study time", "what time is it in 5 minutes", "tell me about black holes", "open journal", "scan the qr code",
    "create a password protected folder", "my physics exam is on 5 march", "split the screen between chrome and notepad",
    "how long to boil an egg", "convert this to ad", "show my to do list", "mark revise physics as done",
]


@pytest.mark.parametrize("clause,action,args", PHRASES)
def test_phrases(clause, action, args):
    route = said(clause)
    assert route and route.action == action, (clause, route)
    for key, value in args.items():
        assert route.args[key] == value, (clause, route.args)


@pytest.mark.parametrize("clause", NOT_MINE)
def test_existing_commands_are_left_alone(clause):
    assert said(clause) is None


def test_router_corpus_is_left_alone():
    mine = {"what's my ip", "what is my ip"}
    taken = [(c, r.action) for c, _ in cases() if c not in mine and (r := said(c))]
    assert not taken


def test_toolbox_and_catalog_are_consistent():
    assert all(catalog.CATALOG[name] == entry for name, entry in tools.CATALOG.items())      # merged, never overwritten
    others = {name for base in Features.__mro__ if base not in (Features, tools.Tools) for name in vars(base) if name.startswith("do_")}
    mine = {name for name in vars(tools.Tools) if name.startswith("do_")}
    assert mine == {"do_" + name for name in tools.CATALOG} and not mine & others
    for category, name, description, example in tools.TOOLBOX:
        assert category and name and description and said(example), example
    assert {said(x[3]).action for x in tools.TOOLBOX} == set(tools.CATALOG)


def test_weather(box, monkeypatch):
    def get(url, params=None, **k):
        if "geocoding" in url:
            return Reply({"results": [{"name": params["name"], "latitude": 1, "longitude": 2, "country": "Nepal"}]})
        return Reply({"current": {"temperature_2m": 17.3, "apparent_temperature": 18, "relative_humidity_2m": 86, "weather_code": 3, "wind_speed_10m": 4},
                      "daily": {"weather_code": [3, 63, 0], "temperature_2m_max": [25, 22, 26], "temperature_2m_min": [14, 15, 13],
                                "precipitation_probability_max": [5, 80, None], "precipitation_sum": [0, 12, 0]}})
    monkeypatch.setattr(tools.requests, "get", get)
    result = fine(box.do_weather())
    assert "Kathmandu: 17\u00b0C" in result.message and len(result.panel[1]) == 5
    assert "Rain is likely tomorrow" in fine(box.do_weather(day="tomorrow", rain=True)).message
    box.settings = {"city": "Dharan"}
    assert "Dharan" in fine(box.do_weather()).message
    box.stopped = True
    with pytest.raises(Halted):
        box.do_weather()


def test_offline_is_a_plain_message(box, monkeypatch):
    def down(*a, **k):
        raise tools.requests.ConnectionError("no route")
    monkeypatch.setattr(tools.requests, "get", down)
    for result in (box.do_weather(), box.do_news(), box.do_wikipedia("x"), box.do_world_clock("atlantis")):
        assert not result.ok and "internet" in fine(result).message


def test_news_escapes_text_and_drops_unsafe_links(box, monkeypatch):
    feed = (b"<rss><channel><item><title>&lt;img src=x&gt; big story</title><link>file:///C:/Windows/calc.exe</link></item>"
            b"<item><title>Second</title><link>https://example.com/a?b=1&amp;c='2'</link></item></channel></rss>")

    def get(url, **k):
        if "onlinekhabar" in url:
            raise tools.requests.ConnectionError("down")     # falls back to the next Nepal source
        return Reply(content=feed)
    monkeypatch.setattr(tools.requests, "get", get)
    result = fine(box.do_news())
    page = "".join(result.panel[1])
    assert "Kathmandu Post" in page and "BBC" in page
    assert "<img" not in page and "file:" not in page and "href='https://example.com/a?b=1&amp;c=&#x27;2&#x27;'" in page


def test_wikipedia(box, monkeypatch):
    data = {"query": {"pages": [{"title": "Mount Everest", "extract": "Mount Everest is the highest mountain. It is <big>.\nMore."}]}}
    monkeypatch.setattr(tools.requests, "get", lambda url, **k: Reply(data))
    result = fine(box.do_wikipedia("everest"))
    assert result.message == "Mount Everest is the highest mountain." and "&lt;big&gt;" in result.panel[1][0]
    monkeypatch.setattr(tools.requests, "get", lambda url, **k: Reply({"batchcomplete": True}))
    assert not box.do_wikipedia("zzzz").ok


def test_nepali_dates_match_known_days(box):
    # Nepali new years, the 2015 earthquake (12 Baisakh 2072) and the constitution (3 Ashwin 2072)
    for bs, ad in [("1 Baisakh 2080", "14 April 2023"), ("1 Baisakh 2081", "13 April 2024"), ("1 Baisakh 2082", "14 April 2025"),
                   ("12 Baisakh 2072", "25 April 2015"), ("3 Ashwin 2072", "20 September 2015"), ("1 Baisakh 2000", "14 April 1943")]:
        assert ad in fine(box.do_nepali_date(bs, "ad")).message
        assert bs in fine(box.do_nepali_date(ad, "bs")).message
    assert "14 April 2023" in box.do_nepali_date("2080-01-01").message
    assert "BS" in fine(box.do_nepali_date()).message
    assert not box.do_nepali_date("33 Baisakh 2080", "ad").ok
    assert not box.do_nepali_date("15 March 1700", "bs").ok


def test_world_clock(box):
    assert "3h 15m ahead of Nepal" in fine(box.do_world_clock("tokyo")).message
    assert "same as Nepal" in box.do_world_clock("nepal").message


def test_shopping(box):
    assert box.do_shopping("add", "Milk and eggs, bread").panel[1] == ["1. Milk", "2. eggs", "3. bread"]
    assert box.do_shopping("add", "milk").message == "Already on the list"
    box.do_shopping("remove", "milk")
    assert config.read_json("shopping.json", []) == ["eggs", "bread"]
    assert not box.do_shopping("remove", "rice").ok and not box.do_shopping("add", "").ok
    assert not box.do_shopping("clear").ok                  # asks first
    assert box.do_shopping("clear", confirmed=True).panel[1] == ["eggs", "bread"] and config.read_json("shopping.json", None) == []


def test_habits_and_streaks(box):
    today = dt.date.today()
    day = lambda n: (today - dt.timedelta(days=n)).isoformat()
    assert tools.habit_streak([day(1), day(2), day(4)], today) == 2
    config.write_json("habits.json", {"reading": [day(2), day(1)]})
    assert "Streak: 3 days" in fine(box.do_habit("done", "Reading")).message
    box.do_habit("done", "reading")
    assert len(config.read_json("habits.json", {})["reading"]) == 3
    box.do_habit("add", "exercise")
    assert box.do_habit("done").options and "1 of 2" in box.do_habit("show").message
    asked = box.do_habit("remove", "exercise")
    assert asked.options and "exercise" in config.read_json("habits.json", {})
    box.do_habit(**asked.options[0][1].args)
    assert "exercise" not in config.read_json("habits.json", {})


def test_journal(box):
    assert not box.do_journal("add").ok
    box.do_journal("add", "<b>good</b> day")
    result = box.do_journal("show")
    assert "&lt;b&gt;good" in result.panel[1][0] and result.message == "1 journal entry"


def test_break_reminders_repeat_until_stopped(box):
    config.write_json("reminders.json", [{"at": 9e9, "text": "call", "kind": "reminder", "made": 1}])
    fine(box.do_breaks("start", "all"))
    box.do_breaks("start", "water", 10)                    # restarting replaces, never doubles
    items = config.read_json("reminders.json", [])
    assert sorted(r["kind"] for r in items) == ["eyes", "posture", "reminder", "water"]
    water = next(r for r in items if r["kind"] == "water")
    due = box.due_reminders(water["at"])
    assert "water" in [r["kind"] for r in due]
    assert next(r for r in config.read_json("reminders.json", []) if r["kind"] == "water")["at"] == water["at"] + 600
    assert box.do_breaks("stop", "all").ok
    assert [r["kind"] for r in config.read_json("reminders.json", [])] == ["reminder"]
    assert not box.do_breaks("stop", "water").ok


def test_money(box):
    assert fine(box.do_bill("1800", 4, "10")).message == "Rs. 495 each for 4. Total Rs. 1,980 with 10% tip"
    assert "Rs. 120" in box.do_bill("Rs. 800", 1, "15").message
    assert "EMI Rs. 11,122 a month for 60 months" in fine(box.do_emi("5 lakh", "12", 60)).message
    assert "Rs. 1,000 a month" in box.do_emi("12,000", "0", 12).message
    assert not box.do_bill("lots").ok and not box.do_bill("100", 0).ok and not box.do_emi("100", "12", 0).ok


def test_qr(box, tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "folder", lambda name: tmp_path / "Pictures")
    result = fine(box.do_qr("hello <there>"))
    assert list((tmp_path / "Pictures").glob("qr-*.png")) and "<img src=" in result.panel[1][0] and "&lt;there&gt;" in result.panel[1][1]
    box.clip = "S3cret-pass!"
    assert "S3cret" not in str(box.do_qr().panel)              # clipboard text is never echoed
    box.clip = ""
    assert not box.do_qr().ok
    assert not box.do_qr("x" * 3000).ok


def test_password_is_never_shown_or_logged(box, monkeypatch, caplog):
    made = []
    monkeypatch.setattr(tools, "copy_secret", made.append)
    caplog.set_level("DEBUG")
    result = fine(box.do_password(20))
    secret = made[0]
    assert len(secret) == 20 and any(c.isdigit() for c in secret) and any(not c.isalnum() for c in secret)
    assert secret not in repr(result) and secret not in caplog.text and result.panel is None
    box.do_password(12, symbols=False)
    assert made[1].isalnum() and len(made[1]) == 12 and len(box.do_password(2).message) and len(made[2]) == 8


def test_speed_test(box, monkeypatch):
    class Session(Reply):
        def __init__(self):
            self.headers, self.posts = {}, 0

        def get(self, url, **k):
            return Reply()

        def post(self, url, data, **k):
            return Reply()
    monkeypatch.setattr(tools.requests, "Session", Session)
    assert fine(box.do_speed_test()).message.startswith("Down ")
    box.stopped = True
    with pytest.raises(Halted):
        box.do_speed_test()


def test_pixel_color(box, monkeypatch):
    from PIL import Image, ImageGrab
    monkeypatch.setitem(sys.modules, "win32api", types.SimpleNamespace(GetCursorPos=lambda: (5, 6)))
    monkeypatch.setattr(ImageGrab, "grab", lambda bbox, all_screens: Image.new("RGB", (1, 1), (255, 128, 0)))
    result = fine(box.do_pixel_color())
    assert result.message.startswith("#FF8000, rgb(255, 128, 0)") and box.copied == ["#FF8000"]


def test_system_info(box, monkeypatch):
    monkeypatch.setattr(tools, "lan_ip", lambda: "192.168.1.7")
    assert "192.168.1.7" in fine(box.do_system_info("ip")).message
    for what in ("disk", "ram", "uptime", "all"):
        assert len(fine(box.do_system_info(what)).panel[1]) == 4


def test_stopwatch(box, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(tools.time, "time", lambda: now[0])
    assert not box.do_stopwatch("stop").ok
    box.do_stopwatch("start")
    now[0] += 65
    assert box.do_stopwatch("stop").message == "Stopped at 1 minute 5 seconds"
    box.do_stopwatch("start")
    now[0] += 5
    assert "1 minute 10 seconds" in box.do_stopwatch().message
    box.do_stopwatch("reset")
    assert box.do_stopwatch().message.startswith("Stopwatch: 0 seconds")


def test_countdown():
    today = dt.date(2026, 12, 31)
    assert tools.target_date("new year", today) == dt.date(2027, 1, 1)
    assert tools.target_date("christmas", today) == dt.date(2027, 12, 25)
    assert tools.target_date("nepali new year", today) == dt.date(2027, 4, 14)
    assert tools.target_date("1 baisakh 2084", today) == dt.date(2027, 4, 14)
    assert tools.target_date("my exam", today) is None and tools.target_date("boil an egg", today) is None
    assert "until" in fine(Box().do_countdown("christmas")).message and not Box().do_countdown("soon").ok


def test_chance(box):
    assert box.do_coin_flip().message in ("Heads", "Tails")
    assert fine(box.do_roll_dice(20, 1000)).ok and not box.do_roll_dice(0).ok
    assert box.do_random_number(7, 7).message.startswith("7 ")
    assert box.do_random_number(9, 3).ok
    assert box.do_pick_one("tea or coffee").message in ("I pick tea", "I pick coffee")
    assert tools.choices("a, b, and c") == ["a", "b", "c"] and not box.do_pick_one("tea").ok


def test_arguments_from_the_planner_fit(box, monkeypatch):
    """Whatever catalog.clean_args would pass through is a valid call."""
    import inspect
    for name, (_, spec) in tools.CATALOG.items():
        accepted = inspect.signature(getattr(box, "do_" + name)).parameters
        required = {k for k, p in accepted.items() if p.default is p.empty}
        optional = {k for k, v in spec.items() if (None in v if isinstance(v, list) else v.endswith("?"))}
        assert set(spec) <= set(accepted) and required <= set(spec) - optional, name
