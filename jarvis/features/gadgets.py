"""Contrast at the pointer, regex by voice, English to a terminal command, and a log watcher."""
import html
import os
import re
import threading
from pathlib import Path

from .. import config
from ..grounding import parse_json
from ..results import Result
from ..router import act

REGEXES = [
    (r"nepali? (?:phone|mobile)(?: number)?s?|phone numbers? (?:in|for|from) nepal", r"(?<!\d)(?:\+?977[- ]?)?(?:9[678]\d{8}|0\d{1,2}[- ]?\d{6,7})(?!\d)", "9841234567"),
    (r"e-?mail(?: address)?(?:es)?", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "name@example.com"),
    (r"(?:urls?|links?|web addresses?)", r"https?://[^\s<>\"']+", "https://example.com/page"),
    (r"(?:iso )?dates?", r"\b\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b", "2027-01-01"),
    (r"ip(?: v?4)?(?: address)?(?:es)?", r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b", "192.168.1.1"),
    (r"hex colou?r(?: code)?s?", r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", "#1A2B3C"),
    (r"numbers?", r"-?\d+(?:\.\d+)?", "42.5"),
]
BAD = re.compile(r"(?i)\b(?:error|exception|fatal|critical|traceback|fail(?:ed|ure)?|panic)\b")


def match(body):
    t = body.lower().replace("\u2019", "'")

    def m(pattern):
        return re.fullmatch(pattern, t)

    if m(r"(?:(?:check|get|show|what(?:'s| is))(?: me)? )?(?:the )?(?:colou?r )?contrast(?: ratio)?(?: (?:with|against|of|to|for) (?:this|here|that|this colou?r))?|"
         r"compare (?:this|the) colou?r|contrast this|compare contrast"):
        return act("contrast", "Comparing colours")
    regex = r"(?:reg ?(?:ex|x)|rejex|regular expression)"
    if x := m(rf"test (?:it|that|this|the {regex})(?: {regex})? (?:with|on|against) (.+)"):
        return act("regex_test", "Testing", text=body[x.start(1):x.end(1)])
    if x := m(rf"(?:(?:make|write|build|give|create|generate)(?: me)? )?(?:a |an |the )?{regex} (?:for|to (?:match|find)|that matches) (.+?)"
              r"(?: and test (?:it )?(?:with|on|against) (.+))?"):
        return act("regex", "Building a regex", what=x[1], test=body[x.start(2):x.end(2)] if x[2] else "")
    if x := m(r"(?:(?:what(?:'s| is)|give me|show me|get me) )?(?:the )?(?:(?:terminal|powershell|command line|shell) )?command (?:for|to) (.+)") or \
            m(r"translate (?:this )?(?:to|into) (?:a )?(?:terminal |powershell )?command[:,]? (.+)") or \
            m(r"how (?:do|can) i (.+?) (?:in|from|using) (?:the )?(?:terminal|powershell|command line)"):
        return act("command_for", "Writing the command", task=body[x.start(1):x.end(1)])
    if x := m(r"(?:watch|monitor|tail|follow)(?: the| my)? (?:log(?: file)?(?: called| named| for| of)? (.+)|(.+?) logs?(?: file)?)") or \
            m(r"(?:watch|monitor|tail) (this|the copied) (?:log |file|log file)"):
        return act("watch_log", "Watching the log", name=next(g for g in x.groups() if g))
    if m(r"stop (?:watching|monitoring|tailing|following)(?: .+)?"):
        return act("unwatch_log", "Stopping")
    return None


def luminance(rgb):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = map(channel, rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a, b):
    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def find_log(name, roots):
    """A path as said or copied, JARVIS's own log, else the newest .log or .txt with that name."""
    name = name.strip().strip('"')
    if os.path.isfile(name):
        return Path(name)
    if re.sub(r"\W", "", name.lower()) in ("jarvis", "your", "own"):
        return config.DATA / "jarvis.log"
    want = re.sub(r"[^a-z0-9]", "", name.lower().removesuffix(" dot log"))
    found = []
    for root in roots:
        for pattern in ("*.log", "*.txt", "*/*.log", "*/*.txt"):
            found += [p for p in Path(root).glob(pattern) if want and want in re.sub(r"[^a-z0-9]", "", p.stem.lower())]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


class LogTail:
    """New error lines only: starts at the end, survives rotation and says each kind of line once."""

    def __init__(self, path):
        self.path, self.seen, self.rest = Path(path), set(), ""
        self.position = self.path.stat().st_size

    def poll(self):
        try:
            size = self.path.stat().st_size
            if size < self.position:
                self.position, self.rest = 0, ""
            with open(self.path, "rb") as f:
                f.seek(max(self.position, size - 200_000))
                chunk = f.read()
        except OSError:
            return []
        self.position = size
        *lines, self.rest = (self.rest + chunk.decode("utf-8", "replace")).split("\n")
        new = []
        for line in lines:
            kind = re.sub(r"\d+", "#", line)
            if BAD.search(line) and kind not in self.seen:
                self.seen.add(kind)
                new.append(config.redact(line.strip())[:200])
        return new


class Gadgets:
    picked = None               # (r, g, b) of the last colour read at the pointer
    regex_pattern = ""
    watcher = None              # the event that stops the log thread
    notify = staticmethod(lambda title, lines: None)     # the app sets this

    def do_contrast(self):
        first = self.picked
        result = self.do_pixel_color()
        if not result.ok:
            return result
        if not first:
            return Result(True, "Got the first colour. Point at the other one and say 'contrast'", panel=result.panel)
        ratio = contrast_ratio(first, self.picked)
        verdict = "passes AAA" if ratio >= 7 else "passes AA" if ratio >= 4.5 else "large text only" if ratio >= 3 else "fails"
        codes = ["#%02X%02X%02X" % c for c in (first, self.picked)]
        swatch = f"<span style='background-color:{codes[0]};color:{codes[1]}'>&nbsp;Sample text&nbsp;</span>"
        return Result(True, f"Contrast {ratio:.2f} to 1, {verdict}", panel=("Contrast", [swatch, f"{codes[0]} and {codes[1]}", f"<b>{ratio:.2f} : 1</b> {verdict}"]))

    def do_regex(self, what, test=""):
        known = next(((p, ex) for name, p, ex in REGEXES if re.fullmatch(rf"(?:all |a |an |the )?(?:valid )?(?:{name})", what.lower().strip(" ."))), None)
        if known:
            pattern, example = known
        else:
            self.ui_status("Building a regex", what)
            reply = parse_json(self.llm('Reply only JSON {"pattern": "a Python regular expression", "example": "one string it matches"}.', what))
            pattern, example = str(reply["pattern"]), str(reply.get("example", ""))
            try:
                re.compile(pattern)
            except re.error:
                return Result(False, "The regex that came back doesn't compile. Say it another way")
        self.regex_pattern = pattern
        self.clipboard(pattern)
        checked = self.do_regex_test(test or example)
        return Result(True, "Regex copied. " + checked.message, panel=checked.panel)

    def do_regex_test(self, text):
        if not self.regex_pattern:
            return Result(False, "Ask for a regex first")
        text = text.strip()[:500]
        found = re.search(self.regex_pattern, text) or re.search(self.regex_pattern, re.sub(r"(?<=\d) (?=\d)", "", text))
        message = f"It matches {found[0]}" if found else "It doesn't match that"
        return Result(True, message, panel=("Regex", [f"<span style='font-family:Consolas'>{html.escape(self.regex_pattern)}</span>",
                                                      f"Test: {html.escape(text)}", html.escape(message)]))

    def do_command_for(self, task):
        reply = self.llm("Reply with only one PowerShell command for Windows 10 that does the task. No explanation.", task)
        command = next((line.strip().strip("`") for line in reply.splitlines()
                        if line.strip().strip("`") and line.strip().strip("`").lower() not in ("powershell", "shell", "bash")), "")
        if not command:
            return Result(False, "I couldn't write that command")
        options = [("Run it", act("terminal", "Running", command=command, confirmed=True)),
                   ("Copy it", act("copy_command", "Copying", command=command))]
        return Result(True, f"Run {command[:60]}?", options,
                      panel=("Command, not run yet", [f"<span style='font-family:Consolas'>{html.escape(command)}</span>"]))

    def do_copy_command(self, command):
        self.clipboard(command)
        return Result(True, "Copied. Nothing was run")

    def do_watch_log(self, name):
        from .desktop import folder
        if name in ("this", "the copied"):
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                name = str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT))
            except (TypeError, OSError):
                name = ""
            finally:
                win32clipboard.CloseClipboard()
        path = find_log(name, [p for p in (folder("downloads"), folder("documents"), folder("desktop")) if p])
        if not path or not path.is_file():
            return Result(False, "I couldn't find that log. Copy its path and say 'watch this log file'")
        self.do_unwatch_log()
        tail, stop = LogTail(path), threading.Event()
        self.watcher = stop

        def run():
            while not stop.wait(2):
                if lines := tail.poll():
                    self.notify(f"New error in {path.name}", lines[-5:])
        threading.Thread(target=run, daemon=True, name="log-watch").start()
        return Result(True, f"Watching {path.name} for new errors")

    def do_unwatch_log(self):
        if not self.watcher:
            return Result(True, "I'm not watching a log")
        self.watcher.set()
        self.watcher = None
        return Result(True, "Stopped watching the log")
