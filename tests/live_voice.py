"""Synthetic speech -> real Deepgram -> segmenter -> router -> real actions. Run: python tests/live_voice.py
(A Windows voice speaks into the pipeline directly; no microphone or speakers are used.)"""
import os
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guard
import numpy as np
import psutil

from jarvis import config, winio
from jarvis.adapters.base import Chain
from jarvis.audio import Listener, Sounds
from jarvis.bridge import Bridge
from jarvis.executor import Executor
from jarvis.keyterms import Keyterms
from jarvis.pipeline import Pipeline, UI
from jarvis.planner import Planner
from jarvis.router import Router

config.DATA = Path(tempfile.mkdtemp(prefix="jarvis-test-data-"))
settings = config.load("settings")
check = guard.Checks()


def speak(text):
    wav = os.path.join(tempfile.gettempdir(), "jarvis_voice.wav")
    script = ("Add-Type -AssemblyName System.Speech; $f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,"
              "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono); "
              "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $b=New-Object System.Speech.Synthesis.PromptBuilder; "
              f"$b.AppendSsmlMarkup('{text}'); $s.SetOutputToWaveFile('{wav}',$f); $s.Speak($b); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    with wave.open(wav) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    return np.concatenate([np.zeros(8000, np.int16), audio, np.zeros(40000, np.int16)])


halt = threading.Event()
ex = Executor(halt, settings)
ex.bridge = Bridge(Chain("ocr"), Chain("vision"))
ex.planner = Planner(Chain("planner"), settings["sites"])
model = Chain("intent")
done, heard = [], []


class Screen(UI):
    def status(self, state, label="", detail=""):
        if state == "idle" and label:
            done.append(label)

    def ask(self, question, options, marks=()):
        done.append("ASK " + question)


router = Router(lambda t: model.call("classify", t), settings["thresholds"], lambda: True, lambda: [*settings["sites"], *settings["apps"], *ex.apps])
pipeline = Pipeline(router, ex, Screen(), halt)
submit = pipeline.submit
pipeline.submit = lambda clause, source="voice": (heard.append(clause), submit(clause, source))
keyterms = Keyterms(lambda: ["Notepad"])
sounds = Sounds()
sounds.muted = True
stt = Chain("stt")
listener = Listener(Chain("wake"), stt, pipeline, keyterms, sounds, Screen(), settings, 0.5)
listener.ducker.duck = lambda on: None
listener._save_usage = lambda: None


def utter(ssml, settle=4.0):
    heard.clear()
    done.clear()
    audio = speak(ssml)
    listener.begin()
    for i in range(0, len(audio) - 1279, 1280):
        listener.frame(audio[i:i + 1280])
        time.sleep(0.08)
    time.sleep(1.0)
    listener.end()
    pipeline.wait_idle()
    time.sleep(settle)
    pipeline.wait_idle()
    print("    heard:", [ascii(h) for h in heard], "\n    did:", [ascii(d[:70]) for d in done], flush=True)


wake = Chain("wake").primary
audio = speak("hey jarvis")
check("wake word", max(wake.score(audio[i:i + 1280]) for i in range(0, len(audio) - 1279, 1280)) >= 0.5)
before = {p.pid for p in psutil.process_iter()}
try:
    utter('what is 25 times 16 <break time="900ms"/> and what time is it', 1)
    check("two questions in one breath", any("400" in d for d in done) and any(":" in d for d in done), done)
    utter('set a timer for five minutes <break time="900ms"/> then add revise optics to my to do list', 1)
    check("timer and to-do", any("Timer set" in d for d in done) and any("todo" in d.lower() for d in done), done)
    utter("start a pomodoro", 1)
    check("pomodoro by voice", any("Focus for" in d for d in done), done)
    utter("I spent two hundred rupees on lunch", 1)
    check("khata by voice", any("Khata" in d for d in done), done)
    utter('open note pad <break time="700ms"/> and type physics is fun', 2)
    check("open and type by voice", "physics is fun" in (winio.focused_text() or "").lower(), winio.focused_text())
    utter("my chemistry exam is on the fifteenth of March", 1)
    check("exam by voice", any("exam on 15 March" in d for d in done), done)
    utter('what is the capital of Japan', 3)
    check("question by voice", any("Tokyo" in d for d in done), done)
finally:
    for p in psutil.process_iter(["name"]):
        if p.pid not in before and p.info["name"] == "notepad.exe":
            p.kill()
    check.summary()
