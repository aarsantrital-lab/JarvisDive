"""When nothing matched: sound-alike commands, numbered choices and a log of what was missed."""
import difflib
import json
import logging
import re
import time

from . import config, winio

log = logging.getLogger("fallback")
CLOSE = 0.8         # above this a sound-alike is worth asking "did you mean"
MAYBE = 0.6         # above this it is offered among the numbered choices
LOG = "rejected.jsonl"

PHRASES = [
    "open settings", "open search", "lock the pc", "take a screenshot", "copy the link", "full screen", "new tab", "close tab",
    "reopen tab", "next tab", "previous tab", "go back", "scroll down", "scroll up", "scroll to the top", "scroll to the bottom",
    "show numbers", "hide numbers", "show grid", "hide grid", "minimize everything", "close window", "pause the video",
    "next video", "turn on captions", "speed up the video", "slow down the video", "what time is it", "battery level",
    "check the internet", "copy that answer", "open bookmarks", "address bar", "file explorer", "show history", "undo that",
    "what can you do", "start dictation", "stop dictation", "show my reminders", "show my to do list", "read my notes",
    "what's on my screen", "copy the screen text", "summarize this page", "check my mail", "check unread messages",
    "what song is this", "shuffle", "like this song", "show routines", "show aliases", "restart jarvis", "show the island",
    "empty the recycle bin", "diagnose lag", "move this to the other screen", "open latest download", "duplicate tab",
    "copy everything", "reset zoom", "mute", "unmute", "volume up", "volume down", "brightness up", "brightness down",
    "play next song", "previous song", "show rejected commands", "show taught targets",
]
_NEGATED = re.compile(r"\b(?:don'?t|do not|never|not|why|how|without)\b")


def key(text):
    """A rough phonetic key: Nepali-friendly spelling folds, then each word's first letter and its consonants."""
    from .features.pick import sound
    return " ".join(w[0] + re.sub(r"[aeiouh]", "", w[1:]) for w in sound(text).split())


def similar(a, b):
    text = difflib.SequenceMatcher(None, a, b).ratio()
    if text < 0.5:
        return text
    return max(text, (text + difflib.SequenceMatcher(None, key(a), key(b)).ratio()) / 2)


def candidates(said, extra=(), limit=3):
    """[(score, phrase)] for known commands that sound like what was said, best first."""
    said = said.lower().strip(" .?!,")
    words = said.split()
    if not words or len(words) > 8 or _NEGATED.search(said):
        return []
    numbers = re.findall(r"\d+", said)
    scored = []
    for phrase in dict.fromkeys([*extra, *PHRASES]):
        if abs(len(phrase.split()) - len(words)) > 1 or re.findall(r"\d+", phrase) != numbers:
            continue
        if (score := similar(said, phrase.lower())) >= MAYBE:
            scored.append((score, phrase))
    return sorted(scored, key=lambda s: -s[0])[:limit]


def record(said, stages):
    """Keep every command that ended in "which did you mean", so the router can learn it later."""
    try:
        hwnd = winio.foreground()
        app, title = winio.process_name(hwnd), winio.title(hwnd)
    except Exception:
        app = title = ""
    line = json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "said": said, "app": app, "title": title, "stages": list(stages)},
                      ensure_ascii=False)
    try:
        with open(config.DATA / LOG, "a", encoding="utf-8") as f:
            f.write(config.redact(line) + "\n")
    except OSError:
        log.warning("couldn't write the rejected log", exc_info=True)


def recorded(limit=30):
    try:
        lines = (config.DATA / LOG).read_text(encoding="utf-8").splitlines()[-limit:]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out
