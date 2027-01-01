"""Every action the planner may choose, with its arguments. Each maps to Executor.do_<name>.

Argument specs: "str", "int", "bool", a list of allowed values, and a trailing "?" (or None in the list) marks it optional.
"""
import re

WINDOW_OPS = ["minimize", "maximize", "restore", "snap_left", "snap_right", "desktop", "others", "next"]
MEDIA_KEYS = ["playpause", "nexttrack", "prevtrack", "volumeup", "volumedown"]
SHAPES = ["circle", "square", "rectangle", "triangle", "star", "heart", "line", "arrow", "smiley", "house", "tree", "sun", "flower", "tomato"]
ITEM_KINDS = ["video", "reel", "short", "post", "result", "link", "image", "button", "song", "email", "chat", "item", "file", "product"]

CATALOG = {
    # screen and keyboard
    "click": ("click something visible by its name", {"target": "str", "button": ["left", "right", None], "count": "int?"}),
    "react": ("react to the newest Instagram message with an emoji", {"emoji": "str?"}),
    "like": ("like the post or video that is open", {}),
    "read_chat": ("say what someone sent in a chat; no name means the open chat", {"name": "str?"}),
    "click_here": ("click, right click or double click where the pointer is", {"button": ["left", "right", None], "count": "int?"}),
    "hover": ("hover over something", {"target": "str"}),
    "open_item": ("click the Nth thing of a kind in the current window (n=-1 is last)", {"kind": ITEM_KINDS, "n": "int"}),
    "type_text": ("type these exact words", {"text": "str"}),
    "press_key": ("press a shortcut such as ctrl+l, enter, f5", {"keys": "str"}),
    "scroll": ("scroll the page", {"where": ["up", "down", "top", "bottom"], "size": ["small", "large", None]}),
    "open_row": ("open the Nth chat in Instagram or the chat app; no n asks which", {"n": "int?"}),
    "messages": ("show Instagram direct messages", {}),
    "bookmark": ("bookmark the current browser page", {}),
    "save_playlist": ("save the YouTube video to watch later or a playlist", {"name": "str?"}),
    "grid": ("lay a numbered grid over the whole screen, for things with no name", {}),
    "contrast": ("compare the colour under the pointer with the last one read", {}),
    "regex": ("build a regular expression and test it", {"what": "str", "test": "str?"}),
    "command_for": ("write the PowerShell command for a task, shown and not run", {"task": "str"}),
    "watch_log": ("watch a log file and surface new errors", {"name": "str"}),
    "thermal": ("CPU temperature and load", {}),
    "save_layout": ("save where the windows are, by name", {"name": "str"}),
    "restore_layout": ("put windows back in a saved layout", {"name": "str"}),
    "organize_plan": ("propose tidying a folder; moves nothing until confirmed", {"where": ["downloads", "desktop", "documents", "pictures"], "by": ["type", "date", None]}),
    "translate": ("translate the selected text, or the given text", {"language": "str", "text": "str?"}),
    "video_find": ("jump to where a phrase is said in the open YouTube video", {"phrase": "str"}),
    "extract": ("save a table or data from the page to a CSV file", {"what": "str?"}),
    "notifications": ("summarize recent Windows notifications", {}),
    "drag": ("drag one thing on screen onto another", {"source": "str", "target": "str"}),
    "show_numbers": ("number everything clickable so the user can pick", {"rows": "bool?"}),
    # apps, web, windows
    "open": ("open an app or a known website by name", {"name": "str"}),
    "open_url": ("open a web address the user named", {"url": "str"}),
    "search_web": ("search the web", {"query": "str", "engine": ["google", "youtube", "daraz", None]}),
    "latest_video": ("open a YouTube channel's newest video", {"channel": "str?"}),
    "switch_tab": ("switch browser tab by title words or position", {"name": "str?", "n": "int?"}),
    "close_tab": ("close a browser tab (no args = current)", {"name": "str?", "n": "int?"}),
    "window": ("manage windows", {"op": WINDOW_OPS, "name": "str?"}),
    "close_window": ("close the current window", {}),
    "close_app": ("close an app by name", {"name": "str"}),
    "save_file": ("save the current document, optionally with a name and folder", {"name": "str?", "where": "str?"}),
    "draw": ("draw anything in MS Paint, e.g. cat or DNA double helix", {"what": "str"}),
    "draw_text": ("type words onto the MS Paint canvas", {"text": "str"}),
    "clear_canvas": ("erase the MS Paint drawing", {}),
    "terminal": ("run a PowerShell command and show its output", {"command": "str"}),
    # sound, display, system
    "media": ("play/pause, next, previous, volume step", {"key": MEDIA_KEYS}),
    "volume": ("set volume percent", {"level": "int", "app": ["system", "youtube", "spotify", None]}),
    "brightness": ("set screen brightness percent, or step by +/-", {"level": "int?", "step": "int?"}),
    "spotify_play": ("play a song, artist or playlist on Spotify", {"query": "str"}),
    "now_playing": ("say what Spotify is playing", {}),
    "open_settings": ("open Windows Settings", {}),
    "settings_page": ("open a Settings page", {"page": ["bluetooth", "wifi", "display", "sound", "battery", "notification", "night light", "update", "storage", "apps"]}),
    "screenshot": ("copy a screenshot to the clipboard", {}),
    "clock": ("tell time and date", {}),
    "battery": ("tell battery level", {}),
    "diagnose": ("find why the laptop is slow", {}),
    "lock": ("lock the PC", {}),
    "sleep": ("put the PC to sleep", {}),
    "shutdown": ("shut down the PC", {}),
    "restart": ("restart the PC", {}),
    "empty_bin": ("empty the recycle bin", {}),
    # screen reading, files, forms
    "explain_screen": ("explain what is on screen or answer a question about it", {"question": "str?"}),
    "copy_text": ("copy all text on screen with OCR", {}),
    "research": ("summarize this page or compare open tabs", {"scope": ["page", "tabs"], "question": "str?"}),
    "fill_form": ("fill the visible form from the saved profile", {}),
    "browse": ("list a folder", {"where": ["downloads", "documents", "desktop", "pictures", "music", "videos"]}),
    "find_file": ("search files by name", {"query": "str", "where": "str?"}),
    # everyday
    "remind": ("set a reminder, timer or alarm; text includes the time, like 'call mom in 5 minutes'", {"text": "str", "kind": ["reminder", "timer", "alarm"]}),
    "reminders": ("list reminders, or cancel: reminder|timer|alarm|all", {"cancel": "str?"}),
    "note": ("save a note or to-do", {"text": "str", "kind": ["note", "todo"]}),
    "notes": ("show notes or to-dos", {"kind": ["note", "todo"]}),
    "note_done": ("mark a to-do done by number or words", {"which": "str"}),
    "khata_add": ("record money: spent, lent (they owe me), borrowed (I owe), got (they paid me), paid", {"kind": ["spent", "lent", "borrowed", "got", "paid"], "amount": "str", "who": "str?", "what": "str?"}),
    "khata_show": ("show the money ledger", {"who": "str?"}),
    "khata_budget": ("set monthly budget", {"amount": "str"}),
    "price_check": ("compare prices on Daraz and Hamrobazaar", {"query": "str", "site": ["daraz", "hamrobazaar", None]}),
    "mail_triage": ("summarize unread email", {}),
    "mail_search": ("search Gmail", {"query": "str"}),
    "mail_code": ("find a one-time code in email", {"sender": "str?"}),
    "mail_draft": ("save a reply draft to someone's email", {"to": "str", "gist": "str"}),
    "unread_chats": ("summarize unread chats on screen", {}),
    "currency": ("convert money", {"amount": "int", "source": "str", "target": "str"}),
    # study
    "pomodoro": ("control the pomodoro focus timer", {"command": ["start", "pause", "resume", "stop", "skip", "status", "show", "hide"], "focus": "int?", "rest": "int?", "subject": "str?"}),
    "study_plan": ("make a day-by-day study plan up to the exam and add it to the to-do list", {"subject": "str", "topics": "str?"}),
    "read_later": ("save the current web page to the reading list", {}),
    "prompt_ai": ("type a prompt into an AI tool's box as a draft", {"app": ["antigravity", "chatgpt", "gemini", "claude", "perplexity", "copilot"], "text": "str"}),
    "save_screenshot": ("save a screenshot as a file", {}),
    "new_folder": ("create a folder", {"name": "str", "where": ["documents", "desktop", "downloads", "pictures", None]}),
    "reading_list": ("show saved pages", {}),
    "clipboard_history": ("show recently copied text", {}),
    "clip_pick": ("put clipboard history item n back, or paste it", {"n": "int", "paste": "bool?"}),
    "side_by_side": ("arrange two open windows left and right", {"left": "str", "right": "str"}),
    "study_hub": ("open the study hub window", {}),
    "answer_question": ("answer a question (knowledge, study, news, anything current); searches the web itself", {"question": "str"}),
    "define": ("dictionary definition of a word", {"word": "str"}),
    "calculate": ("arithmetic or unit conversion, like 15% of 2400 or 5 km to miles", {"expression": "str"}),
    "screen_note": ("save the slide or page on screen as study notes", {}),
    "add_exam": ("remember an exam date", {"subject": "str", "when": "str"}),
    "exams": ("show exam countdowns", {"subject": "str?"}),
    "study_stats": ("how much the user studied", {}),
    "teach": ("teach a topic", {"topic": "str?"}),
    "study_notes": ("write study notes", {"topic": "str?"}),
    "quiz": ("quiz the user", {"topic": "str?"}),
    "make_cards": ("make flashcards", {"topic": "str?"}),
    "review": ("review flashcards", {}),
    "read_aloud": ("read the selected text or the last answer aloud", {"what": ["selection", "last", "page", None]}),
    "transform_clipboard": ("translate or rewrite clipboard text", {"how": "str"}),
    "help": ("show what JARVIS can do", {}),
    "history": ("show recent actions", {}),
    "undo": ("undo the last reversible action", {}),
    "dictation": ("start or stop dictation", {"on": "bool"}),
}

from .features.look import CATALOG as _LOOK        # noqa: E402  (feature modules bring their own entries)

CATALOG.update(_LOOK)
from .features.tools import CATALOG as _TOOLS       # noqa: E402

CATALOG.update(_TOOLS)
from .games import CATALOG as _GAMES               # noqa: E402

CATALOG.update(_GAMES)
from .features.clock import CATALOG as _CLOCK       # noqa: E402

CATALOG.update(_CLOCK)
from .features.handy import CATALOG as _HANDY       # noqa: E402

CATALOG.update(_HANDY)

# These always wait for the user's yes, whoever asked for them.
CONFIRM = {"shutdown": "Shut down the PC", "restart": "Restart the PC", "sleep": "Put the PC to sleep",
           "empty_bin": "Permanently empty the recycle bin"}


def describe():
    """Compact catalog for the planner prompt."""
    lines = []
    for name, (what, args) in CATALOG.items():
        parts = []
        for key, spec in args.items():
            if isinstance(spec, list):
                optional = None in spec
                parts.append(f"{key}{'?' if optional else ''}={'|'.join(str(v) for v in spec if v)}")
            else:
                parts.append(f"{key}:{spec}")
        lines.append(f"{name}({', '.join(parts)}) - {what}")
    return "\n".join(lines)


def clean_args(name, raw):
    """Validated arguments for an action, or ValueError. Unknown keys are dropped."""
    if name not in CATALOG:
        raise ValueError(f"unknown action {name!r}")
    if not isinstance(raw, dict):
        raise ValueError("args must be an object")
    out = {}
    for key, spec in CATALOG[name][1].items():
        value = raw.get(key)
        optional = None in spec if isinstance(spec, list) else spec.endswith("?")
        if value is None or value == "":
            if not optional:
                raise ValueError(f"{name} needs {key}")
            continue
        if isinstance(spec, list):
            if str(value).lower() not in spec:
                raise ValueError(f"{name}: {key} can't be {value!r}")
            value = str(value).lower()
        elif spec.startswith("int"):
            value = int(float(str(value).replace("%", "").replace(",", "")))
        elif spec.startswith("bool"):
            value = value if isinstance(value, bool) else str(value).lower() in ("true", "yes", "on", "1")
        else:
            if not isinstance(value, (str, int, float)) or len(str(value)) > 1500:
                raise ValueError(f"{name}: bad {key}")
            value = str(value).strip()
        out[key] = value
    if name == "press_key":
        keys = out["keys"].lower().replace(" ", "")
        if not re.fullmatch(r"interrupt|(?:(?:ctrl|alt|shift)\+)*(?:[a-z0-9=\-`.,/]|f\d{1,2}|enter|esc|tab|space|backspace|delete|up|down|left|right|home|end|pageup|pagedown)", keys):
            raise ValueError(f"rejected key {keys!r}")
        out["keys"] = keys
    if name == "volume":
        out["level"] = max(0, min(100, out["level"]))
        if out.get("app") == "system":
            out.pop("app")
    if name == "type_text":
        out["text"] = " ".join(out["text"].splitlines())     # a newline can run a command or send
    return out
