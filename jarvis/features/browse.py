"""Hands-free browsing: search the page you're on, Instagram's inbox, bookmarks, playlists, closing things."""
import difflib
import re
import urllib.parse

import psutil

from .. import config, winio
from ..results import Result
from ..router import act
from .pick import alike, list_rows, page_elements, row_title

INBOX = "https://www.instagram.com/direct/inbox/"
CHAT_SITES = r"chatgpt|whatsapp|gemini|claude|messenger|discord|slack|telegram"
CHAT_PROCESSES = {"whatsapp.exe", "discord.exe", "telegram.exe", "slack.exe", "messenger.exe", "ms-teams.exe"}
# things on a page that "close ..." can mean, as opposed to a program
WIDGET = re.compile(r"(?:(?:i|eye|eyes|info|information|details?|side|chat|comments?|description|emoji|sticker) ?)?"
                    r"(?:button|panel|pop ?up|dialog|box|menu|bar|sidebar|overlay|notification|banner|preview|player|screen)|info|details|comments")


class Browse:
    opened = ()                 # apps JARVIS opened lately, for "close those"

    def _front_browser(self):
        hwnd = self.window()
        return hwnd if hwnd and winio.process_name(hwnd) in winio.BROWSERS else None

    def _site_tab(self, site):
        """Bring up an already open tab of a site. Returns the browser window, or None."""
        hwnd = self.browser()
        if not hwnd or not winio.focus(hwnd):
            return None
        if site not in winio.title(hwnd).lower():
            tab = next((c for title, c in winio.tabs(hwnd) if site in title.lower()), None)
            if not tab:
                return None
            winio.select_tab(tab)
            if not self.wait(lambda: site in winio.title(hwnd).lower(), 2):
                return None
        self.target = hwnd
        return hwnd

    def _go(self, hwnd, url):
        """Load an address in the current tab."""
        winio.press("ctrl+l")
        winio.wait_for(lambda: False, 0.2, self.halted)
        self.check()
        if winio.foreground() != hwnd or not winio.type_text(url, self.halted):
            return False
        winio.press("enter")
        winio.wait_for(lambda: False, 1.5, self.halted)
        self.check()
        return True

    def _search_in_page(self, hwnd, query):
        """Click the page's own search box, type, press Enter. False if the page has none."""
        els = page_elements(hwnd)[0]
        boxes = [e for e in els if e.role in ("edit", "combobox") and not e.password and re.search(r"(?i)\bsearch\b", e.name)]
        if not boxes or winio.foreground() != hwnd:
            return False
        box = min(boxes, key=lambda e: e.rect[1])
        if not winio.uncover(hwnd, box.center):
            return False
        winio.click(*box.center)
        winio.wait_for(lambda: False, 0.3, self.halted)
        self.check()
        if "search" not in (winio.focused_name() or "").lower():
            return False
        winio.press("ctrl+a")
        if not winio.type_text(query, self.halted):
            self.check()
        def place():
            return winio.title(hwnd), winio.address_bar(hwnd)
        before = place()
        winio.press("enter")
        # pixels also change when a suggestion list drops down; only a new address or title means it searched
        if not self.wait(lambda: place() != before, 4):
            return False
        winio.wait_for(lambda: False, 0.8, self.halted)         # let the results draw before the next command
        return True

    # Instagram messages
    def _inbox(self):
        """Get Instagram's message list on screen. Returns the browser window or None."""
        hwnd = self._site_tab("instagram")
        if not hwnd:
            if not self.do_open_url(INBOX).ok:
                return None
            winio.wait_for(lambda: False, 2.0, self.halted)
            return self._front_browser()
        if "/direct" not in (winio.address_bar(hwnd) or "") and not self._go(hwnd, INBOX):
            return None
        return hwnd

    def chat_window(self):
        """The window whose chat list "the first chat" means: the chat app in front, else Instagram."""
        hwnd = self.window()
        if hwnd:
            process, title = winio.process_name(hwnd), winio.title(hwnd).lower()
            if process in CHAT_PROCESSES or process in winio.BROWSERS and re.search(CHAT_SITES, title):
                return hwnd
        return self._inbox()

    def chat_rows(self, hwnd):
        for _ in range(4):                  # the list arrives after the page does
            els = page_elements(hwnd)[0]
            if rows := list_rows(els):
                return rows, els
            winio.wait_for(lambda: False, 0.7, self.halted)
            self.check()
        return [], []

    def do_messages(self):
        hwnd = self.window()
        if hwnd and winio.process_name(hwnd) in CHAT_PROCESSES:
            return Result(True, "You're in your chats")
        return Result(True, "Your messages. Say which chat") if self._inbox() else Result(False, "Instagram didn't open")

    set_hands_free = None           # set by the app, which owns the microphone

    def do_hands_free(self, on):
        if not self.set_hands_free:
            return Result(False, "There's no microphone running")
        self.set_hands_free(on)
        return Result(True, "Hands-free on. Say 'stop listening' to end it" if on else "Okay. Say 'Hey Jarvis' when you need me", hush=not on)

    # saving
    def do_bookmark(self):
        hwnd = self._front_browser()
        if not hwnd:
            return Result(False, "Bookmarks need a browser page in front")
        before = winio.snapshot(hwnd)
        winio.press("ctrl+d")
        shown = self.wait(lambda: winio.snapshot(hwnd) != before, 1.5)
        winio.wait_for(lambda: False, 0.4, self.halted)
        winio.press("esc")                  # closes the little card; the bookmark stays
        return Result(True, "Bookmarked this page") if shown else Result(False, "The browser didn't show the bookmark card")

    def do_save_playlist(self, name=""):
        hwnd = self._front_browser()
        if not hwnd or "youtube" not in winio.title(hwnd).lower():
            return Result(False, "Open the YouTube video first")

        def find(pattern):
            els = page_elements(hwnd)[0]
            return next((e for e in els if e.role in ("button", "menuitem", "listitem", "checkbox") and re.match(pattern, e.name, re.I)), None)
        button = find(r"save to playlist$|save$")
        if not button:
            more = find(r"more actions")
            if more:
                winio.click(*more.center)
                winio.wait_for(lambda: False, 0.8, self.halted)
                self.check()
                button = find(r"save")
        if not button:
            return Result(False, "I can't find YouTube's Save button. Scroll up to the video and try again")
        winio.click(*button.center)
        winio.wait_for(lambda: False, 1.2, self.halted)
        self.check()
        if name:
            row = find(re.escape(name))
            if row:
                winio.click(*row.center)
                return Result(True, f"Saved to {name}")
        then = lambda said: act("click", f"Saving to {said}", target=said, button="left", count=1)
        return Result(False, "Which playlist?", question=True, then=then)

    def do_new_window(self, name):
        url = self.settings.get("sites", {}).get(name.lower())
        hwnd = self._front_browser() or self.browser()
        if not url or not hwnd or not winio.focus(hwnd):
            return self.do_open(name)
        winio.press("ctrl+n")
        if not self.wait(lambda: winio.foreground() != hwnd, 3):
            return Result(False, "The new window didn't open")
        self.target = winio.foreground()
        winio.wait_for(lambda: False, 0.5, self.halted)
        return Result(True, f"Opened {name} in a new window") if self._go(self.target, url) else Result(False, "The new window lost focus")

    def do_read_chat(self, name=""):
        """"what did Priya send me": open that chat, then read what's on screen."""
        if name:
            hwnd = self.chat_window()
            rows, els = self.chat_rows(hwnd) if hwnd else ([], [])
            found = alike(name, [(row_title(r, els), r) for r in rows], limit=1)
            if not found:
                return Result(False, f"I can't see {name} in your chats")
            opened = self.click_at(found[0][1][0], found[0][1][1].center)
            if not opened.ok:
                return opened
            winio.wait_for(lambda: False, 1.5, self.halted)
            self.check()
        return self.do_explain_screen("What did the other person send in this chat most recently? Quote or describe their latest messages.")

    def do_react(self, emoji="\u2764"):
        """React to the newest message in an Instagram chat."""
        hwnd = self._front_browser()
        if not hwnd or "instagram" not in winio.title(hwnd).lower():
            return Result(False, "Open the Instagram chat first")

        def lowest(test):
            found = [e for e in page_elements(hwnd)[0] if test(e.name)]
            return max(found, key=lambda e: e.rect[1], default=None)
        button = lowest(lambda n: n.lower().startswith("react to message"))
        if not button:
            return Result(False, "Point at the message so its react button shows, then say it again")
        winio.click(*button.center)
        winio.wait_for(lambda: False, 1.0, self.halted)
        self.check()
        choice = lowest(lambda n: n.replace("\ufe0f", "") == emoji)
        if not choice:
            return Result(False, "The emoji choices didn't show")
        winio.click(*choice.center)
        return Result(True, f"Reacted {emoji}")

    def do_like(self, undo=False):
        """The Like button of the post or video itself: the biggest one, not a comment's."""
        hwnd = self._front_browser()
        if not hwnd:
            return Result(False, "Nothing here to like")
        found = [e for e in page_elements(hwnd)[0] if e.role in ("button", "checkbox") and re.match(r"(?i)((un)?like|like this video.*)$" if undo else r"(?i)(like|like this video.*)$", e.name)]
        if not found:
            return Result(False, "I can't find a Like button")
        if undo:
            found = [e for e in found if e.name.lower() == "unlike"] or found      # YouTube's button keeps one name and toggles
        return self.click_at("Unlike" if undo else "Like", max(found, key=lambda e: e.rect[2] * e.rect[3]).center)

    def do_youtube_key(self, keys, label):
        """A player shortcut. Only with YouTube in front: anywhere else the letter would be typed."""
        hwnd = self.window()
        if not hwnd or winio.process_name(hwnd) not in winio.BROWSERS or "youtube" not in winio.title(hwnd).lower() \
                or (winio.focused_name() or "").lower().startswith(("edit", "combobox")):
            return Result(False, "Open a YouTube video first")
        winio.press(keys)
        return Result(True, label)

    def do_copy_url(self):
        import win32clipboard
        hwnd = self._front_browser()
        address = winio.address_bar(hwnd) if hwnd else ""
        if not address:
            return Result(False, "I couldn't read the address")
        address = address if "://" in address else "https://" + address
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(address, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        return Result(True, "Link copied")

    def do_site_home(self):
        hwnd = self._front_browser()
        if not hwnd or not self._go_home(hwnd, "home"):
            return Result(False, "No website to go home on")
        return Result(True, "Went to the home page")

    def do_say_again(self):
        import json
        try:
            lines = (config.DATA / "history.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in reversed(lines):
            entry = json.loads(line)
            if entry.get("message") and entry.get("action") != "say_again":
                return Result(True, entry["message"])
        return Result(True, "I haven't said anything yet")

    def youtube_volume(self, level, step=0):
        """Set the YouTube player's own slider and read it back. None when there is no player to drive."""
        import uiautomation as auto
        windows = [winio.foreground(), *winio.windows()]
        hwnd = next((w for w in windows if winio.process_name(w) in winio.BROWSERS and "youtube" in winio.title(w).lower()), None)
        if not hwnd or not winio.focus(hwnd):
            return None
        page_elements(hwnd)             # the browser only builds the page tree once asked
        with auto.UIAutomationInitializerInThread():
            root = auto.ControlFromHandle(hwnd)
            mute = root.ButtonControl(searchDepth=60, RegexName=r"(?i)(un)?mute \(m\)")
            slider = root.SliderControl(searchDepth=60, Name="Volume")
            if not mute.Exists(1, 0.2) or not slider.Exists(0.5, 0.1):
                return None
            box = mute.BoundingRectangle
            winio.move(box.left + box.width() // 2, box.top + box.height() // 2)      # hovering unfolds the slider
            if not winio.wait_for(lambda: slider.BoundingRectangle.width() > 20, 2, self.halted):
                return Result(False, "YouTube's volume slider didn't open")

            def value():
                return slider.GetPattern(auto.PatternId.RangeValuePattern).Value
            if step:
                level = max(0, min(100, round(value()) + step))
            box = slider.BoundingRectangle
            x = box.left + box.width() * level / 100
            for _ in range(4):
                self.check()
                winio.click(int(min(max(x, box.left + 1), box.right - 1)), box.top + box.height() // 2)
                winio.wait_for(lambda: False, 0.25, self.halted)
                got = value()
                if abs(got - level) <= 2:
                    break
                x += box.width() * (level - got) / 100
        return Result(abs(got - level) <= 3, f"YouTube player {got:.0f}%")

    def _go_home(self, hwnd, target):
        """"click home" or "click Hamrobazaar" when there is no such label: the site's front page."""
        host = urllib.parse.urlsplit("https://" + re.sub(r"^https?://", "", winio.address_bar(hwnd) or "")).hostname or ""
        name = target.lower().replace(" ", "")
        if "." not in host or not (name in ("home", "homepage", "logo") or name in host):
            return False
        return self._go(hwnd, "https://" + host)

    # closing
    def do_close_recent(self, confirmed=False):
        names = list(self.opened)
        if not names:
            return Result(False, "Close which ones? Say their names")
        if not confirmed:
            yes = act("close_recent", "Closing them", confirmed=True)
            return Result(False, f"Close {', '.join(names)}? All their windows", [(f"Close {', '.join(names)}"[:40], yes)])
        self.opened = ()
        results = [self.do_close_app(n) for n in names]
        stuck = next((r for r in results if not r.ok), None)
        return stuck or Result(True, f"Closed {', '.join(names)}")

    def dismiss_widget(self, hwnd, name):
        """"close the i button": a panel or pop-up on the page, not a program."""
        els = page_elements(hwnd)[0]
        if re.match(r"(?:i|eye|eyes|info|information|details?)\b", name):
            toggle = next((e for e in els if re.search(r"(?i)conversation information|details", e.name) and e.role in ("button", "link")), None)
            if toggle:
                winio.click(*toggle.center)
                return Result(True, "Closed the info panel")
        button = next((e for e in els if e.role == "button" and re.match(r"(?i)(close|dismiss)\b", e.name)), None)
        if button:
            winio.click(*button.center)
            return Result(True, f"Clicked {button.name[:30]}")
        winio.press("esc")
        return Result(True, "Pressed Escape to close it")

    def close_missing(self, name):
        """No window matches the name: a tab, something on the page, a close spelling, or say what is open."""
        key = name.lower().strip()
        hwnd = self.window()
        if hwnd and WIDGET.fullmatch(key):
            return self.dismiss_widget(hwnd, key)
        browser = self.browser()
        if browser and any(key in title.lower() for title, _ in winio.tabs(browser)):
            return self.do_close_tab(name=key)
        if hwnd and any(e.name.lower() == f"close {key}" for e in page_elements(hwnd)[0]):
            return self.do_click(f"close {name}")
        open_ = {winio.process_name(w).removesuffix(".exe"): w for w in winio.windows()}
        open_.update({winio.title(w).split(" - ")[-1].lower(): w for w in winio.windows()})
        if close := difflib.get_close_matches(key, list(open_), n=1, cutoff=0.75):
            yes = act("close_hwnd", "Closing", hwnd=open_[close[0]])
            return Result(False, f"I don't see {name}. Close {close[0]}?", [(f"Close {close[0]}"[:40], yes)])
        if any(key.replace(" ", "") in (p.info["name"] or "").lower() for p in psutil.process_iter(["name"])):
            return Result(False, f"{name} has no open window. It's only running in the background")
        options = [(winio.title(w)[:40], act("close_hwnd", "Closing", hwnd=w)) for w in winio.windows()[:4]]
        return Result(False, f"I can't find {name}. Close one of these?" if options else f"{name} doesn't seem to be open", options)


