"""How well does the router understand the many ways of asking? `python tests/router_eval.py` (offline),
`--planner` also sends the unmatched ones to the real planner model."""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import config
from jarvis.adapters.base import Chain
from jarvis.planner import Planner
from jarvis.router import Router
from jarvis.segment import split

APPS = ["notepad", "paint", "calculator", "spotify", "discord", "antigravity", "visual studio code", "brave", "google chrome",
        "microsoft edge", "terminal", "file explorer", "word", "excel", "whatsapp", "camera", "clock", "photos"]

# utterance -> expected action(s), "|" separates acceptable ones, "," separates steps of one utterance
CORPUS = """
open notepad > open
open note pad > open
can you open up notepad for me please > open
launch paint > open
i want to open spotify > open
fire up antigravity > open
open you tube > open
open instagram > open
go to samplesite.com > open_url
open samplesite dot com > open_url
open notepad and spotify > open,open
open notepad and type hello world > open,type_text
close this tab > close_tab
close the current tab > close_tab
close the 2nd duplicate tab > close_tab
close tab 3 > close_tab
close this window > close_window
close notepad > close_app
quit spotify > close_app
click on the first tab > switch_tab
third tab > switch_tab
go to the last tab > switch_tab
switch to the youtube tab > switch_tab
next tab > press_key
previous tab > press_key
new tab > press_key
reopen the closed tab > press_key
refresh the page > press_key
reload > press_key
go back > press_key
go forward > press_key
zoom in > press_key
zoom out a bit > press_key
copy that > press_key
paste > press_key
select all > press_key
press control shift t > press_key
press enter > press_key
F fullscreen > press_key
make it full screen > press_key
open a new incognito window > press_key
open task manager > press_key
scroll down > scroll
scroll a bit up > scroll
go to the bottom of the page > scroll
scroll to the top > scroll
click on the first video > open_item
play the second video > open_item
open the first result > open_item
click the first reel > open_item
watch the third short > open_item
click on the first post > open_item
open the first email > open_item
click the last link > open_item
click on subscribe > click
click the subscribe button > click
right click on the file > click
double click the folder > click
hover over the profile picture > hover
click on sam > click
show numbers > show_numbers
show chats > show_numbers
open the first chat > open_row
open the chat with Alex > click
switch to notepad > focus
go to spotify > focus|open
bring up discord > focus|open
maximize this window > window
minimize this > window
minimize everything > window
minimize everything else > window
snap this window to the left > window
put this on the right side > window
restore the window > window
switch window > window
show desktop > window
minimize notepad > window
save this > save_file
save it as physics notes > save_file
save this file as essay in documents > save_file
draw a circle > draw
draw me a house > draw
draw a smiley face in paint > draw
draw a cat > draw
write hello in paint > draw_text
run git status in terminal > terminal
run ipconfig > terminal
execute dir in powershell > terminal
open terminal in downloads > open_terminal
open downloads > open_folder
open my documents folder > open_folder
show my downloads > browse
find file resume > find_file
search for bijan bowen > search_web
google the weather in kathmandu > search_web
search youtube for lofi beats > search_web
search for python tutorials on youtube > search_web
play lofi beats on youtube > youtube_play
what's bijan bowen's latest video > latest_video
play sailor song on spotify > spotify_play
play one dance > play
pause the music > media
pause > media
next song > media
previous track > media
resume > media|pomodoro
what's playing > now_playing
set volume to 30 percent > volume
volume thirty percent > volume
turn the volume up > media
make it louder > media
set brightness to 40% > brightness
increase brightness > brightness
open settings > open_settings
open bluetooth settings > settings_page
open search > open_search
shut down the pc > shutdown
restart my laptop > restart
lock the computer > lock
empty the recycle bin > empty_bin
take a screenshot > screenshot
what time is it > clock
what is 12 times 12 > calculate
whats 15 percent of 2400 > calculate
5 km to miles > calculate
square root of 144 > calculate
save this slide to my notes > screen_note
take notes from this page > screen_note
open chatgpt > open
open google classroom > open
how much battery do i have > battery
why is my laptop so slow > diagnose
type I will be there at 5 and bring snacks > type_text
write dear sir, I am unable to attend > type_text
delete everything > clear_text
undo that > undo
turn it down > media
skip this song > media
mute > media
stop > cancel
never mind > cancel
umm idk > ignore
let me think > ignore
thank you > ignore
hello jarvis > greet
what can you do > help
show history > history
start a pomodoro > pomodoro
start a pomo doro > pomodoro
start a 50 10 pomodoro > pomodoro
set a pomodoro for 30 minutes > pomodoro
let's focus > pomodoro
pause the timer > pomodoro|media
pause the pomodoro > pomodoro
skip the break > pomodoro
stop the pomodoro > pomodoro
how much time is left > pomodoro
open study hub > study_hub
ask chatgpt how mitosis works > prompt_ai
tell antigravity to add tests and fix the bug > prompt_ai
save a screenshot > save_screenshot
make a folder called physics in documents > new_folder
start a physics pomodoro > pomodoro
start a pomodoro for chemistry > pomodoro
make a study plan for physics > study_plan
save this page for later > read_later
show my reading list > reading_list
show clipboard history > clipboard_history
paste item 3 > clip_pick
put notepad and youtube side by side > side_by_side
close this window > close_window
my physics exam is on 5 march > add_exam
add a maths exam on next friday > add_exam
when is my physics exam > exams
show my exams > exams
how much did i study today > study_stats
what's my study streak > study_stats
define entropy > define
what does ubiquitous mean > define
what is photosynthesis > answer_question
how does a transistor work > answer_question
who invented the telephone > answer_question
explain newton's third law > answer_question
tell me a joke > answer_question
teach me the water cycle > teach
quiz me on this page > quiz
make flashcards about the french revolution > make_cards
review flashcards > review
explain this selection > selection
translate the selected text to nepali > selection
read that aloud > read_aloud
stop reading > stop_reading
explain my screen > explain_screen
what am i looking at > explain_screen
copy the text on my screen > copy_text
summarize this page > research
compare these tabs > research
fill this form > fill_form
set a timer for five minutes > remind
set a timer for 10 minutes > remind
remind me to call mom at 6 pm > remind
set an alarm for 6:30 am > remind
show my reminders > reminders
cancel all timers > reminders
take a note buy milk > note
add revise chapter three to my to do list > note
show my to do list > notes
i spent 300 on lunch > khata_add
ram owes me 500 > khata_add
how much did i spend this month > khata_show
price of wireless mouse on daraz > price_check
how much is an iphone 15 > price_check
check my email > mail_triage
summarize my unread messages > unread_chats
convert 100 dollars to rupees > currency
translate my clipboard to nepali > transform_clipboard
start dictation > dictation
find the word mitochondria on this page > find_on_page
open the pomodoro > pomodoro
pomodoro status > pomodoro
could you please start a focus session > pomodoro
i need to study, start a timer for 25 minutes > remind|pomodoro,remind|pomodoro
go to instagram and click on the first reel > open|focus,open_item
open youtube, search Bijan Bowen, latest video? > open,search_web,latest_video
message sam that I will be late > plan
reply something nice to Sam > plan
can you help me find where the settings button is > plan|click
increase the font size in this document > press_key|plan
i'm bored, play something good > ignore|plan,play
put my laptop to sleep > sleep
my english test is in 10 days > add_exam
how many days until my exam > exams
what does this error mean > explain_screen|answer_question|plan
close all tabs > close_window
switch to vs code > focus
open the second link > open_item
read the selected text > read_aloud
make my screen brighter > brightness|plan
whats the capital of japan > answer_question
set volume to fifty > volume
save it to my desktop as todo > save_file
draw a tomato > draw
note to self call the dentist > note
pay back ram 200 > khata_add|plan
"""


def cases():
    for line in CORPUS.strip().splitlines():
        said, _, want = line.rpartition(" > ")
        yield said, [w.split("|") for w in want.split(",")]


def main(use_planner):
    model = Chain("intent")
    sites = config.load("settings")["sites"]
    planner = Planner(Chain("planner"), sites) if use_planner else None
    router = Router(lambda t: model.call("classify", t), config.load("settings")["thresholds"], lambda: True,
                    lambda: [*sites, *config.load("settings")["apps"], *APPS])
    wrong, planned, total = [], [], 0
    for said, want in cases():
        total += 1
        clauses = [c for part in split(said) for c in router.expand(part)]
        got = []
        for clause in clauses:
            route = router.route(clause)
            action = route.action if route.kind == "act" else route.kind
            if route.kind == "ask" and route.action == "" and route.options:
                action = "ask"
            got.append(action)
        if "plan" in got:
            planned.append(said)
            if planner:
                try:
                    kind, value = planner.plan(said, {"app": "msedge.exe", "title": "YouTube", "controls": []})
                    got = [a for a, _ in value] if kind == "steps" else [{"none": "ignore", "ask": "ask"}[kind]]
                except Exception as e:
                    got = [f"error {type(e).__name__}: {str(e)[:60]}"]
                time.sleep(2.5)
            else:
                continue
        if len(got) != len(want) or any(g not in w for g, w in zip(got, want)):
            wrong.append((said, got, want))
    solved = total - len(wrong) - (0 if planner else len(planned))
    print(f"{solved}/{total} right" + ("" if planner else " by rules and the local model") + f"; {len(planned)} need the planner")
    for said, got, want in wrong:
        print(f"  WRONG {said!r}: {got} (wanted {want})")
    if not planner:
        for said in planned:
            print(f"  plan  {said!r}")


if __name__ == "__main__":
    main("--planner" in sys.argv)
