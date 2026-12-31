"""Phrases for tabs, items by position, apps, keys, saving, drawing, the terminal, questions and study."""
import re

from ..router import ORDINAL, act, ordinal

NTH = r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|\d+(?:st|nd|rd|th))"
ITEMS = {"video": "video", "videos": "video", "reel": "reel", "short": "short", "shorts": "short", "post": "post", "result": "result",
         "search result": "result", "link": "link", "image": "image", "picture": "image", "photo": "image", "button": "button",
         "song": "song", "track": "song", "email": "email", "mail": "email", "item": "item", "article": "result",
         "file": "file", "folder": "file", "product": "product", "listing": "product", "story": "item", "comment": "item", "notification": "item"}
ITEM = "|".join(sorted(ITEMS, key=len, reverse=True))
FOLDERS = r"(downloads|documents|desktop|pictures|music|videos)"
KEY_PHRASES = [
    (r"(?:refresh|reload)(?: (?:the|this))?(?: page| tab)?", "f5", "Refreshing"),
    (r"go forward|forward(?: a page)?|next page", "alt+right", "Forward"),
    (r"zoom in(?: more| a bit)?|make (?:it|the text|the font) bigger|increase (?:the )?(?:font|text) size(?: .*)?", "ctrl+=", "Zoom in"),
    (r"zoom out(?: more| a bit)?|make (?:it|the text|the font) smaller|(?:decrease|reduce) (?:the )?(?:font|text) size(?: .*)?", "ctrl+-", "Zoom out"),
    (r"reset(?: the)? zoom|normal zoom|zoom reset", "ctrl+0", "Zoom reset"),
    (r"copy(?: (?:that|this|it|the selection|selection|the selected text))?", "ctrl+c", "Copying"),
    (r"paste(?: (?:that|this|it|here|the clipboard))?", "ctrl+v", "Pasting"),
    (r"cut(?: (?:that|this|it|the selection))?", "ctrl+x", "Cutting"),
    (r"select (?:all|everything)", "ctrl+a", "Selecting all"),
    (r"redo(?: that| it)?", "ctrl+y", "Redo"),
    (r"(?:open (?:a )?)?new window", "ctrl+n", "New window"),
    (r"(?:open (?:a )?)?(?:new )?(?:incognito|private)(?: window| tab)?|new (?:incognito|private) (?:window|tab)", "ctrl+shift+n", "Private window"),
    (r"(?:press )?escape|close (?:the |this )?(?:pop ?up|dialog|overlay)|dismiss(?: (?:this|that|it))?", "esc", "Escape"),
    (r"(?:press |hit )?enter", "enter", "Enter"),
    (r"new line", "shift+enter", "New line"),
    (r"open (?:the )?task manager|show (?:the )?task manager", "ctrl+shift+esc", "Task Manager"),
    (r"(?:next|switch|change)(?: the)? tab|move to the next tab", "ctrl+tab", "Next tab"),
    (r"split (?:the )?(?:terminal|pane|screen in (?:the )?terminal)|new pane", "alt+shift+=", "Splitting the terminal"),
    (r"(?:interrupt|kill|abort|cancel) (?:the |this |that )?(?:command|process|script)|press control c", "interrupt", "Interrupting"),
    (r"(?:previous|last) tab|go to (?:the )?previous tab", "ctrl+shift+tab", "Previous tab"),
    (r"open (?:the )?(?:browser|edge|chrome) downloads", "ctrl+j", "Downloads"),
]
_KEYS = [(re.compile(p), k, s) for p, k, s in KEY_PHRASES]
KNOWN_SHELL = r"(?:git|pip|python|py|node|npm|npx|ipconfig|ping|whoami|hostname|systeminfo|tasklist|dir|ls|cd|echo|type|cat|where|winget|code|get-\w+)"


def match(body):
    """body: a normalized, tidied clause. Returns a Route or None."""
    body = body.replace("\u2019", "'")
    t = body.lower()

    def m(pattern):
        return re.fullmatch(pattern, t)

    def orig(x, group):
        return body[x.start(group):x.end(group)]

    once = re.sub(r"\b(\w+(?: \w+){1,3}?)(?: \1\b)+", r"\1", t)          # "the first chat first chat"
    once = re.sub(r"\s+(?:as well|too|also)$", "", once)
    where = r"(?: (?:in|on|of|from) (?:my |the )?(?:instagram|insta|list|messages|dms|whatsapp|inbox))?"
    app = r"(?:instagram |insta |whatsapp |message |dm )?"
    opening = r"(?:(?:open|click|tap|select|press|go to|choose)(?: up)?(?: on)? )?"
    if x := re.fullmatch(rf"{opening}(?:the |my )?(?:very )?(?:{NTH}|(top)) {app}(?:chat|conversation|dm|message|person|contact){where}", once):
        return act("open_row", "Opening", n=1 if x[2] else ordinal(x[1]) or int(re.match(r"\d+", x[1])[0]))
    if x := re.fullmatch(rf"{opening}(?:the )?(?:chat|conversation|dm) (?:number )?(\d{{1,2}}|one|two|three|four|five)", once):
        return act("open_row", "Opening", n=int(x[1]) if x[1].isdigit() else ordinal(x[1]))
    if re.fullmatch(rf"(?:open|click|tap|select|choose)(?: on)?(?: (?:a|the|my|some|any))? {app}(?:chats?|conversations?){where}", once):
        return act("open_row", "Which chat?", n=None)
    if re.fullmatch(r"(?:(?:open|go to|show|switch to|click(?: on)?)(?: me)? )?(?:my |the )?(?:instagram |insta )?(?:messages|dms)(?: tab| page)?"
                    r"(?: (?:in|on) (?:instagram|insta))?|(?:open|go to|show)(?: my| the)? (?:instagram|insta) (?:inbox|chats)", once):
        return act("messages", "Opening your messages")
    saved = r"(?:bookmarks?|bookmarkers?|favou?rites?)"
    thing = r"(?:(?:this|that|it|the)(?: (?:page|video|tab|site|website|link))?)"
    if re.fullmatch(rf"(?:bookmark(?:s|ers)?(?: {thing})?|(?:save|add|put)(?: {thing})? (?:to|in|into|on|as)(?: a| my| the)? {saved}(?: or (?:something|smth))?)", once):
        return act("bookmark", "Bookmarking")
    if x := re.fullmatch(rf"(?:save|add|put)(?: {thing})? (?:to|in|into|on)(?: a| my| the)? (watch later|playlist)", once):
        return act("save_playlist", "Saving", name="watch later" if x[1] == "watch later" else "")
    if re.fullmatch(r"(?:close|quit|exit) (?:those|them|these|both|both of them|all of (?:those|them))(?: (?:apps|windows))?", once):
        return act("close_recent", "Closing them")
    if re.fullmatch(r"(?:reopen|restore|bring back) (?:it|that|this)(?: (?:again|with (?:ctrl|control)\b.*))?", once):
        return act("press_key", "Reopen tab", keys="ctrl+shift+t")
    if re.fullmatch(r"(?:hands? ?free(?: mode)?(?: on)?|(?:turn on|enable|start) hands? ?free(?: mode)?|keep listening|stay (?:on|awake)|always listen(?: to me)?)", once):
        return act("hands_free", "Hands-free", on=True)
    if re.fullmatch(r"(?:hands? ?free(?: mode)? off|(?:turn off|disable|stop) hands? ?free(?: mode)?|stop listening|go to sleep|that(?:'s| is) all|goodbye(?: jarvis)?)", once):
        return act("hands_free", "Okay", on=False)
    if x := re.fullmatch(r"scroll(?: (?:the page|it))?(?: (up|down))? (a (?:tiny |little )?bit|a little|slightly|a lot|more|a page|one page)(?: (up|down))?(?: more)?", once):
        if where_ := x[1] or x[3]:
            size = "small" if re.search(r"bit|little|slightly", x[2]) else "" if x[2] == "more" else "large"
            return act("scroll", f"Scroll {where_}", where=where_, **({"size": size} if size else {}))

    new = r"(?:a |an )?(?:new|another|second|one more)"
    if x := re.fullmatch(rf"(?:open|make|start)(?: up)? {new} (.+?) (tab|window)", once) or \
            re.fullmatch(rf"(?:open|start)(?: up)? (.+?) in {new} (tab|window)", once):
        if x[1] not in ("incognito", "private"):
            return act("new_window" if x[2] == "window" else "open", f"Opening {x[1]}", name=x[1])
    if re.fullmatch(r"(?:good ?)?bye(?: ?bye)?(?: jarvis)?", once):
        return act("hands_free", "Okay", on=False)
    if m(r"what(?:'s| is)(?: (?:it|this|that|happening|going on))? in (?:the|this) (?:video|picture|image|photo)"):
        return act("explain_screen", "Looking")

    if x := re.fullmatch(r"(?:(double|right)[- ]?(?:click|tap)(?: (?:here|there|on (?:it|this|that)|it|that|this))?|click (?:here|there))", once):
        return act("click_here", "Clicking", button="right" if x[1] == "right" else "left", count=2 if x[1] == "double" else 1)

    if x := m(r"(?:search(?: (?:the )?(?:web|internet|online))?(?: for)?|look up|google) (.+?) and (?:tell|let) me(?: .*)?") or \
            m(r"(?:check|look up|search) (?:online|the web|the internet) (?:for |about |if |whether )?(.+)"):
        return act("answer_question", "Checking the web", question=orig(x, 1))

    if re.fullmatch(r"(?:no,? )?close (?:on )?(?:(?:this|the|that) )?(?:(?:post|reel|story|photo|image)(?: (?:tab|window))?|"
                    r"(?:notifications?|new message|emoji|chat info|details) (?:tab|panel|window|box))", once):
        return act("close_app", "Closing it", name="popup")
    if x := re.fullmatch(r"(?:what did (?!you\b|i\b)(.+?) (?:(?:send|text|message)(?: (?:to )?me)?|say to me)|"
                         r"(?:tell me|read(?: me)?|show me) what (?:he|she|it|they|(.+?)) (?:is |has )?(?:sent|said|texted)(?: (?:to )?me)?)", once):
        who = x[1] or x[2] or ""
        return act("read_chat", "Reading the chat", name="" if who in ("he", "she", "it", "they", "this person") else who)
    if re.match(r"(?:no,? )?(?:react|heart[- ]react|send (?:a |an )?(?:\w+ )?reaction)\b", once) and re.search(r"\b(?:message|msg|it|that)\b|\bheart\b|\bemoji\b", once):
        for words, emoji in ((r"heart|hard|love", "\u2764"), (r"laugh\w*|haha|funny", "\U0001F602"), (r"wow|surprised?", "\U0001F62E"),
                             (r"sad|cry\w*", "\U0001F622"), (r"angry", "\U0001F621"), (r"thumbs?(?: up)?", "\U0001F44D")):
            if re.search(rf"\b(?:{words})\b", once):
                return act("react", "Reacting", emoji=emoji)
    if re.fullmatch(r"(?:like|double tap) (?:this|that|the) (?:post|video|reel|photo)", once):
        return act("like", "Liking")

    if m(r"skip (?:the |this )?ads?"):
        return act("click", "Click skip ad", target="skip ad", button="left", count=1)
    for pattern, key, say in (
            (r"(?:turn up the (?:volume|sound)|increase (?:the )?sound)(?: a (?:bit|little))?", "volumeup", "Louder"),
            (r"(?:turn down the (?:volume|sound)|(?:decrease|lower|reduce) (?:the )?(?:sound|volume))(?: a (?:bit|little))?", "volumedown", "Quieter"),
            (r"(?:change (?:the |this )?|play another )(?:song|track)|play the next one", "nexttrack", "Next track"),
            (r"stop (?:the |this )?(?:music|song)|music off|play the music again", "playpause", "Play/pause"),
            (r"(?:play (?:the )?)?(?:next|skip(?: (?:this|the))?)(?: (?:song|track|one))?|skip (?:song|track|this)", "nexttrack", "Next track"),
            (r"(?:play (?:the )?)?(?:previous|last) (?:song|track)|go back a (?:song|track)", "prevtrack", "Previous track"),
            (r"(?:make it |turn it |a bit |a little )?louder|(?:turn|crank) (?:it|the volume|the sound) up|volume up|increase (?:the )?volume", "volumeup", "Louder"),
            (r"(?:make it |turn it |a bit |a little )?(?:quieter|softer)|turn (?:it|the volume|the sound) down|volume down|(?:decrease|lower|reduce) (?:the )?volume", "volumedown", "Quieter"),
            (r"(?:pause|resume|play|unpause|continue)(?: (?:the |this |my )?(?:music|song|video|track|it|playback))?", "playpause", "Play/pause")):
        if re.fullmatch(pattern, t):
            return act("media", say, key=key)
    if x := m(r"(mute|unmute)(?: (?:the |my )?(?:sound|volume|audio|laptop|pc|computer|system|speakers?))?"):
        return act("mute", x[1].title(), on=x[1] == "mute")
    if x := m(r"(pause|resume|continue) (?:the |my )?(?:study |focus )?timer|(stop) (?:the |my )?(?:study|focus) timer"):
        x = [x[0], x[1] or x[2]]
        return act("pomodoro", "Pomodoro", command="resume" if x[1] == "continue" else x[1])

    def number(word):
        return int(re.match(r"\d+", word)[0]) if word[0].isdigit() else ordinal(word) or 1

    if m(r"close (?:the )?(?:(?:last|other) (?:\d+ |two |three )?|(?:\d+|two|three) )tabs"):
        from ..router import Route
        return Route("ask", say="Close which tabs? Say 'close tab 3', or 'close this window' for all of them")
    if x := m(r"youtube (?:ma |mein )?play (.+)"):
        return act("youtube_play", f"Playing {x[1]} on YouTube", query=orig(x, 1))
    if m(r"(?:why (?:is )?|check (?:why )?)?(?:my |the )?(?:laptop|pc|computer) (?:is |so )*(?:(?:very|so|too|really) )?(?:slow|lag(?:ging|gy)?|hang(?:ing)?|hot|heating(?: up)?)(?: so much| today| now| again)?") or \
            m(r"why is (?:my |the )?(?:laptop|pc|computer) (?:so |very )?(?:slow|lagging|hanging|hot|heating(?: up)?)(?: so much| today| now)?"):
        return act("diagnose", "Checking the laptop")
    if x := m(r"where(?:'?s| is) (?:the |my )?(.+?) (?:that )?i (?:downloaded|saved)") or m(r"find (?:my|the) (?!word\b)(.+?)(?: file)?"):
        if not re.search(r"\b(?:on|in) (?:this|the) (?:page|screen|document)\b|\b(?:tab|window|button|settings|otp|code|receipts?|invoices?|emails?)\b|in (?:my )?(?:downloads|documents|desktop|mail|gmail|inbox)", t):
            return act("find_file", "Searching files", query=re.sub(r" (?:pdf|file)$", "", x[1]), where="")
    if m(r"what (?:do i have|have i got) to do(?: today| now)?"):
        return act("notes", "Reading", kind="todo")
    if m(r"how much is (?:my |the )?balance"):
        return act("khata_show", "Khata")
    if x := m(r"how much (?:does|do) (?:a |an |the )?(.+?) costs? (?:on|in|at) (daraz|hamrobazaar)"):
        return act("price_check", "Checking prices", query=x[1], site=x[2])
    if x := m(r"(?:give me|take)(?: a)? (\d+)[ -]?min(?:ute)?s? break"):
        return act("remind", "Setting timer", text=f"in {x[1]} minutes", kind="timer")
    if m(r"read (?:this|the) (?:page|article)(?: (?:to|for) me| (?:out )?aloud| out)?"):
        return act("read_aloud", "Reading aloud", what="page")
    if m(r"(?:make (?:the |this )?window (?:bigger|full)|make it full size)"):
        return act("window", "Maximize", op="maximize")
    if x := m(r"(?:put|move|snap) (?!this\b|the window\b|it\b|that\b)(.+?) (?:on|to) (?:the )?(left|right)(?: side| half)?"):
        return act("window", f"Snap {x[1]}", op=f"snap_{x[2]}", name=x[1])
    if m(r"(?:switch|go)(?: to)?(?: the)? (?:other|next|previous) window"):
        return act("window", "Switch window", op="next")
    if x := m(r"(?:keep|put|show) (.+?) and (.+?) side by side"):
        return act("side_by_side", "Arranging windows", left=x[1], right=x[2])
    if x := m(r"show me (?:the )?(.+?) tab"):
        return act("switch_tab", "Switching tab", n=None, name=x[1])
    if m(r"press (?:the )?(?:play|pause)(?: button)?|press (?:the )?space(?: ?bar)? to (?:pause|play)|pause (?:it|this) for a (?:second|moment|sec|minute)|turn off (?:the )?(?:music|song)"):
        return act("media", "Play/pause", key="playpause")
    if m(r"mute (?:the |this )?video|unmute (?:the |this )?video"):
        return act("press_key", "Mute the video", keys="m")
    if m(r"copy (?:this text|all)(?: of (?:this|it))?"):
        return act("press_key", "Copying", keys="ctrl+c")
    if m(r"(?:delete|clear|erase|remove) (?:everything|all(?: the)?(?: text)?) (?:in|from) (?:this|the) (?:box|field|document|file)"):
        return act("clear_text", "Delete all the text in this box", confirm=True)
    if x := m(r"save (?:it|this|the file)? ?(?:with|by) the name (.+)"):
        return act("save_file", "Saving", name=orig(x, 1).strip("\"' "), where="")
    if m(r"scroll (?:some )?more|more scroll|keep scrolling"):
        return act("scroll", "Scroll down", where="down")
    if x := m(rf"(?:open|read) (?:the )?{NTH} (?:message|chat)"):
        return act("open_row", "Opening", n=number(x[1]))
    if m(r"subscribe(?: to)?(?: this| the)?(?: channel)?"):
        return act("click", "Click subscribe", target="subscribe", button="left", count=1)
    if m(r"show(?: me)?(?: the)? numbers on (?:the |my )?screen"):
        return act("show_numbers", "Numbering")
    if x := m(r"(youtube|instagram|facebook|gmail) close(?: (?:it|karo|garnu))?"):
        return act("close_tab", "Closing tab", n=None, name=x[1], duplicate=False)
    if m(r"show(?: me)?(?: my| the)? (?:photos|pictures)"):
        return act("browse", "Looking", where="pictures")
    if m(r"(?:clean|clear|wipe)(?: up)? (?:the |my )?canvas"):
        return act("clear_canvas", "Clearing the canvas")
    if x := m(r"stop (?:the |my )?(alarm|timer|reminder)"):
        return act("reminders", "Cancelling", cancel=x[1])
    if m(r"open (?:my |the )?notes"):
        return act("notes", "Reading", kind="note")
    if m(r"read (?:my |the )?(?:latest|new|newest|last|unread) e?mails?"):
        return act("mail_triage", "Reading mail")
    if x := m(r"(?:start|begin)(?: a| the)? focus(?: mode)?(?: session| timer)? for (\d+) ?(?:minute|min)s?"):
        return act("pomodoro", "Pomodoro", command="start", focus=int(x[1]), rest=None)
    if x := m(r"take my test on (.+)"):
        return act("quiz", "Writing questions", topic=x[1])
    if x := m(r"make (?:a )?flashcards? (?:of|from) (.+)"):
        return act("make_cards", "Making cards", topic=x[1])
    if m(r"(?:make|give me)(?: me)? (?:a )?(?:short |quick )?summary of (?:this|the) (?:page|article|tab)"):
        return act("research", "Reading the page", scope="page")
    if m(r"show me what you can do"):
        return act("help", "Help")
    if m(r"(?:can you )?hear me|are you there|you there"):
        return act("greet", "Hello")
    if m(r"nothing(?:,? nothing)*|no nothing"):
        from ..router import Route
        return Route("ignore")
    if m(r"open a new one"):
        return act("press_key", "New tab", keys="ctrl+t")
    if m(r"(?:go to|switch to) (?:the )?next one"):
        return act("press_key", "Next tab", keys="ctrl+tab")

    ai = r"(antigravity|chat ?gpt|gemini|claude|perplexity|copilot)"
    if x := m(rf"(?:ask|tell) {ai}(?: to)?[,:]? (.+)") or m(rf"(?:type|write) (?:in|into) {ai}[,:]? (.+)"):
        return act("prompt_ai", f"Asking {x[1]}", app=x[1].replace(" ", ""), text=orig(x, 2))
    if m(r"(?:take|save)(?: a)? screen ?shot (?:and )?(?:to|as)(?: a)? (?:file|png|pictures)|save (?:a |the )?screen ?shot|screen ?shot and save(?: it)?"):
        return act("save_screenshot", "Saving a screenshot")
    if x := m(rf"(?:make|create|add)(?: me)?(?: a)?(?: new)? folder (?:in|on|inside) (?:my |the )?{FOLDERS}"):
        return act("new_folder", "Creating a folder", name="my", where=x[1])
    if x := m(rf"(?:make|create|add)(?: me)?(?: a)?(?: new)? folder (?:called |named )?(.+?)(?: (?:in|on|inside) (?:my |the )?{FOLDERS}(?: folder)?)?"):
        return act("new_folder", f"Creating folder {x[1]}", name=orig(x, 1).strip("\"' "), where=x[2] or "documents")

    for pattern, keys, say in (
            (r"page down", "pagedown", "Page down"), (r"page up", "pageup", "Page up"), (r"(?:press )?space(?: ?bar)?", "space", "Space"),
            (r"(?:press )?control f|search (?:the |this )?page", "ctrl+f", "Find"), (r"add (?:a )?bookmark", "ctrl+d", "Bookmarking"),
            (r"(?:refresh|reload) (?:it|this(?: website| site)?|the (?:website|site))", "f5", "Refreshing"),
            (r"paste (?:it|that|this) here", "ctrl+v", "Pasting"), (r"(?:start|play) (?:the |this )?video", "k", "Play")):
        if re.fullmatch(pattern, t):
            return act("press_key", say, keys=keys)
    if x := m(r"(?:open|go to|switch to) (?:(?:the|a|an|my) )?(.+?) tab"):
        if not re.search(r"\b(?:new|next|previous|last|first|second|third|fourth|fifth|other)\b", x[1]) and x[1] not in ("a", "one") and not x[1][0].isdigit():
            return act("switch_tab", "Switching tab", n=None, name=x[1])
    if m(r"(?:play (?:the )?previous one|go to the previous (?:song|one))"):
        return act("media", "Previous track", key="prevtrack")
    if m(r"play (?:it )?again|replay(?: it| the song)?"):
        return act("media", "Previous track", key="prevtrack")
    if m(r"shuffle(?: my| the)?(?: playlist| songs| music)?"):
        return act("spotify_key", "Shuffle", keys="ctrl+s", label="Shuffle toggled")
    if m(r"(?:give me|i need)(?: the| some)? numbers"):
        return act("show_numbers", "Numbering")
    if x := m(rf"(?:click|open|tap)(?: on)? (?:the )?{NTH} (?:person|friend)(?:'s)?(?: chat)?"):
        n = int(re.match(r"\d+", x[1])[0]) if x[1][0].isdigit() else ordinal(x[1])
        return act("open_row", "Opening", n=n)
    if m(r"lock (?:my |the )?screen"):
        return act("lock", "Locking")
    if m(r"(?:clear|empty)(?: out)?(?: the| my)? (?:recycle bin|trash|bin)"):
        return act("empty_bin", "Permanently delete everything in the recycle bin", confirm=True)
    if x := m(r"open (?:the )?(bluetooth|wifi|display|sound|battery|notification|storage|update) settings?"):
        return act("settings_page", "Settings", page=x[1])
    if m(r"(?:what(?:'?s| is)|show) my ip(?: address)?"):
        return act("terminal", "Checking the address", command="ipconfig")
    if m(r"what are my routines|which routines do i have"):
        return act("routines", "Routines")
    if x := m(r"where(?:'?s| is) (?:my |the )?(.+?) file") or m(r"where did i (?:put|save) (?:my |the )?(.+?)"):
        return act("find_file", "Searching files", query=x[1], where="")
    if x := m(r"how many (\w+) (?:is|are|in) (\$)?\s?([\d,]+(?:\.\d+)?)\s?(\w*)"):
        from .extras import CURRENCIES
        source, target = CURRENCIES.get("$" if x[2] else x[4]), CURRENCIES.get(x[1])
        if source and target and source != target:
            return act("currency", "Converting", amount=float(x[3].replace(",", "")), source=source, target=target)
    if x := m(r"(\w+) borrowed (?:rs\.? )?([\d,]+)(?: rupees)? from me(?: .*)?"):
        return act("khata_add", "Khata", kind="lent", who=x[1], amount=x[2])
    if x := m(r"(\w+) returned (?:my |me )?(?:rs\.? )?([\d,]+)(?: rupees)?(?: .*)?"):
        if x[1] != "i":
            return act("khata_add", "Khata", kind="got", who=x[1], amount=x[2])
    if m(r"(?:show(?: me)? (?:my )?expenses|how much have i spent(?: this (?:week|month))?)"):
        return act("khata_show", "Khata")
    if x := m(r"(?:start|begin)(?: a| the)? (\d+)[ -]?(?:minute|min) (?:focus|study)(?: session| timer)?"):
        return act("pomodoro", "Pomodoro", command="start", focus=int(x[1]), rest=None)
    if m(r"(?:ask me questions|test me) (?:from|on|about) (?:this|the) (?:chapter|page|lesson|slide|pdf)"):
        return act("quiz", "Writing questions", topic="")
    if x := m(r"i have (?:a |an )?(.+?) (?:exam|test) (?:on )?(.+)"):
        if len(x[1].split()) <= 3:
            return act("add_exam", "Saving exam", subject=x[1], when=x[2])
    if m(r"read (?:it|this|that) out"):
        return act("read_aloud", "Reading aloud", what="selection")
    if m(r"fill (?:up|out|in) (?:this |the )?form"):
        return act("fill_form", "Filling the form", extra={})

    for pattern, keys, say in _KEYS:
        if pattern.fullmatch(t):
            return act("press_key", say, keys=keys)

    # tabs by position: "click on the first tab", "tab 3", "go to the last tab"
    if x := m(rf"(?:(?:click|open|go|switch|select|tap|show)(?: on| to)? )?(?:(?:the|my) )?{NTH} tab") or \
            m(r"(?:(?:click|open|go|switch|select)(?: on| to)? )?tab (?:number )?(\d+)"):
        n = int(x[1]) if x[1].isdigit() else ordinal(x[1])
        return act("switch_tab", "Switching tab", n=n, name="")
    if x := m(r"close tab (?:number )?(\d+)"):
        return act("close_tab", "Closing tab", n=int(x[1]), name="", duplicate=False)
    if m(r"close (?:all (?:the )?tabs|every tab)"):
        return act("close_window", "Close the whole browser window", confirm=True, name="")

    if x := m(rf"(?:click|tap|select)(?: on)? (?:the )?{NTH} one"):
        return act("open_result", "Opening", n=int(re.match(r"\d+", x[1])[0]) if x[1][0].isdigit() else ordinal(x[1]))
    if x := m(r"(?:click|open|play)(?: on)? (?:the )?(video|reel|post|link) (?:number )(\d+)"):
        return act("open_item", f"Opening {x[1]} {x[2]}", kind=x[1], n=int(x[2]))
    # things by position on screen
    if x := m(rf"(?:click|open|play|select|tap|watch|view|choose)(?: on)? (?:the )?{NTH} (?:youtube |instagram |google |search )?({ITEM})(?: (?:on|in) .+)?") or \
            m(rf"(?:the )?{NTH} ({ITEM})"):
        n = ordinal(x[1]) if x[1] in ("first", "second", "third", "fourth", "fifth", "last") or x[1][0].isdigit() else \
            ["sixth", "seventh", "eighth", "ninth", "tenth"].index(x[1]) + 6
        kind = ITEMS[x[2]]
        return act("open_item", f"Opening the {x[1]} {x[2]}", kind=kind, n=n)

    # apps and windows
    if x := m(r"(?:switch|go|jump)(?: back)? to (?:(?:the|a|an|my) )?(.+?)(?: app| window)?") or m(r"(?:focus(?: on)?|bring up) (?:the |my )?(.+?)(?: app| window)?"):
        name = x[1]
        if not re.search(r"\btab\b|^(?:top|bottom|the top|the bottom|sleep|.*\.\w+|home|the desktop|desktop|next|previous)$|^(?:next|previous|other|home|page|line|slide)\b|\b(?:page|slide|chapter|video|one|mode|bar|comments|screen)$|/|\b(?:top|bottom|end|start|beginning) of\b|chat|conversation", name):
            return act("focus", f"Switching to {name}", name=name)
    if m(r"(?:go to |show (?:me )?)?(?:the )?desktop|show (?:my )?desktop"):
        return act("window", "Desktop", op="desktop")
    if x := m(r"(maximi[sz]e|minimi[sz]e|restore|hide) (?:the |my )?(.+?)(?: app| window)?"):
        if x[2] not in ("this", "it", "that", "window", "the window", "everything", "all", "current", "this window", "all windows", "other windows") \
                and not re.search(r"everything|\ball\b|other|tab|closed|side ?bar|keyboard|file|panel|numbers|password|text|comments", x[2]):
            op = {"maxi": "maximize", "mini": "minimize", "rest": "restore", "hide": "minimize"}[x[1][:4]]
            return act("window", f"{op.title()} {x[2]}", op=op, name=x[2])
    if x := m(r"(?:snap|move|put|drag)(?: (?:this|the|that))?(?: window)?(?: to)?(?: the| on the)? (left|right)(?: side| half)?"):
        return act("window", f"Snap {x[1]}", op=f"snap_{x[1]}")
    if m(r"(?:maximi[sz]e|make (?:this|it)(?: window)? (?:bigger|full size))(?: (?:this|the|that|current))?(?: window| it)?"):
        return act("window", "Maximize", op="maximize")
    if m(r"(?:minimi[sz]e|hide)(?: (?:this|the|that|current|it))?(?: window| app)?(?: as well| too)?"):
        return act("window", "Minimize", op="minimize")
    if m(r"restore(?: (?:this|the|that|it))?(?: window)?"):
        return act("window", "Restore", op="restore")
    if m(r"(?:switch|change|next)(?: the)? window|alt tab"):
        return act("window", "Switch window", op="next")
    if x := m(r"open (?:my |the )?(download|document|picture|video)s? folder"):
        return act("open_folder", f"Opening {x[1]}s", where=x[1] + "s")
    if x := m(rf"open(?: (?:my|the))? {FOLDERS}(?: folder)?") or m(rf"(?:go to) (?:my |the )?{FOLDERS} folder"):
        return act("open_folder", f"Opening {x[1]}", where=x[1])

    # find in page
    if x := m(r"(?:find|search for|look for) (.+?) (?:on|in) (?:this|the) (?:page|tab|document|file)"):
        return act("find_on_page", f"Finding {x[1]}", text=orig(x, 1))

    if x := m(r"search (?:on )?(?:this|the) (?:page|tab|document) for (.+)"):
        return act("find_on_page", f"Finding {x[1]}", text=orig(x, 1))
    if x := m(rf"search (?:in )?(?:my )?(?:files|{FOLDERS}) for (?:the )?(.+)") or m(r"search file() (.+)"):
        return act("find_file", "Searching files", query=x[2], where=x[1] or "")
    # YouTube
    if x := m(r"(?:play|watch|put on) (.+?) (?:on|in) youtube") or m(r"youtube play (.+)"):
        return act("youtube_play", f"Playing {x[1]} on YouTube", query=orig(x, 1))
    if x := m(r"search(?: for)? (.+?) (?:on|in) (youtube|google|daraz)") or m(r"search (youtube|google|daraz) for (.+)"):
        engine, group = (x[2], 1) if x[2] in ("youtube", "google", "daraz") else (x[1], 2)
        return act("search_web", f"Searching {engine}", query=orig(x, group), engine=engine)
    if x := m(r"youtube (?!tab|video|is\b|pause|play|close|band)(.+)"):
        return act("search_web", "Searching YouTube", query=orig(x, 1), engine="youtube")

    if x := m(r"(?:go|scroll|jump|take me)(?: all the way)? to the (top|bottom|start|beginning|end)(?: of (?:the|this) (?:page|document|file|list|chat))?"):
        where = "top" if x[1] in ("top", "start", "beginning") else "bottom"
        return act("scroll", f"Scroll to {where}", where=where)
    if x := m(r"(?:make (?:my |the )?(?:screen|display) )?(brighter|dimmer)|(?:make it |turn it )(brighter|dimmer)|dim (?:the |my )?(?:screen|display)"):
        return act("brightness", "Brightness", step=15 if "brighter" in t else -15)

    # save
    if x := m(rf"save(?: (?:this|it|that|the))?(?: file| document| drawing| image)? (?:in|to|into|on) (?:the |my )?{FOLDERS}(?: folder)? as (.+)"):
        return act("save_file", "Saving", name=orig(x, 2).strip("\"' "), where=x[1])
    if m(r"save(?: (?:this|it|that|the))?(?: file| document| drawing| image| work)?"):
        return act("save_file", "Saving")
    if x := m(rf"save(?: (?:this|it|that|the))?(?: file| document| drawing| image)? as (.+?)(?: (?:in|to|into|on) (?:the |my )?{FOLDERS}(?: folder)?)?") or \
            m(rf"save(?: (?:this|it|that|the))?(?: file| document| drawing| image)? (?:in|to|into|on) (?:the |my )?(){FOLDERS}(?: folder)?"):
        if "routine" not in t:
            return act("save_file", "Saving", name=orig(x, 1).strip("\"' "), where=x[2] or "")

    # drawing
    if m(r"(?:clear|erase|wipe|empty)(?: the| my| this)? (?:canvas|drawing|painting)|(?:start|make) a (?:new|blank) (?:canvas|drawing)"):
        return act("clear_canvas", "Clearing the canvas")
    if x := m(r"(?:write|paint|draw)(?: the (?:word|words|text))? (.+?) (?:in|on|with) (?:ms )?paint"):
        if t.startswith("write") or re.match(r"(?:draw|paint) the (?:word|text)", t):
            return act("draw_text", "Writing in Paint", text=orig(x, 1).strip("\"'"))
        return act("draw", f"Drawing {x[1]}", what=re.sub(r"^(?:me )?(?:a|an|the) ", "", x[1]))
    if x := m(r"(?:draw|sketch)(?: me)?(?: a| an| the)? (.+)"):
        if x[1] not in ("that", "this", "it", "attention"):
            return act("draw", f"Drawing {x[1]}", what=x[1])

    # terminal
    if x := m(r"(?:run|execute)(?:(?: the)?(?: command| (?:powershell|terminal) command))? (.+?)(?: (?:in|on) (?:the |a )?(?:terminal|powershell|command prompt))?") or \
            m(r"(?:in (?:the )?)?(?:terminal|powershell)(?:[,:] (?:run |type |execute )?| (?:run |type |execute ))(.+)"):
        command = orig(x, 1)
        if not re.search(r"\broutine\b|^(?:a |the )?(?:pomodoro|timer|quiz|dictation)", command, re.I):
            explicit = t.startswith(("execute", "terminal", "powershell", "in terminal", "in the terminal")) or \
                re.search(r"command|terminal|powershell", t)
            if not re.match(r"(?:the|a|an|my|this)\b|.*\b(?:youtube|course)\b", command, re.I) and (explicit or re.match(KNOWN_SHELL + r"\b", command, re.I) and command.lower() not in ("code", "where", "type", "cat")):
                return act("terminal", "Running a command", command=command)
    if x := m(rf"(?:open )?(?:a )?(?:terminal|powershell)(?: (?:here )?in (?:the |my )?{FOLDERS}(?: folder)?)"):
        return act("open_terminal", "Opening a terminal", where=x[1])

    # study plan, reading list, clipboard history, side by side
    if x := m(r"(?:make|create|plan)(?: me)?(?: a)? (?:study plan|revision plan|timetable)(?: for| on)? (?:my )?(.+?)(?: exam)?") or \
            m(r"(?:help me )?(?:plan|schedule) (?:my )?(.+?) (?:revision|study|exam prep)"):
        return act("study_plan", "Making a study plan", subject=x[1])
    if m(r"(?:save|keep|add|bookmark) (?:this|the)(?: page| article| tab| website| link)? (?:for later|to (?:my )?reading list)|read (?:this|it) later"):
        return act("read_later", "Saving for later")
    if m(r"(?:show|open|read)(?: me)?(?: my| the)? reading list|what did i save (?:for later|to read)"):
        return act("reading_list", "Reading list")
    if m(r"(?:show|open)(?: me)?(?: my| the)? clipboard(?: history)?|what did i copy"):
        return act("clipboard_history", "Clipboard")
    if x := m(r"(copy|paste) (?:item |number |clip )(\d+)(?: again)?"):
        return act("clip_pick", "Clipboard", n=int(x[2]), paste=x[1] == "paste")
    if x := m(r"(?:put|place|show|arrange|open|split) (.+?) (?:and|with|next to|beside) (.+?) (?:side by side|split screen)") or \
            m(r"split (?:the )?screen(?: between| with)? (.+?) (?:and|with) (.+)"):
        strip = lambda v: re.sub(r"^(?:my |the )", "", v)
        return act("side_by_side", "Arranging windows", left=strip(x[1]), right=strip(x[2]))

    # pomodoro
    if x := m(r"(?:(?:start|begin|set|run|do)(?: me)?(?: a| the| my)? )?(?:pomodoro|focus session|study session|study timer)(?: timer| session)? (?:for|on) (?!\d)(.+)") or \
            m(r"(?:start|begin) (?:a |my )?(?!\d|pomodoro|focus|break)([a-z ]+?) (?:pomodoro|study session|focus session)") or \
            m(r"(?:start|begin) (?:studying|revising) (.+)"):
        if x[1] not in ("a", "the", "my", "new", "another", "study", "quick", "short", "long", "me a"):
            return act("pomodoro", "Pomodoro", command="start", subject=re.sub(r"^(?:my |the )", "", x[1]))
    if x := m(r"(?:(?:start|begin|set|run|do)(?: me)?(?: a| the| my)? )?(?:(\d+)(?:[- ](?:minute|min))?(?:[ /-]+(\d+))?(?: minute| min)? )?pomodoro(?: timer| session)?"
              r"(?: (?:for|of) (\d+)(?: minutes?| mins?)?)?(?: (?:with|and) (?:a )?(\d+)(?: minute| min)? break)?"):
        focus, rest = x[1] or x[3], x[2] or x[4]
        return act("pomodoro", "Pomodoro", command="start", focus=int(focus) if focus else None, rest=int(rest) if rest else None)
    if x := m(r"(?:let's )?study (?:for )?(\d+) ?(minute|min|hour)s?"):
        return act("pomodoro", "Pomodoro", command="start", focus=int(x[1]) * (60 if x[2] == "hour" else 1), rest=None)
    if m(r"study (?:timer|mode)|(?:start|begin)(?: a| my)? (?:focus|study) (?:session|timer|time|mode)|(?:let's |lets )?(?:start )?focus(?: time| mode)?|study time|time to study"):
        return act("pomodoro", "Pomodoro", command="start")
    if x := m(r"(pause|hold|resume|continue|stop|end|cancel|skip|hide|show|close|open)(?: the| my| this)? (pomodoro|focus|break)(?: timer| session)?"):
        command = {"hold": "pause", "continue": "resume", "end": "stop", "cancel": "stop", "close": "hide", "open": "show"}.get(x[1], x[1])
        if not (x[2] == "focus" and command in ("show", "hide")):
            return act("pomodoro", "Pomodoro", command=command)
    if m(r"(?:how (?:much |long )(?:time )?(?:is )?left(?: (?:on|in) (?:the |my )?(?:pomodoro|timer|break|focus))?|pomodoro (?:status|time))"):
        return act("pomodoro", "Pomodoro", command="status")

    # study
    if m(r"(?:open|show|launch)(?: me)?(?: my| the)? (?:study hub|study room|study dashboard|dashboard|study board)|study hub"):
        return act("study_hub", "Study hub")
    if x := m(r"(?:add|set|save)(?: an| a| my)? (.+?) exam (?:on|for|at|in) (.+)") or m(r"(?:my )?(.+?) (?:exam|test) is (?:on |in )?(.+)") or \
            m(r"(?:add|set|save)(?: an| a)? exam (?:for )?(.+?) (?:on|at|in) (.+)"):
        if x[1] not in ("the", "a", "this") and len(x[1].split()) <= 4 \
                and not re.match(r"(?:type|write|note|take|make|remind|remember|send|message|search|google|tell|reply|draft|when|what|i think)\b", t) \
                and re.search(r"\d|\b(?:today|tomorrow|next|\w+day|january|february|march|april|may|june|july|august|september|october|november|december|week)\b", x[2]):
            return act("add_exam", "Saving exam", subject=re.sub(r"^(?:the|my) ", "", orig(x, 1)), when=x[2])
    if x := m(r"(?:when is|how (?:many days|long) (?:until|till|to|for|before))(?: my| the)? (.+?) (?:exam|test)s?") or \
            m(r"(?:show|list|what are)(?: me)?(?: my| the)?(?: upcoming)? ()exams?(?: countdown)?|exam countdown()"):
        return act("exams", "Exams", subject="" if x[1] in (None, "my", "the", "next", "our") else x[1])
    if m(r"(?:how (?:much|long) (?:did|have) i (?:studied|study)(?: (?:today|this week|so far))?|(?:show )?(?:my )?study (?:stats|statistics|progress|streak)|what(?:'s| is) my (?:study )?streak)"):
        return act("study_stats", "Study stats")
    if x := m(r"(?:define|what(?:'s| is) the (?:meaning|definition) of|meaning of|definition of) (?:the word )?([a-z-]+)") or \
            m(r"what does (?:the word )?([a-z-]+) mean"):
        if x[1] not in ("this", "that", "it"):
            return act("define", f"Defining {x[1]}", word=x[1])
    if x := m(r"(?:explain|summari[sz]e|simplify|translate) (?:this |the |my )?(?:selection|selected (?:text|part|paragraph)|highlighted (?:text|part))(?: (?:to|into) (\w+))?"):
        verb = t.split()[0]
        return act("selection", "Reading your selection", task=verb, language=x[1] or "")
    if x := m(r"read (?:this|that|it|the (?:selection|selected text|answer|page))(?: (?:out )?(?:aloud|to me|out loud))?|read (?:out )?(?:aloud|to me)"):
        what = "selection" if "select" in t else "page" if "page" in t else "last" if re.search(r"that|it|answer", t) else "selection"
        return act("read_aloud", "Reading aloud", what=what)
    if m(r"stop (?:reading|talking|speaking)|shut up|be quiet|quiet"):
        return act("stop_reading", "Quiet")

    # arithmetic and unit conversions stay on the laptop
    if re.match(r"(?:what|calculate|compute|how much|solve|convert|\d|square root|factorial)", t) and (expr := arithmetic(t)):
        return act("calculate", "Calculating", expression=expr)

    # study notes straight from the screen
    if m(r"(?:save|add|copy|put|take|write down|note down)(?: (?:this|the|that))? (?:slide|screen|page|diagram|board)(?: (?:to|in|into|as)(?: my| a)? notes?)?|"
         r"(?:take )?(?:a )?notes? (?:of|from) (?:this |the )?(?:slide|screen|page)|note (?:this|what'?s on (?:the |my )?screen)(?: down)?"):
        if "note" in t or re.search(r"slide|diagram|board", t):
            return act("screen_note", "Taking notes from the screen")

    # chit-chat that should never reach a model
    if m(r"(?:(?:hi|hey|hello)[,.]? )?(?:jarvis[,.]? )?how (?:are you(?: doing)?|is it going)(?: today)?(?:,? jarvis)?"):
        return act("greet", "Hello")
    if m(r"(?:hi|hello|hey|good (?:morning|night|evening|afternoon))(?: jarvis| there)?"):
        return act("greet", "Hello")
    if m(r"(?:thank you|thanks|thank you so much|great|nice|cool|good job|awesome|perfect|okay|ok|alright)(?: jarvis)?"):
        from ..router import Route
        return Route("ignore")
    return None


MATH_WORDS = [(r"\bmultiplied by\b|\btimes\b|\binto\b|(?<=\d) x (?=\d)", "*"), (r"\bdivided by\b|\bover\b", "/"), (r"\bplus\b", "+"),
              (r"\bminus\b", "-"), (r"\bto the power(?: of)?\b|\braised to\b", "^"), (r"\bsquared\b", "^2"), (r"\bcubed\b", "^3"),
              (r"\bsquare root of (\d+(?:\.\d+)?)", r"sqrt(\1)"), (r"\bfactorial of (\d+)|(\d+) factorial", r"\1\2!"),
              (r"(\d+(?:\.\d+)?) ?(?:percent|%) of\b", r"\1% of")]


def arithmetic(t):
    """'what is 15 percent of 2400' -> '15% of 2400', or a unit conversion; None if it isn't one."""
    from ..spotlight import calculate, convert
    q = re.sub(r"^(?:what(?:'?s| is)|calculate|compute|how much is|solve|convert)\s+", "", t).strip(" ?=")
    for word, unit in (("degrees? celsius|celsius|centigrade", "c"), ("degrees? fahrenheit|fahrenheit", "f"), ("kilograms?|kilos?", "kg"),
                       ("grams?", "g"), ("pounds?", "lb"), ("kilometers?|kilometres?|kms", "km"), ("meters?|metres?", "m"),
                       ("centimeters?|centimetres?", "cm"), ("feet|foot", "ft"), ("inches", "inch"), ("liters?|litres?", "l")):
        q = re.sub(rf"(?<=\d) ?(?:{word})\b|(?<=\bto )(?:{word})\b|(?<=\bin )(?:{word})\b", " " + unit, q)
    q = " ".join(q.split())
    if convert(q):
        return q
    for pattern, symbol in MATH_WORDS:
        q = re.sub(pattern, symbol, q)
    return q if re.search(r"\d", q) and calculate(q) else None


QUESTION = re.compile(r"(?:what(?:'?s| is| are| was| were| causes| happens)|who(?:'?s| is| was| are| invented| discovered| wrote)|why (?:is|are|do|does|did|was|can)|"
                      r"how (?:do|does|did|can|is|are|many|much|far|old|tall)|when (?:did|was|is|were)|where (?:is|are|was)|which |explain |tell me (?:about|a joke|how|why|what)|"
                      r"difference between|solve |calculate |is it true|can you explain|do you know)", re.I)


def question(body):
    """General questions go to the model for an answer, once every specific rule has had its turn."""
    t = body.lower()
    if not QUESTION.match(t) or len(t.split()) < 2:
        return None
    if re.search(r"\b(?:screen|tab|tabs|page|window|my (?:email|mail|messages|downloads|files)|this|here|i copied|clipboard)\b", t):
        return None
    if re.search(r"\b(?:weather|score|news|headlines|(?:gold|dollar|petrol|exchange) (?:price|rate))\b", t):
        return act("answer_question", "Checking the web", question=body)
    return act("answer_question", "Thinking", question=body)
