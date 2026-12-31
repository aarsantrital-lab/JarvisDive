"""Offline tests for the game players: screenshots are drawn with PIL, the "sites" are Python objects.

Nothing here touches the real mouse, keyboard or windows.
"""
import functools
import math
import random
import time
from pathlib import Path

import chess
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from jarvis import catalog, games
from jarvis.games import board as vision
from jarvis.games import chess_player as cp
from jarvis.games import game2048 as g2
from jarvis.pipeline import Halted

# drawing chess boards -----------------------------------------------------------------------------------------------

THEMES = {                      # light, dark, last-move on light, last-move on dark, page
    "green": ((235, 236, 208), (115, 149, 82), (245, 246, 130), (185, 202, 67), (49, 46, 43)),
    "brown": ((240, 217, 181), (181, 136, 99), (205, 210, 106), (170, 162, 58), (22, 21, 18)),
    "blue": ((222, 227, 230), (140, 162, 173), (195, 216, 135), (146, 177, 102), (255, 255, 255)),
    "grey": ((204, 204, 204), (136, 136, 136), (210, 214, 150), (150, 158, 100), (240, 240, 240)),
    "wood": ((226, 196, 150), (160, 112, 70), (232, 220, 120), (178, 158, 60), (40, 40, 48)),
}


def circle(x, y, r):
    return [(x + r * math.cos(a / 24 * math.tau), y + r * math.sin(a / 24 * math.tau)) for a in range(24)]


def poly(text):
    values = [float(v) for v in text.split()]
    return list(zip(values[::2], values[1::2]))


SHAPES = {          # in the 45x45 space of the usual piece sets
    chess.PAWN: [circle(22.5, 13, 5.8), poly("17.5 19 27.5 19 30.5 24 31.5 32 35 32 35 39 10 39 10 32 13.5 32 14.5 24")],
    chess.ROOK: [poly("11 8 16 8 16 12 20 12 20 8 25 8 25 12 29 12 29 8 34 8 34 18 30 21 30 31 34 35 34 39 11 39 11 35 15 31 15 21 11 18")],
    chess.KNIGHT: [poly("13 39 13 35 14 29 20 25 23 19 17 22 12 23 8 18 17 8 18 3 23 7 30 9 34 16 36 24 36 39")],
    chess.BISHOP: [circle(22.5, 7, 3), poly("22.5 10 29 16 33 22 32 27 29.5 30 32.5 35 32.5 39 12.5 39 12.5 35 15.5 30 13 27 12 22 16 15")],
    chess.QUEEN: [poly("7 13 14 26 15 9 20 25 22.5 6 25 25 30 9 31 26 38 13 33 33 33 39 12 39 12 33")],
    chess.KING: [poly("20.5 3 24.5 3 24.5 7 28.5 7 28.5 11 24.5 11 24.5 16 29 13 35 15 37.5 20 35 26 33 32 32.5 39 12.5 39 12 32 9 26 7.5 20 11 15 16 13 20.5 16 20.5 11 16.5 11 16.5 7 20.5 7")],
}
FONT_GLYPHS = {chess.PAWN: "\u265f", chess.KNIGHT: "\u265e", chess.BISHOP: "\u265d", chess.ROOK: "\u265c",
               chess.QUEEN: "\u265b", chess.KING: "\u265a"}
SYMBOL_FONT = Path(r"C:\Windows\Fonts\seguisym.ttf")


def font(size, name="arialbd.ttf"):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size)


@functools.lru_cache(maxsize=256)
def piece_image(kind, color, size, style):
    big = size * 4
    im = Image.new("RGBA", (big, big))
    d = ImageDraw.Draw(im)
    fill = (249, 249, 249, 255) if color else (86, 83, 82, 255)
    edge = (50, 48, 46, 255) if color else (30, 30, 30, 255)
    width = max(2, round(big * 1.5 / 45))
    if style == "font":
        d.text((big / 2, big / 2), FONT_GLYPHS[kind], font=ImageFont.truetype(str(SYMBOL_FONT), round(big * 0.82)),
               fill=fill, anchor="mm", stroke_width=width, stroke_fill=edge)
    else:
        for points in SHAPES[kind]:
            scaled = [(x * big / 45, y * big / 45) for x, y in points]
            d.polygon(scaled, fill=fill)
            d.line(scaled + scaled[:2], fill=edge, width=width, joint="curve")
    return im.resize((size, size), Image.LANCZOS)


def draw_board(board, theme="green", s=64, at=(180, 90), white_bottom=True, marks=(), coords=True, page=(1280, 860),
               style="poly", dots=(), moving=None, chooser=None):
    """A web page with a board in it. moving = (from, to, fraction); chooser = (square, color)."""
    light, dark, mark_light, mark_dark, back = THEMES[theme]
    im = Image.new("RGB", page, back)
    d = ImageDraw.Draw(im)
    x0, y0 = at
    ink = (128, 128, 128)
    for i in range(12):                                         # page clutter: menu, clocks, move list
        d.text((20, 40 + i * 34), ["Play", "Puzzles", "Learn", "Watch", "News", "Social"][i % 6], font=font(18), fill=ink)
    side = x0 + 8 * s + 24
    d.rounded_rectangle((side, y0, side + 220, y0 + 56), 6, fill=(90, 90, 90))
    d.text((side + 20, y0 + 12), "10:00", font=font(30), fill=(255, 255, 255))
    for i in range(10):
        d.text((side, y0 + 90 + i * 28), f"{i + 1}.  Nf3   Nc6", font=font(17), fill=ink)
    d.text((x0, y0 - 34), "Computer (1200)", font=font(18), fill=ink)

    def place(square):
        file, rank = chess.square_file(square), chess.square_rank(square)
        col, row = (file, 7 - rank) if white_bottom else (7 - file, rank)
        return x0 + col * s, y0 + row * s

    rng = np.random.default_rng(1)
    for square in chess.SQUARES:
        x, y = place(square)
        is_light = (chess.square_file(square) + chess.square_rank(square)) % 2 == 1
        colour = (mark_light if is_light else mark_dark) if square in marks else (light if is_light else dark)
        d.rectangle((x, y, x + s - 1, y + s - 1), fill=colour)
        if theme == "wood":
            for line in rng.integers(0, s, 14):
                shade = int(rng.integers(-9, 9))
                d.line((x, y + line, x + s - 1, y + line), fill=tuple(max(0, min(255, c + shade)) for c in colour))
        if coords:
            label = dark if is_light else light
            if (x - x0) == 0:
                d.text((x + 3, y + 1), str(chess.square_rank(square) + 1), font=font(max(9, s // 6)), fill=label)
            if y - y0 == 7 * s:
                d.text((x + s - 3, y + s - 1), "abcdefgh"[chess.square_file(square)], font=font(max(9, s // 6)),
                       fill=label, anchor="rd")
    for square, piece in board.piece_map().items():
        x, y = place(square)
        if moving and square == moving[1]:
            fx, fy = place(moving[0])
            x, y = round(fx + (x - fx) * moving[2]), round(fy + (y - fy) * moving[2])
        im.paste(piece_image(piece.piece_type, piece.color, s, style), (x, y), piece_image(piece.piece_type, piece.color, s, style))
    for square in dots:
        x, y = place(square)
        overlay = Image.new("RGBA", (s, s))
        ImageDraw.Draw(overlay).ellipse((s * 0.34, s * 0.34, s * 0.66, s * 0.66), fill=(0, 0, 0, 60))
        im.paste(overlay, (x, y), overlay)
    if chooser:
        square, color = chooser
        x, y = place(square)
        down = 1 if y == y0 else -1
        for k, kind in enumerate((chess.QUEEN, chess.KNIGHT, chess.ROOK, chess.BISHOP)):
            box = (x, y + down * k * s, x + s - 1, y + down * k * s + s - 1)
            d.ellipse(box, fill=(250, 250, 250), outline=(120, 120, 120))
            im.paste(piece_image(kind, color, s, style), box[:2], piece_image(kind, color, s, style))
    return im


def position(*sans):
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board


BOARD_CASES = [
    dict(theme="green", s=64, at=(180, 90)),
    dict(theme="brown", s=85, at=(333, 77), marks=(chess.E2, chess.E4)),
    dict(theme="blue", s=41, at=(147, 203), coords=False),
    dict(theme="grey", s=96, at=(231, 61), white_bottom=False, marks=(chess.D7, chess.D5)),
    dict(theme="wood", s=72, at=(402, 133)),
    dict(theme="green", s=110, at=(60, 45), page=(1400, 960), dots=(chess.E3, chess.E4)),
    dict(theme="blue", s=57, at=(701, 299), white_bottom=False, page=(1600, 900), marks=(chess.A2, chess.A4, chess.H7, chess.H5)),
    dict(theme="brown", s=33, at=(91, 57), page=(700, 420)),
]
if SYMBOL_FONT.exists():
    BOARD_CASES += [dict(theme="green", s=70, at=(200, 100), style="font"),
                    dict(theme="brown", s=55, at=(410, 180), style="font", white_bottom=False)]


@pytest.mark.parametrize("case", BOARD_CASES, ids=lambda c: f"{c['theme']}-{c['s']}-{c.get('style', 'poly')}")
def test_board_is_found_and_read(case):
    board = position() if case.get("style") else position("e4", "d5")
    image = draw_board(board, **case)
    grid = vision.find_board(image)
    assert grid, "no board"
    x0, y0 = case["at"]
    assert abs(grid.x - x0) <= 2.5 and abs(grid.y - y0) <= 2.5, (grid, case["at"])
    assert abs(grid.size - case["s"]) <= 0.6, grid
    tracker = cp.start_tracking(vision.read_board(image, grid), grid)
    assert tracker, "position not recognised"
    assert tracker.white_bottom == case.get("white_bottom", True)
    assert cp.occupancy(tracker.board) == cp.occupancy(board)


def test_no_board_on_an_ordinary_page():
    im = Image.new("RGB", (1200, 800), (255, 255, 255))
    d = ImageDraw.Draw(im)
    for row in range(30):
        d.text((40, 20 + row * 26), "The quick brown fox jumps over the lazy dog 1234567890 " * 2, font=font(18), fill=(20, 20, 20))
    for i in range(5):
        d.rectangle((900, 40 + i * 140, 1100, 150 + i * 140), fill=(30 * i, 90, 200))
    assert vision.find_board(im) is None


def test_midgame_is_not_a_start_position():
    board = position("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5")
    image = draw_board(board)
    grid = vision.find_board(image)
    assert cp.start_tracking(vision.read_board(image, grid), grid) is None


def track(board, **kwargs):
    image = draw_board(board, **kwargs)
    grid = vision.find_board(image)
    return cp.start_tracking(vision.read_board(image, grid), grid)


@pytest.mark.parametrize("sans", [
    ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "O-O", "Nf6"],
    ["d4", "d5", "Nc3", "Nc6", "Bf4", "Bf5", "Qd2", "Qd7", "O-O-O", "O-O-O"],
    ["e4", "a6", "e5", "d5", "exd6", "Qxd6"],                                      # en passant
    ["h4", "g5", "hxg5", "Nf6", "gxf6", "a6", "fxe7", "a5", "exd8=Q+", "Kxd8"],     # promotion
    ["b4", "a5", "bxa5", "h6", "a6", "h5", "axb7", "h4", "bxa8=N"],                 # under-promotion
])
@pytest.mark.parametrize("white_bottom", [True, False])
def test_moves_are_followed_from_the_screen(sans, white_bottom):
    tracker = track(chess.Board(), white_bottom=white_bottom)
    truth = chess.Board()
    for san in sans:
        move = truth.push_san(san)
        image = draw_board(truth, white_bottom=white_bottom, marks=(move.from_square, move.to_square))
        seen = tracker.see(vision.read_board(image, tracker.grid))
        found = tracker.infer(tracker.board, seen)
        assert found == [move], (san, found)
        tracker.board.push(move)


def test_two_moves_at_once_and_nonsense():
    tracker = track(chess.Board())
    both = position("e4", "c5")
    seen = tracker.see(vision.read_board(draw_board(both), tracker.grid))
    assert tracker.infer(tracker.board, seen) == list(both.move_stack)
    assert tracker.infer(tracker.board, cp.occupancy(tracker.board)) == []
    broken = chess.Board()
    broken.remove_piece_at(chess.D1)
    assert tracker.infer(tracker.board, cp.occupancy(broken)) is None


# a fake chess site --------------------------------------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.t = 100.0

    def clock(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class ChessSite(Clock):
    """Click-from, click-to; replies 600 ms later with a random move; animates; offers a promotion chooser."""
    ORIGIN = (40, 25)

    def __init__(self, seed=1, human=chess.WHITE, url="http://localhost/chess.html", lose_clicks=0, moves=(), **look):
        super().__init__()
        self.board = chess.Board()
        for san in moves:
            self.board.push_san(san)
        self.random, self.human, self.address, self.lose = random.Random(seed), human, url, lose_clicks
        self.look = dict(s=56, at=(120, 70), page=(900, 600), white_bottom=human == chess.WHITE, **look)
        self.selected, self.chooser, self.moved_at, self.reply_at = None, None, -10, None
        self.hwnd, self.clicks, self.cache, self.page_says = 1, 0, {}, ""
        if self.board.turn != human:
            self.reply_at = self.t + 0.6

    def step(self):
        if self.reply_at is not None and self.t >= self.reply_at:
            self.reply_at = None
            if moves := list(self.board.legal_moves):
                self.push(self.random.choice(moves))

    def push(self, move):
        self.board.push(move)
        self.moved_at, self.selected = self.t, None
        if self.board.turn != self.human:
            self.reply_at = self.t + 0.6

    def capture(self):
        self.t += 0.02
        self.step()
        last = self.board.move_stack[-1] if self.board.move_stack else None
        progress = (self.t - self.moved_at) / 0.18
        moving = (last.from_square, last.to_square, round(progress, 1)) if last and progress < 1 else None
        marks = {last.from_square, last.to_square} if last else set()
        dots = ()
        if self.selected is not None:
            marks.add(self.selected)
            dots = tuple(m.to_square for m in self.board.legal_moves if m.from_square == self.selected and not self.board.piece_at(m.to_square))
        key = (self.board.fen(), moving, frozenset(marks), dots, self.chooser)
        if key not in self.cache:
            chooser = (self.chooser.to_square, self.human) if self.chooser else None
            self.cache[key] = vision.pixels(draw_board(self.board, marks=marks, dots=dots, moving=moving,
                                                       chooser=chooser, **self.look))
        return self.cache[key], self.ORIGIN

    def click(self, x, y):
        self.step()
        self.clicks += 1
        if self.lose:
            self.lose -= 1
            return True
        (x0, y0), s = self.look["at"], self.look["s"]
        col, row = int((x - self.ORIGIN[0] - x0) // s), int((y - self.ORIGIN[1] - y0) // s)
        assert 0 <= col < 8 and 0 <= row < 8, "clicked outside the board"
        square = cp.square_of(col, row, self.look["white_bottom"])
        if self.chooser:
            if square == self.chooser.to_square:
                move, self.chooser = self.chooser, None
                self.push(move)
            return True
        if self.board.turn != self.human:
            return True
        for move in self.board.legal_moves:
            if move.from_square == self.selected and move.to_square == square:
                if move.promotion:
                    self.chooser = chess.Move(move.from_square, square, chess.QUEEN)
                else:
                    self.push(move)
                return True
        piece = self.board.piece_at(square)
        self.selected = square if piece and piece.color == self.human and square != self.selected else None
        return True

    def focused(self):
        return True

    def focus(self):
        return True

    def url(self):
        return self.address

    def title(self):
        return "JTEST chess"

    def process(self):
        return "chrome.exe"

    def text(self):
        return self.page_says


class Player(games.Games):
    """The bits of the Executor the games use."""

    def __init__(self, screen):
        self.screen, self.statuses, self.stop = screen, [], False

    def window(self):
        return self.screen.hwnd

    def browser(self):
        return self.screen.hwnd

    def game_screen(self, hwnd):
        return self.screen

    def check(self):
        if self.stop:
            raise Halted

    def halted(self):
        return self.stop

    def ui_status(self, label, detail=""):
        self.statuses.append(label)


class Quick(cp.Engine):
    def __init__(self):
        super().__init__(movetime=0.02)


@pytest.fixture(scope="module")
def engine():
    found = Quick()
    yield found
    found.close()


def play(site, engine, **kwargs):
    player = Player(site)
    result = cp.run(player, engine=engine, **kwargs)
    return player, result


@pytest.mark.parametrize("human", [chess.WHITE, chess.BLACK])
def test_a_whole_game_is_played_on_the_fake_site(engine, human):
    site = ChessSite(seed=3, human=human)
    if human == chess.BLACK:
        site.reply_at = site.t                                  # the computer has already opened
    player, result = play(site, engine)
    assert result.ok and site.board.is_checkmate(), result.message
    assert "I won" in result.message
    assert player.chess_session.board.move_stack[-4:] == site.board.move_stack[-4:]
    assert any(s.startswith("Your move: ") for s in player.statuses)
    assert "Waiting for opponent" in player.statuses
    assert result.panel[0] == "Chess" and result.panel[1][0].startswith("1.")


def test_one_move_then_resume_after_stopping(engine):
    site = ChessSite(seed=5)
    player, result = play(site, engine, command="move")
    assert result.ok and result.message.startswith("Played ") and len(site.board.move_stack) >= 1
    site.t += 2
    site.step()
    again = cp.run(player, engine=engine, command="move")
    assert again.ok, again.message
    assert len([m for m in site.board.move_stack]) >= 3
    assert cp.run(player, command="stop").ok


def test_stopping_halts_between_clicks(engine):
    site = ChessSite(seed=5)
    player = Player(site)
    original = site.click

    def click(x, y):
        player.stop = True
        return original(x, y)
    site.click = click
    with pytest.raises(Halted):
        cp.run(player, engine=engine)
    assert site.clicks == 1


def test_a_lost_click_is_retried(engine):
    site = ChessSite(seed=2, lose_clicks=2)
    _, result = play(site, engine, command="move")
    assert result.ok, result.message
    assert len(site.board.move_stack) >= 1


class Fixed:
    note = ""

    def __init__(self, uci):
        self.uci = uci

    def best(self, board):
        return chess.Move.from_uci(self.uci)


def test_promotion_chooser_gets_a_second_click():
    site = ChessSite()
    tracker = track(chess.Board())
    setup = chess.Board("4k3/1P6/8/8/8/8/6p1/4K3 w - - 0 1")
    site.board = setup.copy()
    image, _ = site.capture()
    tracker.board, tracker.grid = setup.copy(), vision.find_board(image)
    assert tracker.grid
    game = cp.ChessGame(site, tracker, Fixed("b7b8q"), chess.WHITE)
    result = game.play(once=True)
    assert result.ok, result.message
    assert site.board.piece_at(chess.B8) == chess.Piece(chess.QUEEN, chess.WHITE)
    assert tracker.board.move_stack[0] == chess.Move.from_uci("b7b8q")


def test_site_saying_the_game_is_over_stops_the_wait():
    site = ChessSite(human=chess.BLACK)
    site.reply_at = None                                        # the opponent never moves
    player = Player(site)
    original = site.sleep

    def sleep(seconds):
        original(seconds)
        if site.t > 115:
            site.page_says = "White resigned. Black is victorious"
    site.sleep = sleep
    result = cp.run(player, engine=Fixed("e7e5"))
    assert "game is over" in result.message and site.t < 150, result.message


def test_midgame_says_so(engine):
    site = ChessSite(moves=["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"])
    _, result = play(site, engine)
    assert not result.ok and "starting position" in result.message
    assert site.clicks == 0


def test_unknown_site_asks_and_live_site_refuses(engine):
    site = ChessSite(url="https://chess.example.org/table/9")
    player, result = play(site, engine, elo=1500)
    assert result.options and site.clicks == 0 and "computer" in result.message
    label, route = result.options[0]
    assert route.action == "chess" and route.args["confirmed"] is True and route.args["elo"] == 1500
    confirmed = cp.run(player, engine=engine, command="move", confirmed=True)
    assert confirmed.ok, confirmed.message

    live = ChessSite(url="chess.com/game/live/12345")
    _, refused = play(live, engine, confirmed=True)
    assert not refused.ok and "computer" in refused.message and live.clicks == 0


def test_leaving_for_a_live_game_stops_play(engine):
    site = ChessSite(seed=4, url="https://www.chess.com/play/computer")
    original = site.push

    def push(move):
        original(move)
        if len(site.board.move_stack) == 2:
            site.address = "https://www.chess.com/game/live/7"
    site.push = push
    _, result = play(site, engine)
    assert not result.ok and "cheating" in result.message
    assert len(site.board.move_stack) <= 3


def test_moving_to_another_unknown_site_stops_play(engine):
    site = ChessSite(seed=4, url="chess.example.org/table/9")
    original = site.push

    def push(move):
        original(move)
        if len(site.board.move_stack) == 2:
            site.address = "other.example.net/game"
    site.push = push
    _, result = play(site, engine, confirmed=True)
    assert not result.ok and "another site" in result.message, result.message


@pytest.mark.parametrize("url,title,text,verdict", [
    ("https://www.chess.com/play/computer", "", "", "ok"),
    ("chess.com/play/computer/komodo-25", "", "", "ok"),
    ("chess.com/game/computer/99", "", "", "ok"),
    ("chess.com/game/live/1234", "", "", "refuse"),
    ("chess.com/game/daily/1234", "", "", "refuse"),
    ("https://www.chess.com/play/online", "", "", "refuse"),
    ("chess.com/live", "", "", "refuse"),
    ("chess.com/play/online/new?action=createLiveChallenge", "", "", "refuse"),
    ("chess.com/puzzles/rated", "", "", "refuse"),
    ("https://lichess.org/abcdEFGH1234", "", "Stockfish level 3", "ok"),
    ("lichess.org/abcdEFGH", "", "Anonymous vs Bob (1500)", "refuse"),
    ("lichess.org/tv", "", "Stockfish level 3", "refuse"),
    ("lichess.org/training", "", "", "refuse"),
    ("https://chess24.com/en/game", "", "", "refuse"),
    ("http://localhost:8000/chess.html", "", "", "ok"),
    ("127.0.0.1:5500/tests/pages/chess.html", "", "", "ok"),
    ("file:///C:/x/tests/pages/chess.html", "", "", "ok"),
    ("C:/Users/x/tests/pages/chess.html", "", "", "ok"),
    ("https://localhost.evil.com/chess", "", "", "ask"),
    ("https://somechess.net/play", "", "", "ask"),
    ("", "Chess.com - Google Chrome", "", "refuse"),
    ("", "My Chess App", "", "ask"),
    ("https://example.com", "Live Chess - example", "", "refuse"),
])
def test_fair_play(url, title, text, verdict):
    assert cp.fair_play(url, title, "chrome.exe", lambda: text)[0] == verdict


def test_engines():
    mate = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    assert cp.simple_move(mate) == chess.Move.from_uci("d1d8")
    if cp.STOCKFISH.exists():
        real = cp.Engine(elo=800, movetime=0.05)
        try:
            assert real.sf and "1320" in real.note
            assert real.best(chess.Board()) in chess.Board().legal_moves
        finally:
            real.close()


# phrases ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("said,action,args", [
    ("play chess", "chess", {"command": "start"}),
    ("Play this chess game", "chess", {"command": "start"}),
    ("play a game of chess for me", "chess", {"command": "start"}),
    ("play chest", "chess", {"command": "start"}),
    ("you play black", "chess", {"command": "start", "color": "black"}),
    ("play chess as white", "chess", {"command": "start", "color": "white"}),
    ("play chess at 1500 elo", "chess", {"command": "start", "elo": 1500}),
    ("play chess against the computer", "chess", {"command": "start"}),
    ("make a chess move", "chess", {"command": "move"}),
    ("stop playing", "chess", {"command": "stop"}),
    ("stop playing chess", "chess", {"command": "stop"}),
    ("play 2048", "2048", {"command": "start"}),
    ("solve 2048", "2048", {"command": "start"}),
    ("play twenty forty eight", "2048", {"command": "start"}),
    ("play 20 48", "2048", {"command": "start"}),
    ("play 2 0 4 8", "2048", {"command": "start"}),
    ("solve two thousand and forty eight", "2048", {"command": "start"}),
    ("play 2048 until 4096", "2048", {"command": "start", "target": 4096}),
    ("stop 2048", "2048", {"command": "stop"}),
    ("stop playing twenty forty eight", "2048", {"command": "stop"}),
])
def test_phrases(said, action, args):
    route = games.match(said)
    assert route and (route.action, route.args) == (action, args), route


@pytest.mark.parametrize("said", ["play chase", "play despacito", "play black", "open 2048", "open chess.com",
                                  "search chess openings", "stop", "stop the video", "play a game", "make a move"])
def test_other_phrases_are_left_alone(said):
    assert games.match(said) is None


def test_catalog_never_passes_confirmed():
    catalog.CATALOG.update(games.CATALOG)
    try:
        assert catalog.clean_args("chess", {"command": "start", "confirmed": True, "elo": "1500"}) == {"command": "start", "elo": 1500}
        assert catalog.clean_args("2048", {"command": "stop"}) == {"command": "stop"}
    finally:
        for name in games.CATALOG:
            catalog.CATALOG.pop(name, None)


# drawing 2048 -------------------------------------------------------------------------------------------------------

CLASSIC = {"board": (187, 173, 160), "empty": (205, 193, 180), "page": (250, 248, 239), "dark": (119, 110, 101),
           "light": (249, 246, 242), "super": (60, 58, 50),
           "tiles": {2: (238, 228, 218), 4: (237, 224, 200), 8: (242, 177, 121), 16: (245, 149, 99), 32: (246, 124, 95),
                     64: (246, 94, 59), 128: (237, 207, 114), 256: (237, 204, 97), 512: (237, 200, 80),
                     1024: (237, 197, 63), 2048: (237, 194, 46)}}
NIGHT = {"board": (40, 40, 52), "empty": (58, 58, 72), "page": (18, 18, 24), "dark": (235, 235, 245), "light": (255, 255, 255),
         "super": (120, 0, 120),
         "tiles": {v: (30 + 18 * i, 90 + (37 * i) % 120, 150 - 9 * i) for i, v in enumerate([2 ** n for n in range(1, 12)])}}
PALE = {**CLASSIC, "board": (214, 205, 196), "empty": (224, 216, 208), "page": (238, 238, 238)}


@functools.lru_cache(maxsize=512)
def tile_image(value, size, name):
    theme = {"classic": CLASSIC, "night": NIGHT, "pale": PALE}[name]
    big = size * 3
    im = Image.new("RGBA", (big, big))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, big - 1, big - 1), big // 18, fill=theme["tiles"].get(value, theme["super"]))
    scale = 0.52 if value < 100 else 0.42 if value < 1000 else 0.33 if value < 10000 else 0.28
    d.text((big / 2, big / 2), str(value), font=font(round(big * scale)), anchor="mm",
           fill=theme["dark"] if value <= 4 else theme["light"])
    return im.resize((size, size), Image.LANCZOS)


def cell_at(i, size, at):
    gap = round(size * 0.14)
    return at[0] + gap + (i % 4) * (size + gap), at[1] + gap + (i // 4) * (size + gap)


def draw_2048(values, name="classic", size=106, at=(390, 170), page=(1280, 860), sprites=None, over=None):
    """sprites = [(value, x, y, scale, opacity)] replaces the still tiles while animating."""
    theme = {"classic": CLASSIC, "night": NIGHT, "pale": PALE}[name]
    im = Image.new("RGB", page, theme["page"])
    d = ImageDraw.Draw(im)
    gap = round(size * 0.14)
    side = 4 * size + 5 * gap
    d.text((at[0], at[1] - 100), "2048", font=font(64), fill=theme["dark"])
    for i, word in enumerate(("SCORE", "BEST")):
        box = (at[0] + side - 210 + i * 110, at[1] - 90, at[0] + side - 110 + i * 110, at[1] - 30)
        d.rounded_rectangle(box, 6, fill=theme["board"])
        d.text((box[0] + 50, box[1] + 30), f"{word}\n1234", font=font(16), fill=theme["light"], anchor="mm")
    d.rounded_rectangle((at[0], at[1], at[0] + side - 1, at[1] + side - 1), 8, fill=theme["board"])
    for i in range(16):
        x, y = cell_at(i, size, at)
        d.rounded_rectangle((x, y, x + size - 1, y + size - 1), size // 18, fill=theme["empty"])
    if sprites is None:
        sprites = [(v, *cell_at(i, size, at), 1.0, 1.0) for i, v in enumerate(values) if v]
    for value, x, y, scale, opacity in sprites:
        w = round(size * scale)
        if w < 2 or opacity <= 0:
            continue
        tile = tile_image(value, w, name)
        mask = tile.getchannel("A").point(lambda a: int(a * opacity))
        im.paste(tile, (round(x + (size - w) / 2), round(y + (size - w) / 2)), mask)
    d.text((at[0], at[1] + side + 20), "How to play: use your arrow keys to move the tiles.", font=font(18), fill=theme["dark"])
    if over:
        veil = Image.new("RGBA", (side, side), (237, 194, 46, 128) if over == "win" else (238, 228, 218, 186))
        im.paste(veil, at, veil)
        d = ImageDraw.Draw(im)
        d.text((at[0] + side / 2, at[1] + side / 2 - 40), "You win!" if over == "win" else "Game over!", font=font(60),
               fill=(249, 246, 242) if over == "win" else (119, 110, 101), anchor="mm")
        for k, label in enumerate(["Keep going", "Try again"] if over == "win" else ["Try again"]):
            x = at[0] + side / 2 - 90 + k * 180 if over == "win" else at[0] + side / 2
            y = at[1] + side / 2 + 50
            d.rounded_rectangle((x - 75, y - 22, x + 75, y + 22), 4, fill=(143, 122, 102))
            d.text((x, y), label, font=font(20), fill=(249, 246, 242), anchor="mm")
    return im


MIXED = [2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 0, 2, 0, 4096, 8]


@pytest.mark.parametrize("name,size,at,page", [
    ("classic", 106, (390, 170), (1280, 860)),
    ("classic", 57, (143, 210), (800, 600)),
    ("night", 90, (611, 233), (1500, 900)),
    ("pale", 140, (77, 120), (1000, 900)),
])
def test_grid_is_found(name, size, at, page):
    for values in (MIXED, [0] * 14 + [2, 4]):
        rects = g2.find_tiles(draw_2048(values, name, size, at, page))
        assert rects, "no grid"
        for i, (x, y, w, h) in enumerate(rects):
            ex, ey = cell_at(i, size, at)
            assert abs(x - ex) <= 3 and abs(y - ey) <= 3 and abs(w - size) <= 4, (i, rects[i], (ex, ey, size))


def test_no_grid_on_a_chess_page():
    assert g2.find_tiles(draw_board(chess.Board())) is None


@pytest.fixture(scope="module")
def ocr():
    return g2._ocr()


@pytest.mark.parametrize("name", ["classic", "night"])
def test_tiles_are_read_with_ocr_once_then_by_looks(ocr, name):
    calls = []

    def counting(image):
        calls.append(1)
        return ocr(image)
    values = [2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 0, 4096, 0, 8192, 8]
    reader = g2.Reader(counting)
    image = vision.pixels(draw_2048(values, name))
    rects = g2.find_tiles(image)
    player = g2.Player(Still(image), rects, reader)
    assert player.read_all() == values
    first = len(calls)
    assert 1 <= first <= 2
    assert player.read_all() == values and len(calls) == first
    small = vision.pixels(draw_2048(values, name, size=62))
    looks = [g2.look(small, r) for r in g2.find_tiles(small)]
    assert [reader.classify(s) for s in looks] == values          # looks don't depend on the size


class Still(Clock):
    def capture_area(self, box):
        frame = self.capture()[0]
        return frame[box[1]:box[3], box[0]:box[2]]

    def __init__(self, image):
        super().__init__()
        self.image = image

    def capture(self):
        return self.image, (0, 0)


# the solver ---------------------------------------------------------------------------------------------------------

def reference_slide(values, move):
    lines = {"left": [[r * 4 + c for c in range(4)] for r in range(4)], "right": [[r * 4 + c for c in (3, 2, 1, 0)] for r in range(4)],
             "up": [[r * 4 + c for r in range(4)] for c in range(4)], "down": [[r * 4 + c for r in (3, 2, 1, 0)] for c in range(4)]}[move]
    out = [0] * 16
    for line in lines:
        tiles, merged, i = [values[k] for k in line if values[k]], [], 0
        while i < len(tiles):
            double = i + 1 < len(tiles) and tiles[i] == tiles[i + 1]
            merged.append(tiles[i] * (2 if double else 1))
            i += 2 if double else 1
        for k, v in zip(line, merged):
            out[k] = v
    return out


def test_slides_match_the_rules():
    rng = random.Random(0)
    for _ in range(500):
        values = [rng.choice([0, 0, 2, 2, 4, 8, 16]) for _ in range(16)]
        for move in g2.MOVES:
            assert g2.slide(values, move) == reference_slide(values, move), (values, move)


def spawn(values, rng):
    i = rng.choice([i for i, v in enumerate(values) if not v])
    values[i] = 2 if rng.random() < 0.9 else 4


def test_solver_reaches_2048_quickly():
    rng = random.Random(7)
    values = [0] * 16
    spawn(values, rng)
    spawn(values, rng)
    g2.best_move(values)                                        # build the tables outside the timing
    start, moves = time.perf_counter(), 0
    while max(values) < 2048:
        move = g2.best_move(values)
        assert move, f"stuck at {max(values)} after {moves} moves"
        values = g2.slide(values, move)
        spawn(values, rng)
        moves += 1
    each = (time.perf_counter() - start) / moves
    print(f"\n2048 in {moves} moves, {each * 1000:.1f} ms per decision")
    assert each < 0.03 and best_is_none_when_full()


def best_is_none_when_full():
    return g2.best_move([2, 4, 2, 4, 4, 2, 4, 2, 2, 4, 2, 4, 4, 2, 4, 2]) is None


# a fake 2048 site ---------------------------------------------------------------------------------------------------

def ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


class Site2048(Clock):
    """The classic timings: 100 ms slide; the new tile appears and merged tiles pop 100-300 ms after the key."""
    ORIGIN = (30, 40)

    def __init__(self, values=None, seed=11, name="classic", size=80):
        super().__init__()
        self.random, self.name, self.size, self.at = random.Random(seed), name, size, (200, 130)
        self.values = list(values) if values else [0] * 16
        if not values:
            spawn(self.values, self.random)
            spawn(self.values, self.random)
        self.pressed_at, self.slides, self.merges, self.new = -10, [], [], None
        self.hwnd, self.won, self.keep, self.cache, self.keys, self.lose = 1, max(self.values) >= 2048, False, {}, 0, 0

    capture_area = Still.capture_area

    def blocked(self):
        return self.won and not self.keep

    def press(self, key):
        self.keys += 1
        if self.lose:
            self.lose -= 1
            return True
        before = self.values
        after = g2.slide(before, key)
        if after == before or self.blocked():
            return True
        lines = {"left": [[r * 4 + c for c in range(4)] for r in range(4)], "right": [[r * 4 + c for c in (3, 2, 1, 0)] for r in range(4)],
                 "up": [[r * 4 + c for r in range(4)] for c in range(4)], "down": [[r * 4 + c for r in (3, 2, 1, 0)] for c in range(4)]}[key]
        self.slides, self.merges = [], []
        for line in lines:
            target, open_value = 0, None
            for k in line:
                v = before[k]
                if not v:
                    continue
                if open_value == v:
                    self.slides.append((v, k, line[target - 1]))
                    self.merges.append((v * 2, line[target - 1]))
                    open_value = None
                else:
                    self.slides.append((v, k, line[target]))
                    target, open_value = target + 1, v
        self.values = after
        self.new = self.random.choice([i for i, v in enumerate(after) if not v])
        self.values[self.new] = 2 if self.random.random() < 0.9 else 4
        self.pressed_at = self.t
        if 2048 in self.values:
            self.won = True
        return True

    def capture(self):
        self.t += 0.02
        age = self.t - self.pressed_at - 0.012                  # a frame's delay
        sprites = None
        if age < 0.1:
            move = ease(age / 0.1)
            sprites = []
            for v, a, b in self.slides:
                (ax, ay), (bx, by) = cell_at(a, self.size, self.at), cell_at(b, self.size, self.at)
                sprites.append((v, ax + (bx - ax) * move, ay + (by - ay) * move, 1.0, 1.0))
        elif age < 0.3:
            grown = ease((age - 0.1) / 0.2)
            sprites = [(v, *cell_at(b, self.size, self.at), 1.0, 1.0) for v, _, b in self.slides]
            sprites += [(v, *cell_at(i, self.size, self.at), round(1.2 * min(1, grown * 2) - 0.2 * max(0, grown * 2 - 1), 2), 1.0)
                        for v, i in self.merges]
            sprites.append((self.values[self.new], *cell_at(self.new, self.size, self.at), round(grown, 2), round(grown, 2)))
        over = "win" if self.blocked() and age > 1.2 else None
        if over is None and not self.blocked() and all(g2.slide(self.values, m) == self.values for m in g2.MOVES):
            over = "lost"
        key = (tuple(self.values), tuple(sprites or ()), over)
        if key not in self.cache:
            self.cache = {key: vision.pixels(draw_2048(self.values, self.name, self.size, self.at, (800, 560), sprites, over))}
        return self.cache[key], self.ORIGIN

    def click(self, x, y):
        side = 4 * self.size + 5 * round(self.size * 0.14)
        bx, by = self.ORIGIN[0] + self.at[0] + side / 2 - 90, self.ORIGIN[1] + self.at[1] + side / 2 + 50
        if self.blocked() and abs(x - bx) < 75 and abs(y - by) < 22:
            self.keep = True
        return True

    def focused(self):
        return True

    def focus(self):
        return True


def start_2048(site, ocr, **kwargs):
    rects = g2.find_tiles(site.capture()[0])
    assert rects
    player = g2.Player(site, rects, g2.Reader(ocr), check=lambda: None)
    return player, player.play(**kwargs)


@pytest.mark.parametrize("name", ["classic", "night"])
def test_2048_is_played_on_the_fake_site(ocr, name):
    site = Site2048(name=name)
    began = site.t
    player, result = start_2048(site, ocr, target=256)
    assert result.ok and "I reached 256" in result.message, result.message
    assert max(site.values) >= 256
    rate = player.moves / (site.t - began)
    print(f"\n{name}: {player.moves} moves, {rate:.1f} per simulated second, {site.keys} keys")
    assert rate >= 4
    assert site.keys <= player.moves + 3


def test_2048_recovers_from_a_lost_key(ocr):
    site = Site2048()
    site.lose = 1
    player, result = start_2048(site, ocr, target=32)
    assert result.ok and max(site.values) >= 32, result.message


def test_you_win_offers_to_keep_going(ocr):
    start = [1024, 1024, 0, 0, 64, 32, 16, 8, 2, 4, 8, 4, 0, 0, 0, 2]
    site = Site2048(start)
    player, result = start_2048(site, ocr)
    assert result.ok and "2048" in result.message and result.options, result.message
    label, route = result.options[0]
    assert (route.action, route.args) == ("2048", {"command": "start", "target": 4096}) and label == "Keep going"
    site.t += 3                                                 # the overlay has faded in
    again = g2.Player(site, player.rects, g2.Reader(ocr))
    done = again.wait_focus() and again.read_all()
    found = again.overlay()
    assert found and found[0] == "win" and found[1], (found, done)
    assert again.keep_going() and site.keep
    values = again.read_all()
    assert values == site.values


def test_game_over_is_reported(ocr):
    site = Site2048([2, 4, 2, 4, 4, 2, 4, 2, 2, 4, 2, 4, 4, 2, 4, 2])
    _, result = start_2048(site, ocr)
    assert result.ok and "over" in result.message.lower(), result.message


def test_2048_action_finds_the_window(ocr, monkeypatch):
    monkeypatch.setattr(g2, "_ocr", lambda: ocr)
    site = Site2048()
    player = Player(site)
    assert player.do_2048("stop").missed
    result = player.do_2048(target=16)
    assert result.ok, result.message
    assert player.do_2048("stop").ok
    nothing = Player(Still(vision.pixels(draw_board(chess.Board()))))
    nothing.screen.hwnd, nothing.screen.focused = 1, lambda: True
    assert "can't see a 2048 grid" in nothing.do_2048().message
