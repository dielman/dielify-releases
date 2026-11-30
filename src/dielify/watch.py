"""Live folder watching (Josh, 1 Dec 2026): songs and audiobooks you put in their folders show up by themselves,
within seconds, without a Rescan. (Podcast episodes are only ever written by Dielify, so that folder isn't watched.)

How it stays safe:
- MUSIC_LOCK / BOOKS_LOCK: Dielify's own changes to the music / audiobooks folders (a download moving into place and
  being added, a song re-tagged and renamed, a song deleted, a book import) hold them, and so do scans. A scan never sees one of
  those half done (e.g. a kid's download before it's in her library, or a renamed song before its row moved).
- mine(path): files Dielify just wrote are not "changes" (no scan after every download).
- A scan runs once nothing has changed for QUIET_S, so a big copy is scanned after it ends. Anything read half
  copied anyway is fixed by the next round (the file's size / time changed, so the scan reads it again).
- Folders that aren't there (drive not ready, not made yet) are looked for again every RECHECK_S; changing a folder
  in Settings is picked up the same way.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

MUSIC_LOCK = threading.RLock()   # the music folder's files and their rows
BOOKS_LOCK = threading.RLock()   # the audiobooks folder's (apart: a long book scan never holds up downloads)
QUIET_S = 5.0
RECHECK_S = 30.0
MINE_S = 120.0
ENABLED = True  # tests switch it off (conftest): they scan by hand

# what counts as a change worth a scan
AUDIO = {".m4a", ".m4b", ".mp3", ".opus", ".ogg", ".oga", ".flac", ".aac", ".wav", ".webm", ".mp4", ".wma"}
SKIP_PARTS = (".dielify-dl-", ".dielify-moving-", ".dielify-import")

_mine: dict[str, float] = {}
_mine_lock = threading.Lock()


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def mine(*paths) -> None:
    """Dielify is about to write / move / delete these: their events aren't someone's changes."""
    until = time.monotonic() + MINE_S
    with _mine_lock:
        for p in paths:
            if p:
                _mine[_key(p)] = until


def _is_mine(path: str) -> bool:
    now = time.monotonic()
    with _mine_lock:
        for k in [k for k, t in _mine.items() if t < now]:
            del _mine[k]
        return _key(path) in _mine


def counts(path: str, is_dir: bool) -> bool:
    """Is this event about something a scan would care about?"""
    if any(s in path for s in SKIP_PARTS):
        return False
    if is_dir:
        return True  # a folder copied / moved / deleted (its files may not each get an event)
    return Path(path).suffix.lower() in AUDIO and not _is_mine(path)


class Watcher:
    """Watches named folders; after a quiet spell calls that folder's job (in this thread, one at a time)."""

    def __init__(self, folders: dict[str, Callable[[], Path | None]], jobs: dict[str, Callable[[], None]],
                 quiet_s: float | None = None):
        self.folders, self.jobs = folders, jobs   # name -> where it is now / what to do when it changed
        self.quiet_s = QUIET_S if quiet_s is None else quiet_s
        self._changed: dict[str, float] = {}       # name -> time of the last change
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._watching: dict[str, tuple[str, object]] = {}   # name -> (folder, watch handle)
        self._observer = None
        self._thread: threading.Thread | None = None

    # --- events ---------------------------------------------------------------------------------------
    def changed(self, name: str) -> None:
        with self._lock:
            self._changed[name] = time.monotonic()
        self._wake.set()

    def _handler(self, name: str):
        from watchdog.events import FileSystemEventHandler
        watcher = self

        class Handler(FileSystemEventHandler):
            def on_any_event(self, event):
                if event.event_type in ("opened", "closed", "closed_no_write"):
                    return
                if event.is_directory and event.event_type == "modified":
                    return  # Windows says this for any change inside: the file's own event follows
                paths = [event.src_path, getattr(event, "dest_path", "") or ""]
                if any(p and counts(os.fsdecode(p), event.is_directory) for p in paths):
                    watcher.changed(name)
        return Handler()

    # --- folders ---------------------------------------------------------------------------------------
    def _refresh(self) -> None:
        """(Re)start watching each folder: it appeared, moved (Settings) or went away."""
        for name, where in self.folders.items():
            try:
                folder = where()
            except Exception:  # noqa: BLE001
                folder = None
            folder_s = str(folder) if folder is not None and Path(folder).is_dir() else ""
            current = self._watching.get(name)
            if current and current[0] == folder_s:
                continue
            if current:
                try:
                    self._observer.unschedule(current[1])
                except Exception:  # noqa: BLE001 - already gone with its folder
                    pass
                self._watching.pop(name, None)
            if folder_s:
                try:
                    handle = self._observer.schedule(self._handler(name), folder_s, recursive=True)
                    self._watching[name] = (folder_s, handle)
                    if current:  # a new folder: what's in it now counts as a change
                        self.changed(name)
                    log.info("Watching the %s folder: %s", name, folder_s)
                except Exception as e:  # noqa: BLE001 - tried again in RECHECK_S
                    log.warning("Can't watch the %s folder %s: %s", name, folder_s, e)

    def _due(self) -> list[str]:
        now = time.monotonic()
        with self._lock:
            due = [n for n, t in self._changed.items() if now - t >= self.quiet_s]
            for n in due:
                del self._changed[n]
        return due

    def _run(self) -> None:
        last_refresh = 0.0
        while not self._stop.is_set():
            if time.monotonic() - last_refresh >= RECHECK_S:
                self._refresh()
                last_refresh = time.monotonic()
            for name in self._due():
                try:
                    self.jobs[name]()
                except Exception:  # noqa: BLE001 - the next change tries again
                    log.exception("Scan after a change in the %s folder failed", name)
            with self._lock:
                waiting = bool(self._changed)
            self._wake.wait(1.0 if waiting else RECHECK_S)
            self._wake.clear()

    def start(self) -> None:
        if not ENABLED:
            return
        from watchdog.observers import Observer
        self._observer = Observer()
        self._observer.daemon = True
        self._observer.start()
        self._thread = threading.Thread(target=self._run, name="dielify-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._observer is not None:
            try:
                self._observer.stop()
            except Exception:  # noqa: BLE001
                pass


def for_server(book_worker) -> Watcher:
    """The music folder (scanned for the PC's own household) and the audiobooks folder (the books job)."""
    from . import books
    from .library import library_for
    from .settings import load

    def music_folder():
        return load().profile_library()

    def scan_music():
        s = load()
        res = library_for(s.active_profile, s).scan()
        if res.added or res.updated or res.removed:
            log.info("Music folder changed: %d added, %d updated, %d removed", res.added, res.updated, res.removed)

    def scan_books():
        book_worker.kick()   # scans every household's books and matches the new ones

    w = Watcher({"music": music_folder, "audiobooks": lambda: books.folder("")},
                {"music": scan_music, "audiobooks": scan_books})
    w.changed("music")   # songs copied in while Dielify was closed (books: the books job scans at start)
    return w
