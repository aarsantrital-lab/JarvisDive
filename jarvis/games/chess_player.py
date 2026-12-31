"""Playing chess on whatever 2D board is on screen: read it, think with Stockfish, click the move.

Engine help against a person is cheating, so this only ever plays computer opponents (see fair_play).
"""
import hashlib
import io
import logging
import re
import subprocess
import time
import urllib.parse
import urllib.request
import zipfile

import chess
import chess.engine
import numpy as np

from .. import config
from ..pipeline import Halted
from ..results import Result
from ..router import act
from . import board as vision

log = logging.getLogger("chess")

# fair play ---------------------------------------------------------------------------------------------------------

REFUSAL = ("I only play against computer opponents, because using an engine against a person is cheating. "
           "Try Play Computer on chess.com, or Play with the computer on lichess.")
# sites where the board is normally another person (or a rated puzzle)
PEOPLE_SITES = ("chess24.com", "playchess.com", "chessclub.com", "freechess.org", "gameknot.com", "redhotpawn.com",
                "chesskid.com", "worldchess.com", "chess.org", "chessarena.com", "immortal.game", "itsyourturn.com",
                "play.chessbase.com", "chessfriends.com", "chessvariants.com", "gameknight.com", "chesstempo.com")


def _on(host, site):
    return host == site or host.endswith("." + site)


def _host(url):
    """The host of an address-bar value, which often has no scheme."""
    try:
        return (urllib.parse.urlsplit(url if "://" in url else "https://" + url).hostname or "").lower()
    except ValueError:
        return url


def fair_play(url, title, process, page_text=lambda: ""):
    """("ok" | "ask" | "refuse", why). Only "ask" may be overridden by the user saying it is a computer."""
    url, title = url.strip(), (title or "").lower()
    if re.search(r"\blive chess\b", title):
        return "refuse", REFUSAL
    if not url:
        if re.search(r"chess\.com|lichess", title) and process in ("chrome.exe", "msedge.exe", "brave.exe", "firefox.exe"):
            return "refuse", "I can't read this page's address, so I can't tell who you're playing. " + REFUSAL
        return "ask", ""
    low = url.lower()
    if low.startswith("file:") or re.match(r"[a-z]:[\\/]", low):
        return "ok", ""
    try:
        parts = urllib.parse.urlsplit(low if "://" in low else "https://" + low)
        host, path = (parts.hostname or "").rstrip("."), parts.path
    except ValueError:
        return "ask", ""
    if host in ("localhost", "::1") or host.endswith(".localhost") or re.fullmatch(r"127(\.\d{1,3}){3}", host):
        return "ok", ""
    if _on(host, "chess.com"):
        bots = r"/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:play/(?:computer|bots|coach)|game/computer|computer)(?:/.*)?"
        return ("ok", "") if re.fullmatch(bots, path) else ("refuse", REFUSAL)
    if _on(host, "lichess.org") or _on(host, "lichess.dev"):
        # a game address (not TV, puzzles, studies) whose page names the built-in computer
        game = re.fullmatch(r"/[a-z0-9]{8}(?:[a-z0-9]{4})?(?:/(?:white|black))?/?", path)
        if game and re.search(r"stockfish level \d", page_text().lower()):
            return "ok", ""
        return "refuse", REFUSAL
    if any(_on(host, site) for site in PEOPLE_SITES):
        return ("ok", "") if re.search(r"computer|/bots?\b", path) else ("refuse", REFUSAL)
    return "ask", ""


# the engine --------------------------------------------------------------------------------------------------------

STOCKFISH_URL = ("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/"
                 "stockfish-windows-x86-64-universal.zip")
STOCKFISH_SHA256 = "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7"
STOCKFISH = config.DATA / "engines" / "stockfish.exe"


def fetch_stockfish(status=lambda *a: None, check=lambda: None):
    """The official Stockfish build, downloaded once and verified against a pinned checksum."""
    if STOCKFISH.exists():
        return STOCKFISH
    status("Downloading Stockfish", "About 80 MB, first time only")
    STOCKFISH.parent.mkdir(parents=True, exist_ok=True)
    data, digest = io.BytesIO(), hashlib.sha256()
    with urllib.request.urlopen(STOCKFISH_URL, timeout=30) as response:
        while chunk := response.read(1 << 20):
            check()
            data.write(chunk)
            digest.update(chunk)
    if digest.hexdigest() != STOCKFISH_SHA256:
        raise OSError("the Stockfish download didn't match its checksum")
    with zipfile.ZipFile(data) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".exe"))
        partial = STOCKFISH.with_suffix(".tmp")
        partial.write_bytes(archive.read(name))
        partial.replace(STOCKFISH)
    return STOCKFISH


class Engine:
    def __init__(self, elo=None, status=lambda *a: None, check=lambda: None, movetime=0.2):
        self.sf, self.note, self.movetime = None, "", movetime
        try:
            path = fetch_stockfish(status, check)
            self.sf = chess.engine.SimpleEngine.popen_uci(str(path), timeout=30,
                                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if elo:
                option = self.sf.options["UCI_Elo"]
                level = max(option.min, min(option.max, int(elo)))
                self.sf.configure({"UCI_LimitStrength": True, "UCI_Elo": level})
                if level != int(elo):
                    self.note = f"Stockfish's strength goes from {option.min} to {option.max}, so I used {level}."
        except Halted:
            self.close()
            raise
        except Exception as e:
            log.warning("Stockfish unavailable: %s", e)
            self.close()
            self.note = "Stockfish isn't available, so I used my small built-in engine."

    def best(self, board):
        if self.sf:
            try:
                move = self.sf.play(board, chess.engine.Limit(time=self.movetime)).move
                if move:
                    return move
            except Exception as e:
                log.warning("Stockfish failed: %s", e)
                self.close()
                self.note = "Stockfish stopped working, so I switched to my small built-in engine."
        return simple_move(board)

    def close(self):
        engine, self.sf = self.sf, None
        if engine:
            try:
                engine.quit()
            except Exception:
                engine.close()


VALUES = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330, chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}


def _score(board):
    """Material plus a pull towards the centre and forward pawns, from the side to move."""
    total = 0
    for square, piece in board.piece_map().items():
        file, rank = chess.square_file(square), chess.square_rank(square)
        centre = 6 - (abs(2 * file - 7) + abs(2 * rank - 7)) // 2
        bonus = 0 if piece.piece_type in (chess.KING, chess.ROOK) else 6 * centre
        if piece.piece_type == chess.PAWN:
            bonus += 8 * (rank - 1 if piece.color else 6 - rank)
        value = VALUES[piece.piece_type] + bonus
        total += value if piece.color == board.turn else -value
    return total


def _search(board, depth, alpha, beta, deadline):
    if board.is_checkmate():
        return -100000 - depth
    if board.is_stalemate() or board.is_insufficient_material() or board.can_claim_threefold_repetition():
        return 0
    captures_only = depth <= 0
    if captures_only:
        standing = _score(board)
        if standing >= beta or depth <= -4:
            return standing
        alpha = max(alpha, standing)
    moves = list(board.generate_legal_captures() if captures_only else board.legal_moves)
    moves.sort(key=lambda m: (board.is_capture(m), m.promotion or 0), reverse=True)
    for move in moves:
        board.push(move)
        score = -_search(board, depth - 1, -beta, -alpha, deadline)
        board.pop()
        if score >= beta:
            return score
        alpha = max(alpha, score)
        if time.monotonic() > deadline:
            break
    return alpha


def simple_move(board, depth=3, seconds=2.0):
    """A small alpha-beta search for when Stockfish can't run."""
    board, deadline = board.copy(), time.monotonic() + seconds
    best, alpha = None, -10 ** 6
    for move in sorted(board.legal_moves, key=board.is_capture, reverse=True):
        board.push(move)
        score = -_search(board, depth - 1, -10 ** 6, -alpha, deadline)
        board.pop()
        if best is None or score > alpha:
            best, alpha = move, score
    return best


# following the game ------------------------------------------------------------------------------------------------

def occupancy(board):
    """What a camera can tell without recognising pieces: which squares hold white, which black."""
    return board.occupied_co[chess.WHITE], board.occupied_co[chess.BLACK]


def square_of(col, row, white_bottom):
    return chess.square(col, 7 - row) if white_bottom else chess.square(7 - col, row)


def cell_of(square, white_bottom):
    file, rank = chess.square_file(square), chess.square_rank(square)
    return (file, 7 - rank) if white_bottom else (7 - file, rank)


def _alike(a, b):
    union = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / union) if union else 0.0


class Tracker:
    """The position we believe is on screen, and how this board looks."""

    def __init__(self, board, white_bottom, threshold, templates, grid):
        self.board, self.white_bottom, self.threshold = board, white_bottom, threshold
        self.templates, self.grid = templates, grid
        self.reading, self.host = None, ""

    def see(self, reading):
        """Screen-order readings -> (white bitboard, black bitboard)."""
        white = black = 0
        for index, cell in enumerate(reading):
            if cell.occupied:
                bit = 1 << square_of(index % 8, index // 8, self.white_bottom)
                if cell.white > self.threshold:
                    white |= bit
                else:
                    black |= bit
        self.reading = reading
        return white, black

    def promoted(self, move, color):
        """Which piece stands where a pawn just promoted, judged by shape."""
        if self.reading is None or not self.templates:
            return chess.QUEEN
        col, row = cell_of(move.to_square, self.white_bottom)
        mask = self.reading[row * 8 + col].mask
        scores = {kind: _alike(mask, self.templates[color, kind])
                  for kind in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT) if (color, kind) in self.templates}
        best = max(scores, key=scores.get, default=chess.QUEEN)
        return best if scores.get(best, 0) > 0.6 else chess.QUEEN

    def infer(self, board, seen, plies=2):
        """The legal moves that turn `board` into what is seen: [] for no change, None if nothing explains it."""
        if occupancy(board) == seen:
            return []

        def one():
            hits = []
            for move in list(board.legal_moves):
                board.push(move)
                if occupancy(board) == seen:
                    hits.append(move)
                board.pop()
            if len(hits) > 1 and hits[0].promotion:
                kind = self.promoted(hits[0], board.turn)
                hits.sort(key=lambda m: m.promotion != kind)
            return hits[0] if hits else None

        if move := one():
            return [move]
        if plies > 1:
            for first in list(board.legal_moves):
                board.push(first)
                second = one()
                board.pop()
                if second:
                    return [first, second]
        return None


def start_tracking(reading, grid):
    """A Tracker if the board shows the starting position, or within one move by each side of it."""
    occupied = np.array([c.occupied for c in reading]).reshape(8, 8)
    if occupied[:2].sum() < 15 or occupied[6:].sum() < 15 or occupied[2:6].sum() > 2:
        return None
    top = [c.white for c in reading[:32] if c.occupied]
    bottom = [c.white for c in reading[32:] if c.occupied]
    if abs(np.mean(top) - np.mean(bottom)) < 0.2:
        return None
    white_bottom = bool(np.mean(bottom) > np.mean(top))
    threshold = float(np.median(top) + np.median(bottom)) / 2
    tracker = Tracker(chess.Board(), white_bottom, threshold, {}, grid)
    seen = tracker.see(reading)
    moves = tracker.infer(tracker.board, seen)
    if moves is None:
        return None
    for move in moves:
        tracker.board.push(move)
    masks = {}
    for square, piece in tracker.board.piece_map().items():
        col, row = cell_of(square, white_bottom)
        masks.setdefault((piece.color, piece.piece_type), []).append(reading[row * 8 + col].mask)
    tracker.templates = {key: np.mean(found, axis=0) >= 0.5 for key, found in masks.items()}
    return tracker


def resume(old, reading, grid):
    """Pick up a game we were already following (the user said stop, then play again)."""
    if not old or old.board.is_game_over():
        return None
    moves = old.infer(old.board, old.see(reading))
    if moves is None:
        return None
    for move in moves:
        old.board.push(move)
    old.grid = grid
    return old


GAME_OVER = re.compile(r"\b(?:is victorious|won by \w+|wins by \w+|won on time|you won|you lost|white wins|black wins|"
                       r"white won|black won|game aborted|draw by \w+|game over)\b", re.I)


class ChessGame:
    GAP = 0.12                  # two looks this far apart must agree before the board counts as still
    POLL = 0.15
    VERIFY = 5.0                # for our own move to show up
    PATIENCE = 20 * 60          # for the opponent
    LOST = 45                   # of a board no legal move explains

    def __init__(self, screen, tracker, engine, color, status=lambda *a: None, check=lambda: None, guard=lambda: None):
        self.screen, self.tracker, self.engine, self.color = screen, tracker, engine, color
        self.status, self.check, self.guard = status, check, guard
        self.board, self.origin, self.moving_since = tracker.board, (0, 0), None
        self.frame, self.baseline = None, None

    def observe(self):
        """(white, black) bitboards once the board has stopped moving; None while it animates."""
        first, _ = self.screen.capture()
        self.screen.sleep(self.GAP)
        self.frame, self.origin = self.screen.capture()
        grid = self.tracker.grid
        if vision.changed(grid.crop(first), grid.crop(self.frame)):
            self.moving_since = self.moving_since or self.screen.clock()
            if self.screen.clock() - self.moving_since < 3:     # something that never stops blinking mustn't block us
                return None
        self.moving_since = None
        if grid.crop(self.frame).size == 0:
            return None
        return self.tracker.see(vision.read_board(self.frame, grid))

    def wait_focus(self):
        if self.screen.focused():
            return True
        self.status("Paused", "Click back on the chess window")
        end = self.screen.clock() + self.PATIENCE
        while self.screen.clock() < end:
            self.check()
            self.screen.sleep(0.3)
            if self.screen.focused():
                return True
        return False

    def park(self):
        if park := getattr(self.screen, "park", None):
            grid = self.tracker.grid
            (x0, y0), (x1, y1) = grid.box(0, 0)[:2], grid.box(7, 7)[2:]
            park((x0, y0, x1, y1))

    def click_square(self, square):
        col, row = cell_of(square, self.tracker.white_bottom)
        x, y = self.tracker.grid.center(col, row)
        self.check()
        return self.screen.click(self.origin[0] + x, self.origin[1] + y)

    def landed(self, move, limit):
        """Watch until the board shows our move (perhaps already answered); record what happened."""
        after = self.board.copy()
        after.push(move)
        start, end, chose = self.screen.clock(), self.screen.clock() + limit, False
        while self.screen.clock() < end:
            self.check()
            self.screen.sleep(self.POLL / 2)
            seen = self.observe()
            if seen is not None:
                if seen == occupancy(after):
                    self.board.push(move)
                    return True
                if seen != occupancy(self.board) and (reply := self.tracker.infer(after, seen, plies=1)):
                    self.board.push(move)
                    self.board.push(reply[0])
                    return True
            if move.promotion and not chose and self.screen.clock() - start > 0.6:
                chose = self.click_square(move.to_square)       # the chooser's first entry, the queen, sits here
                end = self.screen.clock() + limit
        return False

    def perform(self, move):
        for attempt in (1, 2):
            self.check()
            if not self.wait_focus():
                return False
            if self.frame is None:
                self.observe()
            if attempt == 2:                                    # the piece may still be selected
                if self.click_square(move.to_square) and self.landed(move, 1.5):
                    return True
            if not self.click_square(move.from_square):
                continue
            self.screen.sleep(0.15)
            if self.click_square(move.to_square):
                self.park()
                if self.landed(move, self.VERIFY):
                    return True
        return False

    def site_result(self):
        """Resignations and clocks end games without a move on the board; the page says so."""
        found = GAME_OVER.findall(self.screen.text())
        if self.baseline is None:
            self.baseline = len(found)
        return found[-1] if len(found) > self.baseline else None

    def wait_opponent(self):
        """Returns None once a move has been made, else why we stopped waiting."""
        end, odd_since, last_read = self.screen.clock() + self.PATIENCE, None, self.screen.clock()
        while self.screen.clock() < end:
            self.check()
            if not self.screen.focused() and not self.wait_focus():
                break
            self.screen.sleep(self.POLL)
            seen = self.observe()
            moves = None if seen is None else self.tracker.infer(self.board, seen)
            if moves:
                for move in moves:
                    self.board.push(move)
                return None
            now = self.screen.clock()
            if seen is not None:
                odd_since = (odd_since or now) if moves is None else None
            if odd_since and now - odd_since > 3:
                if grid := vision.find_board(self.frame):       # scrolled or resized
                    self.tracker.grid = grid
                if now - odd_since > self.LOST:
                    return "I lost track of the board. If the game is still on, start a new one and ask me again."
            if now - last_read >= (2 if odd_since else 6):       # look sooner if something covers the board
                last_read = now
                if over := self.site_result():
                    return f"The game is over ({over.lower()})."
        return "There was no reply for a long time, so I stopped."

    def panel(self):
        if not self.board.move_stack:
            return None
        text = self.board.root().variation_san(self.board.move_stack)
        return "Chess", [line.strip() for line in re.split(r"(?=\b\d+\. )", text) if line.strip()]

    def finished(self):
        outcome = self.board.outcome()
        if outcome.winner is None:
            what = outcome.termination.name.replace("_", " ").lower()
            return f"The game is a draw ({what})."
        side = "white" if self.color else "black"
        return f"Checkmate. I won as {side}." if outcome.winner == self.color else f"Checkmate. I lost as {side}."

    def play(self, once=False):
        self.park()
        self.site_result()                                      # what the page already said before we began
        while True:
            self.check()
            if self.board.is_game_over():
                return Result(True, self.finished(), panel=self.panel())
            if why := self.guard():
                return Result(False, why, panel=self.panel())
            if self.board.turn == self.color:
                move = self.engine.best(self.board)
                if move.promotion:
                    move = chess.Move(move.from_square, move.to_square, chess.QUEEN)
                name = self.board.san(move)
                self.status(f"Your move: {name}")
                if not self.perform(move):
                    return Result(False, f"I couldn't get {name} onto the board, so I stopped.", panel=self.panel())
                if once:
                    return Result(True, f"Played {name}.", panel=self.panel())
            else:
                if once:
                    return Result(False, "It isn't our turn yet: the opponent is to move.")
                self.status("Waiting for opponent")
                if why := self.wait_opponent():
                    return Result(True, why, panel=self.panel())


# the action --------------------------------------------------------------------------------------------------------

def begin_bot_game(screen, url, check):
    """chess.com opens its computer page behind "Play the bots" and a Play button: press them for the user."""
    import win32gui
    hwnd = getattr(screen, "hwnd", None)
    if "chess.com/play/computer" not in url.lower() or not isinstance(hwnd, int) or not win32gui.IsWindow(hwnd):
        return
    from ..bridge import elements
    for name in ("Start", "Play"):
        check()
        button = next((e for e in elements(screen.hwnd) if e.role == "button" and e.name == name and e.rect[2] > 150), None)
        if button and screen.click(*button.center):
            screen.sleep(2.0)


def _windows(executor):
    found = []
    for hwnd in (executor.window(), None):
        hwnd = hwnd or executor.browser()
        if hwnd and hwnd not in found:
            found.append(hwnd)
    return found


def run(executor, command="start", color="", elo=None, confirmed=False, engine=None):
    if command == "stop":
        executor.game_stop.add("chess")
        if executor.chess_session is None:
            return Result(False, "I'm not playing chess right now.", missed=True)
        return Result(True, "Stopped playing chess.")
    executor.game_stop.discard("chess")

    def check():
        executor.check()
        if "chess" in executor.game_stop:
            raise Halted

    check()
    screen = grid = None
    refused = ""
    for hwnd in _windows(executor):
        candidate = executor.game_screen(hwnd)
        url = candidate.url()
        verdict, why = fair_play(url, candidate.title(), candidate.process(), candidate.text)
        if verdict == "refuse":
            refused = refused or why
            break
        if not candidate.focused() and not candidate.focus():
            continue
        frame, _ = candidate.capture()
        if grid := vision.find_board(frame):
            screen = candidate
            break
    if refused:
        return Result(False, refused)
    if not screen:
        return Result(False, "I can't see a chess board. Open the game so the whole board is visible, then ask again.")
    if verdict == "ask" and not confirmed:
        choice = act("chess", "Playing chess", command=command, color=color or "", elo=elo, confirmed=True)
        return Result(True, "Is your opponent a computer? I only play against computers.",
                      options=[("Yes, it's a computer", choice)])

    begin_bot_game(screen, url, check)
    tracker = None
    for attempt in range(6):
        check()
        first, _ = screen.capture()
        screen.sleep(0.2)
        frame, _ = screen.capture()
        grid = vision.find_board(frame) or grid
        if attempt < 5 and vision.changed(grid.crop(first), grid.crop(frame)):
            continue                                            # a piece is still sliding
        reading = vision.read_board(frame, grid)
        tracker = start_tracking(reading, grid) or resume(executor.chess_session, reading, grid)
        if tracker or attempt >= 2:
            break
        screen.sleep(0.4)
    if not tracker:
        return Result(False, "The board isn't at the starting position. Start a new game, then ask me again.")
    previous = executor.chess_session
    executor.chess_session = tracker

    if color in ("white", "black"):
        ours = color == "white"
    elif tracker is previous and hasattr(tracker, "color"):
        ours = tracker.color
    else:
        ours = tracker.white_bottom                             # sites put the player at the bottom
    tracker.color = ours

    host = [url]

    def guard():
        """Re-check whenever the address changes: the user may have moved on to a game against a person."""
        now = screen.url()
        if not now:                                             # unreadable for a moment, or not a browser
            return REFUSAL if "live chess" in screen.title().lower() else None
        if now == host[0]:
            return None
        verdict, why = fair_play(now, screen.title(), screen.process(), screen.text)
        if verdict == "refuse":
            return why
        if verdict == "ask" and host[0] and _host(now) != _host(host[0]):
            return "The page changed to another site, so I stopped."
        host[0] = now
        return None

    own = engine is None
    engine = engine or Engine(elo, executor.ui_status, check)
    try:
        result = ChessGame(screen, tracker, engine, ours, executor.ui_status, check, guard).play(once=command == "move")
        if engine.note:
            result.message = f"{result.message} {engine.note}"
        return result
    finally:
        if own:
            engine.close()
