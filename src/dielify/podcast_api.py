"""/api/podcasts/*: podcast shows and episodes (1.1, Josh 30 Nov 2026). See podcasts.py."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import podcasts
from . import settings as settings_mod
from .custom_api import CONTENT_TYPES, Session, _kid_controls, _queue, _quiet, media_session, session, youtube
from .yt_adapter import YTItem

router = APIRouter(prefix="/api/podcasts", tags=["podcasts"])


class Show(BaseModel):
    id: str = Field(description="YouTube Music podcast id (PL...), or rss-... for a show added by its RSS link")
    title: str
    author: str | None = None
    description: str | None = None
    thumbnail: str | None = None
    subscribed: bool = False
    downloaded: int = Field(0, description="Episodes of it on the PC")
    new_count: int = Field(0, description="New episodes you haven't started (your shows only)")
    latest_at: float | None = Field(None, description="When Dielify last saw a new episode of it")


class ShowList(BaseModel):
    shows: list[Show]


class Episode(BaseModel):
    id: str = Field(description="The episode's video id (rss-... for an RSS show's episode)")
    show_id: str
    title: str
    description: str | None = None
    date: str | None = Field(None, description="As YouTube Music words it (e.g. 'Nov 28, 2026'); may be missing")
    duration_s: int | None = None
    thumbnail: str | None = None
    downloaded: bool = False
    stream_url: str
    position_s: float = Field(0, description="Where you stopped (0: from the start)")
    played: bool = Field(False, description="Heard to the end, or marked played")
    published_at: float | None = Field(None, description="When it came out (Unix time; apps show how long ago)")


class ShowPage(BaseModel):
    show: Show
    episodes: list[Episode]


class Subscription(BaseModel):
    subscribed: bool


class EpisodeDownload(BaseModel):
    show_id: str


class Progress(BaseModel):
    position_s: float = Field(0, ge=0, le=100_000)
    duration_s: float | None = Field(None, ge=0, le=100_000)
    played: bool | None = Field(None, description="Mark played / not played by hand (otherwise worked out)")


class ShowListening(BaseModel):
    id: str
    title: str
    thumbnail: str | None = None
    seconds: int


class DayListening(BaseModel):
    day: str
    seconds: int


class PodcastStats(BaseModel):
    total_s: int
    week_s: int = Field(description="The last 7 days")
    month_s: int = Field(description="The last 30 days")
    days: list[DayListening]
    shows: list[ShowListening] = Field(description="Shows you listened to most")
    finished: int = Field(description="Episodes you've finished")


class RssLink(BaseModel):
    url: str = Field(min_length=4, max_length=2000, description="The podcast's RSS feed address")


class ProgressOut(BaseModel):
    position_s: float
    duration_s: float | None
    played: bool


# --- kids accounts (step 5, Josh 30 Nov: the same rules as music) ----------------------------------------
# Search off = no podcast search; blocked artists = shows by them; the word check = show and episode titles;
# approvals and daily limits apply to episode downloads (the download queue); quiet hours = no episodes.
# YouTube Music gives podcasts no explicit / clean mark, so episodes count as not explicit (the music rule
# "not checked yet = hidden" would hide every podcast).

def _filter(s: Session):
    if not s.kid:
        return None
    from . import kids
    return kids.KidFilter(s.lib.profile)


def _show_ok(f, title: str, author: str | None) -> bool:
    return f is None or f.why_not(None, title or "", [author] if author else []) is None


def _episode_ok(f, e_id: str, title: str, author: str | None, explicit=False) -> bool:
    """RSS episodes carry the feed's own explicit mark; YouTube Music's carry none (not explicit)."""
    return f is None or f.why_not(e_id, title or "", [author] if author else [], explicit=bool(explicit)) is None


EPISODE_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")


def _stream_url(episode_id: str) -> str:
    return f"/api/podcasts/episodes/{episode_id}/stream"


@router.get("", response_model=ShowList)
def my_shows(s: Session = Depends(session)) -> ShowList:
    """The shows you follow (taken from YouTube Music every 15 minutes, both ways like playlists)."""
    try:
        podcasts.sync(s.lib.profile, youtube.call)
    except HTTPException:
        pass  # YouTube unreachable / offline: the list Dielify has
    f = _filter(s)
    return ShowList(shows=[Show(id=r["id"], title=r["title"], author=r["author"], description=r["description"],
                                thumbnail=r["thumbnail"], subscribed=True, downloaded=r["downloaded"])
                           for r in podcasts.subscribed(s.lib.profile) if _show_ok(f, r["title"], r["author"])])


class NewEpisode(BaseModel):
    episode: Episode
    show: Show


class NewEpisodes(BaseModel):
    episodes: list[NewEpisode]
    count: int


@router.get("/new", response_model=NewEpisodes)
def new_episodes(s: Session = Depends(session)) -> NewEpisodes:
    """Episodes of your shows you haven't started, from the last two weeks (newest first)."""
    f = _filter(s)
    rows = [r for r in podcasts.new_episodes(s.lib.profile) if _show_ok(f, r["show_title"], r["show_author"])
            and _episode_ok(f, r["id"], r["title"], r["show_author"], r.get("explicit"))]
    have = podcasts.downloaded([r["id"] for r in rows], s.lib.store)
    out = [NewEpisode(
        episode=Episode(id=r["id"], show_id=r["show_id"], title=r["title"], description=r["description"],
                        date=r["published"], duration_s=r["duration_s"], thumbnail=r["thumbnail"],
                        downloaded=r["id"] in have, stream_url=_stream_url(r["id"]), published_at=r.get("published_at")),
        show=Show(id=r["show_id"], title=r["show_title"], author=r["show_author"], thumbnail=r["show_thumbnail"],
                  subscribed=True)) for r in rows]
    return NewEpisodes(episodes=out, count=len(out))


class PodcastHome(BaseModel):
    continue_listening: list[NewEpisode] = Field(description="Episodes you started, the last one heard first")
    new: list[NewEpisode] = Field(description="New episodes of your shows (as /new)")
    shows: list[Show] = Field(description="Your shows, the one with the newest episode first")


def _ep(r: dict, have, position: float = 0) -> Episode:
    return Episode(id=r["id"], show_id=r["show_id"], title=r["title"], description=r["description"], date=r["published"],
                   duration_s=r["duration_s"] or (int(r["heard_duration"]) if r.get("heard_duration") else None),
                   thumbnail=r["thumbnail"], downloaded=r["id"] in have, stream_url=_stream_url(r["id"]),
                   position_s=position, published_at=r.get("published_at"))


def _ep_show(r: dict, subscribed: bool) -> Show:
    return Show(id=r["show_id"], title=r["show_title"], author=r["show_author"], thumbnail=r["show_thumbnail"],
                subscribed=subscribed)


@router.get("/home", response_model=PodcastHome)
def podcast_home(s: Session = Depends(session)) -> PodcastHome:
    """Everything the Podcasts tab opens with, in one call: carry on listening, new episodes, your shows."""
    try:
        podcasts.sync(s.lib.profile, youtube.call)
    except HTTPException:
        pass
    f = _filter(s)
    ok = lambda r: _show_ok(f, r["show_title"], r["show_author"]) and _episode_ok(f, r["id"], r["title"], r["show_author"], r.get("explicit"))  # noqa: E731
    started = [r for r in podcasts.in_progress(s.lib.profile) if ok(r)]
    fresh = [r for r in podcasts.new_episodes(s.lib.profile) if ok(r)]
    have = podcasts.downloaded([r["id"] for r in started + fresh], s.lib.store)
    mine = {r["id"] for r in podcasts.subscribed(s.lib.profile)}
    counts = podcasts.show_counts(s.lib.profile)
    shows = [Show(id=r["id"], title=r["title"], author=r["author"], description=r["description"], thumbnail=r["thumbnail"],
                  subscribed=True, downloaded=r["downloaded"], new_count=(counts.get(r["id"]) or {}).get("fresh", 0),
                  latest_at=(counts.get(r["id"]) or {}).get("latest") or None)
             for r in podcasts.subscribed(s.lib.profile) if _show_ok(f, r["title"], r["author"])]
    shows.sort(key=lambda x: -(x.latest_at or 0))
    return PodcastHome(
        continue_listening=[NewEpisode(episode=_ep(r, have, r["position_s"]), show=_ep_show(r, r["show_id"] in mine)) for r in started],
        new=[NewEpisode(episode=_ep(r, have), show=_ep_show(r, True)) for r in fresh], shows=shows)


class LaterIn(BaseModel):
    later: bool


@router.get("/later", response_model=list[NewEpisode])
def episodes_for_later(s: Session = Depends(session)) -> list[NewEpisode]:
    """Your Episodes for later (for parents the same list as on YouTube Music)."""
    try:
        podcasts.sync_later(s.lib.profile, youtube.call)
    except Exception:  # noqa: BLE001 - YouTube busy / signed out: the list Dielify has
        pass
    f = _filter(s)
    rows = [r for r in podcasts.later(s.lib.profile)
            if _show_ok(f, r["show_title"] or "", r["show_author"]) and _episode_ok(f, r["id"], r["title"], r["show_author"], r.get("explicit"))]
    have = podcasts.downloaded([r["id"] for r in rows], s.lib.store)
    pos = podcasts.progress(s.lib.profile, [r["id"] for r in rows])
    mine = {r["id"] for r in podcasts.subscribed(s.lib.profile)}
    return [NewEpisode(episode=_ep(r, have, (pos.get(r["id"]) or {}).get("position_s", 0)), show=_ep_show(r, r["show_id"] in mine))
            for r in rows]


@router.put("/episodes/{episode_id}/later", status_code=204)
def save_for_later(episode_id: str, body: LaterIn, s: Session = Depends(session)) -> Response:
    """Save an episode for later, or take it off the list."""
    if podcasts.episode_row(episode_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dielify doesn't know that episode")
    podcasts.set_later(s.lib.profile, episode_id, body.later, youtube.call)
    return Response(status_code=204)


@router.get("/stats", response_model=PodcastStats)
def podcast_stats(s: Session = Depends(session)) -> PodcastStats:
    """Your podcast listening (kept apart from music stats, like audiobooks)."""
    f = _filter(s)
    return PodcastStats(**podcasts.listening_stats(s.lib.profile, lambda title, author: _show_ok(f, title, author)))


@router.get("/search", response_model=ShowList)
def search_shows(q: str = Query(min_length=1, max_length=200), s: Session = Depends(session)) -> ShowList:
    c = _kid_controls(s)
    if c and not c.youtube_search:
        return ShowList(shows=[])  # a parent turned search off for this account
    items = youtube.call(s.user.profile, "search_podcasts", q.strip(), 20)
    f = _filter(s)
    return ShowList(shows=[Show(id=i.id, title=i.title, author=i.subtitle, thumbnail=i.thumbnail,
                                subscribed=podcasts.is_subscribed(s.lib.profile, i.id))
                           for i in items if _show_ok(f, i.title, None)])


@router.post("/rss", response_model=Show)
def follow_rss(body: RssLink, request: Request, s: Session = Depends(session)) -> Show:
    """Follow any podcast by its RSS feed link. Its episodes are the show's own audio files, downloaded straight
    from the show's host (not through YouTube). Only internet addresses (not this PC or the home network)."""
    from . import rss
    c = _kid_controls(s)
    if c and not c.youtube_search:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in your account")
    try:
        show = rss.fetch(body.url)
    except rss.FeedError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    except Exception as e:  # noqa: BLE001 - network trouble
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't read that podcast feed. Try again in a moment.") from e
    if not _show_ok(_filter(s), show["title"], show.get("author")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in your account")
    podcasts.remember_show(show)
    podcasts.subscribe(s.lib.profile, show, True, youtube.call)
    if getattr(request.app.state, "podcasts", None) is not None:
        request.app.state.podcasts.kick()
    return Show(id=show["id"], title=show["title"], author=show.get("author"), description=show.get("description"),
                thumbnail=show.get("thumbnail"), subscribed=True)


@router.get("/{show_id}", response_model=ShowPage)
def show_page(show_id: str, s: Session = Depends(session)) -> ShowPage:
    """A show and its newest episodes (newest first), marked when they're on the PC."""
    try:
        show = podcasts.load_show(show_id, youtube.call, s.user.profile, 100)
    except ValueError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Podcast not found") from e
    f = _filter(s)
    if not _show_ok(f, show["title"], show["author"]):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in your account")
    show = {**show, "episodes": [e for e in show["episodes"]
                                 if _episode_ok(f, e["video_id"], e["title"], show["author"], e.get("explicit"))]}
    have = podcasts.downloaded([e["video_id"] for e in show["episodes"]], s.lib.store)
    where = podcasts.progress(s.lib.profile, [e["video_id"] for e in show["episodes"]])
    when = podcasts.release_times([e["video_id"] for e in show["episodes"]])   # as first worked out (stays put)
    return ShowPage(
        show=Show(id=show["id"], title=show["title"], author=show["author"], description=show["description"],
                  thumbnail=show["thumbnail"], subscribed=podcasts.is_subscribed(s.lib.profile, show["id"]),
                  downloaded=len(have)),
        episodes=[Episode(id=e["video_id"], show_id=show["id"], title=e["title"], description=e["description"],
                          date=e["date"], duration_s=e["duration_s"], thumbnail=e["thumbnail"],
                          downloaded=e["video_id"] in have, stream_url=_stream_url(e["video_id"]),
                          position_s=(where.get(e["video_id"]) or {}).get("position_s") or 0,
                          played=(where.get(e["video_id"]) or {}).get("played") or False,
                          published_at=when.get(e["video_id"]) or e.get("published_at"))
                  for e in show["episodes"]])


@router.put("/{show_id}/subscription", response_model=Show)
def set_subscription(show_id: str, body: Subscription, request: Request, s: Session = Depends(session)) -> Show:
    """Follow or stop following a show (also on YouTube Music, except for kids accounts). Following one gets its
    newest episodes soon."""
    row = podcasts.show_row(show_id)
    if row is None and podcasts.is_rss(show_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Podcast not found")
    show = dict(row) if row else youtube.call(s.user.profile, "podcast", show_id, 20)
    if body.subscribed and not _show_ok(_filter(s), show["title"], show.get("author")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in your account")
    podcasts.subscribe(s.lib.profile, show, body.subscribed, youtube.call)
    if body.subscribed and getattr(request.app.state, "podcasts", None) is not None:
        request.app.state.podcasts.kick()
    return Show(id=show["id"], title=show["title"], author=show.get("author"), description=show.get("description"),
                thumbnail=show.get("thumbnail"), subscribed=body.subscribed)


@router.put("/episodes/{episode_id}/progress", response_model=ProgressOut)
def set_progress(episode_id: str, body: Progress, s: Session = Depends(session)) -> ProgressOut:
    """Where you are in an episode (players send it every few seconds and when they pause), or mark it played /
    not played. The same place on every device."""
    r = podcasts.save_progress(s.lib.profile, episode_id, body.position_s, body.duration_s, body.played)
    return ProgressOut(**r)


@router.post("/episodes/{episode_id}/download", status_code=202)
def download_episode(episode_id: str, body: EpisodeDownload, request: Request, s: Session = Depends(session)) -> dict:
    """Keep an episode on the PC (Podcasts/<show>/). It shows in Downloads like a song."""
    e = podcasts.episode_row(episode_id)
    if e is None:
        try:
            podcasts.load_show(body.show_id, youtube.call, s.user.profile, 100, fresh=True)
        except ValueError as ex:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Podcast not found") from ex
        e = podcasts.episode_row(episode_id)
        if e is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That episode isn't in the show any more")
    f = _filter(s)
    if not (_show_ok(f, e.get("show_title") or "", e.get("show_author"))
            and _episode_ok(f, episode_id, e["title"], e.get("show_author"), e.get("explicit"))):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in your account")
    if podcasts.file_of(episode_id, s.lib.profile):
        return {"already": True}
    from .downloads import EPISODE
    jobs = _queue(request).enqueue(s.lib.profile, [YTItem("video", episode_id, e["title"], [e.get("show_author") or ""],
                                                         e.get("show_title"), explicit=bool(e.get("explicit")))],
                                   EPISODE, e.get("show_title") or "Podcast", s.user.name)
    return {"already": False, "download_id": jobs[0]["id"] if jobs else None}


@router.get("/episodes/{episode_id}/stream", responses={200: {"content": {"audio/*": {}}}})
def stream_episode(episode_id: str, request: Request, s: Session = Depends(media_session)) -> Response:
    """Play an episode: from the PC if it's downloaded, else streamed through the PC (nothing is downloaded)."""
    from . import ytstream
    if not EPISODE_ID.match(episode_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not an episode id")
    e = podcasts.episode_row(episode_id)
    if s.kid:  # quiet hours, and what a parent blocked
        _quiet(s)
        f = _filter(s)
        if e is None or not (_show_ok(f, e.get("show_title") or "", e.get("show_author"))
                             and _episode_ok(f, episode_id, e["title"], e.get("show_author"), e.get("explicit"))):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in your account")
    path = podcasts.file_of(episode_id, s.lib.profile)
    if path is not None:
        return FileResponse(path, media_type=CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"))
    if e is not None and e.get("audio_url"):  # an RSS episode: relayed from the show's own host
        from . import rss
        hdr = {"Range": request.headers["range"]} if request.headers.get("range") else None
        try:
            upstream = rss.open_url(e["audio_url"], hdr)
        except rss.FeedError as ex:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(ex)) from ex
        except ytstream.requests.RequestException as ex:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                                "Couldn't reach the podcast's host. Try again in a moment.") from ex
        if upstream.status_code not in (200, 206):
            upstream.close()
            raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                                f"The podcast's host wouldn't send this episode (error {upstream.status_code})")
        code, headers, body = ytstream.relay(upstream)
        return StreamingResponse(body, status_code=code, media_type=e.get("mime") or "audio/mpeg", headers=headers)
    if not ytstream.VIDEO_ID.match(episode_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Episode not found")
    cfg = settings_mod.load()
    resolve = lambda: youtube.call(s.user.profile, "stream_info", episode_id, cfg.quality, cfg.preferred_format)  # noqa: E731
    info = ytstream.cache.get(s.user.profile, episode_id, resolve)
    range_header = request.headers.get("range")
    try:
        upstream = ytstream.open_upstream(info, range_header)
        if upstream.status_code in (403, 410):
            upstream.close()
            info = ytstream.cache.get(s.user.profile, episode_id, resolve, fresh=True)
            upstream = ytstream.open_upstream(info, range_header)
    except ytstream.requests.RequestException as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach YouTube. Try again in a moment.") from e
    if upstream.status_code not in (200, 206):
        upstream.close()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"YouTube wouldn't send this episode right now (error "
                                                         f"{upstream.status_code}). Try again in a moment.")
    code, headers, body = ytstream.relay(upstream)
    return StreamingResponse(body, status_code=code, media_type=info.mime, headers=headers)
