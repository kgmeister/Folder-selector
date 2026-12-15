#!/usr/bin/env python3
"""
Folder Selector engine: picks a random subfolder of a parent folder. Used by the app (app.py) and the command
line (folder_selector.py), so both pick the same way.

Three ways to decide how deep the pick lands:
  * random  - a random depth from 1 to a maximum (or no limit); every depth that exists is equally likely,
              then a random folder at that depth
  * fixed   - exactly N levels below the parent (1 = a direct subfolder)
  * even    - every folder down to the maximum depth has the same chance (scans the whole tree)

Symlinks and Windows junctions are never followed, so loops are impossible. Folders that cannot be read count
as empty. Recycle bins and similar system folders are always skipped.
"""
import json, os, random, sys, threading
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

MODES = ("random", "fixed", "even")
MODE_LABELS = {"random": "Random depth", "fixed": "Fixed depth", "even": "Even odds"}
NO_LIMIT = 0                    # max_depth value meaning "as deep as the tree goes"
UNLIMITED_DEPTH = 256           # what NO_LIMIT means in practice
EVEN_SCAN_LIMIT = 300_000       # stop an even-odds scan after this many folders (it then picks from those seen)
HISTORY_LENGTH = 25
ALWAYS_SKIP = {"$recycle.bin", "system volume information", "lost+found", "$windows.~bt", "$windows.~ws"}

ANDROID = os.environ.get("FLET_PLATFORM") == "android" or sys.platform == "android"
# Portable app (built by make_portable.py): <folder>/app/folder_core.py next to <folder>/runtime and <folder>/data.
# Then settings live in <folder>/data and nothing is written anywhere else on the PC.
PORTABLE_ROOT = Path(__file__).resolve().parent.parent
PORTABLE = (PORTABLE_ROOT / "runtime").is_dir() and (PORTABLE_ROOT / "data").is_dir()
if ANDROID:                # the app's private storage (Flet provides it)
    APP_DATA = Path(os.environ.get("FLET_APP_STORAGE_DATA") or Path.home()) / "FolderSelector"
elif PORTABLE:
    APP_DATA = PORTABLE_ROOT / "data"
else:
    APP_DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "FolderSelector"
SETTINGS_FILE = APP_DATA / "settings.json"

class PickError(Exception):
    """Nothing could be picked; the message says why in plain words."""

class Cancelled(Exception):
    pass

@dataclass
class PickResult:
    root: Path
    parts: list                          # folder names from the root down to the pick
    scanned: int                         # folders listed to find it
    candidates: Optional[int] = None     # even-odds mode: how many folders were in the draw
    partial: bool = False                # even-odds mode: the scan stopped early (huge tree)

    @property
    def path(self) -> Path:
        return self.root.joinpath(*self.parts)

    @property
    def name(self) -> str:
        return self.parts[-1]

    @property
    def depth(self) -> int:
        return len(self.parts)

@dataclass
class Options:
    mode: str = "random"
    depth: int = 3                      # fixed: the exact depth; random/even: the maximum (NO_LIMIT = none)
    include_hidden: bool = False
    seed: Optional[int] = None          # tests: repeatable picks

    def describe(self) -> str:
        if self.mode == "fixed":
            return f"exactly {self.depth} level{'s' if self.depth != 1 else ''} deep"
        limit = "any depth" if self.depth == NO_LIMIT else f"up to {self.depth} level{'s' if self.depth != 1 else ''} deep"
        return f"{MODE_LABELS[self.mode].lower()}, {limit}"

def _hidden_attr(entry: os.DirEntry) -> bool:
    """Windows: the folder has the Hidden or System attribute."""
    attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attrs & 0x6)            # FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM

class Picker:
    def __init__(self, opts: Options, cancel: Optional[threading.Event] = None):
        self.opts = opts
        self.rng = random.Random(opts.seed)
        self.cancel = cancel
        self.scanned = 0
        self._cache: dict = {}

    # ---------------- listing ----------------
    def list_dir(self, path: Path) -> list:
        """Names of the subfolders of `path` that can be picked, sorted (so seeded picks are repeatable)."""
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled()
        names = []
        try:
            with os.scandir(path) as it:
                for e in it:
                    try:
                        if not e.is_dir(follow_symlinks=False) or e.is_symlink():
                            continue
                        if getattr(e, "is_junction", None) and e.is_junction():
                            continue
                        if e.name.lower() in ALWAYS_SKIP:
                            continue
                        if not self.opts.include_hidden and (e.name.startswith(".") or _hidden_attr(e)):
                            continue
                    except OSError:
                        continue
                    names.append(e.name)
        except OSError:
            pass                        # unreadable folder: counts as empty
        self.scanned += 1
        names.sort()
        return names

    def children(self, path: Path) -> list:
        key = str(path)
        if key not in self._cache:
            self._cache[key] = self.list_dir(path)
        return self._cache[key]

    # ---------------- strategies ----------------
    def find_at_depth(self, path: Path, remaining: int) -> Optional[list]:
        """Random depth-first walk that backs out of branches that are too shallow."""
        kids = list(self.children(path))
        self.rng.shuffle(kids)
        for k in kids:
            if remaining == 1:
                return [k]
            deeper = self.find_at_depth(path / k, remaining - 1)
            if deeper is not None:
                return [k, *deeper]
        return None

    def pick(self, root: Path) -> PickResult:
        root = Path(root)
        if not root.is_dir():
            raise PickError(f"The parent folder does not exist (any more):\n{root}")
        mode, depth = self.opts.mode, self.opts.depth
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        max_depth = UNLIMITED_DEPTH if depth == NO_LIMIT else max(1, depth)
        sys.setrecursionlimit(max(sys.getrecursionlimit(), UNLIMITED_DEPTH * 3 + 100))

        if mode == "fixed":
            parts = self.find_at_depth(root, max(1, depth))
            if parts is None:
                raise PickError("This folder has no subfolders to pick from." if depth <= 1 else
                                f"There are no folders {depth} levels deep in here. Try a smaller depth.")
            return PickResult(root, parts, self.scanned)

        if mode == "random":
            # Draw a depth from 1..limit. If nothing exists at that depth, nothing exists deeper either, so shrink
            # the range and draw again: in the end every depth that exists is equally likely.
            limit = max_depth
            while limit >= 1:
                d = self.rng.randint(1, limit)
                parts = self.find_at_depth(root, d)
                if parts is not None:
                    return PickResult(root, parts, self.scanned)
                limit = d - 1
            raise PickError("This folder has no subfolders to pick from.")

        # even odds: breadth-first scan with reservoir sampling (every folder seen has the same chance of being
        # the one kept, without storing them all)
        queue = deque([(root, [])])
        chosen, seen, partial = None, 0, False
        while queue:
            path, parts = queue.popleft()
            for name in self.list_dir(path):
                child = [*parts, name]
                seen += 1
                if self.rng.randrange(seen) == 0:
                    chosen = child
                if len(child) < max_depth:
                    queue.append((path / name, child))
            if self.scanned >= EVEN_SCAN_LIMIT and queue:
                partial = True
                break
        if chosen is None:
            raise PickError("This folder has no subfolders to pick from.")
        return PickResult(root, chosen, self.scanned, candidates=seen, partial=partial)

def pick(root, opts: Options, cancel: Optional[threading.Event] = None) -> PickResult:
    return Picker(opts, cancel).pick(Path(root))

# ---------------- settings (remembered between runs, shared by the app and the command line) ----------------
DEFAULT_SETTINGS = {"root": None, "mode": "random", "fixed_depth": 1, "max_depth": 3, "include_hidden": False,
                    "history": []}

def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            s.update({k: v for k, v in data.items() if k in DEFAULT_SETTINGS})
    except (OSError, ValueError):
        pass
    if s["mode"] not in MODES:
        s["mode"] = "random"
    if not isinstance(s["history"], list):
        s["history"] = []
    return s

def save_settings(settings: dict):
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
    except OSError:
        pass                            # settings are a convenience; never fail a pick over them

def add_to_history(settings: dict, path) -> None:
    p = str(path)
    hist = [h for h in settings.get("history", []) if h != p]
    settings["history"] = [p, *hist][:HISTORY_LENGTH]

# ---------------- opening a folder ----------------
def open_folder(path) -> bool:
    """Show the folder in Explorer / the file manager (PC). Android is handled by the app."""
    path = str(path)
    if not os.path.isdir(path):
        return False
    try:
        if hasattr(os, "startfile"):
            os.startfile(path)                               # Windows
        else:
            import subprocess
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False
