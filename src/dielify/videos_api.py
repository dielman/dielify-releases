"""/api/videos: music videos (Josh, 1 Dec 2026: "stream them, don't save"). Nothing is ever downloaded or kept.

A YouTube video's picture (H.264 up to 1080p) and sound (AAC) come separately. The PC looks them up with the
household's sign-in (yt_adapter.video_streams) and relays each with seeking (picture / sound): phones and TVs play
the two together. The PC's own window can't, so /watch joins them with FFmpeg as they arrive (copied, never
re-encoded; a seek starts it again from there). Videos are never music plays, never downloaded.

Kids: a video passes the same rules as a song (explicit marks, blocked artists, words), and never in quiet hours.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import ytstream
from .custom_api import Item, Session, _items, _kid_filter, _limit, _quiet, media_session, session, youtube
from .yt_adapter import VideoStreams, YTItem

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/videos", tags=["videos"])
VIDEO_ID = ytstream.VIDEO_ID
TTL_S = 30 * 60
MAX_JOINS = 4          # PC windows joining picture + sound at once (each is one FFmpeg)


class VideoInfo(BaseModel):
    id: str
    title: str
    artist: str | None = None
    duration_s: int | None = None
    width: int | None = None
    height: int | None = None
    thumbnail: str | None = None
    picture_url: str = Field(description="The picture alone (seekable): play it together with sound_url")
    sound_url: str = Field(description="The sound alone (seekable)")
    watch_url: str = Field(description="Picture and sound joined (for players that can't join two; add ?t=seconds "
                                       "to start later: this one can't seek)")


class VideoFor(BaseModel):
    video: Item | None = Field(None, description="The song's official music video, if it has one")


_cache: dict[tuple[str, str], VideoStreams] = {}
_cache_lock = threading.Lock()
_found: dict[str, tuple[float, YTItem | None]] = {}
_joins = threading.BoundedSemaphore(MAX_JOINS)


def _streams(s: Session, video_id: str, fresh: bool = False) -> VideoStreams:
    if not VIDEO_ID.match(video_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a YouTube video id")
    key = (s.user.profile, video_id)
    with _cache_lock:
        hit = _cache.get(key)
        if hit and not fresh and time.time() - hit.fetched_at < TTL_S:
            return hit
    _limit(s, "stream")
    vs = youtube.call(s.user.profile, "video_streams", video_id)
    with _cache_lock:
        _cache[key] = vs
        for k in [k for k, v in _cache.items() if time.time() - v.fetched_at > TTL_S]:
            del _cache[k]
    return vs


def _allowed(s: Session, vs: VideoStreams) -> None:
    if not s.kid:
        return
    _quiet(s)
    reason = _kid_filter(s.lib, lookups=1).why_not(vs.video_id, vs.title, [vs.artist] if vs.artist else [])
    if reason:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Not available in your account ({reason})")


@router.get("/for/{video_id}", response_model=VideoFor)
def video_for(video_id: str, title: str = Query(max_length=300), artist: str = Query("", max_length=300),
              duration_s: int | None = Query(None, ge=0, le=36000), s: Session = Depends(session)) -> VideoFor:
    """A song's official music video (the song is given by its YouTube id, title and artist)."""
    if not VIDEO_ID.match(video_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a YouTube video id")
    hit = _found.get(video_id)
    if hit and time.time() - hit[0] < 24 * 3600:
        found = hit[1]
    else:
        _limit(s, "search")
        found = youtube.call(s.user.profile, "video_for", video_id, title, artist, duration_s)
        _found[video_id] = (time.time(), found)
    if found is None:
        return VideoFor()
    shown = _items([found], s.lib)
    return VideoFor(video=shown[0] if shown else None)


@router.get("/{video_id}", response_model=VideoInfo)
def video(video_id: str, s: Session = Depends(session)) -> VideoInfo:
    if s.kid:
        _quiet(s)
    try:
        vs = _streams(s, video_id)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - YouTube said no: say so plainly
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Couldn't get this video from YouTube: {e}") from e
    _allowed(s, vs)
    base = f"/api/videos/{video_id}"
    return VideoInfo(id=video_id, title=vs.title, artist=vs.artist, duration_s=vs.duration_s, width=vs.width,
                     height=vs.height, thumbnail=vs.thumbnail, picture_url=f"{base}/picture", sound_url=f"{base}/sound",
                     watch_url=f"{base}/watch")


def _relay(s: Session, request: Request, video_id: str, part: str) -> Response:
    vs = _streams(s, video_id)
    _allowed(s, vs)
    rng = request.headers.get("range")
    try:
        info = vs.picture if part == "picture" else vs.sound
        upstream = ytstream.open_upstream(info, rng)
        if upstream.status_code in (403, 410):   # the address ran out: ask YouTube again, once
            upstream.close()
            vs = _streams(s, video_id, fresh=True)
            info = vs.picture if part == "picture" else vs.sound
            upstream = ytstream.open_upstream(info, rng)
    except ytstream.requests.RequestException as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach YouTube. Try again in a moment.") from e
    if upstream.status_code not in (200, 206):
        upstream.close()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"YouTube wouldn't send this video (error {upstream.status_code})")
    code, headers, body = ytstream.relay(upstream)
    return StreamingResponse(body, status_code=code, media_type=info.mime, headers=headers)


@router.get("/{video_id}/picture", responses={200: {"content": {"video/mp4": {}}}})
def picture(video_id: str, request: Request, s: Session = Depends(media_session)) -> Response:
    return _relay(s, request, video_id, "picture")


@router.get("/{video_id}/sound", responses={200: {"content": {"audio/mp4": {}}}})
def sound(video_id: str, request: Request, s: Session = Depends(media_session)) -> Response:
    return _relay(s, request, video_id, "sound")


def _ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


@router.get("/{video_id}/watch", responses={200: {"content": {"video/mp4": {}}}})
def watch(video_id: str, t: float = Query(0, ge=0, le=36000), s: Session = Depends(media_session)) -> Response:
    """Picture and sound joined into one MP4 as they arrive (for the PC window). Starts at t seconds."""
    vs = _streams(s, video_id)
    _allowed(s, vs)
    exe = _ffmpeg()
    if not exe:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "FFmpeg is missing (reinstall Dielify)")
    if not _joins.acquire(blocking=False):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many videos are playing on this PC at once")
    wait = max(vs.picture.available_at, vs.sound.available_at) - time.time()
    if wait > 0:   # YouTube refuses a fresh address for a few seconds
        time.sleep(min(wait, 15))

    def hdr(info) -> str:
        return "".join(f"{k}: {v}\r\n" for k, v in info.headers.items() if re.fullmatch(r"[A-Za-z0-9-]+", k))
    args = [exe, "-hide_banner", "-loglevel", "error"]
    if t > 0:
        args += ["-ss", f"{t:.2f}"]
    args += ["-headers", hdr(vs.picture), "-i", vs.picture.url]
    if t > 0:
        args += ["-ss", f"{t:.2f}"]
    args += ["-headers", hdr(vs.sound), "-i", vs.sound.url, "-map", "0:v:0", "-map", "1:a:0", "-c", "copy",
             "-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "pipe:1"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=flags)
    except OSError as e:
        _joins.release()
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Couldn't start FFmpeg: {e}") from e

    def body():
        try:
            while True:
                chunk = proc.stdout.read1(64 * 1024) if hasattr(proc.stdout, "read1") else proc.stdout.read(64 * 1024)
                if not chunk:
                    return
                yield chunk
        finally:
            proc.kill()
            try:
                proc.wait(timeout=5)
            finally:
                _joins.release()
    return StreamingResponse(body(), media_type="video/mp4", headers={"Cache-Control": "no-store"})
