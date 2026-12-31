"""JARVIS's game players: chess and 2048. `Games` is a mixin for the Executor."""
import re

from .. import winio
from ..router import act


class Games:
    chess_session = None                    # the chess game being followed, so "stop" then "play" resumes it
    played_2048 = False
    _game_stop = None

    @property
    def game_stop(self):
        """Names of games told to stop."""
        if self._game_stop is None:
            self._game_stop = set()
        return self._game_stop

    def game_screen(self, hwnd):
        from .board import Screen
        return Screen(hwnd)

    def do_chess(self, command="start", color="", elo=None, confirmed=False):
        from . import chess_player
        with winio.turbo_pointer():
            return chess_player.run(self, command, color or "", elo, confirmed)

    def do_2048(self, command="start", target=None):
        from . import game2048
        with winio.turbo_pointer():
            result = game2048.run(self, command, target)
        # no game on screen: open one and try once more
        if command == "start" and not result.ok and "can't see a 2048 grid" in result.message and hasattr(self, "do_open_url") \
                and self.do_open_url("https://play2048.co").ok:
            winio.wait_for(lambda: False, 2.5, self.halted)
            self.check()
            with winio.turbo_pointer():
                result = game2048.run(self, command, target)
        return result


TOOLBOX = [("Games", "Chess", "Plays the board on screen, against a computer only.", "play chess"),
           ("Games", "2048", "Plays until the 2048 tile.", "play 2048")]


CATALOG = {
    "chess": ("play chess on screen against a computer opponent (start, stop, or move = make one best move)",
              {"command": ["start", "stop", "move"], "color": ["white", "black", None], "elo": "int?"}),
    "2048": ("play the 2048 game on screen until the target tile", {"command": ["start", "stop"], "target": "int?"}),
}

_CHESS = r"(?:chess|chest|ches)"                     # not "chase"
_THE = r"(?: (?:a|an|the|this|that|my|one))?"
_SIDE = r"(white|black)"
_ELO = r"(?: (?:at|with|on))?(?: (?:an? )?(?:elo|rating|level)(?: of)?)? (\d{3,4})(?: (?:elo|rating|level))?"
_2048 = (r"(?:2,? ?048|(?:2|two|to) ?(?:0|zero|oh) ?(?:4|four|for) ?(?:8|eight|ate)|"
         r"(?:20|twenty)[ -]?(?:48|forty[ -]?(?:eight|ate))|(?:2|two) thousand(?: and)? (?:48|forty[ -]?eight))")


def match(body):
    """body: a normalized clause without trailing punctuation. Returns a Route or None."""
    t = re.sub(r"[.!?,]+$", "", " ".join(body.lower().split()))
    t = re.sub(r" (?:for me|please)$", "", t)

    def m(pattern):
        return re.fullmatch(pattern, t)

    # 2048
    if m(rf"(?:stop|end|quit|exit)(?: (?:playing|solving))?(?: the| this)?(?: game(?: of)?)? {_2048}(?: game)?"):
        return act("2048", "Stopping 2048", command="stop")
    if x := m(rf"(?:(?:keep )?(?:play|playing)|solve|beat|win|finish|complete|start(?: playing| solving)?){_THE}(?: game of)? {_2048}"
              r"(?: game| puzzle)?(?: (?:to|until|till|up to)(?: the)? (\d{3,5})(?: tile)?)?"):
        args = {"command": "start"}
        if x[1]:
            args["target"] = int(x[1])
        return act("2048", "Playing 2048", **args)

    # chess: stopping
    if m(rf"(?:stop|end|quit|exit)(?: playing)?(?: the| this| my)?(?: game of)? {_CHESS}(?: game| match)?") or \
            m(r"stop playing(?: (?:the|this) game)?|stop the game"):
        return act("chess", "Stopping", command="stop")

    # one move
    if m(rf"(?:make|play|do){_THE}(?: (?:next|best))? {_CHESS} move") or \
            m(rf"(?:make|play|do){_THE}(?: (?:next|best))? move (?:in|on|at)(?: the| this| my)? {_CHESS}(?: game| board)?") or \
            m(rf"move for me (?:in|on)(?: the| this)? {_CHESS}(?: game| board)?"):
        return act("chess", "Making a move", command="move")

    def start(color=None, elo=None):
        args = {"command": "start"}
        if color:
            args["color"] = color
        if elo:
            args["elo"] = int(elo)
        return act("chess", "Playing chess", **args)

    if x := m(rf"(?:you (?:play|are|be|take)(?: as| with)?(?: the)? {_SIDE}(?: pieces)?)(?: (?:in|at) {_CHESS})?"):
        return start(x[1])
    if x := m(rf"play (?:as )?{_SIDE} pieces|play as {_SIDE}(?: (?:in|at) {_CHESS})?"):
        return start(x[1] or x[2])
    if x := m(rf"(?:you )?(?:play|start(?: playing)?|win){_THE}(?: game of)?(?: {_SIDE} in)?(?: online)? {_CHESS}(?: game| match)?"
              rf"(?: against (?:the )?(?:computer|bot|stockfish|ai))?(?: (?:as|with)(?: the)? {_SIDE}(?: pieces)?)?"
              r"(?: on (?:chess\.com|lichess(?:\.org)?|this (?:site|page|website)|(?:my|the) screen))?"
              rf"(?:{_ELO})?"):
        return start(x[1] or x[2], x[3])
    return None
