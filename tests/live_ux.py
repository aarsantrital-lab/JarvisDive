"""UX flags on the real web, by synthetic speech: Deepgram -> segmenter -> router -> actions, in a throwaway Brave.
Run: python tests/live_ux.py [seeds|keys|wiki]   (hands off the keyboard)"""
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
    text = text.replace("'", "''")
    script = ("Add-Type -AssemblyName System.Speech; $f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,"
              "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono); "
              "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SetOutputToWaveFile('{wav}',$f); $s.Speak('{text}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    with wave.open(wav) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    return np.concatenate([np.zeros(8000, np.int16), audio, np.zeros(32000, np.int16)])


halt = threading.Event()
ex = Executor(halt, settings)
ex.bridge = Bridge(Chain("ocr"), Chain("vision"))
ex.planner = Planner(Chain("planner"), settings["sites"])
model = Chain("intent")
done, heard, finished = [], [], [0.0]


class Screen(UI):
    def status(self, state, label="", detail=""):
        if state == "idle" and label:
            done.append(label)
            finished[0] = time.perf_counter()

    def ask(self, question, options, marks=()):
        done.append("ASK " + question)
        finished[0] = time.perf_counter()


router = Router(lambda t: model.call("classify", t), settings["thresholds"], lambda: True, lambda: [*settings["sites"], *settings["apps"], *ex.apps])
pipeline = Pipeline(router, ex, Screen(), halt)
submit = pipeline.submit
pipeline.submit = lambda clause, source="voice": (heard.append(clause), submit(clause, source))
sounds = Sounds()
sounds.muted = True
stt = Chain("stt")
listener = Listener(Chain("wake"), stt, pipeline, Keyterms(lambda: ["YouTube", "Wikipedia"]), sounds, Screen(), settings, 0.5)
listener.ducker.duck = lambda on: None
listener._save_usage = lambda: None


def utter(text, settle=2.0):
    """Returns seconds from the end of speech to the last status."""
    heard.clear()
    done.clear()
    audio = speak(text)
    listener.begin()
    for i in range(0, len(audio) - 1279, 1280):
        listener.frame(audio[i:i + 1280])
        time.sleep(0.08)
    said = time.perf_counter() - 2.0                # the two seconds of trailing silence
    time.sleep(0.5)
    listener.end()
    pipeline.wait_idle()
    time.sleep(settle)
    pipeline.wait_idle()
    took = finished[0] - said
    print(f"    {took:.1f}s heard: {[ascii(h) for h in heard]}\n    did: {[ascii(d[:80]) for d in done]}", flush=True)
    return took


def said(part):
    return any(part.lower() in d.lower() for d in done)


def main(parts):
    if os.environ.get('UX_LOG'):
        import logging
        logging.basicConfig(level=logging.INFO, format='LOG %(name)s %(message)s')
    browser = guard.Browser("https://www.youtube.com/watch?v=aqz-KE-bpKQ", mark="YouTube")
    real_startfile = os.startfile

    def startfile(target, *args):
        if str(target).startswith("http"):          # never open tabs in the user's own browser
            return subprocess.Popen([browser.EXE, f"--user-data-dir={browser.dir / 'profile'}", str(target)])
        return real_startfile(target, *args)
    os.startfile = startfile
    try:
        browser.hwnd = winio.wait_for(browser.find, 25)
        time.sleep(7)
        if not browser.hwnd or not winio.focus(browser.hwnd):
            return check("test browser in front", False)
        if "seeds" in parts:
            utter("set YouTube volume to thirty percent")
            check("youtube volume", any(said(f"player {n}%") for n in range(27, 34)), done)     # about 2% per pixel
            utter("click the hamburger menu")
            check("hamburger is Guide", said("guide") and not said("can't"), done)
            utter("click the YouTube logo")
            time.sleep(2)
            check("logo goes home", said("home") and "big buck" not in winio.title(browser.hwnd).lower(), winio.title(browser.hwnd)[:60])
        if "keys" in parts:
            old = winio.title(browser.hwnd)
            r = ex.run("youtube_key", {"keys": "shift+n", "label": "Next video"})
            check("player shortcut (next video)", r.ok and winio.wait_for(lambda: winio.title(browser.hwnd) != old, 8), (r.message, winio.title(browser.hwnd)[:40]))
            time.sleep(3)
            r = ex.run("copy_url", {})
            check("copy link", r.ok, r.message)
            r = ex.run("site_home", {})
            time.sleep(2)
            check("go to the home page", r.ok and winio.title(browser.hwnd).startswith("YouTube"), (r.message, winio.title(browser.hwnd)[:40]))
        if "wiki" in parts:
            utter("open Wikipedia and search for Iron Man and click the first result", 8)
            print((config.DATA / 'history.jsonl').read_text(encoding='utf-8')[-900:])
            title = winio.title(winio.foreground())
            check("wikipedia iron man", "iron man" in title.lower() and "search results" not in title.lower(), title[:60])
    finally:
        os.startfile = real_startfile
        browser.close()
        check.summary()


if __name__ == "__main__":
    main(sys.argv[1:] or ["seeds", "wiki"])
