"""The ONLY module that talks to YouTube.

ytmusicapi (catalogue, search, metadata) and yt-dlp (audio) both track YouTube's
private APIs and break from time to time. Everything else in Dielify depends on the
small interface here, so a fix after a YouTube change should only touch this file
(plus a version bump in pyproject.toml).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Callable

import requests

log = logging.getLogger(__name__)

YTM_WATCH_URL = "https://music.youtube.com/watch?v={}"
YT_WATCH_URL = "https://www.youtube.com/watch?v={}"   # music videos: YouTube's own page has every video format
ProgressFn = Callable[[dict], None]


class YouTubeError(Exception):
    """Something YouTube-facing failed. Message is safe to show to the user."""


class NotSignedIn(YouTubeError):
    pass


class YouTubeChanged(YouTubeError):
    """YouTube changed its player and this yt-dlp can't read it (its challenge solver failed and
    no audio came back). Not the song's fault: downloads wait and deps.py looks for a fixed yt-dlp."""


CHANGED_MESSAGE = ("YouTube changed something on its side, so songs that aren't downloaded yet can't play "
                   "and downloads are on hold. Dielify is fetching a fixed yt-dlp by itself (PC: Settings > "
                   "Maintenance).")


def _changed(logger: "_YdlLogger", e: Exception) -> bool:
    text = str(e)
    return logger.challenge_failed and ("Requested format is not available" in text
                                        or "Only images are available" in text)


def _report(broken: str | None) -> None:
    """Tell deps.py whether YouTube's player could be read (it fixes itself when it can't)."""
    try:
        from . import deps
        if broken:
            deps.manager.youtube_broken(broken)
        else:
            deps.manager.youtube_ok()
    except Exception:  # noqa: BLE001 - only a report
        log.debug("deps report failed", exc_info=True)


class Offline(YouTubeError):
    """Offline mode is on: Dielify doesn't contact YouTube at all."""


def _check_online() -> None:
    from .settings import load
    if load().offline:
        raise Offline("Offline mode is on, so Dielify isn't contacting YouTube. "
                      "Your downloaded music still plays.")


@dataclass
class TrackInfo:
    video_id: str
    title: str
    artists: list[str] = field(default_factory=list)
    album: str | None = None
    album_id: str | None = None
    album_artist: str | None = None
    track_number: int | None = None
    track_total: int | None = None
    year: str | None = None
    duration_s: int | None = None
    cover_url: str | None = None
    is_video: bool = False  # music video rather than an album track

    @property
    def artist(self) -> str:
        return ", ".join(self.artists) if self.artists else "Unknown Artist"


ITEM_TYPES = ("song", "video", "album", "playlist", "artist")


@dataclass
class YTItem:
    """Anything discovery can show: a song/video (id = videoId), album (browseId),
    playlist (playlistId) or artist (channel id)."""
    type: str
    id: str
    title: str
    artists: list[str] = field(default_factory=list)
    album: str | None = None
    album_id: str | None = None
    year: str | None = None
    duration_s: int | None = None
    thumbnail: str | None = None
    subtitle: str | None = None
    explicit: bool | None = None   # YouTube's "E" badge; None = YouTube didn't say (radio results)


@dataclass
class Shelf:
    title: str
    items: list[YTItem]


def to_item(raw: dict) -> YTItem | None:
    """Normalise any ytmusicapi result (home, search, charts, album, playlist)."""
    if not raw:
        return None
    browse = raw.get("browseId") or ""
    artists = [a["name"] for a in raw.get("artists") or [] if a.get("name")]
    album = raw.get("album") if isinstance(raw.get("album"), dict) else {}
    thumb = _best_thumb(raw.get("thumbnails") or raw.get("thumbnail"))
    explicit = raw.get("isExplicit") if isinstance(raw.get("isExplicit"), bool) else None
    if raw.get("videoId"):
        is_song = (raw.get("resultType") == "song" or raw.get("videoType") == "MUSIC_VIDEO_TYPE_ATV"
                   or (raw.get("videoType") is None and bool(album)))
        return YTItem("song" if is_song else "video", raw["videoId"], raw.get("title") or raw["videoId"],
                      artists, album.get("name"), album.get("id"), raw.get("year"),
                      raw.get("duration_seconds") or _parse_duration(raw.get("duration") or raw.get("length")),
                      thumb, explicit=explicit)
    if browse.startswith("MPRE"):
        return YTItem("album", browse, raw.get("title") or "", artists, year=raw.get("year"),
                      thumbnail=thumb, subtitle=raw.get("type"), explicit=explicit)
    if raw.get("playlistId") or browse.startswith("VL"):
        author = raw.get("author")
        if isinstance(author, list):
            author = ", ".join(a.get("name", "") for a in author if a)
        elif isinstance(author, dict):
            author = author.get("name")
        return YTItem("playlist", raw.get("playlistId") or browse[2:], raw.get("title") or "",
                      thumbnail=thumb, subtitle=author or raw.get("description"))
    if browse.startswith("UC"):
        return YTItem("artist", browse, raw.get("title") or raw.get("artist") or "", thumbnail=thumb,
                      subtitle=raw.get("subscribers"))
    return None


def _items(raws) -> list[YTItem]:
    return [i for i in map(to_item, raws or []) if i]


def podcast_id(text: str) -> str:
    """A podcast's playlist id from its id or page id ("MPSPPL..." -> "PL...")."""
    text = (text or "").strip()
    if text.startswith("MPSP"):
        text = text[4:]
    if text.startswith("VL"):
        text = text[2:]
    return text


def duration_words(text: str | None) -> int | None:
    """YouTube Music's episode lengths ("25 min", "1 hr 5 min", "45 sec", "1:02:03") in seconds."""
    if not text:
        return None
    if re.fullmatch(r"\d+(:\d{1,2}){1,2}", text.strip()):
        return _parse_duration(text.strip())
    total, found = 0, False
    for n, unit in re.findall(r"(\d+)\s*(hr|hour|h|min|m|sec|s)\b", text.lower()):
        found = True
        total += int(n) * (3600 if unit.startswith("h") else 60 if unit.startswith("m") else 1)
    return total if found else None


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_AGO_UNITS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600,
              "d": 86400, "day": 86400, "w": 7 * 86400, "wk": 7 * 86400, "week": 7 * 86400, "mo": 30 * 86400,
              "month": 30 * 86400, "y": 365 * 86400, "yr": 365 * 86400, "year": 365 * 86400}


def episode_time(text: str | None, now: float | None = None) -> float | None:
    """When an episode came out, from how YouTube Music words it: "3d ago", "2 weeks ago", "Yesterday", "Nov 9"
    (this year, or last year if that's still to come), "Nov 9, 2024", "9 Nov 2024". None if it can't tell."""
    import datetime as dt
    if not text:
        return None
    t = text.strip().lower().replace(",", "")
    now = now or time.time()
    if t in ("today", "just now"):
        return now
    if t == "yesterday":
        return now - 86400
    m = re.fullmatch(r"(\d+)\s*([a-z]+?)s?\s+ago", t)
    if m and m.group(2) in _AGO_UNITS:
        return now - int(m.group(1)) * _AGO_UNITS[m.group(2)]
    m = re.fullmatch(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:\s+(\d{4}))?", t) or None
    day_first = re.fullmatch(r"(\d{1,2})\s+([a-z]{3})[a-z]*\.?(?:\s+(\d{4}))?", t)
    if m:
        mon, day, year = _MONTHS.get(m.group(1)), int(m.group(2)), m.group(3)
    elif day_first:
        mon, day, year = _MONTHS.get(day_first.group(2)), int(day_first.group(1)), day_first.group(3)
    else:
        return None
    if not mon:
        return None
    today = dt.date.fromtimestamp(now)
    try:
        d = dt.date(int(year) if year else today.year, mon, day)
    except ValueError:
        return None
    if not year and d > today:  # "Dec 30" read in January: last year
        d = d.replace(year=d.year - 1)
    return dt.datetime(d.year, d.month, d.day, 12).timestamp()


def _episode_date(subtitle_runs: list | None, fallback: str | None) -> str | None:
    """YouTube Music's episode line is "172K views • 3d ago" (Nov 2026); ytmusicapi takes the first part (the views)
    as the date. The date is the part that isn't views."""
    texts = [r.get("text", "").strip() for r in subtitle_runs or [] if isinstance(r, dict)]
    texts = [t for t in texts if t and t != "\u2022" and "view" not in t.lower()]
    if texts:
        return texts[-1]
    return None if (fallback or "").lower().endswith("views") or "view" in (fallback or "").lower() else fallback


def patch_episode_dates() -> None:
    """Make ytmusicapi read episode dates from the right part of the line (every copy of parse_episode: its modules
    import it by name). Run again after Dielify downloads a newer ytmusicapi (deps.py)."""
    import sys
    from ytmusicapi.parsers import podcasts as pp
    orig = getattr(pp.parse_episode, "_dielify_orig", pp.parse_episode)

    def parse_episode(data):
        r = orig(data)
        runs = (((data or {}).get("subtitle") or {}).get("runs")) if isinstance(data, dict) else None
        r["date"] = _episode_date(runs, r.get("date") if isinstance(r.get("date"), str) else None)
        return r
    parse_episode._dielify_orig = orig
    for name, mod in list(sys.modules.items()):
        if name.startswith("ytmusicapi") and getattr(mod, "parse_episode", None) in (orig, pp.parse_episode):
            mod.parse_episode = parse_episode


def _episode(raw: dict) -> dict | None:
    vid = raw.get("videoId")
    if not vid:
        return None
    date = raw.get("date") if isinstance(raw.get("date"), str) else None
    if date and "view" in date.lower():  # the views, not the date (if the patch above didn't take)
        date = None
    return {"video_id": vid, "title": raw.get("title") or "", "description": raw.get("description") or "",
            "duration_s": duration_words(raw.get("duration")), "date": date, "published_at": episode_time(date),
            "thumbnail": _best_thumb(raw.get("thumbnails"))}


# --- helpers (pure functions, unit-tested) ----------------------------------

def upscale_cover_url(url: str | None, size: int = 1200) -> str | None:
    """YouTube Music thumbnails accept size parameters; ask for a large one."""
    if not url:
        return None
    if "googleusercontent.com" in url or "ggpht.com" in url:
        return re.sub(r"=w\d+-h\d+.*$", f"=w{size}-h{size}-l90-rj", url)
    if "i.ytimg.com" in url:  # video thumbnails: try the max-res variant
        return re.sub(r"/[a-z0-9_]+\.(jpg|webp)(\?.*)?$", "/maxresdefault.jpg", url)
    return url


_TITLE_NOISE = re.compile(
    r"\s*[\(\[](?:official\s*(?:music\s*)?(?:video|audio|lyric\s*video|visualizer)|"
    r"lyrics?|lyric\s*video|audio|hd|hq|4k|remastered(?:\s*\d{4})?)[\)\]]\s*", re.I)


def split_video_title(title: str, channel: str | None) -> tuple[str | None, str]:
    """'Vance Joy - Riptide (Official Video)' by 'VanceJoyVEVO' -> ('Vance Joy', 'Riptide')."""
    clean = _TITLE_NOISE.sub(" ", title).strip()
    for sep in (" - ", " \u2013 ", " \u2014 ", " | "):
        if sep in clean:
            artist, song = clean.split(sep, 1)
            if artist.strip() and song.strip():
                return artist.strip(), song.strip()
    name = re.sub(r"(?:VEVO| - Topic|Official)$", "", channel or "", flags=re.I).strip() or None
    return name, clean or title


def _best_thumb(thumbnails: list[dict] | None) -> str | None:
    if not thumbnails:
        return None
    best = max(thumbnails, key=lambda t: (t.get("width") or 0) * (t.get("height") or 0))
    return best.get("url")


def _parse_duration(text: str | None) -> int | None:
    if not text:
        return None
    try:
        secs = 0
        for part in text.split(":"):
            secs = secs * 60 + int(part)
        return secs
    except ValueError:
        return None


def _short_error(e: Exception, limit: int = 200) -> str:
    """One-line description of an exception, with anything cookie-like masked."""
    text = " ".join(str(e).split()) or "(no message)"
    text = re.sub(r"(SAPISID\w*|[A-Z0-9_-]*SID\w*)[= ]\S+", r"\1=***", text)
    return f"{type(e).__name__}: {text[:limit]}"


def _text(node) -> str | None:
    if isinstance(node, dict):
        if node.get("simpleText"):
            return node["simpleText"]
        runs = node.get("runs") or []
        return "".join(r.get("text", "") for r in runs) or None
    return None


def _find_account_name(obj) -> str | None:
    """Find the signed-in account's name anywhere in an account-menu response."""
    if isinstance(obj, dict):
        header = obj.get("activeAccountHeaderRenderer")
        if isinstance(header, dict):
            return _text(header.get("accountName")) or _text(header.get("channelHandle")) or "(signed in)"
        children = obj.values()
    elif isinstance(obj, list):
        children = obj
    else:
        return None
    for child in children:
        found = _find_account_name(child)
        if found:
            return found
    return None


# Cookies a signed-in YouTube session normally carries (names only, never values).
_SIGNIN_COOKIES = ("SAPISID", "__Secure-3PAPISID", "SID", "HSID", "SSID", "APISID",
                   "__Secure-1PSID", "__Secure-3PSID", "LOGIN_INFO")


def _cookie_report(auth: dict | None) -> str:
    """Which sign-in cookies were copied. Safe to show: no values."""
    auth = {k.lower(): v for k, v in (auth or {}).items()}
    jar = {p.split("=", 1)[0].strip() for p in auth.get("cookie", "").split(";") if "=" in p}
    missing = [c for c in _SIGNIN_COOKIES if c not in jar]
    report = (f"{len(jar)} cookies copied; sign-in cookies missing: "
              f"{', '.join(missing) or 'none'}. x-goog-authuser={auth.get('x-goog-authuser', '?')}")
    if "x-goog-pageid" in auth:
        report += ", x-goog-pageid present (brand account)"
    return report + "."


def cookie_header_to_netscape(cookie_header: str) -> str:
    """Convert a browser `Cookie:` header to a Netscape cookie file for yt-dlp."""
    jar = SimpleCookie()
    jar.load(cookie_header)
    expires = int(time.time()) + 3600  # temporary file, short expiry is fine
    lines = ["# Netscape HTTP Cookie File"]
    for name, morsel in jar.items():
        lines.append("\t".join([".youtube.com", "TRUE", "/", "TRUE", str(expires),
                                name, morsel.value]))
    if len(lines) == 1:
        raise YouTubeError("No cookies found in the saved sign-in headers.")
    return "\n".join(lines) + "\n"


_HEADER_NAME = re.compile(r"^[A-Za-z0-9-]+$")


def normalize_headers(raw: str) -> dict[str, str]:
    """Read headers in any DevTools copy format into {lowercase-name: value}.

    Handles Chrome/Edge raw view ("name: value"), Chrome's normal view (name and
    value on separate lines, with or without a colon), tab-separated pairs, Windows
    line endings, HTTP/2 pseudo-headers and Chrome's multi-line "Decoded:" block.
    """
    headers: dict[str, str] = {}
    pending: str | None = None
    in_decoded = False
    for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        if in_decoded:  # x-client-data's decoded protobuf, ends with "}"
            in_decoded = line != "}"
            continue
        if line.rstrip(":") == "Decoded":
            in_decoded, pending = True, None
            continue
        if pending is not None:
            if not pending.startswith(":"):
                headers[pending.lower()] = line
            pending = None
            continue
        if "\t" in line:
            name, value = line.split("\t", 1)
        elif ": " in line[1:]:
            idx = line.index(": ", 1)
            name, value = line[:idx], line[idx + 2:]
        elif line.endswith(":") or _HEADER_NAME.match(line):
            pending = line.rstrip(":")
            continue
        else:
            continue
        name = name.strip().rstrip(":")
        if name and not name.startswith(":"):
            headers[name.lower()] = value.strip()
    return headers


YTM_ORIGIN = "https://music.youtube.com"


def sapisid_hash(sapisid: str, origin: str = YTM_ORIGIN, now: int | None = None) -> str:
    """The `authorization` header browsers send, derived from the SAPISID cookie."""
    import hashlib
    ts = str(now or int(time.time()))
    return f"SAPISIDHASH {ts}_{hashlib.sha1(f'{ts} {sapisid} {origin}'.encode(), usedforsecurity=False).hexdigest()}"


def headers_from_cookies(cookies: dict[str, str], authuser: str = "0", pageid: str | None = None,
                         user_agent: str | None = None) -> dict:
    """Build ytmusicapi browser auth from cookies read out of a signed-in window,
    i.e. the same headers a person would otherwise copy from DevTools."""
    sapisid = cookies.get("__Secure-3PAPISID") or cookies.get("SAPISID")
    if not sapisid:
        raise NotSignedIn("The window isn't signed in to YouTube Music (no SAPISID cookie).")
    headers = {
        "cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
        "authorization": sapisid_hash(sapisid),
        "x-goog-authuser": str(authuser or "0"),
        "x-origin": YTM_ORIGIN,
        "user-agent": user_agent or "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "accept": "*/*",
        "content-type": "application/json",
    }
    if pageid:
        headers["x-goog-pageid"] = pageid  # brand account / channel the person chose
    return parse_browser_headers("\n".join(f"{k}: {v}" for k, v in headers.items()))


def parse_browser_headers(raw: str) -> dict:
    """Turn request headers copied from browser DevTools into ytmusicapi auth."""
    import ytmusicapi
    found = normalize_headers(raw)
    missing = [h for h in ("cookie", "x-goog-authuser") if h not in found]
    if missing:
        names = ", ".join(sorted(found)) or "none"
        raise YouTubeError(
            f"The copied headers are missing: {', '.join(missing)}. "
            f"Header names found: {names}. Copy the Request Headers (not Response "
            "Headers) of a music.youtube.com 'browse' request (see README, 'Sign in').")
    site = " ".join(found.get(h, "") for h in ("x-origin", "origin", "referer", ":authority"))
    if "youtube.com" in site and "music.youtube.com" not in site:
        raise YouTubeError(
            "These headers were copied from www.youtube.com. Copy them from "
            "music.youtube.com instead (see README, 'Sign in').")
    clean = "\n".join(f"{k}: {v}" for k, v in found.items())
    try:
        auth = json.loads(ytmusicapi.setup(filepath=None, headers_raw=clean))
    except Exception as e:  # ytmusicapi raises various types here
        raise YouTubeError(
            "Those headers didn't look right. Copy them from a request to "
            "music.youtube.com (see README, 'Sign in').") from e
    cookie = next((v for k, v in auth.items() if k.lower() == "cookie"), "")
    if "SAPISID" not in cookie:
        raise YouTubeError(
            "The pasted headers have no sign-in cookie (SAPISID). Make sure you are "
            "signed in to music.youtube.com and copied the full request headers.")
    return auth


def check_runtime() -> dict[str, str | None]:
    """Versions/locations of everything a download needs (for `dielify doctor`)."""
    import mutagen
    import yt_dlp
    import ytmusicapi
    return {
        "yt-dlp": yt_dlp.version.__version__,
        "ytmusicapi": getattr(ytmusicapi, "__version__", None) or _pkg_version("ytmusicapi"),
        "mutagen": mutagen.version_string,
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "deno": shutil.which("deno"),
        "node": shutil.which("node"),
    }


def _pkg_version(name: str) -> str | None:
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version(name)
    except PackageNotFoundError:
        return None


# --- the adapter ------------------------------------------------------------

MIX_LIMIT = 100  # songs loaded from a YouTube mix (they are endless)
SONG_MIX = "RDAMVM"  # + video id: YouTube Music's mix of that song

class YTMusicAdapter:
    # whose YouTube sign-in this is (the store owner), so what YouTube offers can be reported
    # to premium.py; None = don't report (CLI, tests)
    account: str | None = None

    def __init__(self, auth: dict | None = None, request_delay_s: float = 1.5,
                 language: str = "en"):
        from ytmusicapi import YTMusic
        try:
            patch_episode_dates()
        except Exception:  # noqa: BLE001 - a newer ytmusicapi laid out differently: dates may be missing, nothing else
            log.warning("Couldn't patch ytmusicapi's episode dates", exc_info=True)
        self._auth = auth
        self._delay = request_delay_s
        self._last_call = 0.0
        from .httpclient import retrying_session, youtube_session
        try:
            session = youtube_session()  # survives connections YouTube dropped (10054)
            self._yt = YTMusic(auth=auth, language=language, requests_session=session) if auth else \
                YTMusic(language=language, requests_session=session)
        except Exception as e:  # ytmusicapi rejects malformed auth here
            raise NotSignedIn(f"The saved sign-in isn't usable: {_short_error(e)}") from e
        self._http = retrying_session()

    # Gentle pacing so traffic looks like a person, not a bot.
    def _pace(self) -> None:
        _check_online()  # every YouTube call passes through here
        wait = self._delay - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    @property
    def signed_in(self) -> bool:
        return self._auth is not None

    def account_name(self) -> str:
        """Confirms the sign-in still works. Raises NotSignedIn if it doesn't."""
        if not self._auth:
            raise NotSignedIn("Not signed in. Run: dielify auth login")
        self._pace()
        try:
            info = self._yt.get_account_info()
        except KeyError:
            # ytmusicapi reads the name from one fixed path, which YouTube moves
            # around. Search the raw menu instead; no account header = signed out.
            try:
                menu = self._yt._send_request("account/account_menu", {})
            except Exception as e:
                raise YouTubeError(f"Couldn't confirm the sign-in with YouTube: {_short_error(e)}") from e
            name = _find_account_name(menu)
            if name:
                return name
            raise NotSignedIn(
                "YouTube answered as if you were signed out, so the copied cookies "
                "weren't accepted. " + _cookie_report(self._auth)) from None
        except Exception as e:
            detail = _short_error(e)
            if re.search(r"\b(401|403)\b|sign(ed)? ?in|login", detail, re.I):
                raise NotSignedIn(
                    "YouTube rejected the sign-in (cookies usually expire after a few "
                    f"weeks). Run: dielify auth login  [{detail}]") from e
            raise YouTubeError(f"Couldn't confirm the sign-in with YouTube: {detail}") from e
        return info.get("accountName") or info.get("channelHandle") or "(signed in)"

    def search(self, query: str, limit: int = 10, videos: bool = False) -> list[TrackInfo]:
        self._pace()
        try:
            results = self._again_if_empty(self._yt.search, query, filter="videos" if videos else "songs",
                                           limit=limit)
        except Exception as e:
            raise YouTubeError(f"Search failed: {e}") from e
        out = []
        for r in results:
            vid = r.get("videoId")
            if not vid:
                continue
            album = r.get("album") or {}
            out.append(TrackInfo(
                video_id=vid,
                title=r.get("title") or vid,
                artists=[a["name"] for a in r.get("artists") or [] if a.get("name")],
                album=album.get("name"),
                album_id=album.get("id"),
                year=r.get("year"),
                duration_s=r.get("duration_seconds") or _parse_duration(r.get("duration")),
                cover_url=_best_thumb(r.get("thumbnails")),
                is_video=r.get("resultType") == "video",
            ))
        return out[:limit]

    # --- discovery (Phase 3) -------------------------------------------------------

    def _again_if_empty(self, fn, *args, **kwargs):
        """A ytmusicapi call that tries once more after YouTube's empty answer (JSONDecodeError).
        Without it, a song looked up during one of those minutes was saved as a plain video:
        no album, track number or year (Josh's log, 9 Nov: 33 song + 25 album lookups)."""
        try:
            return fn(*args, **kwargs)
        except json.JSONDecodeError:
            time.sleep(3)
            self._pace()
            return fn(*args, **kwargs)

    def _call(self, what: str, fn, *args, **kwargs):
        for attempt in (1, 2):
            self._pace()
            try:
                return fn(*args, **kwargs)
            except json.JSONDecodeError as e:
                # YouTube sometimes answers with an empty page for a minute or so (seen 9 Nov
                # 2026 on the home feed and watch playlists); one more try usually works
                if attempt == 1:
                    time.sleep(3)
                    continue
                raise YouTubeError(f"{what} failed: YouTube sent an empty answer, try again in a minute") from e
            except Exception as e:
                raise YouTubeError(f"{what} failed: {_short_error(e)}") from e

    def home(self, shelves: int = 6) -> list[Shelf]:
        """The personalised home feed: mixes, playlists, new releases..."""
        raw = self._call("Loading the home feed", self._yt.get_home, limit=shelves)
        return [Shelf(s.get("title") or "", _items(s.get("contents"))) for s in raw]

    def charts(self, country: str = "ZZ") -> dict:
        """Chart playlists (open with `playlist`) and top artists. ZZ = global."""
        raw = self._call("Loading charts", self._yt.get_charts, country=country)
        return {"country": ((raw.get("countries") or {}).get("selected") or {}).get("text") or country,
                "countries": (raw.get("countries") or {}).get("options") or [],
                "playlists": _items(raw.get("videos")) + _items(raw.get("songs")),
                "artists": _items(raw.get("artists"))}

    def similar(self, video_id: str, limit: int = 25) -> list[YTItem]:
        """Songs like this one (YouTube Music's radio for it), without the song itself."""
        raw = self._call("Loading similar songs", self._yt.get_watch_playlist,
                         videoId=video_id, radio=True, limit=limit + 1)
        return [i for i in _items(raw.get("tracks")) if i.id != video_id][:limit]

    def artist_radio(self, channel_id: str, limit: int = 50) -> list[YTItem]:
        """An artist's radio (YouTube Music's "Radio" button on the artist page)."""
        raw = self._call("Loading the artist", self._yt.get_artist, channel_id)
        radio = raw.get("radioId") or raw.get("shuffleId")
        if not radio:
            raise YouTubeError("YouTube Music has no radio for this artist")
        wp = self._call("Loading the artist radio", self._yt.get_watch_playlist, playlistId=radio, limit=limit)
        return _items(wp.get("tracks"))[:limit]

    def artist_page(self, channel_id: str) -> dict:
        """An artist's YouTube Music page: name, description, picture and their latest
        albums and singles (newest first, as YouTube shows them; about 10 of each)."""
        raw = self._call("Loading the artist", self._yt.get_artist, channel_id)

        def releases(key: str, kind: str) -> list[YTItem]:
            out = []
            for r in (raw.get(key) or {}).get("results") or []:
                it = to_item(r)
                if it is not None and it.type == "album":
                    it.artists = it.artists or [raw.get("name") or ""]
                    it.subtitle = r.get("type") or kind
                    out.append(it)
            return out
        songs = [s for s in _items((raw.get("songs") or {}).get("results")) if s.type in ("song", "video")]
        for s in songs:
            s.type = "song"
        related = [a for a in (to_item(r) for r in (raw.get("related") or {}).get("results") or [])
                   if a is not None and a.type == "artist"]
        return {"name": raw.get("name") or "", "description": raw.get("description") or None,
                "thumbnail": _best_thumb(raw.get("thumbnails")),
                "albums": releases("albums", "Album"), "singles": releases("singles", "Single"),
                "songs": songs, "related": related,
                "songs_playlist": (raw.get("songs") or {}).get("browseId"),
                "has_radio": bool(raw.get("radioId") or raw.get("shuffleId"))}

    def search_items(self, query: str, kind: str = "song", limit: int = 20) -> list[YTItem]:
        if kind not in ITEM_TYPES:
            raise ValueError(f"type must be one of {ITEM_TYPES}")
        raw = self._call("Search", self._yt.search, query, filter=kind + "s", limit=limit)
        return _items(raw)[:limit]

    def album(self, browse_id: str) -> tuple[YTItem, list[YTItem]]:
        raw = self._call("Loading the album", self._yt.get_album, browse_id)
        info = to_item({**raw, "browseId": browse_id}) or YTItem("album", browse_id, raw.get("title", ""))
        tracks = _items({**t, "album": t.get("album") or {"name": raw.get("title"), "id": browse_id}}
                        for t in raw.get("tracks") or [] if t.get("isAvailable", True))
        for t in tracks:  # YouTube labels some album tracks as videos; on an album they're songs
            t.type = "song"
            t.year = t.year or raw.get("year")
            t.thumbnail = t.thumbnail or info.thumbnail  # album tracks come with no picture: the album's cover
        return info, tracks

    def playlist(self, playlist_id: str, limit: int = 5000) -> tuple[YTItem, list[YTItem]]:
        # ytmusicapi fetches pages of 100 until it has `limit`: ask for (practically) all.
        # Except YouTube's mixes/radios (ids "RD..."): they never end, so asking for 5,000
        # meant ~50 paced pages (97 s on Josh's PC, 8 Nov) with every other YouTube call
        # waiting behind it. One page, like YouTube shows.
        if playlist_id.startswith("RD"):
            limit = min(limit, MIX_LIMIT)
        if playlist_id.startswith(SONG_MIX):  # a song's mix: only loads as the song's radio
            return self.song_mix(playlist_id[len(SONG_MIX):], limit)
        raw = self._call("Loading the playlist", self._yt.get_playlist, playlist_id, limit=limit)
        info = to_item({**raw, "playlistId": playlist_id}) or YTItem("playlist", playlist_id, "")
        tracks = _items(t for t in raw.get("tracks") or [] if t.get("isAvailable", True))
        return info, tracks[:limit]

    def song_mix(self, video_id: str, limit: int = 50) -> tuple[YTItem, list[YTItem]]:
        """YouTube Music's mix of one song (its radio), as a playlist: "<Song> mix", the song
        first. (get_playlist can't open these "RDAMVM" ids; checked 9 Nov 2026.)"""
        raw = self._call("Loading the mix", self._yt.get_watch_playlist, videoId=video_id, radio=True,
                         limit=min(limit, MIX_LIMIT))
        tracks = _items(raw.get("tracks"))[:limit]
        seed = next((t for t in tracks if t.id == video_id), tracks[0] if tracks else None)
        if seed is None:
            return YTItem("playlist", SONG_MIX + video_id, "Mix"), []
        by = f" by {', '.join(seed.artists)}" if seed.artists else ""
        info = YTItem("playlist", SONG_MIX + video_id, f"{seed.title} mix", thumbnail=seed.thumbnail,
                      subtitle=f"Songs like {seed.title}{by}")
        return info, tracks

    # --- your playlists: reading with the details needed to edit, and editing ----------

    def playlist_entries(self, playlist_id: str, limit: int = 5000) -> tuple[YTItem, list[tuple[YTItem, str | None]]]:
        """A playlist with each song's setVideoId (YouTube's id for that entry, needed to
        remove it again)."""
        raw = self._call("Loading the playlist", self._yt.get_playlist, playlist_id, limit=limit)
        info = to_item({**raw, "playlistId": playlist_id}) or YTItem("playlist", playlist_id, raw.get("title") or "")
        entries = []
        for t in raw.get("tracks") or []:
            if not t.get("videoId") or not t.get("isAvailable", True):
                continue
            item = to_item(t)
            if item is not None:
                entries.append((item, t.get("setVideoId")))
        return info, entries[:limit]

    @staticmethod
    def _check_edit(what: str, result) -> None:
        """ytmusicapi returns "STATUS_SUCCEEDED" (or a dict with that status) when an edit
        worked, and the raw response otherwise."""
        status = result.get("status") if isinstance(result, dict) else result
        if isinstance(status, str) and "SUCCEEDED" not in status:
            raise YouTubeError(f"{what}: YouTube said {status}")
        if isinstance(result, dict) and "error" in result:
            raise YouTubeError(f"{what}: YouTube refused it")

    def create_playlist(self, title: str, description: str = "") -> str:
        """A new PRIVATE playlist on the account. Returns its id."""
        result = self._call("Creating the playlist", self._yt.create_playlist, title, description, "PRIVATE")
        if isinstance(result, str) and result:
            return result
        raise YouTubeError(f"Creating the playlist: YouTube said {result}")

    def add_to_playlist(self, playlist_id: str, video_ids: list[str]) -> None:
        if video_ids:
            self._check_edit("Adding to the playlist", self._call(
                "Adding to the playlist", self._yt.add_playlist_items, playlist_id, video_ids, duplicates=True))

    def remove_from_playlist(self, playlist_id: str, entries: list[tuple[str, str]]) -> None:
        """entries: (videoId, setVideoId) pairs."""
        if entries:
            self._check_edit("Removing from the playlist", self._call(
                "Removing from the playlist", self._yt.remove_playlist_items, playlist_id,
                [{"videoId": v, "setVideoId": s} for v, s in entries]))

    def move_in_playlist(self, playlist_id: str, set_video_id: str, before_set_video_id: str | None) -> None:
        """Move one entry (by setVideoId) right before another, or to the end (None)."""
        move = (set_video_id, before_set_video_id) if before_set_video_id else set_video_id
        self._check_edit("Moving a song in the playlist", self._call(
            "Moving a song in the playlist", self._yt.edit_playlist, playlist_id, moveItem=move))

    def rename_playlist(self, playlist_id: str, title: str) -> None:
        self._check_edit("Renaming the playlist", self._call(
            "Renaming the playlist", self._yt.edit_playlist, playlist_id, title=title))

    def delete_playlist(self, playlist_id: str) -> None:
        self._check_edit("Deleting the playlist", self._call(
            "Deleting the playlist", self._yt.delete_playlist, playlist_id))

    def my_playlists(self) -> list[YTItem]:
        """The signed-in account's own playlists in YouTube Music (and Liked Music)."""
        raw = self._call("Loading your playlists", self._yt.get_library_playlists, limit=None)
        items = []
        for p in raw or []:
            it = to_item(p)
            if it is None:
                continue
            count = p.get("count")
            if count:
                it.subtitle = f"{count} songs"
            items.append(it)
        return items

    # --- podcasts (1.1, Josh 30 Nov) -----------------------------------------------------
    # A YouTube Music podcast is a playlist (podcast id "PL..."; its page id is "MPSP" + it); an episode is a
    # video. Subscribing = adding the podcast to the library (rate_playlist LIKE), as YouTube Music itself does.

    def search_podcasts(self, query: str, limit: int = 20) -> list[YTItem]:
        raw = self._call("Searching podcasts", self._yt.search, query, filter="podcasts", limit=limit)
        out = []
        for r in raw or []:
            pid = podcast_id(r.get("browseId") or r.get("podcastId") or "")
            if pid:
                out.append(YTItem("podcast", pid, r.get("title") or "", thumbnail=_best_thumb(r.get("thumbnails")),
                                  subtitle=r.get("category") if isinstance(r.get("category"), str) else None))
        return out[:limit]

    def podcast(self, pid: str, limit: int = 100) -> dict:
        """A show and its newest episodes (newest first)."""
        raw = self._call("Loading the podcast", self._yt.get_podcast, podcast_id(pid), limit=limit)
        author = raw.get("author") if isinstance(raw.get("author"), dict) else {}
        return {
            "id": podcast_id(pid), "title": raw.get("title") or "", "author": author.get("name"),
            "description": raw.get("description"), "thumbnail": _best_thumb(raw.get("thumbnails")),
            "saved": bool(raw.get("saved")),
            "episodes": [e for e in (_episode(x) for x in raw.get("episodes") or []) if e],
        }

    def my_podcasts(self) -> list[YTItem]:
        """The shows in the account's YouTube Music library (not the automatic "New Episodes" list)."""
        raw = self._call("Loading your podcasts", self._yt.get_library_podcasts, limit=None)
        out = []
        for r in raw or []:
            pid = podcast_id(r.get("podcastId") or r.get("browseId") or "")
            if not pid or pid.startswith("RD"):
                continue
            ch = r.get("channel") if isinstance(r.get("channel"), dict) else {}
            out.append(YTItem("podcast", pid, r.get("title") or "", thumbnail=_best_thumb(r.get("thumbnails")),
                              subtitle=ch.get("name")))
        return out

    def saved_episodes(self, limit: int = 200) -> list[dict]:
        """YouTube Music's Episodes for later (the "SE" list): [{video_id, set_video_id, title, thumbnail}]."""
        _, entries = self.playlist_entries("SE", limit)
        return [{"video_id": it.id, "set_video_id": sv, "title": it.title, "thumbnail": it.thumbnail} for it, sv in entries]

    def episode_show(self, video_id: str) -> dict:
        """Which show an episode belongs to, with that one episode (for an episode Dielify hasn't seen before)."""
        raw = self._call("Loading the episode", self._yt.get_episode, video_id)
        author = raw.get("author") if isinstance(raw.get("author"), dict) else {}
        pid = podcast_id(author.get("id") or raw.get("playlistId") or "")
        return {"id": pid, "title": author.get("name") or "", "author": author.get("name"),
                "episodes": [{"video_id": video_id, "title": raw.get("title") or "", "date": raw.get("date"),
                              "duration_s": duration_words(raw.get("duration")),
                              "thumbnail": _best_thumb(raw.get("thumbnails"))}]}

    def save_episode_for_later(self, video_id: str, saved: bool, set_video_id: str | None = None) -> None:
        if saved:
            self.add_to_playlist("SE", [video_id])
        elif set_video_id:
            self.remove_from_playlist("SE", [(video_id, set_video_id)])

    def set_podcast_saved(self, pid: str, saved: bool) -> None:
        """Subscribe / unsubscribe on YouTube Music (the show in / out of the library)."""
        self._call("Subscribing" if saved else "Unsubscribing", self._yt.rate_playlist, podcast_id(pid),
                   "LIKE" if saved else "INDIFFERENT")

    # --- downloading -----------------------------------------------------------------

    def get_track(self, video_id: str) -> TrackInfo:
        """Full metadata for tagging: album, track number, year, best cover."""
        self._pace()
        try:
            wp = self._again_if_empty(self._yt.get_watch_playlist, videoId=video_id, limit=1)
            t = next((x for x in wp.get("tracks") or [] if x.get("videoId") == video_id), None)
        except Exception as e:  # ytmusicapi can trip over unusual videos (e.g. KeyError 'videoId')
            log.warning("Watch-playlist lookup failed for %s: %s", video_id, e)
            t = None
        if t is None:
            # Videos that aren't in YouTube Music's catalogue (e.g. many VEVO uploads) get an
            # unrelated list back; use the video's own details instead.
            return self._track_from_video(video_id)

        album = t.get("album") or {}
        info = TrackInfo(
            video_id=video_id,
            title=t.get("title") or video_id,
            artists=[a["name"] for a in t.get("artists") or [] if a.get("name")],
            album=album.get("name"),
            album_id=album.get("id"),
            year=t.get("year"),
            duration_s=_parse_duration(t.get("length")),
            cover_url=_best_thumb(t.get("thumbnail")),
            is_video=t.get("videoType") not in (None, "MUSIC_VIDEO_TYPE_ATV"),
        )
        if info.album_id:
            self._enrich_from_album(info)
        info.cover_url = upscale_cover_url(info.cover_url)
        return info

    def _track_from_video(self, video_id: str) -> TrackInfo:
        self._pace()
        try:
            vd = (self._again_if_empty(self._yt.get_song, video_id) or {}).get("videoDetails") or {}
        except Exception as e:
            raise YouTubeError(f"Couldn't load video {video_id}: {e}") from e
        if not vd.get("title"):
            raise YouTubeError(f"This song isn't on YouTube any more ({video_id})")
        artist, title = split_video_title(vd["title"], vd.get("author"))
        try:
            duration = int(vd.get("lengthSeconds") or 0) or None
        except ValueError:
            duration = None
        cover = _best_thumb((vd.get("thumbnail") or {}).get("thumbnails"))
        return TrackInfo(video_id=video_id, title=title, artists=[artist] if artist else [],
                         duration_s=duration, cover_url=upscale_cover_url(cover), is_video=True)

    def _enrich_from_album(self, info: TrackInfo) -> None:
        self._pace()
        try:
            alb = self._again_if_empty(self._yt.get_album, info.album_id)
        except Exception as e:  # metadata is a nice-to-have; don't fail the download
            log.warning("Album lookup failed for %s: %s", info.album_id, e)
            return
        info.album = alb.get("title") or info.album
        info.year = alb.get("year") or info.year
        artists = [a["name"] for a in alb.get("artists") or [] if a.get("name")]
        info.album_artist = ", ".join(artists) or None
        tracks = alb.get("tracks") or []
        info.track_total = alb.get("trackCount") or len(tracks) or None
        for i, tr in enumerate(tracks, start=1):
            if tr.get("videoId") == info.video_id:
                info.track_number = tr.get("trackNumber") or i
                break
        album_cover = _best_thumb(alb.get("thumbnails"))
        if album_cover:  # square album art beats a 16:9 video frame
            info.cover_url = album_cover
        info.is_video = False

    def fetch_cover(self, url: str | None) -> bytes | None:
        if not url:
            return None
        _check_online()
        try:
            r = self._http.get(url, timeout=20)
            if r.status_code == 404 and "maxresdefault" in url:
                r = self._http.get(url.replace("maxresdefault", "hqdefault"), timeout=20)
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            log.warning("Cover art download failed: %s", e)
            return None

    @staticmethod
    def _format(quality: str, preferred_format: str) -> str:
        fmt = {
            "auto": "bestaudio",
            "high": "bestaudio",
            "standard": "bestaudio[abr<=160]/bestaudio",
        }[quality]
        if preferred_format == "m4a":
            fmt = f"bestaudio[ext=m4a]/{fmt}"
        elif preferred_format == "opus":
            fmt = f"bestaudio[acodec=opus]/{fmt}"
        return fmt

    def _cookie_file(self, cookie_dir: str) -> str | None:
        """The signed-in cookies as a temporary Netscape cookie file (for yt-dlp)."""
        if not self._auth:
            return None
        cookie = next((v for k, v in self._auth.items() if k.lower() == "cookie"), "")
        cookie_file = os.path.join(cookie_dir, "cookies.txt")
        with open(cookie_file, "w", encoding="utf-8") as f:
            f.write(cookie_header_to_netscape(cookie))
        if os.name != "nt":
            os.chmod(cookie_file, 0o600)
        return cookie_file

    def _note_premium(self, info: dict, video_id: str, cookie_file: str | None,
                      logger: "_YdlLogger | None" = None) -> None:
        """Tell premium.py whether YouTube offered the Premium formats for this song. Never stops
        anything: a lapsed Premium only means standard quality (and a notice). Not when yt-dlp
        couldn't solve YouTube's challenge: formats go missing then, Premium or not."""
        if logger is not None and logger.challenge_failed:
            return
        if not (self.account and cookie_file and info.get("formats")):
            return
        from . import premium
        try:
            check = premium.observe(self.account, premium.has_premium_formats(info["formats"]), video_id)
            if check:  # looks lapsed: does a song that had Premium formats still have them?
                import yt_dlp
                opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "cookiefile": cookie_file,
                        "logger": _YdlLogger(), "format": "bestaudio"}
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ref = ydl.extract_info(YTM_WATCH_URL.format(check), download=False)
                premium.confirm(self.account, premium.has_premium_formats(ref.get("formats") or []))
        except Exception as e:  # noqa: BLE001 - only a report; the download itself goes on
            log.info("Couldn't check Premium for %s: %s", video_id, e)

    def stream_info(self, video_id: str, quality: str = "auto",
                    preferred_format: str = "auto") -> "StreamInfo":
        """Where to fetch a song's audio right now (for playing before it's downloaded).
        The URL works for a few hours; it's never shown to phones, the PC relays it."""
        import yt_dlp
        _check_online()
        cookie_dir = tempfile.mkdtemp(prefix="dielify-")
        try:
            ylog = _YdlLogger()
            opts: dict = {"format": self._format(quality, preferred_format), "noplaylist": True,
                          "quiet": True, "no_warnings": False, "logger": ylog}
            cookie_file = self._cookie_file(cookie_dir)
            if cookie_file:
                opts["cookiefile"] = cookie_file
            for attempt in (1, 2):
                try:
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(YTM_WATCH_URL.format(video_id), download=False)
                    break
                except yt_dlp.utils.DownloadError as e:
                    if _changed(ylog, e):
                        _report(f"yt-dlp couldn't read YouTube's player ({video_id})")
                        raise YouTubeChanged(CHANGED_MESSAGE) from e
                    # YouTube sometimes refuses one of yt-dlp's page requests (403) and the
                    # audio formats go missing with it; asking again works (seen in Josh's log,
                    # where downloads recovered on their retry but instant play gave up).
                    if attempt == 2 or "Requested format is not available" not in str(e):
                        raise
                    log.info("No audio formats for %s this time, asking YouTube again", video_id)
            self._note_premium(info, video_id, cookie_file, ylog)
            # a failed challenge with some audio anyway (fallback formats): still look for a fix
            _report(f"yt-dlp couldn't read YouTube's player ({video_id}, fallback audio)"
                    if ylog.challenge_failed else None)
            fmt = (info.get("requested_formats") or [info])[0]
            url = fmt.get("url") or info.get("url")
            if not url:
                raise YouTubeError(f"YouTube has no audio for this song ({video_id})")
            ext = fmt.get("ext") or info.get("ext") or "webm"
            mime = {"m4a": "audio/mp4", "mp4": "audio/mp4", "webm": "audio/webm",
                    "opus": "audio/ogg"}.get(ext, "application/octet-stream")
            log.info("Streaming %s: format %s, %s kbps", video_id, fmt.get("format_id"), fmt.get("abr"))
            return StreamInfo(video_id=video_id, url=url, headers=dict(fmt.get("http_headers") or {}),
                              mime=mime, size=fmt.get("filesize") or fmt.get("filesize_approx"),
                              title=info.get("track") or info.get("title") or video_id,
                              artist=info.get("artist") or info.get("uploader"),
                              album=info.get("album"), available_at=float(fmt.get("available_at") or 0),
                              format_id=str(fmt.get("format_id") or ""), kbps=fmt.get("abr"),
                              degraded=ylog.challenge_failed)
        except yt_dlp.utils.DownloadError as e:
            raise YouTubeError(f"Can't play {video_id}: {e}") from e
        finally:
            shutil.rmtree(cookie_dir, ignore_errors=True)  # never leave cookies on disk

    # --- music videos (1 Dec 2026: streamed through the PC, never saved) -----------------------------------------

    VIDEO_FORMAT = ("bv*[vcodec^=avc1][height<=1080][protocol=https][ext=mp4]+ba[ext=m4a][protocol=https]"
                    "/bv*[vcodec^=avc1][protocol=https]+ba[protocol=https]")

    def video_streams(self, video_id: str) -> "VideoStreams":
        """Where a video's picture (H.264 up to 1080p) and sound (AAC) are right now. Played, never downloaded."""
        import yt_dlp
        _check_online()
        cookie_dir = tempfile.mkdtemp(prefix="dielify-")
        try:
            ylog = _YdlLogger()
            opts: dict = {"format": self.VIDEO_FORMAT, "noplaylist": True, "quiet": True, "no_warnings": False,
                          "logger": ylog}
            cookie_file = self._cookie_file(cookie_dir)
            if cookie_file:
                opts["cookiefile"] = cookie_file
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(YT_WATCH_URL.format(video_id), download=False)
            except yt_dlp.utils.DownloadError as e:
                if _changed(ylog, e):
                    _report(f"yt-dlp couldn't read YouTube's player ({video_id})")
                    raise YouTubeChanged(CHANGED_MESSAGE) from e
                raise YouTubeError(f"Can't play this video: {e}") from e
            parts = info.get("requested_formats") or []
            pic = next((f for f in parts if f.get("vcodec") not in (None, "none")), None)
            snd = next((f for f in parts if f.get("acodec") not in (None, "none") and f is not pic), None)
            if not pic or not snd:
                raise YouTubeError("YouTube has no video for this one")

            def one(f, kind):
                return StreamInfo(video_id=video_id, url=f["url"], headers=dict(f.get("http_headers") or {}),
                                  mime=("video/mp4" if kind == "v" else "audio/mp4"),
                                  size=f.get("filesize") or f.get("filesize_approx"), title=info.get("title") or video_id,
                                  available_at=float(f.get("available_at") or 0), format_id=str(f.get("format_id") or ""),
                                  kbps=f.get("tbr"))
            log.info("Video %s: picture %s (%sp), sound %s", video_id, pic.get("format_id"), pic.get("height"),
                     snd.get("format_id"))
            return VideoStreams(video_id=video_id, picture=one(pic, "v"), sound=one(snd, "a"),
                                title=info.get("track") or info.get("title") or video_id,
                                artist=info.get("artist") or info.get("uploader"),
                                duration_s=int(info.get("duration") or 0) or None,
                                width=pic.get("width"), height=pic.get("height"), thumbnail=info.get("thumbnail"))
        finally:
            shutil.rmtree(cookie_dir, ignore_errors=True)  # never leave cookies on disk

    def video_for(self, video_id: str, title: str, artist: str, duration_s: int | None = None) -> YTItem | None:
        """The official music video of a song: YouTube Music's own song <-> video link when it gives one (signed
        in), else an official video (OMV) by the same artist with the same title (no remix / live / fan upload),
        closest in length."""
        try:
            raw = self._call("Finding the video", self._yt._send_request, "next", {
                "enablePersistentPlaylistPanel": True, "isAudioOnly": False, "videoId": video_id,
                "playlistId": f"RDAMVM{video_id}"})
            text = json.dumps(raw)
            i = text.find('"counterpart"')
            if i >= 0:
                m = re.search(r'"videoId":\s*"([A-Za-z0-9_-]{11})"', text[i:i + 6000])
                if m and m.group(1) != video_id:
                    return YTItem("video", m.group(1), title, [artist] if artist else [], duration_s=duration_s)
        except Exception as e:  # noqa: BLE001 - only a shortcut: the search below still works
            log.info("No song/video link for %s: %s", video_id, e)
        from .library import song_title_key
        want = song_title_key(title)
        lead = (artist or "").split(",")[0].strip().lower()
        found = []
        raw = self._call("Finding the video", self._yt.search, f"{artist} {title}", filter="videos", limit=10)
        for x in raw or []:
            names = [a.get("name", "") for a in x.get("artists") or []]
            if not x.get("videoId") or x.get("videoType") != "MUSIC_VIDEO_TYPE_OMV":
                continue                                  # official videos only: no fan uploads, lyrics or live clips
            if song_title_key(x.get("title") or "") != want:
                continue                                  # the same song: not a remix, edit or another song
            if lead and not any(lead in a.lower() or a.lower() in lead for a in names):
                continue
            thumbs = x.get("thumbnails") or []
            found.append(YTItem("video", x["videoId"], x.get("title") or title, names,
                                duration_s=x.get("duration_seconds"), thumbnail=thumbs[-1]["url"] if thumbs else None))
        if not found:
            return None
        if duration_s:
            found.sort(key=lambda it: abs((it.duration_s or duration_s) - duration_s))
        return found[0]

    def fetch_audio(self, video_id: str, dest_dir: Path, quality: str = "auto",
                    preferred_format: str = "auto",
                    progress: ProgressFn | None = None) -> Path:
        """Download audio only, without re-encoding. Returns the file path."""
        import yt_dlp
        _check_online()

        fmt = self._format(quality, preferred_format)
        dest_dir.mkdir(parents=True, exist_ok=True)
        cookie_dir = tempfile.mkdtemp(prefix="dielify-")
        cookie_file = None
        ylog = _YdlLogger()
        try:
            opts: dict = {
                "format": fmt,
                "outtmpl": str(dest_dir / "%(id)s.%(ext)s"),
                "noplaylist": True,
                "quiet": True,
                "no_warnings": False,
                "noprogress": True,
                "sleep_interval_requests": min(self._delay, 2.0),
                "retries": 3,
                "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "best"}],
                "logger": ylog,
            }
            cookie_file = self._cookie_file(cookie_dir)
            if cookie_file:
                opts["cookiefile"] = cookie_file
            if progress:
                opts["progress_hooks"] = [progress]

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(YTM_WATCH_URL.format(video_id), download=True)
            self._note_premium(info, video_id, cookie_file, ylog)
            # a failed challenge with some audio anyway (fallback formats): still look for a fix
            _report(f"yt-dlp couldn't read YouTube's player ({video_id}, fallback audio)"
                    if ylog.challenge_failed else None)
            path = Path(info["requested_downloads"][0]["filepath"])
            if not path.exists():
                raise YouTubeError("yt-dlp reported success but no file was written")
            log.info("Got %s: format %s, %s kbps", video_id, info.get("format_id"),
                     info.get("abr"))
            return path
        except yt_dlp.utils.DownloadError as e:
            if _changed(ylog, e):
                _report(f"yt-dlp couldn't read YouTube's player ({video_id})")
                raise YouTubeChanged(CHANGED_MESSAGE) from e
            hint = ""
            if not shutil.which("deno") and not shutil.which("node"):
                hint = " (No JavaScript runtime found: install Deno, see README.)"
            raise YouTubeError(f"Download failed for {video_id}: {e}{hint}") from e
        finally:
            shutil.rmtree(cookie_dir, ignore_errors=True)  # never leave cookies on disk


@dataclass
class StreamInfo:
    video_id: str
    url: str
    headers: dict
    mime: str
    size: int | None
    title: str
    artist: str | None = None
    album: str | None = None
    available_at: float = 0.0  # YouTube refuses the address (403) before this time
    format_id: str = ""        # e.g. 774 = Premium Opus (self-tests show it)
    kbps: float | None = None
    degraded: bool = False     # YouTube's challenge failed: only fallback formats came back
    fetched_at: float = field(default_factory=time.time)


@dataclass
class VideoStreams:
    """A music video's picture and sound (fetched separately, played together), for VIDEO_TTL."""
    video_id: str
    picture: StreamInfo
    sound: StreamInfo
    title: str
    artist: str | None = None
    duration_s: int | None = None
    width: int | None = None
    height: int | None = None
    thumbnail: str | None = None
    fetched_at: float = field(default_factory=time.time)


class _YdlLogger:
    """Route yt-dlp output through logging (and keep it quiet by default). Remembers whether
    YouTube's JavaScript challenge couldn't be solved (= YouTube changed its player)."""
    def __init__(self) -> None:
        self.challenge_failed = False

    def debug(self, msg: str) -> None:
        log.debug(msg)

    def info(self, msg: str) -> None:
        log.debug(msg)

    def warning(self, msg: str) -> None:
        if "challenge solving failed" in msg or "Signature solving failed" in msg or (
                "[jsc]" in msg and "Error" in msg):
            self.challenge_failed = True
        log.warning(msg)

    def error(self, msg: str) -> None:
        log.error(msg)
