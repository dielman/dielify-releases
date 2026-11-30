"""Podcasts (1.1, Josh 30 Nov 2026): shows and episodes from YouTube Music (RSS links come in a later step).

- Shows and episodes are remembered in podcast_shows / podcast_episodes; who follows what in podcast_subs.
- A person's YouTube Music subscriptions and Dielify's are the same list (two-way, like playlists): subscribing
  in Dielify adds the show to YouTube Music's library at once; a sync takes YouTube Music's list. A kids
  account's subscriptions stay in Dielify (its YouTube calls use the parent's sign-in).
- Downloaded episodes live in a folder of their own, never inside the music folder (Josh, 30 Nov: no bleed-over):
  <podcasts folder>/<store>/<show>/ (default "Dielify Podcasts" beside the music folder; Settings > Podcasts).
  Episodes never become songs (stats, mixes, recaps, Liked songs and discovery are music only). 1.0.1 / 1.0.2 kept
  them in <music folder>/<store>/Podcasts/; ensure_folder moves them out.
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

FOLDER = "Podcasts"          # where 1.0.1 / 1.0.2 kept episodes inside each store's music folder (moved out now)
SYNC_EVERY_S = 15 * 60
KEEP_NEWEST = 3              # step 3 (Josh 30 Nov): each followed show's newest 3 episodes download by themselves
REMOVE_PLAYED_AFTER_S = 7 * 86400   # ... and played ones are removed 7 days later
NEW_FOR_S = 14 * 86400       # "New episodes": unplayed episodes of your shows first seen in the last 14 days
CHECK_EVERY_S = 3 * 3600
FIRST_CHECK_S = 10 * 60
AUTO = "new episodes"        # requested_by of the downloads this does
MAX_EPISODES = 300           # kept per show (a long-running RSS feed can list thousands)
RSS_FRESH_S = 3600           # an RSS feed is read again when its show page opens after this
QUEUE = None                 # the download queue and the Worker (server.py sets them; Subsonic uses them)
WORKER = None


# --- shows and episodes ---------------------------------------------------------------------------

def remember_show(show: dict) -> None:
    """Keep a show and its episodes (from YouTube Music) so they can be listed and downloaded later."""
    now = time.time()
    with connect() as conn:
        first_time = conn.execute("SELECT 1 FROM podcast_shows WHERE id = ?", (show["id"],)).fetchone() is None
        rss_show = bool(show.get("feed_url"))
        conn.execute("INSERT INTO podcast_shows (id, title, author, description, thumbnail, source, feed_url, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title, "
                     "author=excluded.author, description=excluded.description, thumbnail=excluded.thumbnail, "
                     "updated_at=excluded.updated_at",
                     (show["id"], show.get("title") or "", show.get("author"), show.get("description"),
                      show.get("thumbnail"), "rss" if rss_show else "yt", show.get("feed_url"), now))
        from .yt_adapter import episode_time
        for n, e in enumerate((show.get("episodes") or [])[:MAX_EPISODES]):
            if not e.get("published_at") and e.get("date"):
                e = {**e, "published_at": episode_time(e["date"])}
            # "3d ago" means less every day: a release time worked out from it is kept (the first one); an
            # absolute date ("Nov 9, 2024", an RSS pubDate) always wins
            exact = e.get("date") and "ago" not in (e.get("date") or "").lower() and e.get("published_at")
            conn.execute("INSERT INTO podcast_episodes (id, show_id, title, description, published, duration_s, "
                         "thumbnail, seen_at, audio_url, mime, explicit, published_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                         "ON CONFLICT(id) DO UPDATE SET title=excluded.title, description=excluded.description, "
                         "duration_s=excluded.duration_s, thumbnail=excluded.thumbnail, "
                         "published=COALESCE(excluded.published, published), audio_url=COALESCE(excluded.audio_url, audio_url), "
                         "mime=COALESCE(excluded.mime, mime), explicit=COALESCE(excluded.explicit, explicit), "
                         "published_at=CASE WHEN ? THEN excluded.published_at ELSE COALESCE(published_at, excluded.published_at) END",
                         (e["video_id"], show["id"], e.get("title") or "", e.get("description"), e.get("date"),
                          e.get("duration_s"), e.get("thumbnail"),
                          # newest first: newest seen last; a new show's older episodes aren't "new" (0)
                          0.0 if first_time and n >= KEEP_NEWEST else now - n,
                          e.get("audio_url"), e.get("mime"), None if e.get("explicit") is None else int(e["explicit"]),
                          e.get("published_at"), 1 if exact else 0))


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


def episode_ids(ids) -> set[str]:
    """Which of these ids are podcast episodes. Episodes never become music: not downloaded into the library,
    not rated, not in playlists, Jams or discovery seeds."""
    ids = [i for i in dict.fromkeys(ids or []) if i]
    if not ids:
        return set()
    out: set[str] = set()
    with connect() as conn:
        for n in range(0, len(ids), 500):
            part = ids[n:n + 500]
            out |= {r[0] for r in conn.execute(
                f"SELECT id FROM podcast_episodes WHERE id IN ({','.join('?' * len(part))})", part)}
    return out


def downloaded(episode_ids: list[str], store: str) -> dict[str, str]:
    """Episode id -> its file (relative to the store), for the ones on this PC."""
    if not episode_ids:
        return {}
    with connect() as conn:
        rows = conn.execute(f"SELECT id, relpath FROM podcast_episodes WHERE store = ? COLLATE NOCASE AND relpath IS "
                            f"NOT NULL AND id IN ({','.join('?' * len(episode_ids))})", (store, *episode_ids)).fetchall()
    return {r["id"]: r["relpath"] for r in rows}


def folder(store: str, s=None) -> Path:
    """A store's podcasts folder (outside the music folder)."""
    from . import settings as settings_mod
    return (s or settings_mod.load()).podcasts_folder(store)


def file_of(episode_id: str, profile: str) -> Path | None:
    """The episode's file on this PC, if it's in this person's household (store)."""
    e = episode_row(episode_id)
    if not e or not e.get("relpath") or not e.get("store"):
        return None
    if store_of(profile).casefold() != e["store"].casefold():
        return None
    path = folder(e["store"]) / e["relpath"]
    return path if path.exists() else None


def _move_tree(src: Path, dest: Path) -> int:
    """Move every file under src to the same place under dest (merging), then remove src's empty folders."""
    moved = 0
    if not src.is_dir():
        return 0
    for f in sorted(src.rglob("*")):
        if not f.is_file():
            continue
        target = dest / f.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if target.exists():
                if target.stat().st_size == f.stat().st_size:
                    f.unlink()  # already there
                    continue
                target = target.with_name(f"{target.stem} (moved){target.suffix}")
            shutil.move(str(f), target)
            moved += 1
        except OSError as e:  # e.g. open in a player: tried again next time
            log.info("Podcasts: couldn't move %s: %s", f, e)
    for d in sorted((d for d in src.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass
    try:
        src.rmdir()
    except OSError:
        pass
    return moved


def ensure_folder() -> Path:
    """At start: the podcasts folder is chosen (default beside the music folder) and no episode is left inside
    the music folder (1.0.1 / 1.0.2 kept them in <music folder>/<store>/Podcasts/). Returns the folder."""
    from . import settings as settings_mod
    s = settings_mod.load()
    if not s.podcasts_root:
        s = settings_mod.set_value("podcasts_root", str(s.default_podcasts_root()))
    root = Path(s.podcasts_root)
    music = Path(s.library_root)
    moved = 0
    from .library import people
    from .paths import safe_name
    households = {safe_name(p["store"]).casefold() for p in people()} | {safe_name(s.active_profile).casefold()}
    if music.is_dir():
        for store_dir in music.iterdir():
            old = store_dir / FOLDER
            if store_dir.is_dir() and store_dir.name.casefold() in households and old.is_dir():
                moved += _move_tree(old, root)
    with connect() as conn:  # their places are now relative to <podcasts folder>/<store>/ (once the file is there)
        for r in conn.execute("SELECT id, store, relpath FROM podcast_episodes WHERE relpath LIKE ?",
                              (f"{FOLDER}/%",)).fetchall():
            new_rel = r["relpath"][len(FOLDER) + 1:]
            if (folder(r["store"] or "", s) / new_rel).exists():
                conn.execute("UPDATE podcast_episodes SET relpath = ? WHERE id = ?", (new_rel, r["id"]))
    if moved:
        log.info("Podcasts: moved %d episode files out of the music folder into %s", moved, root)
    return root


def relocate(new_root: Path) -> int:
    """Settings > Podcasts folder changed: move the episodes there (their places stay the same)."""
    from . import settings as settings_mod
    s = settings_mod.load()
    old = Path(s.podcasts_root or s.default_podcasts_root())
    if old.resolve() == new_root.resolve():
        return 0
    moved = _move_tree(old, new_root) if old.is_dir() else 0
    settings_mod.set_value("podcasts_root", str(new_root))
    log.info("Podcasts: moved %d episode files to %s", moved, new_root)
    return moved


# --- where you stopped (step 2) -----------------------------------------------------------------------

PLAYED_LEFT_S = 30      # this close to the end counts as heard


def save_progress(profile: str, episode_id: str, position_s: float, duration_s: float | None = None,
                  played: bool | None = None) -> dict:
    """Where this person is in an episode. Near the end = played (and the next play starts from the beginning);
    played=True / False marks it by hand."""
    position_s = max(0.0, float(position_s or 0))
    if played is None:
        played = bool(duration_s and duration_s > 60 and position_s >= duration_s - PLAYED_LEFT_S)
    heard_to = position_s
    if played:
        position_s = 0.0
    with connect() as conn:
        _note_listening(conn, profile, episode_id, heard_to, duration_s, played)
        conn.execute("INSERT INTO podcast_progress (profile, episode_id, position_s, duration_s, played, updated_at) "
                     "VALUES (?,?,?,?,?,?) ON CONFLICT(profile, episode_id) DO UPDATE SET position_s=excluded.position_s, "
                     "duration_s=COALESCE(excluded.duration_s, duration_s), played=excluded.played, "
                     "updated_at=excluded.updated_at",
                     (profile, episode_id, position_s, duration_s, int(played), time.time()))
    return progress(profile, [episode_id]).get(episode_id) or {}


MAX_STEP_S = 900   # a save more than 15 min of episode on from the last one is a jump, not listening


def _note_listening(conn, profile: str, episode_id: str, heard_to: float, duration_s: float | None, played: bool) -> None:
    """Stats: count how far the place moved on since the last save (any device, any app version)."""
    old = conn.execute("SELECT position_s, played FROM podcast_progress WHERE profile = ? AND episode_id = ?",
                       (profile, episode_id)).fetchone()
    before = float(old["position_s"]) if old and not old["played"] else 0.0
    if played and duration_s and heard_to < before:   # marked played at the end: up to the end
        heard_to = float(duration_s)
    step = heard_to - before
    if not (0 < step <= MAX_STEP_S):
        return
    day = time.strftime("%Y-%m-%d")
    conn.execute("INSERT INTO podcast_listens (profile, day, episode_id, seconds) VALUES (?,?,?,?) "
                 "ON CONFLICT(profile, day, episode_id) DO UPDATE SET seconds = seconds + excluded.seconds",
                 (profile, day, episode_id, step))


def listening_stats(profile: str, shows_ok=None, days: int = 30) -> dict:
    """Your podcast listening: total, last 7 / 30 days, each of the last `days` days, by show, episodes finished.
    shows_ok(show title, author) -> bool hides shows a kid may not see (their time still counts, unnamed)."""
    import datetime as dt
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT l.day, l.seconds, e.show_id, s.title AS show, s.author, s.thumbnail FROM podcast_listens l "
            "LEFT JOIN podcast_episodes e ON e.id = l.episode_id LEFT JOIN podcast_shows s ON s.id = e.show_id "
            "WHERE l.profile = ?", (profile,))]
        finished = conn.execute("SELECT COUNT(*) FROM podcast_progress WHERE profile = ? AND played = 1",
                                (profile,)).fetchone()[0]
    today = dt.date.today()
    span = [(today - dt.timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    per_day = {d: 0.0 for d in span}
    shows: dict[str, dict] = {}
    for r in rows:
        if r["day"] in per_day:
            per_day[r["day"]] += r["seconds"]
        if r["show_id"] and (shows_ok is None or shows_ok(r["show"] or "", r["author"] or "")):
            x = shows.setdefault(r["show_id"], {"id": r["show_id"], "title": r["show"] or "", "thumbnail": r["thumbnail"], "seconds": 0.0})
            x["seconds"] += r["seconds"]
    week = set(span[-7:])
    return {
        "total_s": round(sum(r["seconds"] for r in rows)),
        "week_s": round(sum(r["seconds"] for r in rows if r["day"] in week)),
        "month_s": round(sum(per_day.values())),
        "days": [{"day": d, "seconds": round(per_day[d])} for d in span],
        "shows": sorted(({**x, "seconds": round(x["seconds"])} for x in shows.values()), key=lambda x: -x["seconds"])[:15],
        "finished": finished,
    }


# --- Episodes for later (1 Dec 2026) ----------------------------------------------------------------------------
LATER_FRESH_S = 600
_later_synced: dict[str, float] = {}


def later(profile: str) -> list[dict]:
    """This person's Episodes for later, the newest saved first (episode rows with their show)."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT e.*, s.title AS show_title, s.author AS show_author, s.thumbnail AS show_thumbnail, l.added_at "
            "FROM podcast_later l JOIN podcast_episodes e ON e.id = l.episode_id "
            "LEFT JOIN podcast_shows s ON s.id = e.show_id WHERE l.profile = ? ORDER BY l.added_at DESC", (profile,)).fetchall()
    return [dict(r) for r in rows]


def later_ids(profile: str) -> set[str]:
    with connect() as conn:
        return {r[0] for r in conn.execute("SELECT episode_id FROM podcast_later WHERE profile = ?", (profile,))}


def sync_later(profile: str, call, force: bool = False) -> bool:
    """Take YouTube Music's Episodes for later as this person's list (parents with a sign-in; RSS episodes stay).
    At most every LATER_FRESH_S unless forced. Episodes Dielify hasn't seen are looked up once."""
    if is_child(profile) or (not force and time.time() - _later_synced.get(profile.casefold(), 0) < LATER_FRESH_S):
        return False
    saved = call(profile, "saved_episodes")
    _later_synced[profile.casefold()] = time.time()
    known = episode_ids([x["video_id"] for x in saved])
    for x in saved:
        if x["video_id"] not in known:
            try:
                remember_show(call(profile, "episode_show", x["video_id"]))
            except Exception:  # noqa: BLE001 - this one is left out until it can be looked up
                log.warning("Couldn't look up the saved episode %s", x["video_id"])
    have = episode_ids([x["video_id"] for x in saved])
    now = time.time()
    with connect() as conn:
        conn.execute("DELETE FROM podcast_later WHERE profile = ? AND episode_id NOT LIKE 'rss-%'", (profile,))
        for n, x in enumerate(saved):   # YouTube lists the newest saved first
            if x["video_id"] in have:
                conn.execute("INSERT OR REPLACE INTO podcast_later (profile, episode_id, set_video_id, added_at) VALUES (?,?,?,?)",
                             (profile, x["video_id"], x["set_video_id"], now - n))
    return True


def set_later(profile: str, episode_id: str, on: bool, call) -> None:
    """Save an episode for later / take it off. YouTube episodes of parents also change on YouTube Music."""
    on_youtube = not is_child(profile) and not episode_id.startswith("rss-")
    with connect() as conn:
        r = conn.execute("SELECT set_video_id FROM podcast_later WHERE profile = ? AND episode_id = ?",
                         (profile, episode_id)).fetchone()
    if on_youtube and on and r is None:
        call(profile, "save_episode_for_later", episode_id, True)
        _later_synced.pop(profile.casefold(), None)   # the next look picks up YouTube's id for the entry
    elif on_youtube and not on and r is not None:
        set_id = r["set_video_id"]
        if not set_id:   # saved from Dielify a moment ago: ask YouTube for its id first
            for x in call(profile, "saved_episodes"):
                if x["video_id"] == episode_id:
                    set_id = x["set_video_id"]
        if set_id:
            call(profile, "save_episode_for_later", episode_id, False, set_id)
    with connect() as conn:
        if on:
            conn.execute("INSERT OR IGNORE INTO podcast_later (profile, episode_id, added_at) VALUES (?,?,?)",
                         (profile, episode_id, time.time()))
        else:
            conn.execute("DELETE FROM podcast_later WHERE profile = ? AND episode_id = ?", (profile, episode_id))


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


def is_rss(show_id: str) -> bool:
    return show_id.startswith("rss-")


def load_show(show_id: str, call, profile: str, limit: int = 100, fresh: bool = False) -> dict:
    """A show with its newest episodes: YouTube Music's, or an RSS feed's (read again when over an hour old)."""
    if not is_rss(show_id):
        show = call(profile, "podcast", show_id, limit)
        remember_show(show)
        return show
    from . import rss
    row = show_row(show_id)
    if row is None:
        raise ValueError("Unknown podcast")
    if fresh or rss.stale(row.get("updated_at"), RSS_FRESH_S):
        try:
            remember_show(rss.fetch(row["feed_url"]))
            row = show_row(show_id)
        except rss.FeedError as e:
            log.info("Podcasts: couldn't read %s: %s", row["feed_url"], e)
    eps = episodes_of(show_id, limit)
    return {"id": show_id, "title": row["title"], "author": row["author"], "description": row["description"],
            "thumbnail": row["thumbnail"], "saved": is_subscribed(profile, show_id), "feed_url": row["feed_url"],
            "episodes": [{"video_id": e["id"], "title": e["title"], "description": e["description"], "date": e["published"],
                          "duration_s": e["duration_s"], "thumbnail": e["thumbnail"], "audio_url": e["audio_url"],
                          "explicit": None if e["explicit"] is None else bool(e["explicit"])} for e in eps]}


def follow_rss(profile: str, url: str) -> dict:
    """Read a feed (public addresses only) and follow it. Raises rss.FeedError with words for the person."""
    from . import rss
    show = rss.fetch(url)
    remember_show(show)
    _set_local(profile, show["id"], True)
    return show


def subscribe(profile: str, show: dict, on: bool, call) -> None:
    """Follow / stop following a show. A parent's change goes to YouTube Music first (if that fails, nothing
    changes here); a child's stays in Dielify, and so do RSS shows (YouTube Music doesn't know them)."""
    if not is_child(profile) and not is_rss(show["id"]):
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
    recent = {r["id"] for r in subscribed(profile) if time.time() - (r["subscribed_at"] or 0) < 3600}
    for sid in have - yt_ids - recent:  # unsubscribed on YouTube Music (a show followed in the last hour stays:
        row = show_row(sid)             # YouTube Music can take a moment to list it)
        if row and row["source"] == "yt":
            _set_local(profile, sid, False)
    set_pref(profile, "podcasts_synced", time.time())
    return True


# --- downloading an episode -----------------------------------------------------------------------------

def episode_path(base: Path, e: dict, ext: str) -> Path:
    """<podcasts folder>/<store>/<show>/<title> [<id>].<ext>"""
    show = safe_name(e.get("show_title") or "Podcast")
    title = safe_name(e.get("title") or e["id"])[:100]
    return base / show / f"{title} [{e['id']}]{ext}"


def download_episode(adapter, episode_id: str, profile: str, progress=None) -> Path:
    """Fetch an episode's audio (no re-encoding), tag it, file it in the podcasts folder (<store>/<show>/)."""
    e = episode_row(episode_id)
    if e is None:
        raise ValueError(f"Unknown episode {episode_id}: open its show first")
    from . import settings as settings_mod
    s = settings_mod.load()
    lib = library_for(profile, s)
    base = folder(lib.store, s)
    base.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".dielify-dl-", dir=base.parent))
    try:
        if e.get("audio_url"):  # an RSS episode: the show's own file, straight from its host
            from . import rss
            got = tmp / f"episode{rss.ext_for(e['audio_url'], e.get('mime'))}"
            with open(got, "wb") as f:
                rss.download(e["audio_url"], f)
        else:
            got = adapter.fetch_audio(episode_id, tmp, s.quality, s.preferred_format, progress)
        dest = episode_path(base, e, got.suffix)
        dest.parent.mkdir(parents=True, exist_ok=True)
        _tag(got, e)
        shutil.move(str(got), dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rel = dest.relative_to(base).as_posix()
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


# --- new episodes by themselves (step 3) ----------------------------------------------------------------

def new_episodes(profile: str, limit: int = 50) -> list[dict]:
    """Unplayed, unstarted episodes of the shows this person follows, first seen in the last NEW_FOR_S (newest first)."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT e.*, s.title AS show_title, s.author AS show_author, s.thumbnail AS show_thumbnail "
            "FROM podcast_episodes e JOIN podcast_subs sub ON sub.show_id = e.show_id AND sub.profile = ? COLLATE NOCASE "
            "JOIN podcast_shows s ON s.id = e.show_id "
            "LEFT JOIN podcast_progress p ON p.episode_id = e.id AND p.profile = ? COLLATE NOCASE "
            "WHERE e.seen_at > ? AND COALESCE(p.played, 0) = 0 AND COALESCE(p.position_s, 0) < 5 "
            "ORDER BY COALESCE(e.published_at, e.seen_at) DESC, e.seen_at DESC LIMIT ?", (profile, profile, time.time() - NEW_FOR_S, limit)).fetchall()
    return [dict(r) for r in rows]


def release_times(ids: list[str]) -> dict[str, float]:
    """When each episode came out, as Dielify first worked it out (episode id -> Unix time)."""
    if not ids:
        return {}
    with connect() as conn:
        rows = conn.execute(f"SELECT id, published_at FROM podcast_episodes WHERE published_at IS NOT NULL AND id IN "
                            f"({','.join('?' * len(ids))})", ids).fetchall()
    return {r[0]: r[1] for r in rows}


def in_progress(profile: str, limit: int = 20) -> list[dict]:
    """Episodes this person started and hasn't finished (any show), the last one listened to first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT e.*, s.title AS show_title, s.author AS show_author, s.thumbnail AS show_thumbnail, "
            "p.position_s, p.duration_s AS heard_duration, p.updated_at AS listened_at "
            "FROM podcast_progress p JOIN podcast_episodes e ON e.id = p.episode_id "
            "JOIN podcast_shows s ON s.id = e.show_id "
            "WHERE p.profile = ? COLLATE NOCASE AND p.played = 0 AND p.position_s >= 5 "
            "ORDER BY p.updated_at DESC LIMIT ?", (profile, limit)).fetchall()
    return [dict(r) for r in rows]


def show_counts(profile: str) -> dict[str, dict]:
    """For each show this person follows: how many new episodes (as in new_episodes) and when one was last seen."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT e.show_id, MAX(e.seen_at) AS latest, SUM(CASE WHEN e.seen_at > ? AND COALESCE(p.played, 0) = 0 "
            "AND COALESCE(p.position_s, 0) < 5 THEN 1 ELSE 0 END) AS fresh "
            "FROM podcast_episodes e JOIN podcast_subs sub ON sub.show_id = e.show_id AND sub.profile = ? COLLATE NOCASE "
            "LEFT JOIN podcast_progress p ON p.episode_id = e.id AND p.profile = ? COLLATE NOCASE "
            "GROUP BY e.show_id", (time.time() - NEW_FOR_S, profile, profile)).fetchall()
    return {r["show_id"]: {"latest": r["latest"] or 0, "fresh": r["fresh"] or 0} for r in rows}


def followers() -> dict[str, list[str]]:
    """show id -> the people who follow it."""
    with connect() as conn:
        rows = conn.execute("SELECT show_id, profile FROM podcast_subs").fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        out.setdefault(r["show_id"], []).append(r["profile"])
    return out


def fetch_new(profile: str, call, queue) -> int:
    """Look at each show this person follows; queue its newest KEEP_NEWEST episodes that aren't on the PC,
    waiting, played or cancelled before. Returns how many were queued."""
    from .downloads import EPISODE, skipped
    from .yt_adapter import YTItem
    store = store_of(profile)
    no = skipped(profile)
    queued = 0
    for sub in subscribed(profile):
        try:
            show = load_show(sub["id"], call, profile, 20, fresh=True)
        except Exception as e:  # noqa: BLE001 - this show later
            log.info("Podcasts: couldn't look at %s: %s", sub["id"], e)
            continue
        newest = [e["video_id"] for e in show["episodes"][:KEEP_NEWEST]]
        have = downloaded(newest, store)
        done = progress(profile, newest)
        with connect() as conn:
            waiting = {r[0] for r in conn.execute(
                f"SELECT video_id FROM downloads WHERE profile = ? AND video_id IN ({','.join('?' * len(newest))}) "
                "AND status IN ('approval', 'queued', 'downloading', 'processing', 'failed')", (profile, *newest))} \
                if newest else set()
        todo = [e for e in show["episodes"][:KEEP_NEWEST] if e["video_id"] not in have and e["video_id"] not in waiting
                and e["video_id"] not in no and not (done.get(e["video_id"]) or {}).get("played")]
        if is_child(profile):  # a kids account: the parent's rules (podcasts have no explicit mark)
            from . import kids
            f = kids.KidFilter(profile)
            author = [show.get("author")] if show.get("author") else []
            if f.why_not(None, show["title"], author) is not None:
                todo = []
            todo = [e for e in todo if f.why_not(e["video_id"], e["title"], author, explicit=bool(e.get("explicit"))) is None]
        if todo:
            queue.enqueue(profile, [YTItem("video", e["video_id"], e["title"], [show.get("author") or ""], show["title"],
                                           explicit=bool(e.get("explicit"))) for e in todo], EPISODE, show["title"], AUTO)
            queued += len(todo)
    return queued


def delete_file(episode_id: str, profile: str) -> bool:
    """Remove an episode's file from the PC (it stays listed)."""
    path = file_of(episode_id, profile)
    if path is None:
        return False
    path.unlink(missing_ok=True)
    with connect() as conn:
        conn.execute("UPDATE podcast_episodes SET relpath = NULL, size = NULL, downloaded_at = NULL WHERE id = ?", (episode_id,))
    return True


def episodes_of(show_id: str, limit: int = 100) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT e.*, s.title AS show_title, s.author AS show_author FROM podcast_episodes e JOIN podcast_shows s "
            "ON s.id = e.show_id WHERE e.show_id = ? ORDER BY e.seen_at DESC LIMIT ?", (show_id, limit))]


def newest(profile: str, limit: int = 20) -> list[dict]:
    """The newest episodes of the shows this person follows."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT e.*, s.title AS show_title, s.author AS show_author FROM podcast_episodes e JOIN podcast_subs sub "
            "ON sub.show_id = e.show_id AND sub.profile = ? COLLATE NOCASE JOIN podcast_shows s ON s.id = e.show_id "
            "WHERE e.seen_at > 0 ORDER BY e.seen_at DESC LIMIT ?", (profile, limit))]


def remove_played(now: float | None = None) -> int:
    """Delete downloaded episodes everyone following the show has played, the last of them over
    REMOVE_PLAYED_AFTER_S ago (a show nobody follows: once anyone played it that long ago). The files only:
    the episode stays listed and can be played or downloaded again."""
    now = now or time.time()
    who = followers()
    removed = 0
    with connect() as conn:
        rows = conn.execute("SELECT id, show_id, store, relpath FROM podcast_episodes WHERE relpath IS NOT NULL").fetchall()
        for r in rows:
            people = [p for p in who.get(r["show_id"], []) if store_of(p).casefold() == (r["store"] or "").casefold()]
            plays = conn.execute("SELECT profile, played, updated_at FROM podcast_progress WHERE episode_id = ?",
                                 (r["id"],)).fetchall()
            heard = {p["profile"].casefold(): p["updated_at"] for p in plays if p["played"]}
            if people:
                if not all(p.casefold() in heard for p in people):
                    continue
                last = max(heard[p.casefold()] for p in people)
            elif heard:
                last = max(heard.values())
            else:
                continue
            if now - last < REMOVE_PLAYED_AFTER_S:
                continue
            path = folder(r["store"] or "") / r["relpath"]
            try:
                path.unlink(missing_ok=True)
                if path.parent.exists() and not any(path.parent.iterdir()):
                    path.parent.rmdir()
            except OSError as e:
                log.info("Podcasts: couldn't remove %s: %s", path, e)
                continue
            conn.execute("UPDATE podcast_episodes SET relpath = NULL, size = NULL, downloaded_at = NULL WHERE id = ?",
                         (r["id"],))
            removed += 1
    if removed:
        log.info("Podcasts: removed %d played episodes", removed)
    return removed


class Worker:
    """Every CHECK_EVERY_S: new episodes of everyone's shows (at quiet moments: people's YouTube calls go first),
    then the played clean-up."""

    def __init__(self, call, queue):
        self.call, self.queue = call, queue
        self._stop = __import__("threading").Event()
        self._kick = __import__("threading").Event()

    def run_once(self) -> None:
        from . import settings as settings_mod
        from .library import people
        if not settings_mod.load().offline:
            for p in people():
                if self._stop.is_set():
                    return
                try:
                    sync(p["profile"], self.call)
                except Exception as e:  # noqa: BLE001
                    log.info("Podcasts: sync for %s: %s", p["profile"], e)
                fetch_new(p["profile"], self.call, self.queue)
        remove_played()

    def _loop(self) -> None:
        wait = FIRST_CHECK_S
        while not self._stop.is_set():
            self._kick.wait(wait)
            self._kick.clear()
            if self._stop.is_set():
                return
            try:
                self.run_once()
            except Exception:  # noqa: BLE001 - next time
                log.exception("Podcasts: new episodes check failed")
            wait = CHECK_EVERY_S

    def kick(self) -> None:
        self._kick.set()

    def start(self) -> None:
        import threading
        threading.Thread(target=self._loop, name="dielify-podcasts", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._kick.set()
