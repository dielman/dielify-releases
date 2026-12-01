"""Audiobook tools (Josh, 1 Dec 2026, the 1.2 "Later" list): a book's files in another order or turned off, a chapter
editor, editing many books at once, writing Dielify's details into the files, and merging a book into one .m4b.

Files, order and chapters live in Dielify's database (books.chosen) like every other edit, so they survive rescans;
only "Write into the files" and "Merge" change the files themselves, and only when someone asks."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import books
from .library import connect

log = logging.getLogger(__name__)

AAC = {".m4b", ".m4a", ".mp4", ".aac"}


# --- the files: order, on / off ---------------------------------------------------------------------------------

def all_files(bid: str) -> list[dict]:
    """Every file of the book, the ones that play first (in play order), then the ones turned off."""
    r = books.row(bid)
    meta = json.loads(r["file_meta"] or "{}")
    chosen = json.loads(r["chosen"] or "{}")
    found = meta.get("files") or [{"relpath": f["relpath"], "duration_s": f["duration_s"]} for f in books.files_of(bid)]
    on = [f["relpath"] for f in books.files_of(bid)]
    off = set(chosen.get("files_off") or [])
    by = {f["relpath"]: f for f in found}
    out = [{"relpath": p, "name": Path(p).name, "duration_s": by.get(p, {}).get("duration_s", 0), "on": True} for p in on]
    out += [{"relpath": f["relpath"], "name": Path(f["relpath"]).name, "duration_s": f["duration_s"], "on": False}
            for f in found if f["relpath"] in off and f["relpath"] not in on]
    return out


def apply_files(conn, bid: str) -> None:
    """Put the book's files in the chosen order and leave out the ones turned off (after every scan of the book and
    after a change). Chapters that were one per file follow the new order."""
    r = conn.execute("SELECT chosen, file_meta FROM books WHERE id = ?", (bid,)).fetchone()
    if r is None:
        return
    chosen = json.loads(r["chosen"] or "{}")
    order, off = chosen.get("file_order") or [], set(chosen.get("files_off") or [])
    meta = json.loads(r["file_meta"] or "{}")
    rows = [dict(x) for x in conn.execute("SELECT idx, relpath, duration_s FROM book_files WHERE book_id = ? ORDER BY idx", (bid,))]
    if not rows or (not order and not off and not meta.get("_arranged")):
        return
    found = meta.get("files") or rows
    pos = {p: i for i, p in enumerate(order)}
    natural = {f["relpath"]: i for i, f in enumerate(found)}
    every = sorted(found, key=lambda f: (pos.get(f["relpath"], 10**6), natural.get(f["relpath"], 0)))
    keep = [f for f in every if f["relpath"] not in off] or every[:1]   # a book always has a file to play
    conn.execute("DELETE FROM book_files WHERE book_id = ?", (bid,))
    at = 0.0
    for i, f in enumerate(keep):
        conn.execute("INSERT INTO book_files (book_id, idx, relpath, duration_s, start_s) VALUES (?,?,?,?,?)",
                     (bid, i, f["relpath"], f["duration_s"], at))
        at += f["duration_s"]
    if meta.get("chapters_per_file"):
        meta["chapters"] = [{"title": Path(f["relpath"]).stem, "start_s": round(sum(x["duration_s"] for x in keep[:i]), 3)}
                            for i, f in enumerate(keep)]
    meta["_arranged"] = bool(order or off)
    conn.execute("UPDATE books SET duration_s = ?, file_meta = ? WHERE id = ?", (at, json.dumps(meta), bid))


def set_files(bid: str, order: list[str], off: list[str]) -> None:
    r = books.row(bid)
    chosen = json.loads(r["chosen"] or "{}")
    known = {f["relpath"] for f in all_files(bid)}
    chosen["file_order"] = [p for p in order if p in known]
    chosen["files_off"] = [p for p in off if p in known]
    with books._scan_lock:
        books.set_chosen(bid, chosen)
        with connect() as conn:
            if not chosen["file_order"] and not chosen["files_off"]:
                # back to the files' own order: a scan of just this book puts it right
                conn.execute("UPDATE books SET updated_at = 0 WHERE id = ?", (bid,))
            else:
                apply_files(conn, bid)
    if not chosen["file_order"] and not chosen["files_off"]:
        books.scan(r["store"], only=r["relpath"])


# --- chapters -------------------------------------------------------------------------------------------------

def set_chapters(bid: str, chapters: list[dict] | None) -> None:
    """Your own chapter list (None = back to the file's own)."""
    r = books.row(bid)
    chosen = json.loads(r["chosen"] or "{}")
    if not chapters:
        chosen.pop("chapters", None)
    else:
        total = r["duration_s"] or 0
        clean = sorted(({"title": (c.get("title") or "").strip()[:300] or f"Chapter {i + 1}",
                         "start_s": round(max(0.0, min(float(c.get("start_s") or 0), total or 10**7)), 3)}
                        for i, c in enumerate(chapters)), key=lambda c: c["start_s"])
        if clean and clean[0]["start_s"] > 0:
            clean[0]["start_s"] = 0.0   # the first chapter starts the book
        chosen["chapters"] = clean
    books.set_chosen(bid, chosen)


# --- many at once ---------------------------------------------------------------------------------------------

def edit_many(ids: list[str], changes: dict) -> int:
    """The same edit on several books (e.g. the author's spelling, a series, a genre). Series numbers stay each
    book's own unless given."""
    n = 0
    for bid in ids:
        r = books.row(bid)
        if r is None:
            continue
        ch = dict(changes)
        if "series" in ch and ch["series"] and ch["series"][0].get("seq") is None:
            own = (books.details(r).get("series") or [{}])[0].get("seq")
            ch["series"] = [{**ch["series"][0], "seq": own}] + ch["series"][1:]
        books.edit(bid, ch)
        n += 1
    return n


# --- write Dielify's details into the files ---------------------------------------------------------------------

def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def _ffmeta(d: dict, chapters: list[dict], total: float) -> str:
    esc = lambda s: str(s).replace("\\", "\\\\").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#").replace("\n", "\\\n")  # noqa: E731
    lines = [";FFMETADATA1", f"title={esc(d['title'])}", f"album={esc(d['title'])}"]
    if d.get("authors"):
        lines += [f"artist={esc(', '.join(d['authors']))}", f"album_artist={esc(', '.join(d['authors']))}"]
    if d.get("narrators"):
        lines.append(f"composer={esc(', '.join(d['narrators']))}")
    if d.get("genres"):
        lines.append(f"genre={esc(', '.join(d['genres']))}")
    if d.get("year"):
        lines.append(f"date={esc(d['year'])}")
    lines.append("genre=Audiobook" if not d.get("genres") else "")
    for i, c in enumerate(chapters):
        end = chapters[i + 1]["start_s"] if i + 1 < len(chapters) else total
        if end <= c["start_s"]:
            continue
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(c['start_s'] * 1000)}", f"END={int(end * 1000)}",
                  f"title={esc(c['title'])}"]
    return "\n".join(x for x in lines if x) + "\n"


def _tag(path: Path, d: dict, cover: bytes | None) -> None:
    """Title, authors, narrators, genre, year, description, series and the cover (mutagen; any of the book formats)."""
    import mutagen
    from mutagen.id3 import APIC, COMM, ID3, TALB, TCOM, TCON, TDRC, TIT2, TPE1, TPE2, TXXX
    from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
    ext = path.suffix.lower()
    authors, narr = ", ".join(d.get("authors") or []), ", ".join(d.get("narrators") or [])
    series = (d.get("series") or [{}])[0]
    if ext in AAC:
        f = MP4(path)
        t = f.tags if f.tags is not None else f.add_tags() or f.tags
        t["\xa9alb"] = [d["title"]]
        if authors:
            t["\xa9ART"], t["aART"] = [authors], [authors]
        if narr:
            t["\xa9wrt"] = [narr]
        t["\xa9gen"] = [", ".join(d.get("genres") or []) or "Audiobook"]
        if d.get("year"):
            t["\xa9day"] = [str(d["year"])]
        if d.get("description"):
            t["desc"] = [d["description"][:4000]]
        if series.get("name"):
            t["----:com.apple.iTunes:SERIES"] = [MP4FreeForm(series["name"].encode())]
            if series.get("seq"):
                t["----:com.apple.iTunes:SERIES-PART"] = [MP4FreeForm(str(series["seq"]).encode())]
        if d.get("asin"):
            t["----:com.apple.iTunes:ASIN"] = [MP4FreeForm(d["asin"].encode())]
        if cover:
            t["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        f.save()
    elif ext == ".mp3":
        try:
            t = ID3(path)
        except Exception:  # noqa: BLE001 - no tags yet
            t = ID3()
        t.setall("TALB", [TALB(encoding=3, text=d["title"])])
        if authors:
            t.setall("TPE1", [TPE1(encoding=3, text=authors)])
            t.setall("TPE2", [TPE2(encoding=3, text=authors)])
        if narr:
            t.setall("TCOM", [TCOM(encoding=3, text=narr)])
        t.setall("TCON", [TCON(encoding=3, text=", ".join(d.get("genres") or []) or "Audiobook")])
        if d.get("year"):
            t.setall("TDRC", [TDRC(encoding=3, text=str(d["year"]))])
        if d.get("description"):
            t.setall("COMM", [COMM(encoding=3, lang="eng", desc="", text=d["description"][:4000])])
        if series.get("name"):
            t.setall("TXXX:SERIES", [TXXX(encoding=3, desc="SERIES", text=series["name"])])
            if series.get("seq"):
                t.setall("TXXX:SERIES-PART", [TXXX(encoding=3, desc="SERIES-PART", text=str(series["seq"]))])
        if cover:
            t.setall("APIC", [APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover)])
        t.save(path)
    else:  # ogg / opus / flac
        f = mutagen.File(path)
        if f is None:
            return
        if f.tags is None:
            f.add_tags()
        f["album"] = d["title"]
        if authors:
            f["artist"], f["albumartist"] = authors, authors
        if narr:
            f["composer"] = narr
        f["genre"] = ", ".join(d.get("genres") or []) or "Audiobook"
        if d.get("year"):
            f["date"] = str(d["year"])
        if d.get("description"):
            f["description"] = d["description"][:4000]
        if series.get("name"):
            f["series"] = series["name"]
            if series.get("seq"):
                f["series-part"] = str(series["seq"])
        f.save()


def write_into_files(bid: str) -> dict:
    """Write the book's details (and cover) into its files. A single .m4b / .m4a also gets the chapter list
    (FFmpeg copies the audio as it is). Returns {files, chapters: bool}."""
    from . import watch
    r = books.row(bid)
    d = books.details(r)
    cover_p = books.cover_path(r)
    cover = cover_p.read_bytes() if cover_p and cover_p.suffix.lower() in (".jpg", ".jpeg") else None
    if cover_p and cover is None:
        from .tagging import prepare_cover
        cover = prepare_cover(cover_p.read_bytes())
    root = books.folder(r["store"])
    files = [root / f["relpath"] for f in books.files_of(bid)]
    chapters_done = False
    with books._scan_lock:
        for p in files:
            watch.mine(p)
        if len(files) == 1 and files[0].suffix.lower() in AAC and d.get("chapters") and ffmpeg():
            _rewrite_chapters(files[0], d, r["duration_s"])
            chapters_done = True
        for p in files:
            _tag(p, d, cover)
    books.scan(r["store"], only=r["relpath"])
    return {"files": len(files), "chapters": chapters_done}


def _rewrite_chapters(path: Path, d: dict, total: float) -> None:
    tmp = path.with_name(f".dielify-dl-{path.stem}.tmp{path.suffix}")
    meta = path.with_name(f".dielify-dl-{path.stem}.ffmeta")
    meta.write_text(_ffmeta(d, d["chapters"], total), encoding="utf-8")
    try:
        run = subprocess.run([ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-i", str(meta),
                              "-map", "0:a", "-map_metadata", "1", "-map_chapters", "1", "-c", "copy", str(tmp)],
                             capture_output=True, text=True, timeout=3600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < path.stat().st_size * 0.8:
            raise books.BookError("FFmpeg couldn't write the chapters: " + (run.stderr or "")[-300:])
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)


# --- merge into one .m4b ----------------------------------------------------------------------------------------

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def merge_state(bid: str) -> dict | None:
    with _jobs_lock:
        return dict(_jobs[bid]) if bid in _jobs else None


def can_merge(bid: str) -> str | None:
    """Why a book can't be merged (None = it can)."""
    r = books.row(bid)
    if r is None:
        return "No such book"
    if Path(r["relpath"]).suffix.lower() in books.AUDIO:
        return "This book is already one file"
    if len(books.files_of(bid)) < 2:
        return "This book is already one file"
    if not ffmpeg():
        return "FFmpeg isn't installed"
    st = merge_state(bid)
    if st and st["state"] == "running":
        return "Already merging"
    return None


def start_merge(bid: str) -> None:
    why = can_merge(bid)
    if why:
        raise books.BookError(why)
    with _jobs_lock:
        _jobs[bid] = {"state": "running", "message": "Merging…", "started_at": time.time()}
    threading.Thread(target=_merge, args=(bid,), name="dielify-book-merge", daemon=True).start()


def _merge(bid: str) -> None:
    from . import watch
    try:
        r = books.row(bid)
        d = books.details(r)
        root = books.folder(r["store"])
        folder = root / r["relpath"]
        files = [root / f["relpath"] for f in books.files_of(bid)]
        total = sum(f["duration_s"] for f in books.files_of(bid))
        copy = all(p.suffix.lower() in AAC for p in files)
        name = books.safe_name(d["title"])[:150] or "Book"
        out = folder / f"{name}.m4b"
        tmp = folder / f".dielify-dl-merge-{bid}.m4b"
        lst = folder / f".dielify-dl-merge-{bid}.txt"
        meta = folder / f".dielify-dl-merge-{bid}.ffmeta"
        lst.write_text("".join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in files), encoding="utf-8")
        meta.write_text(_ffmeta(d, d.get("chapters") or [], total), encoding="utf-8")
        cmd = [ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
               "-i", str(meta), "-map", "0:a", "-map_metadata", "1", "-map_chapters", "1"]
        cmd += ["-c:a", "copy"] if copy else ["-c:a", "aac", "-b:a", "128k"]
        cmd += ["-movflags", "+faststart", "-f", "mp4", str(tmp)]
        try:
            run = subprocess.run(cmd, capture_output=True, text=True, timeout=6 * 3600,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if run.returncode != 0 or not tmp.is_file():
                raise books.BookError("FFmpeg couldn't merge the files: " + (run.stderr or "")[-300:])
            import mutagen
            got = float(getattr(mutagen.File(tmp).info, "length", 0) or 0)
            if total and abs(got - total) > max(5.0, total * 0.01):
                raise books.BookError(f"The merged file is {round(got)} s long, the book {round(total)} s: kept the files as they were")
            with books._scan_lock:
                watch.mine(out, *files)
                if out.exists() and out not in files:
                    raise books.BookError(f"{out.name} is already in the book's folder")
                for p in files:
                    p.unlink()
                tmp.replace(out)
                cover_p = books.cover_path(r)
                if cover_p:
                    from .tagging import prepare_cover
                    _tag(out, d, prepare_cover(cover_p.read_bytes()))
                chosen = json.loads(r["chosen"] or "{}")
                chosen.pop("file_order", None)
                # files turned off weren't merged and are still in the folder: they stay off (review 1 Dec 2026:
                # clearing this put them back into the book)
                off = [x for x in chosen.get("files_off") or [] if (root / x).is_file()]
                if off:
                    chosen["files_off"] = off
                else:
                    chosen.pop("files_off", None)
                books.set_chosen(bid, chosen)
                for sub in sorted((x for x in folder.rglob("*") if x.is_dir()), key=lambda x: -len(x.parts)):
                    try:
                        sub.rmdir()   # empty Disc folders
                    except OSError:
                        pass
            books.scan(r["store"], only=r["relpath"])
        finally:
            for p in (tmp, lst, meta):
                p.unlink(missing_ok=True)
        with _jobs_lock:
            _jobs[bid] = {"state": "done", "message": f"Merged into {out.name}", "started_at": time.time()}
        log.info("Books: merged %s into %s", bid, out)
    except Exception as e:  # noqa: BLE001 - shown on the book page
        log.exception("Books: merging %s failed", bid)
        with _jobs_lock:
            _jobs[bid] = {"state": "failed", "message": str(e), "started_at": time.time()}
