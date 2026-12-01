"""Podcasts by RSS link (1.1 step 6, Josh 30 Nov 2026): any podcast's feed, its episodes are the show's own
audio files (downloaded straight from where the show keeps them, not through YouTube).

Safety: the PC fetches an address a person typed, so only public http(s) addresses (never this PC or the home
network), at most FEED_MAX_BYTES for a feed and EPISODE_MAX_BYTES for an episode, and plain XML parsing (Python's
parser fetches no external entities; the bundled expat refuses runaway entity expansion).
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse

import requests

FEED_MAX_BYTES = 20_000_000
EPISODE_MAX_BYTES = 1_500_000_000
TIMEOUT_S = 30
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
UA = {"User-Agent": "Dielify (podcast feed reader)"}


class FeedError(Exception):
    """Something wrong with a feed. The message is for the person."""


def show_id(feed_url: str) -> str:
    return "rss-" + hashlib.sha1(feed_url.strip().encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


def episode_id(show: str, key: str) -> str:
    return "rss-" + hashlib.sha1(f"{show}|{key}".encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


def check_address(url: str) -> str:
    """The URL if it's a public http(s) address; FeedError otherwise (this PC / home network / odd schemes)."""
    url = (url or "").strip()
    if url.startswith("feed://"):
        url = "https://" + url[7:]
    if not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I):
        url = "https://" + url  # typed without http(s)://
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise FeedError("That isn't a web address")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except OSError as e:
        raise FeedError(f"Couldn't find {u.hostname}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise FeedError("Dielify only reads podcast feeds from the internet, not from this PC or your home network")
    return url


def _peer_is_public(r) -> bool:
    """The address the request really connected to is on the internet. check_address looks the name up before the
    request does its own lookup, so a name whose answer changes in between ("DNS rebinding") could otherwise reach
    this PC or the home network (review 1 Dec 2026)."""
    conn = getattr(getattr(r, "raw", None), "connection", None)
    sock = getattr(conn, "sock", None)
    if sock is None:
        return True   # nothing to look at (a test's pretend response, or the body was already read)
    try:
        return ipaddress.ip_address(sock.getpeername()[0]).is_global
    except (OSError, ValueError):
        return False


def open_url(url: str, extra_headers: dict | None = None, http=None):
    """A streaming GET of a public address; each redirect is checked too (podcast hosts often redirect through
    tracking addresses). Returns the final response, whatever its status."""
    http = http or requests
    for _ in range(8):
        url = check_address(url)
        r = http.get(url, headers={**UA, **(extra_headers or {})}, timeout=TIMEOUT_S, stream=True, allow_redirects=False)
        if not _peer_is_public(r):
            r.close()
            raise FeedError("Dielify only reads podcast feeds from the internet, not from this PC or your home network")
        if r.status_code in (301, 302, 303, 307, 308):
            nxt = r.headers.get("location")
            r.close()
            if not nxt:
                raise FeedError("The address redirects nowhere")
            url = urljoin(url, nxt)
            continue
        return r
    raise FeedError("Too many redirects")


def _get(url: str, max_bytes: int, stream_to=None, http=None):
    """GET a public address (each redirect is checked too). Returns the bytes, or writes them to stream_to."""
    r = open_url(url, http=http)
    if r.status_code != 200:
        r.close()
        raise FeedError(f"The address answered HTTP {r.status_code}")
    total, chunks = 0, []
    with r:
        for chunk in r.iter_content(1 << 16):
            total += len(chunk)
            if total > max_bytes:
                raise FeedError("That's too big for a podcast feed" if stream_to is None else "That episode is too big")
            if stream_to is not None:
                stream_to.write(chunk)
            else:
                chunks.append(chunk)
    return None if stream_to is not None else b"".join(chunks)


def _text(el, *names) -> str | None:
    for n in names:
        x = el.find(n)
        if x is not None and (x.text or "").strip():
            return x.text.strip()
    return None


def duration_s(text: str | None) -> int | None:
    if not text:
        return None
    text = text.strip()
    if text.isdigit():
        return int(text)
    parts = text.split(":")
    if all(p.isdigit() for p in parts) and 1 < len(parts) <= 3:
        n = 0
        for p in parts:
            n = n * 60 + int(p)
        return n
    return None


def _clean(html: str | None, limit: int = 2000) -> str | None:
    if not html:
        return None
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()[:limit] or None


def parse(feed_url: str, data: bytes) -> dict:
    """A show and its episodes (newest first), in the same shape as yt_adapter.podcast()."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise FeedError("That address isn't a podcast feed (RSS)") from e
    ch = root.find("channel")
    if ch is None:
        raise FeedError("That address isn't a podcast feed (RSS)")
    sid = show_id(feed_url)
    img = ch.find(f"{ITUNES}image")
    show_art = (img.get("href") if img is not None else None) or _text(ch, "image/url")
    eps = []
    for it in ch.findall("item"):
        enc = it.find("enclosure")
        audio = enc.get("url") if enc is not None else None
        if not audio:
            continue
        key = _text(it, "guid") or audio
        published, sort_key = None, 0.0
        pub = _text(it, "pubDate")
        if pub:
            try:
                dt = parsedate_to_datetime(pub)
                published, sort_key = dt.strftime("%b %d, %Y").replace(" 0", " "), dt.timestamp()
            except (TypeError, ValueError):
                published = pub[:30]
        ex = (_text(it, f"{ITUNES}explicit") or _text(ch, f"{ITUNES}explicit") or "").lower()
        ep_img = it.find(f"{ITUNES}image")
        eps.append({
            "video_id": episode_id(sid, key), "title": _text(it, "title") or "Episode",
            "description": _clean(_text(it, f"{ITUNES}summary", "description")),
            "duration_s": duration_s(_text(it, f"{ITUNES}duration")), "date": published,
            "published_at": sort_key or None,
            "thumbnail": (ep_img.get("href") if ep_img is not None else None) or show_art,
            "audio_url": audio, "mime": (enc.get("type") or "audio/mpeg"),
            "explicit": ex in ("yes", "true", "explicit"), "_sort": sort_key,
        })
    eps.sort(key=lambda e: e["_sort"], reverse=True)
    for e in eps:
        e.pop("_sort", None)
    return {"id": sid, "title": _text(ch, "title") or "Podcast",
            "author": _text(ch, f"{ITUNES}author", "managingEditor"), "description": _clean(_text(ch, "description", f"{ITUNES}summary")),
            "thumbnail": show_art, "saved": False, "episodes": eps, "feed_url": feed_url}


def fetch(feed_url: str, http=None) -> dict:
    """Read a feed (public addresses only) into a show."""
    feed_url = check_address(feed_url)
    return parse(feed_url, _get(feed_url, FEED_MAX_BYTES, http=http))


def download(audio_url: str, into, http=None) -> None:
    """An episode's audio file, straight from the show's host."""
    _get(audio_url, EPISODE_MAX_BYTES, stream_to=into, http=http)


def ext_for(audio_url: str, mime: str | None) -> str:
    path = urlparse(audio_url).path.lower()
    for ext in (".mp3", ".m4a", ".aac", ".ogg", ".opus", ".mp4"):
        if path.endswith(ext):
            return ".m4a" if ext == ".mp4" else ext
    return {"audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".aac", "audio/ogg": ".ogg",
            "audio/opus": ".opus"}.get((mime or "").split(";")[0].strip().lower(), ".mp3")


def stale(updated_at: float | None, max_age_s: float = 3600) -> bool:
    return not updated_at or time.time() - updated_at > max_age_s
