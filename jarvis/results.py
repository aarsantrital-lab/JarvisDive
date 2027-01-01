from dataclasses import dataclass, field


@dataclass
class Result:
    ok: bool
    message: str = ""
    options: list = field(default_factory=list)   # [(label, Route)]
    marks: list = field(default_factory=list)     # screen points for the arrows, same order
    question: bool = False                        # the next clause answers this
    panel: tuple = None                           # (title, [html lines]) for the results panel
    badges: list = None                           # screen points to number; [] clears them
    hush: bool = False
    missed: bool = False        # found nothing by that name; the planner may understand it better                           # media is starting: stop listening until the next wake word
    rejected: str = ""          # not found by any means: why, for the missed-command log
    then: object = None                           # with question=True: answer text -> Route
