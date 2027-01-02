"""Deterministic actions. Each one checks the new state before reporting success."""
import difflib
import itertools
import logging
import os
import re
import subprocess
import time
import urllib.parse

import win32con
import win32gui

from . import config, winio
from .agent import Planner as AgentPlanner
from .bridge import elements
from .features import Features
from .games import Games
from .pipeline import Halted
from .results import Result
from .router import act
from .screen_actions import ScreenActions

log = logging.getLogger("executor")
TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe"}
# browser shortcuts that mean something else (or something destructive) in a terminal
TERMINAL_KEYS = {"ctrl+c": "ctrl+shift+c", "ctrl+v": "ctrl+shift+v", "ctrl+t": "ctrl+shift+t", "ctrl+w": "ctrl+shift+w",
                 "ctrl+n": "ctrl+shift+n", "ctrl+f": "ctrl+shift+f", "ctrl+a": "ctrl+shift+a", "interrupt": "ctrl+c"}
TABBED = TERMINALS | {"antigravity.exe", "code.exe", "cursor.exe", "notepad++.exe", "explorer.exe"}
CHAT_APPS = {"whatsapp.exe", "discord.exe", "telegram.exe", "slack.exe", "messenger.exe", "ms-teams.exe", "outlook.exe"}


def best_match(spoken, names):
    """Names matching a spoken app name: exact, then whole-word, then close spelling."""
    s = spoken.lower().strip()
    low = {n.lower(): n for n in names}
    if s in low:
        return [low[s]]
    words = [n for k, n in low.items() if re.search(rf"\b{re.escape(s)}\b", k) and "uninstall" not in k]
    if words:
        return sorted(words, key=len)[:4]
    return [low[m] for m in difflib.get_close_matches(s, low, n=3, cutoff=0.8)]


class Executor(ScreenActions, Features, Games, AgentPlanner):
    ui_status = staticmethod(lambda label, detail="": None)
    planning = False

    def __init__(self, halt_event, settings, keyterms=None):
        self.halt_event, self.settings, self.keyterms = halt_event, settings, keyterms
        self._apps = None
        self.last_site = ""
        self.target = None          # window commands apply to when ours has focus
        self.power_pending = False

    @property
    def apps(self):
        if self._apps is None:
            self._apps = winio.start_apps()
        return self._apps

    def halted(self):
        return self.halt_event.is_set()

    def check(self):
        if self.halted():
            raise Halted

    def wait(self, test, seconds):
        value = winio.wait_for(test, seconds, self.halted)
        self.check()
        return value

    def panic(self):
        winio.release_modifiers()
        self.ringing = None
        if self.speaker is not None and self.speaking():
            try:
                self.do_stop_reading()
            except Exception:
                log.warning("couldn't stop the voice", exc_info=True)
        if self.power_pending:
            subprocess.run(["shutdown", "/a"], capture_output=True)
            self.power_pending = False

    def window(self):
        """The window the user is working in."""
        hwnd = winio.foreground()
        if not hwnd or winio.is_own(hwnd) or win32gui.GetClassName(hwnd) in ("Shell_TrayWnd", "Progman", "WorkerW"):
            if self.target and win32gui.IsWindow(self.target):
                winio.focus(self.target)
                return self.target
            return None
        self.target = hwnd
        return hwnd

    def browser(self):
        hwnd = self.window()
        if hwnd and winio.process_name(hwnd) in winio.BROWSERS:
            return hwnd
        return next((w for w in winio.windows() if winio.process_name(w) in winio.BROWSERS), None)

    def run(self, action, args):
        self.check()
        if self.keyterms and args.get("name"):
            self.keyterms.used(args["name"])
        record = self.state_before(action, args)
        result = getattr(self, "do_" + action)(**args)
        record(result)
        if result.ok and action in ("youtube_play", "latest_video", "spotify_play"):
            result.hush = True
        return result

    # opening
    def do_open_url(self, url):
        if not re.match(r"https?://", url):
            url = "https://" + url.lower()
        if not url.startswith(("http://", "https://")):
            return Result(False, "Only web addresses can be opened")
        before = {(w, winio.title(w)) for w in winio.windows()}
        os.startfile(url)

        def shown():
            hwnd = winio.foreground()
            return hwnd and winio.process_name(hwnd) in winio.BROWSERS and (hwnd, winio.title(hwnd)) not in before
        host = urllib.parse.urlsplit(url).hostname or url
        self.last_site = host
        if self.wait(shown, 8):
            self.target = winio.foreground()
            return Result(True, f"Opened {host}")
        return Result(False, f"Asked the browser for {host} but saw no change")

    def do_search_web(self, query, engine=""):
        self.last_query = query
        hwnd = self.window()
        front = winio.process_name(hwnd) if hwnd else ""
        browser = front in winio.BROWSERS
        if not engine and (front == "spotify.exe" or not browser and "spotify" in self.last_site):
            os.startfile("spotify:search:" + urllib.parse.quote(query))
            ok = self.wait(lambda: "spotify" in winio.process_name(winio.foreground()), 5)
            return Result(bool(ok), f"Searching Spotify for {query}" if ok else "Spotify didn't come up")
        # the page in front first: use its own search box, as a person would
        if browser and (not engine or engine in winio.title(hwnd).lower()) and self._search_in_page(hwnd, query):
            return Result(True, f"Searched for {query}")
        if engine and engine != "google" and (tab := self._site_tab(engine)) and self._search_in_page(tab, query):
            return Result(True, f"Searched {engine} for {query}")
        engine = engine or ("youtube" if browser and "youtube" in winio.title(hwnd).lower() else "google")
        base = {"google": "https://www.google.com/search?q=", "youtube": "https://www.youtube.com/results?search_query=",
                "daraz": "https://www.daraz.com.np/catalog/?q="}[engine]
        url = base + urllib.parse.quote_plus(query)
        if browser and engine in winio.title(hwnd).lower() and self._go(hwnd, url):
            return Result(True, f"Searching {engine} for {query}")
        return self.do_open_url(url)

    def do_open(self, name):
        name = " ".join(word for word, _ in itertools.groupby(name.split()))        # "Microsoft Edge Edge"
        key = name.lower().strip()
        if url := self.settings.get("sites", {}).get(key):
            return self.do_open_url(url)
        if re.fullmatch(r"(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?", key):
            return self.do_open_url(key)
        key = self.settings.get("apps", {}).get(key, key)
        key = {"msp": "paint", "ms paint": "paint"}.get(key, key)
        found = best_match(key, self.apps) or best_match(re.sub(r"^(?:ms|microsoft) ", "", key), self.apps)
        if len(found) == 1:
            return self.do_launch(found[0])
        if found:
            return Result(False, "Which app?", [(n, act("launch", f"Opening {n}", name=n)) for n in found])
        return Result(False, f"No app called {name}. Search the web?", [("Search the web", act("search_web", "Searching", query=name))], missed=True)

    def do_launch(self, name):
        before = set(winio.windows())
        os.startfile(f"shell:AppsFolder\\{self.apps[name]}")
        words = [w for w in name.lower().split() if len(w) > 2] or [name.lower()]

        significant = [w for w in words if w not in ("google", "microsoft", "windows", "the")] or words
        compact = name.lower().replace(" ", "")

        def mine(hwnd):
            title, process = winio.title(hwnd).lower(), winio.process_name(hwnd).removesuffix(".exe")
            return (name.lower() in title or process == compact or process in significant
                    or all(re.search(rf"\b{re.escape(w)}\b", title) for w in significant))

        def anywhere():
            front = winio.foreground()
            if front and not winio.is_own(front) and mine(front):
                if front not in before or time.monotonic() > started + 3:        # give a new instance time to appear
                    return front
            # Windows often refuses to bring a newly launched app forward; find it and focus it ourselves.
            found = [h for h in winio.windows() if mine(h)]
            new = [h for h in found if h not in before]
            if new or (found and time.monotonic() > started + 4):
                pick = (new or found)[0]
                winio.focus(pick)
                return pick
            # an app whose window doesn't carry its name: any new titled window, after a while
            if time.monotonic() > started + 4 and front not in before and front and winio.title(front) and not winio.is_own(front):
                return front
        started = time.monotonic()
        if hwnd := self.wait(anywhere, 12):
            self.target = hwnd
            self.last_site = name.lower()
            self.opened = [*[n for n in self.opened if n != name][-3:], name]
            winio.wait_for(lambda: False, 0.4, self.halted)     # let the window accept input
            return Result(True, f"Opened {name}")
        return Result(False, f"Started {name} but no window appeared")

    # typing and keys
    def do_type_text(self, text):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window to type into")
        if winio.focused_is_password():
            return Result(False, "I won't type into a password field")
        if not winio.type_text(text, self.halted):
            raise Halted

        def landed():
            value = winio.focused_text()
            if value is None:
                return "unreadable"
            return "yes" if text.replace("\n", "")[-40:] in value.replace("\r", "").replace("\n", "") else None
        state = self.wait(landed, 1.5)
        earlier = self.draft if self.dictating else ""          # dictated chunks make up one draft
        self.draft = earlier + text if state else ""
        if state == "yes":
            return Result(True, "Typed")
        return Result(True, "Typed (couldn't read it back)") if state == "unreadable" else Result(False, "The text didn't appear")

    def do_press_key(self, keys, confirmed=False):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window for that key")
        if keys == "alt+f4":
            return self.do_close_window()       # asks the app to close, so it can still offer to save
        if keys == "shift+delete":
            return Result(False, "Delete that one yourself")
        process = winio.process_name(hwnd)
        if process in TERMINALS:
            keys = TERMINAL_KEYS.get(keys, keys)
        elif keys == "interrupt":
            keys = "ctrl+c"
        parts = keys.split("+")
        sends = "enter" in parts and "shift" not in parts and winio.process_name(hwnd) in winio.BROWSERS | CHAT_APPS
        sends = sends or ("enter" in parts and self.planning and winio.process_name(hwnd) in TERMINALS)
        if not confirmed and ("delete" in parts or sends):
            risk = "may delete something" if "delete" in parts else "may send or submit"
            return Result(False, f"{keys} {risk}. Choose 1 to press it", [(f"Press {keys}", act("press_key", f"Press {keys}", keys=keys, confirmed=True))])
        winio.key_hint(keys)
        before = winio.snapshot(hwnd)
        winio.press(keys)
        changed = self.wait(lambda: winio.foreground() != hwnd or winio.snapshot(hwnd) != before, 1.0)
        return Result(True, f"Pressed {keys}" if changed else f"Pressed {keys} (no visible change)")

    def do_send(self, confirmed=False):
        """Only reached by the user saying "send" about a draft we typed."""
        hwnd, draft = self.window(), " ".join(self.draft.split())
        value = " ".join((winio.focused_text() or "").split())
        if not hwnd or not draft or not value or winio.focused_is_password():
            return Result(False, "The draft isn't focused any more, so I didn't send")
        if not confirmed and not value.endswith(draft):         # edited since: show what would go
            return Result(False, f"The box says \u201c{value[-80:]}\u201d. Send it?",
                          [("Send", act("send", "Sending", confirmed=True))])
        winio.press("enter")
        self.draft = ""
        gone = self.wait(lambda: value not in " ".join((winio.focused_text() or "").split()), 3)
        return Result(True, "Sent") if gone else Result(False, "I pressed Enter but the text is still there")

    def do_scroll(self, where, size=""):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window to scroll")
        if where in ("up", "down", "top", "bottom"):
            winio.set_cursor_over(hwnd)
            winio.scroll_hint(where)
        before = winio.snapshot(hwnd)
        if where in ("top", "bottom"):
            winio.press("ctrl+home" if where == "top" else "ctrl+end")
        else:
            sign = 1 if where == "up" else -1
            delta = winio.wheel_delta({"small": 180, "large": 800}.get(size, 400))
            winio.wheel(sign * delta)
            if delta < 120 and not winio.wait_for(lambda: winio.snapshot(hwnd) != before, 0.6, self.halted):
                self.check()
                winio.wheel(sign * 120)         # an app that only understands whole notches
        if self.wait(lambda: winio.snapshot(hwnd) != before, 1.2):
            return Result(True, f"Scrolled {where}")
        return Result(True, f"Already at the {'top' if where in ('up', 'top') else 'bottom'}, or nothing scrolls here")

    def do_volume(self, level, app=""):
        apps = {"youtube": winio.BROWSERS, "video": winio.BROWSERS, "spotify": {"spotify.exe"}, "song": {"spotify.exe"} | winio.BROWSERS}
        if app in ("youtube", "video") and (result := self.youtube_volume(level)):
            return result
        got = winio.set_volume(level / 100, apps.get(app, ()))
        label = "Browser volume" if app in ("youtube", "video") else f"{app} volume" if app in apps else "Volume"
        if got is None:
            return Result(False, f"{app} isn't playing anything")
        return Result(abs(got * 100 - level) <= 2, f"{label} {round(got * 100)}%")

    def do_play(self, query):
        """"play X" with no app named: YouTube if that's where we are, otherwise Spotify."""
        front = winio.title(winio.foreground()).lower()
        if "youtube" in front or "youtube" in self.last_site:
            return self.do_plan(f"play the YouTube video {query}")
        return self.do_spotify_play(query)

    def do_media(self, key):
        winio.press(key)
        return Result(True, {"playpause": "Play/pause", "nexttrack": "Next track", "prevtrack": "Previous track",
                             "volumemute": "Mute toggled", "volumeup": "Volume up", "volumedown": "Volume down"}[key])

    def do_screenshot(self):
        winio.screenshot_to_clipboard()
        return Result(True, "Screenshot copied")

    # tabs
    def _tabs(self):
        hwnd = self.browser()
        if not hwnd:
            return None, []
        winio.focus(hwnd)
        return hwnd, winio.tabs(hwnd)

    def _pick_tab(self, action, tabs, n, name, duplicate):
        matches = [i for i, (title, _) in enumerate(tabs) if not name or name.lower() in title.lower()]
        if duplicate:
            names = [t for t, _ in tabs]
            groups = sorted({t for t in names if names.count(t) > 1}, key=names.index)
            if not groups:
                return Result(False, "There are no duplicate tabs")
            if len(groups) > 1:
                return Result(False, "Which duplicate?", [(g[:40], act(action, "Tab", index=[i for i in range(len(names)) if names[i] == g][min((n or 2), names.count(g)) - 1], expect=g)) for g in groups[:4]])
            matches = [i for i, t in enumerate(names) if t == groups[0]]
            n = n or 2
        if not matches:
            return Result(False, f"No tab matching {name}", missed=True)
        if n:
            if n > len(matches):
                return Result(False, f"There are only {len(matches)} of those tabs")
            return matches[n - 1 if n > 0 else -1]
        if len(matches) == 1 or name and action == "switch_tab":       # switching is harmless; the reply names the tab
            return matches[0]
        return Result(False, "Which tab?", [(f"{i + 1}. {tabs[i][0][:40]}", act(action, "Tab", index=i, expect=tabs[i][0])) for i in matches[:5]])

    def _app_tab(self, keys, done):
        """Tab shortcuts for the app in front, when it has tabs of its own and isn't a browser."""
        front = self.window()
        process = winio.process_name(front) if front else ""
        if process not in TABBED:
            return None
        if process == "windowsterminal.exe":
            keys = {"ctrl+w": "ctrl+shift+w"}.get(keys, keys)
        winio.press(keys)
        return Result(True, done)

    def do_close_tab(self, n=None, name="", duplicate=False, index=None, expect=None):
        if index is None and not (n or name or duplicate):
            if result := self._app_tab("ctrl+w", "Closed the tab"):
                return result
        hwnd, tabs = self._tabs()
        if not hwnd or not tabs:
            return Result(False, "I can't see any browser tabs")
        names = [t for t, _ in tabs]
        current = winio.title(hwnd)
        if index is None and not (n or name or duplicate):
            winio.press("ctrl+w")
            gone = self.wait(lambda: not win32gui.IsWindow(hwnd) or winio.title(hwnd) != current or len(winio.tabs(hwnd)) < len(names), 3)
            return Result(True, "Tab closed") if gone else Result(False, "The tab is still there")
        if index is None:
            picked = self._pick_tab("close_tab", tabs, n, name, duplicate)
            if isinstance(picked, Result):
                return picked
            index = picked
        elif index >= len(names) or names[index] != expect:
            return Result(False, "The tabs changed. Ask again")
        active = next((i for i, (_, c) in enumerate(tabs) if _selected(c)), None)
        winio.select_tab(tabs[index][1])
        self.wait(lambda: _selected(tabs[index][1]), 1.5)
        if not _selected(tabs[index][1]):
            return Result(False, "Couldn't select that tab, so I closed nothing")
        self.check()
        winio.press("ctrl+w")
        expected = names[:index] + names[index + 1:]
        if not self.wait(lambda: len(winio.tabs(hwnd)) == len(expected), 3):
            return Result(False, "The tab count didn't change")
        if active is not None and active != index:
            winio.select_tab(winio.tabs(hwnd)[active - (active > index)][1])
        return Result(True, f"Closed {names[index][:40]}")

    def do_switch_tab(self, n=None, name="", index=None, expect=None):
        front = self.window()
        if n and not name and index is None and front and winio.process_name(front) == "windowsterminal.exe":
            return self._app_tab(f"ctrl+alt+{9 if n < 0 else min(n, 9)}", "Switched terminal tab")
        hwnd, tabs = self._tabs()
        if not tabs:
            return Result(False, "I can't see any browser tabs")
        if index is None:
            picked = self._pick_tab("switch_tab", tabs, n, name, False)
            if isinstance(picked, Result):
                return picked
            index = picked
        elif index >= len(tabs) or tabs[index][0] != expect:
            return Result(False, "The tabs changed. Ask again")
        winio.select_tab(tabs[index][1])
        ok = self.wait(lambda: _selected(tabs[index][1]), 2)
        return Result(bool(ok), f"On {tabs[index][0][:40]}" if ok else "Couldn't switch tab")

    # windows
    def _close(self, hwnds, label):
        for hwnd in hwnds:
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        if self.wait(lambda: not any(win32gui.IsWindow(h) and win32gui.IsWindowVisible(h) for h in hwnds), 3):
            return Result(True, f"Closed {label}")
        return self.relay_dialog(next((h for h in hwnds if win32gui.IsWindow(h)), hwnds[0]), label)

    def do_close_window(self, name=""):
        front = winio.foreground()
        if front and winio.is_own(front) and winio.close_mine(front):
            return Result(True, "Closed my window")
        hwnd = self.window()
        return self._close([hwnd], "the window") if hwnd else Result(False, "No window to close")

    def front_is_browser(self):
        return winio.process_name(winio.foreground()) in winio.BROWSERS

    def do_close_app(self, name):
        key = self.settings.get("apps", {}).get(name.lower(), name).lower()
        key = key.replace("google ", "").replace("microsoft ", "")
        open_ = winio.windows()
        k = key.replace(" ", "")
        k = {"edge": "msedge", "word": "winword", "visualstudiocode": "code", "filexplorer": "explorer"}.get(k, k)

        def same(process):
            process = process.removesuffix(".exe")
            return process.rstrip("0123456789") == k or process == k or len(k) >= 5 and k in process
        found = [w for w in open_ if same(winio.process_name(w))]
        if not found:       # store apps share a host process; never match a browser by its tab title
            found = [w for w in open_ if winio.process_name(w) not in winio.BROWSERS
                     and (winio.title(w).lower() == key or winio.title(w).lower().endswith("- " + key))]
        found = found or [w for w in winio.windows_named(name) if winio.process_name(w) not in winio.BROWSERS]
        if not found:
            return self.close_missing(name)
        procs = {winio.process_name(w) for w in found}
        if len(procs) > 1:
            return Result(False, "Which one?", [(winio.title(w)[:40], act("close_hwnd", "Closing", hwnd=w)) for w in found[:4]])
        return self._close(found, name)

    def do_close_hwnd(self, hwnd):
        return self._close([hwnd], "it") if win32gui.IsWindow(hwnd) else Result(False, "It already closed")

    def do_window(self, op, name=""):
        if name and op != "minimize":
            found = winio.windows_named(self.settings.get("apps", {}).get(name, name)) or \
                [w for w in winio.windows() if name in winio.title(w).lower()]
            if not found or not winio.focus(found[0]):
                return Result(False, f"{name} doesn't seem to be open")
            self.target = found[0]
            name = ""
        if name:
            found = [w for w in winio.windows() if name in (winio.title(w) + " " + winio.process_name(w)).lower()]
            if not found:
                return Result(False, f"{name} doesn't seem to be open")
            for w in found:
                win32gui.ShowWindow(w, win32con.SW_MINIMIZE)
            ok = self.wait(lambda: all(win32gui.IsIconic(w) for w in found), 2)
            return Result(bool(ok), f"Minimized {name}" if ok else f"Couldn't minimize {name}")
        if op == "desktop":
            winio.press("win+d")
            return Result(True, "Desktop")
        if op == "others":
            keep = self.window()
            others = [w for w in winio.windows() if w != keep and not win32gui.IsIconic(w)]
            for w in others:
                win32gui.ShowWindow(w, win32con.SW_MINIMIZE)
            ok = self.wait(lambda: all(win32gui.IsIconic(w) for w in others), 2)
            if keep:
                winio.focus(keep)
            return Result(bool(ok), "Minimized the rest" if ok else "Some windows wouldn't minimize")
        if op == "next":
            winio.press("alt+tab")
            return Result(True, "Switched window")
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window for that")
        if op.startswith("snap"):
            before = win32gui.GetWindowRect(hwnd)
            winio.press("win+" + op.split("_")[1])
            moved = self.wait(lambda: win32gui.GetWindowRect(hwnd) != before, 1.5)
            winio.press("esc")   # dismiss Snap Assist
            return Result(bool(moved), "Snapped" if moved else "The window didn't move")
        command, test = {"minimize": (win32con.SW_MINIMIZE, win32gui.IsIconic),
                         "maximize": (win32con.SW_MAXIMIZE, lambda h: win32gui.GetWindowPlacement(h)[1] == win32con.SW_SHOWMAXIMIZED),
                         "restore": (win32con.SW_RESTORE, lambda h: not win32gui.IsIconic(h))}[op]
        win32gui.ShowWindow(hwnd, command)
        ok = self.wait(lambda: test(hwnd), 1.5)
        return Result(bool(ok), op.title() + "d" if ok else f"Couldn't {op}")

    # system
    def do_open_settings(self):
        os.startfile("ms-settings:")
        ok = self.wait(lambda: "settings" in winio.title(winio.foreground()).lower(), 6)
        return Result(bool(ok), "Settings open" if ok else "Settings didn't appear")

    def do_open_search(self):
        winio.press("win+s")
        ok = self.wait(lambda: winio.process_name(winio.foreground()) in ("searchapp.exe", "searchui.exe", "searchhost.exe"), 3)
        return Result(bool(ok), "Search open" if ok else "Search didn't appear")

    def do_lock(self):
        import ctypes
        ok = ctypes.windll.user32.LockWorkStation()
        return Result(bool(ok), "Locked" if ok else "Couldn't lock")

    def _power(self, flag, label):
        done = subprocess.run(["shutdown", flag, "/t", "10"], capture_output=True)
        self.power_pending = done.returncode == 0
        return Result(self.power_pending, f"{label} in 10 s. Panic hotkey or 'stop' aborts" if self.power_pending else f"{label} failed")

    def do_shutdown(self):
        return self._power("/s", "Shutting down")

    def do_restart(self):
        return self._power("/r", "Restarting")

    def do_remember_word(self, word):
        if not self.keyterms:
            return Result(False, "Keyterms aren't available")
        ok = self.keyterms.add(word)
        return Result(ok, f"I'll listen for {word}" if ok else "The vocabulary is full; remove a word in Settings")


def _selected(control):
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        pattern = control.GetPattern(auto.PatternId.SelectionItemPattern)
        try:
            return bool(pattern and pattern.IsSelected)
        except Exception:
            return False
