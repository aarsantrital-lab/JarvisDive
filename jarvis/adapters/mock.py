"""One mock per role, for tests and for roles with no provider yet."""


class Wake:
    def __init__(self, cfg): self.value = cfg.get("score", 0.0)
    def score(self, pcm): return self.value
    def reset(self): self.value = 0.0


class STT:
    def __init__(self, cfg): self.terms, self.on_event = [], None
    def open(self, keyterms, on_event): self.terms, self.on_event = list(keyterms), on_event
    def send(self, data): pass
    def set_keyterms(self, terms): self.terms = list(terms)
    def close(self): self.on_event = None


class Intent:
    def __init__(self, cfg): pass
    def classify(self, text): return [("wait_nothing", 1.0), ("chat", 0.0), ("incomplete", 0.0)]


class LLM:
    def __init__(self, cfg):
        self.reply, self.fail = cfg.get("reply", "ok"), cfg.get("fail", False)

    def complete(self, messages, timeout=20):
        if self.fail:
            raise RuntimeError("mock failure")
        return self.reply


class OCR:
    def __init__(self, cfg): pass
    def read(self, image): return []


def create(cfg):
    return {"wake": Wake, "stt": STT, "intent": Intent, "planner": LLM, "vision": LLM, "ocr": OCR}[cfg["role"]](cfg)
