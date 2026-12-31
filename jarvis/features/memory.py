"""memory.md (facts about the user) and soul.md (how JARVIS talks), plus voice commands to change the memory."""
import html
import re

from .. import config
from ..results import Result
from ..router import act

MEMORY = config.ROOT / "memory.md"
SOUL = config.ROOT / "soul.md"                  # your own copy, not in git; the example is used until then
if not SOUL.exists():
    SOUL = config.ROOT / "soul.example.md"
TOLD = "## Things you told me"
PRIVATE = re.compile(r"\b(?:pass ?words?|passcodes?|pin|otp|api keys?|secret key|recovery|cvv|card number)\b", re.I)


def read(path):
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def context():
    """Both files for a model prompt, with anything that looks like a secret removed."""
    lines = (read(SOUL) + "\n" + read(MEMORY)[:8000]).splitlines()
    text = "\n".join(config.redact(line) for line in lines if line.strip() and not line.startswith("Edit this file"))
    return f"\n{text}\nUse these notes only when they help with the question.\n" if text else ""


def match(body):
    t = body.lower()
    if x := re.fullmatch(r"(?:please )?remember (?:that |this[:,] ?|(?=(?:my|i|i'm) ))(.+)", body, re.I):
        return act("remember", "Remembering", fact=x[1])
    if re.fullmatch(r"what (?:else )?do you (?:know|remember)(?: about me)?|(?:show|read|open)(?: me)?(?: my| your| the)? memory", t):
        return act("memory", "Memory")
    if x := re.fullmatch(r"(?:forget (?:that|about|what i said about)|remove from (?:your |my )?memory) (?!(?:it|that)$)(.+)", t):
        return act("forget", f"Forget what you told me about {x[1]}", about=x[1], confirm=True)
    return None


class Memory:
    def do_remember(self, fact):
        fact = " ".join(str(fact).split())
        if PRIVATE.search(fact) or config.redact(fact) != fact:
            return Result(False, "I don't keep passwords, codes or keys in memory.")
        text = read(MEMORY) or "# Memory\n"
        if TOLD not in text:
            text = text.rstrip() + f"\n\n{TOLD}\n"
        MEMORY.write_text(f"{text.rstrip()}\n- {fact}\n", encoding="utf-8")
        return Result(True, f"I'll remember that {fact}")

    def do_memory(self):
        rows, section = [], ""
        for line in read(MEMORY).splitlines():
            if line.startswith("## "):
                section = line[3:]
            elif line.startswith("- "):
                rows.append(f"<b>{html.escape(section)}</b><br>{html.escape(line[2:])}")
        return Result(True, "Here's what I know about you" if rows else "Nothing saved yet", panel=("Memory", rows))

    def do_forget(self, about):
        head, mark, told = read(MEMORY).partition(TOLD)
        words = re.findall(r"\w+", about.lower())
        lines = told.splitlines()
        found = [i for i, line in enumerate(lines)
                 if line.startswith("- ") and words and all(re.search(rf"\b{re.escape(w)}\b", line.lower()) for w in words)]
        if len(found) != 1:
            why = f"{len(found)} memories mention {about}; say more of the one you mean" if found else \
                f"Nothing you told me mentions {about}. Other facts can be edited in memory.md"
            return Result(False, why)
        gone = lines.pop(found[0])[2:]
        MEMORY.write_text(head + mark + "\n".join(lines).rstrip() + "\n", encoding="utf-8")
        return Result(True, f"Forgotten: {gone}")
