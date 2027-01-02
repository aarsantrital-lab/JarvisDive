"""Elements first: what the front window says about itself, as a short list. A picture only when that isn't enough."""
import hashlib
import re
from dataclasses import dataclass, field

from ..bridge import CLICKABLE, OTP_CONTEXT, clean

ENOUGH = 5          # fewer controls than this and the list says too little
LIMIT = 120
TYPED = {"edit", "combobox", "document"}
TOKEN = re.compile(r"eyJ[\w-]{8,}\.[\w-]+\.[\w-]+|\b(?:gh[pousr]|github_pat|xox[abp])_?[\w-]{16,}")
LABELLED = re.compile(r"(?i)\b(pass(?:word|wd|code)?|api[_ -]?key|client secret|secret|access token|token)\s*[:=]\s*\S+")


def scrub(text, otp=False):
    return LABELLED.sub(r"\1: [redacted]", TOKEN.sub("[redacted]", clean(text, otp)))


@dataclass
class Control:
    name: str
    role: str
    center: tuple


@dataclass
class Page:
    app: str = ""
    title: str = ""
    url: str = ""
    controls: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    focused: str = ""
    selection: str = ""

    def signature(self):
        """What the page says, without clocks and counters."""
        lines = [f"{c.role} {c.name}" for c in self.controls] + self.texts
        return frozenset([*(re.sub(r"\d+(?::\d+)+|\d+ ?%", "#", x) for x in lines), f"title {self.title}", f"url {self.url}",
                          f"focus {self.focused}", f"selected {self.selection}"])

    def enough(self):
        return len(self.controls) >= ENOUGH

    def listing(self, with_selection=True):
        head = f"App: {self.app}\nWindow: {self.title}" + (f"\nAddress: {self.url}" if self.url else "")
        if self.focused:
            head += f"\nKeyboard is in: {self.focused}"
        if self.selection and with_selection:
            head += f"\nSelected text: {self.selection[:500]}"
        rows = [f"{i}. {c.role} \"{c.name}\"" for i, c in enumerate(self.controls, 1)]
        return "\n".join([head, "Controls (number, kind, name):", *rows, *(["Text:"] + [f"- {t}" for t in self.texts] if self.texts else [])])

    def find(self, name, typed=False):
        """The one control called this. None when there is none, or more than one."""
        want = _plain(name)
        pool = [c for c in self.controls if not typed or c.role in TYPED]
        for test in (lambda n: n == want, lambda n: n.startswith(want + " "), lambda n: re.search(rf"\b{re.escape(want)}\b", n)):
            if want and (found := [c for c in pool if test(_plain(c.name))]):
                return found[0] if len(found) == 1 else None
        return None

    def at(self, point):
        near = [c for c in self.controls if abs(c.center[0] - point[0]) < 40 and abs(c.center[1] - point[1]) < 20]
        return min(near, key=lambda c: abs(c.center[0] - point[0]) + abs(c.center[1] - point[1]), default=None)


def _plain(name):
    return " ".join(re.sub(r"\([^)]*\)\s*$", "", str(name)).lower().split())


def build(elements, app="", title="", url="", focused="", selection="", ocr=()):
    """A Page from UIA elements (and OCR text where UIA is thin). Passwords, keys and one-time codes never get in."""
    otp = any(OTP_CONTEXT.search(t) for t in [title, selection, focused, *(e.name for e in elements), *(t for t, _ in ocr)])
    controls, texts, seen = [], [], set()
    for e in sorted(elements, key=lambda e: (e.center[1] // 24, e.center[0])):
        if e.password or not e.name:
            continue
        name = " ".join(scrub(e.name, otp).split())[:60]
        if e.role in CLICKABLE and len(controls) < LIMIT:
            controls.append(Control(name, e.role, e.center))
        elif e.role == "text" and name not in seen and len(texts) < 60:
            texts.append(name)
            seen.add(name)
    for text, (x, y, w, h) in ocr:
        name = " ".join(scrub(text, otp).split())[:60]
        if name and name not in seen and len(controls) < LIMIT:
            controls.append(Control(name, "seen text", (x + w // 2, y + h // 2)))
            seen.add(name)
    return Page(app=app, title=scrub(title, otp), url=scrub(url.split("?")[0].split("#")[0], otp), controls=controls, texts=texts,
                focused=scrub(focused, otp)[:60], selection=scrub(selection, otp)[:1000])


def fingerprint(image):
    """A small grey copy: a caret or a clock barely changes it, a new panel does."""
    return hashlib.md5(image.convert("L").resize((160, 100)).point(lambda v: v // 32).tobytes()).hexdigest()
