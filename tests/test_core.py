import json
import re
import threading
import zipfile

import numpy as np
import pytest

from jarvis import config, keyterms, router, spotlight
from jarvis.adapters import base, intent_onnx
from jarvis.executor import best_match
from jarvis.results import Result
from jarvis.pipeline import UI, Pipeline
from jarvis.segment import Segmenter, split

MODEL = base.Chain("intent").primary
ROUTER = router.Router(MODEL.classify, config.load("settings")["thresholds"])


def test_preprocessing_matches_the_training_notebook():
    if not (config.ROOT / "jarvis-package.zip").exists():
        pytest.skip("the training package is not published")
    with zipfile.ZipFile(config.ROOT / "jarvis-package.zip") as z:
        name = next(n for n in z.namelist() if n.endswith(".ipynb"))
        cells = ["".join(c["source"]) for c in json.loads(z.read(name))["cells"]]
    src = next(c for c in cells if "def encode_char" in c)
    wanted = src[src.index("VOCAB,MAXLEN,EMB="):]
    scope = {"re": re, "hashlib": __import__("hashlib")}
    exec(wanted[:wanted.index("def tensors")], scope)
    for text in ["", "close tab", "What's Bijan Bowen's latest video?", "नमस्ते khata 500", "x " * 60, "open samplesite.com"]:
        assert intent_onnx.encode(text) == scope["encode"](text)
        assert intent_onnx.encode_char(text) == scope["encode_char"](text)


@pytest.mark.parametrize("clause,action,args", [
    ("close tab", "close_tab", {"duplicate": False, "name": ""}),
    ("close the 2nd duplicate tab", "close_tab", {"duplicate": True, "n": 2}),
    ("close the second youtube tab", "close_tab", {"name": "youtube", "n": 2}),
    ("close window", "close_window", {}),
    ("F fullscreen.", "press_key", {"keys": "f"}),
    ("Open samplesite.com.", "open_url", {"url": "samplesite.com"}),
    ("open Notepad", "open", {"name": "notepad"}),
    ("and type Hello World", "type_text", {"text": "Hello World"}),
    ("scroll down", "scroll", {"where": "down"}),
    ("scroll back up", "scroll", {"where": "up"}),
    ("open settings", "open_settings", {}),
    ("open search", "open_search", {}),
    ("close notepad", "close_app", {"name": "notepad"}),
    ("minimize this window", "window", {"op": "minimize"}),
    ("press control s", "press_key", {"keys": "ctrl+s"}),
    ("pause", "media", {"key": "playpause"}),
    ("hey jarvis, what's Bijan Bowen's latest video?", "latest_video", {}),
])
def test_routes(clause, action, args):
    route = ROUTER.route(clause)
    assert (route.kind, route.action) == ("act", action), route
    for key, value in args.items():
        assert route.args[key] == value


@pytest.mark.parametrize("clause", ["umm idk", "hmm", "let me think"])
def test_fillers_do_nothing(clause):
    assert ROUTER.route(clause).kind == "ignore"


@pytest.mark.parametrize("clause", ["shut down", "shutdown the pc", "shut down the computer please", "turn off my laptop"])
def test_shutdown_needs_confirmation(clause):
    route = ROUTER.route(clause)
    assert route.action == "shutdown" and route.confirm


def test_segmentation_emits_each_clause_once():
    assert split("open notepad and type hello then scroll down") == ["open notepad", "type hello", "scroll down"]
    assert split("type salt and pepper") == ["type salt and pepper"]
    s, out = Segmenter(), []
    for partial in ["open", "open notepad", "open notepad and type", "open notepad and type hello", "open notepad and type hello"]:
        out += s.interim(partial)
    assert out == ["open notepad"]
    out += s.final("Open notepad and type hello", True)
    assert out == ["open notepad", "type hello"]
    out = s.final("scroll down and", False) + s.final("close tab", True)
    assert [c.lower().removesuffix(" and") for c in out] == ["scroll down", "close tab"]


class Fake:
    def __init__(self):
        self.ran, self.panicked, self.gate, self.started = [], 0, None, threading.Event()
        self.halt = threading.Event()

    def run(self, action, args):
        self.ran.append(action)
        self.started.set()
        if self.gate:
            self.gate.wait(2)
        return Result(True, "ok")

    def panic(self):
        self.panicked += 1


class Recorder(UI):
    def __init__(self):
        self.asked = []

    def ask(self, question, options, marks=()):
        self.asked.append((question, options))


@pytest.fixture
def pipe(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    fake, ui = Fake(), Recorder()
    return Pipeline(ROUTER, fake, ui, fake.halt), fake, ui


def test_shutdown_waits_for_yes(pipe):
    p, fake, ui = pipe
    p.submit("shut down the pc")
    p.wait_idle()
    assert fake.ran == [] and ui.asked
    p.submit("yes")
    p.wait_idle()
    assert fake.ran == ["shutdown"]


@pytest.mark.parametrize("reply", ["no", "cancel", "umm idk", "shut it"])
def test_shutdown_never_runs_without_yes(pipe, reply):
    p, fake, _ = pipe
    p.submit("shut down")
    p.submit(reply)
    p.wait_idle()
    assert "shutdown" not in fake.ran


def test_stray_yes_does_nothing(pipe):
    p, fake, _ = pipe
    p.submit("yes")
    p.wait_idle()
    assert fake.ran == []


def test_stop_drops_queued_steps(pipe):
    p, fake, _ = pipe
    fake.gate = threading.Event()
    p.submit("scroll down")
    fake.started.wait(2)
    p.submit("scroll up")
    p.submit("stop")
    fake.gate.set()
    p.wait_idle()
    assert fake.ran == ["scroll"] and fake.panicked == 1


def test_numbered_choice(pipe):
    p, fake, ui = pipe
    p._dispatch(router.Route("ask", say="Which?", options=[("a", router.act("scroll", "a", where="up")), ("b", router.act("lock", "b"))]))
    p.submit("the second one")
    p.wait_idle()
    assert fake.ran == ["lock"]


def test_new_command_cannot_revive_a_halted_action(pipe):
    p, fake, _ = pipe
    fake.gate = threading.Event()
    p.submit("scroll down")
    fake.started.wait(2)
    p.submit("stop")
    p.submit("scroll up")
    assert fake.halt.is_set()          # the running action still sees the stop
    fake.gate.set()
    p.wait_idle()
    assert fake.ran == ["scroll", "scroll"] and not fake.halt.is_set()


def test_delete_and_send_keys_ask_first(monkeypatch):
    from jarvis import executor, winio
    pressed = []
    ex = executor.Executor(threading.Event(), {})
    monkeypatch.setattr(ex, "window", lambda: 1)
    monkeypatch.setattr(winio, "process_name", lambda h: "chrome.exe")
    monkeypatch.setattr(winio, "press", pressed.append)
    for keys in ("delete", "enter", "ctrl+enter"):
        result = ex.run("press_key", {"keys": keys})
        assert not result.ok and result.options[0][1].args["confirmed"]
    assert pressed == []


def test_close_app_never_closes_a_browser_for_a_tab_title(monkeypatch):
    from jarvis import executor, winio
    ex = executor.Executor(threading.Event(), {})
    monkeypatch.setattr(winio, "windows", lambda: [1])
    monkeypatch.setattr(winio, "process_name", lambda h: "chrome.exe")
    monkeypatch.setattr(winio, "title", lambda h: "Spotify - Web Player - Google Chrome")
    import types
    import psutil        # the answer must not depend on whether Spotify is running here
    monkeypatch.setattr(psutil, "process_iter", lambda *_: [types.SimpleNamespace(info={"name": "Spotify.exe"})])
    monkeypatch.setattr(executor.Executor, "window", lambda self: None)         # never read the real desktop
    monkeypatch.setattr(executor.Executor, "browser", lambda self: None)
    result = ex.run("close_app", {"name": "spotify"})
    assert not result.ok and "open" in result.message


def test_keyterms_cannot_exceed_budget():
    huge = [f"Extraordinarilylongproductname{i} Edition" for i in range(500)] + ["काठमाडौं" * 3] * 5 + ["x" * 4000]
    for group in (huge, [str(i) for i in range(1000)]):
        out = keyterms.fit([["Jarvis"], group])
        assert out[0] == "Jarvis" and len(out) <= keyterms.MAX_TERMS
        assert sum(map(keyterms.tokens, out)) <= keyterms.BUDGET


@pytest.mark.parametrize("role", base.ROLES)
def test_adapter_contract_mock(role):
    chain = base.Chain(role, {"chain": [{"adapter": "mock"}]})
    assert all(callable(getattr(chain.primary, m)) for m in base.ROLES[role])


def test_every_configured_adapter_implements_its_role(monkeypatch):
    for key in ("DEEPGRAM_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "HAI_API_KEY", "FREELLMAPI_API_KEY"):
        monkeypatch.setenv(key, "test")
    for role, spec in config.load("models").items():
        chain = base.Chain(role, spec)
        assert len(chain.items) == len(spec["chain"]), chain.errors
        for _, obj, _ in chain.items:
            assert all(callable(getattr(obj, m)) for m in base.ROLES[role])


def test_fallback_chain_and_config_swap():
    chain = base.Chain("planner", {"retry": 1, "chain": [{"adapter": "mock", "fail": True}, {"adapter": "mock", "reply": "second"}]})
    assert chain.call("complete", []) == "second"


def test_rate_limiter_queues_instead_of_failing():
    now = [0.0]
    limiter = base.RateLimiter(10, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    for _ in range(25):
        limiter.acquire()
    assert now[0] >= 120 and limiter.used() <= 10


def test_calculator_and_conversions():
    assert spotlight.calculate("12*(3+4)") == "84"
    assert spotlight.calculate("__import__('os')") is None
    assert spotlight.calculate("9**9**9") is None
    assert spotlight.convert("100 c to f") == "212.00 °F"
    assert np.isclose(float(spotlight.convert("5 km to miles").split()[0]), 3.10686)


def test_app_matching_and_redaction():
    apps = ["Notepad", "Notepad++", "Google Chrome", "Uninstall Google Chrome"]
    assert best_match("notepad", apps) == ["Notepad"]
    assert best_match("chrome", apps) == ["Google Chrome"]
    assert "123456" not in config.redact("your OTP is 123456")
