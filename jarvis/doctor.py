"""`python -m jarvis doctor`: what works and what is missing."""
import os

from . import config


def checks(live):
    def mic():
        import sounddevice as sd
        return sd.query_devices(kind="input")["name"]

    def intent():
        from .adapters.base import Chain
        top = Chain("intent").primary.classify("scroll down")[0]
        assert top[0] == "scroll", top
        return f"scroll {top[1]:.3f}"

    def wake():
        from .adapters.base import Chain
        Chain("wake").primary
        return "hey_jarvis loaded"

    def sounds():
        missing = [n for n in ("wake", "listening", "done", "error", "send") if not (config.SOUNDS / f"{n}.mp3").exists()]
        assert not missing, f"missing {missing}"
        return "5 sounds (ask pop is a placeholder)"

    def role(name):
        def check():
            from .adapters.base import Chain
            chain = Chain(name)
            chain.primary
            if live and name in ("planner", "vision"):
                chain.call("complete", [{"role": "user", "content": "Reply with ok"}], timeout=chain.timeout)
            return ", ".join(c.get("model", c["adapter"]) for c, _, _ in chain.items)
        return check

    def key(name):
        def check():
            assert os.environ.get(name), "not set"
            return "set"
        return check

    def ocr():
        from PIL import Image, ImageDraw, ImageFont

        from .adapters.base import Chain
        image = Image.new("RGB", (240, 60), "white")
        ImageDraw.Draw(image).text((10, 10), "JARVIS 42", fill="black", font=ImageFont.truetype("segoeui.ttf", 30))
        text = " ".join(t for t, _ in Chain("ocr").call("read", image))
        assert "42" in text, f"read {text!r}"
        return "reads text"

    yield from [("microphone", mic), ("intent model", intent), ("wake word", wake), ("sounds", sounds), ("local OCR", ocr),
                ("DEEPGRAM_API_KEY", key("DEEPGRAM_API_KEY")), ("speech", role("stt")),
                ("Gmail (optional)", key("GMAIL_APP_PASSWORD")),
                ("planner", role("planner")), ("screen vision", role("vision"))]


def report(live=True):
    lines = []
    for name, check in checks(live):
        try:
            lines.append(f"OK    {name}: {check()}")
        except Exception as e:
            lines.append(f"FAIL  {name}: {config.redact(e)[:160]}")
    return "\n".join(lines)
