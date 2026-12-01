"""Audiobooks that are on the drive twice (Josh, 2 Dec 2026: "build a duplicate detector to remove them, that's a lot
of drive taken up"; his Dungeon Crawler Carl 3-8 were in DL/ and again in Matt Dinniman/Dungeon Crawler Carl/).

- Same book, twice: the same title and author and the same length (within a few seconds): one copy can go.
- Different editions: the same title and author but another recording (other length): listed, never suggested.
Which copy to keep: the one someone is listening to (a place, bookmarks), then the one in a tidy folder (not loose in a
download folder), then the one with Audible's details. Removing a copy moves its files to the Windows Recycle Bin (it
can be got back) and moves everyone's place, bookmarks, listening time, collections and "who it's for" onto the copy
that stays. Only ever on a parent's click."""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

from . import books
from .library import connect

log = logging.getLogger(__name__)
SAME_S = 5            # copies: lengths this close (seconds) ...
SAME_SHARE = 0.001    # ... or this share of the length (long books are measured a little differently by tools)
EDITION_SHARE = 0.15  # editions: other recordings of one book are close in length (Leviathan Wakes 19.2 / 20.9 h);
                      # seven Narnia dramas of 2.5-3.7 h wrongly named alike are not editions (Josh, 2 Dec)
LOOSE = {"dl", "download", "downloads", "new", "incoming", "temp", "tmp", "inbox", "unsorted", "to sort", "misc"}


class DupeError(Exception):
    pass


def _key(text: str) -> str:
    t = books.clean_title(text) or text or ""
    t = re.sub(r"\(unabridged\)|\[unabridged\]", "", t, flags=re.I)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t.lower()).split())


def _size(bid: str) -> int:
    total = 0
    for f in books.files_of(bid):
        p = books.file_path(bid, f["idx"])
        try:
            total += p.stat().st_size if p else 0
        except OSError:
            pass
    return total


def _listeners(bid: str) -> dict:
    with connect() as conn:
        places = conn.execute("SELECT COUNT(*) FROM book_progress WHERE book_id = ? AND (position_s > 5 OR finished)",
                              (bid,)).fetchone()[0]
        marks = conn.execute("SELECT COUNT(*) FROM book_bookmarks WHERE book_id = ?", (bid,)).fetchone()[0]
    return {"places": places, "bookmarks": marks}


def _tidy(relpath: str) -> int:
    """How tidy a copy's place is: inside Author/... folders beats loose in a download folder."""
    parts = Path(relpath).parts
    loose = any(Path(p).stem.lower() in LOOSE for p in parts)   # "DL/x.m4b", or a one-book folder called DL
    return (0 if loose else 2) + min(len(parts), 3)


def _side_by_side(a: str, b: str) -> bool:
    """Two single-file books in the same folder (Narnia's dramas): a series, never editions of each other."""
    pa, pb = Path(a), Path(b)
    return pa.suffix.lower() in books.AUDIO and pb.suffix.lower() in books.AUDIO and pa.parent == pb.parent


def find(store: str) -> list[dict]:
    """Groups of the same title and author: kind "copies" (one can go) or "editions" (different recordings)."""
    with connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM books WHERE store = ?", (store,))]
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        d = books.details(r)
        author = (d.get("authors") or [""])[0]
        groups.setdefault((_key(d.get("title") or ""), _key(author)), []).append({"r": r, "d": d})
    out = []
    for (title, _), members in groups.items():
        if len(members) < 2 or not title:
            continue
        members.sort(key=lambda m: m["r"]["duration_s"] or 0)
        # split into clusters of equal length (copies); a cluster of one next to others = an edition
        clusters: list[list[dict]] = []
        for m in members:
            dur = m["r"]["duration_s"] or 0
            last = (clusters[-1][-1]["r"]["duration_s"] or 0) if clusters else None
            if clusters and abs(dur - last) <= max(SAME_S, SAME_SHARE * dur):
                clusters[-1].append(m)
            else:
                clusters.append([m])
        for c in clusters:
            if len(c) > 1:
                out.append(_group("copies", c))
        # editions: only recordings close in length, in different places (books side by side in one folder with one
        # name are a series named badly, never editions of each other)
        firsts = [cl[0] for cl in clusters]
        eds = []
        for m in firsts:
            dur = m["r"]["duration_s"] or 0
            near = [x for x in firsts if x is not m and abs((x["r"]["duration_s"] or 0) - dur) <= EDITION_SHARE * max(dur, 1)
                    and not _side_by_side(x["r"]["relpath"], m["r"]["relpath"])]
            if near:
                eds.append(m)
        if len(eds) > 1:
            out.append(_group("editions", eds))
    out.sort(key=lambda g: (g["kind"] != "copies", -g["extra_bytes"], g["title"].casefold()))
    return out


def _group(kind: str, members: list[dict]) -> dict:
    copies = []
    for m in members:
        r, d = m["r"], m["d"]
        who = _listeners(r["id"])
        copies.append({"id": r["id"], "relpath": r["relpath"], "size": _size(r["id"]), "duration_s": r["duration_s"] or 0,
                       "asin": d.get("asin"), "matched": r.get("match_state") in ("auto", "picked", "manual"),
                       "people": books.shelf_of(r["id"]), **who})
    best = max(copies, key=lambda c: (c["places"] + c["bookmarks"] > 0, c["places"] + c["bookmarks"], _tidy(c["relpath"]),
                                      c["matched"], bool(c["asin"]), c["relpath"]))
    d0 = members[0]["d"]
    extra = sum(c["size"] for c in copies if c is not best) if kind == "copies" else 0
    return {"kind": kind, "title": d0.get("title") or "", "author": ", ".join(d0.get("authors") or []),
            "copies": copies, "keep": best["id"], "extra_bytes": extra}


# --- removing a copy -----------------------------------------------------------------------------------------

def recycle(paths: list[Path]) -> None:
    """Into the Windows Recycle Bin (can be got back); elsewhere, deleted."""
    paths = [p for p in paths if p.exists()]
    if not paths:
        return
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
        FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
        op = SHFILEOPSTRUCTW(None, FO_DELETE, "".join(str(p.resolve()) + "\0" for p in paths) + "\0", None,
                             FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI, False, None, None)
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))  # type: ignore[attr-defined]
        if rc != 0 or op.fAnyOperationsAborted:
            raise DupeError(f"Windows couldn't move the files to the Recycle Bin (error {rc})")
        return
    import shutil
    for p in paths:
        shutil.rmtree(p) if p.is_dir() else p.unlink()


def _merge(conn, old: str, keep: str, scale: float) -> None:
    """Everyone's things move from `old` to `keep` (positions scaled for another edition's length)."""
    for p, pos, fin, fat, upd in conn.execute(
            "SELECT profile, position_s, finished, finished_at, updated_at FROM book_progress WHERE book_id = ?", (old,)).fetchall():
        cur = conn.execute("SELECT updated_at FROM book_progress WHERE profile = ? AND book_id = ?", (p, keep)).fetchone()
        if cur is None or (cur[0] or 0) < (upd or 0):   # the more recent place wins
            conn.execute("INSERT OR REPLACE INTO book_progress (profile, book_id, position_s, finished, finished_at, updated_at) "
                         "VALUES (?,?,?,?,?,?)", (p, keep, pos * scale, fin, fat, upd))
    conn.execute("UPDATE book_bookmarks SET book_id = ?, position_s = position_s * ? WHERE book_id = ?", (keep, scale, old))
    conn.execute("UPDATE book_sessions SET book_id = ?, start_pos = start_pos * ?, end_pos = end_pos * ? WHERE book_id = ?",
                 (keep, scale, scale, old))
    conn.execute("UPDATE OR IGNORE book_collection_items SET book_id = ? WHERE book_id = ?", (keep, old))
    conn.execute("INSERT OR IGNORE INTO book_shelf (profile, book_id, added_at, added_by) "
                 "SELECT profile, ?, added_at, added_by FROM book_shelf WHERE book_id = ?", (keep, old))


def remove_copy(store: str, keep: str, remove: str) -> int:
    """Move `remove`'s files to the Recycle Bin and everything about it onto `keep`. Returns the bytes freed."""
    rk, rr = books.row(keep), books.row(remove)
    if rk is None or rr is None or keep == remove:
        raise DupeError("That book isn't there any more")
    if rk["store"].casefold() != store.casefold() or rr["store"].casefold() != store.casefold():
        raise DupeError("Not your household's books")
    if _key(books.details(rk).get("title") or "") != _key(books.details(rr).get("title") or ""):
        raise DupeError("Those aren't the same book")
    root = books.folder(store)
    target = (root / rr["relpath"]).resolve()
    if root.resolve() not in target.parents:
        raise DupeError("That copy isn't in the audiobooks folder")
    own = [p.resolve() for p in (books.file_path(remove, f["idx"]) for f in books.files_of(remove)) if p is not None]
    if any(root.resolve() not in p.parents for p in own):
        raise DupeError("That copy isn't in the audiobooks folder")
    freed = _size(remove)
    scale = (rk["duration_s"] or 1) / (rr["duration_s"] or 1)
    from .watch import BOOKS_LOCK, mine
    with BOOKS_LOCK:   # the folder watcher leaves Dielify's own changes alone
        mine(target, *own)
        # only this book's own audio; its folder too (cover, notes) once no other audio is left in it
        recycle(own)
        if target.is_dir() and not any(p.suffix.lower() in books.AUDIO for p in target.rglob("*") if p.is_file()):
            recycle([target])
        parent = target.parent if not target.is_dir() else target
        while parent != root.resolve() and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()   # an emptied Author/Series folder goes too
            parent = parent.parent
        with connect() as conn:
            _merge(conn, remove, keep, scale)
            for t, col in (("books", "id"), ("book_files", "book_id"), ("book_shelf", "book_id"), ("book_progress", "book_id"),
                           ("book_collection_items", "book_id")):
                conn.execute(f"DELETE FROM {t} WHERE {col} = ?", (remove,))
    (books.covers_dir() / f"{remove}.jpg").unlink(missing_ok=True)
    log.info("Duplicate audiobook removed: %s (kept %s), %.1f GB to the Recycle Bin", rr["relpath"], rk["relpath"], freed / 1e9)
    return freed
