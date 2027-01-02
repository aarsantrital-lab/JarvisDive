"""Clauses (voice or typed) -> router -> one action worker. Stop and panic act immediately."""
import json
import logging
import queue
import re
import threading
import time

from . import config, fallback, router, winio
from .results import Result
from .segment import split

log = logging.getLogger("pipeline")
DECLINE = re.compile(r"(?:no|nope|nothing|none|no thanks|no thank you|thank you|thanks|okay|ok|don't|do not|don't save|leave it|skip)")
ANY = re.compile(r"(?:just )?click (?:on )?(?:it|one|any(?: of them| one)?)|any(?: one)?|either(?: one)?|(?:both|they) are the same.*")
UNFINISHED = re.compile(r"^(?!(?i:(?:(?:double|right)[- ]?)?(?:click|tap|press|hit)(?: on)?(?: the)? (?:like|about|a))$)(?!(?:[Ww]hat|[Ww]ho|[Ww]here|[Ww]hich|[Hh]ow)\b.*\b(?:for|about|to|of)$).*\b(?:[Ll]ike|[Ff]or|[Tt]he|(?<![Cc]trl )(?<![Cc]ontrol )a|[Aa]n|[Aa]nd|[Oo]f|[Aa]bout|[Cc]alled|[Tt]o)$")
HALF_ASKED = re.compile(r"(?i)\bthe \w+ of$")          # "what is the name of the spouse of"


# what something said *to* JARVIS starts with; hands-free ignores guesses about anything else
ADDRESSED = re.compile(r"(?i)^(?:(?:hey|okay|ok|so|now|and|then|please)[, ]+)*(?:(?:jarvis|open|close|play|pause|resume|stop|click|tap|press|"
                       r"scroll|search|go|switch|type|write|set|start|show|find|read|make|take|send|message|reply|remind|turn|mute|unmute|what|who|"
                       r"when|where|why|how|which|is|are|can|could|would|will|do|does|did|tell|explain|give|add|create|draw|remember|forget|"
                       r"translate|check|copy|paste|save|delete|clear|number|refresh|reload|zoom|snap|lock|launch|next|previous|new|run|calculate|"
                       r"convert|define|teach|quiz|help|raise|lower|increase|decrease|skip|enter|hide|cancel|volume|brightness|select|choose|pick|"
                       r"tab|right[- ]click|double[- ]click|hover|undo|back|full ?screen)\b|minimi\w*|maximi\w*|summari\w*|"
                       r"(?:the )?(?:first|second|third|fourth|fifth|last) (?:tab|one|video|chat|link|result)\b)")
STOP_LISTENING = re.compile(r"stop listening|go to sleep|(?:turn off |disable |stop )?hands? ?free(?: mode)?(?: off)|(?:turn off|disable|stop) hands? ?free(?: mode)?")


GAMES = {"chess", "2048"}
ACTION_WORD = re.compile(r"(?i)(?:open|close|click|play|scroll|search|start|set|show|switch|turn|go)\b")
SCRIPTED = ("routine", "alias", "routine alias")
SPOKEN = ("voice", "ambient", "typed")
REMEMBERS = ("teach_target", "forget_target", "alias", "define_routine", "forget_routine", "forget_layout")
ALONGSIDE = {"media", "volume", "brightness", "look"}          # these touch neither the screen nor the keyboard


MARKS = {"comma": ",", "full stop": ".", "question mark": "?", "exclamation mark": "!", "exclamation point": "!", "semicolon": ";"}


def punctuate(text):
    """"hello comma how are you question mark" -> "hello, how are you?". "period" and "colon" are words unless last."""
    text = re.sub(rf"(?i)[,.]?\s*\b({'|'.join(MARKS)})\b[,.]?", lambda m: MARKS[m[1].lower()], text)
    text = re.sub(r"(?i)[,.]?\s+\b(period|colon)\b[.]?$", lambda m: "." if m[1].lower() == "period" else ":", text)
    return re.sub(r"(?i)[,.]?\s*\bnew (line|paragraph)\b[,.]?\s*", lambda m: "\n\n" if m[1].lower() == "paragraph" else "\n", text)


class Halted(Exception):
    pass


class UI:
    """Callbacks the pipeline needs. The Qt app overrides these; tests use them as no-ops."""

    def status(self, state, label="", detail=""): ...
    def ask(self, question, options, marks=()): ...
    def panel(self, title, lines): ...
    def badges(self, points): ...
    def sound(self, name): ...
    def hush(self): ...


class Pipeline:
    def __init__(self, router_, executor, ui=None, halt=None):
        self.router, self.executor, self.ui = router_, executor, ui or UI()
        self.halt_event = halt or threading.Event()
        self.queue = queue.Queue()
        self.pending = None            # (Route or None, options, expires)
        self.prefix = ""
        self.followup = None           # (goal, question, expires, then) after something asked the user
        self.last = None               # the last routed action, for "again"
        self.held = None               # steps waiting behind a question an action asked
        self.backlog = []              # routine steps waiting behind a confirmation
        self.dictated = []             # lengths of what dictation typed, for "scratch that"
        self.last_clause = time.monotonic()
        self.lock = threading.RLock()
        self.busy, self.running = False, ""
        self.recent = []                # clauses that ran, for saving routines
        self.gate, self.generation = threading.Lock(), 0     # a halt invalidates everything queued before it
        threading.Thread(target=self._work, daemon=True, name="actions").start()

    def submit(self, clause, source="voice"):
        with self.lock:
            log.info("clause (%s): %s", source, clause)
            text = router.normalize(clause)
            self.last_clause = time.monotonic()
            if source in SCRIPTED and self.pending:
                return self.backlog.append((clause, source))
            if STOP_LISTENING.fullmatch(router.TAIL.sub("", text).lower()):
                self.halt()
                return self._enqueue(router.act("hands_free", "Okay", on=False))
            if getattr(self.executor, "transcript", None) is not None and not self.pending and source in SPOKEN:
                return self._transcribe(clause.strip(), router.TAIL.sub("", text).lower())
            if getattr(self.executor, "dictating", False) and not self.pending:     # dictated words are never commands
                return self._dictate(clause.strip(), router.TAIL.sub("", text).lower())
            if m := router.CORRECTION.match(text):
                # "no wait... actually, one" while choosing is an answer, not a correction of the last action
                choice = router.TAIL.sub("", text[m.end():]).lower()
                from .features import picked_number
                if choice and self.pending and time.monotonic() <= self.pending[2] and self._answer(choice):
                    return
                if choice and getattr(self.executor, "numbers", None) and (n := picked_number(choice)):
                    self.ui.badges([])
                    return self._enqueue(router.act("pick", f"Clicking {n}", n=n))
                self.pending, self.prefix, self.held = None, "", None
                text = text[m.end():]
                change = router.TAIL.sub("", text)
                if picked_number(change) is not None:       # "actually, one" with nothing to choose is not a correction
                    return
                editable = getattr(self.executor, "draft", "") or (self.busy and getattr(self.executor, "goal", ""))
                if change and editable and self.router.route(text).action in ("", "plan"):
                    return self._enqueue(router.act("amend", "Changing it", change=change))
                self._drop_queue()
                if not text:
                    return
            if self.pending and time.monotonic() > self.pending[2]:
                self.pending, self.held, self.backlog = None, None, []
            if self.pending and self._answer(router.TAIL.sub("", text).lower()):
                return
            said = router.TAIL.sub("", text).lower()
            from .features import picked_number
            if not self.pending and getattr(self.executor, "numbers", None) and (n := picked_number(said)) \
                    and (n < 100 or n <= len(self.executor.numbers)):
                self.ui.badges([])
                return self._enqueue(router.act("pick", f"Clicking {n}", n=n))
            if not self.pending and getattr(self.executor, "awaiting_answer", False):
                if said in router.STOP:
                    return self._enqueue(router.act("stop_quiz", "Stopping"))
                known = self.router.route(text)
                command = re.match(r"(?:open|close|play|pause|switch|click|scroll|search|start|stop|set|type|minimi|maximi)", said)
                if said in ("skip", "show answer", "got it", "missed", "pass") or not command and (known.kind != "act" or known.action in ("plan", "click", "answer_question")):
                    return self._enqueue(router.act("answer", "Checking", said=said))
            results = getattr(self.executor, "results", None)
            if not self.pending and results and (x := re.fullmatch(r"(?:the )?(first|second|third|fourth|fifth|last)(?: one)?", said)):
                return self._enqueue(router.act("open_result", "Opening", n=router.ORDINALS[x[1]]))
            aliases = config.read_json("aliases.json", {})
            if said in aliases and source not in ("alias", "routine alias"):
                for step in split(aliases[said]):
                    self.submit(step, "routine alias" if source == "routine" else "alias")
                return
            if said in ("close panel", "close the panel", "hide panel", "hide the panel"):
                return self.ui.panel("", [])
            if said in ("send", "send it", "send that", "send the message") and getattr(self.executor, "draft", ""):
                return self._enqueue(router.act("send", "Sending"))
            if self.followup:
                if not said.strip(" .,?!"):
                    return                  # "okay..." or a filler: keep waiting for the answer
                goal, question, expires, then = self.followup
                self.followup = None
                if time.monotonic() < expires and DECLINE.fullmatch(said):
                    return self.ui.status("idle", "Okay, I left it")
                if time.monotonic() < expires and said not in router.STOP and self.router.route(text).action in ("", "plan", "answer_question"):
                    if then:        # names are taken as spoken
                        answer = re.sub(r"(?i)^(?:(?:call|name) (?:it|this)|save (?:it|this) as|as)\s+", "", router.TAIL.sub("", clause.strip()))
                        return self._enqueue(then(answer))
                    return self._enqueue(router.act("plan", "Working it out", goal=f"{goal}. You asked: {question} Answer: {said}"))
            if said in ("again", "do that again", "repeat that", "once more", "do it again", "one more time"):
                if self.last and not self.last.confirm:
                    return self._enqueue(self.last)
                return self.ui.status("asking", "Nothing to repeat")
            if self.prefix and self.router.route(text).action in ("", "plan"):
                text, self.prefix = f"{self.prefix} {text}", ""
            if re.search(r"(?i)\bi mean$", router.TAIL.sub("", text)):
                return                                          # "the fifth... I mean": the real words are coming
            if UNFINISHED.search(router.TAIL.sub("", text)) or HALF_ASKED.search(router.TAIL.sub("", text)):
                self.prefix = router.TAIL.sub("", text)        # "search for something like ..." is not finished
                return
            parts = self.router.expand(text)
            if len(parts) > 1:
                for part in parts:
                    self.submit(part, source)
                return
            route = self.router.route(text)
            route.said, route.source = router.tidy(text), source
            if source == "ambient" and route.action in REMEMBERS and "jarvis" not in clause.lower():
                return          # "this is the ..." or "if I say ..." in a conversation must not save anything
            if source.startswith("routine") and route.action == "run_routine":
                return
            if source == "ambient" and not self.pending and not ADDRESSED.match(said) \
                    and (route.kind in ("ask", "wait") or route.action in ("plan", "answer_question", "click", "open", "focus", "switch_tab")):
                log.info("ignored background talk: %s", said)
                return
            if route.say == "Close what?" and getattr(self.executor, "front_is_browser", lambda: False)():
                route = router.act("close_tab", "Closing tab", n=None, name="", duplicate=False)     # reopen undoes it
            if self.pending and self.held is not None and route.action in ("type_text", "press_key", "save_file", "scroll"):
                self.held.append((self.generation, route))        # it follows the step that is still asking
                return
            if route.kind == "wait" and self.prefix:
                route = self.router.route(f"{self.prefix} {text}")
            elif route.kind == "ask" and self.prefix:
                joined = self.router.route(f"{self.prefix} {text}")
                if joined.kind == "act":
                    route = joined
            self.prefix = ""
            if route.kind == "wait":
                self.prefix = route.say
                return
            if route.kind == "cancel":
                return self.halt()
            # a running game holds the action thread, so its "stop" can't wait in the queue
            if route.action in ("chess", "2048") and route.args.get("command") == "stop" and self.busy:
                return self.halt()
            if self.running in GAMES and route.kind == "act" and route.action not in GAMES:
                if route.action in ALONGSIDE:
                    return threading.Thread(target=self._alongside, args=(route,), daemon=True).start()
                if route.action == "plan":          # most likely chatter; a real request can be said again
                    return self.ui.status("asking", "I'm playing. Say 'stop' first")
                self.halt_event.set()               # end the game, then do what was asked
            if route.kind == "ignore":
                if route.say:
                    self.ui.status("asking", route.say)
                    self.ui.sound("error")
                return
            if route.kind in ("yes", "no"):
                return
            if self.pending and route.action == "plan" and len(said.split()) <= 4:     # "two... no": still choosing
                return self.ui.status("asking", "Say a number, or cancel")
            self.pending, self.held = None, None          # a new command: whatever was waiting is off
            if source not in SCRIPTED:
                self.backlog = []
            if route.kind == "act":
                self.last = route
            if route.kind == "act" and source in ("voice", "ambient", "typed"):
                self.recent = self.recent[-9:] + [router.TAIL.sub("", text)]
                self.executor.recent = list(self.recent)
                config.write_json("recent.json", [config.redact(r) for r in self.recent])
            if route.kind == "ask" and route.trace:
                fallback.record(route.said, route.trace)
            self._dispatch(route)

    def _alongside(self, route):
        try:
            result = self.executor.run(route.action, route.args)
            self.ui.status("acting", result.message)
        except Halted:
            pass
        except Exception:
            log.exception("action beside a game failed")

    def _answer(self, said):
        route, options, _ = self.pending
        said = said.replace(",", "")
        chosen = None
        risky = any(self._risky(r) for _, r in options)
        if exact := next((o for o in options if o[0].lower() == said), None):
            chosen = exact[1]               # "cancel" presses a dialog's Cancel button when there is one
        elif said in router.STOP:
            self.halt()
            return True
        elif route and said in router.YES:
            self.pending = None
            self._enqueue(route)
            self._release()
            return True
        elif said in router.NO:
            self.pending, self.held, self.backlog = None, None, []
            self.ui.status("idle")
            return True
        elif options and (n := router.choice_number(said)) and -1 <= n <= len(options) and n:
            chosen = options[n - 1 if n > 0 else -1][1]
        elif len(options) == 1 and said in router.YES:
            chosen = options[0][1]
        elif not risky:                     # loose answers only ever pick harmless things
            if len(options) > 1 and ANY.fullmatch(said):
                chosen = options[0][1]
            elif len(said) >= 3 and len(named := [o for o in options if re.search(rf"\b{re.escape(said)}\b", o[0].lower())]) == 1:
                chosen = named[0][1]
        if chosen is None:
            return False
        self.pending = None
        self._dispatch(chosen)
        self._release()
        return True

    @staticmethod
    def _risky(route):
        return bool(route.confirm or route.args.get("confirmed")
                    or route.action in ("chain", "organize_apply", "drag", "agent_resume", "shutdown", "restart", "sleep", "empty_bin", "dialog_button", "terminal", "send", "close_hwnd"))

    def _release(self):
        """Run what was waiting behind an answered question."""
        held, self.held = self.held, None
        if held and not self.pending:
            for _, route in held:
                self._enqueue(route)
        if self.backlog and not self.pending:
            waiting, self.backlog = self.backlog, []
            for clause, source in waiting:
                self.submit(clause, source)

    def expire(self):
        """Called while listening: unanswered questions, quizzes and dictation don't last for ever."""
        with self.lock:
            now = time.monotonic()
            if self.pending and now > self.pending[2]:
                self.pending, self.held, self.backlog = None, None, []
                self.ui.status("idle")
            if self.followup and now > self.followup[2]:
                self.followup = None
            if now - self.last_clause > 90:
                if getattr(self.executor, "dictating", False):
                    self.executor.dictating = False
            if now - self.last_clause > 300 and getattr(self.executor, "transcript", None) is not None:
                self._enqueue(router.act("voice_note", "Saving the note", on=False))
                self.last_clause = now
            if now - self.last_clause > 90:
                if getattr(self.executor, "awaiting_answer", False):
                    self.executor.quiz = self.executor.card = None

    def _dictate(self, text, said):
        """Everything is typed as spoken. Nothing is ever sent from dictation."""
        if said in ("stop dictation", "end dictation", "stop dictating", "dictation off"):
            self.dictated = []
            return self._enqueue(router.act("dictation", "Dictation", on=False))
        if said in router.STOP:
            self.executor.dictating = False
            return self.halt()
        if said in ("new line", "next line", "new paragraph"):
            breaks = "\n" * (2 if "paragraph" in said else 1)
            self.dictated.append((winio.foreground(), len(breaks)))
            return self._enqueue(router.act("type_text", "Typing", text=breaks))
        if re.fullmatch(r"(?:clear|delete|remove|erase|scrap) (?:that|the|the last|last) word", said):
            self.dictated = []
            return self._enqueue(router.act("press_key", "Removing a word", keys="ctrl+backspace"))
        if re.fullmatch(r"(?:no,? )?(?:actually,? )?scratch that", said) and self.dictated:
            window, count = self.dictated.pop()
            if window != winio.foreground():
                self.dictated = []
                return self.ui.status("asking", "The window changed, so I didn't erase anything")
            return self._enqueue(router.act("erase_typed", "Scratching that", count=count))
        if re.fullmatch(r"(?:no,? )?(?:actually,? )?(?:scrap|delete|clear|erase|remove|undo) that", said):
            self.dictated = []
            return self._enqueue(router.act("undo", "Removing that"))
        text = punctuate(text)
        if not text.endswith("\n"):
            text += " "
        self.dictated = self.dictated[-19:] + [(winio.foreground(), len(text))]
        self._enqueue(router.act("type_text", "Dictating", text=text))

    def _transcribe(self, text, said):
        """Every clause goes into the note; only the stop phrases are commands."""
        if said in router.STOP or re.fullmatch(r"(?:stop|end|finish)(?: the)? (?:voice note|transcribing|taking notes|recording)|"
                                               r"save (?:the )?(?:voice note|transcript)", said):
            return self._enqueue(router.act("voice_note", "Saving the note", on=False))
        self.executor.transcript.append(text)
        self.ui.status("acting", "Noting", text[:60])

    def choose(self, index):
        """Tap on an option in the notch."""
        with self.lock:
            if not self.pending:
                return
            route, options, _ = self.pending
            if options and 0 <= index < len(options):
                self.pending = None
                self._dispatch(options[index][1])
            elif route and index == 0:
                self.pending = None
                self._enqueue(route)
            else:
                self.pending, self.held, self.backlog = None, None, []
                self.ui.status("idle")
            self._release()

    def _dispatch(self, route):
        if route.kind == "ask":
            if route.options:
                self.pending = (None, route.options, time.monotonic() + 30)
            self.ui.ask(route.say, [o[0] for o in route.options], route.args.get("marks", []))
            self.ui.sound("ask")
        elif route.confirm:
            self.pending = (route, [], time.monotonic() + 30)
            self.ui.ask(f"{route.say}? Say yes or no", ["Yes", "No"])
            self.ui.sound("ask")
        else:
            self._enqueue(route)

    def _enqueue(self, route):
        self.queue.put((self.generation, route))

    def _drain(self):
        items = []
        while not self.queue.empty():
            try:
                items.append(self.queue.get_nowait())
                self.queue.task_done()
            except queue.Empty:
                break
        return items

    def _drop_queue(self):
        self._drain()

    @property
    def studying(self):
        return getattr(self.executor, "awaiting_answer", False)

    @property
    def dictating(self):
        return getattr(self.executor, "dictating", False)

    def halt(self):
        """Stop everything now. Safe to call from any thread, including while an action runs."""
        with self.gate:
            self.generation += 1
            self.halt_event.set()
        self._drop_queue()
        self.pending, self.prefix, self.followup, self.held, self.backlog = None, "", None, None, []
        for name, value in (("dictating", False), ("quiz", None), ("card", None), ("numbers", ())):
            if getattr(self.executor, name, None):
                setattr(self.executor, name, value)
        self.ui.badges([])
        self.dictated = []
        self.executor.panic()
        if getattr(self.executor, "transcript", None) is not None:
            try:
                self.executor.do_voice_note(False)          # stopping never throws a note away
            except OSError:
                log.exception("couldn't save the note; it is still open")
        self.ui.status("idle", "Stopped")

    def _work(self):
        self.executor.submit = self.submit
        self.executor.ui_status = lambda label, detail="": self.ui.status("acting", label, detail)
        while True:
            generation, route = self.queue.get()
            with self.gate:
                if generation != self.generation:
                    self.queue.task_done()
                    continue
                self.halt_event.clear()             # only here, so a running action can't miss a stop
            self.busy, self.running = True, route.action
            try:
                self.ui.status("acting", route.say)
                result = self.executor.run(route.action, route.args)
                self._record(route, result)
                planner = getattr(self.executor, "planner", None)
                if result.missed and route.said and planner and planner.chain.items:
                    log.info("%s found nothing; asking the planner about %r", route.action, route.said)
                    route = router.Route("act", "plan", {"goal": route.said}, "Working it out", said=route.said, source=route.source,
                                         trace=[f"{route.action}: found nothing"])
                    result = self.executor.run(route.action, route.args)
                    self._record(route, result)
                if result.rejected:
                    fallback.record(route.said or route.say, route.trace + [result.rejected])
                result = self._escalate(route, result)
                if result.badges is not None:
                    self.ui.badges(result.badges)
                if result.panel:
                    self.ui.panel(*result.panel)
                if result.hush and self.queue.empty():
                    self.ui.hush()
                if result.options:
                    with self.lock:
                        self.held = self._drain()           # later steps wait for the answer
                        self._dispatch(router.Route("ask", say=result.message, options=result.options, args={"marks": result.marks}))
                elif result.question:
                    self._drop_queue()
                    goal = route.args.get("goal", route.say)
                    if result.then or goal.count("You asked:") < 2:       # don't chain questions for ever
                        self.followup = (goal, result.message, time.monotonic() + 30, result.then)
                    self.ui.status("asking", result.message)
                    self.ui.sound("ask")
                elif not result.ok:
                    self._drop_queue()      # later steps assumed this one worked
                    self.ui.status("asking", result.message)
                    self.ui.sound("error")
                elif self.queue.empty():
                    draft = getattr(self.executor, "draft", "")
                    if draft and route.action in ("plan", "chain", "amend"):
                        self.ui.status("draft", draft, "Say send, or tell me what to change")
                    else:
                        self.ui.status("idle", result.message)
                    self.ui.sound("send" if route.action == "send" else "done")
            except Halted:
                log.info("halted during %s", route.action)
            except Exception as e:
                log.exception("action failed")
                self._drop_queue()
                self.ui.status("asking", f"{route.say} failed: {e}")
                self.ui.sound("error")
            finally:
                self.busy, self.running = False, ""
                self.queue.task_done()

    def _escalate(self, route, result):
        """A plan that did nothing is not the end: offer numbered ways on, and remember the phrase."""
        if route.action != "plan" or not route.said or result.options or result.question:
            return result
        if result.ok and (result.message or result.panel or result.badges is not None):
            return result
        if route.source == "ambient" and not ACTION_WORD.match(route.said):
            return result           # probably talk, not a request
        fallback.record(route.said, route.trace + [f"planner: {result.message or 'no action'}"])
        guesses = [(phrase, guess) for _, phrase, guess in self.router.sound_alikes(route.said.lower())[:3]]
        why = result.message if not result.ok else "I couldn't work that out"
        return Result(False, f"{why[:80]}. Pick one, or say it another way", guesses + router.LAST_RESORT)

    def _record(self, route, result):
        args = {k: (f"<{len(v)} chars>" if route.action == "type_text" and k == "text" else v)
                for k, v in route.args.items() if k not in ("steps", "first")}
        with open(config.DATA / "history.jsonl", "a", encoding="utf-8") as f:
            f.write(config.redact(json.dumps({"t": time.time(), "action": route.action, "args": args, "ok": result.ok,
                                              "message": result.message})) + "\n")

    def wait_idle(self):
        self.queue.join()
