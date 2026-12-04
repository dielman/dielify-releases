"""/api/books/*: audiobooks (1.2 step 1, Josh 30 Nov 2026). See books.py and bookmatch.py.

Who sees what: everyone has a shelf (book_shelf). Parents see and manage every book in their household (store);
kids see only the books on their shelf that their parent's rules allow (explicit, blocked authors, word check),
and may manage the books they imported themselves. Imports: a parent's ends with "Who is this for?" (PUT .../shelf);
a kid's goes on their own shelf only.
"""

from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import bookdupes, bookseries, bookauthors, booklog, bookmatch, books
from .custom_api import Session, _quiet, media_session, session
from .library import people

import logging
log = logging.getLogger(__name__)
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
    genres: list[str] = []
    year: str | None = None
    finished_at: float | None = None


class SeriesSummary(BaseModel):
    name: str
    books: int
    cover_url: str | None = None
    authors: list[str] = []
    next_book: str | None = Field(None, description="The book you're up to: part way through, else the one after the last you finished")


class ContinueSeries(BaseModel):
    series: SeriesSummary
    book: BookSummary = Field(description="The next book: the first one you haven't finished")


class CollectionSummary(BaseModel):
    id: str
    name: str
    description: str = ""
    books: int
    book_ids: list[str] = Field([], description="In the collection's order (only books you can see)")
    cover_url: str | None = None


class BookShelf(BaseModel):
    continue_listening: list[BookSummary]
    continue_series: list[ContinueSeries] = Field([], description="Series you've finished a book of, with the next one "
                                                  "(not ones whose next book is already in Continue listening)")
    recently_added: list[BookSummary]
    finished: list[BookSummary] = Field([], description="Your Finished shelf, last finished first")
    books: list[BookSummary]
    series: list[SeriesSummary]
    collections: list[CollectionSummary] = []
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
    checks: dict[str, str] = Field({}, description="title / author / length / narrators / series: ok, near, off or ? "
                                                    "(not known)")
    fields: list[str] = Field([], description="What taking it changes, unless you choose otherwise")
    book_only: bool = Field(False, description="The same book in another recording (no shop sells yours): taking it "
                                               "takes the book's details only; your narrators, length and chapters stay")


def _matched_from(chosen: dict) -> str | None:
    m = chosen.get("matched") or {}
    if not m.get("source"):
        return None
    return f"{m['source']} (the book's details; your recording isn't sold there)" if m.get("book_only") else m["source"]


class Bookmark(BaseModel):
    id: int
    position_s: float
    note: str = ""
    created_at: float


class BookmarkIn(BaseModel):
    position_s: float = Field(ge=0, le=500_000)
    note: str = Field("", max_length=2000)


class BookmarkChange(BaseModel):
    position_s: float | None = Field(None, ge=0, le=500_000)
    note: str | None = Field(None, max_length=2000)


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
    bookmarks: list[Bookmark] = Field([], description="Yours, in book order")
    collections: list[str] = Field([], description="Ids of your collections it's in")
    on_my_shelf: bool = Field(True, description="In your books (a parent may open a household book that isn't)")
    others: list[str] = Field([], description="Who else in the household has it (parents only)")


class MissingBook(BaseModel):
    """A book of the series that isn't in your books (Audible's catalogue)."""
    asin: str
    title: str
    subtitle: str | None = None
    seq: str | None = None
    authors: list[str] = []
    released: str | None = None
    cover_url: str | None = Field(None, description="Audible's cover (https)")
    link: str | None = Field(None, description="The book on Audible")


class SeriesPage(BaseModel):
    name: str
    books: list[BookSummary] = Field(description="In series order (unnumbered last)")
    start_book: str | None = Field(None, description="Play series starts here: the book you're up to (part way through, else the one after the last you finished)")
    missing: list[MissingBook] = Field([], description="The series' books you don't have (Audible; empty if unknown)")
    merged: list[str] = Field([], description="Other series put into this one by hand (Merge); Unmerge splits them")
    can_merge: bool = False


class SeriesMergeIn(BaseModel):
    names: list[str] = Field(min_length=1, max_length=50, description="Series to put into `into`")
    into: str = Field(min_length=1, max_length=300, description="The series they all belong to (its name is kept)")


class ProgressIn(BaseModel):
    position_s: float = Field(0, ge=0, le=500_000)
    finished: bool | None = Field(None, description="Mark finished / not finished (otherwise worked out)")
    listened_s: float = Field(0, ge=0, le=600, description="Seconds really listened since the last save (listening stats)")
    device: str = Field("", max_length=60, description="Which device (stats: sessions per device)")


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


class YourFiles(BaseModel):
    """What the book's own files say (to compare results with)."""
    title: str
    authors: list[str] = []
    narrators: list[str] = []
    series: list[SeriesRef] = []
    asin: str | None = None
    relpath: str
    files: int
    duration_s: float


class Candidates(BaseModel):
    candidates: list[Candidate]
    duration_s: float = Field(description="Your files' length, to compare")
    yours: YourFiles | None = None
    state: str | None = Field(None, description="none | auto | picked | needs | nomatch | kept")
    doubts: list[str] = Field([], description="Why the details it has now might be wrong")
    matched_key: str | None = Field(None, description="The result it was matched to")


class ReviewItem(BaseModel):
    id: str
    title: str
    authors: list[str] = []
    duration_s: float
    relpath: str
    cover_url: str | None = None
    state: str
    doubts: list[str] = []


class Review(BaseModel):
    needs: list[ReviewItem] = Field(description="Dielify couldn't tell which book it is: pick one")
    check: list[ReviewItem] = Field(description="Matched by itself, but something doesn't add up: worth a look")


class RebuildIn(BaseModel):
    keep_picks: bool = Field(True, description="Keep the books you picked or kept by hand")


class RebuildState(BaseModel):
    running: bool
    done: int = 0
    total: int = 0
    message: str = ""


class MatchIn(BaseModel):
    key: str = Field(max_length=200)
    fields: list[str] | None = Field(None, description="What to take (default: the result's `fields`)")


class ShelfIn(BaseModel):
    people: list[str] = Field(max_length=50, description="Who it's for (names); empty = nobody's shelf")


class AuthorPage(BaseModel):
    name: str
    description: str | None = None
    photo_url: str | None = None
    looked_up: bool = Field(False, description="False = not looked up yet (it will be, soon)")
    books: list[BookSummary]
    series: list[SeriesSummary]


class BookTime(BaseModel):
    book: BookSummary
    seconds: float


class DayTime(BaseModel):
    day: str
    seconds: float


class ListenSession(BaseModel):
    book: BookSummary | None = Field(None, description="None = a book you can't see any more")
    device: str = ""
    started_at: float
    ended_at: float
    listened_s: float
    start_pos: float
    end_pos: float


class BookStats(BaseModel):
    total_s: float
    today_s: float
    week_s: float = Field(description="The last 7 days, today included")
    days: list[DayTime] = Field(description="The last 30 days, oldest first")
    weekdays: list[float] = Field(description="Monday first")
    books: list[BookTime] = Field(description="Most listened first")
    sessions: list[ListenSession] = Field(description="The latest first")
    sessions_count: int
    finished_count: int
    finished_this_year: int
    streak_days: int = Field(description="Days in a row with some listening (up to today or yesterday)")


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=2000)
    books: list[str] = Field([], max_length=500)


class CollectionChange(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=2000)
    order: list[str] | None = Field(None, max_length=1000, description="Book ids in their new order")


class CollectionBooks(BaseModel):
    books: list[str] = Field(min_length=1, max_length=500)


class CollectionPage(BaseModel):
    id: str
    name: str
    description: str = ""
    books: list[BookSummary]


class HouseholdBook(BaseModel):
    book: BookSummary
    people: list[str] = Field(description="Whose books it's in (empty: nobody's)")
    imported_by: str | None = None


class DeleteRefused(BaseModel):
    detail: str
    people: list[str]


class ImportStart(BaseModel):
    id: str


class ImportDone(BaseModel):
    books: list[BookPage]
    left_out: list[str] = Field([], description="Files that aren't part of an audiobook (PDFs, programs...): not added")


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
        explicit=d.get("explicit"), match_state=r["match_state"], genres=d.get("genres") or [],
        year=str(d["year"]) if d.get("year") else None, finished_at=_finished_at(r, p))


def _finished_at(r: dict, p: dict) -> float | None:
    src = p if p else r
    return src.get("finished_at") if src.get("finished") else None


def up_to(bs: list[BookSummary]) -> BookSummary | None:
    """The book of a series (in order) you're up to: the one you're part way through (the last heard, if several),
    else the one after the last book you finished, else the first you haven't finished. None = all finished."""
    started = [b for b in bs if b.position_s > 0 and not b.finished]
    if started:
        return max(started, key=lambda b: b.listened_at or 0)
    done = [i for i, b in enumerate(bs) if b.finished]
    if done:
        after = next((b for b in bs[done[-1] + 1:] if not b.finished), None)
        if after is not None:
            return after
    return next((b for b in bs if not b.finished), None)


def series_groups(sums: list[BookSummary]) -> list[tuple[str, list[BookSummary]]]:
    """Books by series, in series order. "Confessions of A Trash Droid" and "Confessions of a Trash Droid" are one
    series (books.series_key), shown with the spelling most of its books use."""
    groups: dict[str, list[tuple[str, str | None, BookSummary]]] = {}
    for b in sums:
        for x in b.series:
            k = books.series_key(x.name)
            if k:
                groups.setdefault(k, []).append((x.name, x.seq, b))
    out = []
    for items in groups.values():
        names: dict[str, int] = {}
        for name, _, _ in items:
            names[name] = names.get(name, 0) + 1
        shown = max(names, key=lambda n: (names[n], n != n.lower()))
        seen, bs = set(), []
        for _, seq, b in sorted(items, key=lambda x: (books.seq_value(x[1]), x[2].title.casefold())):
            if b.id not in seen:
                seen.add(b.id)
                bs.append(b)
        out.append((shown, bs))
    return sorted(out, key=lambda kv: kv[0].casefold())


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
        matched_from=_matched_from(chosen), can_edit=can, shared_with=shared,
        file_details={k: v for k, v in json.loads(r.get("file_meta") or "{}").items() if k != "chapters"}, note=note,
        bookmarks=[Bookmark(**b) for b in booklog.bookmarks(s.lib.profile, r["id"])],
        collections=[c["id"] for c in booklog.collections(s.lib.profile) if r["id"] in c["books"]],
        on_my_shelf=books.on_shelf(s.lib.profile, r["id"]),
        others=[] if s.kid else [p for p in books.shelf_of(r["id"]) if p.casefold() != s.lib.profile.casefold()])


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
    ser, cser = [], []
    for name, bs in series_groups(sums):
        nxt = up_to(bs)
        sm = SeriesSummary(name=name, books=len(bs), cover_url=bs[0].cover_url, authors=bs[0].authors,
                           next_book=nxt.id if nxt else None)
        ser.append(sm)
        if nxt is not None and nxt.position_s <= 0 and any(b.finished for b in bs):
            last = max((b.finished_at or 0) for b in bs if b.finished)
            cser.append((last, ContinueSeries(series=sm, book=nxt)))
    cser = [c for _, c in sorted(cser, key=lambda x: -x[0])]
    finished = sorted((b for b in sums if b.finished), key=lambda b: -(b.finished_at or 0))
    needs = sum(1 for r in rows if r["match_state"] in ("needs", "nomatch") and _can_edit(s, r))
    return BookShelf(continue_listening=cont, continue_series=cser, recently_added=recent, finished=finished,
                     books=ordered, series=ser, collections=_collections(s, {b.id: b for b in sums}), needs_match=needs)


def _collections(s: Session, seen: dict[str, BookSummary]) -> list[CollectionSummary]:
    out = []
    for c in booklog.collections(s.lib.profile):
        ids = [b for b in c["books"] if b in seen]
        out.append(CollectionSummary(id=c["id"], name=c["name"], description=c["description"], books=len(ids),
                                     book_ids=ids, cover_url=seen[ids[0]].cover_url if ids else None))
    return out


def _seen(s: Session) -> dict[str, BookSummary]:
    return {r["id"]: _summary(r) for r in _visible_shelf(s)}


# --- step 2: stats, authors, collections ----------------------------------------------------------------

@router.get("/stats", response_model=BookStats)
def listening_stats(s: Session = Depends(session)) -> BookStats:
    """Your audiobook listening (kept apart from music stats)."""
    seen = _seen(s)
    st = booklog.stats(s.lib.profile, set(seen))
    return BookStats(
        total_s=st["total_s"], today_s=st["today_s"], week_s=st["week_s"], days=[DayTime(**d) for d in st["days"]],
        weekdays=st["weekdays"], books=[BookTime(book=seen[b["book_id"]], seconds=b["seconds"]) for b in st["books"]],
        sessions=[ListenSession(book=seen.get(x["book_id"]), device=x["device"], started_at=x["started_at"],
                                ended_at=x["ended_at"], listened_s=x["listened_s"], start_pos=x["start_pos"],
                                end_pos=x["end_pos"]) for x in st["sessions"]],
        sessions_count=st["sessions_count"], finished_count=st["finished_count"],
        finished_this_year=st["finished_this_year"], streak_days=st["streak_days"])


@router.get("/author", response_model=AuthorPage)
def author_page(name: str = Query(min_length=1, max_length=300), s: Session = Depends(session)) -> AuthorPage:
    """An author's books on your shelf, their series, and their bio + photo (looked up by name in the background)."""
    k = bookauthors.key(name)
    mine = [b for b in _seen(s).values() if any(bookauthors.key(a) == k for a in b.authors)]
    if not mine:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Author not found")
    real = next(a for a in mine[0].authors if bookauthors.key(a) == k)
    mine.sort(key=lambda b: ((b.series[0].name.casefold() if b.series else "~" + b.title.casefold()),
                             books.seq_value(b.series[0].seq) if b.series else 0, b.title.casefold()))
    series = []
    for n, bs in series_groups(mine):
        nxt = up_to(bs)
        series.append(SeriesSummary(name=n, books=len(bs), cover_url=bs[0].cover_url, authors=bs[0].authors,
                                    next_book=nxt.id if nxt else None))
    i = bookauthors.info(real)
    if i is None:
        bookauthors.refresh_soon([real])
    photo = bookauthors.photo_path(real)
    return AuthorPage(name=real, description=(i or {}).get("description"), looked_up=i is not None,
                      photo_url=f"/api/books/author/photo?name={quote(real)}&v={int((i or {}).get('looked_at') or 0)}"
                      if photo else None, books=mine, series=series)


@router.get("/author/photo", responses={200: {"content": {"image/*": {}}}})
def author_photo(name: str = Query(min_length=1, max_length=300), s: Session = Depends(media_session)) -> Response:
    p = bookauthors.photo_path(name)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo")
    return FileResponse(p, headers={"Cache-Control": "max-age=86400"})


def _collection_page(s: Session, cid: str) -> CollectionPage:
    c = booklog.collection(s.lib.profile, cid)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    seen = _seen(s)
    return CollectionPage(id=c["id"], name=c["name"], description=c["description"],
                          books=[seen[b] for b in c["books"] if b in seen])


def _check_books(s: Session, ids: list[str]) -> list[str]:
    seen = _seen(s)
    if any(b not in seen for b in ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return ids


@router.get("/collections", response_model=list[CollectionSummary])
def list_collections(s: Session = Depends(session)) -> list[CollectionSummary]:
    """Your collections (your own groups of books, in your order)."""
    return _collections(s, _seen(s))


@router.post("/collections", response_model=CollectionPage, status_code=201)
def new_collection(body: CollectionIn, s: Session = Depends(session)) -> CollectionPage:
    cid = booklog.create_collection(s.lib.profile, body.name, body.description, _check_books(s, body.books))
    return _collection_page(s, cid)


@router.get("/collections/{cid}", response_model=CollectionPage)
def get_collection(cid: str, s: Session = Depends(session)) -> CollectionPage:
    return _collection_page(s, cid)


@router.put("/collections/{cid}", response_model=CollectionPage)
def change_collection(cid: str, body: CollectionChange, s: Session = Depends(session)) -> CollectionPage:
    if not booklog.change_collection(s.lib.profile, cid, body.name, body.description, body.order):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    return _collection_page(s, cid)


@router.delete("/collections/{cid}", status_code=204)
def delete_collection(cid: str, s: Session = Depends(session)) -> Response:
    """Delete the collection (never its books)."""
    if not booklog.delete_collection(s.lib.profile, cid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    return Response(status_code=204)


@router.post("/collections/{cid}/books", response_model=CollectionPage)
def add_to_collection(cid: str, body: CollectionBooks, s: Session = Depends(session)) -> CollectionPage:
    if not booklog.add_to_collection(s.lib.profile, cid, _check_books(s, body.books)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    return _collection_page(s, cid)


@router.delete("/collections/{cid}/books/{book_id}", response_model=CollectionPage)
def remove_from_collection(cid: str, book_id: str, s: Session = Depends(session)) -> CollectionPage:
    if not booklog.remove_from_collection(s.lib.profile, cid, book_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    return _collection_page(s, cid)


@router.get("/series", response_model=SeriesPage)
def series_page(name: str = Query(min_length=1, max_length=300), s: Session = Depends(session)) -> SeriesPage:
    """A series' books in order (2.5 between 2 and 3; unnumbered last), and where Play series starts."""
    want = books.series_key(name)
    out, have = [], []
    for r in _visible_shelf(s):
        d = books.details(r)
        seq = next((x.get("seq") for x in d["series"] if books.series_key(x.get("name") or "") == want), "absent")
        if seq != "absent":
            out.append((books.seq_value(seq), d["title"].casefold(), _summary(r)))
            have.append(d)
    if not out:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Series not found")
    out.sort(key=lambda x: (x[0], x[1]))
    bs = [x[2] for x in out]
    start = (up_to(bs) or bs[0]).id
    real = next((x.name for b in bs for x in b.series if books.series_key(x.name) == want), name)
    # the names this series also goes by: what the files / matches said before a merge (Audible is asked by each)
    also = sorted({x.get("was") for d in have for x in d["series"] if x.get("was") and books.series_key(x.get("name") or "") == want})
    merged = books.merged_from(s.lib.store, real)
    missing = [] if s.kid else [MissingBook(asin=m["asin"], title=m["title"], subtitle=m.get("subtitle"), seq=m.get("seq"),
                                            authors=m.get("authors") or [], released=m.get("released"),
                                            cover_url=m.get("cover") if str(m.get("cover") or "").startswith("https://") else None,
                                            link=m.get("link"))
                                for m in bookseries.missing(real, have, also)]
    return SeriesPage(name=real, books=bs, start_book=start, missing=missing, merged=also or merged, can_merge=not s.kid)


@router.post("/series/merge", response_model=SeriesPage)
def merge_series(body: SeriesMergeIn, s: Session = Depends(session)) -> SeriesPage:
    """These series are one (parents): every book of them shows under `into`, in its own number's place. For
    re-releases under another series name, or two names for one series."""
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can do that")
    books.merge_series(s.lib.store, body.names, body.into)
    return series_page(body.into, s)


@router.delete("/series/merge", response_model=SeriesPage)
def unmerge_series(name: str = Query(min_length=1, max_length=300), s: Session = Depends(session)) -> SeriesPage:
    """Split a merged series back into the names its books had."""
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can do that")
    books.unmerge_series(s.lib.store, name)
    try:
        return series_page(name, s)
    except HTTPException:   # the name only existed as the merge's: its books are back under their own names
        return SeriesPage(name=name, books=[])


@router.get("/household", response_model=list[HouseholdBook])
def household_books(s: Session = Depends(session)) -> list[HouseholdBook]:
    """Parents: every book in the household's audiobooks folder that isn't in your books, and whose it is (a kid's
    import, a book shared with someone else, or one nobody has). Kids get none."""
    if s.kid:
        return []
    mine = {r["id"] for r in books.shelf(s.lib.profile)}
    with books.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM books WHERE store = ? COLLATE NOCASE", (s.lib.store,))]
    out = [HouseholdBook(book=_summary(r), people=books.shelf_of(r["id"]), imported_by=r.get("imported_by"))
           for r in rows if r["id"] not in mine]
    out.sort(key=lambda x: ((x.book.authors or ["~"])[0].casefold(), x.book.title.casefold()))
    return out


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
        dest, _room = books.import_target(s.lib.profile, import_id, path)
    except books.BookError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    if dest is None:   # not part of an audiobook (a PDF, a program, desktop.ini...): left out, the import goes on
        async for _ in request.stream():
            pass
        return {"name": path, "bytes": 0, "skipped": True}
    total, buf = 0, bytearray()
    f = await anyio.to_thread.run_sync(open, dest, "wb")
    try:
        async for chunk in request.stream():
            # counted as it arrives, across files sent at the same time (review 1 Dec 2026)
            if not books.import_take(import_id, len(chunk)):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "That's more than Dielify takes in one import (8 GB)")
            total += len(chunk)
            buf += chunk
            if len(buf) >= 4 * 1024 * 1024:
                data, buf = bytes(buf), bytearray()
                await anyio.to_thread.run_sync(f.write, data)
        if buf:
            await anyio.to_thread.run_sync(f.write, bytes(buf))
    except BaseException:
        f.close()
        dest.unlink(missing_ok=True)
        books.import_take(import_id, -total)   # this file's bytes don't count any more
        raise
    f.close()
    return books.import_received(import_id, dest.name if "/" not in path else path, total)


@router.post("/imports/{import_id}/finish", response_model=ImportDone)
def finish_import(import_id: str, request: Request, s: Session = Depends(session)) -> ImportDone:
    """Put the files in the audiobooks folder as books and look up their details. A clear match is taken; otherwise
    the book's candidates are on its page (pick one). A parent then says who each book is for."""
    left_out = list((books._imports.get(import_id) or {}).get("left_out") or [])
    try:
        ids = books.finish_import(s.lib.profile, import_id)
    except books.BookError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    if s.kid and ids:
        from . import notices
        titles = [books.details(books.row(b))["title"] for b in ids]
        notices.post(f"kid-import:{s.lib.profile}:{ids[0]}", s.lib.store, f"{s.lib.profile} added an audiobook",
                     f"{s.lib.profile} added {', '.join(titles)} to their books. You can see it in Books > Household.",
                     level=notices.INFO, parents_only=True)
    pages = []
    for bid in ids:
        note = None
        try:
            found = bookmatch.find(bid)
            win = bookmatch.clear_winner(found) or bookmatch.book_winner(found)
            if win:
                note = bookmatch.apply(bid, win["key"], None, state="auto").get("note")
            else:
                with books.connect() as conn:
                    conn.execute("UPDATE books SET match_state = ? WHERE id = ?", (bookmatch.state_after(found), bid))
        except Exception:  # noqa: BLE001 - offline: the book is there, matched later
            pass
        pages.append(_page(s, books.row(bid), note))
    return ImportDone(books=pages, left_out=left_out)


# --- who is this for: every book at once (Josh, 2 Dec 2026: "a settings section ... with all books selectable") -------

class SharingBook(BaseModel):
    id: str
    title: str
    authors: list[str] = []
    series: list[SeriesRef] = []
    cover_url: str | None = None
    explicit: bool | None = None
    new: bool = Field(False, description="Turned up lately and waits for 'Who is this for?'")
    people: list[str] = Field([], description="Whose shelves it's on")


class SharingPerson(BaseModel):
    name: str
    role: str


class Sharing(BaseModel):
    people: list[SharingPerson]
    books: list[SharingBook]
    waiting: int = Field(0, description="New books waiting for 'Who is this for?'")


class SharingChange(BaseModel):
    book_id: str = Field(max_length=64)
    person: str = Field(max_length=100)
    on: bool


class SharingIn(BaseModel):
    changes: list[SharingChange] = Field([], max_length=5000)
    answered: list[str] = Field([], max_length=5000, description="New books to stop asking about (kept as they are)")


def _sharing(s: Session) -> Sharing:
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can share books")
    with books.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM books WHERE store = ?", (s.lib.store,))]
        shelves: dict[str, list[str]] = {}
        for r in conn.execute("SELECT book_id, profile FROM book_shelf"):
            shelves.setdefault(r[0], []).append(r[1])
    out = []
    for r in rows:
        d = books.details(r)
        out.append(SharingBook(id=r["id"], title=d["title"], authors=d["authors"],
                               series=[SeriesRef(name=x["name"], seq=x.get("seq")) for x in d["series"] if x.get("name")],
                               cover_url=_cover_url(r), explicit=d.get("explicit"), new=bool(r.get("who_pending")),
                               people=sorted(shelves.get(r["id"], []), key=str.casefold)))
    out.sort(key=lambda b: (not b.new, (b.authors[0] if b.authors else "").casefold(),
                            books.series_key(b.series[0].name) if b.series else "",
                            books.seq_value(b.series[0].seq) if b.series else 0, b.title.casefold()))
    return Sharing(people=[SharingPerson(name=p["profile"], role=p["role"]) for p in _household(s)], books=out,
                   waiting=sum(1 for b in out if b.new))


@router.get("/sharing", response_model=Sharing)
def sharing(s: Session = Depends(session)) -> Sharing:
    """Every book of the household and whose shelf it's on (parents)."""
    return _sharing(s)


@router.put("/sharing", response_model=Sharing)
def change_sharing(body: SharingIn, s: Session = Depends(session)) -> Sharing:
    """Put books on / take them off people's shelves, many at once (parents). A changed or answered new book stops
    asking. A child's place and bookmarks stay if a book is taken away and given back."""
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can share books")
    names = {p["profile"].casefold(): p["profile"] for p in _household(s)}
    with books.connect() as conn:
        mine = {r[0] for r in conn.execute("SELECT id FROM books WHERE store = ?", (s.lib.store,))}
    for c in body.changes:
        if c.person.casefold() not in names:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Not in your household: {c.person}")
        if c.book_id not in mine:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    for c in body.changes:
        who = names[c.person.casefold()]
        if c.on:
            books.shelve([c.book_id], [who], by=s.lib.profile)
        else:
            books.unshelve(c.book_id, who)
    books.answered(sorted({c.book_id for c in body.changes} | {b for b in body.answered if b in mine}))
    return _sharing(s)


# --- books on the drive twice (Josh, 2 Dec 2026: "a lot of drive taken up") --------------------------------------

class DupeCopy(BaseModel):
    id: str
    relpath: str = Field(description="Where it is in the audiobooks folder")
    size: int = Field(description="Bytes on the drive")
    duration_s: float
    asin: str | None = None
    places: int = Field(0, description="People with a place in it")
    bookmarks: int = 0
    people: list[str] = Field([], description="Whose shelves it's on")


class DupeGroup(BaseModel):
    kind: str = Field(description="copies: the same book twice (one can go) | editions: other recordings (your call)")
    title: str
    author: str
    copies: list[DupeCopy]
    keep: str = Field(description="The copy Dielify suggests keeping")
    extra_bytes: int = Field(description="What removing the other copies frees")


class Duplicates(BaseModel):
    groups: list[DupeGroup]
    can_free: int = Field(description="Bytes the suggested removals free (copies only)")


class DupeRemove(BaseModel):
    keep: str = Field(max_length=64)
    remove: list[str] = Field(min_length=1, max_length=20)


class DupeRemoved(BaseModel):
    freed: int
    removed: int


def _parent_books(s: Session) -> None:
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can do that")


@router.get("/duplicates", response_model=Duplicates)
def duplicates(s: Session = Depends(session)) -> Duplicates:
    """Books on the drive twice (parents)."""
    _parent_books(s)
    groups = bookdupes.find(s.lib.store)
    return Duplicates(groups=[DupeGroup(**g) for g in groups], can_free=sum(g["extra_bytes"] for g in groups))


@router.post("/duplicates/remove", response_model=DupeRemoved)
def remove_duplicates(body: DupeRemove, s: Session = Depends(session)) -> DupeRemoved:
    """Move these copies to the Recycle Bin; everyone's place, bookmarks and shelves move onto `keep` (parents)."""
    _parent_books(s)
    freed = n = 0
    for bid in body.remove:
        try:
            freed += bookdupes.remove_copy(s.lib.store, body.keep, bid)
            n += 1
        except bookdupes.DupeError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return DupeRemoved(freed=freed, removed=n)


@router.get("/matching", response_model=Review)
def matching(s: Session = Depends(session)) -> Review:
    """Books to look at (parents): the ones Dielify couldn't decide, and automatic matches that don't add up."""
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can do that")
    with books.connect() as conn:
        rows = [dict(x) for x in conn.execute("SELECT * FROM books WHERE store = ? ORDER BY relpath", (s.lib.store,))]
    needs, check = [], []
    for r in rows:
        d = books.details(r)
        item = dict(id=r["id"], title=d.get("title") or "", authors=d.get("authors") or [], duration_s=r["duration_s"],
                    relpath=r["relpath"], cover_url=_cover_url(r), state=r["match_state"])
        if r["match_state"] in ("needs", "nomatch"):   # nomatch: not found; asked for another title / a link
            needs.append(ReviewItem(**item))
        else:
            why = bookmatch.doubts(r)
            if why:
                check.append(ReviewItem(**item, doubts=why))
    return Review(needs=needs, check=check)


_rebuild = {"running": False, "done": 0, "total": 0, "message": ""}


@router.get("/rebuild", response_model=RebuildState)
def rebuild_state(s: Session = Depends(session)) -> RebuildState:
    return RebuildState(**_rebuild)


@router.post("/rebuild", response_model=RebuildState, status_code=202)
def rebuild(body: RebuildIn, s: Session = Depends(session)) -> RebuildState:
    """Read every book again from its files and match it again (parents). Who each book is for, places, bookmarks,
    listening time and collections stay; hand picks stay unless keep_picks is false."""
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can do that")
    if _rebuild["running"]:
        return RebuildState(**_rebuild)
    store = s.lib.store
    total = bookmatch.reset_for_rebuild(store, body.keep_picks)
    _rebuild.update(running=True, done=0, total=total, message="Reading your audiobooks again…")

    def run():
        try:
            books.scan(store)
            _rebuild["message"] = "Looking up each book…"
            while True:
                n = bookmatch.match_pending()
                with books.connect() as conn:
                    left = conn.execute("SELECT COUNT(*) FROM books WHERE store = ? AND match_state = 'none'", (store,)).fetchone()[0]
                _rebuild["done"] = max(0, _rebuild["total"] - left)
                if n == 0 or left == 0:
                    break
            _rebuild["message"] = "Done"
        except Exception as e:  # noqa: BLE001 - shown on the Settings page
            log.warning("Rebuilding the audiobooks failed: %s", e)
            _rebuild["message"] = f"Stopped: {e}. It carries on with the next scan."
        finally:
            _rebuild["running"] = False
    import threading
    threading.Thread(target=run, name="books-rebuild", daemon=True).start()
    return RebuildState(**_rebuild)


# --- one book ---------------------------------------------------------------------------------------------

@router.get("/{book_id}", response_model=BookPage)
def book_page(book_id: str, s: Session = Depends(session)) -> BookPage:
    return _page(s, _book(s, book_id))


# --- tools (Josh, 1 Dec 2026): files, chapters, many at once, write into the files, merge ---------------------------

class BookFileRow(BaseModel):
    relpath: str
    name: str
    duration_s: float
    on: bool = Field(description="Plays (off = left out of the book)")


class FilesIn(BaseModel):
    order: list[str] = Field(max_length=2000, description="Relpaths in play order ([] = the files' own order)")
    off: list[str] = Field([], max_length=2000, description="Relpaths left out")


class ChapterIn(BaseModel):
    title: str = Field(max_length=300)
    start_s: float = Field(ge=0, le=500_000)


class ChaptersIn(BaseModel):
    chapters: list[ChapterIn] | None = Field(None, max_length=2000, description="null = back to the file's own")


class EditManyIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    changes: EditIn


class ToolState(BaseModel):
    state: str = Field(description="running | done | failed | none")
    message: str = ""
    can: bool = Field(True, description="Whether it can be started")
    why_not: str | None = None


def _editable(s: Session, book_id: str) -> dict:
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    return r


@router.get("/{book_id}/files", response_model=list[BookFileRow])
def book_files(book_id: str, s: Session = Depends(session)) -> list[BookFileRow]:
    _book(s, book_id)
    from . import booktools
    return [BookFileRow(**f) for f in booktools.all_files(book_id)]


@router.put("/{book_id}/files", response_model=list[BookFileRow])
def set_book_files(book_id: str, body: FilesIn, s: Session = Depends(session)) -> list[BookFileRow]:
    """Play the files in another order, or leave some out. Your files aren't touched."""
    _editable(s, book_id)
    from . import booktools
    booktools.set_files(book_id, body.order, body.off)
    return [BookFileRow(**f) for f in booktools.all_files(book_id)]


@router.put("/{book_id}/chapters", response_model=BookPage)
def set_book_chapters(book_id: str, body: ChaptersIn, s: Session = Depends(session)) -> BookPage:
    """Your own chapter names and times (null = back to the file's own)."""
    _editable(s, book_id)
    from . import booktools
    booktools.set_chapters(book_id, [c.model_dump() for c in body.chapters] if body.chapters else None)
    return _page(s, books.row(book_id))


@router.post("/edit-many")
def edit_many(body: EditManyIn, s: Session = Depends(session)) -> dict:
    """The same change on several books (books you can't change are skipped)."""
    from . import booktools
    def ok(b: str) -> bool:
        try:
            return _can_edit(s, _book(s, b))
        except HTTPException:
            return False
    ids = [b for b in body.ids if ok(b)]
    changes = body.changes.model_dump(exclude_none=True)
    if "series" in changes:
        changes["series"] = [{"name": x["name"], "seq": books._seq(x.get("seq"))} for x in changes["series"]]
    return {"changed": booktools.edit_many(ids, changes), "skipped": len(body.ids) - len(ids)}


@router.post("/{book_id}/write-files")
def write_book_files(book_id: str, s: Session = Depends(session)) -> dict:
    """Write Dielify's details (title, authors, narrators, series, cover; chapters into a single .m4b) into the
    book's files. Changes your files, so the apps ask first."""
    _editable(s, book_id)
    from . import booktools
    try:
        return booktools.write_into_files(book_id)
    except books.BookError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e


@router.get("/{book_id}/merge", response_model=ToolState)
def merge_state(book_id: str, s: Session = Depends(session)) -> ToolState:
    _book(s, book_id)
    from . import booktools
    st = booktools.merge_state(book_id) or {"state": "none", "message": ""}
    why = booktools.can_merge(book_id)
    return ToolState(state=st["state"], message=st["message"], can=why is None, why_not=why)


@router.post("/{book_id}/merge", response_model=ToolState, status_code=202)
def merge_book(book_id: str, s: Session = Depends(session)) -> ToolState:
    """Merge a book's files into one .m4b with chapters (in the background; the separate files are deleted once the
    merged one checks out). Your place, bookmarks and the book's id stay."""
    _editable(s, book_id)
    from . import booktools
    try:
        booktools.start_merge(book_id)
    except books.BookError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    return ToolState(state="running", message="Merging…")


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


@router.delete("/{book_id}", status_code=204, responses={409: {"model": DeleteRefused}})
def delete_book(book_id: str, everyone: bool = Query(False, description="Parents: delete it even though others have it"),
                s: Session = Depends(session)) -> Response:
    """Delete the book's files from the PC (parents; a kid only the books they imported). While it's in someone
    else's books it isn't deleted (409, with their names) unless a parent says everyone=true; to stop having it
    yourself, use DELETE /{book_id}/mine."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can delete this book")
    others = [p for p in books.shelf_of(book_id) if p.casefold() != s.lib.profile.casefold()]
    if others and (s.kid or not everyone):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": f"It's also in {' and '.join(others)}'s books", "people": others}, status_code=409)
    try:
        books.remove_book(book_id)
    except books.BookError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return Response(status_code=204)


@router.put("/{book_id}/mine", response_model=BookPage)
def add_to_my_books(book_id: str, s: Session = Depends(session)) -> BookPage:
    """Parents: put a household book in your own books (kids get books when a parent shares them)."""
    r = _book(s, book_id)
    if s.kid:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ask a parent to share it with you")
    books.shelve([book_id], [s.lib.profile], by=s.lib.profile)
    return _page(s, books.row(book_id))


@router.delete("/{book_id}/mine", response_model=BookPage)
def remove_from_my_books(book_id: str, s: Session = Depends(session)) -> BookPage:
    """Take the book out of your books (its files stay; others keep it). Your place and bookmarks are kept in case
    you add it again."""
    r = _book(s, book_id)
    with books.connect() as conn:
        conn.execute("DELETE FROM book_shelf WHERE profile = ? AND book_id = ?", (s.lib.profile, book_id))
    return _page(s, r)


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
    out = books.save_progress(s.lib.profile, book_id, body.position_s, body.finished)
    if body.listened_s:
        booklog.note_listening(s.lib.profile, book_id, body.listened_s, body.position_s, body.device)
    return BookProgressOut(**out)


@router.post("/{book_id}/bookmarks", response_model=Bookmark, status_code=201)
def add_bookmark(book_id: str, body: BookmarkIn, s: Session = Depends(session)) -> Bookmark:
    """A bookmark at a place in the book, with a note (yours only)."""
    _book(s, book_id)
    return Bookmark(**booklog.add_bookmark(s.lib.profile, book_id, body.position_s, body.note))


@router.put("/{book_id}/bookmarks/{mark_id}", status_code=204)
def change_bookmark(book_id: str, mark_id: int, body: BookmarkChange, s: Session = Depends(session)) -> Response:
    _book(s, book_id)
    if not booklog.change_bookmark(s.lib.profile, book_id, mark_id, body.note, body.position_s):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bookmark not found")
    return Response(status_code=204)


@router.delete("/{book_id}/bookmarks/{mark_id}", status_code=204)
def remove_bookmark(book_id: str, mark_id: int, s: Session = Depends(session)) -> Response:
    _book(s, book_id)
    if not booklog.remove_bookmark(s.lib.profile, book_id, mark_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bookmark not found")
    return Response(status_code=204)


@router.delete("/{book_id}/progress", status_code=204)
def drop_progress(book_id: str, s: Session = Depends(session)) -> Response:
    """Remove from Continue listening."""
    _book(s, book_id)
    books.forget_progress(s.lib.profile, book_id)
    return Response(status_code=204)


# --- matching -------------------------------------------------------------------------------------------

def _cands(r: dict, found: list[dict]) -> Candidates:
    d = books.details({**r, "chosen": "{}"})
    chosen = json.loads(r.get("chosen") or "{}")
    yours = YourFiles(title=d.get("title") or "", authors=d.get("authors") or [], narrators=d.get("narrators") or [],
                      series=[SeriesRef(name=x["name"], seq=x.get("seq")) for x in d.get("series") or [] if x.get("name")],
                      asin=d.get("asin"), relpath=r["relpath"], files=len(books.files_of(r["id"])), duration_s=r["duration_s"])
    return Candidates(candidates=[Candidate(**{k: v for k, v in c.items() if k in Candidate.model_fields}) for c in found],
                      duration_s=r["duration_s"], yours=yours, state=r.get("match_state"), doubts=bookmatch.doubts(r),
                      matched_key=(chosen.get("matched") or {}).get("key"))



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


@router.post("/{book_id}/match/confirm", response_model=BookPage)
def confirm_match(book_id: str, s: Session = Depends(session)) -> BookPage:
    """It's right: the details it has stay, and it stops being listed as worth a look."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    bookmatch.confirm(book_id)
    return _page(s, books.row(book_id))


@router.delete("/{book_id}/match", response_model=BookPage)
def undo_match(book_id: str, s: Session = Depends(session)) -> BookPage:
    """Use my file's details again."""
    r = _book(s, book_id)
    if not _can_edit(s, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a parent can change this book")
    bookmatch.unmatch(book_id)
    bookmatch.notice_needs(r["store"])
    return _page(s, books.row(book_id))

