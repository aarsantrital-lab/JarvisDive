# JARVIS commands and features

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

## Memory and soul
`memory.md` holds facts about you and `soul.md` sets how JARVIS talks (copy `soul.example.md`); both stay on your computer and out of git. Both are sent to the AI model with questions, so keep secrets out. Say "remember that ...", "what do you know about me" or "forget about ..." (only removes things you told it by voice).

Put `name:` and `city:` in `config/settings.yaml` for greetings and weather.

## The island
Rest the pointer on the notch to open it: timers (pause, +1 minute, cancel), stopwatch, pomodoro, music (previous, play, next) and
Mic, Today, Settings and Type buttons. It stays click-through until it opens.

## Handy
- check my internet / am i online: says whether Wi-Fi, DNS or the speech server is the problem
- copy that answer
- move this to the other screen
- mute / unmute, max volume, half volume, brightness all the way down
- open my latest download (programs are only shown, never run)
- what day is 5 march / what's tomorrow's date
- copy everything, duplicate this tab, go to the address bar, find in page, delete the last word
- reset zoom, open the run dialog, read my screen, what did i do today
- show the island / restart jarvis

## When nothing matches
Exact rules, then sound-alike matching ("Did you mean ...?"), then the local clause model, then the planner with the
screen in view, then numbered choices. Every command that reaches the choices is saved to data\rejected.jsonl.
- show rejected commands
- show numbers / show grid, then a number. "zoom 245" splits that grid cell into nine. "double click 245" works too
- drag 3 to 12 (numbers from either overlay)

## Teach it a spot
Put the mouse on something and say "this is the upload button" or "remember this as upload spot". Then "click upload spot".
It checks the app and site first, and falls back to the normal search when they differ.
- show taught targets / forget the spot called upload spot

## Tools
- what color is this, then point elsewhere and say "contrast"
- regex for nepali phone numbers / test it with 9841234567
- command to kill port 3000 (shown first, runs only if you choose it)
- watch the jarvis log / watch log server / stop watching the log
- what's my cpu temperature (warnings for low battery, charger and sustained heat are automatic)
- set chrome volume to 30 / mute discord / youtube volume to 40 / youtube volume down
- save this layout as work / restore the work layout / list layouts
- if i say focus time then open notepad / list my custom commands
- create a routine called morning: open chrome then open spotify / run my morning routine
- organize my downloads / sort out the desktop by date (lists first; "undo" puts them back)

## Writing, reading and the screen
- dictation takes "comma", "question mark", "new line", "scratch that"
- start a voice note ... stop taking notes (saved in Documents\JARVIS notes; use hands-free for long ones)
- translate this to nepali / how do you say good morning in japanese
- review this code (suggestions only)
- look up the person Alan Turing
- jump to where they say gradient descent (YouTube videos with captions)
- extract the table from this page (CSV in Documents\JARVIS exports)
- read my notifications
- extend the display / duplicate the screen / second screen only (asks first)
- list bluetooth devices

## The planner loop
With a brain set in .env, a request no phrase matches is done step by step: it reads the window, acts, checks the
result and reports. It asks in the notch before sending, deleting, submitting, paying or shutting down. Moving the
mouse pauses it, and Esc pressed twice stops it.
