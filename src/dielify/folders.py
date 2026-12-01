"""One folder per kind of file, no household subfolder (Josh, 30 Nov: "libraries are database managed, we don't want
multiple copies of files because of user sub folders").

Music, podcast episodes and audiobooks sit straight in their folders (<music folder>/Artist/Album/...,
<podcasts folder>/Show/..., <audiobooks folder>/Author/...). Who has what is in the database (library_items, podcast
subscriptions, book shelves). Up to 1.0.6 each kind had a subfolder per household (<folder>/<store>/...); at start
`flatten()` moves those files up a level. Stored paths are relative to the folder, so play counts, places, book ids
and episode files all stay the same.

The move is safe to interrupt: the old subfolder is first renamed to `.dielify-moving-<name>` (so an artist folder
that happens to share the household's name can't clash with it), then its contents move up one by one; a later start
carries on. Scans skip dot-folders, so nothing is listed twice meanwhile. A file whose name is already taken in the
folder is never overwritten: it stays in the hidden folder and a notice says where.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

MOVING = ".dielify-moving-"


def _merge(src: Path, dst: Path) -> tuple[int, int]:
    """Move everything in src into dst (same drive: renames). Returns (moved, left behind)."""
    moved = left = 0
    dst.mkdir(parents=True, exist_ok=True)
    for child in sorted(src.iterdir(), key=lambda p: p.name):
        target = dst / child.name
        if not target.exists():
            try:
                os.replace(child, target)
                moved += 1
            except OSError as e:
                log.warning("Folders: couldn't move %s: %s", child, e)
                left += 1
        elif child.is_dir() and target.is_dir():
            m, l_ = _merge(child, target)
            moved, left = moved + m, left + l_
        else:  # a file already there by that name: never overwrite
            left += 1
    try:
        src.rmdir()
    except OSError:
        pass
    return moved, left


def flatten(root: Path, names: list[str]) -> tuple[int, int]:
    """Move <root>/<name>/... up into <root>/ for each household name (and finish any move a past start began).
    Returns (moved, left behind)."""
    if not root.is_dir():
        return 0, 0
    wanted = {n.casefold() for n in names if n}
    moved = left = 0
    for child in list(root.iterdir()):
        if child.is_dir() and child.name.casefold() in wanted and not child.name.startswith("."):
            hidden = root / (MOVING + child.name)
            try:
                os.replace(child, hidden)
            except OSError as e:
                log.warning("Folders: couldn't start moving %s (a file in it may be open): %s", child, e)
                continue
    for hidden in [c for c in root.iterdir() if c.is_dir() and c.name.startswith(MOVING)]:
        m, l_ = _merge(hidden, root)
        moved, left = moved + m, left + l_
        if l_:
            log.warning("Folders: %d item(s) left in %s (their names were already taken in %s)", l_, hidden, root)
    return moved, left


def flatten_all() -> None:
    """At start, before any scan: music, podcasts and audiobooks folders lose their household subfolders."""
    from . import notices
    from . import settings as settings_mod
    from .library import people
    from .paths import safe_name
    s = settings_mod.load()
    # Once only (review 1 Dec 2026): after that, a folder named like a person is a real artist or author ("Josh",
    # or a kid's name) and must stay. Later starts only finish a move that was interrupted (.dielify-moving-*).
    first = int(s.folders_flat_v or 0) < 1
    names = sorted({safe_name(p["store"]) for p in people()} | {safe_name(p["profile"]) for p in people()}
                   | {safe_name(s.active_profile)}) if first else []
    roots = [("music", Path(s.library_root) if s.library_root else None),
             ("podcasts", Path(s.podcasts_root) if s.podcasts_root else None),
             ("audiobooks", Path(s.books_root) if s.books_root else None)]
    for kind, root in roots:
        if root is None:
            continue
        try:
            moved, left = flatten(root, names)
        except OSError as e:
            log.warning("Folders: moving the %s files in %s stopped: %s (carries on next start)", kind, root, e)
            continue
        if moved:
            log.info("Folders: moved %d %s item(s) up into %s (no household subfolder any more)", moved, kind, root)
        key = f"folders-left:{kind}"
        stores = sorted({p["store"] for p in people()}) or [s.active_profile]
        if left:
            for st in stores:
                notices.post(f"{key}:{st}", st, f"Some {kind} files weren't moved",
                         f"{left} item(s) in {root} already had a file of the same name, so Dielify left them in the "
                         f"hidden folder {MOVING}... inside it. Nothing was overwritten; compare them and delete the "
                             f"copy you don't need.", level=notices.WARNING, parents_only=True)
        else:
            for st in stores:
                notices.remove(f"{key}:{st}")
    if first:
        settings_mod.set_value("folders_flat_v", "1")
