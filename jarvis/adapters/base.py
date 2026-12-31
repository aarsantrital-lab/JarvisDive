"""Role interfaces, adapter registry, and the fallback chain.

An adapter module in this package defines create(cfg) returning an object with the methods of its role:
  wake:    score(pcm16_1280_samples: np.ndarray) -> float ; reset()
  stt:     open(keyterms, on_event) ; send(bytes) ; set_keyterms(list) ; close()
  intent:  classify(text) -> [(label, probability), ...] best first
  planner: complete(messages, timeout) -> str
  vision:  complete(messages, timeout) -> str
  ocr:     read(image) -> [(text, (x, y, w, h)), ...]
"""
import collections
import importlib
import logging
import re
import socket
import threading
import time

from .. import config

log = logging.getLogger("adapters")
ROLES = {"wake": ["score", "reset"], "stt": ["open", "send", "set_keyterms", "close"], "intent": ["classify"],
         "planner": ["complete"], "vision": ["complete"], "ocr": ["read"]}


def online():
    try:
        socket.getaddrinfo("www.google.com", 443)
        return True
    except OSError:
        return False


class RateLimiter:
    """Sliding one-minute window. Callers wait their turn; it never raises."""

    def __init__(self, per_minute, clock=time.monotonic, sleep=time.sleep):
        self.per_minute, self.clock, self.sleep = per_minute, clock, sleep
        self.stamps = collections.deque()
        self.lock = threading.Lock()

    def used(self):
        now = self.clock()
        while self.stamps and now - self.stamps[0] >= 60:
            self.stamps.popleft()
        return len(self.stamps)

    def acquire(self):
        with self.lock:
            while self.used() >= self.per_minute:
                self.sleep(max(0.05, 60 - (self.clock() - self.stamps[0])))
            self.stamps.append(self.clock())


class Chain:
    def __init__(self, role, spec=None):
        spec = spec or config.load("models")[role]
        self.role = role
        self.timeout = spec.get("timeout", 10)
        self.retry = spec.get("retry", 0)
        self.items, self.errors = [], []
        self.cooling = {}            # adapter index -> time it may be tried again
        for cfg in spec["chain"]:
            try:
                obj = importlib.import_module(f"{__package__}.{cfg['adapter']}").create(dict(cfg, role=role))
                limiter = RateLimiter(cfg["per_minute"]) if cfg.get("per_minute") else None
                self.items.append((cfg, obj, limiter))
            except Exception as e:
                self.errors.append(f"{cfg['adapter']}: {e}")
                log.warning("%s adapter %s unavailable: %s", role, cfg["adapter"], e)

    @property
    def primary(self):
        if not self.items:
            raise RuntimeError(f"no {self.role} adapter: {'; '.join(self.errors)}")
        return self.items[0][1]

    def call(self, method, *args, **kwargs):
        errors = list(self.errors)
        now = time.monotonic()
        order = list(enumerate(self.items))
        ready = [x for x in order if self.cooling.get(x[0], 0) <= now] or order
        for index, (cfg, obj, limiter) in ready:
            for _ in range(self.retry + 1):
                try:
                    if limiter:
                        limiter.acquire()
                    return getattr(obj, method)(*args, **kwargs)
                except Exception as e:
                    errors.append(f"{cfg['adapter']}/{cfg.get('model', '')}: {e}")
                    log.warning("%s failed: %s", self.role, errors[-1][:200])
                    if re.search(r"getaddrinfo|NameResolution", str(e)) and not online():
                        raise RuntimeError(f"all {self.role} adapters failed: no internet") from e
                    rest = 900 if "429" in str(e) else 120 if re.search(r"HTTP 5\d\d|timed out|Failed to establish", str(e)) else 0
                    if rest:                    # don't keep paying for a route that is out or down
                        self.cooling[index] = time.monotonic() + rest
                        break
        raise RuntimeError(f"all {self.role} adapters failed: {'; '.join(errors)}")
