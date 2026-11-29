"""Podcasts (1.1, Josh 30 Nov 2026): shows and episodes from YouTube Music (RSS links come in a later step).

- Shows and episodes are remembered in podcast_shows / podcast_episodes; who follows what in podcast_subs.
- A person's YouTube Music subscriptions and Dielify's are the same list (two-way, like playlists): subscribing
  in Dielify adds the show to YouTube Music's library at once; a sync takes YouTube Music's list. A kids
  account's subscriptions stay in Dielify (its YouTube calls use the parent's sign-in).
- Downloaded episodes live in <music folder>/<store>/Podcasts/<show>/ ; the library scan skips that folder, so
  episodes never become songs (stats, mixes, recaps, Liked songs and discovery are music only).
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from pathlib import Path

from .library import connect, library_for, person, signin_of
from .paths import safe_name

log = logging.getLogger(__name__)

FOLDER = "Podcasts"          # inside each store's folder; Library.scan skips it
SYNC_EVERY_S = 15 * 60


# --- shows and episodes ---------------------------------------------------------------------------

def remember_show(show: dict) -> None:
    """Keep a show and its episodes (from YouTube Music) so they can be listed and downloaded later."""
    now = time.time()
    with connect() as conn:
        conn.execute("INSERT INTO podcast_shows (id, title, author, description, thumbnail, source, updated_at) "
                     "VALUES (?,?,?,?,?,'yt',?) ON CONFLICT(id) DO UPDATE SET title=excluded.title, "
                     "author=excluded.author, description=excluded.description, thumbnail=excluded.thumbnail, "
                     "updated_at=excluded.updated_at",
                     (show["id"], show.get("title") or "", show.get("author"), show.get("description"),
                      show.get("thumbnail"), now))
        for n, e in enumerate(show.get("episodes") or []):
            conn.execute("INSERT INTO podcast_episodes (id, show_id, title, description, published, duration_s, "
                         "thumbnail, seen_at) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                         "title=excluded.title, description=excluded.description, duration_s=excluded.duration_s, "
                         "thumbnail=excluded.thumbnail, published=COALESCE(excluded.published, published)",
                         (e["video_id"], show["id"], e.get("title") or "", e.get("description"), e.get("date"),
                          e.get("duration_s"), e.get("thumbnail"), now - n))  # newest first: newest seen last


def show_row(show_id: str) -> dict | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM podcast_shows WHERE id = ?", (show_id,)).fetchone()
    return dict(r) if r else None


def episode_row(episode_id: str) -> dict | None:
    with connect() as conn:
        r = conn.execute("SELECT e.*, s.title AS show_title, s.author AS show_author FROM podcast_episodes e "
                         "LEFT JOIN podcast_shows s ON s.id = e.show_id WHERE e.id = ?", (episode_id,)).fetchone()
    return dict(r) if r else None


def is_episode(video_id: str) -> bool:
    """A podcast episode (not a song): never downloaded into the music library."""
    with connect() as conn:
        return conn.execute("SELECT 1 FROM podcast_episodes WHERE id = ?", (video_id,)).fetchone() is not None


def downloaded(episode_ids: list[str], store: str) -> dict[str, str]:
    """Episode id -> its file (relative to the store), for the ones on this PC."""
    if not episode_ids:
        return {}
    with connect() as conn:
        rows = conn.execute(f"SELECT id, relpath FROM podcast_episodes WHERE store = ? COLLATE NOCASE AND relpath IS "
                            f"NOT NULL AND id IN ({','.join('?' * len(episode_ids))})", (store, *episode_ids)).fetchall()
    return {r["id"]: r["relpath"] for r in rows}


def file_of(episode_id: str, profile: str) -> Path | None:
    e = episode_row(episode_id)
    if not e or not e.get("relpath"):
        return None
    lib = library_for(profile)
    path = lib.root / e["relpath"]
    return path if path.exists() else None


# --- where you stopped (step 2) -----------------------------------------------------------------------

PLAYED_LEFT_S = 30      # this close to the end counts as heard


def save_progress(profile: str, episode_id: str, position_s: float, duration_s: float | None = None,
                  played: bool | None = None) -> dict:
    """Where this person is in an episode. Near the end = played (and the next play starts from the beginning);
    played=True / False marks it by hand."""
    position_s = max(0.0, float(position_s or 0))
    if played is None:
        played = bool(duration_s and duration_s > 60 and position_s >= duration_s - PLAYED_LEFT_S)
    if played:
        position_s = 0.0
    with connect() as conn:
        conn.execute("INSERT INTO podcast_progress (profile, episode_id, position_s, duration_s, played, updated_at) "
                     "VALUES (?,?,?,?,?,?) ON CONFLICT(profile, episode_id) DO UPDATE SET position_s=excluded.position_s, "
                     "duration_s=COALESCE(excluded.duration_s, duration_s), played=excluded.played, "
                     "updated_at=excluded.updated_at",
                     (profile, episode_id, position_s, duration_s, int(played), time.time()))
    return progress(profile, [episode_id]).get(episode_id) or {}


def progress(profile: str, episode_ids: list[str]) -> dict[str, dict]:
    """episode id -> {position_s, duration_s, played} for this person."""
    if not episode_ids:
        return {}
    with connect() as conn:
        rows = conn.execute(f"SELECT episode_id, position_s, duration_s, played FROM podcast_progress WHERE "
                            f"profile = ? COLLATE NOCASE AND episode_id IN ({','.join('?' * len(episode_ids))})",
                            (profile, *episode_ids)).fetchall()
    return {r["episode_id"]: {"position_s": r["position_s"], "duration_s": r["duration_s"], "played": bool(r["played"])}
            for r in rows}


# --- subscriptions --------------------------------------------------------------------------------

def subscribed(profile: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT s.*, sub.subscribed_at, (SELECT COUNT(*) FROM podcast_episodes e WHERE e.show_id = s.id AND "
            "e.relpath IS NOT NULL) AS downloaded FROM podcast_subs sub JOIN podcast_shows s ON s.id = sub.show_id "
            "WHERE sub.profile = ? COLLATE NOCASE ORDER BY s.title COLLATE NOCASE", (profile,)).fetchall()
    return [dict(r) for r in rows]


def is_subscribed(profile: str, show_id: str) -> bool:
    with connect() as conn:
        return conn.execute("SELECT 1 FROM podcast_subs WHERE profile = ? COLLATE NOCASE AND show_id = ?",
                            (profile, show_id)).fetchone() is not None


def _set_local(profile: str, show_id: str, on: bool) -> None:
    with connect() as conn:
        if on:
            conn.execute("INSERT OR IGNORE INTO podcast_subs (profile, show_id, subscribed_at) VALUES (?,?,?)",
                         (profile, show_id, time.time()))
        else:
            conn.execute("DELETE FROM podcast_subs WHERE profile = ? COLLATE NOCASE AND show_id = ?", (profile, show_id))


def is_child(profile: str) -> bool:
    return person(profile)["role"] == "child"


def subscribe(profile: str, show: dict, on: bool, call) -> None:
    """Follow / stop following a show. A parent's change goes to YouTube Music first (if that fails, nothing
    changes here); a child's stays in Dielify."""
    if not is_child(profile):
        call(profile, "set_podcast_saved", show["id"], on)
    if on:
        remember_show(show)
    _set_local(profile, show["id"], on)


def sync(profile: str, call, force: bool = False) -> bool:
    """Take YouTube Music's list of subscribed shows (at most every SYNC_EVERY_S). False: not synced now."""
    from .releases import pref, set_pref
    if is_child(profile):
        return False
    last = pref(profile, "podcasts_synced", 0) or 0
    if not force and time.time() - last < SYNC_EVERY_S:
        return False
    mine = call(profile, "my_podcasts")
    have = {s["id"] for s in subscribed(profile)}
    yt_ids = {i.id for i in mine}
    for item in mine:
        if item.id not in have:
            remember_show({"id": item.id, "title": item.title, "author": item.subtitle, "thumbnail": item.thumbnail})
            _set_local(profile, item.id, True)
    for sid in have - yt_ids:  # unsubscribed on YouTube Music (YouTube Music shows are the only kind so far)
        row = show_row(sid)
        if row and row["source"] == "yt":
            _set_local(profile, sid, False)
    set_pref(profile, "podcasts_synced", time.time())
    return True


# --- downloading an episode -----------------------------------------------------------------------------

def episode_path(store_root: Path, e: dict, ext: str) -> Path:
    show = safe_name(e.get("show_title") or "Podcast")
    title = safe_name(e.get("title") or e["id"])[:100]
    return store_root / FOLDER / show / f"{title} [{e['id']}]{ext}"


def download_episode(adapter, episode_id: str, profile: str, progress=None) -> Path:
    """Fetch an episode's audio (no re-encoding), tag it, file it under Podcasts/<show>/."""
    e = episode_row(episode_id)
    if e is None:
        raise ValueError(f"Unknown episode {episode_id}: open its show first")
    from . import settings as settings_mod
    s = settings_mod.load()
    lib = library_for(profile, s)
    tmp = Path(tempfile.mkdtemp(prefix=".dielify-dl-", dir=lib.root.parent if lib.root.parent.exists() else None))
    try:
        got = adapter.fetch_audio(episode_id, tmp, s.quality, s.preferred_format, progress)
        dest = episode_path(lib.root, e, got.suffix)
        dest.parent.mkdir(parents=True, exist_ok=True)
        _tag(got, e)
        shutil.move(str(got), dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rel = dest.relative_to(lib.root).as_posix()
    with connect() as conn:
        conn.execute("UPDATE podcast_episodes SET store = ?, relpath = ?, size = ?, downloaded_at = ? WHERE id = ?",
                     (lib.store, rel, dest.stat().st_size, time.time(), episode_id))
    log.info("Podcast episode %s saved", episode_id)
    return dest


def _tag(path: Path, e: dict) -> None:
    """Title, show (album), the show's author (artist), genre Podcast and the video id."""
    try:
        import mutagen
        f = mutagen.File(path, easy=True)
        if f is None:
            return
        for k, v in (("title", e.get("title")), ("album", e.get("show_title")), ("artist", e.get("show_author")),
                     ("genre", "Podcast")):
            if v:
                f[k] = [v]
        f.save()
    except Exception as ex:  # noqa: BLE001 - the audio is what matters
        log.info("Couldn't tag episode %s: %s", e.get("id"), ex)


def store_of(profile: str) -> str:
    return signin_of(profile)
