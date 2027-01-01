"""Daily-life tools, all free with no key: weather, news, Nepali dates, world clock, Wikipedia, lists, habits, journal,
break reminders, money maths, QR codes, passwords, speed test, pixel colour, stopwatch, countdown, chance and PC info.

Tools must come before Features in Executor's bases (break reminders repeat through due_reminders), and match()
must run before the other matchers."""
import datetime as dt
import functools
import html
import logging
import os
import random
import re
import secrets
import socket
import string
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zoneinfo

import requests

from .. import config, winio
from ..results import Result
from ..router import act
from .daily import LOCK, WORDS, duration, money
from .desktop import folder
from .learn import parse_date

log = logging.getLogger("tools")
AGENT = {"User-Agent": "JARVIS-student-assistant/1.0 (personal, non-commercial)"}
SPEED = "https://speed.cloudflare.com"
KTM = dt.timezone(dt.timedelta(hours=5, minutes=45))        # Nepal has no daylight saving
FEEDS = {"nepal": [("Onlinekhabar", "https://english.onlinekhabar.com/feed"), ("The Kathmandu Post", "https://kathmandupost.com/rss")],
         "world": [("BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml"), ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml")]}
WMO = {0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle",
       55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers",
       81: "showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers", 95: "thunderstorm", 96: "thunderstorm with hail",
       99: "thunderstorm with hail"}
ZONES = {name: zone for zone, names in {
    "Asia/Kathmandu": "nepal kathmandu kathmandu pokhara", "Asia/Kolkata": "india delhi new_delhi mumbai bangalore kolkata",
    "Asia/Tokyo": "japan tokyo", "Asia/Seoul": "korea south_korea seoul", "Asia/Shanghai": "china beijing shanghai",
    "Asia/Hong_Kong": "hong_kong", "Asia/Singapore": "singapore", "Asia/Kuala_Lumpur": "malaysia kuala_lumpur",
    "Asia/Bangkok": "thailand bangkok", "Asia/Dubai": "dubai uae abu_dhabi", "Asia/Qatar": "qatar doha",
    "Asia/Riyadh": "saudi saudi_arabia riyadh", "Asia/Dhaka": "bangladesh dhaka", "Asia/Karachi": "pakistan karachi",
    "Europe/London": "uk the_uk england london britain", "Europe/Paris": "france paris", "Europe/Berlin": "germany berlin",
    "Europe/Lisbon": "portugal lisbon", "Europe/Moscow": "russia moscow", "Australia/Sydney": "australia sydney canberra",
    "Australia/Melbourne": "melbourne", "Pacific/Auckland": "new_zealand auckland",
    "America/New_York": "new_york washington boston usa america the_us the_usa", "America/Chicago": "chicago texas dallas",
    "America/Los_Angeles": "california los_angeles san_francisco seattle", "America/Toronto": "toronto canada",
    "UTC": "utc gmt"}.items() for name in (n.replace("_", " ") for n in names.split())}
BS_MONTHS = "Baisakh Jestha Ashadh Shrawan Bhadra Ashwin Kartik Mangsir Poush Magh Falgun Chaitra".split()
BS_NAMES = {name: i for i, names in enumerate(
    "baisakh baishakh vaisakh|jestha jeth|ashadh asar ashar asadh|shrawan sawan saun|bhadra bhadau bhado|ashwin ashoj asoj aswin|"
    "kartik kattik|mangsir mansir|poush paush push pus|magh|falgun fagun phalgun|chaitra chait chaita".split("|"), 1) for name in names.split()}
BREAKS = {"water": (45, "Drink a glass of water"), "eyes": (20, "Look 20 feet away for 20 seconds"),
          "posture": (30, "Sit up straight, relax your shoulders and stretch")}

TOOLBOX = [
    ("Info", "Weather", "Now and 3-day forecast, rain chances", "will it rain tomorrow"),
    ("Info", "News", "Headlines from Nepal and the world", "what's the news"),
    ("Info", "Nepali date", "Today in Bikram Sambat, AD and BS conversion", "what's today's nepali date"),
    ("Info", "World clock", "Time in another city", "what time is it in Tokyo"),
    ("Info", "Wikipedia", "Short summary of a topic", "tell me about Mount Everest from wikipedia"),
    ("Lists", "Shopping list", "Add, show, remove and clear items", "add milk and eggs to my shopping list"),
    ("Lists", "Habit tracker", "Mark habits done and keep streaks", "mark reading habit done"),
    ("Lists", "Journal", "Dated diary entries", "journal: finished the physics chapter"),
    ("Health", "Break reminders", "Repeating water, eye and posture reminders", "start water reminders"),
    ("Money", "Bill split and tip", "Share a bill, add a tip", "split 1800 between 4 with 10% tip"),
    ("Money", "Loan EMI", "Monthly instalment and total interest", "emi for 5 lakh at 12% for 5 years"),
    ("Utility", "QR code", "From words or the clipboard, saved in Pictures", "make a qr code from my clipboard"),
    ("Utility", "Password", "Strong password straight to the clipboard", "generate a 20 character password"),
    ("Utility", "Speed test", "Internet download, upload and ping", "run a speed test"),
    ("Utility", "Pixel colour", "Hex and RGB under the mouse pointer", "what color is this"),
    ("Utility", "PC info", "Local IP, free disk, RAM and uptime", "how much disk space is left"),
    ("Time", "Stopwatch", "Start, stop, check and reset", "start the stopwatch"),
    ("Time", "Countdown", "Days until a date", "how many days until christmas"),
    ("Fun", "Coin flip", "Heads or tails", "flip a coin"),
    ("Fun", "Dice", "Roll one or more dice", "roll two dice"),
    ("Fun", "Random number", "A number in a range", "random number between 1 and 50"),
    ("Fun", "Pick one", "Chooses among your options", "pick one of momo, chowmein or pizza"),
]

CATALOG = {
    "weather": ("weather now and 3-day forecast; rain=true for rain or umbrella questions", {"place": "str?", "day": ["today", "tomorrow", "day after", None], "rain": "bool?"}),
    "news": ("news headlines", {"scope": ["nepal", "world", None]}),
    "nepali_date": ("today's Nepali (Bikram Sambat) date, or convert a date between AD and BS", {"date": "str?", "to": ["bs", "ad", None]}),
    "world_clock": ("time in another city or country", {"place": "str"}),
    "wikipedia": ("Wikipedia summary of a topic", {"topic": "str"}),
    "shopping": ("shopping list", {"command": ["add", "show", "remove", "clear"], "item": "str?"}),
    "habit": ("habit tracker with streaks", {"command": ["done", "add", "show", "remove"], "habit": "str?"}),
    "journal": ("add to or show the dated journal", {"command": ["add", "show"], "text": "str?"}),
    "breaks": ("repeating water, eye or posture break reminders", {"command": ["start", "stop"], "kind": ["water", "eyes", "posture", "all"], "minutes": "int?"}),
    "bill": ("split a bill and/or work out a tip", {"amount": "str", "people": "int?", "tip": "str?"}),
    "emi": ("monthly loan instalment; rate is percent per year", {"amount": "str", "rate": "str", "months": "int"}),
    "qr": ("make a QR code; no text means the clipboard", {"text": "str?"}),
    "password": ("generate a password and copy it", {"length": "int?", "symbols": "bool?"}),
    "speed_test": ("test internet speed", {}),
    "pixel_color": ("colour under the mouse pointer", {}),
    "stopwatch": ("stopwatch", {"command": ["start", "stop", "status", "reset", "restart"]}),
    "countdown": ("days until a date such as '25 march' or 'christmas'", {"date": "str"}),
    "coin_flip": ("flip a coin", {}),
    "roll_dice": ("roll dice", {"count": "int?", "sides": "int?"}),
    "random_number": ("random whole number in a range", {"low": "int?", "high": "int?"}),
    "pick_one": ("pick one of several options, comma separated", {"options": "str"}),
    "system_info": ("local IP address, free disk space, RAM, uptime", {"what": ["ip", "disk", "ram", "uptime", "all", None]}),
}


# helpers
def short(text, limit=108):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "\u2026"


def online(what):
    """A network or bad-reply failure becomes a plain message. Halted still goes through."""
    def wrap(method):
        @functools.wraps(method)
        def run(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except (requests.RequestException, ET.ParseError, ValueError, KeyError, IndexError, TypeError) as e:
                log.warning("%s failed: %s", what, e)
                return Result(False, f"I couldn't get {what}. Check the internet and try again")
        return run
    return wrap


def fetch(url, params=None):
    reply = requests.get(url, params=params, headers=AGENT, timeout=8)
    reply.raise_for_status()
    return reply


def geocode(place):
    found = fetch("https://geocoding-api.open-meteo.com/v1/search", {"name": place, "count": 1, "language": "en", "format": "json"}).json()
    return (found.get("results") or [None])[0]


def parse_bs(text):
    """'1 baisakh 2083', 'baisakh 1', '2083-01-01' -> (year or None, month, day), else None."""
    t = re.sub(r"(\d)(?:st|nd|rd|th|\s+gate)\b", r"\1", text.lower())
    t = " ".join(re.sub(r"\bb\.?s\.?(?!\w)|\b(?:of|the|gate)\b|,", " ", t).split())
    if x := re.fullmatch(r"(\d{4})[-/. ](\d{1,2})[-/. ](\d{1,2})", t):
        return int(x[1]), int(x[2]), int(x[3])
    for pattern, order in ((r"(\d{1,2}) ([a-z]+)(?: (\d{4}))?", (3, 2, 1)), (r"([a-z]+) (\d{1,2})(?: (\d{4}))?", (3, 1, 2)),
                           (r"(\d{4}) ([a-z]+) (\d{1,2})", (1, 2, 3))):
        if (x := re.fullmatch(pattern, t)) and x[order[1]] in BS_NAMES:
            return int(x[order[0]]) if x[order[0]] else None, BS_NAMES[x[order[1]]], int(x[order[2]])
    return None


def parse_ad(text, today):
    """An English date; a month and day without a year means this year."""
    t = " ".join(re.sub(r"\ba\.?d\.?(?!\w)", " ", text.lower()).split()).strip(" .")
    if t == "yesterday":
        return today - dt.timedelta(days=1)
    if t.isdigit():
        return None
    if re.search(r"january|february|march|april|may|june|july|august|september|october|november|december", t) and not re.search(r"\d{4}", t):
        t += f" {today.year}"
    return parse_date(t, today)


def target_date(text, today):
    """The date a countdown is aimed at, or None."""
    t = re.sub(r"^the ", "", text.lower().replace("\u2019", "'").strip(" .?"))
    if re.search(r"\b(?:exam|test)s?\b", t) or t.isdigit():
        return None
    fixed = {"christmas": (12, 25), "christmas day": (12, 25), "new year": (1, 1), "new years": (1, 1), "new year's": (1, 1),
             "new year's day": (1, 1), "new year's eve": (12, 31), "valentine's day": (2, 14), "valentines day": (2, 14)}
    if t in fixed:
        date = dt.date(today.year, *fixed[t])
        return date if date >= today else date.replace(year=today.year + 1)
    bs = (None, 1, 1) if t in ("nepali new year", "next nepali new year") else parse_bs(t) if any(w in BS_NAMES for w in t.split()) else None
    if bs:
        try:
            import nepali_datetime as nd
            year = bs[0] or nd.date.from_datetime_date(today).year
            date = nd.date(year, bs[1], bs[2]).to_datetime_date()
            return date if date >= today or bs[0] else nd.date(year + 1, bs[1], bs[2]).to_datetime_date()
        except (ImportError, ValueError, OverflowError):
            return None
    return parse_date(t, today)


def span(seconds):
    days, rest = divmod(int(seconds), 86400)
    hours, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)
    parts = [f"{n} {unit}{'s' if n != 1 else ''}" for n, unit in ((days, "day"), (hours, "hour"), (minutes, "minute")) if n]
    if not days and not hours:
        parts.append(f"{seconds} second{'s' if seconds != 1 else ''}")
    return " ".join(parts)


def rupees(value):
    return f"Rs. {value:,.2f}".removesuffix(".00")


def amount_of(text):
    """'1,200', 'Rs. 500', '5 lakh', '2k' -> float."""
    low = str(text).lower()
    scale = next((n for p, n in ((r"lakhs?|lacs?", 1e5), (r"crores?", 1e7), (r"million", 1e6), (r"\d ?k\b|thousand", 1e3))
                  if re.search(p, low)), 1)
    return money(low) * scale


def number_in(text):
    found = re.search(r"\d+(?:\.\d+)?", str(text))
    return float(found[0]) if found else 0.0


def habit_streak(days, today):
    done = {dt.date.fromisoformat(d) for d in days}
    day = today if today in done else today - dt.timedelta(days=1)      # today still has time
    count = 0
    while day in done:
        day, count = day - dt.timedelta(days=1), count + 1
    return count


def copy_secret(text):
    """Onto the clipboard, marked so clipboard histories (Windows' and ours) leave it alone."""
    import win32clipboard
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        for name in ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
            win32clipboard.SetClipboardData(win32clipboard.RegisterClipboardFormat(name), bytes(4))
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("8.8.8.8", 80))          # picks the outgoing interface; sends nothing
            return s.getsockname()[0]
        except OSError:
            return "not connected"


class Tools:
    # information
    @online("the weather")
    def do_weather(self, place="", day="", rain=False):
        place = (place or "").strip() or (getattr(self, "settings", None) or {}).get("city") or "Kathmandu"
        spot = geocode(place)
        self.check()
        if not spot:
            return Result(False, short(f"I couldn't find a place called {place}"))
        data = fetch("https://api.open-meteo.com/v1/forecast", {
            "latitude": spot["latitude"], "longitude": spot["longitude"], "timezone": "auto", "forecast_days": 3,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum"}).json()
        self.check()
        now, daily, name = data["current"], data["daily"], place.title()     # the service spells it with diacritics
        days = [{"sky": WMO.get(daily["weather_code"][i], "mixed"), "high": round(daily["temperature_2m_max"][i]),
                 "low": round(daily["temperature_2m_min"][i]), "chance": daily["precipitation_probability_max"][i] or 0,
                 "mm": daily["precipitation_sum"][i] or 0} for i in range(3)]
        labels = ["Today", "Tomorrow", "Day after"]
        index = {"tomorrow": 1, "day after": 2}.get(day, 0)
        d, when = days[index], labels[index].lower().replace("day after", "the day after tomorrow")
        if rain:
            verdict = "Rain is likely" if d["chance"] >= 60 else "Rain is possible" if d["chance"] >= 30 else "Rain is unlikely"
            tip = ". Take an umbrella" if d["chance"] >= 50 else ""
            message = f"{verdict} {when} in {name} ({d['chance']}%){tip}"
        elif index:
            message = f"{name} {when}: {d['sky']}, {d['low']} to {d['high']}\u00b0C, {d['chance']}% rain"
        else:
            message = f"{name}: {round(now['temperature_2m'])}\u00b0C, {WMO.get(now['weather_code'], 'mixed')}. Today {d['low']} to {d['high']}\u00b0, {d['chance']}% rain"
        lines = [f"<b>Now</b> {round(now['temperature_2m'])}\u00b0C (feels {round(now['apparent_temperature'])}\u00b0), "
                 f"{WMO.get(now['weather_code'], 'mixed')}, humidity {now['relative_humidity_2m']}%, wind {now['wind_speed_10m']} km/h"]
        lines += [f"<b>{label}</b> {x['sky']}, {x['low']} to {x['high']}\u00b0C, rain {x['chance']}% ({x['mm']} mm)" for label, x in zip(labels, days)]
        lines.append("<a href='https://open-meteo.com/'>Weather data: Open-Meteo</a>")
        where = ", ".join(v for v in (name, spot.get("country")) if v)
        return Result(True, short(message), panel=(f"Weather in {where}", lines))

    @online("the news")
    def do_news(self, scope=""):
        lines, top = [], []
        for region in [scope] if scope in FEEDS else list(FEEDS):
            for source, url in FEEDS[region]:
                try:
                    items = []
                    for item in ET.fromstring(fetch(url).content).iter("item"):
                        title = " ".join((item.findtext("title") or "").split())
                        if title:
                            items.append((title, (item.findtext("link") or "").strip()))
                        if len(items) == 5:
                            break
                except (requests.RequestException, ET.ParseError) as e:
                    log.warning("feed %s failed: %s", source, e)
                    items = []
                self.check()
                if items:
                    top.append(items[0][0])
                    lines.append(f"<b>{region.title()} \u00b7 {source}</b>")
                    for title, link in items:       # only web links: the panel opens whatever it is given
                        safe = link.startswith(("https://", "http://"))
                        lines.append(f"<a href='{html.escape(link)}'>{html.escape(title)}</a>" if safe else html.escape(title))
                    break
        if not lines:
            return Result(False, "I couldn't get the news. Check the internet and try again")
        return Result(True, short(top[0]), panel=("News", lines))

    def do_nepali_date(self, date="", to=""):
        try:
            import nepali_datetime as nd
        except ImportError:
            return Result(False, "Install the nepali-datetime package first")
        today = dt.datetime.now(KTM).date()
        date = (date or "").strip()
        bs_text = lambda b: f"{b.day} {BS_MONTHS[b.month - 1]} {b.year}"
        ad_text = lambda a: f"{a:%A}, {a.day} {a:%B %Y}"
        try:
            if date.lower() in ("", "today"):
                b = nd.date.from_datetime_date(today)
                message = f"Today is {bs_text(b)} BS ({ad_text(today)})"
                return Result(True, message, panel=("Nepali date", [f"<b>{bs_text(b)} BS</b>", f"{ad_text(today)} AD"]))
            bs, ad = parse_bs(date), parse_ad(date, today)
            if not to:
                named = any(w in BS_NAMES for w in re.findall(r"[a-z]+", date.lower()))
                to = "ad" if bs and (named or not ad or (bs[0] or 0) >= 2040) else "bs"
            if to == "ad" and bs:
                year = bs[0] or nd.date.from_datetime_date(today).year
                b = nd.date(year, bs[1], bs[2])
                message = f"{bs_text(b)} BS is {ad_text(b.to_datetime_date())}"
            elif to == "bs" and ad:
                message = f"{ad_text(ad)} is {bs_text(nd.date.from_datetime_date(ad))} BS"
            else:
                return Result(False, "Say the date like '15 March 2027' or '1 Baisakh 2084'")
        except (ValueError, OverflowError, KeyError):
            return Result(False, "That date doesn't exist or is outside 1975 to 2100 BS")
        return Result(True, message, panel=("Date conversion", [html.escape(message)]))

    @online("that city's time")
    def do_world_clock(self, place):
        key = place.lower().strip(" .?")
        zone, name = ZONES.get(key), key.upper() if key in ("uk", "usa", "uae", "utc", "gmt") else key.title()
        if not zone:
            spot = geocode(place)
            self.check()
            if not spot:
                return Result(False, short(f"I couldn't find a place called {place}"))
            zone = spot["timezone"]
        try:
            there = dt.datetime.now(zoneinfo.ZoneInfo(zone))
        except zoneinfo.ZoneInfoNotFoundError:
            return Result(False, "Install the tzdata package for world times")
        gap = int((there.utcoffset() - dt.timedelta(hours=5, minutes=45)).total_seconds() // 60)
        hours, minutes = divmod(abs(gap), 60)
        apart = " ".join(x for x in (f"{hours}h" if hours else "", f"{minutes}m" if minutes else "") if x)
        versus = f"{apart} {'ahead of' if gap > 0 else 'behind'} Nepal" if gap else "same as Nepal"
        message = f"{name}: {there.strftime('%I:%M %p').lstrip('0')}, {there:%a %d %b} ({versus})"
        return Result(True, short(message), panel=("World clock", [html.escape(message)]))

    @online("Wikipedia")
    def do_wikipedia(self, topic):
        found = fetch("https://en.wikipedia.org/w/api.php", {
            "action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": topic[:200], "gsrlimit": 1,
            "prop": "extracts", "exintro": 1, "explaintext": 1}).json()
        self.check()
        pages = (found.get("query") or {}).get("pages") or []
        if not pages or not pages[0].get("extract", "").strip():
            return Result(False, short(f"Wikipedia has nothing on {topic}"))
        title, extract = pages[0]["title"], pages[0]["extract"].strip()
        paragraphs = [p for p in extract.split("\n") if p.strip()]
        first = re.split(r"(?<=[a-z0-9\)]{2}\.) (?=[A-Z])", paragraphs[0])[0]
        url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
        lines = [html.escape(short(p, 700)) for p in paragraphs[:3]] + [f"<a href='{url}'>Read more on Wikipedia</a>"]
        return Result(True, short(first), panel=(title, lines))

    # lists
    def do_shopping(self, command="show", item="", confirmed=False):
        if command == "clear" and not confirmed and (count := len(config.read_json("shopping.json", []))):
            yes = act("shopping", "Clearing the list", command="clear", confirmed=True)
            return Result(False, f"Clear all {count} items from the shopping list?", [("Clear the list", yes)])
        with LOCK:
            items = config.read_json("shopping.json", [])
            names = [i.strip(" .") for i in re.split(r",|\band\b", item or "") if i.strip(" .")]
            if command in ("add", "remove") and not names:
                return Result(False, f"What should I {command}?")
            if command == "add":
                new = [n for n in names if n.lower() not in [i.lower() for i in items]]
                items += new
                message = f"Added {', '.join(new)}" if new else "Already on the list"
            elif command == "remove":
                gone = [i for i in items if any(n.lower() == i.lower() for n in names)] or \
                       [i for i in items if any(n.lower() in i.lower() for n in names)]
                if not gone:
                    return Result(False, short(f"{item} isn't on the list"))
                items = [i for i in items if i not in gone]
                message = f"Removed {', '.join(gone)}"
            elif command == "clear":
                cleared, items = items, []
                config.write_json("shopping.json", items)
                return Result(True, f"Cleared {len(cleared)} items", panel=("Cleared from the list", [html.escape(i) for i in cleared] or ["It was empty"]))
            else:
                message = f"{len(items)} item{'s' if len(items) != 1 else ''} to buy"
            if command in ("add", "remove"):
                config.write_json("shopping.json", items)
        return Result(True, short(message), panel=("Shopping list", [f"{n}. {html.escape(i)}" for n, i in enumerate(items, 1)] or ["Nothing to buy"]))

    def do_habit(self, command="show", habit="", confirmed=False):      # not "name": Executor.run saves those as keyterms
        today = dt.date.today()
        name = re.sub(r"^(?:my|the|a|an) ", "", (habit or "").lower().strip(" ."))
        with LOCK:
            habits = config.read_json("habits.json", {})
            found = [name] if name in habits else [h for h in habits if name and (name in h or h in name)]
            if command == "done":
                if not name and len(habits) == 1:
                    found = list(habits)
                if len(found) > 1 or not (found or name):
                    return Result(False, "Which habit?", [(h[:40], act("habit", "Saving", command="done", habit=h)) for h in list(found or habits)[:5]])
                key = found[0] if found else name
                days = habits.setdefault(key, [])
                if today.isoformat() not in days:
                    days.append(today.isoformat())
                config.write_json("habits.json", habits)
                message = f"{key.title()} done. Streak: {habit_streak(days, today)} day{'s' if habit_streak(days, today) != 1 else ''}"
            elif command == "add":
                if not name:
                    return Result(False, "What habit should I track?")
                habits.setdefault(name, [])
                config.write_json("habits.json", habits)
                message = f"Tracking {name}. Say 'mark {name} habit done' each day"
            elif command == "remove":
                if len(found) != 1:
                    return Result(False, "I'm not tracking that habit")
                if not confirmed:
                    yes = act("habit", "Removing", command="remove", habit=found[0], confirmed=True)
                    return Result(False, short(f"Delete {found[0]} and its history? Choose 1"), [("Delete it", yes)])
                del habits[found[0]]
                config.write_json("habits.json", habits)
                message = f"Stopped tracking {found[0]}"
            else:
                message = f"{sum(today.isoformat() in d for d in habits.values())} of {len(habits)} habits done today"
        lines = []
        for title, days in habits.items():
            week = "".join("\u25a0" if (today - dt.timedelta(days=i)).isoformat() in days else "\u25a1" for i in range(6, -1, -1))
            lines.append(f"<b>{html.escape(title.title())}</b> {week} streak {habit_streak(days, today)}{' \u2713' if today.isoformat() in days else ''}")
        return Result(True, short(message), panel=("Habits (last 7 days)", lines or ["Say 'add habit reading' to start"]))

    def do_journal(self, command="show", text=""):
        with LOCK:
            entries = config.read_json("journal.json", [])
            if command == "add":
                if not (text or "").strip():
                    return Result(False, "What should I write?")
                entries.append({"t": time.time(), "text": text.strip()})
                config.write_json("journal.json", entries)
        lines = [f"<b>{dt.datetime.fromtimestamp(e['t']):%a %d %b %Y, %I:%M %p}</b><br>{html.escape(e['text'])}" for e in reversed(entries[-7:])]
        message = "Saved to your journal" if command == "add" else f"{len(entries)} journal entr{'y' if len(entries) == 1 else 'ies'}"
        return Result(True, message, panel=None if command == "add" else ("Journal", lines or ["Nothing written yet"]))

    # break reminders live in reminders.json, so the app's reminder timer shows them
    def do_breaks(self, command="start", kind="all", minutes=0):
        kinds = [kind] if kind in BREAKS else list(BREAKS)
        if command == "start" and minutes and not 1 <= minutes <= 720:
            return Result(False, "Pick a gap between 1 minute and 12 hours")
        now = time.time()
        with LOCK:
            items = config.read_json("reminders.json", [])
            keep = [r for r in items if not (r.get("every") and r["kind"] in kinds)]
            stopped = len(items) - len(keep)
            if command == "start":
                for i, k in enumerate(kinds):
                    every = (minutes or BREAKS[k][0]) * 60
                    keep.append({"at": now + every, "text": BREAKS[k][1], "kind": k, "every": every, "made": now + i / 1000})
            config.write_json("reminders.json", sorted(keep, key=lambda r: r["at"]))
        label = kinds[0] if len(kinds) == 1 else "break"
        if command == "stop":
            return Result(bool(stopped), f"Stopped {label} reminders" if stopped else f"No {label} reminders are running")
        gaps = ", ".join(f"{k} every {minutes or BREAKS[k][0]} min" for k in kinds)
        return Result(True, short(f"Reminding you: {gaps}"))

    def due_reminders(self, now=None):
        """Repeating reminders go straight back into the file for their next turn."""
        now = now or time.time()
        with LOCK:
            due = super().due_reminders(now)
            if again := [{**r, "at": now + r["every"]} for r in due if r.get("every")]:
                items = config.read_json("reminders.json", [])
                config.write_json("reminders.json", sorted(items + again, key=lambda r: r["at"]))
        return due

    # money
    def do_bill(self, amount, people=1, tip=""):
        try:
            value = amount_of(amount)
        except ValueError:
            return Result(False, "How much is the bill?")
        rate, people = number_in(tip), 1 if people is None else int(people)
        if not 1 <= people <= 1000 or rate > 100:
            return Result(False, "Check the number of people and the tip")
        extra = value * rate / 100
        total = value + extra
        if people == 1:
            message = f"{rate:g}% tip on {rupees(value)} is {rupees(extra)}. Total {rupees(total)}"
        else:
            message = f"{rupees(total / people)} each for {people}. Total {rupees(total)}" + (f" with {rate:g}% tip" if rate else "")
        return Result(True, short(message), panel=("Bill", [f"Bill {rupees(value)}", f"Tip {rate:g}%: {rupees(extra)}",
                                                            f"Total {rupees(total)}", f"<b>{people} \u00d7 {rupees(total / people)}</b>"]))

    def do_emi(self, amount, rate, months):
        try:
            value = amount_of(amount)
        except ValueError:
            return Result(False, "How big is the loan?")
        yearly, months = number_in(rate), int(months)
        if not 1 <= months <= 600 or yearly > 100:
            return Result(False, "Use a term up to 50 years and a rate up to 100%")
        r = yearly / 1200
        emi = value * r / (1 - (1 + r) ** -months) if r else value / months
        interest = emi * months - value
        message = f"EMI {rupees(round(emi))} a month for {months} months. Interest {rupees(round(interest))}"
        return Result(True, short(message), panel=("Loan EMI", [f"Loan {rupees(value)} at {yearly:g}% a year, {months} months",
                                                               f"<b>Monthly {rupees(round(emi, 2))}</b>",
                                                               f"Interest {rupees(round(interest))}", f"Total paid {rupees(round(emi * months))}"]))

    # utilities
    def do_qr(self, text=""):
        import qrcode
        copied = not (text or "").strip()
        text = (self.read_clipboard() if copied else text).strip()
        if not text:
            return Result(False, "Copy some text first, or tell me what to put in it")
        if len(text.encode()) > 2000:
            return Result(False, "That's too long for a QR code")
        if copied and (winio.clipboard_is_private() or config.redact(text) != text):
            return Result(False, "That looks like a password or key, so I won't save it as a picture")
        where = folder("pictures")
        where.mkdir(parents=True, exist_ok=True)
        path = where / f"qr-{dt.datetime.now():%Y%m%d-%H%M%S-%f}.png"
        qrcode.make(text).save(path)
        link = html.escape(path.as_posix())
        # clipboard contents may be private (a password), so they are never shown
        about = f"From your clipboard ({len(text)} characters)" if copied else html.escape(short(text, 200))
        return Result(True, "QR code saved in Pictures", panel=("QR code", [f"<img src='{link}' width='260'>", about, f"<a href='{link}'>Open the image</a>"]))

    def do_password(self, length=16, symbols=True):
        length = max(8, min(64, int(length or 16)))
        sets = [string.ascii_lowercase, string.ascii_uppercase, string.digits] + (["!@#$%^&*-_=+?"] if symbols else [])
        while True:
            value = "".join(secrets.choice("".join(sets)) for _ in range(length))
            if all(any(c in group for c in value) for group in sets):
                break
        copy_secret(value)
        return Result(True, f"A {length}-character password is on your clipboard. Paste and save it now")

    @online("a speed reading")
    def do_speed_test(self):
        clock = time.perf_counter
        with requests.Session() as session:
            session.headers.update(AGENT)
            self.check()
            self.ui_status("Speed test", "Downloading")
            for _ in range(2):              # the first request also opens the connection
                started = clock()
                session.get(f"{SPEED}/__down", params={"bytes": 0}, timeout=10).raise_for_status()
                ping = (clock() - started) * 1000
                self.check()
            got, started = 0, clock()
            while got < 25_000_000 and clock() - started < 5:       # capped so it can't eat a data plan
                with session.get(f"{SPEED}/__down", params={"bytes": 5_000_000}, stream=True, timeout=10) as reply:
                    reply.raise_for_status()
                    before = got
                    for chunk in reply.iter_content(65536):
                        self.check()
                        got += len(chunk)
                        if clock() - started >= 5:
                            break
                if got == before:
                    raise ValueError("empty download")
            down = got * 8 / max(clock() - started, 0.001) / 1e6
            self.ui_status("Speed test", "Uploading")
            sent, size, started = 0, 250_000, clock()
            while sent < 10_000_000 and clock() - started < 4:
                session.post(f"{SPEED}/__up", data=bytes(size), timeout=15).raise_for_status()
                self.check()
                sent, size = sent + size, min(size * 2, 2_000_000)
            up = sent * 8 / max(clock() - started, 0.001) / 1e6
        message = f"Down {down:.1f} Mbps, up {up:.1f} Mbps, ping {ping:.0f} ms"
        return Result(True, message, panel=("Speed test", [f"<b>Download</b> {down:.1f} Mbps ({down / 8:.1f} MB/s)",
                                                           f"<b>Upload</b> {up:.1f} Mbps", f"<b>Ping</b> {ping:.0f} ms",
                                                           f"Used about {(got + sent) / 1e6:.0f} MB of data"]))

    def do_pixel_color(self):
        import win32api
        from PIL import ImageGrab
        x, y = win32api.GetCursorPos()
        try:
            r, g, b = ImageGrab.grab(bbox=(x, y, x + 1, y + 1), all_screens=True).convert("RGB").getpixel((0, 0))
        except OSError:
            return Result(False, "I couldn't read the screen here")
        code = f"#{r:02X}{g:02X}{b:02X}"
        self.picked = (r, g, b)
        self.clipboard(code)
        swatch = f"<span style='background-color:{code}'>{'&nbsp;' * 16}</span>"
        return Result(True, f"{code}, rgb({r}, {g}, {b}). Hex copied", panel=("Colour", [swatch, f"<b>{code}</b>", f"rgb({r}, {g}, {b})"]))

    def do_system_info(self, what="all"):
        import psutil
        disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        ram = psutil.virtual_memory()
        gb = lambda n: f"{n / 2 ** 30:.1f} GB"
        facts = {"ip": f"Local IP address: {lan_ip()}",
                 "disk": f"{gb(disk.free)} free of {gb(disk.total)} on the system drive",
                 "ram": f"{gb(ram.available)} RAM free of {gb(ram.total)} ({ram.percent:.0f}% used)",
                 "uptime": f"On for {span(time.time() - psutil.boot_time())}"}
        message = facts.get(what) or f"{gb(disk.free)} disk free, {gb(ram.available)} RAM free, IP {lan_ip()}"
        return Result(True, short(message), panel=("This PC", [html.escape(v) for v in facts.values()]))

    # time
    def do_stopwatch(self, command="status"):
        now = time.time()
        with LOCK:
            watch = config.read_json("stopwatch.json", {"since": 0, "total": 0})
            since, total = watch["since"], watch["total"]
            elapsed = total + (now - since if since else 0)
            if command == "restart" or command == "reset":
                config.write_json("stopwatch.json", {"since": now if command == "restart" else 0, "total": 0})
                return Result(True, "Stopwatch restarted" if command == "restart" else f"Stopwatch reset (was at {span(elapsed)})")
            if command == "start":
                if since:
                    return Result(True, f"Already running: {span(elapsed)}")
                config.write_json("stopwatch.json", {"since": now, "total": total})
                return Result(True, f"Stopwatch resumed at {span(total)}" if total else "Stopwatch started")
            if command == "stop":
                if not since:
                    return Result(False, f"The stopwatch isn't running ({span(total)})")
                config.write_json("stopwatch.json", {"since": 0, "total": elapsed})
                return Result(True, f"Stopped at {span(elapsed)}")
        return Result(True, f"Stopwatch: {span(elapsed)}, {'running' if since else 'stopped'}")

    def do_countdown(self, date):
        today = dt.date.today()
        target = target_date(date, today)
        if not target:
            return Result(False, "I need a date, like '25 March' or 'christmas'")
        days = (target - today).days
        day = f"{target:%a} {target.day} {target:%B %Y}"
        message = (f"{days} day{'s' if days != 1 else ''} until {day}" if days > 0 else
                   f"That's today, {day}" if not days else f"{day} was {-days} day{'s' if days != -1 else ''} ago")
        return Result(True, message, panel=("Countdown", [html.escape(f"{date}: {message}")]))

    # chance
    def do_coin_flip(self):
        return Result(True, random.choice(("Heads", "Tails")))

    def do_roll_dice(self, count=1, sides=6):
        count, sides = 1 if count is None else count, 6 if sides is None else sides
        if not (1 <= count <= 20 and 2 <= sides <= 1000):
            return Result(False, "I can roll 1 to 20 dice with 2 to 1000 sides")
        rolls = [random.randint(1, sides) for _ in range(count)]
        return Result(True, f"You rolled {rolls[0]}" if count == 1 else short(f"You rolled {' + '.join(map(str, rolls))} = {sum(rolls)}"))

    def do_random_number(self, low=1, high=100):
        low, high = sorted((1 if low is None else low, 100 if high is None else high))
        return Result(True, short(f"{random.randint(low, high)} (between {low} and {high})"))

    def do_pick_one(self, options):
        found = choices(options)
        if len(found) < 2:
            return Result(False, "Give me at least two options")
        return Result(True, short(f"I pick {random.choice(found)}"))


def choices(text):
    pattern = r",|\bor\b|\band\b" if "," in text else r"\bor\b" if re.search(r"\bor\b", text) else r"\band\b|\bversus\b|\bvs\b"
    return [p.strip(" .\"'") for p in re.split(pattern, text) if p.strip(" .\"'")]


# phrases
ASK = r"(?:(?:what(?:'s| is| are)|whats|how(?:'s| is)|tell me|show(?: me)?|give me|check|get|read(?: me)?) )?"
DAYWORD = r"(?:for |on )?(?:today|tonight|right now|now|tomorrow|day after tomorrow|this week(?:end)?|(?:the )?next (?:3|three|few) days)"
TRAIL = rf"(?: (?P<d1>{DAYWORD}))?(?: (?:in|at|for|of) (?P<place>[a-z][a-z .'-]*?))?(?: (?P<d2>{DAYWORD}))?"
AMOUNT = r"(?:rs\.? |rupees |npr )?(\d[\d,]*(?:\.\d+)?(?: ?(?:k|thousand|lakhs?|lacs?|crores?)\b)?)(?: rupees| rs)?"
BUY = r"(?:(?:my|the|our) )?(?:shopping|grocery|groceries) list"
BREAK = (r"(?P<kind>water(?: drinking| break)?|hydration|drink water|eyes?(?: rest| break| strain| care)?|20[- ]20[- ]20|"
         r"posture|stretch(?:ing)?|break|all(?: the| my)? break|health)")
CHORE = r"(?P<what>drink (?:some |more )?water|(?:rest|relax) my eyes|look away(?: from (?:the )?screen)?|sit up(?: straight)?|sit straight|(?:fix|check) my posture|stretch|take a break)"


def _weather(t):
    t = re.sub(r" in the (?:morning|afternoon|evening|night)\b", "", t)
    patterns = (
        rf"{ASK}(?:the |today's |tomorrow's )?weather(?: forecast| report| update| going to be| looking)?(?: like| outside)?{TRAIL}(?: like| outside)?",
        rf"{ASK}(?:the )?forecast{TRAIL}",
        rf"(?:will it|is it going to|is it gonna|is it) (?P<rain>rain|be raining|raining){TRAIL}",
        rf"(?:is there (?:any )?|any |{ASK}(?:the )?chances? of )(?P<rain>rain){TRAIL}",
        rf"(?:do|will|would) i need (?:an |a |my )?(?P<rain>umbrella|raincoat){TRAIL}",
        rf"should i (?:take|carry|bring) (?:an |a |my )?(?P<rain>umbrella|raincoat){TRAIL}",
        rf"how (?:hot|cold|warm) is it(?: going to be)?(?: outside)?{TRAIL}(?: outside)?",
        rf"{ASK}(?:the )?temperature(?: outside)?{TRAIL.replace('|of)', ')')}(?: outside)?",       # not "temperature of water"
    )
    for pattern in patterns:
        if x := re.fullmatch(pattern, t):
            place = x["place"] or ""
            if re.search(r"\b(?:my|the|this|laptop|pc|computer|cpu|gpu|battery|room|oven)\b", place):
                return None
            said = x["d1"] or x["d2"] or ("tomorrow" if "tomorrow's" in t else "")
            day = "day after" if "day after" in said else "tomorrow" if "tomorrow" in said else \
                "today" if re.search(r"today|tonight|now", said) else ""
            return act("weather", "Checking the weather", place=place, day=day, rain=bool(x.groupdict().get("rain")))
    return None


def _every(text):
    """'30 minutes', 'hour', 'half an hour' -> minutes, or None."""
    text = re.sub(r"^half (?:an |a )?hour$", "30 minutes", text.strip())
    text = re.sub(r"^(?=hour|minute)", "1 ", text)
    if not re.fullmatch(r"(?:[\w. ]+? )?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)", text):
        return None
    seconds = duration(text)
    return max(1, round(seconds / 60)) if seconds else None


def _breaks(t):
    def kind_of(word):
        return next((k for p, k in ((r"water|hydrat", "water"), (r"eye|20|look away", "eyes"),
                                    (r"posture|stretch|sit|take a break", "posture")) if re.search(p, word)), "all")

    if x := re.fullmatch(rf"(?:stop|turn off|disable|cancel|end|remove)(?: the| my)? {BREAK} reminders?|{BREAK.replace('kind', 'off')} reminders? off", t):
        return act("breaks", "Stopping reminders", command="stop", kind=kind_of(x["kind"] or x["off"]))
    every, chore = "", ""
    if x := re.fullmatch(rf"(?:(?:start|turn on|enable|set(?: up)?|begin|activate)(?: a| an| the| my)? )?{BREAK} reminders?(?: on)?(?: every (?P<every>.+))?", t):
        chore, every = x["kind"], x["every"]
    elif x := re.fullmatch(rf"remind me to {CHORE} (?:every (?P<every>.+)|regularly)", t) or re.fullmatch(rf"remind me every (?P<every>.+?) to {CHORE}", t):
        chore, every = x["what"], x["every"]
    else:
        return None
    minutes = _every(every) if every else 0
    if minutes is None:
        return None
    return act("breaks", "Setting reminders", command="start", kind=kind_of(chore), minutes=minutes)


def _money(t):
    tip = re.search(r" (?:with|and|plus|including|add(?:ing)?) (?:a )?(\d+(?:\.\d+)?) ?(?:%|percent) tip", t)
    bare = t[:tip.start()] + t[tip.end():] if tip else t
    people = r"(\d+|two|three|four|five|six|seven|eight|nine|ten)"
    if x := re.fullmatch(rf"split (?:a |the |this |our )?(?:bill (?:of )?)?{AMOUNT}(?: bill)? (?:(?:between|among|amongst|by|for) {people}(?: (?:people|persons|friends|of us|ways))?|{people} ways)", bare) or \
            re.fullmatch(rf"divide (?:a |the )?(?:bill (?:of )?)?{AMOUNT}(?: bill)? (?:between|among|amongst|by) {people} (?:people|persons|friends|of us|ways)", bare):
        count = x[2] or (x[3] if x.re.groups > 2 else None)
        return act("bill", "Splitting", amount=x[1], people=int(count) if count.isdigit() else int(WORDS[count]), tip=tip[1] if tip else "")
    lead = r"(?:(?:what(?:'s| is)|whats|calculate|how much is|work out)(?: a| the)? |a )?"
    if x := re.fullmatch(rf"{lead}(\d+(?:\.\d+)?) ?(?:%|percent) tip (?:on|for|of) (?:a (?:bill of )?)?{AMOUNT}(?: bill)?", t):
        return act("bill", "Working out the tip", amount=x[2], people=1, tip=x[1])
    if x := re.fullmatch(rf"{lead}tip (?:on|for) (?:a (?:bill of )?)?{AMOUNT}(?: bill)?(?: (?:at|with) (\d+(?:\.\d+)?) ?(?:%|percent))?", t):
        return act("bill", "Working out the tip", amount=x[1], people=1, tip=x[2] or "10")
    if re.match(r"(?:(?:what(?:'s| is)|whats|calculate|find|tell me|show me|work out)(?: the| my| an?)? )?(?:monthly )?(?:loan )?emi\b", t):
        rate = re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent)", t)
        term = re.search(r"(\d+) ?(years?|yrs?|months?)", t)
        if rate and term:
            rest = t.replace(rate[0], " ").replace(term[0], " ")
            if amount := re.search(AMOUNT, rest):
                return act("emi", "Working out the EMI", amount=amount[1], rate=rate[1], months=int(term[1]) * (12 if term[2].startswith("y") else 1))
    return None


def match(body):
    """body: a normalized clause without trailing punctuation. Returns a Route or None."""
    body = body.replace("\u2019", "'")
    t = body.lower()

    def m(*patterns):
        return next((x for p in patterns if (x := re.fullmatch(p, t))), None)

    def orig(x, group):
        return body[x.start(group):x.end(group)]

    if route := _weather(t) or _breaks(t) or _money(t):
        return route

    # news
    if x := m(rf"{ASK}(?:the |some |any )?(?:today's |latest |top |recent )?(?P<s>nepal |nepali |world |international |global )?(?:news(?: headlines)?|headlines)(?: today| now)?(?: (?:from|of|in) (?P<f>nepal|the world|around the world))?(?: today)?",
              r"what(?:'s| is) (?:happening|going on|new) (?:in|around) (?P<f>nepal|the world)(?: today| now)?(?P<s>)",
              r"what(?:'s| is) in the news(?: today)?(?P<s>)(?P<f>)"):
        where = f"{x['s'] or ''} {x['f'] or ''}"
        return act("news", "Getting the news", scope="nepal" if "nepal" in where else "world" if re.search("world|international|global", where) else "")

    # Nepali date
    if m(r"(?:(?:what(?:'s| is)|whats|tell me|show(?: me)?)(?: the)? )?(?:today's |todays )?(?:nepali|bikram sambat|bs) (?:date|miti|tarikh)(?: today| now)?",
         r"(?:what(?:'s| is) )?(?:today's date|the date(?: today)?|today) (?:in|according to) (?:the )?(?:nepali|bikram sambat|bs)(?: calendar| date)?",
         r"what(?:'s| is) today's date in (?:bs|nepali)", r"aa?ja ka?ti gate(?: ho)?|(?:aa?ja ?(?:ko)? )?(?:nepali )?miti k(?:e|ati) ho"):
        return act("nepali_date", "Nepali date")
    calendar = r"(?P<to>bs|b\.s\.?|bikram sambat|nepali(?: date| calendar)?|ad|a\.d\.?|english(?: date| calendar)?|gregorian(?: date)?)"
    x = m(rf"(?:(?:convert|change|what(?:'s| is)|whats) )?(?:the )?(?:date )?(?P<date>.+?) (?:to|in|into) (?:the )?{calendar}") or \
        m(rf"(?:(?:what(?:'s| is)|whats|tell me) )?(?:the )?{calendar.replace(' date', '')} date (?:for|of|on) (?P<date>.+)")
    if x:
        to = "bs" if x["to"].startswith(("b", "nepali")) else "ad"
        said = re.sub(r"^(?:the )?date (?:of )?", "", x["date"])
        today = dt.date.today()
        if parse_bs(said) if to == "ad" else parse_ad(said, today):
            return act("nepali_date", "Converting the date", date=said, to=to)

    # world clock
    x = m(r"what time is it(?: right now| now)? (?:in|at) (?P<p>[a-z][a-z .'-]*?)(?: right now| now)?",
          r"(?:(?:what(?:'s| is)|whats|tell me|show me|check) )?(?:the )?(?:current |local )?time(?: right now| now)? (?:in|at) (?P<p>[a-z][a-z .'-]*?)(?: right now| now)?",
          r"(?:(?:what(?:'s| is)|whats) )?(?:the )?(?P<c>[a-z ]+?) time(?: now)?")
    if x:
        place = x.groupdict().get("p") or x.groupdict().get("c") or ""
        known = place in ZONES
        if known or x.groupdict().get("p") and not re.match(r"(?:my|the|this|a|an|here|nepali|hindi|english)\b", place):
            return act("world_clock", "Checking the time", place=place)

    # Wikipedia
    if x := m(r"(?:tell me(?: more)? about|who (?:is|was)|what (?:is|are)|summari[sz]e|look up|read(?: me)? about) (?P<q>.+?) (?:from|on|in|according to|using) wikipedia",
              r"wikipedia (?:summary |article |page |search )?(?:of |for |on |about )?(?!tab$|page$|website$|app$)(?P<q>.+)",
              r"(?:(?:show|read|give)(?: me)? )?(?:the )?wikipedia (?:summary|article|page) (?:of|for|on|about) (?P<q>.+)",
              r"what does wikipedia say about (?P<q>.+)"):
        return act("wikipedia", "Reading Wikipedia", topic=orig(x, "q"))

    # shopping list
    if x := m(rf"(?:add|put) (?P<i>.+?) (?:to|on|in|into|onto) {BUY}", rf"(?:add (?:to|on) {BUY}|shopping list add)[:,]? (?P<i>.+)"):
        return act("shopping", "Adding to the list", command="add", item=orig(x, "i"))
    if x := m(rf"(?:remove|delete|take|cross off|tick off|strike off|check off) (?P<i>.+?) (?:from|off|on) {BUY}"):
        return act("shopping", "Updating the list", command="remove", item=orig(x, "i"))
    if m(rf"(?:clear|empty|delete|reset|wipe)(?: out)? {BUY}"):
        return act("shopping", "Clearing the list", command="clear")
    if m(rf"(?:(?:show|read|open|check|list)(?: me)? |what(?:'s| is) (?:on|in) )?{BUY}", r"what do i (?:need|have) to buy"):
        return act("shopping", "Shopping list", command="show")

    # habits
    if x := m(r"(?:mark|tick off|check off|log|complete)(?: the| my)? (?P<h>.+?) habit(?: as)?(?: done| complete(?:d)?)?(?: for today| today)?",
              r"(?:mark|tick off|check off|log)(?: the| my)? habit (?P<h>.+?)(?: as)?(?: done| complete(?:d)?)?(?: for today| today)?",
              r"i (?:did|finished|completed|have done)(?: my| the)? (?P<h>.+?) habit(?: today)?",
              r"habit (?:done|complete)[:,]? (?P<h>.+)",
              r"(?:mark )?(?P<h>.+?) (?:as )?done (?:in|on) (?:my |the )?habits?(?: tracker| list)?"):
        return act("habit", "Saving", command="done", habit=x["h"])
    if x := m(r"(?:remove|delete|stop tracking)(?: the| my)? habit (?:of )?(?P<h>.+)", r"(?:remove|delete|stop tracking)(?: the| my)? (?P<h>.+?) habit"):
        return act("habit", "Removing", command="remove", habit=x["h"])
    if x := m(r"(?:add|create|start|track|new)(?: a| an| my)?(?: new)? habit(?: of| called| named|:)? (?!tracker$|list$)(?P<h>.+)",
              r"(?:add|track) (?P<h>.+?) (?:to|in|as) (?:my |a )?habits?(?: tracker| list)?"):
        return act("habit", "Saving", command="add", habit=x["h"])
    if m(r"(?:(?:show|list|check|open|read)(?: me)? )?(?:(?:my|the) )?(?:habits?(?: tracker| streaks?| list| progress)|habits)", r"how are my habits(?: going)?"):
        return act("habit", "Habits", command="show")

    # journal
    diary = r"(?:journal|diary)"
    if x := m(rf"(?:dear diary[:,]?|{diary}[:,]|journal that) (?P<e>.+)",
              rf"(?:add|write|put|save)(?: this| down)? (?:in|to|into) (?:my |the )?{diary}(?: that|:|,)? (?P<e>.+)",
              rf"(?:add|write|put|save) (?P<e>.+?) (?:in|to|into) (?:my |the )?{diary}",
              rf"(?:(?:new|add(?: a| an)?|write(?: a| an)?|make(?: a)?) )?{diary} entry[:,]? (?P<e>.+)"):
        return act("journal", "Writing your journal", command="add", text=orig(x, "e"))
    if m(rf"(?:(?:show|read|check)(?: me)? )?(?:(?:my|the) )?(?:recent )?{diary}(?: entries)?", rf"open my {diary}"):
        return act("journal", "Journal", command="show")

    # QR code
    if x := m(r"(?:(?:make|create|generate|show)(?: me)?(?: a| an| the)? )?qr(?:[ -]?code)?(?: (?:for|of|from|with|saying)[:]? (?P<q>.+))?",
              r"(?:turn|convert|put) (?P<q>.+?) (?:into|in) a qr(?:[ -]?code)?"):
        said = orig(x, "q") if x["q"] else ""
        copied = re.fullmatch(r"(?:(?:my |the )?clipboard(?: text| link)?|what i(?: just)? copied|the copied (?:text|link)|this(?: link| text)?|it|that)", said, re.I)
        return act("qr", "Making a QR code", text="" if copied else said)

    # password
    adjective = r"(?:(?:new|strong|secure|random|safe) )*"
    if x := m(rf"(?:generate|create|make|give me|suggest)(?: me)?(?: a| an)? {adjective}(?:(?P<a>\d{{1,2}})[- ](?:character|digit|letter|char) )?{adjective}password"
              r"(?: (?:of|with|that is) (?P<b>\d{1,2}) (?:characters?|letters?|digits?))?(?P<plain> (?:without|with no|no) (?:symbols|special characters))?(?: for .+)?",
              r"password generator(?P<a>)(?P<b>)(?P<plain>)"):
        return act("password", "Making a password", length=int(x["a"] or x["b"] or 16), symbols=not x["plain"])

    # speed test
    net = r"(?:internet|wifi|network|net|connection)"
    if m(rf"(?:(?:run|do|start|take|perform)(?: a| an| the)? )?(?:{net} )?speed ?test(?: (?:for|of|on) (?:my |the )?{net})?",
         rf"(?:check|test|measure)(?: my| the)? {net}(?: connection)? speed", rf"how fast is (?:my |the )?{net}(?: today| right now)?",
         rf"what(?:'s| is) my {net} speed", r"test (?:my |the )?(?:internet|wifi)"):
        return act("speed_test", "Testing the speed")

    # pixel colour
    pointer = r"(?:mouse(?: pointer)?|cursor|pointer|pixel)"
    if m(r"(?:what )?colou?r (?:is )?(?:this|that)(?: pixel| colou?r)?", r"what(?:'s| is) (?:this|that) colou?r",
         rf"(?:(?:what(?:'s| is)|tell me|get|copy|pick(?: up)?)(?: me)? )?(?:the |a |this )?(?:hex )?colou?r(?: code| value)? (?:is )?(?:under|at|on|of|below) (?:my |the |this )?{pointer}",
         rf"what colou?r is (?:under|at) (?:my |the )?{pointer}", r"(?:(?:open|start|use)(?: the| a)? )?colou?r picker",
         r"(?:pick|grab|get|copy) (?:this|the|that) colou?r(?: code)?(?: here)?"):
        return act("pixel_color", "Reading the colour")

    # system info
    if m(r"(?:(?:what(?:'s| is)|whats|show(?: me)?|tell me|check|get) )?(?:my |the )?(?:local |lan |wifi |network )?ip(?: address)?(?: of (?:my|this) (?:pc|laptop|computer))?"):
        return act("system_info", "Checking", what="ip")
    if m(r"how much (?:free )?(?:disk |storage |hard drive |drive )?(?:space|storage)(?: do i have| is (?:left|free|there|available)| have i got)?(?: left| free)?(?: (?:on|in) (?:my |the )?(?:pc|laptop|computer|c drive|disk))?",
         r"(?:(?:check|show)(?: me)?(?: my| the)? |what(?:'s| is) my )?(?:free (?:disk )?space|disk (?:space|usage)|storage (?:space|left))(?: left)?"):
        return act("system_info", "Checking", what="disk")
    if m(r"how much (?:free )?(?:ram|memory)(?: do i have| is (?:free|left|used|being used|available)| am i using| have i got)(?: free| left)?",
         r"how much (?:ram|memory)(?: free| left)?", r"(?:(?:check|show)(?: me)?(?: my| the)? |what(?:'s| is) (?:my |the )?)?(?:ram|memory) (?:usage|status|free|left)"):
        return act("system_info", "Checking", what="ram")
    if m(r"(?:(?:what(?:'s| is)|show|check) (?:my |the )?)?(?:system )?up ?time", r"how long (?:has|have) (?:my |the |this )?(?:pc|laptop|computer|i) been (?:on|running|up)"):
        return act("system_info", "Checking", what="uptime")
    if m(r"(?:(?:show|check)(?: me)?(?: my| the)? )?(?:system|pc|laptop|computer) (?:info(?:rmation)?|status|stats|details)"):
        return act("system_info", "Checking", what="all")

    # stopwatch
    if x := m(r"(?P<c>start|begin|run|resume|stop|pause|reset|clear|restart)(?: a| the| my)? stop ?watch", r"stop ?watch (?P<c>start|stop|reset|status)"):
        command = {"begin": "start", "run": "start", "resume": "start", "pause": "stop", "clear": "reset"}.get(x["c"], x["c"])
        return act("stopwatch", "Stopwatch", command=command)
    if m(r"(?:(?:check|show|read)(?: me)?(?: the| my)? |what(?:'s| is) (?:on )?(?:the |my )?)?stop ?watch(?: time| status)?"):
        return act("stopwatch", "Stopwatch", command="status")

    # countdown: only when the target really is a date, so exam questions stay with the exam tracker
    if x := m(r"(?:how many (?:more )?(?:days|sleeps)(?: are)?(?: left| remaining)?|how long)(?: is it| are there| is there)? (?:until|till|to|for|before) (?P<d>.+?)(?: from now)?",
              r"(?:days (?:left )?(?:until|till|to)|count ?down (?:to|until|till|for)) (?P<d>.+)"):
        if target_date(x["d"], dt.date.today()):
            return act("countdown", "Counting the days", date=x["d"])

    # chance
    if m(r"(?:flip|toss)(?: me)?(?: a| the)? coin|coin (?:flip|toss)|heads or tails"):
        return act("coin_flip", "Flipping")
    if x := m(r"(?:roll|throw)(?: me)?(?: (?P<n>a|an|the|\d+|one|two|three|four|five|six))?(?: (?P<s>\d+)[- ]sided)? (?:dice|die)",
              r"(?:roll|throw) (?:a |an )?(?P<n>\d*)d(?P<s>\d+)"):
        count = x["n"] or "1"
        return act("roll_dice", "Rolling", count=int(count) if count.isdigit() else 1 if count == "the" else int(WORDS[count]), sides=int(x["s"] or 6))
    if x := m(r"(?:(?:pick|choose|give me|generate|tell me)(?: me)? )?(?:a )?random number(?: (?:between|from) (?P<a>\d+) (?:and|to) (?P<b>\d+)| (?:up to|under|below) (?P<u>\d+))?",
              r"(?:pick|choose)(?: me)? (?:a )?number (?:between|from) (?P<a>\d+) (?:and|to) (?P<b>\d+)(?P<u>)"):
        return act("random_number", "Picking", low=int(x["a"] or 1), high=int(x["b"] or x["u"] or 100))
    if x := m(r"(?:pick|choose)(?: (?:one|something))? (?:of|from|between|among)[:,]? (?P<o>.+)", r"(?:pick|choose) one[:,] (?P<o>.+)",
              r"decide(?: for me)? between (?P<o>.+)"):
        if len(choices(x["o"])) >= 2:
            return act("pick_one", "Picking", options=orig(x, "o"))
    return None
