"""/api/home: what every app's Home opens with (Josh, 1 Dec 2026: Home · Music · Podcasts · Books · Search on every
device). Continue listening across music, podcasts and books, the last thing heard first."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field  # noqa: F401

from .book_api import BookSummary
from .custom_api import Album, Item as YTItem, LibrarySearch, Session, _album_out, session
from .podcast_api import NewEpisode, Show
from .radio_api import StationOut
from .library import connect

router = APIRouter(prefix="/api/home", tags=["home"])


class ContinueItem(BaseModel):
    kind: Literal["album", "episode", "book"]
    at: float = Field(description="When you last listened (unix time)")
    album: Album | None = None
    episode: NewEpisode | None = None
    book: BookSummary | None = None


class ContinueList(BaseModel):
    items: list[ContinueItem]


def continue_items(s: Session, limit: int = 12) -> list[ContinueItem]:
    out: list[ContinueItem] = []
    # music: albums you played lately
    for a in s.lib.album_list("recent", 8, 0):
        with connect() as conn:
            at = conn.execute("SELECT MAX(li.last_played) FROM library_items li JOIN tracks t ON t.id = li.track_id "
                              "WHERE li.profile = ? AND t.album_id = ?", (s.lib.profile, a["id"])).fetchone()[0]
        if at:
            out.append(ContinueItem(kind="album", at=float(at), album=_album_out(a)))
    # podcasts: episodes you started (the kids' rules applied by the Podcasts home)
    try:
        from . import podcasts
        from .podcast_api import podcast_home
        when = {r["id"]: r["listened_at"] or 0 for r in podcasts.in_progress(s.lib.profile)}
        for n in podcast_home(s).continue_listening[:6]:
            at = when.get(n.episode.id, 0)
            out.append(ContinueItem(kind="episode", at=at, episode=n))
    except Exception:  # noqa: BLE001 - podcasts off for this person (e.g. a kid without search): no row
        pass
    # books you're part way through
    try:
        from .book_api import shelf
        for b in shelf(None, s).continue_listening[:6]:
            out.append(ContinueItem(kind="book", at=b.listened_at or 0, book=b))
    except Exception:  # noqa: BLE001
        pass
    out.sort(key=lambda x: -x.at)
    return out[:limit]


@router.get("/continue", response_model=ContinueList)
def continue_listening(s: Session = Depends(session)) -> ContinueList:
    """Continue listening: albums you played lately, episodes you started, books you're part way through."""
    return ContinueList(items=continue_items(s))


# --- Search: one box that finds everything (Josh, 1 Dec 2026) ------------------------------------------------------

class SearchAll(BaseModel):
    library: LibrarySearch = Field(description="Your music: artists, albums, songs")
    songs: list[YTItem] = Field(description="YouTube Music songs")
    albums: list[YTItem] = Field(description="YouTube Music albums")
    artists: list[YTItem] = Field(description="YouTube Music artists")
    shows: list[Show] = Field(description="Podcasts")
    books: list[BookSummary] = Field(description="Your audiobooks")
    stations: list[StationOut] = Field([], description="Live radio stations (1.1.2)")
    videos: list[YTItem] = Field([], description="Music videos on YouTube Music (1.1.3: watched, never saved)")


@router.get("/search", response_model=SearchAll)
def search_all(q: str = Query(min_length=1, max_length=200), s: Session = Depends(session)) -> SearchAll:
    """Your music, YouTube Music, podcasts and your books at once (each with its own rules, e.g. a kid's). A part
    that fails (YouTube busy, offline) comes back empty instead of failing the rest."""
    from concurrent.futures import ThreadPoolExecutor

    from .book_api import shelf
    from .custom_api import _limit, library_search, yt_search
    from .podcast_api import search_shows
    from .radio_api import search as radio_search

    _limit(s, "search")   # one search, though it asks YouTube for songs, albums and artists
    s.counted = True

    jobs = {
        "library": lambda: library_search(q, 8, s),
        "songs": lambda: yt_search(q, "song", 8, s).items,
        "albums": lambda: yt_search(q, "album", 8, s).items,
        "artists": lambda: yt_search(q, "artist", 6, s).items,
        "shows": lambda: search_shows(q, s).shows[:8],
        "books": lambda: shelf(q, s).books[:12],
        "stations": lambda: radio_search(q, "", "", s).stations[:8],
        "videos": lambda: [i for i in yt_search(q, "video", 8, s).items if i.type == "video"][:6],
    }
    empty = {"library": LibrarySearch(artists=[], albums=[], tracks=[])}
    with ThreadPoolExecutor(len(jobs)) as pool:
        futures = {k: pool.submit(f) for k, f in jobs.items()}
        got = {}
        for k, f in futures.items():
            try:
                got[k] = f.result(timeout=45)
            except Exception:  # noqa: BLE001 - this part is empty; the rest still shows
                got[k] = empty.get(k, [])
    return SearchAll(**got)
