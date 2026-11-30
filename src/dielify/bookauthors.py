"""Authors' bios and photos for audiobooks (1.2 step 2). From Audnexus (Audible's author pages), looked up by name:
only the author's name leaves the PC. The name must match exactly (ignoring case, dots and spaces); several Audible
authors with that name = the one most results point at. Kept LOOK_AGAIN_S; photos saved in <data>/book_authors/.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import requests

from .library import connect
from .paths import app_data_dir

log = logging.getLogger(__name__)

UA = {"User-Agent": "Dielify (audiobook details)"}
TIMEOUT_S = 20
REGION = "au"
LOOK_AGAIN_S = 30 * 86400
PHOTO_HOSTS = ("m.media-amazon.com", "images-na.ssl-images-amazon.com")
PHOTO_MAX_BYTES = 8_000_000
PER_RUN = 40
_lock = threading.Lock()


def key(name: str) -> str:
    n = unicodedata.normalize("NFKC", name).casefold()
    return re.sub(r"[\s.\-_']+", "", n)


def photos_dir() -> Path:
    p = app_data_dir() / "book_authors"
    p.mkdir(parents=True, exist_ok=True)
    return p


def info(name: str) -> dict | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM book_authors WHERE key = ?", (key(name),)).fetchone()
    return dict(r) if r else None


def photo_path(name: str) -> Path | None:
    r = info(name)
    if not r or not r.get("photo"):
        return None
    p = photos_dir() / r["photo"]
    return p if p.is_file() else None


def _get(url: str, params: dict | None = None):
    r = requests.get(url, params=params, headers=UA, timeout=TIMEOUT_S)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def _photo(k: str, url: str | None) -> str | None:
    if not url:
        return None
    u = urlparse(url)
    host = u.hostname or ""
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in PHOTO_HOSTS):
        return None
    r = requests.get(url, headers=UA, timeout=TIMEOUT_S, stream=True)
    if r.status_code != 200:
        return None
    data = b""
    for chunk in r.iter_content(1 << 16):
        data += chunk
        if len(data) > PHOTO_MAX_BYTES:
            return None
    name = f"{k[:60] or 'author'}.jpg"
    (photos_dir() / name).write_bytes(data)
    return name


def lookup(name: str, fetch=None) -> dict:
    """Look the author up now (and remember the answer, found or not). fetch(url, params) is for tests."""
    get = fetch or _get
    k = key(name)
    found, asin, desc, photo = 0, None, None, None
    hits = get("https://api.audnex.us/authors", {"name": name, "region": REGION}) or []
    same = [h.get("asin") for h in hits if isinstance(h, dict) and h.get("asin") and key(h.get("name") or "") == k]
    if same:
        asin = Counter(same).most_common(1)[0][0]
        d = get(f"https://api.audnex.us/authors/{asin}", {"region": REGION}) or {}
        desc = re.sub(r"<[^>]+>", " ", d.get("description") or "").strip()[:5000] or None
        try:
            photo = _photo(k, d.get("image")) if fetch is None else None
        except requests.RequestException:
            photo = None
        found = 1
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO book_authors (key, name, asin, description, photo, found, looked_at) "
                     "VALUES (?,?,?,?,?,?,?)", (k, name, asin, desc, photo, found, time.time()))
    return info(name) or {}


def refresh(names: list[str], limit: int = PER_RUN) -> int:
    """Look up authors not looked up yet (or not for LOOK_AGAIN_S). One at a time; stops at the first failure."""
    if not _lock.acquire(blocking=False):
        return 0
    try:
        now, n = time.time(), 0
        for name in sorted({x for x in names if x and x != "Unknown author"}, key=str.casefold):
            r = info(name)
            if r and now - r["looked_at"] < LOOK_AGAIN_S:
                continue
            try:
                lookup(name)
            except Exception:  # noqa: BLE001 - offline: again next time
                log.info("Books: couldn't look up the author %s", name)
                break
            n += 1
            if n >= limit:
                break
            time.sleep(1)
        return n
    finally:
        _lock.release()


def all_author_names() -> list[str]:
    from . import books
    with connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT file_meta, chosen FROM books")]
    return sorted({a for r in rows for a in books.details(r)["authors"]}, key=str.casefold)


def refresh_soon(names: list[str]) -> None:
    threading.Thread(target=refresh, args=(names, 5), name="book-authors", daemon=True).start()
