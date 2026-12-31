import datetime as dt
import json

from jarvis import config
from jarvis.features.organize import Organize
from test_bridge import ROUTER


def test_routes():
    route = ROUTER.route("start a physics pomodoro")
    assert route.args["subject"] == "physics"
    assert ROUTER.route("start a pomodoro").args.get("subject", "") == ""
    assert ROUTER.route("start a 50 10 pomodoro").args["focus"] == 50
    assert ROUTER.route("put notepad and youtube side by side").args == {"left": "notepad", "right": "youtube"}


def test_clipboard_history_skips_secrets_and_repeats():
    box = Organize()
    for text in ("first", "second", "first", "my otp is 123456", "gsk_abcdefghij123", ""):
        box.remember_clip(text)
    assert list(box.clips) == ["first", "second"]


def test_study_plan_uses_the_exam_date(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    exam = dt.date.today() + dt.timedelta(days=3)
    config.write_json("exams.json", [{"subject": "Physics", "date": exam.isoformat()}])

    class Box(Organize):
        def llm(self, instruction, text):
            assert "Days available: 3" in text
            return json.dumps({"days": [{"day": 1, "task": "optics"}, {"day": 9, "task": "revise"}]})

        def ui_status(self, *a): ...
        def check(self): ...
    result = Box().do_study_plan("physics")
    todos = config.read_json("notes.json", [])
    assert result.ok and len(todos) == 2 and all(t["kind"] == "todo" for t in todos)
    assert f"{exam - dt.timedelta(days=1):%d %b}" in todos[1]["text"]


def test_new_folder_never_overwrites(tmp_path, monkeypatch):
    from jarvis.features import organize
    monkeypatch.setattr(organize, "folder", lambda where: tmp_path)

    class Box(organize.Organize):
        undo_stack = ()

        def remember_undo(self, label, fn): self.undo = fn
    box = Box()
    assert box.do_new_folder("Physics: notes?").ok and (tmp_path / "Physics notes").is_dir()
    assert not box.do_new_folder("Physics notes").ok
    assert not box.do_new_folder("..").ok
    box.undo()
    assert not (tmp_path / "Physics notes").exists()
