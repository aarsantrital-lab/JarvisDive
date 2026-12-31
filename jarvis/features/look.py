"""Changing how JARVIS looks by voice: "christmas theme", "light mode", "use the pill notch", "candy cane cursor"."""
import re

from .. import theme, winio
from ..results import Result
from ..router import act

PALETTE_WORDS = {"jarvis": "jarvis", "green": "jarvis", "default": "jarvis", "tide": "tide", "blue": "tide", "ocean": "tide",
                 "iris": "iris", "purple": "iris", "rose": "rose", "pink": "rose", "amber": "amber", "orange": "amber",
                 "fern": "fern", "forest": "fern", "christmas": "christmas", "xmas": "christmas", "winter": "christmas",
                 "halloween": "halloween", "spooky": "halloween", "tihar": "tihar", "dashain": "tihar", "festival": "tihar",
                 "diwali": "tihar", "pixel": "pixel", "retro": "pixel", "season": "season", "seasonal": "season"}
NOTCH_WORDS = {"classic": "classic", "normal": "classic", "original": "classic", "pill": "pill", "floating": "pill", "island": "pill",
               "bar": "bar", "bottom": "bar", "dot": "dot", "minimal": "dot", "corner": "dot", "pixel": "pixel", "retro": "pixel"}
CURSOR_WORDS = {"pixel": "pixel", "arrow": "arrow", "smooth": "arrow", "comet": "comet", "glow": "comet", "ring": "ring",
                "target": "ring", "crosshair": "ring", "candy": "candy", "candy cane": "candy", "christmas": "candy", "off": "off",
                "hidden": "off", "no": "off"}

CATALOG = {
    "look": ("change JARVIS's own theme, light/dark mode, notch style or cursor", {
        "palette": [*theme.CHOICES["palette"], None], "mode": [*theme.CHOICES["mode"], None], "notch": [*theme.CHOICES["notch"], None],
        "size": [*theme.CHOICES["size"], None], "cursor": [*theme.CHOICES["cursor"], None], "speed": [*theme.CHOICES["speed"], None]}),
    "my_settings": ("open JARVIS's own settings or its list of tools", {"page": ["appearance", "tools", "behavior", "keys", None]}),
}


def match(body):
    t = body.lower().replace("\u2019", "'")

    def m(pattern):
        return re.fullmatch(pattern, t)
    change = r"(?:(?:change|switch|set|make|use|apply|turn on|enable|give me|i want)(?: the| your| my| to| a| an)* )?"
    words = "|".join(sorted(PALETTE_WORDS, key=len, reverse=True))
    if x := m(rf"{change}(?:theme (?:to )?)?({words}) (?:theme|mode colou?rs?|look)") or \
            m(rf"(?:change|switch|set)(?: the| your)? theme(?: to)? (?:the )?({words})"):
        return act("look", f"{x[1].title()} theme", palette=PALETTE_WORDS[x[1]])
    if x := m(rf"{change}(dark|light)(?: mode| theme| appearance)") or m(r"go (dark|light)(?: mode)?"):
        return act("look", f"{x[1].title()} mode", mode=x[1])
    notch = "|".join(sorted(NOTCH_WORDS, key=len, reverse=True))
    if x := m(rf"{change}(?:({notch}) notch|notch (?:to |style )?({notch}))"):
        return act("look", "Changing the notch", notch=NOTCH_WORDS[x[1] or x[2]])
    if x := m(rf"(?:make )?(?:the |your )?notch (bigger|smaller|wider|compact|regular|normal)"):
        size = {"bigger": "wide", "wider": "wide", "smaller": "compact", "normal": "regular"}.get(x[1], x[1])
        return act("look", "Changing the notch", size=size)
    cursor = "|".join(sorted(CURSOR_WORDS, key=len, reverse=True))
    if x := m(rf"{change}(?:({cursor}) (?:cursor|pointer)|(?:cursor|pointer) (?:to |style )?({cursor}))"):
        return act("look", "Changing the cursor", cursor=CURSOR_WORDS[x[1] or x[2]])
    if m(r"(?:hide|remove|turn off) (?:your |the jarvis )(?:cursor|pointer)"):
        return act("look", "Hiding my cursor", cursor="off")
    if m(r"(?:show) (?:your |the jarvis )(?:cursor|pointer)"):
        return act("look", "Showing my cursor", cursor="pixel")
    if m(r"(?:make )?(?:your |the )?(?:cursor|pointer) (?:move )?(?:faster|quicker|snappier)"):
        return act("look", "Faster cursor", speed="snappy")
    if m(r"(?:make )?(?:your |the )?(?:cursor|pointer) (?:move )?slower"):
        return act("look", "Slower cursor", speed="relaxed")
    if m(r"close (?:your|jarvis(?:'s)?|the jarvis) (?:settings|tools|preferences|window)|close (?:the |my )?(?:study hub|tool ?box|tools page|planner|dashboard|desk|today window|clock)"):
        return act("close_mine", "Closing my window")
    if x := m(r"(?:open|show)(?: me)?(?: up)? (?:your|jarvis(?:'s)?|the jarvis) (settings|tools|preferences)|(?:open |show )?(?:my )?(?:jarvis settings|tool ?box|tools(?: page| list)?|themes|appearance settings)|customi[sz]e(?: yourself| jarvis| the app)?|what tools do you have"):
        return act("my_settings", "Opening my settings", page="tools" if "tool" in t else "appearance")
    return None


class Look:
    ui_run = staticmethod(lambda job: job())      # the app runs it on the interface thread

    def do_look(self, palette=None, mode=None, notch=None, size=None, cursor=None, speed=None):
        chosen = {k: v for k, v in dict(palette=palette, mode=mode, notch=notch, size=size, cursor=cursor, speed=speed).items() if v}
        if not chosen:
            return self.do_my_settings()
        # widgets live on the interface thread; theme.change tells them to repaint
        self.ui_run(lambda: theme.change(**chosen))
        what = ", ".join(f"{v.title()} {'theme' if k == 'palette' else k}" for k, v in chosen.items())
        return Result(True, f"Switched to {what}")

    def do_close_mine(self):
        return Result(True, "Closed") if winio.close_mine() else Result(False, "I have no window open")

    def do_my_settings(self, page=None):
        self.ui_call("tools" if page == "tools" else "settings")
        return Result(True, "Here's my " + ("toolbox" if page == "tools" else "settings"))
