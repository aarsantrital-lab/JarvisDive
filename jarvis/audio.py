"""Sounds, media ducking, and the mic loop: wake -> session -> STT -> segmenter -> pipeline."""
import collections
import functools
import importlib
import logging
import math
import os
import re
import socket
import struct
import threading
import time
import wave


from . import comthread, config
from .router import STOP, TAIL, normalize
from .segment import Segmenter

log = logging.getLogger("audio")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

OFFLINE = re.compile(r"getaddrinfo|timed out|1011|unreachable|10054|10060")     # a speech error that means "no internet"
RETRY_ONLINE = 60       # seconds on offline speech before Deepgram is tried again
NO_SOCKET = 10          # seconds without a connection that also mean offline: slow timeouts report after the session ended


class Sounds:
    def __init__(self):
        self.muted = False
        self.until = 0.0
        self.cache = {}
        try:
            import pygame
            pygame.mixer.init()
            self.mixer = pygame.mixer
            tick = config.SOUNDS / "ask.wav"     # placeholder until a real ask pop exists
            if not tick.exists():
                with wave.open(str(tick), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(22050)
                    w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(i * 0.25) * math.exp(-i / 200))) for i in range(1100)))
        except Exception as e:
            log.warning("no sound: %s", e)
            self.mixer = None

    def play(self, name):
        if self.muted or not self.mixer:
            return
        if name not in self.cache:
            path = next(iter(config.SOUNDS.glob(f"{name}.*")), None)
            self.cache[name] = self.mixer.Sound(str(path)) if path else None
        if sound := self.cache[name]:
            sound.play()
            self.until = time.monotonic() + min(sound.get_length(), 1.2)

    def playing(self):
        return time.monotonic() < self.until


class Ducker:
    """Lower other apps' volume while listening and put it back afterwards."""

    def __init__(self, level):
        self.level, self.saved = level, []
        self.lock = threading.Lock()

    def duck(self, on):
        comthread.post(lambda: self._duck(on))

    def _duck(self, on):
        try:
            from pycaw.pycaw import AudioUtilities
            with self.lock:
                if on and not self.saved:
                    for s in AudioUtilities.GetAllSessions():
                        if s.Process and s.Process.pid != os.getpid():
                            old = s.SimpleAudioVolume.GetMasterVolume()
                            self.saved.append((s.SimpleAudioVolume, old))
                            s.SimpleAudioVolume.SetMasterVolume(old * self.level, None)
                elif not on:
                    for volume, old in self.saved:
                        if abs(volume.GetMasterVolume() - old * self.level) < 0.02:   # leave a level the user just set
                            volume.SetMasterVolume(old, None)
                    self.saved = []
        except Exception as e:
            log.warning("ducking failed: %s", e)


def others_playing():
    """Is another program making sound right now? Its speech must not become commands."""
    try:
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        return any(s.Process and s.Process.pid != os.getpid() and s._ctl.QueryInterface(IAudioMeterInformation).GetPeakValue() > 0.02
                   for s in AudioUtilities.GetAllSessions())
    except Exception:
        log.debug("audio meter failed", exc_info=True)
        return False


def offline_recognizer():
    """The recognizer under stt.offline in models.yaml, or None when it can't run (model not downloaded)."""
    try:
        cfg = config.load("models")["stt"]["offline"]
        return importlib.import_module(f".adapters.{cfg['adapter']}", __package__).create(cfg)
    except Exception as e:
        log.debug("no offline speech: %s", e)
        return None


class Listener:
    def __init__(self, wake, stt, pipeline, keyterms, sounds, ui, settings, wake_threshold):
        self.wake, self.stt, self.pipeline, self.keyterms = wake, stt, pipeline, keyterms
        self.sounds, self.ui, self.threshold = sounds, ui, wake_threshold
        self.idle_after = settings.get("session_idle_seconds", 30)
        self.ducker = Ducker(settings.get("duck_volume", 0.25))
        self.segmenter = Segmenter()
        self.muted = False
        self.in_session = False
        self.last_heard = 0.0
        self.cooldown = 0.0
        self.stopped_text = ""
        self.stream = None
        self.reconnected = -1e9
        self.hands_free = config.read_json("handsfree.json", {}).get("on", False)
        self.ambient = False            # this session was opened by hands-free, not by the wake word
        self.noisy_at = -1e9
        self.lock = threading.RLock()
        self.active = None              # the recognizer of the current session
        self.offline = None             # the offline one, built when first needed
        self.offline_broken = False
        self.offline_until = 0.0
        self.probing = False
        self.unheard = None             # recent audio Deepgram hasn't answered, replayed if it proves unreachable
        self.generation = 0
        self.opened = 0.0
        self.announced = False

    def start(self):
        self._offline_stt()             # so the first wake word doesn't pay for it
        self._open_mic()
        threading.Thread(target=self._watch, daemon=True, name="session").start()

    def _open_mic(self):
        import sounddevice as sd
        self.stream = sd.InputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1280,
                                     callback=self._callback)
        self.stream.start()
        self.last_frame = time.monotonic()

    def _callback(self, data, *_):
        self.last_frame = time.monotonic()
        try:
            self.frame(data[:, 0].copy())
        except Exception:                       # an error here would silently kill the stream
            log.exception("audio frame")

    def check_mic(self):
        """Reopen the microphone if it stopped delivering sound."""
        if self.stream is None or time.monotonic() - getattr(self, "last_frame", 0) < 5:
            return
        log.warning("microphone went quiet; reopening")
        try:
            import sounddevice as sd
            self.stream.close(ignore_errors=True)
            sd._terminate()
            sd._initialize()
            self._open_mic()
        except Exception as e:
            log.warning("mic reopen failed: %s", e)
            self.last_frame = time.monotonic()      # try again in a few seconds

    def frame(self, pcm):
        if self.muted:
            return
        # Chimes are not speech, so Deepgram ignores them; muting here would eat the user's first words.
        if self.in_session:
            data, stt = pcm.tobytes(), self._stt()
            stt.send(data)
            if stt is not self.offline:             # only Deepgram time is billed
                self._meter(len(pcm) / 16000)
                if (unheard := self.unheard) is not None:      # read once: another thread may drop it
                    unheard.append(data)
        elif time.monotonic() > self.cooldown and not self.sounds.playing() and self.wake.primary.score(pcm) >= self.threshold:
            self.begin()

    def set_hands_free(self, on):
        self.hands_free = on
        config.write_json("handsfree.json", {"on": on})
        if on:
            self.ambient = True
            self.ducker.duck(False)
        else:
            self.end()

    def _hands_free_tick(self):
        """Hands-free listens while the laptop is quiet; during a video or song it waits for the wake word."""
        now = time.monotonic()
        if self.in_session and not self.ambient:
            return
        if others_playing():
            self.noisy_at = now
            if self.in_session and not self.pipeline.busy and now - self.last_heard > 2:
                self.end()
        elif not self.in_session and not self.muted and now - self.noisy_at > 2 and now > self.cooldown:
            self.begin(ambient=True)

    def speaking(self):
        check = getattr(getattr(self.pipeline, "executor", None), "speaking", None)
        return bool(check and check())

    def _meter(self, seconds):
        self.seconds = getattr(self, "seconds", 0.0) + seconds

    def _offline_stt(self):
        if self.offline is None and not self.offline_broken:
            self.offline = offline_recognizer()
        return self.offline

    def _stt(self):
        return self.active or self.stt.primary

    def _open(self, stt, replay=()):
        """Open a recognizer for this session; events from the one it replaces are ignored from now on."""
        source = self.generation + 1
        stt.open(self.keyterms.current(), functools.partial(self.on_event, source=source))
        for data in replay:
            stt.send(data)
        self.active, self.generation, self.opened = stt, source, time.monotonic()
        self.unheard = None if stt is self.offline else collections.deque(maxlen=150)      # 12 seconds

    def _go_offline(self):
        """Move the current session to offline speech; False when there is nothing to move to."""
        stt, old = self._offline_stt(), self.active
        if not stt or stt is old:
            return False
        try:
            self._open(stt, list(self.unheard or ()))   # words said while Deepgram was failing are not lost
        except Exception as e:
            log.warning("offline speech failed: %s", e)
            return False
        if old:
            old.close()
        self.last_heard = time.monotonic()
        self.offline_until = self.last_heard + RETRY_ONLINE
        self._announce()
        return True

    def _announce(self):
        if not self.announced:              # once per outage
            self.announced = True
            self.ui.status("asking", "No internet: using offline speech")

    def begin(self, ambient=False):
        with self.lock:
            if self.in_session:
                return
            self.ambient = ambient
            if not ambient:
                self.sounds.play("wake")
            self.wake.primary.reset()
            self.segmenter.reset()
            self.last_heard = time.monotonic()
            offline = self._offline_stt()
            no_key = not getattr(self.stt, "items", True)       # Deepgram was never set up
            use_offline = bool(offline) and (no_key or self.offline_until > 0)
            try:
                self._open(offline if use_offline else self.stt.primary)
            except Exception as e:
                self.cooldown = time.monotonic() + (30 if ambient else 3)
                self.ui.status("asking", f"Speech is off: {e}. Type with the Spotlight hotkey")
                self.sounds.play("error")
                return
            self.in_session = True
            self.ui.status("listening")
            if no_key and use_offline:
                self._announce()
            if not ambient:
                self.ducker.duck(True)

    def end(self):
        with self.lock:
            if not self.in_session:
                return
            self.in_session = False
            self.stopped_text = ""
            for clause in self.segmenter.flush():
                self._submit(clause)
            self._stt().close()
            self.active = None
            self.wake.primary.reset()
            self.cooldown = time.monotonic() + 1.0
            self._save_usage()
            self.ducker.duck(False)
            self.ui.status("idle")

    def _save_usage(self):
        usage = config.read_json("deepgram.json", {"seconds": 0.0})
        usage["seconds"] += getattr(self, "seconds", 0.0)
        self.seconds = 0.0
        config.write_json("deepgram.json", usage)

    def set_muted(self, muted):
        self.muted = muted
        if muted:
            self.end()

    def _submit(self, clause):
        if self.stopped_text and TAIL.sub("", normalize(clause)).lower() == self.stopped_text:
            self.stopped_text = ""
            return                          # already acted on from the partial
        key, now = TAIL.sub("", normalize(clause)).lower(), time.monotonic()
        last, self.last_clause = getattr(self, "last_clause", ("", 0.0)), (key, now)
        if key == last[0] and now - last[1] < 1.5 and re.match(r"(?:open|launch|start|switch to|play) ", key):
            return
        clause = self.keyterms.correct(clause)
        self.pipeline.submit(clause, "ambient") if self.ambient else self.pipeline.submit(clause)

    def on_event(self, event, source=None):
        with self.lock:
            if not self.in_session or source not in (None, self.generation):    # a recognizer we left may still talk
                return
            kind = event[0]
            local = self.offline is not None and self.active is self.offline
            if kind == "error":
                log.warning(event[1])
                if local:                           # a recognizer that fails is no fallback: stop using it
                    self.offline, self.offline_broken = None, True
                offline = not local and OFFLINE.search(event[1])
                if offline and self._go_offline():
                    return
                if not local and time.monotonic() - self.reconnected > 60:     # one quiet retry per minute
                    self.reconnected = time.monotonic()
                    try:
                        self._open(self._stt())
                        return
                    except Exception as e:
                        log.warning("reconnect failed: %s", e)
                self.end()
                if self.hands_free:                 # don't retry in a tight loop
                    self.cooldown = time.monotonic() + 30
                if offline and time.monotonic() - getattr(self, "told_offline", -1e9) < 300:
                    return                          # say it once, not on every retry
                if offline:
                    self.told_offline = time.monotonic()
                self.ui.status("asking", "No internet, so speech is paused. Typing in Spotlight still works" if offline else event[1])
                self.sounds.play("error")
                return
            if kind == "utterance_end":
                clauses = self.segmenter.flush()
            else:
                text = event[1]
                if text:
                    self.last_heard = time.monotonic()
                    self.ui.status("listening", "", text)
                    if not local:                           # Deepgram is answering, so we are online
                        if (buffer := self.unheard) is not None:
                            buffer.clear()
                        self.announced = False
                said = TAIL.sub("", normalize(text)).lower()
                if self.speaking() and said not in STOP and said not in ("stop reading", "quiet", "be quiet", "shut up"):
                    self.segmenter.reset()          # that's our own voice reading aloud
                    return
                if kind == "partial" and said in STOP and said != "cancel" and not self.stopped_text:      # "cancel my alarm" is not a panic
                    self.stopped_text = said
                    self.pipeline.halt()
                # hands-free while something else is making sound: that's a video talking, not the user
                if self.hands_free and self.ambient and said not in STOP and time.monotonic() - self.noisy_at < 1.5:
                    self.segmenter.reset()
                    return
                if getattr(self.pipeline, "dictating", False):     # dictation keeps sentences whole
                    self.segmenter.reset()
                    clauses = [text] if kind == "final" and text else []
                else:
                    clauses = self.segmenter.interim(text) if kind == "partial" else self.segmenter.final(text, event[2])
            for clause in clauses:
                self._submit(clause)
            if kind != "partial":
                self.stopped_text = ""          # that utterance is over; the next "stop" counts again

    def _probe(self):
        """Is Deepgram reachable again? Stay on offline speech until it is."""
        try:
            socket.create_connection(("api.deepgram.com", 443), 3).close()
            self.offline_until = 0.0
        except OSError:
            self.offline_until = time.monotonic() + RETRY_ONLINE
        finally:
            self.probing = False

    def _watch(self):
        import comtypes
        comtypes.CoInitialize()
        ready = False
        while True:
            time.sleep(0.25)
            self.check_mic()
            if self.hands_free:
                self._hands_free_tick()
            if expire := getattr(self.pipeline, "expire", None):
                expire()
            if 0 < self.offline_until < time.monotonic() and not self.probing:
                self.probing = True
                threading.Thread(target=self._probe, daemon=True).start()
            if not self.in_session:
                ready = False
                continue
            stt = self.active
            if not ready and (getattr(stt, "ready", False) or getattr(getattr(stt, "stream", None), "ws", None)):
                ready = True
                if not self.ambient:
                    self.sounds.play("listening")
            if not ready and time.monotonic() - self.opened > NO_SOCKET:
                with self.lock:
                    if self.in_session and not self._go_offline():
                        self.opened = time.monotonic()  # nothing to switch to: don't ask again for a while
            elif self.ambient and stt and stt is self.offline and getattr(self.stt, "items", True) and not self.pipeline.busy \
                    and not self.offline_until and time.monotonic() - self.last_heard > 2:
                self.end()                              # hands-free reopens at once, on Deepgram again
                continue
            if self.pipeline.busy or self.pipeline.pending or self.pipeline.followup or getattr(self.pipeline, "dictating", False) \
                    or getattr(self.pipeline, "studying", False):
                self.last_heard = max(self.last_heard, time.monotonic() - self.idle_after + 4)
            if not (self.hands_free and self.ambient) and time.monotonic() - self.last_heard > self.idle_after:
                self.end()
