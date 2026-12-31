# JARVIS

A Windows 10 voice assistant for daily use and study. Say **"hey jarvis"**, then talk normally. It acts clause by clause,
checks what happened on screen, and asks before anything it can't take back.

## Start
1. Double-click `start.cmd` (the first run creates `.venv` and installs `requirements.txt`).
2. Paste your keys in the setup window, watch the mic bar move, say "hey jarvis".
3. Tray icon: Spotlight, Study hub, Pomodoro, Settings, Tools, mic mute, health check, start with Windows, quit.

Keys live in `.env`: `DEEPGRAM_API_KEY` (voice), `GEMINI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` / `FREELLMAPI_API_KEY` (planner),
`HAI_API_KEY` (screen vision), `GMAIL_ADDRESS` + `GMAIL_APP_PASSWORD` (mail). Without Deepgram, typing still works.

| Hotkey | |
|---|---|
| Ctrl+Alt+Space | Spotlight |
| Ctrl+Alt+X | stop everything |
| Ctrl+Alt+M | mute the mic |

## What to say

**Windows and apps.** open notepad and spotify · switch to antigravity · maximize this · snap left · minimize everything else ·
close notepad · open downloads folder

**Tabs.** third tab · close this tab · close tab 3 · close the 2nd duplicate tab · reopen the closed tab · next tab

**By position.** click the first video · play the second reel · open the third result · click the last link · the first post ·
open the first chat

**When you can't say a name.** show numbers, then "seven" · show chats, then "two" · "open the chat with Sam"

**Screen and keyboard.** click the subscribe button · type … · scroll to the bottom · copy · paste · zoom in ·
find "mitochondria" on this page · delete everything

**Files.** save this · save it as essay in documents (never overwrites without a new name) · make a folder called Physics ·
save a screenshot. If an app asks "save changes?" on closing, JARVIS reads you its buttons.

**Paint.** draw a house · draw a cat · draw a water molecule · write "hello class" in paint · clear the canvas

**Terminal.** run git status · execute dir in powershell · open terminal in downloads.
Read-only commands run at once; everything else waits for your yes.

**Web and media.** open youtube, search Bijan Bowen, latest video? · play lofi on youtube · play One Dance on spotify ·
price of wireless mouse on Daraz · summarize this page · compare these tabs · set volume to 30%

**Everyday.** set a timer for five minutes · remind me to call mom at 6 pm · take a note … · add … to my to-do list ·
I spent 300 on lunch · Ram owes me 500 · what's 15% of 2400 · convert 100 dollars to rupees · why is my laptop slow

**Study.** start a pomodoro (or "a 50 10 pomodoro") · open study hub · my physics exam is on 5 March · how much did I study ·
what is osmosis · define entropy · explain this selection · read that aloud · save this slide to my notes ·
teach me … · quiz me on this page · make flashcards about … · review flashcards

**AI tools.** ask chatgpt how mitosis works · tell antigravity to add tests (typed as a draft; say "send" to submit)

**Plan and keep.** make a study plan for physics · start a physics pomodoro · save this page for later · show my reading list ·
show clipboard history · paste item 2 · put notepad and youtube side by side

**Your own.** when I say work time, open notepad and open spotify · save the last 3 commands as study routine

**Follow-ups.** close it · undo that · again · no wait, tomorrow · stop

"what can you do" shows this list on screen.

## Daily-life tools
Weather and news, today's Nepali date (and AD/BS conversion), world clock, Wikipedia, shopping list, habit streaks,
journal, water/eye/posture reminders, bill split and tip, loan EMI, QR codes, passwords, speed test, pixel colour,
stopwatch, countdowns, coin and dice. All free. The Tools page in Settings lists them with what to say.

## Your day
"open my planner" (or tray > Today) shows the clock and Nepali date, live timers, alarms, reminders, to-dos, notes,
shopping and what's coming up. A running timer counts down in the notch; when it rings, say "stop" or "snooze".
Also: "alarm for 6 am on weekdays", "remind me every 30 minutes to stretch", "pause the music in 20 minutes",
"make it 10 minutes", "add 5 more minutes", "Ram's birthday is 5 March", "what's on today", "keep my screen on",
"turn off the screen", "windows dark mode", "shut down the pc in 30 minutes" (asks first).
In Spotlight: `5m` timer, `t milk` to-do, `r call mom at 6 pm` reminder, `n ...` note, `s ...` shopping, Ctrl+1..9 to run a row.

## Games
"play chess" plays on any site with a normal board, from the starting position, **only against a computer opponent**
(it refuses games against people). "play 2048" plays play2048.co and similar. "stop" ends either.

## Making it yours
Settings (tray, or "open jarvis settings") has themes (Jarvis, Tide, Iris, Rose, Amber, Fern, Christmas, Halloween,
Tihar, Pixel, or by season), dark/light, glass finish, five notch styles and six cursors. By voice: "christmas theme",
"light mode", "use the pill notch", "candy cane cursor", "make the cursor faster".

## Hands-free
Say **"hands free mode"** once; it stays on across restarts. JARVIS then listens without the wake word whenever nothing
else is playing sound. While a video or song plays, say "hey jarvis" first. "stop listening" turns it off.
Listening time is billed by Deepgram (about $0.46 an hour out of the free credit).

Also: "open the first chat" / "click on a chat" (Instagram unless another chat app is in front) · "go to messages" ·
"search for ..." (uses the page's own search box) · "bookmark this" · "save this video to watch later" ·
"scroll down a bit / a lot" · "close those" · "clear that word" while dictating.

"right click on ..." and "double click on ..." work too; said on their own they click where the pointer is.

JARVIS has its own pointer that stays on screen. It arcs to each target leaving a trail that fades, presses with rings,
shows chevrons when scrolling and a keycap for shortcuts. It is taken out of screenshots.

Ask any question out loud. Answers that may be out of date (news, latest releases, weather, scores) or that the model isn't
sure of are looked up on the web with Keenable (free, no key); sources appear under the answer.

## It asks first
Shutdown, restart, sleep, sending, deleting, submitting, buying, emptying the recycle bin, and terminal commands that change
anything. There is no default answer.

## Privacy
The wake word runs on the laptop. After it, audio goes to Deepgram, and window and tab titles are sent as vocabulary hints.
Commands the rules don't cover, and questions, go to the planner with the window title and control names. Screenshots go to
H Company only when a target can't be found by name or you ask about the screen. Passwords, API keys and one-time codes are
removed first.

## Files and development
`config/` settings, models, keyterms, profile (for form filling). `data/` log, history, notes, khata, study, reminders.
Add a model: one file in `jarvis/adapters/` and a line in `config/models.yaml`.

`.venv\Scripts\python -m pytest -q tests` runs the unit tests. `tests\router_eval.py` scores the router on 200+ phrasings.
`tests\live_*.py` drive the real desktop (only when the PC is idle; they refuse to touch windows that were already open).
`.venv\Scripts\python -m jarvis doctor` checks the setup.

## Memory and soul
`memory.md` holds facts about you and `soul.md` sets how JARVIS talks (copy `soul.example.md`); both stay on your computer and out of git. Both are sent to the AI model with questions, so keep secrets out. Say "remember that ...", "what do you know about me" or "forget about ..." (only removes things you told it by voice).

Put `name:` and `city:` in `config/settings.yaml` for greetings and weather.

## Contributing
Fork, make a branch, run `.venv\Scripts\python -m pytest -q tests`, and open a pull request. Keep keys, personal data and
anything from `data/` out of commits. Licensed under MIT.

