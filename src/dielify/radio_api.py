"""/api/radio: live radio (radio.py). Stations, your favourites and recent ones, play through the PC, what's on air,
and "save this song" (finds it on YouTube Music and downloads it like any other song).

Kids accounts hear only the stations a parent picked (kids.Controls.radio_stations), never in quiet hours, and can't
search the directory. Radio is never counted as music plays."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import radio
from .custom_api import (Item, Session, _items, _kid_controls, _limit, _queue, _quiet, media_session, session,
                         youtube)

router = APIRouter(prefix="/api/radio", tags=["radio"])
STATION_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class StationOut(BaseModel):
    id: str = Field(description="radio-browser.info station id")
    name: str
    favicon: str | None = Field(None, description="The station's logo (from the station's own site; may be missing)")
    homepage: str | None = None
    tags: list[str] = []
    country: str | None = None
    countrycode: str | None = None
    codec: str | None = None
    bitrate: int = 0
    favourite: bool = False
    stream_url: str = Field(description="Play it: relative to the PC, needs your key like other media")


class StationList(BaseModel):
    stations: list[StationOut]


class RadioHome(BaseModel):
    favourites: list[StationOut]
    recent: list[StationOut]
    near_you: list[StationOut] = Field(description="Most played stations in this PC's country")
    country: str | None = Field(None, description="Two letters, from Windows' region")
    popular: list[StationOut] = Field(description="Most played everywhere")
    genres: list[str]
    kid: bool = Field(False, description="A kids account: only the stations a parent picked (no search)")


class OnAirOut(BaseModel):
    text: str | None = Field(None, description="What the station says is playing, e.g. 'Artist - Title'")
    artist: str | None = None
    title: str | None = None
    since: float | None = None


class Favourite(BaseModel):
    favourite: bool


class SaveResult(BaseModel):
    song: Item | None = Field(None, description="The song on YouTube Music, if found")
    queued: bool = False
    message: str


def _out(st: radio.Station, favs: set[str]) -> StationOut:
    return StationOut(id=st.id, name=st.name, favicon=st.favicon if (st.favicon or "").startswith("https://") else None,
                      homepage=st.homepage, tags=st.tags, country=st.country, countrycode=st.countrycode,
                      codec=st.codec, bitrate=st.bitrate, favourite=st.id in favs,
                      stream_url=f"/api/radio/stations/{st.id}/stream")


def _allowed(s: Session) -> set[str] | None:
    """A kids account's stations (None = no limit)."""
    c = _kid_controls(s)
    return set(c.radio_stations) if c else None


def _station(s: Session, station_id: str) -> radio.Station:
    if not STATION_ID.match(station_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a station id")
    allowed = _allowed(s)
    if allowed is not None and station_id not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in your account")
    st = radio.station(station_id)
    if st is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Station not found")
    return st


def _list(s: Session, stations: list[radio.Station]) -> list[StationOut]:
    favs = radio.favourite_ids(s.lib.profile)
    allowed = _allowed(s)
    return [_out(x, favs) for x in stations if allowed is None or x.id in allowed]


def _directory(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except radio.RadioError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e


@router.get("/home", response_model=RadioHome)
def home(s: Session = Depends(session)) -> RadioHome:
    me = s.lib.profile
    allowed = _allowed(s)
    if allowed is not None:   # a kids account: the stations picked for her, nothing from the directory
        picked = [st for st in (radio.station(i) for i in sorted(allowed)) if st]
        return RadioHome(favourites=_list(s, radio.favourites(me)), recent=_list(s, radio.recent(me)),
                         near_you=_list(s, picked), popular=[], genres=[], kid=True)
    country = radio.home_country()
    try:
        near = radio.popular(country, 24) if country else []
        top = radio.popular("", 24)
    except radio.RadioError:
        near, top = [], []   # the directory is down: favourites and recent still show
    return RadioHome(favourites=_list(s, radio.favourites(me)), recent=_list(s, radio.recent(me)),
                     near_you=_list(s, near), country=country or None, popular=_list(s, top), genres=radio.GENRES)


@router.get("/search", response_model=StationList)
def search(q: str = Query("", max_length=100), tag: str = Query("", max_length=40),
           country: str = Query("", max_length=2), s: Session = Depends(session)) -> StationList:
    if s.kid:
        allowed = _allowed(s) or set()
        words = q.strip().lower()
        picked = [st for st in (radio.station(i) for i in sorted(allowed)) if st]
        return StationList(stations=_list(s, [st for st in picked if not words or words in st.name.lower()]))
    if not (q.strip() or tag.strip() or country.strip()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Say what to look for")
    return StationList(stations=_list(s, _directory(radio.search, q=q, tag=tag, country=country)))


@router.get("/favourites", response_model=StationList)
def favourites(s: Session = Depends(session)) -> StationList:
    return StationList(stations=_list(s, radio.favourites(s.lib.profile)))


@router.get("/stations/{station_id}", response_model=StationOut)
def station(station_id: str, s: Session = Depends(session)) -> StationOut:
    st = _station(s, station_id)
    return _out(st, radio.favourite_ids(s.lib.profile))


@router.put("/stations/{station_id}/favourite", response_model=StationOut)
def favourite(station_id: str, body: Favourite, s: Session = Depends(session)) -> StationOut:
    st = _station(s, station_id)
    radio.set_favourite(s.lib.profile, st.id, body.favourite)
    return _out(st, radio.favourite_ids(s.lib.profile))


@router.get("/stations/{station_id}/now", response_model=OnAirOut)
def now(station_id: str, s: Session = Depends(session)) -> OnAirOut:
    st = _station(s, station_id)
    a = radio.on_air(st)
    return OnAirOut(text=a.text, artist=a.artist, title=a.title, since=a.at or None)


@router.post("/stations/{station_id}/save", response_model=SaveResult)
def save(station_id: str, request: Request, s: Session = Depends(session)) -> SaveResult:
    """The song on air: found on YouTube Music (artist must match) and downloaded like any other song."""
    from . import discovery
    st = _station(s, station_id)
    a = radio.on_air(st)
    if not a.title:
        return SaveResult(message="The station isn't saying what's playing")
    if not a.artist:
        return SaveResult(message=f"The station only says \"{a.title}\": no artist to look up")
    _limit(s, "download")
    found = discovery.find_song(youtube.call, s.lib.profile, a.artist, a.title)
    if found is None:
        return SaveResult(message=f"Couldn't find {a.title} by {a.artist} on YouTube Music")
    shown = _items([found], s.lib)
    if not shown:
        return SaveResult(message="Not available in your account")
    if shown[0].library_track_id:
        return SaveResult(song=shown[0], message=f"{found.title} is already in your library")
    jobs = _queue(request).enqueue(s.lib.profile, [found], "radio", st.name, s.user.name)
    status_ = jobs[0]["status"] if jobs else None
    msg = {"approval": "Asked a parent to allow it"}.get(status_, f"Saving {found.title} by {found.artists[0]}"
                                                                    if found.artists else f"Saving {found.title}")
    return SaveResult(song=shown[0], queued=bool(jobs), message=msg)


@router.get("/stations/{station_id}/stream", responses={200: {"content": {"audio/*": {}}}})
def stream(station_id: str, s: Session = Depends(media_session)) -> Response:
    """The station, live, as one audio stream (no seeking). Radio isn't counted as music plays."""
    _quiet(s)
    st = _station(s, station_id)
    try:
        ctype, body = radio.open_stream(st)
    except radio.RadioError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    radio.played(s.lib.profile, st.id)
    radio.count_play(st.id)
    return StreamingResponse(body, media_type=ctype,
                             headers={"Cache-Control": "no-store", "Accept-Ranges": "none"})
