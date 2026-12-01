"""Live radio (Josh, 1 Dec 2026): stations from radio-browser.info (a free, open directory; no account), played
through the PC like everything else, so every player (PC, phone, car, TV, a Cast speaker) gets one plain audio stream.

- Directory: name / genre / country search, popular stations, one station by id. Stations are kept in radio_stations
  so favourites and recent ones still show when the directory can't be reached. Only the station id goes out when a
  station starts (radio-browser counts plays that way); nothing about the household.
- Streams: Icecast / Shoutcast streams are relayed; the song names they send inside the stream ("ICY" metadata) are
  read and taken out. HLS stations (ABC: triple j, Double J, ...) are a list of 10 s pieces: the PC fetches them and
  FFmpeg joins them into one AAC stream (audio copied, never re-encoded). Every address and redirect must be on the
  internet (rss.open_url), never this PC or the home network.
- On air: the song name from the stream, or for ABC stations their public plays API (the HLS streams carry none).
- Kids: only the stations a parent picked (kids.Controls.radio_stations), and quiet hours.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Iterator
from urllib.parse import urljoin

import requests

from . import __version__, rss
from .library import connect

log = logging.getLogger(__name__)

SERVERS = ("de1", "de2", "fi1", "nl1", "at1")   # radio-browser.info's mirrors; the first that answers is used
TIMEOUT_S = 15
CACHE_S = 6 * 3600                               # directory lists are re-read after this
MAX_STREAMS = 8                                  # stations relayed at once (each holds a thread; FFmpeg for HLS)
CHUNK = 16 * 1024
ON_AIR_FRESH_S = 12 * 60                         # a song name older than this is gone (the song has ended)
ABC_PLAYS = "https://music.abcradio.net.au/api/v1/plays/search.json"
ABC_STATIONS = [  # (words in the station's name, the ABC plays API's station key); first match wins
    ("unearthed", "unearthed"), ("triple j", "triplej"), ("triplej", "triplej"), ("double j", "doublej"),
    ("abc jazz", "jazz"), ("abc classic", "classic"), ("abc country", "country"),
]
UA = {"User-Agent": f"Dielify/{__version__} (+https://github.com/dielman/dielify-releases)"}


class RadioError(Exception):
    pass


@dataclass
class Station:
    id: str
    name: str
    url: str
    homepage: str | None = None
    favicon: str | None = None
    tags: list[str] = field(default_factory=list)
    country: str | None = None
    countrycode: str | None = None
    codec: str | None = None
    bitrate: int = 0
    hls: bool = False
    votes: int = 0

    @classmethod
    def from_directory(cls, d: dict) -> "Station":
        url = d.get("url_resolved") or d.get("url") or ""
        return cls(id=d["stationuuid"], name=(d.get("name") or "").strip() or "Radio station", url=url,
                   homepage=d.get("homepage") or None, favicon=d.get("favicon") or None,
                   tags=[t.strip() for t in (d.get("tags") or "").split(",") if t.strip()][:8],
                   country=d.get("country") or None, countrycode=(d.get("countrycode") or None),
                   codec=d.get("codec") or None, bitrate=int(d.get("bitrate") or 0),
                   hls=bool(d.get("hls")) or ".m3u8" in url.lower(), votes=int(d.get("votes") or 0))


# --- the directory ---------------------------------------------------------------------------------------------------

_server: list[str] = []


def _get(path: str, params: dict | None = None, http=None):
    http = http or requests
    order = _server + [s for s in SERVERS if s not in _server]
    last: Exception | None = None
    for host in order:
        try:
            r = http.get(f"https://{host}.api.radio-browser.info/json/{path}", params=params, headers=UA,
                         timeout=TIMEOUT_S)
            r.raise_for_status()
            if not _server or _server[0] != host:
                _server[:] = [host]
            return r.json()
        except (requests.RequestException, ValueError) as e:
            last = e
    raise RadioError("The radio directory isn't answering. Try again in a moment.") from last


def _keep(stations: list[Station]) -> None:
    now = time.time()
    with connect() as conn:
        conn.executemany("INSERT OR REPLACE INTO radio_stations (id, data, cached_at) VALUES (?, ?, ?)",
                         [(s.id, json.dumps(asdict(s)), now) for s in stations])


def _playable(rows: list[dict]) -> list[Station]:
    out = []
    for d in rows:
        if not d.get("stationuuid") or not (d.get("url_resolved") or d.get("url")):
            continue
        if str(d.get("lastcheckok", 1)) == "0":
            continue
        out.append(Station.from_directory(d))
    return out


_lists: dict[str, tuple[float, list[Station]]] = {}


def _cached_list(key: str, fetch) -> list[Station]:
    hit = _lists.get(key)
    if hit and time.time() - hit[0] < CACHE_S:
        return hit[1]
    try:
        stations = fetch()
    except RadioError:
        if hit:
            return hit[1]
        raise
    _keep(stations)
    _lists[key] = (time.time(), stations)
    return stations


def search(q: str = "", tag: str = "", country: str = "", limit: int = 40, http=None) -> list[Station]:
    """Stations by name, genre and / or country (two letters), most played first."""
    params = {"order": "clickcount", "reverse": "true", "hidebroken": "true", "limit": max(1, min(limit, 100))}
    if q.strip():
        params["name"] = q.strip()
    if tag.strip():
        params["tag"] = tag.strip().lower()
    if country.strip():
        params["countrycode"] = country.strip().upper()[:2]
    key = "search:" + json.dumps(params, sort_keys=True)
    return _cached_list(key, lambda: _playable(_get("stations/search", params, http)))


def popular(country: str = "", limit: int = 30, http=None) -> list[Station]:
    return search(country=country, limit=limit, http=http)


GENRES = ["pop", "rock", "hits", "dance", "hip hop", "indie", "jazz", "classical", "country", "news", "talk",
          "80s", "90s", "chillout", "electronic", "metal", "kids"]


def station(station_id: str, http=None) -> Station | None:
    """One station: the copy kept here if it's under a day old, else the directory's (kept copy if that fails)."""
    with connect() as conn:
        row = conn.execute("SELECT data, cached_at FROM radio_stations WHERE id = ?", (station_id,)).fetchone()
    kept = Station(**json.loads(row["data"])) if row else None
    if kept and time.time() - row["cached_at"] < 24 * 3600:
        return kept
    try:
        found = _playable(_get("stations/byuuid", {"uuids": station_id}, http))
    except RadioError:
        return kept
    if found:
        _keep(found)
        return found[0]
    return kept


def kept(ids: list[str]) -> dict[str, Station]:
    if not ids:
        return {}
    with connect() as conn:
        rows = conn.execute(f"SELECT id, data FROM radio_stations WHERE id IN ({','.join('?' * len(ids))})",
                            ids).fetchall()
    return {r["id"]: Station(**json.loads(r["data"])) for r in rows}


def count_play(station_id: str, http=None) -> None:
    """radio-browser asks apps to say when a station starts (its popularity list); only the station id goes out."""
    def go():
        try:
            _get(f"url/{station_id}", http=http)
        except RadioError:
            pass
    threading.Thread(target=go, name="radio-click", daemon=True).start()


# --- favourites and recent, per person -------------------------------------------------------------------------------

def favourites(profile: str) -> list[Station]:
    with connect() as conn:
        ids = [r[0] for r in conn.execute("SELECT station_id FROM radio_favourites WHERE profile = ? "
                                          "ORDER BY position, added_at", (profile,))]
    have = kept(ids)
    return [have[i] for i in ids if i in have]


def favourite_ids(profile: str) -> set[str]:
    with connect() as conn:
        return {r[0] for r in conn.execute("SELECT station_id FROM radio_favourites WHERE profile = ?", (profile,))}


def set_favourite(profile: str, station_id: str, on: bool) -> None:
    with connect() as conn:
        if on:
            pos = conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM radio_favourites WHERE profile = ?",
                               (profile,)).fetchone()[0]
            conn.execute("INSERT OR IGNORE INTO radio_favourites (profile, station_id, position, added_at) "
                         "VALUES (?, ?, ?, ?)", (profile, station_id, pos, time.time()))
        else:
            conn.execute("DELETE FROM radio_favourites WHERE profile = ? AND station_id = ?", (profile, station_id))


def played(profile: str, station_id: str) -> None:
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO radio_recent (profile, station_id, played_at) VALUES (?, ?, ?)",
                     (profile, station_id, time.time()))
        conn.execute("DELETE FROM radio_recent WHERE profile = ? AND station_id NOT IN (SELECT station_id FROM "
                     "radio_recent WHERE profile = ? ORDER BY played_at DESC LIMIT 20)", (profile, profile))


def recent(profile: str, limit: int = 12) -> list[Station]:
    with connect() as conn:
        ids = [r[0] for r in conn.execute("SELECT station_id FROM radio_recent WHERE profile = ? "
                                          "ORDER BY played_at DESC LIMIT ?", (profile, limit))]
    have = kept(ids)
    return [have[i] for i in ids if i in have]


# --- what's on air ---------------------------------------------------------------------------------------------------

@dataclass
class OnAir:
    text: str | None = None      # as the station sends it, e.g. "Artist - Title"
    artist: str | None = None
    title: str | None = None
    at: float = 0.0


_on_air: dict[str, OnAir] = {}
_abc_cache: dict[str, tuple[float, OnAir]] = {}


def split_title(text: str) -> tuple[str | None, str | None]:
    """"Artist - Title" (the usual stream title) -> (artist, title); anything else -> (None, text)."""
    text = (text or "").strip()
    m = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", text)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return None, text or None


def note_on_air(station_id: str, text: str) -> None:
    text = (text or "").strip().strip("'\"")
    if not text:
        return
    artist, title = split_title(text)
    _on_air[station_id] = OnAir(text, artist, title, time.time())


def abc_key(name: str) -> str | None:
    n = (name or "").lower()
    if "abc" not in n and "triple j" not in n and "double j" not in n and "triplej" not in n:
        return None
    for words, key in ABC_STATIONS:
        if words in n:
            return key
    return None


def _abc_on_air(key: str, http=None) -> OnAir:
    hit = _abc_cache.get(key)
    if hit and time.time() - hit[0] < 20:
        return hit[1]
    http = http or requests
    out = OnAir()
    try:
        r = http.get(ABC_PLAYS, params={"station": key, "limit": 1, "order": "desc"}, headers=UA, timeout=TIMEOUT_S)
        r.raise_for_status()
        items = r.json().get("items") or []
        if items:
            it = items[0]
            rec = it.get("recording") or {}
            title = rec.get("title")
            artist = ", ".join(a.get("name", "") for a in rec.get("artists") or [] if a.get("type", "primary") ==
                               "primary" and a.get("name")) or None
            when = it.get("played_time")
            at = datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp() if when else time.time()
            length = (rec.get("duration") or 0)
            if title and time.time() - at < max(ON_AIR_FRESH_S, length + 60):
                out = OnAir(f"{artist} - {title}" if artist else title, artist, title, at)
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        log.info("ABC plays for %s: %s", key, e)
    _abc_cache[key] = (time.time(), out)
    return out


def on_air(st: Station, http=None) -> OnAir:
    key = abc_key(st.name)
    if key:
        return _abc_on_air(key, http)
    now = _on_air.get(st.id)
    if now and time.time() - now.at < ON_AIR_FRESH_S:
        return now
    return OnAir()


# --- playing ---------------------------------------------------------------------------------------------------------

_streams = threading.BoundedSemaphore(MAX_STREAMS)


def _open(url: str, headers: dict | None = None):
    try:
        r = rss.open_url(url, {**UA, **(headers or {})})
    except rss.FeedError as e:
        raise RadioError(str(e).replace("podcast feeds", "radio stations")) from e
    except requests.RequestException as e:
        raise RadioError("Couldn't reach the station. Try again in a moment.") from e
    if r.status_code != 200:
        r.close()
        raise RadioError(f"The station wouldn't send its stream (error {r.status_code})")
    return r


def _playlist_target(r, url: str) -> str | None:
    """A .pls / .m3u playlist (not HLS): the first stream address in it."""
    ctype = (r.headers.get("content-type") or "").lower()
    if not any(x in ctype for x in ("scpls", "x-mpegurl", "audio/mpegurl", "text/plain")) and \
            not re.search(r"\.(pls|m3u)(\?|$)", url, re.I):
        return None
    body = r.raw.read(64 * 1024, decode_content=True).decode("utf-8", "replace")
    r.close()
    if "#EXT-X-" in body:
        return "HLS"
    for line in body.splitlines():
        line = line.strip()
        m = re.match(r"^File\d+=(.+)$", line, re.I)
        if m:
            return m.group(1).strip()
        if line and not line.startswith("#") and re.match(r"^https?://", line):
            return line
    raise RadioError("The station's playlist has no stream in it")


def _icy(r, station_id: str) -> Iterator[bytes]:
    """The stream without the song names mixed into it (saved for on_air)."""
    metaint = int(r.headers.get("icy-metaint") or 0)
    raw = r.raw
    try:
        if not metaint:
            while True:
                chunk = raw.read(CHUNK, decode_content=True)
                if not chunk:
                    return
                yield chunk
        while True:
            left = metaint
            while left:
                chunk = raw.read(min(left, CHUNK), decode_content=True)
                if not chunk:
                    return
                left -= len(chunk)
                yield chunk
            n = raw.read(1)
            if not n:
                return
            size = n[0] * 16
            if size:
                meta = b""
                while len(meta) < size:
                    part = raw.read(size - len(meta))
                    if not part:
                        return
                    meta += part
                m = re.search(rb"StreamTitle='(.*?)';", meta, re.S)
                if m:
                    note_on_air(station_id, m.group(1).decode("utf-8", "replace"))
    finally:
        r.close()


def _variant(master_url: str, body: str) -> str:
    """The best audio-only variant of an HLS master list (or the list itself if it is already a media list)."""
    if "#EXT-X-STREAM-INF" not in body:
        return master_url
    best, best_bw, take = None, -1, None
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("#EXT-X-STREAM-INF"):
            m = re.search(r"BANDWIDTH=(\d+)", line)
            take = int(m.group(1)) if m else 0
        elif take is not None and line and not line.startswith("#"):
            if take > best_bw:
                best, best_bw = urljoin(master_url, line), take
            take = None
    if not best:
        raise RadioError("The station's stream list is empty")
    return best


def _text(url: str) -> tuple[str, str]:
    r = _open(url)
    with r:
        data = r.raw.read(512 * 1024, decode_content=True)
        return r.url or url, data.decode("utf-8", "replace")


def _hls_pieces(url: str, stop: threading.Event) -> Iterator[bytes]:
    """The pieces of a live HLS stream, in order, as they appear (starting with the last three)."""
    base, body = _text(url)
    media = _variant(base, body)
    seen: set[str] = set()
    first = True
    while not stop.is_set():
        murl, mbody = _text(media)
        if "#EXT-X-KEY" in mbody and "METHOD=NONE" not in mbody:
            raise RadioError("This station's stream is encrypted; Dielify can't play it")
        target = 10.0
        m = re.search(r"#EXT-X-TARGETDURATION:(\d+(?:\.\d+)?)", mbody)
        if m:
            target = float(m.group(1))
        pieces = [urljoin(murl, ln.strip()) for ln in mbody.splitlines() if ln.strip() and not ln.startswith("#")]
        if first:
            pieces = pieces[-3:]
            first = False
        new = [p for p in pieces if p not in seen]
        for p in new:
            seen.add(p)
            r = _open(p)
            with r:
                for chunk in r.iter_content(CHUNK):
                    if stop.is_set():
                        return
                    yield chunk
        if len(seen) > 200:
            seen = set(pieces)
        if "#EXT-X-ENDLIST" in mbody:
            return
        stop.wait(max(1.0, target / 2) if not new else max(1.0, target * 0.8))


def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def _hls(url: str) -> Iterator[bytes]:
    """An HLS station as one AAC stream: the pieces go into FFmpeg, AAC (ADTS) comes out; nothing is re-encoded."""
    exe = ffmpeg()
    if not exe:
        raise RadioError("FFmpeg is missing, so this station can't play (reinstall Dielify)")
    stop = threading.Event()
    pieces = _hls_pieces(url, stop)
    first = next(pieces)   # fails here (before anything is sent) if the station can't be reached
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    proc = subprocess.Popen([exe, "-hide_banner", "-loglevel", "error", "-f", "mpegts", "-i", "pipe:0",
                             "-vn", "-c:a", "copy", "-f", "adts", "pipe:1"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=flags)

    def feed():
        try:
            proc.stdin.write(first)
            for chunk in pieces:
                proc.stdin.write(chunk)
        except (OSError, ValueError, RadioError) as e:
            if not stop.is_set():
                log.info("Radio stream ended: %s", e)
        except requests.RequestException as e:
            log.info("Radio stream interrupted: %s", e)
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    feeder = threading.Thread(target=feed, name="radio-hls", daemon=True)
    feeder.start()
    try:
        while True:
            out = proc.stdout.read1(CHUNK) if hasattr(proc.stdout, "read1") else proc.stdout.read(CHUNK)
            if not out:
                return
            yield out
    finally:
        stop.set()
        proc.kill()
        proc.wait(timeout=5)


def open_stream(st: Station) -> tuple[str, Iterator[bytes]]:
    """(media type, the bytes) of a station, from now on. RadioError when it can't be played; the caller sends the
    bytes and closing the iterator stops the station."""
    if not _streams.acquire(blocking=False):
        raise RadioError("Too many stations are playing at once on this PC. Stop one and try again.")
    try:
        url, kind = st.url, "hls" if st.hls else None
        if kind != "hls":
            r = _open(url, {"Icy-MetaData": "1"})
            target = _playlist_target(r, url)
            if target == "HLS":
                kind = "hls"
            elif target:
                r = _open(target, {"Icy-MetaData": "1"})
            if kind != "hls":
                ctype = (r.headers.get("content-type") or "audio/mpeg").split(";")[0].strip().lower()
                if "mpegurl" in ctype:
                    r.close()
                    kind = "hls"
                else:
                    if ctype in ("audio/aacp", "audio/x-aac"):
                        ctype = "audio/aac"
                    if not ctype.startswith("audio/") and ctype not in ("application/ogg",):
                        ctype = "audio/mpeg"
                    return ctype, _released(_icy(r, st.id))
        return "audio/aac", _released(_primed(_hls(url)))
    except BaseException:
        _streams.release()
        raise


def _primed(it: Iterator[bytes]) -> Iterator[bytes]:
    """Starts the stream now, so a station that can't be reached fails before anything is sent."""
    first = next(it, b"")
    if not first:
        raise RadioError("The station sent nothing")

    def rest():
        try:
            yield first
            yield from it
        finally:
            it.close()
    return rest()


def _released(it: Iterator[bytes]) -> Iterator[bytes]:
    """Hands the bytes on; frees the station's place when the listener goes."""
    started = time.time()
    try:
        yield from it
    except (requests.RequestException, OSError, RadioError) as e:
        log.info("Radio stream stopped after %.0f s: %s", time.time() - started, e)
    finally:
        try:
            it.close()
        finally:
            _streams.release()


# --- the PC's country --------------------------------------------------------------------------------------------------

def home_country() -> str:
    """Two letters for "stations near you": Windows' region setting (e.g. AU), else none."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(16)
        if ctypes.windll.kernel32.GetUserDefaultGeoName(buf, 16):  # type: ignore[attr-defined]
            code = buf.value.strip().upper()
            if re.fullmatch(r"[A-Z]{2}", code):
                return code
    except (AttributeError, OSError):
        pass
    return ""
