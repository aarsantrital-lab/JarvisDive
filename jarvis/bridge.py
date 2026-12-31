"""Reads the screen: UIA/DOM controls, local OCR, redaction, and the planner's state packet.
All rects are physical screen pixels (x, y, w, h)."""
import logging
import re
import time
from dataclasses import dataclass

import win32gui

from . import config, winio

log = logging.getLogger("bridge")
TYPES = {50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link", 50006: "image", 50007: "listitem",
         50011: "menuitem", 50013: "radio", 50019: "tab", 50020: "text", 50024: "treeitem", 50029: "dataitem", 50030: "document",
         50031: "splitbutton", 50026: "group"}
CLICKABLE = {"button", "checkbox", "combobox", "edit", "link", "listitem", "menuitem", "radio", "tab", "treeitem", "dataitem", "splitbutton"}
OTP_CONTEXT = re.compile(r"\botp\b|one[- ]time|verification code|security code|passcode|\bcode is\b", re.I)


@dataclass
class Element:
    name: str
    role: str
    rect: tuple
    password: bool = False
    source: str = "uia"
    url: str = ""               # link target in browser pages

    @property
    def center(self):
        x, y, w, h = self.rect
        return x + w // 2, y + h // 2


def elements(hwnd, limit=900):
    """Like _walk, but Chromium builds its page tree only once asked, so wait for the content to appear."""
    for attempt in range(5):
        out = _walk(hwnd, limit)
        page = next((e.rect for e in out if e.role == "document"), None)
        inside = page and any(e.role != "document" and page[1] <= e.center[1] <= page[1] + page[3] for e in out)
        if winio.process_name(hwnd) in winio.BROWSERS:
            slow = not inside
        else:                       # Electron apps and Spotify build their tree only once someone asks
            slow = len(out) < 15 and winio.is_chromium(hwnd)
        if not slow or attempt == 4:
            return out
        time.sleep(0.4)


def _walk(hwnd, limit, offscreen=False):
    """One snapshot; retried because apps can change under us while UIA reads them."""
    import comtypes
    for attempt in range(4):
        try:
            return _snapshot(hwnd, limit, offscreen)
        except (OSError, comtypes.COMError) as e:
            log.warning("screen read failed (%d): %s", attempt + 1, e)
            time.sleep(0.3)
    return []


def _snapshot(hwnd, limit, offscreen):
    """Visible UIA controls (includes the DOM in Chromium and Firefox), fetched in one cached call."""
    import comtypes
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        uia = auto.uiautomation._AutomationClient.instance().IUIAutomation
        cache = uia.CreateCacheRequest()
        for prop in (30001, 30003, 30005, 30019, 30022, 30045):   # rect, type, name, isPassword, isOffscreen, value
            cache.AddProperty(prop)
        found = None
        for attempt in range(3):
            try:
                found = uia.ElementFromHandle(hwnd).FindAllBuildCache(4, uia.CreateTrueCondition(), cache)
                break
            except (OSError, comtypes.COMError) as e:
                log.debug("uia walk: %s", e)
        out = []
        for i in range(min(found.Length, 4000) if found else 0):
            el = found.GetElement(i)
            role = TYPES.get(el.CachedControlType)
            if not role or (el.CachedIsOffscreen and role != "document" and not offscreen):
                continue
            r = el.CachedBoundingRectangle
            name = (el.CachedName or "").strip()
            password = bool(el.CachedIsPassword)
            url = ""
            if role in ("link", "image", "listitem"):
                try:
                    value = el.GetCachedPropertyValue(30045)
                    url = value if isinstance(value, str) else ""
                except (OSError, comtypes.COMError):
                    pass
            if r.right - r.left < 3 or r.bottom - r.top < 3 or not (name or url or role in ("edit", "combobox")):
                continue
            out.append(Element(name[:120], role, (r.left, r.top, r.right - r.left, r.bottom - r.top), password, url=url[:300]))
            if len(out) >= limit:
                break
        return out


def page_text(hwnd):
    """Text of a browser page: the document's text if offered, else the names of its elements, scrolled-off ones included."""
    if text := winio.page_text(hwnd):
        return text
    els = elements(hwnd)                        # wakes the page's accessibility tree
    page = next((e.rect for e in els if e.role == "document"), None)
    if not page:
        return ""
    out = []
    for e in _walk(hwnd, 3000, offscreen=True):
        if e.role in ("text", "link", "listitem") and e.rect[1] >= page[1] and not e.password and (not out or e.name not in out[-1]):
            out.append(e.name)
    return "\n".join(out)[:20000]


def sensitive(blocks):
    """Which OCR blocks must never reach a cloud model."""
    otp = any(OTP_CONTEXT.search(t) for t, _ in blocks)
    return [(t, r) for t, r in blocks if config.redact(t) != t or (otp and re.search(r"(?<!\d)\d{4,8}(?!\d)", t))]


def clean(text, otp=False):
    text = config.redact(text)
    return re.sub(r"(?<!\d)\d{4,8}(?!\d)", "[redacted]", text) if otp else text


class Bridge:
    otp = False

    def __init__(self, ocr, vision):
        self.ocr, self.vision = ocr, vision

    def read_text(self, image, origin=(0, 0)):
        ox, oy = origin
        ours = winio.own_rects()        # never "find" a button in our own notch or panel
        blocks = [(t, (x + ox, y + oy, w, h)) for t, (x, y, w, h) in self.ocr.call("read", image)]
        return [(t, r) for t, r in blocks
                if not any(a <= r[0] + r[2] // 2 < c and b <= r[1] + r[3] // 2 < d for a, b, c, d in ours)]

    def safe_image(self, hwnd, around=None, half=0, otp=False):
        """A screenshot with passwords, keys and one-time codes painted over. Returns (image, (x, y, w, h)).
        around/half crop to a square first, so only the crop is read."""
        from PIL import ImageDraw
        image, rect = winio.window_image(hwnd)
        if around:
            left, top = around[0] - half, around[1] - half
            image = image.crop((left - rect[0], top - rect[1], left - rect[0] + 2 * half, top - rect[1] + 2 * half))
            rect = (left, top, 2 * half, 2 * half)
        hidden = [e.rect for e in elements(hwnd) if e.password]
        blocks = self.read_text(image, rect[:2])      # if OCR fails this raises, so nothing unredacted is sent
        hidden += [r for _, r in sensitive(blocks)]
        if otp:             # the words "verification code" may be outside this crop
            hidden += [r for t, r in blocks if re.search(r"(?<!\d)\d{4,8}(?!\d)", t)]
        self.otp = any(OTP_CONTEXT.search(t) for t, _ in blocks)
        draw = ImageDraw.Draw(image)
        for x, y, w, h in hidden:
            draw.rectangle([x - rect[0] - 4, y - rect[1] - 4, x - rect[0] + w + 4, y - rect[1] + h + 4], fill="black")
        return image, rect

    def packet(self, hwnd, goal, step="", last="", summary=True):
        """Compact, redacted description of the current state for the planner."""
        if not hwnd or not win32gui.IsWindow(hwnd):
            return {"goal": goal, "step": step, "app": "", "title": "", "controls": [], "last": last}
        els = elements(hwnd)
        browser = winio.process_name(hwnd) in winio.BROWSERS
        url = ""
        if browser:
            url = winio.address_bar(hwnd)
        usable = [e for e in els if (e.role in CLICKABLE or e.role == "text") and not e.password]
        otp = any(OTP_CONTEXT.search(e.name) for e in usable)
        controls, seen = [], set()
        for e in sorted(usable, key=lambda e: e.role not in CLICKABLE):
            key = (e.role, e.name)
            if key not in seen:
                seen.add(key)
                controls.append(f"{e.role}: {clean(e.name, otp)[:80]}")
        packet = {"goal": goal, "step": step, "app": winio.process_name(hwnd), "title": clean(winio.title(hwnd), otp),
                  "url": clean(url.split("?")[0], otp), "focused": clean(winio.focused_name(), otp), "controls": controls[:120], "last": last}
        if len(controls) < 15:                      # gaps: fill with OCR, then a short vision summary
            try:
                image, rect = self.safe_image(hwnd)
                packet["ocr"] = [t for t, _ in self.read_text(image)][:60]
                if summary and len(packet["ocr"]) < 4:
                    packet["vision"] = self.describe(image, "In two sentences, what is on this screen and what can be clicked?")[:400]
            except Exception as e:
                log.warning("gap fill failed: %s", e)
        return packet

    def describe(self, image, question):
        return self.vision.call("complete", [{"role": "user", "content": [
            {"type": "text", "text": question}, {"type": "image_url", "image_url": {"url": winio.data_url(image)}}]}],
            timeout=self.vision.timeout)
