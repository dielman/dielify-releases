"""/api/podcasts/*: podcast shows and episodes (1.1, Josh 30 Nov 2026). See podcasts.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import podcasts
from . import settings as settings_mod
from .custom_api import CONTENT_TYPES, Session, _queue, media_session, session, youtube
from .yt_adapter import YTItem

router = APIRouter(prefix="/api/podcasts", tags=["podcasts"])


class Show(BaseModel):
    id: str = Field(description="YouTube Music podcast id (PL...)")
    title: str
    author: str | None = None
    description: str | None = None
    thumbnail: str | None = None
    subscribed: bool = False
    downloaded: int = Field(0, description="Episodes of it on the PC")


class ShowList(BaseModel):
    shows: list[Show]


class Episode(BaseModel):
    id: str = Field(description="The episode's video id")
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


class ProgressOut(BaseModel):
    position_s: float
    duration_s: float | None
    played: bool


def _stream_url(episode_id: str) -> str:
    return f"/api/podcasts/episodes/{episode_id}/stream"


@router.get("", response_model=ShowList)
def my_shows(s: Session = Depends(session)) -> ShowList:
    """The shows you follow (taken from YouTube Music every 15 minutes, both ways like playlists)."""
    try:
        podcasts.sync(s.lib.profile, youtube.call)
    except HTTPException:
        pass  # YouTube unreachable / offline: the list Dielify has
    return ShowList(shows=[Show(id=r["id"], title=r["title"], author=r["author"], description=r["description"],
                                thumbnail=r["thumbnail"], subscribed=True, downloaded=r["downloaded"])
                           for r in podcasts.subscribed(s.lib.profile)])


class NewEpisode(BaseModel):
    episode: Episode
    show: Show


class NewEpisodes(BaseModel):
    episodes: list[NewEpisode]
    count: int


@router.get("/new", response_model=NewEpisodes)
def new_episodes(s: Session = Depends(session)) -> NewEpisodes:
    """Episodes of your shows you haven't started, from the last two weeks (newest first)."""
    rows = podcasts.new_episodes(s.lib.profile)
    have = podcasts.downloaded([r["id"] for r in rows], s.lib.store)
    out = [NewEpisode(
        episode=Episode(id=r["id"], show_id=r["show_id"], title=r["title"], description=r["description"],
                        date=r["published"], duration_s=r["duration_s"], thumbnail=r["thumbnail"],
                        downloaded=r["id"] in have, stream_url=_stream_url(r["id"])),
        show=Show(id=r["show_id"], title=r["show_title"], author=r["show_author"], thumbnail=r["show_thumbnail"],
                  subscribed=True)) for r in rows]
    return NewEpisodes(episodes=out, count=len(out))


@router.get("/search", response_model=ShowList)
def search_shows(q: str = Query(min_length=1, max_length=200), s: Session = Depends(session)) -> ShowList:
    items = youtube.call(s.user.profile, "search_podcasts", q.strip(), 20)
    return ShowList(shows=[Show(id=i.id, title=i.title, author=i.subtitle, thumbnail=i.thumbnail,
                                subscribed=podcasts.is_subscribed(s.lib.profile, i.id)) for i in items])


@router.get("/{show_id}", response_model=ShowPage)
def show_page(show_id: str, s: Session = Depends(session)) -> ShowPage:
    """A show and its newest episodes (newest first), marked when they're on the PC."""
    show = youtube.call(s.user.profile, "podcast", show_id, 100)
    podcasts.remember_show(show)
    have = podcasts.downloaded([e["video_id"] for e in show["episodes"]], s.lib.store)
    where = podcasts.progress(s.lib.profile, [e["video_id"] for e in show["episodes"]])
    return ShowPage(
        show=Show(id=show["id"], title=show["title"], author=show["author"], description=show["description"],
                  thumbnail=show["thumbnail"], subscribed=podcasts.is_subscribed(s.lib.profile, show["id"]),
                  downloaded=len(have)),
        episodes=[Episode(id=e["video_id"], show_id=show["id"], title=e["title"], description=e["description"],
                          date=e["date"], duration_s=e["duration_s"], thumbnail=e["thumbnail"],
                          downloaded=e["video_id"] in have, stream_url=_stream_url(e["video_id"]),
                          position_s=(where.get(e["video_id"]) or {}).get("position_s") or 0,
                          played=(where.get(e["video_id"]) or {}).get("played") or False)
                  for e in show["episodes"]])


@router.put("/{show_id}/subscription", response_model=Show)
def set_subscription(show_id: str, body: Subscription, request: Request, s: Session = Depends(session)) -> Show:
    """Follow or stop following a show (also on YouTube Music, except for kids accounts). Following one gets its
    newest episodes soon."""
    row = podcasts.show_row(show_id)
    show = dict(row) if row else youtube.call(s.user.profile, "podcast", show_id, 20)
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
        show = youtube.call(s.user.profile, "podcast", body.show_id, 100)
        podcasts.remember_show(show)
        e = podcasts.episode_row(episode_id)
        if e is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That episode isn't in the show any more")
    if podcasts.file_of(episode_id, s.lib.profile):
        return {"already": True}
    from .downloads import EPISODE
    jobs = _queue(request).enqueue(s.lib.profile, [YTItem("video", episode_id, e["title"], [e.get("show_author") or ""],
                                                         e.get("show_title"))],
                                   EPISODE, e.get("show_title") or "Podcast", s.user.name)
    return {"already": False, "download_id": jobs[0]["id"] if jobs else None}


@router.get("/episodes/{episode_id}/stream", responses={200: {"content": {"audio/*": {}}}})
def stream_episode(episode_id: str, request: Request, s: Session = Depends(media_session)) -> Response:
    """Play an episode: from the PC if it's downloaded, else streamed through the PC (nothing is downloaded)."""
    from . import ytstream
    if not ytstream.VIDEO_ID.match(episode_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not an episode id")
    path = podcasts.file_of(episode_id, s.lib.profile)
    if path is not None:
        return FileResponse(path, media_type=CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"))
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
