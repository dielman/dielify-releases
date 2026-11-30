"""Audiobooks in Subsonic apps (1.2 step 3, Josh 30 Nov 2026: "books as their own library").

A second music folder, "Audiobooks" (id 2): authors as artists ("ba-<hex of the name>"), books as albums ("bk-<id>"),
each book's files as songs ("bf-<book id>-<file index>", type "audiobook"). Your place travels through Subsonic's
bookmarks (createBookmark / getBookmarks / deleteBookmark: what Symfonium and others use to resume audiobooks), so it
is the same place the Dielify apps use. Books are never music: no plays from scrobbles, never in music lists, search
or random songs. Kids see only the books on their shelf that their parent's rules allow; quiet hours apply.

Each wrapped call answers for books when it is about books (a book id, or musicFolderId=2) and otherwise leaves the
call to the music handler unchanged.
"""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.responses import FileResponse

from . import books
from .subsonic_api import (CONTENT_TYPES, HANDLERS, NOT_AUTHORIZED, NOT_FOUND, ApiError, Ctx, _clean, _iso)

FOLDER_ID = 2
FOLDER_NAME = "Audiobooks"


# --- what this person may see ----------------------------------------------------------------------------

def _visible(ctx: Ctx) -> list[dict]:
    rows = books.shelf(ctx.lib.profile)
    if ctx.lib.role != "child":
        return rows
    from . import kids
    from .book_api import _allowed
    f = kids.KidFilter(ctx.lib.profile)
    return [r for r in rows if _allowed(f, books.details(r))]


def _book(ctx: Ctx, bid: str) -> dict:
    r = next((r for r in _visible(ctx) if r["id"] == bid), None)
    if r is None:
        raise ApiError(NOT_FOUND, "Book not found")
    return r


def _author_id(name: str) -> str:
    return "ba-" + name.encode("utf-8").hex()


def _author_name(aid: str) -> str:
    try:
        return bytes.fromhex(aid[3:]).decode("utf-8")
    except ValueError as e:
        raise ApiError(NOT_FOUND, "Author not found") from e


def _first_author(r: dict) -> str:
    return (books.details(r)["authors"] or [books.UNKNOWN])[0]


def _file_id(bid: str, idx: int) -> str:
    return f"bf-{bid}-{idx}"


def _parse_file(text: str) -> tuple[str, int]:
    body = text[3:]
    bid, _, idx = body.rpartition("-")
    if not bid or not idx.isdigit():
        raise ApiError(NOT_FOUND, f"Not found: {text}")
    return bid, int(idx)


# --- shapes --------------------------------------------------------------------------------------------

def _album(r: dict) -> dict:
    d = books.details(r)
    author = _first_author(r)
    files = books.files_of(r["id"])
    return _clean({
        "id": f"bk-{r['id']}", "name": d["title"], "artist": ", ".join(d["authors"]) or books.UNKNOWN,
        "artistId": _author_id(author), "coverArt": f"bk-{r['id']}" if books.cover_path(r) else None,
        "songCount": len(files), "duration": int(r["duration_s"]), "year": int(str(d["year"])[:4]) if str(d.get("year") or "")[:4].isdigit() else None,
        "genre": "Audiobook", "created": _iso(r.get("shelved_at") or r["added_at"]), "played": _iso(r.get("listened_at")),
        "parent": _author_id(author), "isDir": True, "title": d["title"], "album": d["title"],
    })


def _part_title(d: dict, files: list[dict], f: dict) -> str:
    if len(files) == 1:
        return d["title"]
    chapters = d["chapters"]
    if len(chapters) == len(files):  # one file per chapter
        return chapters[f["idx"]].get("title") or f"Part {f['idx'] + 1}"
    return f"{d['title']} (part {f['idx'] + 1} of {len(files)})"


def _song(r: dict, f: dict, files: list[dict], position_ms: int | None = None) -> dict:
    d = books.details(r)
    p = books.folder(r["store"]) / f["relpath"]
    suffix = Path(f["relpath"]).suffix.lower()
    return _clean({
        "id": _file_id(r["id"], f["idx"]), "parent": f"bk-{r['id']}", "isDir": False,
        "title": _part_title(d, files, f), "album": d["title"], "artist": ", ".join(d["authors"]) or books.UNKNOWN,
        "track": f["idx"] + 1, "coverArt": f"bk-{r['id']}" if books.cover_path(r) else None,
        "size": p.stat().st_size if p.exists() else None,
        "contentType": books.CONTENT_TYPES.get(suffix, CONTENT_TYPES.get(suffix, "application/octet-stream")),
        "suffix": suffix.lstrip("."), "duration": int(f["duration_s"]), "path": f["relpath"],
        "albumId": f"bk-{r['id']}", "artistId": _author_id(_first_author(r)), "genre": "Audiobook",
        "type": "audiobook", "mediaType": "song", "isVideo": False, "bookmarkPosition": position_ms,
    })


def _where(r: dict, files: list[dict]) -> tuple[dict, int] | None:
    """Your place as (the file it's in, milliseconds into that file), or None if not started / finished."""
    pos = r.get("position_s") or 0
    if r.get("finished") or pos <= 0 or not files:
        return None
    f = next((f for f in reversed(files) if f["start_s"] <= pos), files[0])
    return f, int((pos - f["start_s"]) * 1000)


def _songs(r: dict) -> list[dict]:
    files = books.files_of(r["id"])
    here = _where(r, files)
    return [_song(r, f, files, here[1] if here and here[0]["idx"] == f["idx"] else None) for f in files]


def _authors(rows: list[dict]) -> list[dict]:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(_first_author(r), []).append(r)
    groups: dict[str, list] = {}
    for name in sorted(by, key=str.casefold):
        first = name[:1].upper()
        groups.setdefault(first if first.isalpha() else "#", []).append(
            {"id": _author_id(name), "name": name, "albumCount": len(by[name]),
             "coverArt": next((f"bk-{r['id']}" for r in by[name] if books.cover_path(r)), None)})
    return [{"name": k, "artist": [_clean(a) for a in v]} for k, v in sorted(groups.items())]


# --- the calls ---------------------------------------------------------------------------------------------

def _is_books_folder(ctx: Ctx) -> bool:
    return ctx.p.get("musicFolderId") == str(FOLDER_ID)


def _id(ctx: Ctx) -> str:
    return ctx.p.get("id") or ""


def _not_found(ctx: Ctx):
    raise ApiError(NOT_FOUND, "Not found")


def _wrap(name: str, books_answer, when) -> None:
    music = HANDLERS.get(name, _not_found)

    def handler(ctx: Ctx):
        return books_answer(ctx, music) if when(ctx) else music(ctx)
    HANDLERS[name] = handler


def _folders(ctx: Ctx, music):
    out = music(ctx)
    if _visible(ctx):
        out["musicFolders"]["musicFolder"] = out["musicFolders"]["musicFolder"] + [{"id": FOLDER_ID, "name": FOLDER_NAME}]
    return out


def _indexes(ctx: Ctx, music):
    idx = _authors(_visible(ctx))
    if ctx.p.get("_method") == "getArtists":
        return {"artists": {"ignoredArticles": "", "index": idx}}
    return {"indexes": {"lastModified": int(time.time() * 1000), "ignoredArticles": "", "index": idx}}


def _artist(ctx: Ctx, music):
    name = _author_name(_id(ctx))
    mine = [r for r in _visible(ctx) if _first_author(r) == name]
    if not mine:
        raise ApiError(NOT_FOUND, "Author not found")
    return {"artist": _clean({"id": _id(ctx), "name": name, "albumCount": len(mine), "album": [_album(r) for r in mine]})}


def _directory(ctx: Ctx, music):
    i = _id(ctx)
    if i.startswith("ba-"):
        name = _author_name(i)
        mine = [r for r in _visible(ctx) if _first_author(r) == name]
        return {"directory": {"id": i, "name": name, "child": [_album(r) for r in mine]}}
    r = _book(ctx, i[3:])
    return {"directory": {"id": i, "parent": _author_id(_first_author(r)), "name": books.details(r)["title"], "child": _songs(r)}}


def _album_call(ctx: Ctx, music):
    r = _book(ctx, _id(ctx)[3:])
    return {"album": {**_album(r), "song": _songs(r)}}


def _album_list(ctx: Ctx, music):
    rows = _visible(ctx)
    kind = ctx.p.need("type")
    if kind == "newest":
        rows.sort(key=lambda r: -(r.get("shelved_at") or r["added_at"]))
    elif kind in ("recent", "frequent"):
        rows = sorted((r for r in rows if r.get("listened_at")), key=lambda r: -r["listened_at"])
    elif kind == "random":
        import random
        random.shuffle(rows)
    elif kind == "alphabeticalByArtist":
        rows.sort(key=lambda r: (_first_author(r).casefold(), books.details(r)["title"].casefold()))
    else:
        rows.sort(key=lambda r: books.details(r)["title"].casefold())
    size, offset = ctx.p.int("size", 10, 1, 500), ctx.p.int("offset", 0)
    key = "albumList2" if ctx.p.get("_method") == "getAlbumList2" else "albumList"
    return {key: {"album": [_album(r) for r in rows[offset:offset + size]]}}


def _song_call(ctx: Ctx, music):
    bid, idx = _parse_file(_id(ctx))
    r = _book(ctx, bid)
    files = books.files_of(bid)
    f = next((f for f in files if f["idx"] == idx), None)
    if f is None:
        raise ApiError(NOT_FOUND, "Not found")
    return {"song": _song(r, f, files)}


def _stream(ctx: Ctx, music):
    if ctx.lib.role == "child":
        from . import kids
        msg = kids.quiet_message(kids.load(ctx.lib.profile))
        if msg:
            raise ApiError(NOT_AUTHORIZED, msg)
    bid, idx = _parse_file(_id(ctx))
    _book(ctx, bid)
    path = books.file_path(bid, idx)
    if path is None:
        raise ApiError(NOT_FOUND, "The file is missing; rescan the audiobooks folder")
    media_type = books.CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
    if ctx.p.get("_method") == "download":
        return FileResponse(path, media_type=media_type, filename=path.name)
    return FileResponse(path, media_type=media_type)


def _cover(ctx: Ctx, music):
    i = _id(ctx)
    if i.startswith("ba-"):
        from . import bookauthors
        p = bookauthors.photo_path(_author_name(i))
        if p is None:
            name = _author_name(i)
            r = next((r for r in _visible(ctx) if _first_author(r) == name and books.cover_path(r)), None)
            p = books.cover_path(r) if r else None
    else:
        bid = _parse_file(i)[0] if i.startswith("bf-") else i[3:]
        p = books.cover_path(_book(ctx, bid))
    if p is None:
        raise ApiError(NOT_FOUND, "No cover art")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


def _bookmarks(ctx: Ctx, music):
    out = []
    for r in _visible(ctx):
        files = books.files_of(r["id"])
        here = _where(r, files)
        if here is None:
            continue
        f, ms = here
        out.append({"position": ms, "username": ctx.user.name if ctx.user else ctx.lib.profile, "comment": "",
                    "created": _iso(r.get("listened_at")), "changed": _iso(r.get("listened_at")),
                    "entry": _song(r, f, files, ms)})
    return {"bookmarks": {"bookmark": out}}


def _create_bookmark(ctx: Ctx, music):
    bid, idx = _parse_file(_id(ctx))
    _book(ctx, bid)
    f = next((f for f in books.files_of(bid) if f["idx"] == idx), None)
    if f is None:
        raise ApiError(NOT_FOUND, "Not found")
    books.save_progress(ctx.lib.profile, bid, f["start_s"] + ctx.p.int("position", 0, 0, 10**9) / 1000)
    return {}


def _delete_bookmark(ctx: Ctx, music):
    i = _id(ctx)
    bid = _parse_file(i)[0] if i.startswith("bf-") else i[3:]
    _book(ctx, bid)
    books.forget_progress(ctx.lib.profile, bid)
    return {}


def _scrobble(ctx: Ctx, music):
    # books are never music: drop their ids, let the music handler record the rest
    keep = [(k, v) for k, v in ctx.p.pairs if not (k == "id" and v.startswith("bf-"))]
    if not any(k == "id" for k, _ in keep):
        return {}
    from .subsonic_api import Params
    return music(Ctx(Params(keep), ctx.user, ctx.lib))


_installed = False


def install() -> None:
    """Once per process (called when the Subsonic routes are set up)."""
    global _installed
    if _installed:
        return
    _installed = True
    by_id = lambda *prefixes: (lambda ctx: _id(ctx).startswith(prefixes))  # noqa: E731
    _wrap("getMusicFolders", _folders, lambda ctx: True)
    for n in ("getIndexes", "getArtists"):
        _wrap(n, _indexes, _is_books_folder)
    _wrap("getArtist", _artist, by_id("ba-"))
    _wrap("getMusicDirectory", _directory, by_id("ba-", "bk-"))
    _wrap("getAlbum", _album_call, by_id("bk-"))
    for n in ("getAlbumList2", "getAlbumList"):
        _wrap(n, _album_list, _is_books_folder)
    _wrap("getSong", _song_call, by_id("bf-"))
    for n in ("stream", "download"):
        _wrap(n, _stream, by_id("bf-"))
    _wrap("getCoverArt", _cover, by_id("bk-", "bf-", "ba-"))
    _wrap("getBookmarks", _bookmarks, lambda ctx: True)
    _wrap("createBookmark", _create_bookmark, by_id("bf-"))
    _wrap("deleteBookmark", _delete_bookmark, by_id("bf-", "bk-"))
    _wrap("scrobble", _scrobble, lambda ctx: any(v.startswith("bf-") for v in ctx.p.all("id")))
