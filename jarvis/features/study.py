"""Study mode (lessons, quizzes, flashcards) and clipboard translation or rewriting."""
import html
import json
import random
import re
import time

from .. import config, winio
from ..bridge import page_text
from ..grounding import parse_json
from ..results import Result

DAY = 86400
GAPS = [0, 1, 3, 7, 16, 35]         # Leitner boxes: days until a card comes back


class Study:
    quiz = None             # {"topic", "questions": [{"q","a"}], "i", "right"}
    card = None             # flashcard being reviewed

    @property
    def awaiting_answer(self):
        return bool(self.quiz or self.card)

    def _material(self, topic):
        """A topic, or the page in front when the user says "this page"."""
        if topic and not re.fullmatch(r"(?:this|the)(?: page| tab| article| screen)?", topic):
            return topic, f"Topic: {topic}"
        text = self.front_text()
        if not text:
            raise RuntimeError("open the page you want to study first")
        return "this page", text

    def front_text(self):
        """The text of what's in front: the page's own text, else local OCR (PDFs, slides, any app)."""
        hwnd = self.window()
        if not hwnd:
            return ""
        if winio.process_name(hwnd) in winio.BROWSERS:
            text = page_text(hwnd)
            if len(text) > 400:
                return text
        if not self.bridge:
            return ""
        image, _ = self.bridge.safe_image(hwnd)
        return "\n".join(t for t, _ in self.bridge.read_text(image))

    def do_teach(self, topic=""):
        name, material = self._material(topic)
        answer = self.llm("Teach this to a student: the core idea, three to five key points, one worked example, and one question to think about.", material)
        self.check()
        return self.text_panel(f"Lesson: {name}", answer, "Say 'quiz me' when you're ready")

    def do_study_notes(self, topic=""):
        name, material = self._material(topic)
        answer = self.llm("Write compact study notes as short bullet points.", material)
        self.check()
        self.do_note(f"Study notes on {name}: {answer}")
        return self.text_panel(f"Notes: {name}", answer, "Notes saved")

    def _cards(self, material, count):
        reply = self.llm(f'Reply with only JSON {{"cards":[{{"q":"question","a":"short answer"}}]}} with {count} cards.', material)
        cards = [{"q": str(c["q"]), "a": str(c["a"])} for c in parse_json(reply)["cards"] if c.get("q") and c.get("a")]
        if not cards:
            raise RuntimeError("the model returned no questions")
        return cards[:count]

    def do_quiz(self, topic=""):
        name, material = self._material(topic)
        questions = self._cards(material, 5)
        self.check()
        self.quiz, self.card = {"topic": name, "questions": questions, "i": 0, "right": 0}, None
        return self._ask_quiz("")

    def _ask_quiz(self, feedback):
        q = self.quiz
        question = f"Question {q['i'] + 1} of {len(q['questions'])}: {q['questions'][q['i']]['q']}"
        lines = [html.escape(x) for x in ([feedback] if feedback else []) + [question, "Answer aloud, or say 'skip' or 'stop quiz'."]]
        return Result(True, question[:100], panel=(f"Quiz: {q['topic']}", lines))

    def do_answer(self, said):
        if self.card:
            return self._review_answer(said)
        q = self.quiz
        if not q:
            return Result(False, "No quiz is running")
        item = q["questions"][q["i"]]
        if said in ("skip", "i don't know", "no idea", "pass"):
            feedback = f"The answer: {item['a']}"
        else:
            verdict = parse_json(self.llm('Is the spoken answer right? Allow speech-recognition slips. Reply only JSON {"correct":true or false,"why":"one line"}.',
                                          json.dumps({"question": item["q"], "expected": item["a"], "spoken": said})))
            q["right"] += verdict.get("correct") is True
            feedback = ("Right. " if verdict.get("correct") is True else f"Not quite. The answer: {item['a']}. ") + str(verdict.get("why", ""))
        self.check()
        q["i"] += 1
        if q["i"] < len(q["questions"]):
            return self._ask_quiz(feedback)
        self.quiz = None
        score = f"You got {q['right']} of {len(q['questions'])}"
        return Result(True, score, panel=("Quiz finished", [html.escape(feedback), score]))

    def do_make_cards(self, topic=""):
        name, material = self._material(topic)
        cards = self._cards(material, 8)
        self.check()
        deck = config.read_json("flashcards.json", [])
        known = {c["q"] for c in deck}
        deck += [dict(c, topic=name, box=0, due=0) for c in cards if c["q"] not in known]
        config.write_json("flashcards.json", deck)
        return Result(True, f"Saved {len(cards)} cards. Say 'review flashcards'",
                      panel=(f"Flashcards: {name}", [html.escape(f"{c['q']}  →  {c['a']}") for c in cards]))

    def do_review(self):
        due = [c for c in config.read_json("flashcards.json", []) if c["due"] <= time.time()]
        if not due:
            self.card = None
            return Result(True, "No cards are due")
        self.card, self.quiz = dict(random.choice(due), shown=False), None
        lines = [html.escape(self.card["q"]), f"{len(due)} due. Say 'show answer', or 'stop quiz'."]
        return Result(True, self.card["q"][:100], panel=("Flashcard", lines))

    def _review_answer(self, said):
        card = self.card
        if said in ("got it", "correct", "i knew it", "right", "i got it", "missed", "wrong", "i didn't know", "missed it"):
            knew = said in ("got it", "correct", "i knew it", "right", "i got it")
            deck = config.read_json("flashcards.json", [])
            for c in deck:
                if c["q"] == card["q"]:
                    c["box"] = min(c["box"] + 1, len(GAPS) - 1) if knew else 0
                    c["due"] = time.time() + GAPS[c["box"]] * DAY if knew else 0
            config.write_json("flashcards.json", deck)
            return self.do_review()
        card["shown"] = True
        return Result(True, card["a"][:100], panel=("Flashcard", [html.escape(card["q"]), f"<b>{html.escape(card['a'])}</b>", "Say 'got it' or 'missed'."]))

    def do_stop_quiz(self):
        self.quiz = self.card = None
        return Result(True, "Study stopped", panel=("", []))

    # clipboard
    def read_clipboard(self):
        import win32clipboard
        win32clipboard.OpenClipboard()
        try:
            if not win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                return ""
            return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()

    def do_transform_clipboard(self, how):
        text = self.read_clipboard().strip()
        if not text:
            return Result(False, "Copy some text first")
        if config.redact(text) != text:
            return Result(False, "The clipboard holds a code or key, so I won't send it to a model")
        if len(text) > 6000:
            return Result(False, "That's too long for one go")
        out = self.llm(f"{how} Reply with only the resulting text.", text)
        self.check()
        self.clipboard(out)
        return Result(True, "Done. The result is on your clipboard", panel=("Clipboard", [html.escape(x) for x in out.splitlines() if x.strip()]))
