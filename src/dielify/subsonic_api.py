"""Subsonic / OpenSubsonic API, so Symfonium, Ultrasonic and DSub can use the library.

Every call is /rest/<method> (optionally with ".view"), GET or form POST, and
answers in XML by default or JSON with f=json. Errors are HTTP 200 with
status="failed", as the protocol expects.

IDs are typed strings: "ar-1" artist, "al-2" album, "tr-3" track. Cover-art IDs use
the same forms.
"""

from __future__ import annotations

import io
import logging
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qsl

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import __version__, auth, playlists
from . import settings as settings_mod
from .library import CONTENT_TYPES, Library, library_for
from .tagging import read_cover

log = logging.getLogger(__name__)

API_VERSION = "1.16.1"
XMLNS = "http://subsonic.org/restapi"

# Subsonic error codes
MISSING_PARAM, WRONG_LOGIN, NOT_AUTHORIZED, NOT_FOUND, GENERIC = 10, 40, 50, 70, 0


class ApiError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# --- request context -----------------------------------------------------------

class Params:
    """Query string + form body, with repeated keys kept (id=1&id=2)."""

    def __init__(self, pairs: list[tuple[str, str]]):
        self.pairs = pairs

    def get(self, name: str, default: str | None = None) -> str | None:
        return next((v for k, v in self.pairs if k == name), default)

    def all(self, name: str) -> list[str]:
        return [v for k, v in self.pairs if k == name]

    def need(self, name: str) -> str:
        value = self.get(name)
        if value is None or value == "":
            raise ApiError(MISSING_PARAM, f"Required parameter is missing: {name}")
        return value

    def int(self, name: str, default: int, lo: int = 0, hi: int = 10_000) -> int:
        try:
            return max(lo, min(hi, int(self.get(name, default))))
        except (TypeError, ValueError):
            return default

    def flag(self, name: str, default: bool) -> bool:
        value = self.get(name)
        return default if value is None else value.lower() == "true"


class Ctx:
    def __init__(self, params: Params, user: auth.ServerUser | None, lib: Library | None):
        self.p, self.user, self.lib = params, user, lib


def parse_id(text: str, *kinds: str) -> tuple[str, int]:
    """'al-12' -> ('al', 12). Bare numbers are treated as tracks."""
    kind, _, num = text.rpartition("-")
    kind = kind or "tr"
    if kind not in kinds or not num.isdigit():
        raise ApiError(NOT_FOUND, f"Not found: {text}")
    return kind, int(num)


# --- response building ---------------------------------------------------------

def _iso(ts: float | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


def song(t) -> dict:
    ext = "." + t["suffix"]
    return _clean({
        "id": f"tr-{t['id']}", "parent": f"al-{t['album_id']}", "isDir": False,
        "title": t["title"], "album": t["album"], "artist": t["artist"],
        "track": t["track_no"], "year": t["year"],
        "coverArt": f"tr-{t['id']}" if t["has_cover"] else None,
        "size": t["size"], "contentType": CONTENT_TYPES.get(ext, "application/octet-stream"),
        "suffix": t["suffix"], "duration": t["duration_s"], "bitRate": t["bitrate_kbps"],
        "path": t["relpath"], "albumId": f"al-{t['album_id']}", "artistId": f"ar-{t['artist_id']}",
        "type": "music", "mediaType": "song", "isVideo": False,
        "playCount": t["play_count"], "played": _iso(t["last_played"]),
        "created": _iso(t["created_at"]), "starred": _iso(t["starred_at"]),
    })


def album(a) -> dict:
    return _clean({
        "id": f"al-{a['id']}", "name": a["name"], "artist": a["artist"],
        "artistId": f"ar-{a['artist_id']}",
        "coverArt": f"al-{a['id']}" if a["cover_track_id"] else None,
        "songCount": a["song_count"], "duration": a["duration"], "year": a["year"],
        "playCount": a["play_count"], "played": _iso(a["last_played"]),
        "created": _iso(a["created_at"]), "starred": _iso(a["starred_at"]),
        # child-style fields, for the older getAlbumList / getMusicDirectory callers
        "parent": f"ar-{a['artist_id']}", "isDir": True, "title": a["name"], "album": a["name"],
    })


def artist(r) -> dict:
    return _clean({
        "id": f"ar-{r['id']}", "name": r["name"], "albumCount": r["album_count"],
        "coverArt": f"ar-{r['id']}" if r["first_album_id"] else None,
        "starred": _iso(r["starred_at"]),
    })


def _index(artists) -> list[dict]:
    groups: dict[str, list] = {}
    for r in artists:
        first = r["name"][:1].upper()
        groups.setdefault(first if first.isalpha() else "#", []).append(artist(r))
    return [{"name": k, "artist": v} for k, v in sorted(groups.items())]


def _xml_value(v) -> str:
    return ("true" if v else "false") if isinstance(v, bool) else str(v)


def _to_xml(parent: ET.Element, name: str, value) -> None:
    if isinstance(value, list):
        for item in value:
            _to_xml(parent, name, item)
    elif isinstance(value, dict):
        el = ET.SubElement(parent, name)
        for k, v in value.items():
            if isinstance(v, (dict, list)):
                _to_xml(el, k, v)
            elif v is not None:
                el.set(k, _xml_value(v))
    else:  # list of scalars, e.g. user.folder
        ET.SubElement(parent, name).text = _xml_value(value)


def render(params: Params, payload: dict, status: str = "ok") -> Response:
    envelope = {"status": status, "version": API_VERSION, "type": "dielify",
                "serverVersion": __version__, "openSubsonic": True, **payload}
    if params.get("f", "xml").startswith("json"):
        return JSONResponse({"subsonic-response": envelope})
    root = ET.Element("subsonic-response", {"xmlns": XMLNS})
    for k, v in envelope.items():
        if isinstance(v, (dict, list)):
            _to_xml(root, k, v)
        else:
            root.set(k, _xml_value(v))
    body = b'<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(root, encoding="utf-8")
    return Response(body, media_type="text/xml; charset=utf-8")


def error(params: Params, code: int, message: str) -> Response:
    return render(params, {"error": {"code": code, "message": message}}, status="failed")


# --- handlers ------------------------------------------------------------------

Handler = Callable[[Ctx], "dict | Response"]
HANDLERS: dict[str, Handler] = {}
PUBLIC = {"getOpenSubsonicExtensions"}  # the spec requires this one without login


def api(*names: str):
    def register(fn: Handler) -> Handler:
        for n in names:
            HANDLERS[n] = fn
        return fn
    return register


def _empty(name: str, payload: dict):
    HANDLERS[name] = lambda ctx: payload


# Features later phases may fill in; until then clients get valid empty answers.
for _name, _payload in {
    "getGenres": {"genres": {"genre": []}},
    "getNowPlaying": {"nowPlaying": {"entry": []}},
    "getAlbumInfo": {"albumInfo": {}},
    "getAlbumInfo2": {"albumInfo": {}},
    "getSimilarSongs": {"similarSongs": {"song": []}},
    "getSimilarSongs2": {"similarSongs2": {"song": []}},
    "getTopSongs": {"topSongs": {"song": []}},
    "getSongsByGenre": {"songsByGenre": {"song": []}},
    "getLyrics": {"lyrics": {}},
    "getLyricsBySongId": {"lyricsList": {"structuredLyrics": []}},
    "getInternetRadioStations": {"internetRadioStations": {"internetRadioStation": []}},
    "getPodcasts": {"podcasts": {"channel": []}},
    "getNewestPodcasts": {"newestPodcasts": {"episode": []}},
    "getBookmarks": {"bookmarks": {"bookmark": []}},
    "getShares": {"shares": {"share": []}},
    "getVideos": {"videos": {"video": []}},
    "getPlayQueue": {},
    "savePlayQueue": {},
}.items():
    _empty(_name, _payload)


@api("ping")
def ping(ctx: Ctx) -> dict:
    return {}


@api("getLicense")
def get_license(ctx: Ctx) -> dict:
    return {"license": {"valid": True}}


@api("getOpenSubsonicExtensions")
def get_extensions(ctx: Ctx) -> dict:
    return {"openSubsonicExtensions": [{"name": "formPost", "versions": [1]}]}


@api("getUser")
def get_user(ctx: Ctx) -> dict:
    roles = dict(adminRole=False, settingsRole=False, downloadRole=True, uploadRole=False,
                 playlistRole=False, coverArtRole=True, commentRole=False, podcastRole=False,
                 streamRole=True, jukeboxRole=False, shareRole=False, videoConversionRole=False,
                 scrobblingEnabled=True)
    return {"user": {"username": ctx.user.name, **roles, "folder": [1]}}


@api("getMusicFolders")
def get_music_folders(ctx: Ctx) -> dict:
    return {"musicFolders": {"musicFolder": [{"id": 1, "name": ctx.user.profile}]}}


@api("getArtists")
def get_artists(ctx: Ctx) -> dict:
    return {"artists": {"ignoredArticles": "", "index": _index(ctx.lib.artists())}}


@api("getIndexes")
def get_indexes(ctx: Ctx) -> dict:
    return {"indexes": {"lastModified": int(time.time() * 1000), "ignoredArticles": "",
                        "index": _index(ctx.lib.artists())}}


@api("getArtist")
def get_artist(ctx: Ctx) -> dict:
    _, aid = parse_id(ctx.p.need("id"), "ar")
    r = ctx.lib.artist(aid)
    if r is None:
        raise ApiError(NOT_FOUND, "Artist not found")
    return {"artist": {**artist(r), "album": [album(a) for a in ctx.lib.albums_by_artist(aid)]}}


def _artist_info(ctx: Ctx) -> dict:
    """The artist's bio + links, if Dielify already knows them (the apps' About, or the new
    releases check). Otherwise they're looked up in the background for next time."""
    try:
        _, aid = parse_id(ctx.p.need("id"), "ar")
    except ApiError:
        return {}
    r = ctx.lib.artist(aid)
    if r is None:
        return {}
    from . import artists
    about = artists.cached_about(r["name"])
    if not about or "links" not in about:
        import threading

        from . import settings as settings_mod
        from .custom_api import youtube
        if not settings_mod.load().offline:
            profile = ctx.user.profile
            threading.Thread(target=lambda: artists.about(lambda fn, *a: youtube.background(profile, fn, *a), r["name"]),
                             daemon=True, name="dielify-about").start()
    out = {}
    if about and about.get("description"):
        out["biography"] = about["description"]
    for link in (about or {}).get("links") or []:
        if link["label"] == "Last.fm":
            out["lastFmUrl"] = link["url"]
    if about and about.get("thumbnail"):
        out["largeImageUrl"] = about["thumbnail"]
    return out


@api("getArtistInfo")
def get_artist_info(ctx: Ctx) -> dict:
    return {"artistInfo": _artist_info(ctx)}


@api("getArtistInfo2")
def get_artist_info2(ctx: Ctx) -> dict:
    return {"artistInfo2": _artist_info(ctx)}


@api("getAlbum")
def get_album(ctx: Ctx) -> dict:
    _, aid = parse_id(ctx.p.need("id"), "al")
    a = ctx.lib.album(aid)
    if a is None:
        raise ApiError(NOT_FOUND, "Album not found")
    return {"album": {**album(a), "song": [song(t) for t in ctx.lib.tracks_on_album(aid)]}}


def _playlist_songs(ctx: Ctx, p: dict) -> list:
    """Only songs in the library can be played by Subsonic apps."""
    have = ctx.lib.video_ids()
    out = []
    for i in p["items"]:
        tid = have.get(i["video_id"])
        t = ctx.lib.track(tid) if tid else None
        if t is not None:
            out.append(song(t))
    return out


def _playlist(ctx: Ctx, p: dict, songs: list | None = None) -> dict:
    n = len(songs) if songs is not None else len(_playlist_songs(ctx, playlists.get(ctx.lib.profile, p["id"])))
    return {"id": f"pl-{p['id']}", "name": p["name"], "owner": ctx.user.name if ctx.user else "",
            "public": False, "songCount": n, "duration": 0,
            "created": _iso(p["created_at"]), "changed": _iso(p["updated_at"])}


@api("getPlaylists")
def get_playlists(ctx: Ctx) -> dict:
    return {"playlists": {"playlist": [_playlist(ctx, p) for p in playlists.all_playlists(ctx.lib.profile)]}}


@api("getPlaylist")
def get_playlist(ctx: Ctx) -> dict:
    _, pid = parse_id(ctx.p.need("id"), "pl")
    p = playlists.get(ctx.lib.profile, pid)
    if p is None:
        raise ApiError(NOT_FOUND, "Playlist not found")
    songs = _playlist_songs(ctx, p)
    return {"playlist": {**_playlist(ctx, p, songs), "entry": songs}}


@api("getSong")
def get_song(ctx: Ctx) -> dict:
    return {"song": song(_track(ctx))}


@api("getMusicDirectory")
def get_music_directory(ctx: Ctx) -> dict:
    kind, num = parse_id(ctx.p.need("id"), "ar", "al")
    if kind == "ar":
        r = ctx.lib.artist(num)
        if r is None:
            raise ApiError(NOT_FOUND, "Artist not found")
        children = [album(a) for a in ctx.lib.albums_by_artist(num)]
        return {"directory": {"id": f"ar-{num}", "name": r["name"], "child": children}}
    a = ctx.lib.album(num)
    if a is None:
        raise ApiError(NOT_FOUND, "Album not found")
    return {"directory": {"id": f"al-{num}", "parent": f"ar-{a['artist_id']}", "name": a["name"],
                          "child": [song(t) for t in ctx.lib.tracks_on_album(num)]}}


@api("getAlbumList2", "getAlbumList")
def get_album_list(ctx: Ctx) -> dict:
    kind = ctx.p.need("type")
    rows = ctx.lib.album_list(kind, ctx.p.int("size", 10, 1, 500), ctx.p.int("offset", 0),
                              ctx.p.int("fromYear", 0, 0, 9999), ctx.p.int("toYear", 9999, 0, 9999))
    key = "albumList2" if ctx.p.get("_method") == "getAlbumList2" else "albumList"
    return {key: {"album": [album(a) for a in rows]}}


@api("getRandomSongs")
def get_random_songs(ctx: Ctx) -> dict:
    return {"randomSongs": {"song": [song(t) for t in ctx.lib.random_tracks(ctx.p.int("size", 10, 1, 500))]}}


@api("search3", "search2")
def search(ctx: Ctx) -> dict:
    p = ctx.p
    artists, albums, songs = ctx.lib.search(
        p.get("query", ""), p.int("artistCount", 20), p.int("artistOffset", 0, 0, 10**9),
        p.int("albumCount", 20), p.int("albumOffset", 0, 0, 10**9),
        p.int("songCount", 20), p.int("songOffset", 0, 0, 10**9))
    key = "searchResult3" if p.get("_method") == "search3" else "searchResult2"
    return {key: {"artist": [artist(r) for r in artists], "album": [album(a) for a in albums],
                  "song": [song(t) for t in songs]}}


@api("getStarred2", "getStarred")
def get_starred(ctx: Ctx) -> dict:
    artists, albums, songs = ctx.lib.starred()
    key = "starred2" if ctx.p.get("_method") == "getStarred2" else "starred"
    return {key: {"artist": [artist(r) for r in artists], "album": [album(a) for a in albums],
                  "song": [song(t) for t in songs]}}


def _star(ctx: Ctx, starred: bool) -> dict:
    tables = {"tr": "tracks", "al": "albums", "ar": "artists"}
    ids = [parse_id(i, "tr", "al", "ar") for i in ctx.p.all("id")]
    ids += [parse_id(i, "al") for i in ctx.p.all("albumId")]
    ids += [parse_id(i, "ar") for i in ctx.p.all("artistId")]
    for kind, num in ids:
        ctx.lib.set_starred(tables[kind], num, starred)
    return {}


@api("star")
def star(ctx: Ctx) -> dict:
    return _star(ctx, True)


@api("unstar")
def unstar(ctx: Ctx) -> dict:
    return _star(ctx, False)


@api("scrobble")
def scrobble(ctx: Ctx) -> dict:
    if not ctx.p.flag("submission", True):
        return {}  # "now playing" notification: nothing to record yet
    times = ctx.p.all("time")
    for i, raw in enumerate(ctx.p.all("id")):
        if raw.startswith("pe-"):
            continue  # a podcast episode: not music, never a play (and no error for the app)
        _, tid = parse_id(raw, "tr")
        when = int(times[i]) / 1000 if i < len(times) and times[i].isdigit() else None
        from . import history
        if ctx.lib.track(tid) is not None:
            history.record(ctx.lib, history.PlayIn(track_id=tid, started_at=when),
                           f"Subsonic ({ctx.user.name})" if ctx.user else "Subsonic")
    return {}


@api("getScanStatus")
def get_scan_status(ctx: Ctx) -> dict:
    return {"scanStatus": {"scanning": False, "count": ctx.lib.stats()["tracks"]}}


@api("startScan")
def start_scan(ctx: Ctx) -> dict:
    ctx.lib.scan()
    return get_scan_status(ctx)


def _track(ctx: Ctx):
    _, tid = parse_id(ctx.p.need("id"), "tr")
    t = ctx.lib.track(tid)
    if t is None:
        raise ApiError(NOT_FOUND, "Song not found")
    return t


# --- podcasts (1.1): Subsonic apps (Symfonium...) list followed shows and play downloaded episodes ----------
# Episode ids are "pe-<video id>", show ids "pc-<podcast id>". As in Subsonic, an episode plays once the PC has
# it (status "completed"); downloadPodcastEpisode asks the PC for it.

def _episode(e: dict, store: str) -> dict:
    from . import podcasts
    have = bool(e.get("relpath")) and (e.get("store") or "").casefold() == store.casefold()
    suffix = (e.get("relpath") or "").rsplit(".", 1)[-1] if have else None
    return _clean({
        "id": f"pe-{e['id']}", "streamId": f"pe-{e['id']}" if have else None, "channelId": f"pc-{e['show_id']}",
        "title": e["title"], "description": e.get("description"), "album": e.get("show_title"),
        "artist": e.get("show_author"), "duration": e.get("duration_s"), "size": e.get("size"),
        "suffix": suffix, "contentType": CONTENT_TYPES.get(f".{suffix}") if suffix else None,
        "status": "completed" if have else "skipped", "isDir": False, "genre": "Podcast",
        "publishDate": _iso(e.get("published_at") or e.get("seen_at") or None),   # when it came out (1.0.6)
    }) if podcasts else {}


@api("getPodcasts")
def get_podcasts(ctx: Ctx) -> dict:
    from . import podcasts
    from .custom_api import youtube
    try:
        podcasts.sync(ctx.lib.profile, youtube.call)
    except Exception:  # noqa: BLE001 - offline / YouTube trouble: what Dielify has
        pass
    want = ctx.p.get("id")
    with_eps = (ctx.p.get("includeEpisodes") or "true").lower() != "false"
    channels = []
    f = None
    if ctx.lib.role == "child":
        from . import kids
        f = kids.KidFilter(ctx.lib.profile)
    for sh in podcasts.subscribed(ctx.lib.profile):
        if want and want != f"pc-{sh['id']}":
            continue
        author = [sh["author"]] if sh.get("author") else []
        if f is not None and f.why_not(None, sh["title"], author) is not None:
            continue
        ch = _clean({"id": f"pc-{sh['id']}",
                     "url": sh.get("feed_url") or f"https://music.youtube.com/playlist?list={sh['id']}",
                     "title": sh["title"], "description": sh.get("description"), "originalImageUrl": sh.get("thumbnail"),
                     "status": "completed"})
        if with_eps:
            ch["episode"] = [_episode(e, ctx.lib.store) for e in podcasts.episodes_of(sh["id"], 100)
                             if f is None or f.why_not(e["id"], e["title"], author, explicit=bool(e.get("explicit"))) is None]
        channels.append(ch)
    return {"podcasts": {"channel": channels}}


@api("getNewestPodcasts")
def get_newest_podcasts(ctx: Ctx) -> dict:
    from . import podcasts
    count = ctx.p.int("count", 20, 1, 200)
    return {"newestPodcasts": {"episode": [_episode(e, ctx.lib.store) for e in podcasts.newest(ctx.lib.profile, count)]}}


def _episode_id(ctx: Ctx) -> str:
    text = ctx.p.need("id")
    if not text.startswith("pe-"):
        raise ApiError(NOT_FOUND, f"Not an episode: {text}")
    return text[3:]


@api("downloadPodcastEpisode")
def download_podcast_episode(ctx: Ctx) -> dict:
    from . import podcasts
    from .downloads import EPISODE
    from .yt_adapter import YTItem
    vid = _episode_id(ctx)
    e = podcasts.episode_row(vid)
    if e is None:
        raise ApiError(NOT_FOUND, "Episode not found")
    if podcasts.QUEUE is not None and not podcasts.file_of(vid, ctx.lib.profile):
        podcasts.QUEUE.enqueue(ctx.lib.profile, [YTItem("video", vid, e["title"], [e.get("show_author") or ""],
                                                        e.get("show_title"), explicit=bool(e.get("explicit")))], EPISODE, e.get("show_title") or "Podcast",
                               ctx.user.name)
    return {}


@api("deletePodcastEpisode")
def delete_podcast_episode(ctx: Ctx) -> dict:
    from . import podcasts
    podcasts.delete_file(_episode_id(ctx), ctx.lib.profile)
    return {}


@api("refreshPodcasts")
def refresh_podcasts(ctx: Ctx) -> dict:
    from . import podcasts
    if podcasts.WORKER is not None:
        podcasts.WORKER.kick()
    return {}


@api("deletePodcastChannel")
def delete_podcast_channel(ctx: Ctx) -> dict:
    from . import podcasts
    from .custom_api import youtube
    text = ctx.p.need("id")
    row = podcasts.show_row(text.removeprefix("pc-"))
    if row is None:
        raise ApiError(NOT_FOUND, "Podcast not found")
    podcasts.subscribe(ctx.lib.profile, row, False, youtube.call)
    return {}


@api("createPodcastChannel")
def create_podcast_channel(ctx: Ctx) -> dict:
    """Follow a show by its YouTube Music link (with list=...) or by its RSS feed link."""
    import re
    from . import podcasts, rss
    from .custom_api import youtube
    url = ctx.p.need("url")
    m = re.search(r"list=([A-Za-z0-9_-]+)", url) if "youtube.com" in url else None
    if m:
        show = youtube.call(ctx.user.profile, "podcast", m.group(1), 20)
    else:
        try:
            show = rss.fetch(url)
        except rss.FeedError as e:
            raise ApiError(GENERIC, str(e)) from e
        podcasts.remember_show(show)
    if ctx.lib.role == "child":
        from . import kids
        if kids.KidFilter(ctx.lib.profile).why_not(None, show["title"], [show["author"]] if show.get("author") else []):
            raise ApiError(GENERIC, "Not available in your account")
    podcasts.subscribe(ctx.lib.profile, show, True, youtube.call)
    if podcasts.WORKER is not None:
        podcasts.WORKER.kick()
    return {}


@api("stream", "download")
def stream(ctx: Ctx) -> Response:
    # The original file, always: no transcoding (maxBitRate/format are ignored).
    if ctx.lib.role == "child":  # quiet hours a parent set apply in Subsonic apps too (Josh, 10 Nov)
        from . import kids
        msg = kids.quiet_message(kids.load(ctx.lib.profile))
        if msg:
            raise ApiError(NOT_AUTHORIZED, msg)
    if (ctx.p.get("id") or "").startswith("pe-"):  # a podcast episode on the PC
        from . import podcasts
        path = podcasts.file_of(_episode_id(ctx), ctx.lib.profile)
        if path is None:
            raise ApiError(NOT_FOUND, "This episode isn't on the PC yet: download it first")
    else:
        t = _track(ctx)
        path = ctx.lib.path_of(t)
        if not path.exists():
            raise ApiError(NOT_FOUND, "The file is missing; run a library scan")
    media_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
    if ctx.p.get("_method") == "download":
        return FileResponse(path, media_type=media_type, filename=path.name)
    return FileResponse(path, media_type=media_type)


@lru_cache(maxsize=256)
def _cover_bytes(path: str, mtime: float, size: int) -> bytes | None:
    data = read_cover(Path(path))
    if not data or not size:
        return data
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert("RGB")
    if img.width > size:
        img = img.resize((size, size), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=88)
    return out.getvalue()


@api("getCoverArt")
def get_cover_art(ctx: Ctx) -> Response:
    kind, num = parse_id(ctx.p.need("id"), "tr", "al", "ar")
    track_id = num if kind == "tr" else None
    if kind == "ar":
        from . import artwork
        r = ctx.lib.artist(num)
        if r is not None and artwork.photo_path(r["name"]).exists():  # the artist's photo (0.9.9)
            return Response(artwork.photo_path(r["name"]).read_bytes(), media_type="image/jpeg")
        albums = ctx.lib.albums_by_artist(num)
        track_id = next((a["cover_track_id"] for a in albums if a["cover_track_id"]), None)
    elif kind == "al":
        a = ctx.lib.album(num)
        track_id = a["cover_track_id"] if a else None
    t = ctx.lib.track(track_id) if track_id else None
    path = ctx.lib.path_of(t) if t else None
    if path is None or not path.exists():
        raise ApiError(NOT_FOUND, "No cover art")
    data = _cover_bytes(str(path), path.stat().st_mtime, ctx.p.int("size", 0, 0, 3000))
    if not data:
        raise ApiError(NOT_FOUND, "No cover art")
    return Response(data, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400"})


# --- routing -------------------------------------------------------------------

router = APIRouter()
lockout = auth.Lockout()
SECRET_PARAMS = {"p", "t", "s", "apiKey"}  # never logged


async def _params(request: Request) -> Params:
    pairs = list(request.query_params.multi_items())
    if request.method == "POST":
        ctype = request.headers.get("content-type", "")
        if ctype.startswith("application/x-www-form-urlencoded"):
            pairs += parse_qsl((await request.body()).decode("utf-8"), keep_blank_values=True)
    return Params(pairs)


def _authenticate(params: Params, client: str) -> auth.ServerUser:
    if lockout.is_locked(client):
        raise ApiError(WRONG_LOGIN, "Too many failed logins. Try again in 15 minutes.")
    name = params.get("u")
    if not name:
        raise ApiError(MISSING_PARAM, "Required parameter is missing: u")
    user = auth.get_user(name)
    if user is None or not auth.check_subsonic(user, params.get("p"), params.get("t"), params.get("s")):
        lockout.failed(client)
        reason = "no such user, or its login file can't be read" if user is None else "wrong password"
        log.warning("Failed Subsonic login for user %r from %s (%s)", name, client, reason)
        raise ApiError(WRONG_LOGIN, "Wrong username or password")
    lockout.succeeded(client)
    return user


def _run(handler: Handler, method: str, params: Params, client: str):
    user = lib = None
    if method not in PUBLIC:
        user = _authenticate(params, client)
        s = settings_mod.load()
        lib = library_for(user.profile, s)
    return handler(Ctx(params, user, lib))


@router.api_route("/rest/{method}", methods=["GET", "POST"], include_in_schema=False)
async def dispatch(method: str, request: Request) -> Response:
    params = await _params(request)
    method = method.removesuffix(".view")
    log.info("%s %s", method, " ".join(f"{k}={v!r}" for k, v in params.pairs if k not in SECRET_PARAMS))
    params.pairs.append(("_method", method))
    handler = HANDLERS.get(method)
    try:
        if handler is None:
            raise ApiError(GENERIC, f"Not implemented in Dielify yet: {method}")
        client = request.client.host if request.client else "?"
        # Database, DPAPI and file work happen off the event loop.
        result = await run_in_threadpool(_run, handler, method, params, client)
    except ApiError as e:
        return error(params, e.code, e.message)
    return result if isinstance(result, Response) else render(params, result)


@api("getInternetRadioStations")
def get_internet_radio_stations(ctx: Ctx) -> dict:
    """Your favourite live radio stations (radio.py), with the stations' own addresses: Subsonic apps play them
    directly. A kids account gets only the stations a parent picked."""
    from . import kids, radio
    stations = radio.favourites(ctx.lib.profile)
    if ctx.lib.role == "child":
        c = kids.load(ctx.lib.profile)
        allowed = set(c.radio_stations) if not kids.quiet_message(c) else set()   # quiet hours: none
        stations = [s for s in stations if s.id in allowed]
    return {"internetRadioStations": {"internetRadioStation": [
        _clean({"id": f"rs-{s.id}", "name": s.name, "streamUrl": s.url, "homePageUrl": s.homepage}) for s in stations]}}
