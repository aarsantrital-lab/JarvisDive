"""Playing 2048: find the 4x4 grid on screen, read the tiles, expectimax over row tables, press arrows.

Nothing depends on fixed colours: each tile's look is learned once (OCR, or from the move that made it).
"""
import itertools
import logging
import re
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from ..pipeline import Halted
from ..results import Result
from ..router import act
from . import board as vision

log = logging.getLogger("2048")

MOVES = ("left", "right", "up", "down")
VALID = {2 ** n for n in range(1, 17)}

# solver ------------------------------------------------------------------------------------------------------------
# A board is a uint64: 4 bits (the power of two) per cell, cell (row, col) at bit 16*row + 4*col.

_TABLES = None


def _merge_left(row):
    tiles, out, i = [t for t in row if t], [], 0
    while i < len(tiles):
        if i + 1 < len(tiles) and tiles[i] == tiles[i + 1]:
            out.append(min(15, tiles[i] + 1))
            i += 2
        else:
            out.append(tiles[i])
            i += 1
    return out + [0] * (4 - len(out))


def _row_score(row):
    """The well-known 2048 heuristic (nneonneo): empty cells, possible merges, rows that run one way."""
    empty, merges, previous, run = row.count(0), 0, 0, 0
    for tile in row:
        if tile:
            if tile == previous:
                run += 1
            elif run:
                merges, run = merges + 1 + run, 0
            previous = tile
    if run:
        merges += 1 + run
    down = up = 0
    for a, b in zip(row, row[1:]):
        if a > b:
            down += a ** 4 - b ** 4
        else:
            up += b ** 4 - a ** 4
    return 200000 + 270 * empty + 700 * merges - 47 * min(down, up) - 11 * sum(t ** 3.5 for t in row)


def _tables():
    global _TABLES
    if _TABLES is None:
        left, right, score = np.zeros(65536, np.uint64), np.zeros(65536, np.uint64), np.zeros(65536)
        pack = lambda row: row[0] | row[1] << 4 | row[2] << 8 | row[3] << 12
        for index in range(65536):
            row = [index >> s & 15 for s in (0, 4, 8, 12)]
            left[index] = pack(_merge_left(row))
            right[index] = pack(_merge_left(row[::-1])[::-1])
            score[index] = _row_score(row)
        _TABLES = left, right, score
    return _TABLES


_u = np.uint64
_SHIFTS = np.arange(0, 64, 4, dtype=np.uint64)


def _rows(boards):
    return [((boards >> _u(16 * r)) & _u(0xFFFF)).astype(np.int64) for r in range(4)]


def _transpose(x):
    a = (x & _u(0xF0F00F0FF0F00F0F)) | ((x & _u(0x0000F0F00000F0F0)) << _u(12)) | ((x & _u(0x0F0F00000F0F0000)) >> _u(12))
    return (a & _u(0xFF00FF0000FF00FF)) | ((a & _u(0x00FF00FF00000000)) >> _u(24)) | ((a & _u(0x00000000FF00FF00)) << _u(24))


def _slide_rows(rows, table):
    return table[rows[0]] | (table[rows[1]] << _u(16)) | (table[rows[2]] << _u(32)) | (table[rows[3]] << _u(48))


def _moves(boards):
    """(4, n) array: the boards after left, right, up, down."""
    left, right, _ = _tables()
    rows, columns = _rows(boards), _rows(_transpose(boards))
    return np.stack([_slide_rows(rows, left), _slide_rows(rows, right),
                     _transpose(_slide_rows(columns, left)), _transpose(_slide_rows(columns, right))])


def _heuristic(boards):
    score = _tables()[2]
    return sum(score[r] for r in _rows(boards)) + sum(score[r] for r in _rows(_transpose(boards)))


def _chance(boards, depth):
    """Expected value of boards waiting for a new tile."""
    unique, inverse = np.unique(boards, return_inverse=True)
    empty = ((unique[:, None] >> _SHIFTS) & _u(15)) == 0
    parent, cell = np.nonzero(empty)
    children = np.concatenate([unique[parent] | (_u(1) << _SHIFTS[cell]), unique[parent] | (_u(2) << _SHIFTS[cell])])
    spaces = empty.sum(axis=1)[parent]
    weights = np.concatenate([0.9 / spaces, 0.1 / spaces])
    values = _max(children, depth)
    return np.bincount(np.concatenate([parent, parent]), weights=values * weights, minlength=len(unique))[inverse]


def _max(boards, depth):
    moved = _moves(boards)
    legal = moved != boards
    if depth == 1:
        values = _heuristic(moved.ravel()).reshape(moved.shape)
    else:
        values = np.zeros(moved.shape)
        values[legal] = _chance(moved[legal], depth - 1)
    values = np.where(legal, values, -np.inf).max(axis=0)
    values[~legal.any(axis=0)] = 0.0                        # game over
    return values


def encode(values):
    """16 tile values, row by row (0 = empty) -> board."""
    return sum((min(15, v.bit_length() - 1) if v else 0) << (4 * i) for i, v in enumerate(values))


def decode(board):
    return [1 << p if (p := int(board) >> (4 * i) & 15) else 0 for i in range(16)]


def slide(values, move):
    """The tiles after a move, before the new one appears."""
    return decode(_moves(np.array([encode(values)], np.uint64))[MOVES.index(move), 0])


def best_move(values):
    """The expectimax choice, or None when nothing can move."""
    board = np.array([encode(values)], np.uint64)
    moved = _moves(board)[:, 0]
    legal = np.nonzero(moved != board[0])[0]
    if not len(legal):
        return None
    depth = 3 if values.count(0) <= 3 else 2                 # moves looked ahead after this one
    return MOVES[legal[int(np.argmax(_chance(moved[legal], depth)))]]


# seeing the tiles --------------------------------------------------------------------------------------------------

def find_tiles(image):
    """[(x, y, w, h)] * 16, row by row: the cells of a 4x4 grid of rounded tiles, or None."""
    img = vision.pixels(image).astype(np.int16)
    step = np.zeros(img.shape[:2], np.int16)
    step[:, :-1] = np.abs(np.diff(img, axis=1)).max(axis=2)
    step[:-1] = np.maximum(step[:-1], np.abs(np.diff(img, axis=0)).max(axis=2))
    for tolerance in (6, 3):                                 # the tighter pass is for very low contrast themes
        flat = (step <= tolerance).astype(np.uint8)
        stats = cv2.connectedComponentsWithStats(flat, connectivity=4)[2][1:]
        w, h, area = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT], stats[:, cv2.CC_STAT_AREA]
        keep = (w >= 30) & (w <= 420) & (h >= 30) & (np.abs(w - h) <= 0.08 * w) & (area >= 0.45 * w * h)
        if grid := _grid_of([tuple(map(int, s[:4])) for s in stats[keep]]):
            return grid
    return None


def _grid_of(cells):
    """Four by four same-sized squares at a regular pitch among the candidates."""
    best = None                                              # ((found, width), rects)
    for ax, ay, aw, ah in cells:
        if best and best[0][0] == 16 and aw <= best[0][1] * 1.05:
            continue
        same = [(x, y, w, h) for x, y, w, h in cells if abs(w - aw) <= max(3, 0.07 * aw) and abs(h - ah) <= max(3, 0.07 * ah)]
        if len(same) < 12:
            continue
        # tiles have gaps between them (which also rules out the squares of a chess board)
        pitches = {x - ax for x, y, _, _ in same if abs(y - ay) <= 3 and aw + max(4, 0.04 * aw) <= x - ax <= 1.45 * aw}
        for pitch in pitches:
            places = {}
            for x, y, w, h in same:
                i, j = round((x - ax) / pitch), round((y - ay) / pitch)
                if abs(x - ax - i * pitch) <= 0.08 * pitch and abs(y - ay - j * pitch) <= 0.08 * pitch:
                    places[i, j] = (x, y, w, h)
            for i0, j0 in itertools.product(range(-3, 1), repeat=2):
                found = [(i, j) for i, j in places if i0 <= i < i0 + 4 and j0 <= j < j0 + 4]
                score = len(found), aw
                if len(found) >= 12 and (not best or score > best[0]):
                    step = np.array([[1, i, 0] for i, _ in found] + [[0, 0, 0]], float)
                    xs = np.linalg.lstsq(step[:-1, :2], np.array([places[k][0] for k in found], float), rcond=None)[0]
                    ys = np.linalg.lstsq(np.array([[1, j] for _, j in found], float),
                                         np.array([places[k][1] for k in found], float), rcond=None)[0]
                    width = int(np.median([places[k][2] for k in found]))
                    height = int(np.median([places[k][3] for k in found]))
                    rects = [(round(xs[0] + xs[1] * (i0 + c)), round(ys[0] + ys[1] * (j0 + r)), width, height)
                             for r in range(4) for c in range(4)]
                    if rects[0][0] >= 0 and rects[0][1] >= 0:
                        best = score, rects
    return best[1] if best else None


@dataclass
class Look:
    """What one cell looks like. glyph is None when there is no number on it."""
    colour: np.ndarray
    glyph: np.ndarray = None                                 # the number, cropped to its box, 16 rows x 32 columns
    aspect: float = 1.0


def look(img, rect):
    x, y, w, h = rect
    crop = img[max(0, y):y + h, max(0, x):x + w]
    patch = cv2.resize(crop, (64, 64), interpolation=cv2.INTER_AREA).astype(np.int16)
    frame = np.concatenate([patch[5:13, 12:52].reshape(-1, 3), patch[51:59, 12:52].reshape(-1, 3),
                            patch[12:52, 5:13].reshape(-1, 3), patch[12:52, 51:59].reshape(-1, 3)])
    colour = np.median(frame, axis=0)
    ink = (np.abs(patch - colour).max(axis=2) > 40).astype(np.uint8)
    ink[:6] = ink[-6:] = 0
    ink[:, :4] = ink[:, -4:] = 0
    ys, xs = np.nonzero(ink)
    if len(xs) < 20:
        return Look(colour)
    box = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    glyph = cv2.resize(box.astype(np.float32), (32, 16), interpolation=cv2.INTER_AREA)
    return Look(colour, glyph, box.shape[1] / box.shape[0])


def likeness(a, b):
    """How alike two numbers are drawn, 0..1, whatever their size."""
    if a.glyph is None or b.glyph is None:
        return 0.0
    overlap = np.minimum(a.glyph, b.glyph).sum() / max(1e-6, np.maximum(a.glyph, b.glyph).sum())
    return float(overlap * min(a.aspect, b.aspect) / max(a.aspect, b.aspect))


class Reader:
    """Appearance -> value, learned as the game goes."""

    def __init__(self, ocr=None):
        self.ocr, self.samples = ocr, []

    def learn(self, value, seen):
        if seen.glyph is not None and self.classify(seen) != value:
            self.samples.append((value, seen))

    def classify(self, seen):
        if seen.glyph is None:
            return 0
        best, value = 0.0, None
        for known, sample in self.samples:
            if np.abs(sample.colour - seen.colour).max() <= 12:
                score = likeness(sample, seen)
                if score > best:
                    best, value = score, known
        return value if best >= 0.72 else None

    def spawned(self, seen):
        """2 or 4 for a tile still fading in: judged by the digit alone, colours are blended."""
        scores = {2: 0.0, 4: 0.0}
        for known, sample in self.samples:
            if known in scores:
                scores[known] = max(scores[known], likeness(sample, seen))
        value, other = (2, 4) if scores[2] >= scores[4] else (4, 2)
        return value if scores[value] >= 0.68 and scores[value] - scores[other] >= 0.12 else None

    def read_numbers(self, looks):
        """OCR the digits of several cells at once, drawn black on white, one per line. None where unreadable."""
        if self.ocr is None:
            self.ocr = _ocr()
        values = [None] * len(looks)
        for prefix in ("", "N="):                           # a lone digit is sometimes missed without a neighbour
            missing = [i for i, v in enumerate(values) if v is None]
            if not missing:
                break
            sheet = np.full((90 * len(missing), 420, 3), 255, np.uint8)
            for row, i in enumerate(missing):
                seen = looks[i]
                width = max(6, min(260, round(44 * seen.aspect)))
                glyph = cv2.resize(seen.glyph, (width, 44), interpolation=cv2.INTER_CUBIC)
                ink = (255 - 255 * np.clip(glyph, 0, 1)).astype(np.uint8)
                left = 120 if prefix else 40
                sheet[90 * row + 23:90 * row + 67, left:left + width] = ink[..., None]
                if prefix:
                    cv2.putText(sheet, prefix, (24, 90 * row + 62), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (0, 0, 0), 3, cv2.LINE_AA)
            lines = {}
            for text, (x, y, w, h) in self.ocr(Image.fromarray(sheet)):
                lines.setdefault(int((y + h / 2) // 90), []).append((x, text))
            for row, i in enumerate(missing):
                text = "".join(t for _, t in sorted(lines.get(row, [])))
                text = re.sub(r"^\s*N\s*[=\-:]?", "", text) if prefix else text
                digits = re.sub(r"[\s,.]", "", text).translate(str.maketrans("OoIl|Z", "001112"))
                if digits.isdigit() and int(digits) in VALID:
                    values[i] = int(digits)
        return values


def _ocr():
    from ..adapters.base import Chain
    chain = Chain("ocr")
    return lambda image: chain.call("read", image)


# playing -----------------------------------------------------------------------------------------------------------

class Player:
    MOVING = 0.085              # tiles are still sliding
    POLL = 0.012
    TIMEOUT = 1.0

    def __init__(self, screen, rects, reader, status=lambda *a: None, check=lambda: None):
        self.screen, self.reader = screen, reader
        self.status, self.check = status, check
        self.empty = None                                    # colour of an empty cell
        self.frame, self.moves = None, 0
        self.place(rects)

    def place(self, rects):
        """Where the grid is: `rects` in window-picture pixels, `cells` relative to the part we keep grabbing."""
        x0, y0 = rects[0][0], rects[0][1]
        x1, y1 = rects[15][0] + rects[15][2], rects[15][1] + rects[15][3]
        self.rects, self.area = rects, (max(0, x0 - 4), max(0, y0 - 4), x1 + 4, y1 + 4)
        self.cells = [(x - self.area[0], y - self.area[1], w, h) for x, y, w, h in rects]
        self.last = None                                     # the grid as last read, so a move needn't look twice

    def relocate(self):
        """The page may have scrolled or been resized."""
        if rects := find_tiles(self.screen.capture()[0]):
            self.place(rects)

    def grab(self):
        self.frame = self.screen.capture_area(self.area)
        return self.frame

    def click(self, x, y):
        """Click a point given in window-picture pixels."""
        left, top = self.screen.capture()[1]
        return self.screen.click(left + x, top + y)

    def settle(self, limit=1.5):
        """A frame taken once nothing in the grid is moving."""
        end, last = self.screen.clock() + limit, self.grab()
        while True:
            self.check()
            self.screen.sleep(0.09)
            now = self.grab()
            if not vision.changed(last, now, 0.0005) or self.screen.clock() > end:
                return now
            last = now

    def read_all(self):
        """Every cell's value, or None if something there isn't a tile (an overlay, another page)."""
        self.settle()
        looks = [look(self.frame, r) for r in self.cells]
        values = [self.reader.classify(s) for s in looks]
        unknown = [i for i, v in enumerate(values) if v is None]
        if unknown:
            for i, value in zip(unknown, self.reader.read_numbers([looks[i] for i in unknown])):
                if value is None:
                    return None
                values[i] = value
                self.reader.learn(value, looks[i])
        blank = [s.colour for s, v in zip(looks, values) if v == 0]
        if blank:
            colour = np.median(blank, axis=0)
            if self.empty is not None and np.abs(colour - self.empty).max() > 30:
                return None                                  # the whole grid is tinted: something lies over it
            self.empty = colour
        return values

    def _new_tile(self, rect):
        """The box of whatever has appeared in an empty cell, or None."""
        x, y, w, h = rect
        edge = max(2, w // 24)                               # the cell's own rim shows some board around it
        cell = self.frame[y + edge:y + h - edge, x + edge:x + w - edge].astype(np.int16)
        differs = np.abs(cell - self.empty).max(axis=2) > 14
        ch, cw = differs.shape
        if differs[ch // 5:ch - ch // 5, cw // 5:cw - cw // 5].mean() <= 0.12:
            return None
        ys, xs = np.nonzero(differs)
        left, top, width, height = int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1
        if width >= cw - 1 and height >= ch - 1:             # full size: the whole cell, rim included
            return rect
        return x + edge + left, y + edge + top, width, height

    def match(self, values, predicted, settled):
        """The tiles now on screen, if the frame shows the predicted slide plus exactly one new tile."""
        if self.empty is None:
            return None
        spawned = []
        for i, rect in enumerate(self.cells):
            if predicted[i]:
                x, y, w, h = rect
                inner = self.frame[y + h // 5:y + h - h // 5, x + w // 5:x + w - w // 5].astype(np.int16)
                if (np.abs(inner - self.empty).max(axis=2) > 10).mean() < 0.3:
                    return None                              # a tile we expect isn't there yet
                if predicted[i] != values[i] and self.reader.classify(look(self.frame, rect)) not in (predicted[i], None):
                    return None                              # still shows what was there before
            elif box := self._new_tile(rect):
                spawned.append((i, box))
        if len(spawned) != 1:
            return None
        i, box = spawned[0]
        if box[2] < 0.3 * self.cells[i][2] and not settled:
            return None                                      # still growing
        seen = look(self.frame, box)
        value = self.reader.spawned(seen)
        if value is None:
            if not settled or seen.glyph is None:
                return None
            value = self.reader.classify(seen) or self.reader.read_numbers([seen])[0]
            if value not in (2, 4):
                return None
            self.reader.learn(value, seen)
        out = list(predicted)
        out[i] = value
        return out

    def step(self, values, move):
        """Press one arrow and wait just until the result can be read. None if it didn't come out as expected."""
        predicted = slide(values, move)
        before = self.grab() if self.last is None else self.last
        self.last = None
        if not self.screen.press(move):
            return None
        end = self.screen.clock() + self.TIMEOUT
        self.screen.sleep(self.MOVING)
        previous = None
        while True:
            self.check()
            now = self.grab()
            if vision.changed(before, now, 0.0005):
                settled = previous is not None and not vision.changed(previous, now, 0.0005)
                if out := self.match(values, predicted, settled):
                    self.last = now
                    return out
            previous = now
            if self.screen.clock() > end:
                return None
            self.screen.sleep(self.POLL)

    def learn_settled(self, values):
        """Remember how newly merged numbers look, and trust the screen if we drifted from it."""
        self.last = None
        seen = self.read_all()
        if seen is None:
            return values
        looks = [look(self.frame, r) for r in self.cells]
        for value, cell, shown in zip(values, looks, seen):
            if value and value == shown:
                self.reader.learn(value, cell)
        return seen

    def overlay(self):
        """What lies over the grid: ("win", point of Keep going or None), ("over", None) or None."""
        if self.reader.ocr is None:
            self.reader.ocr = _ocr()
        frame = self.screen.capture()[0]
        x0, y0, x1, y1 = self.area
        pad = (x1 - x0) // 8
        left, top = max(0, x0 - pad), max(0, y0 - pad)
        blocks = self.reader.ocr(Image.fromarray(frame[top:y1 + pad, left:x1 + pad]))
        words = " ".join(t.lower().replace(" ", "") for t, _ in blocks)
        for text, (x, y, w, h) in blocks:
            if "keepgoing" in text.lower().replace(" ", ""):
                return "win", (left + x + w / 2, top + y + h / 2)               # window-picture pixels
        if "youwin" in words:
            return "win", None
        if "gameover" in words or "tryagain" in words:
            return "over", None
        return None

    def keep_going(self):
        found = self.overlay()
        if found and found[0] == "win" and found[1] and self.click(*found[1]):
            self.screen.sleep(0.8)
            return True
        return False

    def wait_focus(self, limit=120):
        if self.screen.focused():
            return True
        self.status("Paused", "Click back on the game window")
        end = self.screen.clock() + limit
        while self.screen.clock() < end:
            self.check()
            self.screen.sleep(0.3)
            if self.screen.focused():
                return True
        return False

    def play(self, target=None):
        values = self.read_all()
        if values is None or max(values) >= 2048:           # perhaps still under "You win"
            if self.keep_going():
                values = self.read_all()
        if values is None:
            found = self.overlay()
            if found and found[0] == "over":
                return Result(True, "That game is already over. Start a new one and ask again.")
            return Result(False, "I found the grid but couldn't read the tiles.")
        top = max(values)
        goal = target or (2048 if top < 2048 else top * 2)
        if top >= goal:
            return Result(True, f"The {top} tile is already there.")
        failures = 0
        while True:
            self.check()
            move = best_move(values)
            if move is None:
                return Result(True, f"Game over. The best tile was {max(values)} after {self.moves} moves.")
            if not self.wait_focus():
                return Result(False, "I stopped because the game window wasn't in front.")
            result = self.step(values, move)
            if result is not None:
                values, failures = result, 0
                self.moves += 1
            else:
                failures += 1
                self.relocate()
                seen = self.read_all()
                if seen is not None and seen != values:
                    values = seen                            # it did move, just not the way we predicted
                    self.moves += 1
                elif failures >= 2 or seen is None:
                    found = self.overlay()
                    if found and found[0] == "over":
                        return Result(True, f"Game over. The best tile was {max(values)}.")
                    if found and found[0] == "win":
                        if not self.keep_going():
                            return Result(True, f"The page says you win with {max(values)}. Click Keep going to continue.")
                    elif failures >= 3:
                        return Result(False, "The arrow keys aren't changing the game, so I stopped.")
                    else:                                    # give the page keyboard focus: click between two tiles
                        x, y, w, h = self.rects[5]
                        self.click(x + w + 2, y + h + 2)
                if failures >= 6:
                    return Result(False, "I can't follow this game, so I stopped.")
                continue
            if max(values) >= goal:
                options = []
                if goal >= 2048 and goal < 32768:
                    options = [("Keep going", act("2048", "Keeping going", command="start", target=goal * 2))]
                message = f"I reached {goal} in {self.moves} moves."
                return Result(True, message + (" Keep going?" if options else ""), options=options)
            if self.moves % 10 == 0:
                self.status("Playing 2048", f"Best tile {max(values)}, {self.moves} moves")
            if self.moves % 40 == 0:
                values = self.learn_settled(values)


# the action --------------------------------------------------------------------------------------------------------

def run(executor, command="start", target=None):
    if command == "stop":
        executor.game_stop.add("2048")
        if not executor.played_2048:
            return Result(False, "I'm not playing 2048 right now.", missed=True)
        return Result(True, "Stopped playing 2048.")
    executor.game_stop.discard("2048")

    def check():
        executor.check()
        if "2048" in executor.game_stop:
            raise Halted

    check()
    screen = rects = None
    first = executor.window()
    for hwnd in (first, executor.browser()):
        if not hwnd or (screen and hwnd == screen.hwnd):
            continue
        screen = executor.game_screen(hwnd)
        if not screen.focused() and not screen.focus():
            continue
        frame, _ = screen.capture()
        rects = find_tiles(frame)
        if not rects:
            screen.sleep(0.4)                                # tiles may have been mid-animation
            rects = find_tiles(screen.capture()[0])
        if rects:
            break
    if not rects:
        return Result(False, "I can't see a 2048 grid. Open the game so all sixteen cells are visible, then ask again.")
    executor.played_2048 = True
    executor.ui_status("Playing 2048", "Reading the tiles")
    target = int(target) if target else None
    # a click on the board gives the page the keyboard (a freshly loaded tab often leaves it in the address bar)
    origin = screen.capture()[1]
    screen.click(origin[0] + (rects[5][0] + rects[5][2] // 2), origin[1] + (rects[5][1] + rects[5][3] // 2))
    screen.sleep(0.15)
    if park := getattr(screen, "park", None):
        park((rects[0][0], rects[0][1], rects[15][0] + rects[15][2], rects[15][1] + rects[15][3]))
    return Player(screen, rects, Reader(), executor.ui_status, check).play(target)
