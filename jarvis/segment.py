"""Turns streaming transcripts into clauses, each emitted exactly once."""
import re

from .text import normalize

STARTERS = (r"(?:open|close|type|write|press|scroll|search|go|switch|play|pause|resume|click|message|reply|minimi[sz]e|maximi[sz]e|"
            r"snap|shut|restart|lock|turn|volume|mute|unmute|new|take|remember|launch|quit|exit|full ?screen|stop|cancel|start|run|save|"
            r"never ?mind|no wait|actually|what|next|previous|show|then|also|hover|double|right[- ]click|select|send|latest|newest|the latest|"
            r"remind|set (?:a|an|the|my|volume|brightness)|check|compare|summari[sz]e|explain|fill|draft|draw|define|find|read|add|make|zoom|"
            r"refresh|reload|copy|paste|quiz|teach|maximise|restore|tell me|calculate)\b")
BOUNDARY = re.compile(rf"(?:[.?!;,](?=\s)\s*(?:and\s+then\s+|and\s+also\s+|then\s+|and\s+)?|\s+(?:and\s+then|and\s+also|then|and)\s+)"
                      rf"(?={STARTERS})", re.I)
CONTENT = re.compile(r"^(?:(?:hey jarvis|jarvis|please|and|then|also)[\s,]+)*(?:type|write|take a note|make a note|note|draft|reply|message|"
                     r"remind me|set a reminder|add|(?:ask|tell) (?:antigravity|chat ?gpt|gemini|claude|perplexity|copilot))\b", re.I)


VERB_PAIR = re.compile(r"\S\s+(?:open|close|read|write|copy|cut|save|shut down)$", re.I)
REMIND = re.compile(r"^(?:(?:hey jarvis|jarvis|please|and|then|also|can you|could you)[\s,]+)*(?:remind me|set a reminder)\b", re.I)
HAS_TIME = re.compile(r"\b(?:at \d|in \d+ (?:min|hour|sec)|tomorrow|tonight)", re.I)
TODO = re.compile(r"\b(?:to|in|on) (?:my |the )?(?:to ?-?do|task list|list)", re.I)


def split(text):
    if re.match(r"\s*(?:hey jarvis[,.]? )?when(?:ever)? i say\b", text, re.I):
        return [text.strip()]            # the whole sentence defines an alias
    out, start = [], 0
    for m in BOUNDARY.finditer(text):
        # dictated words keep their own "and" and punctuation; only "then" ends them
        if CONTENT.match(text[start:m.start()].strip()) and "then" not in m[0].lower() and not re.fullmatch(r"(?:press|hit) enter[.!]?", text[m.end():].strip(), re.I):
            continue
        head = text[start:m.start()].strip()
        bare = not re.match(r"[.?!;]", m[0].strip())
        if re.fullmatch(r"(?:in )?(?:the )?(?:terminal|powershell)", head, re.I):
            continue
        if bare and m[0].strip().lower() == "and" and VERB_PAIR.search(head):
            continue
        if bare and REMIND.match(head) and not HAS_TIME.search(head):
            continue
        if bare and re.match(r"add\b", head, re.I) and not TODO.search(head) and TODO.search(text[m.end():]):
            continue
        out.append(head)
        start = m.end()
    out.append(text[start:])
    # fillers between commas ("Uh, can you, like, ...") are not clauses of their own
    return [p.strip() for p in out if p and normalize(p).strip(" .,?!;")]


class Segmenter:
    def __init__(self):
        self.reset()

    def reset(self):
        self.carry = []      # words from final segments not yet emitted
        self.used = 0        # words of the current segment already emitted
        self.previous = []   # parts of the last interim, to require stability

    def _words(self, text):
        return text.split()[self.used:]

    def interim(self, text):
        self._current = text.split()
        parts = split(" ".join(self.carry + self._words(text)))
        done = []
        # A clause is done when another follows it and it did not change between two interims.
        while len(parts) > 1 and self.previous and parts[0] == self.previous[0]:
            clause = parts.pop(0)
            self.previous.pop(0)
            done.append(clause)
            self._consume(clause)
        self.previous = parts
        return done

    def _consume(self, clause):
        count = len(clause.split())
        take = min(count, len(self.carry))
        self.carry = self.carry[take:]
        self.used += count - take
        # drop the joining words ("and", "then") that split() removed
        while True:
            head = (self.carry or self._current[self.used:])[:1]
            if not head or head[0].lower().strip(",.") not in ("and", "then", "also"):
                return
            if self.carry:
                self.carry.pop(0)
            else:
                self.used += 1

    def final(self, text, speech_final):
        words = self.carry + self._words(text)
        self.used, self.previous = 0, []
        parts = split(" ".join(words))
        if speech_final or not parts:
            self.carry = []
            return parts
        self.carry = parts[-1].split()
        return parts[:-1]

    def flush(self):
        parts = split(" ".join(self.carry))
        self.carry = []
        return parts
