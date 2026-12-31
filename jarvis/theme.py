"""One place for every colour and look choice. Windows read theme.current() when they paint, so changes apply at once.

A palette is five shades (after PetalPilot's "gardens"); light or dark mode and the glass finish are applied on top."""
import datetime as dt
import winreg
from dataclasses import dataclass

from PySide6.QtGui import QColor

from . import config

#            name          shadow     ink        leaf       tip        mist       glint      festive particles
PALETTES = {
    "jarvis":    ("Jarvis",    "#062B17", "#15803D", "#4ADE80", "#BBF7D0", "#E7F9EE", "#67E8F9", ""),
    "tide":      ("Tide",      "#071E52", "#195AC0", "#488EFA", "#86E7FF", "#E1F2FF", "#BBABFF", ""),
    "iris":      ("Iris",      "#2B205F", "#6140AB", "#9875EB", "#F5C0FF", "#F0EAFE", "#96C9FF", ""),
    "rose":      ("Rose",      "#641737", "#AB325A", "#EB6888", "#FFC995", "#FFE8EE", "#F0A5FF", "petals"),
    "amber":     ("Amber",     "#622D11", "#98440A", "#ED8030", "#FFE575", "#FFF0D7", "#FF9089", ""),
    "fern":      ("Fern",      "#063835", "#066958", "#19A889", "#BFF592", "#E1F5E9", "#72E6F6", ""),
    "christmas": ("Christmas", "#3F0A0F", "#9F1D2B", "#E5484D", "#86EFAC", "#FDECEC", "#F5D76E", "snow"),
    "halloween": ("Halloween", "#1F0B33", "#9A3412", "#F97316", "#C084FC", "#FFF1E3", "#A3E635", "bats"),
    "tihar":     ("Tihar",     "#4A0D1F", "#B45309", "#F59E0B", "#FDE68A", "#FFF4D6", "#EC4899", "sparks"),
    "pixel":     ("Pixel",     "#3B1F2B", "#B8373B", "#E5484D", "#F5B942", "#FFF4E6", "#4ADE80", ""),
}

CHOICES = {
    "palette": list(PALETTES) + ["season"],
    "mode": ["dark", "light", "system"],
    "finish": ["liquid", "tinted", "frosted"],
    "notch": ["classic", "pill", "bar", "dot", "pixel"],
    "size": ["compact", "regular", "wide"],
    "cursor": ["pixel", "arrow", "comet", "ring", "candy", "off"],
    "speed": ["relaxed", "normal", "snappy"],
}
DEFAULTS = {"palette": "jarvis", "mode": "dark", "finish": "liquid", "notch": "classic", "size": "regular",
            "cursor": "pixel", "speed": "normal", "trail": True, "keep_cursor": True, "motion": True}

listeners = []          # called after the look changes
_look = None


def look():
    """The saved choices, with anything missing or unknown replaced by the default."""
    global _look
    if _look is None:
        saved = config.load("settings").get("look") or {}
        _look = {k: saved.get(k, v) if (saved.get(k, v) in CHOICES[k] if k in CHOICES else isinstance(saved.get(k, v), bool)) else v
                 for k, v in DEFAULTS.items()}
    return _look


def change(**values):
    """Apply and save look choices."""
    global _look
    merged = dict(look())
    merged.update({k: v for k, v in values.items() if k in DEFAULTS and (v in CHOICES[k] if k in CHOICES else isinstance(v, bool))})
    settings = config.load("settings")
    settings["look"] = merged
    config.save("settings", settings)
    _look = merged
    for listener in list(listeners):
        listener()


def season(today=None):
    today = today or dt.date.today()
    if today.month == 12:
        return "christmas"
    if today.month == 10 and today.day >= 25:
        return "halloween"
    if today.month in (10, 11):
        return "tihar"                  # Dashain and Tihar fall in these weeks
    return {1: "tide", 2: "rose", 3: "fern", 4: "iris", 5: "amber"}.get(today.month, "jarvis")


def system_is_dark():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return True


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def alpha(colour, a):
    c = QColor(colour)
    c.setAlpha(int(a))
    return c


@dataclass
class Theme:
    key: str
    name: str
    dark: bool
    particles: str
    shadow: QColor
    ink: QColor
    leaf: QColor
    tip: QColor
    mist: QColor
    glint: QColor
    base: QColor            # window background
    surface: QColor         # solid cards: panel, spotlight
    card: QColor            # translucent cards on the settings background
    edge: QColor
    field: QColor
    text: QColor
    muted: QColor
    accent: QColor          # text and strokes on the background
    on_accent: QColor       # text on a filled accent


def build(key=None, dark=None, finish=None):
    chosen = look()
    key = key or chosen["palette"]
    key = season() if key == "season" else key if key in PALETTES else "jarvis"
    if dark is None:
        dark = system_is_dark() if chosen["mode"] == "system" else chosen["mode"] == "dark"
    finish = finish or chosen["finish"]
    name, shadow, ink, leaf, tip, mist, glint, particles = PALETTES[key]
    leaf_c = QColor(leaf)
    if dark:
        base = mix("#0E1016", shadow, 0.28)
        surface = mix("#12131B", shadow, 0.20)
        text, muted = QColor("#EEF0F6"), QColor("#9A9DB0")
        card = alpha(mix("#FFFFFF", leaf, 0.25 if finish == "tinted" else 0.05), {"liquid": 16, "tinted": 34, "frosted": 44}[finish])
        edge, field = alpha("#FFFFFF", 38), alpha("#FFFFFF", 18)
        accent = leaf_c if key in ("jarvis", "christmas", "halloween") else mix(leaf, tip, 0.45)
    else:
        base = mix("#FFFFFF", mist, 0.55)
        surface = mix("#FFFFFF", mist, 0.35)
        text, muted = QColor("#1B1E28"), QColor("#666A7C")
        card = alpha(mix("#FFFFFF", mist, 1 if finish == "tinted" else 0.2), {"liquid": 140, "tinted": 190, "frosted": 225}[finish])
        edge, field = alpha("#FFFFFF", 215), alpha("#1B1E28", 16)
        accent = QColor(ink)
    bright = accent.lightness() > 140
    return Theme(key, name, dark, particles, QColor(shadow), QColor(ink), leaf_c, QColor(tip), QColor(mist), QColor(glint),
                 base, surface, card, edge, field, text, muted, accent, QColor("#0C0D12") if bright else QColor("#FFFFFF"))


_cache = {}


def current():
    chosen = look()
    key = (chosen["palette"], chosen["mode"], chosen["finish"], dt.date.today())
    if key not in _cache:
        _cache.clear()
        _cache[key] = build()
    return _cache[key]


def rgba(colour):
    c = QColor(colour)
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"
