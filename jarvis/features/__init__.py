"""Spoken phrases for the daily features. match() is deterministic; from_label() handles the model's paraphrases."""
import re

from ..router import ORDINAL, ordinal, act
from ..text import digits
from .apps import Apps
from .browse import Browse
from .daily import NUM, UNIT, Daily, spoken, when
from .desktop import FOLDERS, PAGES, Desktop, field_for
from .draw import Draw
from .care import Care
from .extras import Extras, parse_money
from .files import Files
from .gadgets import Gadgets
from .learn import Learn
from .look import Look
from . import clock, look, tools
from .mail import Mail
from .more import More
from . import care, files, gadgets, handy, memory, more
from .organize import Organize
from .pick import LIST_WORDS, NUMBERS, Pick
from .study import Study
from .teach import Teach
from .web import Web


class Features(clock.Clock, tools.Tools, Look, Browse, Daily, Web, Mail, Desktop, Extras, Pick, Study, Apps, Draw, Learn, Organize, memory.Memory, handy.Handy, Teach, Gadgets, Care, Files, More):
    dictating = False
    recent = ()         # last clauses that ran, for "save that as a routine"


YOUTUBE = [        # the player's own shortcuts
    (r"(?:turn (?:on|off) |toggle |show |hide |enable |disable )(?:the )?(?:captions|subtitles)", "c", "Captions toggled"),
    (r"speed (?:it |the video )?up|speed up (?:the )?video|play (?:it |the video )?faster", "shift+.", "Faster"),
    (r"slow (?:it |the video )?down|slow down (?:the )?video|play (?:it |the video )?slower", "shift+,", "Slower"),
    (r"(?:skip|jump|go) (?:forward|ahead)(?: (?:10|ten) seconds)?", "l", "Forward 10 seconds"),
    (r"(?:skip|jump|go) back (?:10|ten) seconds|rewind(?: (?:10|ten) seconds)?", "j", "Back 10 seconds"),
    (r"(?:play )?(?:the )?next video", "shift+n", "Next video"),
]
PAGE_KEYS = [
    (r"print (?:this|the) page", "ctrl+p", "Print"),
    (r"save (?:this|the) page", "ctrl+s", "Save page"),
    (r"(?:open|show)(?: my| the)? bookmarks", "ctrl+shift+o", "Bookmarks"),
    (r"(?:play )?(?:the )?previous video", "alt+left", "Previous video"),
    (r"(?:open )?(?:the )?run(?: dialog| box| window)", "win+r", "Run"),
    (r"(?:go to|focus|select|highlight)(?: the)? (?:address|url) bar", "ctrl+l", "Address bar"),
    (r"(?:open )?find (?:in|on) (?:the |this )?page|(?:open )?(?:the )?find bar", "ctrl+f", "Find"),
    (r"delete (?:the )?(?:last|previous) word", "ctrl+backspace", "Deleted a word"),
]

MONEY = r"(?:rs\.? |npr |rupees )?([\d,]+)(?: rupees| rs)?"
NOT_SONG = {"it", "this", "that", "music", "the music", "the video", "video", "again", "the current music", "current music",
            "something", "some music", "a song", "any song", "some songs", "a game", "the song", "song", "next", "previous", "pause"}


def match(body):
    """body: a normalized clause without trailing punctuation. Returns a Route or None."""
    body = body.replace("\u2019", "'")
    t = body.lower()
    if route := clock.match(body) or tools.match(body) or look.match(body) or memory.match(body) or handy.match(body) \
            or gadgets.match(body) or care.match(body) or files.match(body):
        return route

    def m(pattern):
        return re.fullmatch(pattern, t)

    def orig(x, group):
        return body[x.start(group):x.end(group)]

    if m(r"unlike(?: (?:this|the) (?:video|post|photo|reel))?|remove (?:the |my )?like(?: (?:from|on) .+)?"):
        return act("like", "Unliking", undo=True)
    if m(r"(?:cancel|clear|remove|delete)(?: the| my)? stop ?watch"):
        return act("stopwatch", "Resetting", command="reset")
    if m(r"(?:clear|empty|delete|remove)(?: all)?(?: of)?(?: my| the)? (?:to ?-?do list|to ?-?dos|tasks)"):
        return act("todo_clear", "Clear your to-do list", confirm=True)

    if m(r"(?:open|launch|go to)(?: the| a)? 2,?048(?: game)?"):
        return act("open_url", "Opening 2048", url="play2048.co")

    # everyday browser and YouTube requests that used to take a model call
    for pattern, key, label in YOUTUBE:
        if m(pattern):
            return act("youtube_key", label, keys=key, label=label)
    if x := m(r"(?:open|go to|show)(?: me)?(?: my)? (?:youtube )?(subscriptions|watch history|youtube shorts|shorts)"):
        page = {"subscriptions": "subscriptions", "watch history": "history"}.get(x[1])
        return act("open_url", f"Opening {x[1]}", url=f"youtube.com/feed/{page}" if page else "youtube.com/shorts")
    for pattern, key, label in PAGE_KEYS:
        if m(pattern):
            return act("press_key", label, keys=key)
    if m(r"copy (?:this |the )?(?:link|url|page address|address)"):
        return act("copy_url", "Copying the link")
    if m(r"go (?:to )?(?:the )?home(?: ?page)?"):
        return act("site_home", "Going home")
    if m(r"(?:repeat that|say (?:that|it) again|what did you (?:just )?say)"):
        return act("say_again", "Again")
    if m(r"open (?:the )?file explorer|open (?:my )?files"):
        return act("press_key", "File Explorer", keys="win+e")

    # choosing by number or position
    if m(r"(?:(?:so|now|can you|please|no|yeah|just|like)[,.]? )*(?:(?:show|put|give)(?: me)?(?: the| some)? numbers|numbers|"
         r"number (?:everything|them|all(?: of)?(?: the)?(?: \w+)?|(?:the|every) [\w ]+?))(?: (?:on|for|at) .+)?") or m(r".*\bnumber everything"):
        return act("show_numbers", "Numbering")
    if m(r"(?:show|list|number)(?: me)?(?: my| the)? (?:chats|conversations|dms)"):
        return act("show_numbers", "Numbering chats", rows=True)
    if m(r"(?:hide|remove|clear)(?: all)?(?: of)?(?: the)? numbers"):
        return act("hide_numbers", "Hiding")
    if x := m(rf"(?:(?:open|click|tap|select|go to)(?: on)? )?(?:the )?{ORDINAL} {LIST_WORDS}(?: (?:in|on) (?:the )?list)?"):
        return act("open_row", "Opening", n=ordinal(x[1]))

    if x := m(r"(?:open|go to|show)(?: up)? (?:the |my )?(?:chat|conversation|dm)s? (?:with|of) (.+)") or \
            m(r"(?:open|go to)(?: up)? (.+?)(?:'s)? (?:chat|conversation|dm)"):
        if x[1] not in ("the", "a", "my", "this", "that", "new"):
            return act("click", f"Opening {x[1]}", target=x[1])

    # study
    if x := m(r"(?:teach me|help me study|study)(?: about)? (?!for \d|timer$|mode$)(.+)") or m(r"explain (?:the topic )?(.+?) to me like a teacher"):
        return act("teach", "Preparing a lesson", topic=x[1])
    if x := m(r"(?:make|create)(?: me)? (?:study )?notes(?: (?:on|about|from|for) (.+))?"):
        return act("study_notes", "Writing notes", topic=x[1] or "")
    if x := m(r"(?:quiz|test) me(?: (?:on|about|from) (.+))?"):
        return act("quiz", "Writing questions", topic=x[1] or "")
    if x := m(r"(?:make|create)(?: me)?(?: some)? flash ?cards(?: (?:on|about|from|for) (.+))?"):
        return act("make_cards", "Making cards", topic=x[1] or "")
    if m(r"(?:review|practice|show)(?: my| the)? flash ?cards"):
        return act("review", "Reviewing")
    if m(r"(?:stop|end|quit|exit|close)(?: the)? (?:quiz|review|studying|flash ?cards)"):
        return act("stop_quiz", "Stopping")

    # clipboard
    what = r"(?:(?:my |the )?clipboard|what i copied|the copied text|this text)"
    if x := m(rf"translate {what} (?:to|into) (\w+)"):
        return act("transform_clipboard", "Translating", how=f"Translate the text into {x[1].title()}.")
    if x := m(rf"(?:rewrite|rephrase) {what}(?: (?:to be|to sound|as|in a) (.+))?") or m(rf"make {what} (?:sound )?(more \w+|polite|formal|casual|shorter)"):
        return act("transform_clipboard", "Rewriting", how=f"Rewrite the text to be {x[1] or 'clearer'}, keeping its meaning.")
    if m(rf"(?:fix|correct)(?: the)? (?:grammar|spelling)(?: (?:of|in) {what})?"):
        return act("transform_clipboard", "Fixing", how="Fix grammar and spelling only.")
    if m(rf"summari[sz]e {what}"):
        return act("transform_clipboard", "Summarizing", how="Summarize the text in a few lines.")
    if x := m(r"(?:minimi[sz]e|hide) (notepad|spotify|chrome|edge|terminal|explorer|discord|whatsapp)"):
        return act("window", f"Minimize {x[1]}", op="minimize", name=x[1])

    # follow-ups, undo, help, aliases, dictation, currency
    if x := re.fullmatch(r"when(?:ever)? i say (.+?)(?:,| then| you should| do) (.+)", t):
        command = body[x.start(2):x.end(2)]
        return act("alias", "Saving alias", phrase=x[1].strip(" \"'"), command=re.sub(r"^(?:do |to )", "", command, flags=re.I))
    if x := m(r"(?:forget|delete|remove) (?:the )?alias (.+)"):
        return act("alias", "Forgetting alias", phrase=x[1], command="")
    if m(r"(?:show|list)(?: me)?(?: my| the)? aliases"):
        return act("aliases", "Aliases")
    if m(r"close (?:it|that)(?: again)?"):
        return act("close_it", "Closing it")
    if m(r"undo(?: that| it| the last (?:one|action|thing))?"):
        return act("undo", "Undoing")
    if m(r"(?:show |open )?(?:me )?(?:my |the )?(?:action )?history|what did you (?:just )?do"):
        return act("history", "History")
    if m(r"(?:what can (?:you|i) (?:do|say)|help|show (?:me )?(?:the )?commands)"):
        return act("help", "Help")
    if x := m(r"(start|begin|stop|end|exit|close|turn off|turn on)(?: the)? (?:dictation(?: mode)?|dictating)|dictation mode(?: (on|off))?"):
        return act("dictation", "Dictation", on=not ((x[1] or "") in ("stop", "end", "exit", "close", "turn off") or x[2] == "off"))
    if money := parse_money(t):
        return act("currency", "Converting", amount=money[0], source=money[1], target=money[2])
    if m(r"(?:see|look at) (?:the|my|this) screen"):
        return act("explain_screen", "Looking")

    # khata and budget
    if x := m(rf"(?:khata[:,]? )?(?:i )?(?:spent|paid) {MONEY} (?:on|for) (.+)") or m(rf"(?:add )?(?:an )?expense (?:of )?{MONEY}(?: (?:on|for) (.+))?"):
        return act("khata_add", "Khata", kind="spent", amount=x[1], what=x[2] or "")
    if x := m(rf"i borrowed {MONEY} from (\w+)"):
        return act("khata_add", "Khata", kind="borrowed", who=x[2], amount=x[1])
    if x := m(rf"i bought (.+?) for {MONEY}"):
        return act("khata_add", "Khata", kind="spent", amount=x[2], what=x[1])
    if m(r"who owes me(?: money)?|how much do i owe"):
        return act("khata_show", "Khata")
    if x := m(rf"(?:khata[:,]? )?(\w+) (?:owes me|borrowed|took|owes) {MONEY}(?: from me)?(?: (?:for|on) .+)?") or \
            m(rf"(?:i )?(?:lent|gave) (\w+) {MONEY}(?: .+)?"):
        if x[1] != "i":
            return act("khata_add", "Khata", kind="lent", who=x[1], amount=x[2])
    if x := m(rf"(?:khata[:,]? )?i (?:owe|borrowed)(?: from)? (\w+) {MONEY}") or m(rf"(\w+) lent me {MONEY}"):
        return act("khata_add", "Khata", kind="borrowed", who=x[1], amount=x[2])
    if x := m(rf"(\w+) (?:paid|gave|returned)(?: me)?(?: back)? {MONEY}(?: back)?"):
        if x[1] != "i":
            return act("khata_add", "Khata", kind="got", who=x[1], amount=x[2])
    if x := m(rf"i paid (?:back )?(\w+) {MONEY}(?: back)?"):
        return act("khata_add", "Khata", kind="paid", who=x[1], amount=x[2])
    if x := m(rf"(?:set )?(?:my |the )?(?:monthly )?budget (?:to |is |of )?{MONEY}"):
        return act("khata_budget", "Budget", amount=x[1])
    if m(r"(?:show |open )?(?:me )?(?:my |the )?khata|how much (?:have i|did i) spen[dt](?: (?:this month|today|so far))?|(?:show )?(?:my )?(?:budget|expenses)"):
        return act("khata_show", "Khata")
    if x := m(r"(?:what|how much) does (\w+) owe(?: me)?|(?:show )?(\w+)'s khata|how much do i owe (\w+)"):
        return act("khata_show", "Khata", who=next(g for g in x.groups() if g))
    if m(r"(?:undo|remove|delete) (?:the )?last khata(?: entry)?"):
        return act("khata_undo", "Removing khata entry")

    # reminders, timers, alarms
    if x := m(r"(?:set )?(\d+) (second|minute|hour)s? timer"):
        return act("remind", "Setting timer", text=f"in {x[1]} {x[2]}s", kind="timer")
    if m(r"(?:show|list|what are)(?: me)?(?: my| the)? (?:reminders|timers|alarms)|(?:what|any) (?:reminders|alarms)(?: do i have)?"):
        return act("reminders", "Reminders")
    if x := m(r"(?:cancel|delete|clear|remove|turn off)( all)?(?: of)?(?: my| the)?( all)?(?: of)?(?: my)? (reminder|timer|alarm)(s)?(?: (?:for|at) .+)?"):
        return act("reminders", "Cancelling", cancel=x[3], every=bool(x[1] or x[2] or x[4]))
    if x := m(r"(?:set|start|create|put)(?: a| an)?(?: study| work| break| quick| tea| egg| gym| nap)? (timer|alarm)(?: for| of)? (.+)") or m(r"(timer|alarm) (?:for )?(.+)"):
        rest = spoken(orig(x, 2))
        if re.fullmatch(rf"(?:{NUM} {UNIT}(?: and |,? )?)+", rest, re.I):
            rest = "in " + rest
        elif x[1] == "alarm" and re.match(r"\d", rest):
            rest = "at " + rest
        return act("remind", f"Setting {x[1]}", text=rest, kind=x[1])
    if x := m(r"(?:set a reminder|remind me)(?: to| that| about)? (.+)") or m(r"(?:set a reminder|remind me) (.+)"):
        return act("remind", "Setting reminder", text=body[t.index("remind") + len("remind me " if "remind me" in t else "reminder "):])

    # notes and to-dos
    if x := m(r"(?:add|put)(?: in| to)? (?:my |the )?to ?-?do(?: list)?[:,]? (.+)") or m(r"(?:add|put) (.+?) (?:in|on|into) (?:my |the )?to ?-?do(?: list)?") or m(r"to ?-?do: (.+)"):
        return act("note", "Saving to-do", text=orig(x, 1), kind="todo")
    if m(r"(?:(?:show|read|open)(?: me)?(?: my| the)? |my )to ?-?do(?: list)?(?: to me)?"):
        return act("notes", "Reading", kind="todo")
    if x := m(r"(?:(?:take|make) (?:a )?note[:,]|write (?:a )?note[:,]|write down) (.+)") or m(r"(?:take a |make a |add a |new )?(?:voice )?note[:,]?(?: that| saying| down)? (.+)") or m(r"note (?:this )?down[:,]? (.+)"):
        return act("note", "Saving note", text=orig(x, 1))
    if x := m(r"add (.+?) to (?:my |the )?(?:to ?-?do(?: list)?|task list|tasks)") or m(r"(?:new |add a )(?:to ?-?do|task)[:,]? (.+)"):
        return act("note", "Saving to-do", text=orig(x, 1), kind="todo")
    if x := m(r"(?:show|read|list)(?: me)?(?: my| the)? (notes|to ?-?dos?|to ?-?do list|tasks)|what(?:'s| is) (?:on )?my (to ?-?do list|tasks)"):
        word = x[1] or x[2]
        return act("notes", "Reading", kind="note" if word == "notes" else "todo")
    if x := m(r"(?:mark|complete|finish|check off|tick off)(?: the)?(?: to ?-?do| task)? (?:number )?(.+?)(?: as)?(?: done| complete)?"):
        if re.search(r"to ?-?do|task|done|complete", t):
            return act("note_done", "Done", which=x[1])

    # prices
    site = r"(?:daraz|hamrobazaar|hamro bazaar|hamro bazar)"
    if x := (m(rf"(?:check|compare|find|get|search)(?: me)?(?: the)? prices? (?:of|for) (.+?)(?: (?:on|in|at) ({site}))?") or
             m(rf"(?:how much is|what(?:'s| is) the price of|price of|price check(?: for)?) (?:a |an |the )?(.+?)(?: (?:on|in|at) ({site}))?") or
             m(rf"(?:search|find|check) ({site}) for (.+)")):
        first, second = x[1], x[2] if len(x.groups()) > 1 else None
        if first and re.fullmatch(site, first):
            first, second = second, first
        where = (second or "").replace(" ", "").replace("bazar", "bazaar") if second else ""
        if first not in ("it", "this", "that", "left", "this one") and not first.startswith(("my ", "battery", "fare ")) and "%" not in first:
            return act("price_check", f"Checking prices", query=first, site=where)
    if x := m(rf"open (?:the )?{ORDINAL} (?:one|link|result|file|listing)") or m(r"open (?:number|result|link) (\d)"):
        return act("open_result", "Opening", n=ordinal(x[1]))

    # mail
    mail = r"(?:e-?mails?|mail|gmail|inbox)"
    if x := m(rf"(?:what(?:'s| is)|find|get|copy|read|show)(?: me)?(?: my| the)?(?: latest| last| new)? (?:otp|one[- ]time (?:code|password)|verification code)(?: from (.+?))?"):
        return act("mail_code", "Looking for the code", sender=x[1] or "")
    if x := m(rf"(?:search|check) (?:my )?{mail} for (.+)") or m(rf"find (?:the |my )?(receipts?|invoices?)(?: (?:from|for) (.+?))?(?: in (?:my )?{mail})?"):
        query = x[1] if x[1] not in ("receipt", "receipts", "invoice", "invoices") else f"(receipt OR invoice OR payment) {x[2] or ''}"
        return act("mail_search", "Searching mail", query=query.strip())
    if x := m(rf"(?:draft|write)(?: a| an)? (?:reply|{mail}) to (?:the {mail} from )?(.+?) (?:saying|that|to say) (.+)") or \
            m(rf"reply to (?:the )?{mail} from (.+?) (?:saying|that|to say) (.+)"):
        return act("mail_draft", "Drafting", to=x[1], gist=orig(x, 2))
    if m(rf"(?:check|triage|summari[sz]e|read|show)(?: me)?(?: my| the)?(?: unread| new)? {mail}|(?:any )?(?:new|unread) {mail}"):
        return act("mail_triage", "Reading mail")
    if m(r"(?:check|summari[sz]e|read|show)(?: me)?(?: my| the)? unread(?: messages| chats| dms)?|(?:any )?(?:new|unread) (?:messages|chats|dms)"):
        return act("unread_chats", "Reading unread")

    # research
    if m(r"(?:summari[sz]e|research) (?:this|the) (?:page|tab|article|website)"):
        return act("research", "Reading the page", scope="page")
    if m(r"(?:compare|research|summari[sz]e) (?:these|my|the|all(?: the| my)?) tabs"):
        return act("research", "Comparing tabs", scope="tabs")

    # screen
    if m(r"(?:explain|describe) (?:this|my|the) screen(?:shot)?|what(?:'s| is) on (?:my |the )?screen|what am i looking at|explain this"):
        return act("explain_screen", "Looking")
    if m(r"(?:copy (?:all )?(?:the )?text (?:on|from) (?:my |the |this )?(?:screen|window|image)|ocr (?:this|the screen)|copy (?:the )?screen text)"):
        return act("copy_text", "Reading text")
    if m(r"screenshot this|(?:take (?:a )?)?screen ?shot(?: (?:and )?copy(?: it)?(?: to (?:the )?clipboard)?)?"):
        return act("screenshot", "Screenshot")

    # system
    if x := m(r"(?:(?:set|change|put|increase|decrease|reduce|lower) )?(?:the )?brightness (?:to |at )?(\d{1,3}) ?(?:%|percent)?"):
        return act("brightness", "Brightness", level=int(x[1]))
    if x := m(r"(?:turn (?:the )?)?brightness (up|down)|(increase|decrease|lower|raise|dim)(?: the)? (?:screen )?brightness"):
        down = (x[1] or x[2]) in ("down", "decrease", "lower", "dim")
        return act("brightness", "Brightness", step=-15 if down else 15)
    if m(r"(?:what(?:'s| is)|tell me) (?:the )?(?:time|date|day)(?: now| today)?|what(?:'s| is) today(?:'s)? (?:date|day)|what day is (?:it|today)|what time is it"):
        return act("clock", "Time")
    if m(r"(?:what(?:'s| is) (?:my |the )?)?battery(?: level| status| percentage)?|how much (?:battery|charge)(?: is left| do i have)?|how much is the battery|check (?:my |the )?battery"):
        return act("battery", "Battery")
    if x := m(rf"open (?:the )?({'|'.join(map(re.escape, PAGES))}) settings"):
        return act("settings_page", "Settings", page=x[1])
    if m(r"(?:put (?:the |my )?(?:pc|laptop|computer) to sleep|sleep (?:the |my )?(?:pc|laptop|computer))"):
        return act("sleep", "Sleep", confirm=True)
    if m(r"empty (?:the )?(?:recycle bin|trash)"):
        return act("empty_bin", "Permanently delete everything in the recycle bin", confirm=True)
    if m(r"(?:why is )?(?:my |the )?(?:pc|laptop|computer) (?:is )?(?:so )?(?:slow|lagging|laggy)|(?:diagnose|check) (?:the )?lag|what(?:'s| is) slowing (?:down )?(?:my |the )?(?:pc|laptop|computer)"):
        return act("diagnose", "Checking the laptop")

    # files
    folders = "|".join(FOLDERS)
    if x := m(rf"(?:show|list|what(?:'s| is) in|browse)(?: me)?(?: my| the)? ({folders})(?: folder)?") or m(rf"open (?:my |the )?({folders}) folder"):
        return act("browse", "Looking", where=x[1])
    if x := m(rf"(?:find|search for|locate) (?:the |my |a )?file (?:called |named )?(.+?)(?: in (?:my |the )?({folders}))?") or \
            m(rf"(?:find|search for|locate) (.+?) in (?:my |the )?({folders})"):
        return act("find_file", "Searching files", query=x[1], where=x[2] or "")

    # forms
    if x := m(r"fill (?:in |out )?(?:this |the )?form(?: with (.+))?"):
        extra = {}
        for part in re.split(r",| and ", orig(x, 1) if x[1] else ""):
            if found := re.fullmatch(r"\s*([\w -]+?) (?:is )?(\S.*)", part.strip()):
                if key := field_for(found[1]):
                    extra[key] = found[2]
        return act("fill_form", "Filling the form", extra=extra)

    # Spotify
    if m(r"what(?:'s| is) (?:this song|playing)|which song is (?:this|playing)|what song is (?:this|playing)"):
        return act("now_playing", "Checking")
    if m(r"(?:turn (?:on |off )?|toggle )?shuffle(?: on| off)?"):
        return act("spotify_key", "Shuffle", keys="ctrl+s", label="Shuffle toggled")
    if m(r"(?:like|save) (?:this|the current) song"):
        return act("spotify_key", "Liking", keys="alt+shift+b", label="Liked")
    if x := m(r"play (?:me )?(.+?) (?:on|in) spotify") or m(r"spotify play (.+)") or m(r"play (?:the )?song (.+)"):
        return act("spotify_play", "Spotify", query=x[1])
    if x := m(r"play (?:me )?(.+)"):
        if x[1] not in NOT_SONG and not re.search(r"youtube|video|\bon\b|\bit\b|(?:first|second|third|last|this|that|\d+(?:st|nd|rd|th)) (?:one|1)\b|next|previous|playlist$", x[1]):
            return act("play", "Playing", query=x[1])

    # routines
    if x := m(r"save (?:that|this|the last (\d+|two|three|four|five) (?:commands|steps)) as (?:a |my )?(.+?)(?: routine)?"):
        if x[1] or "routine" in t:
            count = 1 if not x[1] else int(x[1]) if x[1].isdigit() else ordinal(x[1])
            return act("save_routine", "Saving routine", name=x[2].replace("routine", "").strip(), count=count)
    if x := m(r"(?:run|start|do) (?:my |the )?(.+?) routine"):
        return act("run_routine", "Running routine", name=x[1])
    if m(r"(?:show|list)(?: me)?(?: my| the)? routines"):
        return act("routines", "Routines")
    return None


def picked_number(said):
    """'7', 'number seven', 'click on 12', 'open three' -> the number, else None."""
    m = re.fullmatch(r"(?:(?:click|open|tap|select|choose)(?: on)? )?(?:number )?(\d{1,4}|[a-z]+)", said)
    if not m:       # grid numbers run into the hundreds: "three hundred and five"
        x = re.fullmatch(r"(?:(?:click|open|tap|select|choose)(?: on)? )?(?:number )?(\w+) hundred(?: and)?(?: ([\w -]+))?", said)
        if not x or x[1] not in NUMBERS:
            return None
        rest = digits(x[2] or "0")
        return NUMBERS[x[1]] * 100 + int(rest) if rest.isdigit() and int(rest) < 100 else None
    return int(m[1]) if m[1].isdigit() else NUMBERS.get(m[1]) or None


def from_label(label, text):
    """The model is confident about the intent but no phrase matched: pull out what's needed, or None."""
    t = text.lower()
    if label == "set_reminder" and when(text)[0] and not re.match(r"(?:cancel|delete|remove|stop|turn off|don'?t)\b", t):
        kind = "timer" if "timer" in t else "alarm" if "alarm" in t or "wake me" in t else "reminder"
        rest = re.sub(r"^.*?\b(?:remind me|timer|alarm|reminder|wake me up|wake me)\b ?", "", text, flags=re.I)
        return act("remind", f"Setting {kind}", text=rest, kind=kind)
    if label == "note_todo":
        kind = "todo" if re.search(r"to ?-?do|task", t) else "note"
        found = re.search(r"(?:note|write down|jot down|remember that|to ?-?do|task)[:,]? (?:that )?(.+)", text, re.I)
        return act("note", f"Saving {kind}", text=found[1], kind=kind) if found and not re.match(r"list\b", found[1], re.I) else None
    if label == "price_check":
        found = re.search(r"(?:price|cost)s? (?:of|for) (?:a |an |the )?(.+)|how much (?:is|does|for) (?:a |an |the )?(.+?)(?: cost)?$", text, re.I)
        return act("price_check", "Checking prices", query=found[1] or found[2]) if found else None
    if label == "translate_clipboard":
        found = re.search(r"(?:to|into) (\w+)$", t)
        return act("transform_clipboard", "Translating", how=f"Translate the text into {(found[1] if found else 'English').title()}.")
    if label == "screenshot_ocr":
        if "copy" in t and not re.search(r"screen|image|window|page", t):
            return None
        return act("copy_text", "Reading text") if "copy" in t else act("explain_screen", "Looking")
    if label == "form_fill" and "form" in t:
        return act("fill_form", "Filling the form")
    return None
