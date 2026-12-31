"""Cleaning what speech recognition hands us, before any rule or model sees it."""
import re

LEAD = re.compile(r"^(?:(?:(?:hey|ok|okay)[\s,]+)?jarvis(?![-_\w]|\.\w)|and then|and also|and|then|also|please|pls|okay|ok|so|now(?! playing)|yo|um+|uh+|like(?=,|$)|"
                  r"can you|could you|would you|can we|could we|will you|i want you to|i want to|i wanna|i need you to|i(?:'d| would) like(?: you)? to|"
                  r"go ahead and|just|let's|lets|kindly|quickly|alright|all right)\b[\s,]*", re.I)
TAIL = re.compile(r"(?:[\s,]+(?:please|pls|for me|right now|now|na|bro|yaar|hai|instead|thanks|thank you|will you|okay|ok)|(?:\s*,\s*jarvis))*[\s.?!,;]*$", re.I)

# Words the recognizer splits or mangles. Applied for matching only; typed and searched text keeps the original.
FIXES = [(r"note ?pad", "notepad"), (r"note bad", "notepad"), (r"you ?tube", "youtube"), (r"insta ?gram", "instagram"),
         (r"(?:pomo ?doro|pomodora|pomadoro|promodoro|pomidoro|pomo dora|pom a doro|tomato timer)", "pomodoro"),
         (r"what'?s ?app", "whatsapp"), (r"g ?mail", "gmail"), (r"anti[- ]?gravity", "antigravity"), (r"spot ?if ?(?:i|y)", "spotify"),
         (r"v ?s ?code", "vs code"), (r"wi[- ]fi", "wifi"), (r"blue tooth", "bluetooth"), (r"m ?s paint", "ms paint"),
         (r"promo ?doro", "pomodoro"), (r"flash cards?", "flashcards"), (r"key ?board", "keyboard"), (r"full[- ]screen", "full screen"), (r"down ?loads", "downloads")]
_FIXES = [(re.compile(rf"\b{a}\b", re.I), b) for a, b in FIXES]

ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                   "sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_NUMBER = re.compile(rf"\b(?:(?:{'|'.join(TENS)})(?:[- ](?:{'|'.join(list(ONES)[1:10])}))?|{'|'.join(ONES)}|hundred|a hundred|one hundred)\b", re.I)
# Commands whose words are content: never rewrite those.
VERBATIM = re.compile(r"^(?:ask|tell|type|write|note|take a note|make a note|draft|reply|message|say|remember|when(?:ever)? i say|add)\b", re.I)


def normalize(text):
    text = re.sub(r"^(Open|Close)(?=[A-Z][a-z])", r"\1 ", text.strip())      # "OpenExcalidraw"
    text = re.sub(r"(?i)^hear (?=(?:everything|all|this|that|the)\b)", "clear ", text)
    text = re.sub(r"(?i)^sort for ", "search for ", text)
    text = re.sub(r"(?i)\b(the) (?:\w+ ?)?(?:\.\.\.|\u2026) (?=(?:the )?(?:first|second|third|fourth|fifth|last)\b)", r"\1 ", text)
    previous = None
    while previous != text:
        previous, text = text, LEAD.sub("", text)
    return text


def tidy(text):
    """Trailing courtesy and punctuation removed, common mishearings joined, 'example dot com' made an address."""
    text = TAIL.sub("", text)
    if VERBATIM.match(text):
        return text
    for pattern, replacement in _FIXES:
        text = pattern.sub(replacement, text)
    return re.sub(r"(?<=\w) dot (com|org|net|io|np|edu|gov|in|ai|dev|app)\b", r".\1", text, flags=re.I)


def digits(text):
    """'twenty five minutes' -> '25 minutes'. 'open the second one' is left alone (ordinals are not numbers)."""
    def value(match):
        words = match[0].lower().replace("-", " ").split()
        if words[-1] == "hundred":
            return "100"
        return str(sum(TENS.get(w, ONES.get(w, 0)) for w in words))
    return _NUMBER.sub(value, text)
