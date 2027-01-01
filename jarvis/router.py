"""Clause -> Route. Explicit phrases are matched deterministically; the clause model handles paraphrases."""
import difflib
import re
from dataclasses import dataclass, field

from . import config, fallback
from .text import LEAD, TAIL, VERBATIM, digits, normalize, tidy


@dataclass
class Route:
    kind: str                      # act | ignore | wait | ask | cancel | yes | no
    action: str = ""
    args: dict = field(default_factory=dict)
    say: str = ""                  # step label, or the question
    options: list = field(default_factory=list)   # [(label, Route)]
    confirm: bool = False
    said: str = ""                 # the user's words, in case the action finds nothing
    trace: list = field(default_factory=list)     # what each stage tried, for the missed-command log
    source: str = ""               # voice | typed | ambient | ...


def act(action, say, confirm=False, **args):
    return Route("act", action, args, say, confirm=confirm)


CORRECTION = re.compile(r"^(?:no,? wait|wait,? no|actually|scratch that)\b[\s,]*", re.I)
YES = {"yes", "yeah", "yep", "sure", "yeah sure", "yes sure", "yes yes", "yeah do it", "yes do it", "do it", "confirm", "go ahead", "yes please", "yes confirm", "yes go ahead"}
NO = {"no", "nope", "no no", "no need", "no thanks", "not now", "don't do it", "don't", "do not", "no don't"}
STOP = {"stop", "stop everything", "stop now", "cancel everything", "forget it", "cancel", "never mind", "nevermind", "abort", "halt", "stop it", "cancel that", "stop that", "jarvis stop"}
SEARCH_WORDS = r"\b(?:search|google|look up|find|youtube|daraz)\b"
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
ORDINAL = r"(first|second|third|fourth|fifth|last|\d+(?:st|nd|rd|th))"
DOMAIN = r"((?:https?://)?(?:[\w-]+\.)+(?:com|org|net|io|np|dev|ai|app|edu|gov|co|in|me|xyz)(?:/\S*)?)"
PC = r"(?: (?:the |my |this )?(?:pc|computer|laptop|system|machine))?"


def ordinal(word):
    if not word:
        return None
    return ORDINALS.get(word.lower()) or int(re.match(r"\d+", word).group())


def choice_number(text):
    m = re.fullmatch(r"(?:option |number |the )?(\d|one|two|three|four|five|first|second|third|fourth|fifth|last)(?: one| option)?", text)
    return ordinal(m.group(1)) if m else None


HEARD = ["timer", "alarm", "remind", "reminder", "stopwatch", "shopping", "weather", "volume", "brightness", "screenshot", "minimize",
         "maximize", "scroll", "search", "journal", "habit", "birthday", "countdown", "schedule", "agenda", "calculate", "snooze", "planner"]
REAL = {"times", "timed", "remain", "remained", "reminds", "reminded", "alarmed", "searched", "searches", "whether", "leather", "habits",
        "timers", "alarms", "scrolls", "volumes", "planned", "planer"}
RISKY_ACTIONS = {"shutdown", "restart", "sleep", "empty_bin", "shutdown_in", "send", "terminal", "clear_text", "close_app", "close_window"}


def respell(text):
    """"set a timmer", "open my planar": put a misheard command word right."""
    def fix(m):
        word = m[0].lower()
        if len(word) < 5 or word in HEARD or word in REAL:
            return m[0]
        close = difflib.get_close_matches(word, HEARD, n=1, cutoff=0.8)
        return close[0] if close else m[0]
    text = re.sub(r"(?i)\b(first|second|third|fourth|fifth|last|top) (?:ad|add|chad)\b", r"\1 chat", text)    # "chat" heard as "ad"
    text = re.sub(r"(?i)\b(youtube|instagram) dev\b", r"\1 tab", text)
    text = re.sub(r"(?i)\bto do to do\b", "to do", text)
    text = re.sub(r"(?i)^open(?=(?:edge|chrome|brave|youtube|notepad|spotify|instagram|wikipedia)\b)", "open ", text)
    text = re.sub(r"(?i)\b(switch to (?:the )?(?:first|second|third|last)) time\b", r"\1 tab", text)
    return re.sub(r"[A-Za-z]+", fix, text)


def exact(text):
    """Deterministic pre-router. text is normalized; returns a Route or None."""
    body = TAIL.sub("", text)
    t = body.lower().replace("\u2019", "'")
    latest = r"(?:latest|newest|most recent) (?:youtube )?video"
    for pattern in (rf"(?:(?:what(?:'s| is)|show(?: me)?|play|open|find) )?(?:the )?{latest}(?: (?:by|from|of) (?P<c>.+))?",
                    rf"(?:what(?:'s| is)|show(?: me)?|play|open|find) (?P<c>.+?)(?:'s|s')? {latest}"):
        if x := re.fullmatch(pattern, t):
            channel = x.groupdict().get("c") or ""
            channel = "" if channel in ("his", "her", "their", "the", "its") else channel
            return act("latest_video", "Latest video", channel=channel)
    if re.fullmatch(r"(?:(?:click|press|hit) )?(?:ctrl|control)(?: plus | ?\+ ?| )a (?:and|add|then)(?: add| press| hit)? (?:backspace|delete)", t):
        return act("clear_text", "Delete all the text in this box", confirm=True)
    if x := re.fullmatch(r"click ((?:ctrl|control|alt|shift)\b.+)", t):
        if keys := parse_keys(x[1].replace(" add ", " ")):
            return act("press_key", f"Press {keys}", keys=keys)
    if x := re.fullmatch(r"(?:(double|right)[- ]?)?(?:click|tap)(?: on)? (.+)", t):
        return act("click", f"Click {x[2]}", target=x[2], button="right" if x[1] == "right" else "left", count=2 if x[1] == "double" else 1)
    if x := re.fullmatch(r"hover(?: (?:on|over))? (.+)", t):
        return act("hover", f"Hover {x[1]}", target=x[1])
    plain = t.replace(",", "")
    if plain in STOP:
        return Route("cancel", say="Stopped")
    if plain in YES:
        return Route("yes")
    if plain in NO:
        return Route("no")

    def m(pattern):
        return re.fullmatch(pattern, t)

    if m(r"close (?:this|it|that)(?: one)?(?: as well| too)?"):
        return Route("ask", say="Close what?", options=[("Close tab", act("close_tab", "Closing tab", n=None, name="", duplicate=False)),
                                                       ("Close window", act("close_window", "Closing window", name=""))])
    if x := m(r"(?:pause|resume|play|stop) (?:this |the )?video"):
        return act("media", "Play/pause", key="playpause")
    if choice_number(t) and not t.startswith("the "):
        return Route("ignore")              # a stray "one" with nothing to choose
    if m(r"(?:delete|clear|erase|remove) (?:everything|all(?: of)?(?: (?:this|the|that))?(?: text)?(?: off)?|(?:this|the) text)") or m(r"clear (?:this|it|the (?:text|message|box))"):
        return act("clear_text", "Delete all the text in this box", confirm=True)
    if x := m(r"(?:(?:turn|increase|decrease|reduce|lower|raise) )?(?:the )?volume (?:up|down)(?: by)? ?(\d{1,3}) ?(?:%|percent)?") or \
            m(r"(?:increase|decrease|reduce|lower|raise) (?:the )?volume by (\d{1,3}) ?(?:%|percent)?"):
        down = re.search(r"\b(?:down|decrease|reduce|lower)\b", t)
        return act("volume_step", "Volume", delta=-int(x[1]) if down else int(x[1]))
    if x := m(r"(?:set |change |put |turn |make )?(?:(?:the|my) )?(?:(?:windows|laptop|pc) )?(?:(system|youtube|video|spotify|song)(?: song| video)? )?volume (?:(?:down |up )?(?:to |at ))?(?:a )?(\d{1,3}) ?(?:%|percent)?"):
        if int(x[2]) <= 100:
            return act("volume", f"Volume {x[2]}%", level=int(x[2]), app=x[1] or "")

    if x := m(r"(?:minimi[sz]e|hide) (?:everything|all)(?: (?:the )?(?:other )?windows)?( else| but this| except this)?(?: as well| too)?"):
        return act("window", "Minimize others" if x[1] else "Show desktop", op="others" if x[1] else "desktop")
    if m(r"minimi[sz]e (?:the )?other windows"):
        return act("window", "Minimize others", op="others")

    if m(rf"(?:shut ?down|power off|turn off(?=.*(?:pc|computer|laptop))){PC}"):
        return act("shutdown", "Shut down the PC", confirm=True)
    if m(rf"(?:restart|reboot){PC}"):
        return act("restart", "Restart the PC", confirm=True)
    if m(r"(?:cancel|stop|abort)(?: the)? (?:shut ?down|restart|reboot)"):
        return Route("cancel", say="Stopped")
    if re.search(r"\bshut ?down\b|\breboot\b|\bpower off\b", t) and not re.search(r"\b(?:in|at|after|tomorrow|tonight|later)\b", t) and not m(r"(?:type|write|search|google|how|what|why|when)\b.*"):
        return Route("ask", say="Did you mean shut down the PC?", options=[("Shut down", act("shutdown", "Shut down the PC", confirm=True))])
    if m(rf"lock{PC}|lock (?:the )?screen"):
        return act("lock", "Locking")
    if x := re.fullmatch(r"remember (?:the )?(?:word|name) (.+)", body, re.I):
        return act("remember_word", f"Remember {x[1]}", word=x[1].strip("\"' "))
    if m(r"(?:open |show )?(?:the |windows )?settings"):
        return act("open_settings", "Opening Settings")
    if m(r"(?:open |show )(?:the |windows )?search(?: box| bar)?|(?:open )?windows search"):
        return act("open_search", "Opening Search")
    if m(r"(?:(?:press )?f |go |make it |enter |exit |toggle )?full ?screen(?: mode)?"):
        return act("press_key", "Full screen", keys="f")
    if x := m(r"scroll(?: (?:the page|it))?(?: all the way)?(?: to)?(?: the)? (up|down|top|bottom)(?: a (?:bit|little))?(?: more| again)?"):
        return act("scroll", f"Scroll {x[1]}", where=x[1])
    if m(r"(?:go )?back(?: a page| one page| to (?:the )?previous page)?(?: once)?|(?:go to (?:the )?)?previous page"):
        return act("press_key", "Back", keys="alt+left")
    if m(r"(?:open (?:a |one )?)?new tab|open (?:a|one) tab"):
        return act("press_key", "New tab", keys="ctrl+t")
    if m(r"(?:reopen|restore|bring back) (?:the )?(?:closed |last )?tab|undo (?:the )?(?:close|closed) tab|open the closed tab(?: again)?|open the tab i just closed"):
        return act("press_key", "Reopen tab", keys="ctrl+shift+t")
    if x := re.fullmatch(r"(?:type|write)(?: out| in)?[:,]? (.+)", text.rstrip(), re.I | re.S):
        content = x[1].strip().strip('"')
        if t.startswith("write") and re.match(r"(?:me )?(?:a|an|the) (?:letter|essay|poem|email|application|answer|paragraph|summary)\b", content, re.I):
            return None
        if content.endswith(".") and content.count(".") == 1:
            content = content[:-1]
        return act("type_text", "Typing", text=content)
    if x := m(r"(?:press|hit)(?: the)? (.+?)(?: key| button)?"):
        keys = parse_keys(x[1])
        if keys:
            return act("press_key", f"Press {keys}", keys=keys)
    if x := m(r"(?:press|hit)(?: on)? (?:the )?(.+?) button") or m(r"press on (?:the )?(.+)"):
        return act("click", f"Click {x[1]}", target=x[1], button="left", count=1)
    if x := m(rf"(?:open|go to|visit|load) {DOMAIN}"):
        return act("open_url", f"Opening {x[1]}", url=x[1])
    if x := m(r"(?:search|google)(?: (?:on )?(youtube|google|daraz))?(?: for)? (.+)"):
        return act("search_web", f"Searching {x[2]}", query=body[x.start(2):x.end(2)], engine=x[1] or "")
    if x := m(rf"close(?: the| this| that| my)?(?: {ORDINAL})?(?: (.+?))? tab"):
        name, dup = x[2] or "", False
        if name.startswith("duplicate") or name in ("current",):
            dup, name = name.startswith("duplicate"), ""
        return act("close_tab", "Closing tab", n=ordinal(x[1]), name=name, duplicate=dup)
    if x := m(rf"(?:switch|go)(?: to)?(?: the)?(?: {ORDINAL})?(?: (.+?))? tab"):
        name = x[2] or ""
        if name in ("next", "previous"):
            return act("press_key", f"{name.title()} tab", keys="ctrl+tab" if name == "next" else "ctrl+shift+tab")
        if name or x[1]:
            return act("switch_tab", "Switching tab", n=ordinal(x[1]), name=name)
    if m(r"close (?:the |this |that )?(?:current )?window"):
        return act("close_window", "Closing window", name="")
    if m(r"(?:close|quit|exit) (?:the |this )?(?:current )?(?:app|application|program)"):
        return act("close_window", "Closing window", name="")
    if m(r"close (?:the |this )?(?:current )?page"):
        return act("close_tab", "Closing tab", n=None, name="", duplicate=False)
    if x := m(r"close (?:the )?(youtube|instagram|facebook|gmail|chat ?gpt|daraz|github|reddit|netflix)"):
        return act("close_tab", "Closing tab", n=None, name=x[1], duplicate=False)
    if m(r"(?:close|quit|exit) (?:all|both|everything|the other|other|last \d+|\d+)\b.*"):
        return Route("ask", say="Close which ones?")
    if x := m(r"close (?:the |that )?tab (?:of|with|for|about) (?:the )?(.+)"):
        return act("close_tab", "Closing tab", n=None, name=x[1], duplicate=False)
    if x := m(r"(?:close|quit|exit) (?:the )?(.+?)(?: app| application)?"):
        if not re.fullmatch(r"(?:browser|file|pdf|video|ad|chat|menu|side ?bar|notification|search bar|last (?:one|1)|dictation(?: mode)?|quiz|full ?screen(?: mode)?)", x[1]) and x[1].split()[0] not in ("it", "this", "that", "these", "those", "on", "one", "two", "three", "four", "five") and "tab" not in x[1].split() and "window" not in x[1].split():
            return act("close_app", f"Closing {x[1]}", name=x[1])
    return None


KEYS = {"enter": "enter", "return": "enter", "escape": "esc", "esc": "esc", "tab": "tab", "space": "space", "spacebar": "space",
        "backspace": "backspace", "delete": "delete", "up": "up", "down": "down", "left": "left", "right": "right",
        "up arrow": "up", "down arrow": "down", "left arrow": "left", "right arrow": "right", "home": "home", "end": "end",
        "page up": "pageup", "page down": "pagedown", "control": "ctrl", "ctrl": "ctrl", "alt": "alt", "shift": "shift", "windows": "win", "win": "win"}


def parse_keys(spoken):
    words = re.split(r"[\s+\-]+", spoken.lower().replace("page up", "pageup").replace("page down", "pagedown").replace(" arrow", ""))
    out = []
    for w in words:
        if w in ("pageup", "pagedown"):
            out.append(w)
        elif w in KEYS:
            out.append(KEYS[w])
        elif re.fullmatch(r"[a-z0-9]|f\d{1,2}", w):
            out.append(w)
        elif w not in ("and", "plus"):
            return None
    if len([k for k in out if k not in ("ctrl", "alt", "shift", "win")]) > 1:
        return None                     # two ordinary keys are two presses, not one chord
    return "+".join(out) or None


def from_model(label, text):
    """Extract slots for a confident model label. None means the slots could not be read."""
    t = TAIL.sub("", text).lower()

    def after(verbs):
        m = re.search(rf"\b(?:{verbs})\b\s+(.+)", t)
        return m[1] if m else ""

    if label in ("close_tab", "close_window") and (re.match(r"(?:don'?t|do not|why|how|what|did|undo|reopen|pin|duplicate)\b", t)
                                                   or not re.search(r"\b(?:close|shut|remove|get rid|kill)\b", t)):
        return None
    if label == "close_tab":
        return act("close_tab", "Closing tab", n=None, name="", duplicate="duplicate" in t)
    if label == "close_window" and re.search(r"close|shut|get rid", t):
        return act("close_window", "Closing window", name="")
    if label == "close_app":
        name = after("close|quit|exit|kill")
        return act("close_app", f"Closing {name}", name=name) if name and name not in ("it", "this", "that") else None
    if label in ("open_app", "open_url"):
        name = after("open up|open|launch|start|pull up|bring up|fire up|go to|visit|load")
        name = re.sub(r"^(?:the|my) | (?:app|website|site)$", "", name)
        return act("open", f"Opening {name}", name=name) if name else None
    if label == "search_web":
        if not re.search(SEARCH_WORDS, t):
            return None                 # "save this to my playlist" is not a search
        query = re.sub(r"^(?:search(?: the web)?(?: for)?|google|look up|find(?: me)?)\s+", "", TAIL.sub("", text), flags=re.I)
        return act("search_web", f"Searching {query}", query=query, engine="")
    if label == "scroll":
        where = next((w for w in ("bottom", "top", "up", "down") if w in t.split()), "")
        return act("scroll", f"Scroll {where}", where=where) if where else None
    if label == "window_management":
        for pattern, op in (("full ?screen", "fullscreen"), ("minimi[sz]e|hide", "minimize"), ("maximi[sz]e|bigger", "maximize"),
                            ("restore", "restore"), ("left", "snap_left"), ("right", "snap_right"),
                            ("show (?:the )?desktop|minimi[sz]e (?:all|everything)", "desktop"), ("switch window|alt tab", "next")):
            if re.search(pattern, t):
                if op == "fullscreen":
                    return act("press_key", "Full screen", keys="f")
                return act("window", op.replace("_", " ").title(), op=op)
        return None
    if label in ("music_control", "play_music", "system_control"):
        if x := re.search(r"\b(unmute|mute)\b", t):
            return act("mute", x[1].title(), on=x[1] == "mute")
        for pattern, key in ((r"volume up|louder|turn it up|increase .*volume", "volumeup"),
                             (r"volume down|quieter|turn it down|(?:lower|decrease) .*volume", "volumedown"),
                             (r"\bnext\b|\bskip\b", "nexttrack"), (r"\bprevious\b|last (?:song|track)", "prevtrack"),
                             (r"\b(?:play|pause|resume)\b", "playpause")):
            if re.search(pattern, t):
                if key == "playpause" and label == "system_control":
                    continue
                return act("media", key, key=key)
        if "screenshot" in t:
            return act("screenshot", "Screenshot")
        if "setting" in t:
            return act("open_settings", "Opening Settings")
        if re.search(r"\bsearch\b", t):
            return act("open_search", "Opening Search")
        return None
    if label == "press_key":
        keys = parse_keys(after("press|hit|tap"))
        return act("press_key", f"Press {keys}", keys=keys) if keys else None
    if label == "type_text":
        if re.match(r"write (?:me )?(?:a|an|the) (?:letter|essay|poem|email|application|answer|paragraph|summary)\b", t):
            return None
        content = after("type|write|enter|put")
        return act("type_text", "Typing", text=content) if content else None
    return None


PLANNED = {"click_target", "hover_target", "drag_target", "react_emoji", "message_person", "form_fill", "file_action"}


LAST_RESORT = [("Number the screen", act("show_numbers", "Numbering")), ("Show the grid", act("grid", "Grid"))]


class Router:
    def __init__(self, classify, thresholds, planner=lambda: False, names=()):
        from .features import commands      # these import this module, so they load late
        from . import features, games
        self.commands, self.features, self.games = commands, features, games
        self.classify, self.planner = classify, planner
        self.names = names if callable(names) else (lambda fixed=list(names): fixed)
        self.t = thresholds

    def threshold(self, label):
        if label in ("confirm", "cancel"):
            return max(self.t.get("consequential", 0.97), 0.97)
        return self.t.get("intents", {}).get(label, self.t.get("default", 0.85))

    def known(self, name):
        """Is this an app or site we could actually open?"""
        name = name.lower().strip()
        if not name:
            return False
        names = [n.lower() for n in self.names()]
        return name in names or any(re.search(rf"\b{re.escape(name)}\b", n) for n in names) or bool(re.fullmatch(DOMAIN, name))

    def expand(self, clause):
        """'open notepad and spotify' is two commands; segmentation can't know that 'spotify' is one."""
        text = tidy(normalize(clause))
        if m := re.fullmatch(r"(open|launch|start|close|quit) (.+?)(?:,| and) (.+?)(?:,? and (.+))?", text, re.I):
            names = [n for n in m.groups()[1:] if n]
            if all(n.lower() in [x.lower() for x in self.names()] for n in names):
                return [f"{m[1]} {n}" for n in names]
        return [clause]

    def rules(self, text, body):
        from .features import care, more, teach
        return teach.match(body) or care.match(body) or more.match(body) or self.games.match(body) or self.commands.match(body) or self.features.match(body) or exact(text)

    def phrases(self):
        """The user's own command names, which sound-alike matching should know about."""
        from .features import teach
        return ([f"click {n}" for n in teach.targets()] + list(config.read_json("aliases.json", {}))
                + [f"run {r['name']} routine" for r in config.load("settings").get("routines", []) if isinstance(r, dict)] + [f"open {n}" for n in self.names()])

    def known_route(self, phrase):
        if phrase in config.read_json("aliases.json", {}):
            return act("alias_run", phrase, phrase=phrase)
        if route := self.rules(phrase, phrase):
            return route
        return act("open", f"Opening {phrase[5:]}", name=phrase[5:]) if phrase.startswith("open ") else None

    def sound_alikes(self, said):
        """[(score, phrase, route)] for harmless commands that sound like what was said."""
        if VERBATIM.match(said):
            return []
        out = []
        for score, phrase in fallback.candidates(said, self.phrases()):
            route = self.known_route(phrase)
            if route and route.kind == "act" and route.action not in RISKY_ACTIONS and not route.confirm:
                out.append((score, phrase, route))
        return out

    def route(self, clause):
        text = normalize(clause)
        if not text.strip(" .,?!"):
            return Route("ignore")
        body = tidy(text)
        if re.match(r"(?:don'?t|do not) (?:close|delete|shut|restart|send|remove|clear|turn off)\b", body.lower()):
            return Route("ignore")
        if route := self.rules(body if body.lower() != TAIL.sub("", text).lower() else text, body):
            return route
        if (numeric := digits(body)) != body and (route := self.rules(numeric, numeric)):
            return route
        if not VERBATIM.match(body) and (fixed := respell(numeric)) != numeric:
            if (route := self.rules(fixed, fixed)) and route.kind == "act" and route.action not in RISKY_ACTIONS:
                return route
        m = re.fullmatch(r"(?:open(?: up)?|go to|launch|start|pull up|bring up|fire up|run) (?:the |my |a )?(.+?)(?: app| website| browser)?", body.lower())
        if m and m[1] in [n.lower() for n in self.names()]:
            return act("open", f"Opening {m[1]}", name=m[1])
        if route := self.commands.question(body):
            if self.planner():
                return route
        planning = self.planner()
        close = self.sound_alikes(body.lower())
        tried = ["exact: no match", "sound-alike: " + (f"{close[0][1]!r} {close[0][0]:.2f}" if close else "nothing close")]
        if close and close[0][0] > fallback.CLOSE:
            _, phrase, route = close[0]
            return Route("ask", say=f"Did you mean {phrase}?", options=[(f"Yes, {phrase}", route)])
        ranked = self.classify(body.lower())
        (label, p), (second, p2) = ranked[0], ranked[1]
        words = len(body.split())
        if label in ("wait_nothing", "chat") and p >= 0.5 and (label == "wait_nothing" or words < 3 or not planning):
            return Route("ignore")
        if label == "incomplete" and p >= 0.5 and words < 6 and not re.match(r"(?:open|close|click|play|show) (?:the |that |this )?(?!the$|that$|this$)\w+", body.lower()):
            return Route("wait", say=text)
        sure = p >= self.threshold(label) and p - p2 >= self.t.get("margin", 0.2)
        if sure:
            if label == "cancel":
                return Route("cancel", say="Stopped")
            if route := self.features.from_label(label, body):
                return route
            route = from_model(label, text if not body else body)
            if route and label not in PLANNED:
                unusable = route.action in ("open", "close_app") and not self.known(route.args.get("name", ""))
                # long sentences usually ask for more than one slot can hold
                if not planning or (not unusable and words <= 7):
                    return route
        if planning:
            if words < 2 and not sure:
                return Route("ignore")          # a lone misheard word isn't worth a model call
            return Route("act", "plan", {"goal": body}, "Working it out", trace=tried + [f"clause model: {label} {p:.2f}"])
        guesses = []
        for name in (label, second):
            route = from_model(name, body)
            if route and route.say not in [o[0] for o in guesses]:
                guesses.append((route.say, route))
        guesses += [(phrase, route) for _, phrase, route in close[:2] if phrase not in [g[0] for g in guesses]]
        tried += [f"clause model: {label} {p:.2f}", "planner: not set up"]
        return Route("ask", say="Which did you mean?" if guesses else "I didn't catch that. Pick one, or say it another way",
                     options=guesses[:3] + LAST_RESORT, trace=tried)
