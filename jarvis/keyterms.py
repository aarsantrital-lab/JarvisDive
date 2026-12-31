"""Deepgram keyterm list: pinned, then added, then dynamic terms by use. The budget cannot be exceeded."""
import math
import re
import threading

from . import config

BUDGET = 450        # Deepgram's hard limit is 500 tokens across all keyterms
MAX_TERMS = 100


def tokens(term):
    """Deliberately high estimate: a token per 3 characters per word, per byte for non-ASCII, plus one."""
    total = 1
    for word in term.split():
        total += math.ceil(len(word) / 3) if word.isascii() else len(word.encode())
    return total


def fit(groups):
    out, seen, spent = [], set(), 0
    for group in groups:
        for term in group:
            term = " ".join(str(term).split())
            cost = tokens(term)
            if not term or term.lower() in seen or cost > 40:
                continue
            if spent + cost > BUDGET or len(out) >= MAX_TERMS:
                continue
            out.append(term)
            seen.add(term.lower())
            spent += cost
    return out


class Keyterms:
    def __init__(self, sources=lambda: [], on_change=lambda terms: None):
        self.sources, self.on_change = sources, on_change
        self.lock = threading.Lock()

    def data(self):
        return config.load("keyterms")

    def current(self):
        data = self.data()
        usage = config.read_json("usage.json", {})
        dynamic = sorted((t for t in self.sources() if len(t) <= 40), key=lambda t: -usage.get(t.lower(), 0))
        return fit([data.get("pinned", []), reversed(data.get("added", [])), dynamic])

    def add(self, word):
        with self.lock:
            data = self.data()
            data.setdefault("added", [])
            if word.lower() not in [w.lower() for w in data["added"] + data.get("pinned", [])]:
                data["added"].append(word)
                config.save("keyterms", data)
        terms = self.current()
        self.on_change(terms)
        return word.lower() in [t.lower() for t in terms]

    def used(self, name):
        with self.lock:
            usage = config.read_json("usage.json", {})
            usage[name.lower()] = usage.get(name.lower(), 0) + 1
            config.write_json("usage.json", usage)

    def correct(self, text):
        for wrong, right in (self.data().get("corrections") or {}).items():
            text = re.sub(rf"\b{re.escape(wrong)}\b", lambda _: right, text, flags=re.I)
        return text
