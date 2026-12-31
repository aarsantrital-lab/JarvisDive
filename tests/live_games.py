"""Chess and 2048 played for real in a throwaway Brave window, with the pointer running.
Run: python tests/live_games.py [chess black 2048] [--url URL --mark WORD]. Idle PC only."""
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard  # noqa: E402  (protects every window that is already open)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from jarvis import config, winio
from jarvis.cursor import Cursor
from jarvis.executor import Executor
from jarvis.pipeline import Halted

PAGES = Path(__file__).resolve().parent / "pages"
check = guard.Checks()


def play(ex, browser, action, args, done, limit):
    """Run a game action until done(title) is true or the time is up, then stop it. Returns (result, seconds)."""
    out = []

    def run():
        try:
            out.append(getattr(ex, "do_" + action)(**args))
        except Halted:
            out.append(None)
        except Exception as e:          # noqa: BLE001  (a test report, not handling)
            out.append(e)
    worker = threading.Thread(target=run, daemon=True)
    started = time.time()
    ex.halt_event.clear()
    worker.start()
    while worker.is_alive() and time.time() - started < limit and not done(winio.title(browser.hwnd)):
        time.sleep(0.1)
    took = time.time() - started
    ex.halt_event.set()
    worker.join(15)
    ex.halt_event.clear()
    result = out[0] if out else "did not stop"
    return result, took


def plies(title):
    return len(re.findall(r"\b[a-h][1-8][a-h][1-8][qrbn]?\b", title))


def chess_part(ex, url, mark, label, color=""):
    browser = guard.Browser(url, mark=mark)
    try:
        time.sleep(4)
        browser.focus()
        def moves():
            return len(ex.chess_session.board.move_stack) if ex.chess_session else 0
        ex.chess_session = None
        result, took = play(ex, browser, "chess", {"command": "start", "color": color}, lambda t: max(plies(t), moves()) >= 14, 75)
        title = winio.title(browser.hwnd)
        image = winio.window_image(browser.hwnd)[0]
        image.resize((image.width // 2, image.height // 2)).save(config.DATA / "game.png")
        check(f"{label}: plays moves", moves() >= 14, f"{moves()} plies in {took:.0f}s | {ex.chess_session and ex.chess_session.board.fen()} | {getattr(result, 'message', result)}")
        check(f"{label}: stops when told", result is None or getattr(result, "ok", False), getattr(result, "message", result))
    finally:
        browser.close()


def part_2048(ex, url, mark, label, target=256, limit=90):
    browser = guard.Browser(url, mark=mark)
    try:
        time.sleep(4)
        browser.focus()
        result, took = play(ex, browser, "2048", {"command": "start", "target": target}, lambda t: False, limit)
        title = winio.title(browser.hwnd)
        moves = re.search(r"moves=(\d+)", title)
        rate = f"{int(moves[1]) / took:.1f} moves/s" if moves else ""
        image = winio.window_image(browser.hwnd)[0]
        image.resize((image.width // 2, image.height // 2)).save(config.DATA / "game.png")
        check(f"{label}: reaches {target}", getattr(result, "ok", False), f"{getattr(result, 'message', result)} | {took:.0f}s {rate} | {title}")
    finally:
        browser.close()


def main():
    args = sys.argv[1:]
    url = args[args.index("--url") + 1] if "--url" in args else ""
    mark = args[args.index("--mark") + 1] if "--mark" in args else "JTEST"
    parts = [a for i, a in enumerate(args) if a in ("chess", "black", "2048")] or ["chess", "black", "2048"]
    app = QApplication(sys.argv)
    winio.pointer = Cursor()
    ex = Executor(threading.Event(), config.load("settings"))
    ex.ui_status = lambda text, detail="": None

    def work():
        try:
            for part in parts:
                if part == "chess":
                    chess_part(ex, url or (PAGES / "chess.html").as_uri(), mark, "chess")
                elif part == "black":
                    chess_part(ex, (PAGES / "chess.html").as_uri() + "?black", mark, "chess as black")
                else:
                    part_2048(ex, url or (PAGES / "game2048.html").as_uri() + "?seed=7", mark, "2048")
        finally:
            check.summary()
            QTimer.singleShot(0, app, app.quit)
    threading.Thread(target=work, daemon=True).start()
    winio.pointer.apply_look()
    app.exec()


if __name__ == "__main__":
    main()
