"""User settings stored as JSON in the app data folder.

Phase 4's GUI edits the same file through the same functions.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

from .paths import app_data_dir, default_library_root

QUALITIES = ("auto", "high", "standard")
FORMATS = ("auto", "m4a", "opus")


@dataclass
class Settings:
    library_root: str = ""
    # Podcast episodes (Josh, 30 Nov): a folder of their own, never inside the music folder, so nothing that reads
    # the music folder (Dielify's scan, other music apps) ever sees them. "" = not chosen yet: podcasts.ensure_folder
    # picks "Dielify Podcasts" beside the music folder and moves any episodes kept in the music folder there.
    podcasts_root: str = ""
    books_root: str = ""           # audiobooks (1.2): the same rule, "Dielify Audiobooks" beside the music folder
    quality: str = "auto"         # auto = best available (Premium: ~256k Opus)
    preferred_format: str = "auto"  # auto keeps whatever is best; never re-encodes
    active_profile: str = "default"
    request_delay_s: float = 1.5   # keep traffic modest and human-like
    server_port: int = 4747
    # "auto" = this PC's home-network and Tailscale addresses (+ localhost), or a
    # comma-separated list of IPs. Never all interfaces, never a public address.
    server_bind: str = "auto"
    # who may connect (1.0.14): "both" = home network + Tailscale, "home" = home network only, "tailscale" = Tailscale
    # only. This PC itself (the window, 127.0.0.1) always can.
    reach: str = "both"
    offline: bool = False          # True = never contact YouTube; the library still plays
    keep_awake: bool = False       # stop Windows sleeping when idle, so phones can reach it
    backup_folder: str = ""        # daily backups of Dielify's data go here; "" = off
    # False = nobody has chosen yet: Dielify turns backups on itself (next to the music
    # folder). Set once a folder is picked or backups are turned off, so "off" stays off.
    backup_chosen: bool = False
    deps_auto: bool = True         # Dielify updates yt-dlp / ytmusicapi / Deno itself (deps.py)
    setup_done: bool = False       # the first-start wizard was finished (or skipped)
    folders_flat_v: int = 0        # folders.flatten_all: household subfolders moved up once (1.0.15: not every start)
    books_rematch_v: int = 0       # bookmatch.rematch_once: books matched again once after the series fix (1 Dec)

    def __post_init__(self) -> None:
        if not self.library_root:
            self.library_root = str(default_library_root())

    def validate(self) -> None:
        if self.quality not in QUALITIES:
            raise ValueError(f"quality must be one of {QUALITIES}")
        if self.preferred_format not in FORMATS:
            raise ValueError(f"preferred_format must be one of {FORMATS}")
        if self.request_delay_s < 0:
            raise ValueError("request_delay_s cannot be negative")
        if not 1024 <= self.server_port <= 65535:
            raise ValueError("server_port must be between 1024 and 65535")
        if self.reach not in REACH:
            raise ValueError(f"reach must be one of {REACH}")
        if self.server_bind != "auto":
            for ip in self.server_bind.split(","):
                check_bind_address(ip.strip())

    def default_podcasts_root(self) -> Path:
        return Path(self.library_root).parent / "Dielify Podcasts"

    def podcasts_folder(self, store: str = "") -> Path:
        """Where podcast episodes are kept: <podcasts folder>/<show>/ (no household subfolder since 1.0.7: who
        follows what is in the database; folders.flatten moved older ones up)."""
        return Path(self.podcasts_root or self.default_podcasts_root())

    def default_books_root(self) -> Path:
        return Path(self.library_root).parent / "Dielify Audiobooks"

    def books_folder(self, store: str = "") -> Path:
        """Where audiobooks are: <audiobooks folder>/<Author>/<Series>/<Book>/ (or however you keep them, e.g.
        Libation's Title [ASIN]/), straight in the folder; whose books they are is the database's shelves."""
        return Path(self.books_root or self.default_books_root())

    def profile_library(self, profile: str | None = None) -> Path:
        """The music folder: songs straight in it (<music folder>/Artist/Album/...). One copy of each file for the
        whole PC; each person's library is a list in the database (Josh, 30 Nov). `profile` is ignored."""
        return Path(self.library_root)


TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")


REACH = ("both", "home", "tailscale")


def reach_allows(ip_text: str, reach: str) -> bool:
    """May a device at this address connect, given the "Who can connect" setting? This PC itself always may."""
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    if ip in TAILSCALE_NET:
        return reach in ("both", "tailscale")
    return reach in ("both", "home")


def is_allowed_bind(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Loopback, home-network (private) or Tailscale addresses only."""
    if ip.is_unspecified or ip.is_link_local:
        return False
    return ip.is_loopback or ip.is_private or ip in TAILSCALE_NET


def check_bind_address(text: str) -> None:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        raise ValueError(f"server_bind: '{text}' is not an IP address") from None
    if ip.is_unspecified:
        raise ValueError("server_bind: refusing to listen on all interfaces (0.0.0.0 / ::). "
                         "Use 'auto' or this PC's home-network / Tailscale address.")
    if not is_allowed_bind(ip):
        raise ValueError(f"server_bind: {ip} is not a private, Tailscale or loopback address; "
                         "Dielify is never exposed to the public internet.")


def settings_path() -> Path:
    return app_data_dir() / "settings.json"


log = logging.getLogger(__name__)
_lock = threading.RLock()     # one change at a time (two at once used to lose one)
_cache: dict = {}             # settings file path -> (mtime_ns, size, Settings)


def _read(path: Path) -> Settings:
    # Windows briefly refuses to open a file that's being replaced (saves happen from many threads)
    for attempt in range(40):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            break
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.05)
    known = {f.name for f in fields(Settings)}
    out = Settings(**{k: v for k, v in raw.items() if k in known})
    out.validate()
    return out


def load() -> Settings:
    """The settings (a copy: change it and save()). Read again only when the file changed. A
    damaged file falls back to the copy kept by the last good save (review, 29 Nov 2026: a broken
    settings.json used to stop Dielify from starting)."""
    path = settings_path()
    try:
        st = path.stat()
    except FileNotFoundError:
        return Settings()
    hit = _cache.get(str(path))
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return replace(hit[2])
    try:
        out = _read(path)
    except (ValueError, TypeError) as e:  # bad JSON, a wrong value: the last good copy
        good = path.with_name(path.name + ".bak")
        if not good.exists():
            raise
        log.error("settings.json is damaged (%s); using the copy from the last good save", e)
        out = _read(good)
        with _lock:
            shutil.copyfile(path, path.with_name(f"settings.damaged-{int(time.time())}.json"))
            shutil.copyfile(good, path)
        st = path.stat()
    _cache[str(path)] = (st.st_mtime_ns, st.st_size, out)
    return replace(out)


def save(s: Settings) -> None:
    s.validate()
    path = settings_path()
    with _lock:
        # write-then-rename so a crash never leaves a half-written settings file
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(asdict(s), f, indent=2)
        if path.exists():  # the copy load() falls back to (only a file that reads fine)
            try:
                _read(path)
                shutil.copyfile(path, path.with_name(path.name + ".bak"))
            except (OSError, ValueError, TypeError):
                pass
        # Windows refuses to replace a file another thread has open for reading at that
        # instant (background parts of Dielify read settings often): retry briefly.
        for attempt in range(40):
            try:
                os.replace(tmp, path)
                _cache.pop(str(path), None)
                return
            except PermissionError:
                if attempt == 39:
                    os.unlink(tmp)
                    raise
                time.sleep(0.05)


def set_value(key: str, value: str) -> Settings:
    with _lock:
        return _set_value(key, value)


def _set_value(key: str, value: str) -> Settings:
    s = load()
    types = {f.name: f.type for f in fields(Settings)}
    if key not in types:
        raise KeyError(f"Unknown setting '{key}'. Known: {', '.join(types)}")
    if key in ("library_root", "podcasts_root", "books_root") and value:
        value = str(Path(value).expanduser().resolve())
    current = getattr(s, key)
    if isinstance(current, bool):  # bool("false") would be True
        value = str(value).strip().lower() in ("1", "true", "yes", "on")
    setattr(s, key, type(current)(value))
    save(s)
    return s
