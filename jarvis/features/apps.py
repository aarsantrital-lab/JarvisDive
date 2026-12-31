"""Items by position, switching to apps, saving, the terminal, and YouTube."""
import datetime as dt
import html
import itertools
import logging
import os
import re
import shutil
import subprocess
import time
import urllib.parse
from pathlib import Path

import requests
import win32con
import win32gui
import win32process

from .. import winio
from ..bridge import elements
from ..results import Result
from ..router import act
from .desktop import folder
from .pick import list_rows, page_elements

log = logging.getLogger("apps")
DIALOG_BUTTON = re.compile(r"(?i)(?:save|don'?t save|discard|close(?: all| tabs| window)|leave|stay|yes|no|cancel|ok|quit|exit|keep|replace)")

# links that are "a thing of this kind", by their address
LINKS = {"video": r"/watch\?v=|/shorts/|/video/", "short": r"/shorts/", "reel": r"/reels?/[\w-]+", "post": r"/p/[\w-]+|/posts/|/comments/",
         "product": r"/products?/|/detail/|/dp/|-i\d+\.html", "song": r"/track/"}
SKIP_HOSTS = ("google.", "gstatic.", "youtube.com/channel", "accounts.")
AGENT = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en", "Cookie": "CONSENT=YES+1"}

# commands that only look: these run at once. Anything else waits for a yes.
READ_ONLY = re.compile(
    r"(?i)git status(?: (?:-s|-sb|--short|--branch))*|git log(?: (?:--oneline|--stat|--graph|--all|-n \d+|-\d+))*|"
    r"git diff(?: (?:--stat|--cached|--staged|--name-only))*|git branch(?: (?:-a|-r|-v|-vv|--all|--list))*|git remote(?: -v)?|"
    r"git show(?: (?:--stat|HEAD))*|(?:ipconfig(?: /all)?|whoami|hostname|systeminfo|tasklist)|ping(?: -n \d)? [\w.]+(?:-[\w.]+)*|"
    r"(?:dir|ls|pwd|tree)(?: [\w .\\/:]*)?|(?:python|py|node|npm|pip|git) (?:--version|-V)|pip (?:list|show [\w-]+)|winget list|"
    r"echo [\w .,!?-]*|get-(?:process|service|date|childitem|location)(?: [\w .*\\/:-]*)?")


def is_read_only(command):
    command = command.strip()
    return "\n" not in command and "\r" not in command and bool(READ_ONLY.fullmatch(command))


def spoken_command(command):
    """Fix how dictation writes shell syntax: 'git log dash dash one line' -> 'git log --oneline'."""
    c = command.strip()
    if c.endswith(".") and not c.endswith(" .") and not c.endswith(".."):
        c = c[:-1]                                  # the sentence's full stop, not an argument
    for a, b in ((r"\bdash dash ", "--"), (r"\bdash ", "-"), (r"\bdot dot\b", ".."), (r"(?<=\w) dot (?=\w{1,5}\b)", "."), (r"\bdot\b", "."),
                 (r"\bone ?line\b", "oneline"), (r"--\s+", "--")):
        c = re.sub(a, b, c, flags=re.I)
    head, _, tail = c.partition(" ")
    return f"{head.lower()} {tail}".strip()


class Apps:
    cwd = str(Path.home())

    # things by position
    def _items(self, hwnd, kind):
        browser = winio.process_name(hwnd) in winio.BROWSERS
        els = page_elements(hwnd)[0]
        if kind == "tab":
            return []
        if kind in LINKS and browser:
            found = [e for e in els if e.url and re.search(LINKS[kind], e.url)]
        elif kind == "link":
            found = [e for e in els if e.role == "link" and e.name]
        elif kind == "button":
            found = [e for e in els if e.role == "button" and e.name]
        elif kind == "image":
            found = [e for e in els if e.role == "image"]
        elif kind == "result" and browser:
            found = [e for e in els if e.role == "link" and e.url.startswith("http") and len(e.name) > 20
                     and not any(h in e.url for h in SKIP_HOSTS)]
        elif kind == "file":
            found = [e for e in els if e.role == "listitem" and e.name and e.rect[3] < 200]
        else:                                   # chats, emails, comments, anything in a list
            found = list_rows(els) or [e for e in els if e.role in ("listitem", "dataitem") and e.name]
        out, seen, places = [], set(), []
        # reading order: rows top to bottom (24 px tolerance), then left to right
        for e in sorted(found, key=lambda e: (e.rect[1] // 24, e.rect[0])):
            key = re.sub(r"[&#].*$", "", e.url) or None
            if (key and key in seen) or any(abs(e.center[0] - x) < 40 and abs(e.center[1] - y) < 40 for x, y in places):
                continue                        # the thumbnail and the title of one video are one item
            if e.rect[2] < 16 or e.rect[3] < 12:
                continue
            seen.add(key)
            places.append(e.center)
            out.append(e)
        return out

    def _play_track(self, hwnd, n):
        """Spotify's track rows are named "1 Play Title by Artist"; the sidebar's playlists are not."""
        tracks = sorted((e for e in elements(hwnd) if re.match(r"(?:\d+ )?Play .+ by .+", e.name)), key=lambda e: e.rect[1])
        if not tracks or not -len(tracks) <= n <= len(tracks) or n == 0:
            return None
        track = tracks[n - 1 if n > 0 else n]
        if not winio.uncover(hwnd, track.center):
            return Result(False, "Something is covering Spotify")
        winio.click(*track.center, count=2 if track.rect[2] > 80 else 1)     # a row needs a double click, a button one
        return Result(True, f"Playing {re.sub(r'^(?:\d+ )?Play ', '', track.name)[:60]}")

    def do_open_item(self, kind, n):
        if kind in ("link", "result", "file", "product", "item") and self.results and time.time() - self.listed_at < 90:
            return self.do_open_result(n)           # the list JARVIS just showed
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window to look at")
        query = getattr(self, "last_query", "")
        if kind == "result" and query and winio.title(hwnd).lower().startswith(f"{query.lower()} - wikipedia"):
            return Result(True, "That search went straight to the article")
        if kind == "song" and winio.process_name(hwnd) == "spotify.exe" and (played := self._play_track(hwnd, n)):
            return played
        items = self._items(hwnd, kind)
        if not items:                               # a page that just appeared may not be readable yet
            winio.wait_for(lambda: False, 1.0, self.halted)
            self.check()
            items = self._items(hwnd, kind)
        if not items and kind in ("product", "result") and winio.process_name(hwnd) in winio.BROWSERS:
            items = [e for e in page_elements(hwnd)[0] if e.role == "link" and len(e.name) > 25]     # listings with unusual addresses
            items.sort(key=lambda e: (e.rect[1] // 24, e.rect[0]))
        if not items and kind == "reel" and "instagram" in winio.title(hwnd).lower():
            return self.do_open_url("https://www.instagram.com/reels/")
        if not items:
            word = {1: "first", 2: "second", 3: "third", -1: "last"}.get(n, f"{n}th")
            return self.do_click(f"the {word} {kind}")        # let the vision model look
        if not -len(items) <= n <= len(items) or n == 0:
            return Result(False, f"I only see {len(items)} {kind}s here")
        item = items[n - 1 if n > 0 else n]
        # a link to a video, reel, post or product only navigates
        return self.click_at(item.name or kind, item.center, confirmed=bool(item.url) and kind in LINKS)

    # apps
    def do_focus(self, name):
        name = " ".join(word for word, _ in itertools.groupby(name.split()))        # "Microsoft Edge Edge"
        if url := self.settings.get("sites", {}).get(name.lower()):       # a site: its open tab if there is one
            hwnd = self.browser()
            if hwnd and winio.focus(hwnd):
                tab = next((c for title, c in winio.tabs(hwnd) if name.lower() in title.lower()), None)
                if tab:
                    winio.select_tab(tab)
                    return Result(True, f"On the {name} tab")
            return self.do_open_url(url)
        found = winio.windows_named(self.settings.get("apps", {}).get(name.lower(), name)) or winio.windows_named(name)
        if not found:
            return self.do_open(name)
        ok = winio.focus(found[0])
        if ok:
            self.target = found[0]
        return Result(ok, f"On {winio.title(found[0])[:50]}" if ok else f"Windows wouldn't bring {name} forward")

    def do_open_folder(self, where):
        path = folder(where)
        os.startfile(path)
        def shown():
            front = winio.foreground()
            return winio.process_name(front) == "explorer.exe" and path.name.lower() in winio.title(front).lower()
        ok = self.wait(shown, 4)
        return Result(True, f"Opened {path.name}" if ok else f"Asked Explorer for {path.name}")

    def do_find_on_page(self, text):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "No window to search")
        winio.press("ctrl+f")
        winio.wait_for(lambda: False, 0.3, self.halted)
        if not winio.type_text(text, self.halted):
            self.check()
        return Result(True, f"Searching the page for {text}"[:80])

    def do_youtube_play(self, query):
        try:
            page = requests.get("https://www.youtube.com/results", params={"search_query": query}, headers=AGENT, timeout=10).text
            found = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', page)
        except requests.RequestException:
            found = None
        self.check()
        if not found:
            return self.do_search_web(query, "youtube")
        opened = self.do_open_url(f"https://www.youtube.com/watch?v={found[1]}")
        name = found[2].replace("\\u0026", "&").replace('\\"', '"')
        return Result(opened.ok, f"Playing {name[:70]}" if opened.ok else opened.message)

    # saving
    def do_save_file(self, name="", where=""):
        hwnd = self.window()
        if not hwnd:
            return Result(False, "Nothing to save")
        process = winio.process_name(hwnd)
        if process in winio.BROWSERS or not (name or where):
            winio.press("ctrl+s")
        else:       # a new name means Save As: plain save would write the changes into the old file first
            winio.press("f12" if process in ("winword.exe", "excel.exe", "powerpnt.exe", "mspaint.exe") else "ctrl+shift+s")

        def dialog():
            front = winio.foreground()
            return front if front != hwnd and win32gui.GetClassName(front) == "#32770" else None
        box = self.wait(dialog, 2.5)
        if not box:
            if (name or where) and "untitled" in winio.title(hwnd).lower():
                winio.press("ctrl+s")               # a new document in an app without a Save As shortcut
                box = self.wait(dialog, 2.5)
            if not box:
                if name or where:
                    return Result(False, "This app didn't open a Save As window, so I changed nothing")
                done = self.wait(lambda: not winio.title(hwnd).startswith("*"), 2)
                return Result(bool(done), "Saved" if done else "The file still looks unsaved")
        if not name:
            then = lambda said: act("save_dialog", "Saving", box=box, name=said, where=where)
            return Result(False, "What should I call it?", question=True, then=then)
        return self.do_save_dialog(box, name, where)

    def do_save_dialog(self, box, name, where=""):
        if not win32gui.IsWindow(box) or not winio.focus(box):
            return Result(False, "The save window closed")
        name = re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")[:120]
        if not name:
            return Result(False, "That isn't a usable file name")
        path = str(folder(where) / name) if where else name
        winio.press("alt+n")                        # the file name box
        winio.press("ctrl+a")
        if not winio.type_text(path, self.halted):
            self.check()
        winio.press("enter")

        def outcome():
            front = winio.foreground()
            if not win32gui.IsWindow(box) or not win32gui.IsWindowVisible(box):
                return "saved"
            if front != box and win32gui.GetClassName(front) == "#32770":
                return "asks"
        state = self.wait(outcome, 4)
        if state == "asks":                         # never overwrite on our own
            winio.wait_for(lambda: False, 0.4, self.halted)
            for _ in range(2):
                warning = winio.foreground()
                if warning == box:
                    break
                winio.press("alt+n")            # the warning's No button; Escape doesn't close it
                winio.wait_for(lambda: winio.foreground() == box, 1.0, self.halted)
            then = lambda said: act("save_dialog", "Saving", box=box, name=said, where=where)
            return Result(False, f"{name} already exists, so I didn't overwrite it. What name instead?", question=True, then=then)
        return Result(state == "saved", f"Saved as {name}" if state == "saved" else "The save window is still open")

    # an app's own "are you sure?" dialog: read it out and let the user choose
    def _dialog(self, hwnd):
        """(dialog window, question, [button names]) or None."""
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        found = []

        def each(h, _):
            if h != hwnd and win32gui.IsWindowVisible(h) and win32process.GetWindowThreadProcessId(h)[1] == pid:
                found.append(h)
        win32gui.EnumWindows(each, None)
        front = winio.foreground()
        if front in found:
            found.insert(0, found.pop(found.index(front)))
        for window in [*found, hwnd]:
            els = elements(window)
            buttons = [e.name for e in els if e.role in ("button", "splitbutton") and DIALOG_BUTTON.fullmatch(e.name.replace("&", "").strip())]
            if len(buttons) >= 2 and any(b.replace("&", "").strip().lower() in ("cancel", "no") for b in buttons):
                texts = [e.name for e in els if e.role == "text" and len(e.name) > 12]
                return window, (texts[0] if texts else "").replace("\r\n", " ")[:120], list(dict.fromkeys(buttons))[:4]
        return None

    def relay_dialog(self, hwnd, label):
        dialog = self._dialog(hwnd)
        if not dialog:
            return Result(False, f"{label} is still open. Have a look at it")
        window, question, buttons = dialog
        options = [(name.replace("&", ""), act("dialog_button", name.replace("&", ""), window=window, button=name)) for name in buttons]
        return Result(False, question or f"{label} wants an answer before closing", options)

    def do_dialog_button(self, window, button):
        if not win32gui.IsWindow(window) or not winio.focus(window):
            return Result(False, "That dialog is gone")
        target = next((e for e in elements(window) if e.name == button and e.role in ("button", "splitbutton")), None)
        if not target:
            return Result(False, "That button is gone")
        winio.click(*target.center)
        winio.wait_for(lambda: False, 0.8, self.halted)
        front = winio.foreground()
        if front != window and win32gui.GetClassName(front) == "#32770" and button.replace("&", "").lower() in ("save", "yes"):
            then = lambda said: act("save_dialog", "Saving", box=front, name=said)
            return Result(False, "What should I call it?", question=True, then=then)
        return Result(True, f"Chose {button.replace('&', '')}")

    # terminal
    def do_terminal(self, command, confirmed=False):
        command = spoken_command(command)
        if m := re.fullmatch(r"(?i)cd (.+)", command):
            target = Path(os.path.expandvars(m[1].strip().strip('"')))
            target = target if target.is_absolute() else Path(self.cwd) / target
            if m[1].lower().strip() in ("downloads", "documents", "desktop", "pictures", "music", "videos"):
                target = folder(m[1].lower().strip())
            if not target.is_dir():
                return Result(False, f"No folder called {m[1]}")
            self.cwd = str(target.resolve())
            return Result(True, f"Now in {self.cwd}")
        if not confirmed and not is_read_only(command):
            yes = act("terminal", "Running", command=command, confirmed=True)
            return Result(False, f"Run \u201c{command[:80]}\u201d? Choose 1", [(f"Run {command[:30]}", yes)])
        proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command], cwd=self.cwd,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=0x08000000)
        output = None
        for _ in range(300):                        # up to a minute, stoppable
            try:
                output = proc.communicate(timeout=0.2)[0]
                break
            except subprocess.TimeoutExpired:
                if self.halted():
                    break
        if output is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=0x08000000)
            self.check()
            return Result(False, "The command took over a minute, so I stopped it")
        text = output.decode("utf-8", "replace").strip() or "(no output)"
        lines = [f"<span style='color:#888'>{html.escape(self.cwd)}&gt; {html.escape(command)}</span>"]
        lines.append(f"<pre style='font-family:Consolas'>{html.escape(text[-4000:])}</pre>")
        ok = proc.returncode == 0
        return Result(True, f"{'Done' if ok else f'Exit code {proc.returncode}'}: {command[:60]}", panel=("Terminal", lines))

    def do_open_terminal(self, where=""):
        path = str(folder(where)) if where else self.cwd
        wt = shutil.which("wt")
        subprocess.Popen([wt, "-w", "new", "-d", path] if wt else ["cmd", "/c", "start", "powershell"], cwd=path)
        return Result(True, f"Terminal in {Path(path).name}")
