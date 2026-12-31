"""Offline speech: no microphone, no network. Model tests skip when the model isn't downloaded."""
import os
import subprocess
import threading
import time
import wave
import zipfile

import pytest

from jarvis import audio, config
from jarvis.adapters import base, stt_vosk

model = pytest.mark.skipif(not stt_vosk.model_path().is_dir(), reason="offline speech model not downloaded")


class Recognizer:
    def __init__(self):
        self.calls, self.sent, self.on_event = [], [], None

    def open(self, terms, on_event):
        self.calls.append("open")
        self.sent, self.on_event = [], on_event

    def send(self, data):
        self.sent.append(data)

    def close(self):
        self.calls.append("close")


@pytest.fixture
def rig(monkeypatch, tmp_path):
    """A Listener with a fake Deepgram and a fake offline recognizer; `ui` records status messages."""
    monkeypatch.setattr(config, "DATA", tmp_path)
    online, offline, ui, submitted = Recognizer(), Recognizer(), [], []
    stt = type("Chain", (), {"primary": online, "items": [online]})()
    pipeline = type("P", (), {"busy": False, "pending": None, "submit": lambda self, c, *a: submitted.append(c),
                              "halt": lambda self: None})()
    keyterms = type("K", (), {"current": lambda self: [], "correct": lambda self, t: t})()
    sounds = type("S", (), {"play": lambda self, name: None, "playing": lambda self: False})()
    screen = type("U", (), {"status": lambda self, *a: ui.append(a)})()
    listener = audio.Listener(None, stt, pipeline, keyterms, sounds, screen, {}, 0.5)
    listener.wake = type("W", (), {"primary": type("p", (), {"reset": staticmethod(lambda: None)})})
    listener.ducker.duck = lambda on: None
    listener.offline = offline
    return listener, online, offline, ui, submitted


def told(ui):
    return sum("using offline speech" in str(status) for status in ui)


class Pcm:
    """Stands in for one microphone block."""
    def __init__(self, data): self.data = data
    def tobytes(self): return self.data
    def __len__(self): return 1280


@pytest.mark.parametrize("error", ["[Errno 11001] getaddrinfo failed", "timed out during opening handshake",
                                   "received 1011 (internal error)", "[WinError 10051] unreachable network",
                                   "[WinError 10054] reset", "[WinError 10060] no response"])
def test_each_kind_of_offline_error_switches(rig, error):
    listener, online, offline, _, _ = rig
    listener.begin()
    online.on_event(("error", f"Deepgram: {error}"))
    assert listener.in_session and listener.active is offline


def test_no_internet_switches_replays_tells_once_and_retries(rig, monkeypatch):
    listener, online, offline, ui, submitted = rig
    listener.begin()
    listener.frame(Pcm(b"one"))
    listener.frame(Pcm(b"two"))
    online.on_event(("error", "Deepgram: [Errno 11001] getaddrinfo failed"))
    assert listener.in_session and listener.active is offline and "close" in online.calls
    assert offline.sent == [b"one", b"two"] and told(ui) == 1
    listener.frame(Pcm(b"three"))
    assert offline.sent[-1] == b"three" and listener.seconds == pytest.approx(0.16)      # offline time isn't billed
    offline.on_event(("final", "scroll down", True))
    assert submitted == ["scroll down"]
    online.on_event(("error", "Deepgram: late error from the stream we left"))
    assert listener.in_session and listener.active is offline

    listener.end()
    listener.begin()                                    # within a minute: straight to offline
    assert listener.active is offline and online.calls.count("open") == 1
    listener.end()
    listener.offline_until = 0                          # the minute is over: Deepgram gets another go
    listener.begin()
    assert listener.active is online
    online.on_event(("error", "Deepgram: timed out"))
    assert listener.active is offline and told(ui) == 1             # same outage, not announced again
    listener.end()
    listener.offline_until = 0
    listener.begin()
    online.on_event(("final", "hello", True))           # back online, so the next outage is news
    online.on_event(("error", "Deepgram: received 1011 (internal error)"))
    assert listener.active is offline and told(ui) == 2


def test_no_key_uses_offline_speech(rig):
    listener, online, offline, ui, _ = rig
    listener.stt = type("Chain", (), {"items": [], "primary": property(lambda self: 1 / 0)})()
    listener.begin()
    assert listener.in_session and listener.active is offline and told(ui) == 1


def test_without_a_model_nothing_changes(rig):
    listener, online, offline, ui, _ = rig
    listener.offline, listener.offline_broken = None, True
    listener.begin()
    listener.on_event(("error", "Deepgram: getaddrinfo failed"))        # first: one quiet retry
    assert listener.in_session and online.calls.count("open") == 2
    online.on_event(("error", "Deepgram: getaddrinfo failed"))
    assert not listener.in_session and "speech is paused" in str(ui[-1]) and not offline.calls


def test_a_failing_offline_recognizer_is_dropped(rig):
    listener, online, offline, ui, _ = rig
    listener.begin()
    online.on_event(("error", "Deepgram: getaddrinfo failed"))
    offline.on_event(("error", "Offline speech: bad model"))
    assert not listener.in_session and listener.offline is None and listener.offline_broken
    listener.begin()
    assert listener.active is online


def test_config_names_the_offline_recognizer_outside_the_online_chain():
    spec = config.load("models")["stt"]
    assert spec["offline"]["adapter"] == "stt_vosk" and [c["adapter"] for c in spec["chain"]] == ["stt_deepgram"]


def test_missing_model_means_no_offline_speech(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    with pytest.raises(RuntimeError, match="model missing"):
        stt_vosk.create({})
    assert audio.offline_recognizer() is None


def test_model_archive_cannot_write_outside_its_folder(tmp_path):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("model/ok.txt", "fine")
        z.writestr("../escaped.txt", "bad")
    (tmp_path / "out").mkdir()
    with pytest.raises(ValueError, match="unsafe path"):
        stt_vosk.extract(archive, tmp_path / "out")
    assert not (tmp_path / "escaped.txt").exists() and not list((tmp_path / "out").iterdir())


@model
def test_adapter_implements_the_stt_role_and_does_not_wait_for_the_model():
    stt = stt_vosk.create({})
    assert all(callable(getattr(stt, method)) for method in base.ROLES["stt"])
    stt_vosk._models.clear()
    started = time.perf_counter()
    stt.open([], lambda event: None)
    stt.send(bytes(2560))
    assert time.perf_counter() - started < 0.2          # loading happens on the recognizer's thread
    stream = stt.stream
    stt.close()
    stream.thread.join(30)
    assert not stream.thread.is_alive()


@model
def test_spoken_command_is_recognised(tmp_path):
    wav = tmp_path / "say.wav"
    script = ("Add-Type -AssemblyName System.Speech; $f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,"
              "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono); "
              "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToWaveFile($env:SAY_WAV,$f); "
              "$s.Speak('set a timer for five minutes'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, env=dict(os.environ, SAY_WAV=str(wav)))
    with wave.open(str(wav)) as w:
        speech = w.readframes(w.getnframes()) + bytes(48000)
    events, ended = [], threading.Event()
    stt = stt_vosk.create({})
    stt.open([], lambda event: (events.append(event), event[0] == "utterance_end" and ended.set()))
    for i in range(0, len(speech), 2560):
        stt.send(speech[i:i + 2560])
    assert ended.wait(30)
    stt.close()
    assert ("final", "set a timer for five minutes", True) in events and events[0][0] == "partial"


@model
def test_silence_is_not_speech():
    events = []
    stt = stt_vosk.create({})
    stt.open([], events.append)
    for _ in range(25):
        stt.send(bytes(2560))
    deadline = time.time() + 30
    while time.time() < deadline and not (stt.ready and stt.stream.audio.empty()):
        time.sleep(0.05)
    stt.close()
    assert not events


@model
def test_broken_audio_reaches_the_caller_as_an_error():
    events, failed = [], threading.Event()
    stt = stt_vosk.create({})
    stt.open([], lambda event: (events.append(event), failed.set()))
    stt.send(12345)                                     # not bytes
    assert failed.wait(30) and events[0][0] == "error" and events[0][1].startswith("Offline speech")
    stt.close()
