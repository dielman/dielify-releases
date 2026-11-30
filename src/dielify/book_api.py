"""/api/books/*: audiobooks (1.2 step 1, Josh 30 Nov 2026). See books.py and bookmatch.py.

Who sees what: everyone has a shelf (book_shelf). Parents see and manage every book in their household (store);
kids see only the books on their shelf that their parent's rules allow (explicit, blocked authors, word check),
and may manage the books they imported themselves. Imports: a parent's ends with "Who is this for?" (PUT .../shelf);
a kid's goes on their own shelf only.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import bookmatch, books
from .custom_api import Session, _quiet, media_session, session
from .library import people

router = APIRouter(prefix="/api/books", tags=["books"])


class SeriesRef(BaseModel):
    name: str
    seq: str | None = Field(None, description="Its number in the series (may be 2.5); none = unnumbered")


class Chapter(BaseModel):
    title: str
    start_s: float


class BookSummary(BaseModel):
    id: str
    title: str
    subtitle: str | None = None
    authors: list[str] = []
    narrators: list[str] = []
    series: list[SeriesRef] = []
    cover_url: str | None = None
    duration_s: float
    position_s: float = Field(0, description="Your place (seconds into the whole book)")
    finished: bool = False
    listened_at: float | None = None
    added_at: float
    explicit: bool | None = None
    match_state: str = Field(description="none | auto | picked | needs | nomatch | kept")


class SeriesSummary(BaseModel):
    name: str
    books: int
    cover_url: str | None = None
    authors: list[str] = []
    next_book: str | None = Field(None, description="The first book you haven't finished")


class BookShelf(BaseModel):
    continue_listening: list[BookSummary]
    recently_added: list[BookSummary]
    books: list[BookSummary]
    series: list[SeriesSummary]
    needs_match: int = Field(description="Books waiting for someone to pick the right match (you can fix)")


class BookFile(BaseModel):
    idx: int
    start_s: float
    duration_s: float
    stream_url: str


class Person(BaseModel):
    name: str
    role: str
    has_it: bool = False


class Candidate(BaseModel):
    key: str
    source: str
    title: str | None = None
    subtitle: str | None = None
    authors: list[str] = []
    narrators: list[str] = []
    series: list[SeriesRef] = []
    genres: list[str] = []
    publisher: str | None = None
    year: str | None = None
    description: str | None = None
    isbn: str | None = None
    asin: str | None = None
    language: str | None = None
    abridged: bool | None = None
    explicit: bool | None = None
    duration_s: float | None = None
    cover_url: str | None = None
    score: float = 0
    reasons: list[str] = []
    fields: list[str] = Field([], description="What taking it changes, unless you choose otherwise")


class BookPage(BaseModel):
    book: BookSummary
    description: str | None = None
    genres: list[str] = []
    publisher: str | None = None
    year: str | None = None
    language: str | None = None
    isbn: str | None = None
    asin: str | None = None
    abridged: bool | None = None
    chapters: list[Chapter]
    files: list[BookFile]
    matched_from: str | None = None
    can_edit: bool
    shared_with: list[Person] = Field([], description="Who it's for (only for people who can change it)")
    file_details: dict = Field({}, description="What the files themselves say (for 'Use my file's details')")
    note: str | None = None


class SeriesPage(BaseModel):
    name: str
    books: list[BookSummary] = Field(description="In series order (unnumbered last)")
    start_book: str | None = Field(None, description="Play series starts here: the first book you haven't finished")


class ProgressIn(BaseModel):
    position_s: float = Field(0, ge=0, le=500_000)
    finished: bool | None = Field(None, description="Mark finished / not finished (otherwise worked out)")


class BookProgressOut(BaseModel):
    position_s: float
    finished: bool


class EditIn(BaseModel):
    title: str | None = Field(None, max_length=500)
    subtitle: str | None = Field(None, max_length=500)
    authors: list[str] | None = Field(None, max_length=20)
    narrators: list[str] | None = Field(None, max_length=20)
    series: list[SeriesRef] | None = Field(None, max_length=5)
    genres: list[str] | None = Field(None, max_length=20)
    publisher: str | None = Field(None, max_length=300)
    year: str | None = Field(None, max_length=10)
    description: str | None = Field(None, max_length=10_000)
    language: str | None = Field(None, max_length=50)
    isbn: str | None = Field(None, max_length=20)
    asin: str | None = Field(None, max_length=20)
    explicit: bool | None = None
    abridged: bool | None = None


class SearchIn(BaseModel):
    title: str | None = Field(None, max_length=300)
    author: str | None = Field(None, max_length=200)
    ident: str | None = Field(None, max_length=500, description="An ASIN, ISBN or Audible link")


class Candidates(BaseModel):
    candidates: list[Candidate]
    duration_s: float = Field(description="Your files' length, to compare")


class MatchIn(BaseModel):
    key: str = Field(max_length=200)
    fields: list[str] | None = Field(None, description="What to take (default: the result's `fields`)")


class ShelfIn(BaseModel):
    people: list[str] = Field(max_length=50, description="Who it's for (names); empty = nobody's shelf")


class ImportStart(BaseModel):
    id: str


class ImportDone(BaseModel):
    books: list[BookPage]


# --- helpers ---------------------------------------------------------------------------------------------

def _filter(s: Session):
    if not s.kid:
        return None
    from . import kids
    return kids.KidFilter(s.lib.profile)


def _allowed(f, d: dict) -> bool:
    """A kid's rules for a book: blocked authors, the word check, and explicit (the match's mark or a parent's edit;
    a book with no mark counts as not explicit, as podcasts do)."""
    if f is None:
        return True
    if f.c.explicit == "block" and d.get("explicit"):
        return False
    return f.why_not(None, d.get("title") or "", d.get("authors") or []) is None


def _cover_url(r: dict) -> str | None:
    if books.cover_path(r) is None:
        return None
    return f"/api/books/{r['id']}/cover?v={int(r.get('updated_at') or 0)}{len(r.get('chosen') or '')}"


def _summary(r: dict, prog: dict | None = None) -> BookSummary:
    d = books.details(r)
    p = prog or {}
    return BookSummary(
        id=r["id"], title=d["title"], subtitle=d.get("subtitle"), authors=d["authors"], narrators=d["narrators"],
        series=[SeriesRef(name=x["name"], seq=x.get("seq")) for x in d["series"] if x.get("name")],
        cover_url=_cover_url(r), duration_s=r["duration_s"],
        position_s=p.get("position_s") or r.get("position_s") or 0,
        finished=bool(p.get("finished") if p else r.get("finished")),
        listened_at=p.get("updated_at") or r.get("listened_at"), added_at=r.get("shelved_at") or r["added_at"],
        explicit=d.get("explicit"), match_state=r["match_state"])


def _can_edit(s: Session, r: dict) -> bool:
    if r["store"].casefold() != s.lib.store.casefold():
        return False
    return not s.kid or (r.get("imported_by") or "").casefold() == s.lib.profile.casefold()


def _book(s: Session, bid: str) -> dict:
    """The book, if this person may see it."""
    r = books.row(bid)
    if r is None or r["store"].casefold() != s.lib.store.casefold():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    if s.kid and not (books.on_shelf(s.lib.profile, bid) and _allowed(_filter(s), books.details(r))):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return r


def _household(s: Session) -> list[dict]:
    return [p for p in people() if p["store"].casefold() == s.lib.store.casefold()]


def _page(s: Session, r: dict, note: str | None = None) -> BookPage:
    d = books.details(r)
    prog = books.progress(s.lib.profile, [r["id"]]).get(r["id"])
    can = _can_edit(s, r)
    shared = []
    if can and not s.kid:
        have = {x.casefold() for x in books.shelf_of(r["id"])}
        shared = [Person(name=p["profile"], role=p["role"], has_it=p["profile"].casefold() in have) for p in _household(s)]
    chosen = json.loads(r.get("chosen") or "{}")
    return BookPage(
        book=_summary(r, prog or {}), description=d.get("description"), genres=d.get("genres") or [],
        publisher=d.get("publisher"), year=d.get("year"), language=d.get("language"), isbn=d.get("isbn"),
        asin=d.get("asin"), abridged=d.get("abridged"),
        chapters=[Chapter(title=c.get("title") or "", start_s=c.get("start_s") or 0) for c in d["chapters"]],
        files=[BookFile(idx=f["idx"], start_s=f["start_s"], duration_s=f["duration_s"],
                        stream_url=f"/api/books/{r['id']}/files/{f['idx']}/stream") for f in books.files_of(r["id"])],
        matched_from=(chosen.get("matched") or {}).get("source"), can_edit=can, shared_with=shared,
        file_details={k: v for k, v in json.loads(r.get("file_meta") or "{}").items() if k != "chapters"}, note=note)


def _visible_shelf(s: Session) -> list[dict]:
    f = _filter(s)
    return [r for r in books.shelf(s.lib.profile) if _allowed(f, books.details(r))]


# --- the shelf ---------------------------------------------------------------------------------------------

@router.get("", response_model=BookShelf)
def shelf(q: str | None = Query(None, max_length=200), s: Session = Depends(session)) -> BookShelf:
    """Your books: Continue listening, Recently added, every book (by author, series, title) and your series."""
    rows = _visible_shelf(s)
    sums = [_summary(r) for r in rows]
    if q:
        words = q.casefold().split()
        sums = [b for b in sums if all(w in " ".join([b.title, b.subtitle or "", *b.authors, *b.narrators,
                                                       *(x.name for x in b.series)]).casefold() for w in words)]
    cont = sorted((b for b in sums if b.position_s > 0 and not b.finished), key=lambda b: -(b.listened_at or 0))
    recent = sorted(sums, key=lambda b: -b.added_at)[:20]
    ordered = sorted(sums, key=lambda b: ((b.authors or ["~"])[0].casefold(),
                                          (b.series[0].name.casefold() if b.series else b.title.casefold()),
                                          books.seq_value(b.series[0].seq) if b.series else 0, b.title.casefold()))
    series: dict[str, list[BookSummary]] = {}
    for b in sums:
        for x in b.series:
            series.setdefault(x.name, []).append(b)
    ser = []
    for name, bs in sorted(series.items(), key=lambda kv: kv[0].casefold()):
        bs = sorted(bs, key=lambda b: books.seq_value(next((x.seq for x in b.series if x.name == name), None)))
        nxt = next((b.id for b in bs if not b.finished), None)
        ser.append(SeriesSummary(name=name, books=len(bs), cover_url=bs[0].cover_url, authors=bs[0].authors, next_book=nxt))
    needs = sum(1 for r in rows if r["match_state"] == "needs" and _can_edit(s, r))
    return BookShelf(continue_listening=cont, recently_added=recent, books=ordered, series=ser, needs_match=needs)


@router.get("/series", response_model=SeriesPage)
def series_page(name: str = Query(min_length=1, max_length=300), s: Session = Depends(session)) -> SeriesPage:
    """A series' books in order (2.5 between 2 and 3; unnumbered last), and where Play series starts."""
    want = books.series_key(name)
    out = []
    for r in _visible_shelf(s):
        d = books.details(r)
        seq = next((x.get("seq") for x in d["series"] if books.series_key(x.get("name") or "") == want), "absent")
        if seq != "absent":
            out.append((books.seq_value(seq), d["title"].casefold(), _summary(r)))
    if not out:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Series not found")
    out.sort(key=lambda x: (x[0], x[1]))
    bs = [x[2] for x in out]
    start = next((b.id for b in bs if not b.finished), bs[0].id)
    real = next((x.name for b in bs for x in b.series if books.series_key(x.name) == want), name)
    return SeriesPage(name=real, books=bs, start_book=start)


@router.get("/people", response_model=list[Person])
def household(s: Session = Depends(session)) -> list[Person]:
    """Everyone a parent can share a book with ("Who is this for?")."""
    if s.kid:
        return [Person(name=s.lib.profile, role="child", has_it=True)]
    return [Person(name=p["profile"], role=p["role"]) for p in _household(s)]


@router.post("/scan")
def scan(request: Request, s: Session = Depends(session)) -> dict:
    """Look for new / changed / removed books in your household's audiobooks folder (parents)."""
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ask a parent")
    r = books.scan(s.lib.store)
    w = getattr(request.app.state, "books", None)
    if w is not None:
        w.kick()
    return {k: v for k, v in r.items() if k != "new"}


# --- import ---------------------------------------------------------------------------------------------

@router.post("/imports", response_model=ImportStart)
def start_import(s: Session = Depends(session)) -> ImportStart:
    """Start an import (everyone; a kid's goes on their own shelf only). Then send each file, then finish."""
    return ImportStart(id=books.start_import(s.lib.profile))


@router.put("/imports/{import_id}/files", status_code=201)
async def import_file(import_id: str, request: Request, path: str = Query(min_length=1, max_length=500),
                      s: Session = Depends(session)) -> dict:
    """One file, as the raw request body (written to disk as it arrives). path = its name, or its path inside a
    dropped folder."""
    import anyio
    try:
        dest, room = books.import_target(s.lib.profile, import_id, path)
    except books.BookError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    total, buf = 0, bytearray()
    f = await anyio.to_thread.run_sync(open, dest, "wb")
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > room:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "That's more than Dielify takes in one import (8 GB)")
            buf += chunk
            if len(buf) >= 4 * 1024 * 1024:
                data, buf = bytes(buf), bytearray()
                await anyio.to_thread.run_sync(f.write, data)
        if buf:
            await anyio.to_thread.run_sync(f.write, bytes(buf))
    except BaseException:
        f.close()
        dest.unlink(missing_ok=True)
        raise
    f.close()
    return books.import_received(import_id, dest.name if "/" not in path else path, total)


@router.post("/imports/{import_id}/finish", response_model=ImportDone)
def finish_import(import_id: str, request: Request, s: Session = Depends(session)) -> ImportDone:
    """Put the files in the audiobooks folder as books and look up their details. A clear match is taken; otherwise
    the book's candidates are on its page (pick one). A parent then says who each book is for."""
    try:
        ids = books.finish_import(s.lib.profile, import_id)
    except books.BookError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    pages = []
    for bid in ids:
        note = None
        try:
            found = bookmatch.find(bid)
            win = bookmatch.clear_winner(found)
            if win:
                note = bookmatch.apply(bid, win["key"], None, state="auto").get("note")
            else:
                with books.connect() as conn:
                    conn.execute("UPDATE books SET match_state = ? WHERE id = ?", ("needs" if found else "nomatch", bid))
        except Exception:  # noqa: BLE001 - offline: the book is there, matched later
            pass
        pages.append(_page(s, books.row(bid), note))
    return ImportDone(books=pages)


# --- one book ---------------------------------------------------------------------------------------------

@router.get("/{book_id}", response_model=BookPage)
def book_page(book_id: str, s: Session = Depends(session)) -> BookPage:
    return _page(s, _book(s, book_id))


@router.put("/{book_id}", response_model=BookPage)
def edit_book(book_id: str, body: EditIn, s: Session = Depends(session)) -> BookPage:
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    changes = body.model_dump(exclude_none=True)
    if "series" in changes:
        changes["series"] = [{"name": x["name"], "seq": books._seq(x.get("seq"))} for x in changes["series"]]
    books.edit(book_id, changes)
    return _page(s, books.row(book_id))


@router.delete("/{book_id}", status_code=204)
def delete_book(book_id: str, s: Session = Depends(session)) -> Response:
    """Delete the book's files from the PC (parents; a kid only the books they imported)."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can delete this book")
    try:
        books.remove_book(book_id)
    except books.BookError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return Response(status_code=204)


@router.put("/{book_id}/shelf", response_model=BookPage)
def set_shelf(book_id: str, body: ShelfIn, s: Session = Depends(session)) -> BookPage:
    """Who is this for? (parents: anyone in the household)."""
    r = _book(s, book_id)
    if s.kid or not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can share books")
    names = {p["profile"].casefold(): p["profile"] for p in _household(s)}
    unknown = [n for n in body.people if n.casefold() not in names]
    if unknown:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Not in your household: {', '.join(unknown)}")
    books.set_shelf(book_id, [names[n.casefold()] for n in body.people], by=s.lib.profile)
    return _page(s, books.row(book_id))


@router.get("/{book_id}/cover", responses={200: {"content": {"image/*": {}}}})
def cover(book_id: str, s: Session = Depends(media_session)) -> Response:
    p = books.cover_path(_book(s, book_id))
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover")
    return FileResponse(p, headers={"Cache-Control": "max-age=86400"})


@router.get("/{book_id}/files/{idx}/stream", responses={200: {"content": {"audio/*": {}}}})
def stream(book_id: str, idx: int, s: Session = Depends(media_session)) -> Response:
    _book(s, book_id)
    if s.kid:
        _quiet(s)
    p = books.file_path(book_id, idx)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That file is missing: rescan the audiobooks folder")
    return FileResponse(p, media_type=books.CONTENT_TYPES.get(p.suffix.lower(), "application/octet-stream"))


@router.put("/{book_id}/progress", response_model=BookProgressOut)
def set_progress(book_id: str, body: ProgressIn, s: Session = Depends(session)) -> BookProgressOut:
    """Your place in the book (players send it every few seconds and on pause), or mark it finished / not finished.
    The same place on every device."""
    _book(s, book_id)
    return BookProgressOut(**books.save_progress(s.lib.profile, book_id, body.position_s, body.finished))


@router.delete("/{book_id}/progress", status_code=204)
def drop_progress(book_id: str, s: Session = Depends(session)) -> Response:
    """Remove from Continue listening."""
    _book(s, book_id)
    books.forget_progress(s.lib.profile, book_id)
    return Response(status_code=204)


# --- matching -------------------------------------------------------------------------------------------

def _cands(r: dict, found: list[dict]) -> Candidates:
    return Candidates(candidates=[Candidate(**{k: v for k, v in c.items() if k in Candidate.model_fields}) for c in found],
                      duration_s=r["duration_s"])


@router.get("/{book_id}/match", response_model=Candidates)
def match_list(book_id: str, s: Session = Depends(session)) -> Candidates:
    """The results found last time (the match screen opens with these)."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    found = bookmatch.candidates(book_id)
    if not found:
        try:
            found = bookmatch.find(book_id)
        except bookmatch.MatchError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return _cands(r, found)


@router.post("/{book_id}/match/search", response_model=Candidates)
def match_search(book_id: str, body: SearchIn, s: Session = Depends(session)) -> Candidates:
    """Search again: another title / author, or an ASIN, ISBN or Audible link."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    try:
        found = bookmatch.find(book_id, body.title, body.author, body.ident)
    except bookmatch.MatchError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    except Exception as e:  # noqa: BLE001 - providers unreachable
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the book details services. Try again soon.") from e
    return _cands(r, found)


@router.post("/{book_id}/match", response_model=BookPage)
def take_match(book_id: str, body: MatchIn, s: Session = Depends(session)) -> BookPage:
    """Take one result: only the fields given. Your audio files never change."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    try:
        note = bookmatch.apply(book_id, body.key, body.fields).get("note")
    except bookmatch.MatchError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    bookmatch.notice_needs(r["store"])
    return _page(s, books.row(book_id), note)


@router.delete("/{book_id}/match", response_model=BookPage)
def undo_match(book_id: str, s: Session = Depends(session)) -> BookPage:
    """Use my file's details again."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    bookmatch.unmatch(book_id)
    bookmatch.notice_needs(r["store"])
    return _page(s, books.row(book_id))

