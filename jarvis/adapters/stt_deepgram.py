"""Deepgram Nova-3 live stream. Events: ("partial", text), ("final", text, speech_final), ("utterance_end",), ("error", msg)."""
import json
import logging
import os
import queue
import socket
import threading
import time
import urllib.parse

from websockets.sync.client import connect

from .. import keyterms as kt

log = logging.getLogger("deepgram")


class Stream:
    def __init__(self, cfg, terms, on_event):
        self.cfg, self.on_event = cfg, on_event
        self.audio = queue.Queue()          # buffers speech while the socket is still connecting
        self.ws = None
        self.configuring = False
        self.next_terms = None
        self.closed = False
        params = [("model", cfg["model"]), ("language", cfg.get("language", "en")), ("encoding", "linear16"),
                  ("sample_rate", 16000), ("channels", 1), ("interim_results", "true"), ("smart_format", "true"),
                  ("endpointing", cfg.get("endpointing_ms", 400)), ("utterance_end_ms", 1000), ("vad_events", "true")]
        params += [("keyterm", t) for t in kt.fit([terms])]
        self.url = (os.environ.get("DEEPGRAM_URL") or cfg.get("url", "wss://api.deepgram.com/v1/listen")) + "?" + urllib.parse.urlencode(params)
        threading.Thread(target=self._run, daemon=True, name="stt").start()

    def _run(self):
        try:
            key = os.environ[self.cfg["key_env"]]
            with self._connect(key) as ws:
                self.ws = ws
                reader = threading.Thread(target=self._read, args=(ws,), daemon=True)
                reader.start()
                while not self.closed:
                    try:
                        ws.send(self.audio.get(timeout=3))
                    except queue.Empty:
                        ws.send(json.dumps({"type": "KeepAlive"}))
                ws.send(json.dumps({"type": "CloseStream"}))
                reader.join(2)
        except Exception as e:
            if not self.closed:
                self.on_event(("error", f"Deepgram: {e}"))

    def _connect(self, key):
        """Retry a network blip with backoff; speech queues up meanwhile."""
        host = urllib.parse.urlsplit(self.url).hostname
        for wait in (0.5, 1, 2, 4, None):
            try:
                return connect(self.url, additional_headers={"Authorization": f"Token {key}"}, open_timeout=self.cfg.get("timeout", 8))
            except OSError as e:
                what = "DNS lookup failed" if isinstance(e, socket.gaierror) else "connect failed"
                log.warning("%s for %s: %s", what, host, e)
                if wait is None or self.closed:
                    raise
                time.sleep(wait)

    def _read(self, ws):
        try:
            for raw in ws:
                self.handle(json.loads(raw))
        except Exception as e:
            if not self.closed:
                self.on_event(("error", f"Deepgram: {e}"))

    def handle(self, msg):
        kind = msg.get("type")
        if kind == "Results":
            text = msg["channel"]["alternatives"][0]["transcript"]
            if msg.get("is_final"):
                self.on_event(("final", text, bool(msg.get("speech_final"))))
            elif text:
                self.on_event(("partial", text))
        elif kind == "UtteranceEnd":
            self.on_event(("utterance_end",))
        elif kind in ("ConfigureSuccess", "ConfigureFailure"):
            if kind == "ConfigureFailure":
                log.warning("keyterm update rejected: %s", msg.get("code"))
            self.configuring = False
            if self.next_terms is not None:
                terms, self.next_terms = self.next_terms, None
                self.set_keyterms(terms)

    def send(self, data):
        self.audio.put(data)

    def set_keyterms(self, terms):
        if not self.ws or self.configuring:          # one update in flight; the newest list wins
            self.next_terms = terms
            return
        self.configuring = True
        self.ws.send(json.dumps({"type": "Configure", "keyterms": kt.fit([terms])}))

    def close(self):
        self.closed = True


class STT:
    def __init__(self, cfg):
        if not os.environ.get(cfg["key_env"]):
            raise RuntimeError(f"{cfg['key_env']} is not set")
        self.cfg, self.stream = cfg, None

    def open(self, keyterms, on_event):
        self.close()
        self.stream = Stream(self.cfg, keyterms, on_event)

    def send(self, data):
        if self.stream:
            self.stream.send(data)

    def set_keyterms(self, terms):
        if self.stream:
            self.stream.set_keyterms(terms)

    def close(self):
        if self.stream:
            self.stream.close()
            self.stream = None


def create(cfg):
    return STT(cfg)
