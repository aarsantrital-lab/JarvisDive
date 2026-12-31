import time

from jarvis import config
from jarvis.audio import Listener
from jarvis.pipeline import Pipeline, UI
from jarvis.results import Result
from test_bridge import ROUTER
from test_core import Fake, Recorder


def test_our_own_voice_is_ignored_but_stop_still_works():
    got = []

    class Ex:
        def speaking(self): return True

    class P:
        executor = Ex()
        busy = False
        pending = None

        def submit(self, c): got.append(c)
        def halt(self): got.append("<halt>")

    class K:
        def correct(self, t): return t

    listener = Listener(None, None, P(), K(), None, UI(), {}, 0.5)
    listener.in_session = True
    listener.on_event(("final", "close the window and shut down the computer", True))
    assert got == []
    listener.on_event(("partial", "stop"))
    assert got == ["<halt>"]


def test_media_playback_closes_the_listening_session(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    hushed = []

    class U(Recorder):
        def hush(self): hushed.append(1)

    fake = Fake()
    fake.run = lambda action, args: Result(True, "Playing", hush=True)
    p = Pipeline(ROUTER, fake, U(), fake.halt)
    p.submit("play lofi on youtube")
    p.wait_idle()
    assert hushed == [1]


def test_quiet_microphone_is_reopened():
    opened = []
    listener = Listener(None, None, None, None, None, UI(), {}, 0.5)

    class Stream:
        def close(self, ignore_errors=False): ...
    listener.stream, listener.last_frame = Stream(), time.monotonic() - 60
    listener._open_mic = lambda: opened.append(1)
    import sounddevice
    old = sounddevice._terminate, sounddevice._initialize
    sounddevice._terminate = sounddevice._initialize = lambda: None
    try:
        listener.check_mic()
    finally:
        sounddevice._terminate, sounddevice._initialize = old
    assert opened == [1]


def test_terminal_never_gets_a_stray_ctrl_c(monkeypatch):
    import threading

    from jarvis import executor, winio
    pressed = []
    ex = executor.Executor(threading.Event(), {})
    monkeypatch.setattr(ex, "window", lambda: 1)
    monkeypatch.setattr(winio, "process_name", lambda h: "windowsterminal.exe")
    monkeypatch.setattr(winio, "snapshot", lambda h: "x")
    monkeypatch.setattr(winio, "press", pressed.append)
    for keys in ("ctrl+c", "ctrl+w", "ctrl+t", "interrupt"):
        ex.do_press_key(keys)
    assert pressed == ["ctrl+shift+c", "ctrl+shift+w", "ctrl+shift+t", "ctrl+c"]
    pressed.clear()
    ex.do_close_tab()
    ex.do_switch_tab(n=3)
    assert pressed == ["ctrl+shift+w", "ctrl+alt+3"]
    assert ROUTER.route("kill the command").args["keys"] == "interrupt"


def test_a_dropped_speech_connection_is_retried_once():
    opened = []

    class STT:
        class primary:
            @staticmethod
            def open(terms, on_event): opened.append(1)
            @staticmethod
            def close(): ...

    class P:
        busy, pending = False, None
        def submit(self, c): ...

    class K:
        def current(self): return []

    class S:
        def play(self, name): ...

    listener = Listener(None, STT(), P(), K(), S(), UI(), {}, 0.5)
    listener.wake = type("W", (), {"primary": type("p", (), {"reset": staticmethod(lambda: None)})})
    listener.ducker.duck = lambda on: None
    listener._save_usage = lambda: None
    listener.in_session = True
    listener.on_event(("error", "dropped"))
    assert opened == [1] and listener.in_session
    listener.on_event(("error", "dropped again"))
    assert opened == [1] and not listener.in_session
