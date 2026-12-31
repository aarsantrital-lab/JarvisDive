"""Reading a chess board off a window screenshot, and the one door through which games send input.

The vision functions are pure (image in, numbers out) so they can be tested offline.
"""
import itertools
import time
from dataclasses import dataclass

import cv2
import numpy as np


def pixels(image):
    """PIL image or array -> (height, width, 3) uint8 array."""
    return image if isinstance(image, np.ndarray) else np.asarray(image.convert("RGB"))


def changed(a, b, share=0.0008):
    """Did more than this share of the pixels move between two crops of the same area?"""
    if a.shape != b.shape:
        return True
    return float((cv2.absdiff(a, b).max(axis=2) > 24).mean()) > share


@dataclass
class Grid:
    """An 8x8 board in image pixels. Column 0 / row 0 is the top left of the screen."""
    x: float
    y: float
    size: float                                     # one square

    def box(self, col, row):
        x0, y0 = max(0, round(self.x + col * self.size)), max(0, round(self.y + row * self.size))
        return x0, y0, round(self.x + (col + 1) * self.size), round(self.y + (row + 1) * self.size)

    def center(self, col, row):
        return self.x + (col + 0.5) * self.size, self.y + (row + 0.5) * self.size

    def crop(self, img):
        x0, y0 = self.box(0, 0)[:2]
        x1, y1 = self.box(7, 7)[2:]
        return img[y0:y1, x0:x1]


# finding the board -------------------------------------------------------------------------------------------------

def _saddle_map(img):
    """High where four squares meet: diagonal neighbours alike, side neighbours different. Two radii."""
    mean = cv2.boxFilter(img.astype(np.float32), -1, (3, 3))
    h, w = img.shape[:2]
    out = None
    for d in (3, 7):
        pad = cv2.copyMakeBorder(mean, d, d, d, d, cv2.BORDER_REPLICATE)
        a, b, c, e = pad[:h, :w], pad[:h, 2 * d:], pad[2 * d:, :w], pad[2 * d:, 2 * d:]
        r = (np.abs(a + e - b - c) - 2 * (np.abs(a - e) + np.abs(b - c))).sum(axis=2)
        out = r if out is None else np.minimum(out, r, out=out)
    return out


def _corner_points(resp, threshold=30.0, limit=5000):
    peaks = ((resp > threshold) & (resp >= cv2.dilate(resp, np.ones((7, 7), np.uint8)))).astype(np.uint8)
    points = cv2.connectedComponentsWithStats(peaks, connectivity=8)[3][1:]
    if len(points) > limit:
        strength = resp[points[:, 1].astype(int), points[:, 0].astype(int)]
        points = points[np.argsort(-strength)[:limit]]
    return points[np.argsort(points[:, 1])]                                 # sorted by y


def _fit(points, start, size):
    """Grow a square lattice from one corner. Returns (corners found, x, y, size, indices) of the best 7x7 window."""
    origin, step = points[start].astype(float), float(size)
    for radius in (2, 4, 8):
        ij = np.rint((points - origin) / step)
        keep = (np.abs(points - origin - ij * step).max(axis=1) <= max(3.0, 0.06 * step)) & (np.abs(ij).max(axis=1) <= radius)
        n = int(keep.sum())
        if n < 4:
            return None
        a = np.zeros((2 * n, 3))
        a[:n, 0] = a[n:, 1] = 1
        a[:n, 2], a[n:, 2] = ij[keep, 0], ij[keep, 1]
        x, y, step = np.linalg.lstsq(a, np.concatenate([points[keep, 0], points[keep, 1]]), rcond=None)[0]
        origin = np.array([x, y])
        if step < 14:
            return None
    ij = np.rint((points - origin) / step).astype(int)
    keep = (np.abs(points - origin - ij * step).max(axis=1) <= max(3.0, 0.06 * step)) & (np.abs(ij).max(axis=1) <= 8)
    have = np.zeros((17, 17), np.int32)
    have[ij[keep, 0] + 8, ij[keep, 1] + 8] = 1
    total = np.pad(have, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    windows = total[7:, 7:] - total[:-7, 7:] - total[7:, :-7] + total[:-7, :-7]
    i, j = np.unravel_index(int(windows.argmax()), windows.shape)
    a, b = i - 8, j - 8                                     # lattice index of the window's first inner corner
    inside = keep & (ij[:, 0] >= a) & (ij[:, 0] < a + 7) & (ij[:, 1] >= b) & (ij[:, 1] < b + 7)
    # +0.5: the response plateau's centroid sits half a pixel before the true boundary
    return (int(windows[i, j]), origin[0] + (a - 1) * step + 0.5, origin[1] + (b - 1) * step + 0.5, step,
            np.nonzero(inside)[0])


def _lattices(points):
    """Every group of corners that forms most of a 7x7 lattice."""
    if len(points) < 28:
        return []
    xs, ys = points[:, 0], points[:, 1]
    buckets = {}
    for k, (x, y) in enumerate(points):
        buckets.setdefault((int(x) // 8, int(y) // 8), []).append(k)

    def near(x, y):
        bx, by = int(x) // 8, int(y) // 8
        return any(abs(xs[k] - x) <= 3 and abs(ys[k] - y) <= 3
                   for i in (bx - 1, bx, bx + 1) for j in (by - 1, by, by + 1) for k in buckets.get((i, j), ()))

    used, found, tries = np.zeros(len(points), bool), [], 0
    for p in range(len(points)):
        if used[p]:
            continue
        px, py = points[p]
        lo, hi = np.searchsorted(ys, py - 2.5), np.searchsorted(ys, py + 2.5, side="right")
        gaps = xs[lo:hi] - px
        for s in np.sort(gaps[(gaps >= 18) & (gaps <= 220)])[:8]:
            if not (near(px, py + s) and near(px + s, py + s) and near(px + 2 * s, py)):
                continue
            tries += 1
            fit = _fit(points, p, s)
            if fit and fit[0] >= 28:
                found.append(fit[1:4])
                used[fit[4]] = True
                break
        if tries > 1500 or len(found) >= 8:
            break
    return found


def _square_colours(img, x, y, s):
    """Background colour of each square: the median of its four corner patches (pieces and labels miss most of them)."""
    a, b = max(1, round(0.07 * s)), max(3, round(0.17 * s))
    out = np.zeros((8, 8, 3))
    for row, col in itertools.product(range(8), range(8)):
        x0, x1 = max(0, round(x + col * s)), round(x + (col + 1) * s)
        y0, y1 = max(0, round(y + row * s)), round(y + (row + 1) * s)
        patches = [img[y0 + a:y0 + b, x0 + a:x0 + b], img[y0 + a:y0 + b, x1 - b:x1 - a],
                   img[y1 - b:y1 - a, x0 + a:x0 + b], img[y1 - b:y1 - a, x1 - b:x1 - a]]
        out[row, col] = np.median([np.median(p.reshape(-1, 3), axis=0) for p in patches if p.size], axis=0)
    return out


def _checker(img, x, y, s):
    """How many of the 64 squares follow a two-colour chequered pattern."""
    h, w = img.shape[:2]
    if x < -2 or y < -2 or x + 8 * s > w + 2 or y + 8 * s > h + 2:
        return 0
    colours = _square_colours(img, x, y, s)
    parity = np.indices((8, 8)).sum(axis=0) % 2
    light, dark = np.median(colours[parity == 0], axis=0), np.median(colours[parity == 1], axis=0)
    apart = np.abs(light - dark).sum()
    if apart < 18:
        return 0
    own = np.abs(colours - np.where(parity[..., None] == 0, light, dark)).sum(axis=2)
    other = np.abs(colours - np.where(parity[..., None] == 0, dark, light)).sum(axis=2)
    return int(((own < other) & (own <= max(20, 0.5 * apart))).sum())


def _corner_hits(resp, x, y, s):
    h, w = resp.shape
    hits = 0
    for i, j in itertools.product(range(1, 8), range(1, 8)):
        px, py = round(x + i * s), round(y + j * s)
        if 3 <= px < w - 3 and 3 <= py < h - 3 and resp[py - 3:py + 3, px - 3:px + 3].max() > 30:
            hits += 1
    return hits


def find_board(image):
    """The largest 2D chess board in the picture as a Grid, or None."""
    img = pixels(image)
    if min(img.shape[:2]) < 150:
        return None
    resp = _saddle_map(img)
    seen, candidates = set(), []
    for x, y, s in _lattices(_corner_points(resp)):
        for dx, dy in itertools.product((-1, 0, 1), repeat=2):     # the lattice may be one square off
            gx, gy = x + dx * s, y + dy * s
            key = (round(gx / 6), round(gy / 6), round(s / 3))
            if key in seen:
                continue
            seen.add(key)
            squares = _checker(img, gx, gy, s)
            if squares >= 52:
                hits = _corner_hits(resp, gx, gy, s)
                if hits >= 28:
                    candidates.append((s, squares + hits, gx, gy))
    if not candidates:
        return None
    biggest = max(c[0] for c in candidates)
    s, _, x, y = max((c for c in candidates if c[0] > 0.9 * biggest), key=lambda c: c[1])
    return Grid(float(x), float(y), float(s))


# reading the squares -----------------------------------------------------------------------------------------------

N = 48                                              # every square is analysed at this size


@dataclass
class Square:
    occupied: bool
    white: float                                    # 1.0 looks like a white piece, 0.0 like a black one
    mask: np.ndarray                                # the piece's silhouette, N x N


def read_square(img, box):
    x0, y0, x1, y1 = box
    patch = cv2.resize(img[y0:y1, x0:x1], (N, N), interpolation=cv2.INTER_AREA).astype(np.int16)
    corners = [patch[3:9, 3:9], patch[3:9, 39:45], patch[39:45, 3:9], patch[39:45, 39:45]]
    medians = [np.median(c.reshape(-1, 3), axis=0) for c in corners]
    background = np.median(medians, axis=0)
    noise = float(np.median([np.abs(c - m).max(axis=2).mean() for c, m in zip(corners, medians)]))
    mask = (np.abs(patch - background).max(axis=2) > max(24.0, 4 * noise)).astype(np.uint8)
    mask[:3] = mask[-3:] = 0
    mask[:, :3] = mask[:, -3:] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    outside = np.pad(mask, 1)                       # fill holes: a white piece on a white square is only an outline
    cv2.floodFill(outside, None, (0, 0), 2)
    mask = (outside[1:-1, 1:-1] != 2).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    solid = np.zeros_like(mask, dtype=bool)
    for k in range(1, count):
        if stats[k, cv2.CC_STAT_AREA] >= 40:
            solid |= labels == k
    area = solid.sum() / (N * N)
    rows = np.nonzero(solid.any(axis=1))[0]
    height = (rows[-1] - rows[0] + 1) / N if len(rows) else 0.0
    occupied = bool(area >= 0.10 and height >= 0.40)     # move dots and hints are smaller than any pawn
    white = 0.0
    if occupied:
        body = patch[solid]
        light, dark = int((body.min(axis=1) > 180).sum()), int((body.max(axis=1) < 115).sum())
        white = light / (light + dark) if light + dark > 0.1 * len(body) else float(body.mean()) / 255
    return Square(occupied, float(white), solid)


def read_board(image, grid):
    """64 Square readings in screen order: top row first, left to right."""
    img = pixels(image)
    return [read_square(img, grid.box(col, row)) for row in range(8) for col in range(8)]


# the window we play in ---------------------------------------------------------------------------------------------

class Screen:
    """One window: what it shows, and input that only ever reaches that window."""
    clock = staticmethod(time.monotonic)
    sleep = staticmethod(time.sleep)

    def __init__(self, hwnd):
        from .. import winio
        self.winio, self.hwnd = winio, hwnd

    def capture(self):
        """(pixels, (left, top) of the picture on the screen)."""
        # our pointer is parked beside the board, so it need not blink off for every look
        image, (x, y, _, _) = self.winio.window_image(self.hwnd, hide=False)
        return pixels(image), (x, y)

    def capture_area(self, box):
        """Only the (x0, y0, x1, y1) part of what capture() shows: several times quicker than the whole window."""
        import mss
        import win32gui
        x0, y0, x1, y1 = box
        left, top = win32gui.GetWindowRect(self.hwnd)[:2]
        with mss.mss() as grabber:
            desktop = grabber.monitors[0]
            left, top = max(left, desktop["left"]), max(top, desktop["top"])
            shot = grabber.grab({"left": left + x0, "top": top + y0, "width": x1 - x0, "height": y1 - y0})
        bgra = np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4)
        return np.ascontiguousarray(bgra[:, :, 2::-1])

    def park(self, box):
        """Move both pointers beside the board (box in picture pixels), where they cover no square or tile."""
        import win32api
        import win32gui
        left, top = win32gui.GetWindowRect(self.hwnd)[:2]
        x0, y0, x1, y1 = box
        x = max(0, left) + x1 + 34
        if x > win32api.GetSystemMetrics(0) - 70:
            x = max(0, max(0, left) + x0 - 64)
        point = int(x), int(max(0, top) + (y0 + y1) / 2)
        if self.focused():
            self.winio.point_at(*point)
            self.winio.move(*point)

    def focused(self):
        return self.winio.foreground() == self.hwnd

    def focus(self):
        return self.winio.focus(self.hwnd)

    def click(self, x, y):
        point = int(round(x)), int(round(y))
        if not self.focused() or not self.winio.uncover(self.hwnd, point) or not self.focused():
            return False
        self.winio.click(*point)
        return True

    def press(self, key):
        if not self.focused():
            return False
        self.winio.press(key)
        return True

    def title(self):
        return self.winio.title(self.hwnd)

    def process(self):
        return self.winio.process_name(self.hwnd)

    def url(self):
        if self.process() not in self.winio.BROWSERS:
            return ""
        try:
            return self.winio.address_bar(self.hwnd) or ""
        except Exception:                           # UI Automation fails while a page redraws: treat as unreadable
            return ""

    def text(self):
        from ..bridge import page_text
        try:
            return page_text(self.hwnd) or ""
        except Exception:
            return ""
