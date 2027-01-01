"""Tidy a folder by type or month: a list first, and nothing moves until you confirm."""
import datetime as dt
import html
import re
from pathlib import Path

from ..results import Result
from ..router import act
from .desktop import folder

KINDS = {"Images": "jpg jpeg png gif webp bmp svg heic", "Videos": "mp4 mkv mov avi webm", "Audio": "mp3 wav m4a flac ogg aac",
         "Documents": "pdf doc docx txt md odt rtf ppt pptx xls xlsx csv epub", "Archives": "zip rar 7z tar gz iso",
         "Installers": "exe msi msix apk", "Code": "py js ts html css json java c cpp ipynb sh ps1 yaml yml"}
SKIP = {".ini", ".lnk", ".url", ".tmp", ".crdownload", ".part"}


def match(body):
    t = body.lower()
    if x := re.fullmatch(r"(?:organi[sz]e|sort(?: out)?|tidy(?: up)?|clean up|arrange)(?: my| the)? (downloads|desktop|documents|pictures)"
                         r"(?: folder)?(?: files)?(?: by (type|kind|date|month))?", t):
        return act("organize_plan", f"Planning {x[1]}", where=x[1], by="date" if x[2] in ("date", "month") else "type")
    return None


def plan(root, by="type"):
    """[(source, destination)] for the loose files at the top of root. Nothing is touched."""
    moves, taken = [], set()
    for path in sorted(Path(root).iterdir()):
        if not path.is_file() or path.name.startswith((".", "~$")) or path.suffix.lower() in SKIP or path.stat().st_file_attributes & 6:
            continue
        if by == "date":
            sub = f"{dt.datetime.fromtimestamp(path.stat().st_mtime):%Y-%m}"
        else:
            sub = next((name for name, kinds in KINDS.items() if path.suffix.lower()[1:] in kinds.split()), "Other")
        target, n = Path(root) / sub / path.name, 1
        while target.exists() or target in taken:
            target, n = Path(root) / sub / f"{path.stem} ({n}){path.suffix}", n + 1
        taken.add(target)
        moves.append((path, target))
    return moves


class Files:
    pending_moves = ()

    def do_organize_plan(self, where, by="type"):
        root = folder(where)
        if not root:
            return Result(False, f"I can't find {where}")
        moves = plan(root, by)
        if not moves:
            return Result(True, f"Nothing loose to organize in {where}")
        self.pending_moves = tuple(moves)
        rows = [f"{html.escape(a.name)} &rarr; <b>{html.escape(b.parent.name)}</b>" for a, b in moves]
        return Result(True, f"Move {len(moves)} files in {where}? Nothing has moved yet",
                      [(f"Move {len(moves)} files", act("organize_apply", "Moving files", confirmed=True))],
                      panel=(f"Plan for {where}", rows))

    def do_organize_apply(self, confirmed=False):
        moves, self.pending_moves = self.pending_moves, ()
        if not confirmed or not moves:
            return Result(False, "Say 'organize my downloads' to see the list first")
        done = []
        for source, target in moves:
            self.check()
            if not source.is_file() or target.exists():
                continue                    # it changed since the list was shown
            try:
                target.parent.mkdir(exist_ok=True)
                source.rename(target)
                done.append((source, target))
            except OSError:
                continue                    # open in another program

        def undo():
            for source, target in done:
                if target.is_file() and not source.exists():
                    target.rename(source)
        if done:
            self.remember_undo(f"moving {len(done)} files", undo)
        left = len(moves) - len(done)
        return Result(bool(done), f"Moved {len(done)} files" + (f", {left} couldn't move" if left else ""))
