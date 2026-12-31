"""Offline speech (Vosk), the stand-in while Deepgram is unreachable. Same events as stt_deepgram.
Fetch the model once, while online: python -m jarvis.adapters.stt_vosk"""
import importlib.util
import json
import logging
import queue
import shutil
import threading
import zipfile

from .. import config

log = logging.getLogger("vosk")
NAME = "vosk-model-small-en-in-0.4"
BASE = "https://alphacephei.com/vosk/models/"
_models = {}                        # folder -> loaded model: loading takes seconds, so it happens once
_loading = threading.Lock()


def model_path(name=NAME):
    return config.DATA / "models" / name


def load(path):
    with _loading:
        if path not in _models:
            import vosk
            vosk.SetLogLevel(-1)
            _models[path] = vosk.Model(str(path))
        return _models[path]


def extract(archive, into):
    """Unzip, refusing the whole archive if any entry would land outside `into`."""
    root = into.resolve()
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            if not (root / name).resolve().is_relative_to(root):
                raise ValueError(f"unsafe path in model archive: {name}")
        z.extractall(root)


def download(name=NAME):
    """Fetch and unpack the model unless it is already there; returns its folder."""
    dest = model_path(name)
    if dest.is_dir():
        return dest
    import requests
    work = dest.with_name(name + ".download")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        with requests.get(f"{BASE}{name}.zip", stream=True, timeout=30) as response:
            response.raise_for_status()
            with open(work / "model.zip", "wb") as f:
                for chunk in response.iter_content(1 << 20):
                    f.write(chunk)
        extract(work / "model.zip", work)
        (work / name).rename(dest)          # only a complete model ever appears at `dest`
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dest


class Stream:
    def __init__(self, path, on_event):
        self.path, self.on_event = path, on_event
        self.audio = queue.Queue()          # send() only queues: the audio callback never waits for decoding
        self.ready = False                  # the model is loaded and speech is being decoded
        self.closed = False
        self.thread = threading.Thread(target=self._run, daemon=True, name="vosk")
        self.thread.start()

    def _run(self):
        try:
            import vosk
            recognizer = vosk.KaldiRecognizer(load(self.path), 16000)
            self.ready = True
            partial = ""
            while (data := self.audio.get()) is not None and not self.closed:
                if recognizer.AcceptWaveform(data):         # a pause ended the utterance
                    partial = ""
                    if text := json.loads(recognizer.Result()).get("text"):
                        self._emit(("final", text, True))
                        self._emit(("utterance_end",))
                else:
                    text = json.loads(recognizer.PartialResult()).get("partial")
                    if text and text != partial:
                        partial = text
                        self._emit(("partial", text))
        except Exception as e:
            log.warning("decoding failed", exc_info=True)
            self._emit(("error", f"Offline speech: {e}"))

    def _emit(self, event):
        if not self.closed:
            self.on_event(event)

    def close(self):
        self.closed = True
        self.audio.put(None)


class STT:
    offline = True          # the Listener switches to this one when Deepgram can't be reached

    def __init__(self, cfg):
        self.path = model_path(cfg.get("model", NAME))
        if not importlib.util.find_spec("vosk"):
            raise RuntimeError("vosk is not installed")
        if not self.path.is_dir():
            raise RuntimeError(f"offline speech model missing: {self.path}")
        self.stream = None

    @property
    def ready(self):
        return bool(self.stream and self.stream.ready)

    def open(self, keyterms, on_event):
        self.close()
        self.stream = Stream(self.path, on_event)

    def send(self, data):
        if self.stream:
            self.stream.audio.put(data)

    def set_keyterms(self, terms):
        pass                # Vosk cannot boost words

    def close(self):
        if self.stream:
            self.stream.close()
            self.stream = None


def create(cfg):
    return STT(cfg)


if __name__ == "__main__":
    print(download())
