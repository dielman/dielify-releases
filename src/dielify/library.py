"""SQLite index of each profile's music folder.

The audio files are the source of truth: everything here can be rebuilt with a
scan. Only listening data (play counts, stars, pins) lives solely in the database.
Paths are stored relative to the music folder (songs sit straight in it, no household
subfolder since 1.0.7), so moving `library_root` keeps play counts and stars.
"""

from __future__ import annotations

import logging
import os
import random
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .downloader import AUDIO_EXTS
from .paths import app_data_dir
from .tagging import read_tags

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS artists (
    id         INTEGER PRIMARY KEY,
    profile    TEXT NOT NULL,
    name       TEXT NOT NULL,
    starred_at REAL,
    UNIQUE (profile, name)
);
CREATE TABLE IF NOT EXISTS albums (
    id         INTEGER PRIMARY KEY,
    profile    TEXT NOT NULL,
    artist_id  INTEGER NOT NULL REFERENCES artists(id),
    name       TEXT NOT NULL,
    created_at REAL NOT NULL,
    starred_at REAL,
    UNIQUE (artist_id, name)
);
CREATE TABLE IF NOT EXISTS tracks (
    id           INTEGER PRIMARY KEY,
    profile      TEXT NOT NULL,
    relpath      TEXT NOT NULL,          -- posix-style, relative to the profile folder
    album_id     INTEGER NOT NULL REFERENCES albums(id),
    artist_id    INTEGER NOT NULL REFERENCES artists(id),  -- album artist
    title        TEXT NOT NULL,
    artist       TEXT NOT NULL,          -- track artist(s), for display
    year         INTEGER,
    track_no     INTEGER,
    duration_s   INTEGER,
    bitrate_kbps INTEGER,
    suffix       TEXT NOT NULL,
    size         INTEGER NOT NULL,
    mtime        REAL NOT NULL,
    video_id     TEXT,
    has_cover    INTEGER NOT NULL DEFAULT 0,
    created_at   REAL NOT NULL,
    play_count   INTEGER NOT NULL DEFAULT 0,
    last_played  REAL,
    starred_at   REAL,
    pinned       INTEGER NOT NULL DEFAULT 0,  -- never evicted by the cache limit
    UNIQUE (profile, relpath)
);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id);
CREATE INDEX IF NOT EXISTS tracks_video ON tracks(profile, video_id);

-- Download queue (downloads.py): one row per track.
-- Podcasts (1.1, podcasts.py): shows and episodes (YouTube Music for now), who follows which show, and where a
-- downloaded episode is (relpath inside the store's folder, under Podcasts/).
CREATE TABLE IF NOT EXISTS podcast_shows (
    id          TEXT PRIMARY KEY,     -- YouTube Music podcast id (PL...)
    title       TEXT NOT NULL,
    author      TEXT,
    description TEXT,
    thumbnail   TEXT,
    source      TEXT NOT NULL DEFAULT 'yt',
    feed_url    TEXT,
    updated_at  REAL
);
CREATE TABLE IF NOT EXISTS podcast_subs (
    profile       TEXT NOT NULL COLLATE NOCASE,
    show_id       TEXT NOT NULL,
    subscribed_at REAL NOT NULL,
    PRIMARY KEY (profile, show_id)
);
CREATE TABLE IF NOT EXISTS podcast_episodes (
    id            TEXT PRIMARY KEY,   -- the episode's video id
    show_id       TEXT NOT NULL,
    title         TEXT NOT NULL,
    description   TEXT,
    published     TEXT,
    duration_s    INTEGER,
    thumbnail     TEXT,
    store         TEXT,
    relpath       TEXT,
    size          INTEGER,
    downloaded_at REAL,
    seen_at       REAL,
    published_at  REAL,               -- when it came out (from "3d ago" / "Nov 9" / an RSS pubDate)
    audio_url     TEXT,               -- RSS episodes (step 6): the show's own audio file
    mime          TEXT,
    explicit      INTEGER             -- RSS: itunes:explicit (YouTube Music gives none)
);
CREATE INDEX IF NOT EXISTS podcast_episodes_show ON podcast_episodes(show_id, seen_at);
-- where each person stopped in each episode, on any device (step 2), and whether they've heard it
CREATE TABLE IF NOT EXISTS podcast_progress (
    profile    TEXT NOT NULL COLLATE NOCASE,
    episode_id TEXT NOT NULL,
    position_s REAL NOT NULL DEFAULT 0,
    duration_s REAL,
    played     INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    PRIMARY KEY (profile, episode_id)
);
-- Episodes for later (1 Dec 2026): per person; for parents YouTube Music's own list ("SE") is the master copy
CREATE TABLE IF NOT EXISTS podcast_later (
    profile       TEXT NOT NULL COLLATE NOCASE,
    episode_id    TEXT NOT NULL,
    set_video_id  TEXT,                 -- YouTube's id for the entry (needed to take it off again)
    added_at      REAL NOT NULL,
    PRIMARY KEY (profile, episode_id)
);
-- podcast listening per person per day (stats, 1 Dec 2026): how far each saved place moved on
CREATE TABLE IF NOT EXISTS podcast_listens (
    profile    TEXT NOT NULL COLLATE NOCASE,
    day        TEXT NOT NULL,            -- YYYY-MM-DD, local time
    episode_id TEXT NOT NULL,
    seconds    REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (profile, day, episode_id)
);

-- Songs a person cancelled: playlist sync doesn't queue them again (Josh, 29 Nov: cancelling the
-- 766 songs sync had queued was pointless, sync put them back 20 minutes later). Asking for the song
-- again (download / play) takes it off this list.
CREATE TABLE IF NOT EXISTS download_skips (
    profile    TEXT NOT NULL COLLATE NOCASE,
    video_id   TEXT NOT NULL,
    skipped_at REAL NOT NULL,
    PRIMARY KEY (profile, video_id)
);
CREATE TABLE IF NOT EXISTS downloads (
    id            INTEGER PRIMARY KEY,
    profile       TEXT NOT NULL,
    video_id      TEXT NOT NULL,
    title         TEXT NOT NULL,
    artist        TEXT,
    album         TEXT,
    request_id    TEXT NOT NULL,   -- groups the tracks of one album/playlist request
    request_type  TEXT NOT NULL,   -- song | video | album | playlist
    request_title TEXT,
    requested_by  TEXT,
    status        TEXT NOT NULL,   -- queued downloading processing done failed cancelled
    progress      REAL NOT NULL DEFAULT 0,
    error         TEXT,
    attempts      INTEGER NOT NULL DEFAULT 0,
    not_before    REAL NOT NULL DEFAULT 0,  -- retry back-off
    track_id      INTEGER,
    created_at    REAL NOT NULL,
    updated_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS downloads_status ON downloads(status, not_before);

-- Play history (history.py): one row per play or skip.
CREATE TABLE IF NOT EXISTS plays (
    id          INTEGER PRIMARY KEY,
    profile     TEXT NOT NULL,
    client_id   TEXT,                 -- set by the phone so a resend isn't counted twice
    track_id    INTEGER,              -- library track, if it is (or later is) downloaded
    video_id    TEXT,
    title       TEXT NOT NULL,
    artist      TEXT,
    album       TEXT,
    duration_s  INTEGER,
    played_s    INTEGER,              -- how much was actually heard (NULL = unknown, counted)
    counted     INTEGER NOT NULL,
    started_at  REAL NOT NULL,
    device      TEXT,
    UNIQUE (profile, client_id)
);
CREATE INDEX IF NOT EXISTS plays_when ON plays(profile, started_at);

-- Playlists (playlists.py). yt_id set = synced with that YouTube Music playlist.
CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY,
    profile     TEXT NOT NULL,
    name        TEXT NOT NULL,
    yt_id       TEXT,
    read_only   INTEGER NOT NULL DEFAULT 0,   -- e.g. Liked Music: synced one way only
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL,
    synced_at   REAL,
    sync_error  TEXT,
    UNIQUE (profile, yt_id)
);
CREATE TABLE IF NOT EXISTS playlist_items (
    id            INTEGER PRIMARY KEY,
    playlist_id   INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,
    video_id      TEXT NOT NULL,
    set_video_id  TEXT,               -- YouTube's id for this entry (needed to remove it)
    title         TEXT NOT NULL,
    artist        TEXT,
    album         TEXT,
    duration_s    INTEGER,
    thumbnail     TEXT,
    added_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS playlist_items_list ON playlist_items(playlist_id, position);
-- Edits not yet sent to YouTube (it couldn't be reached); retried on the next sync.
CREATE TABLE IF NOT EXISTS playlist_ops (
    id           INTEGER PRIMARY KEY,
    playlist_id  INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    op           TEXT NOT NULL,        -- add | remove | rename | move
    video_id     TEXT,
    set_video_id TEXT,
    title        TEXT,
    created_at   REAL NOT NULL,
    error        TEXT,
    before_video TEXT,                 -- move: the song it now comes before (NULL = to the end)
    before_set   TEXT
);

-- Artist genres from MusicBrainz (tags.py); tags = JSON [[name, count], ...].
CREATE TABLE IF NOT EXISTS artist_tags (
    name_key   TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    mbid       TEXT,
    tags       TEXT,
    fetched_at REAL NOT NULL
);

-- Outside discovery (discovery.py): YouTube Music matches for outside songs/artists,
-- and the daily lists (radio charts, ListenBrainz) per profile.
CREATE TABLE IF NOT EXISTS ext_matches (
    key        TEXT PRIMARY KEY,   -- song:<artist>|<title> or artist:<artist>
    item       TEXT,               -- JSON YTItem (or list); NULL = nothing found
    matched_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_lists (
    profile    TEXT NOT NULL,
    key        TEXT NOT NULL,
    title      TEXT NOT NULL,
    subtitle   TEXT,
    items      TEXT NOT NULL,
    position   INTEGER NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (profile, key)
);

-- Thumbs up / down / ban (ratings.py), per profile, for songs and artists.
CREATE TABLE IF NOT EXISTS ratings (
    profile    TEXT NOT NULL,
    kind       TEXT NOT NULL,      -- song | artist
    key        TEXT NOT NULL,      -- video id (or tr-<id>) | ratings.artist_key(name)
    name       TEXT NOT NULL,      -- for showing it (song: "Title - Artist")
    value      INTEGER NOT NULL,   -- 1 up, -1 down, -2 banned
    updated_at REAL NOT NULL,
    PRIMARY KEY (profile, kind, key)
);

-- Songs never-ending discovery play brought in (explore.py): thumbs down deletes these.
CREATE TABLE IF NOT EXISTS explore_songs (
    profile  TEXT NOT NULL,
    video_id TEXT NOT NULL,
    title    TEXT NOT NULL,
    added_at REAL NOT NULL,
    PRIMARY KEY (profile, video_id)
);

-- People (0.9.1). Files live in a household's music store: tracks.profile is the store's
-- owner (that profile's folder). Each person's library is their own list of songs in the
-- store (library_items), with their own play counts and stars. role: parent | child.
CREATE TABLE IF NOT EXISTS people (
    profile    TEXT PRIMARY KEY COLLATE NOCASE,   -- "Josh" and "josh" are one person
    role       TEXT NOT NULL DEFAULT 'parent',
    store      TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS library_items (
    profile     TEXT NOT NULL,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    added_at    REAL NOT NULL,
    added_by    TEXT,                 -- how it got there: scan | download | <who>
    play_count  INTEGER NOT NULL DEFAULT 0,
    last_played REAL,
    starred_at  REAL,
    pinned      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (profile, track_id)
);
CREATE INDEX IF NOT EXISTS library_items_track ON library_items(track_id);
-- Starred albums and artists, per person (tracks: library_items.starred_at).
CREATE TABLE IF NOT EXISTS stars (
    profile    TEXT NOT NULL,
    kind       TEXT NOT NULL,         -- album | artist
    item_id    INTEGER NOT NULL,
    starred_at REAL NOT NULL,
    PRIMARY KEY (profile, kind, item_id)
);

-- Kids accounts (kids.py): the parent's controls per child, and YouTube's explicit marks
-- (explicit NULL = looked up, YouTube didn't say; no row = never checked).
CREATE TABLE IF NOT EXISTS kid_controls (
    profile    TEXT PRIMARY KEY COLLATE NOCASE,
    body       TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS yt_flags (
    video_id   TEXT PRIMARY KEY,
    explicit   INTEGER,
    checked_at REAL NOT NULL
);

-- 0.9.5 Discovery. taste_out: songs / playlists a person left out of their taste (taste.py).
-- follows: artists a person follows for new releases. yt_artists: an artist name's YouTube
-- channel (shared; channel_id NULL = looked, none found). artist_releases: albums/singles
-- seen on artists' YouTube pages (first_seen 0 = there on the first look). artist_about: bio
-- + links (JSON). prefs: small per-person settings (key -> JSON value).
CREATE TABLE IF NOT EXISTS taste_out (
    profile  TEXT NOT NULL,
    kind     TEXT NOT NULL,          -- song | playlist
    key      TEXT NOT NULL,          -- video id (or tr-<id>) | playlist id
    name     TEXT NOT NULL,
    added_at REAL NOT NULL,
    PRIMARY KEY (profile, kind, key)
);
CREATE TABLE IF NOT EXISTS follows (
    profile    TEXT NOT NULL,
    key        TEXT NOT NULL,        -- ratings.artist_key(name)
    name       TEXT NOT NULL,
    channel_id TEXT,
    added_at   REAL NOT NULL,
    PRIMARY KEY (profile, key)
);
CREATE TABLE IF NOT EXISTS yt_artists (
    key        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    channel_id TEXT,
    checked_at REAL NOT NULL,        -- when the name was looked up
    page_at    REAL                  -- when its releases were last read
);
CREATE TABLE IF NOT EXISTS artist_releases (
    channel_id TEXT NOT NULL,
    browse_id  TEXT NOT NULL,
    title      TEXT NOT NULL,
    artist     TEXT NOT NULL,
    kind       TEXT NOT NULL,        -- Album | Single | EP ...
    year       TEXT,
    thumbnail  TEXT,
    explicit   INTEGER,
    first_seen REAL NOT NULL,
    PRIMARY KEY (channel_id, browse_id)
);
CREATE TABLE IF NOT EXISTS artist_about (
    key        TEXT PRIMARY KEY,
    body       TEXT NOT NULL,
    fetched_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS prefs (
    profile TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (profile, key)
);

-- Cast links (0.9.7, auth.py): short-lived "play only" tokens for speakers. Hash only.
CREATE TABLE IF NOT EXISTS cast_tokens (
    token_hash TEXT PRIMARY KEY,
    username   TEXT NOT NULL,
    device_id  INTEGER NOT NULL,
    expires_at REAL NOT NULL
);

-- Songs saved without their album, looked up again once each (0.9.11, details.py).
CREATE TABLE IF NOT EXISTS details_checked (
    video_id    TEXT PRIMARY KEY,
    checked_at  REAL NOT NULL,
    result      TEXT NOT NULL
);

-- Cover colours (0.9.9, artwork.py): key t:<track id> (its cover) | a:<artist key> (photo).
CREATE TABLE IF NOT EXISTS art_colors (
    key         TEXT PRIMARY KEY,
    bg          TEXT NOT NULL,
    accent      TEXT NOT NULL,
    fg          TEXT NOT NULL,
    computed_at REAL NOT NULL
);

-- Logins for our own API (auth.py): only a hash of each token is kept.
CREATE TABLE IF NOT EXISTS device_tokens (
    id           INTEGER PRIMARY KEY,
    username     TEXT NOT NULL,
    device_name  TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE,
    created_at   REAL NOT NULL,
    last_used_at REAL
);

-- Notifications (notices.py, 21 Nov 2026): things a household should know, e.g. Premium lapsed.
CREATE TABLE IF NOT EXISTS notices (
    key          TEXT PRIMARY KEY,
    store        TEXT NOT NULL COLLATE NOCASE,
    parents_only INTEGER NOT NULL DEFAULT 1,
    level        TEXT NOT NULL,
    title        TEXT NOT NULL,
    body         TEXT NOT NULL,
    created_at   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notices_read (
    profile TEXT NOT NULL COLLATE NOCASE,
    key     TEXT NOT NULL,
    read_at REAL NOT NULL,
    PRIMARY KEY (profile, key)
);
-- Audiobooks (1.2, books.py): a book is a folder of files or one file in the audiobooks folder
-- (<audiobooks folder>/<store>/...). file_meta = what the files say (JSON), chosen = what a match or an edit set
-- (JSON, wins over file_meta; clearing it = "use my file's details again"). Shelves say who each book is for;
-- places are per person (position_s = seconds into the whole book).
CREATE TABLE IF NOT EXISTS books (
    id          TEXT PRIMARY KEY,
    store       TEXT NOT NULL COLLATE NOCASE,
    relpath     TEXT NOT NULL,
    file_meta   TEXT NOT NULL DEFAULT '{}',
    chosen      TEXT NOT NULL DEFAULT '{}',
    duration_s  REAL NOT NULL DEFAULT 0,
    cover       TEXT,
    match_state TEXT NOT NULL DEFAULT 'none',  -- none | auto | picked | needs | nomatch | kept
    candidates  TEXT,
    matched_at  REAL,
    imported_by TEXT,
    added_at    REAL NOT NULL,
    updated_at  REAL NOT NULL,
    seen_at     REAL
);
CREATE INDEX IF NOT EXISTS books_store ON books (store, relpath);
CREATE TABLE IF NOT EXISTS book_files (
    book_id    TEXT NOT NULL,
    idx        INTEGER NOT NULL,
    relpath    TEXT NOT NULL,
    duration_s REAL NOT NULL,
    start_s    REAL NOT NULL,
    PRIMARY KEY (book_id, idx)
);
CREATE TABLE IF NOT EXISTS book_shelf (
    profile  TEXT NOT NULL COLLATE NOCASE,
    book_id  TEXT NOT NULL,
    added_at REAL NOT NULL,
    added_by TEXT,
    PRIMARY KEY (profile, book_id)
);
CREATE TABLE IF NOT EXISTS book_progress (
    profile     TEXT NOT NULL COLLATE NOCASE,
    book_id     TEXT NOT NULL,
    position_s  REAL NOT NULL DEFAULT 0,
    finished    INTEGER NOT NULL DEFAULT 0,
    finished_at REAL,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (profile, book_id)
);
-- Audiobooks step 2 (booklog.py, bookauthors.py): bookmarks, listening sessions (kept apart from music plays),
-- collections (a person's own groups of books, in order) and author bios / photos (Audnexus, by name).
CREATE TABLE IF NOT EXISTS book_bookmarks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    profile    TEXT NOT NULL COLLATE NOCASE,
    book_id    TEXT NOT NULL,
    position_s REAL NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS book_bookmarks_by ON book_bookmarks (profile, book_id);
CREATE TABLE IF NOT EXISTS book_sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    profile    TEXT NOT NULL COLLATE NOCASE,
    book_id    TEXT NOT NULL,
    device     TEXT NOT NULL DEFAULT '',
    started_at REAL NOT NULL,
    ended_at   REAL NOT NULL,
    listened_s REAL NOT NULL DEFAULT 0,
    start_pos  REAL NOT NULL DEFAULT 0,
    end_pos    REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS book_sessions_by ON book_sessions (profile, ended_at);
CREATE TABLE IF NOT EXISTS book_collections (
    id          TEXT PRIMARY KEY,
    profile     TEXT NOT NULL COLLATE NOCASE,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS book_collection_items (
    collection_id TEXT NOT NULL,
    book_id       TEXT NOT NULL,
    pos           INTEGER NOT NULL,
    added_at      REAL NOT NULL,
    PRIMARY KEY (collection_id, book_id)
);
CREATE TABLE IF NOT EXISTS book_authors (
    key         TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    asin        TEXT,
    description TEXT,
    photo       TEXT,
    found       INTEGER NOT NULL DEFAULT 0,
    looked_at   REAL NOT NULL
);

-- Is the YouTube account still Premium (premium.py)? premium NULL = not known yet.
CREATE TABLE IF NOT EXISTS premium_state (
    account    TEXT PRIMARY KEY COLLATE NOCASE,
    premium    INTEGER,
    misses     INTEGER NOT NULL DEFAULT 0,
    ref_video  TEXT,
    changed_at REAL,
    checked_at REAL
);
-- Series put together by hand (Josh, 2 Dec 2026: Audible re-releases books under other series names): a series' key
-- -> the series it belongs to. books.details() shows the target's name everywhere.
CREATE TABLE IF NOT EXISTS book_series_merge (
    store      TEXT NOT NULL COLLATE NOCASE,
    from_key   TEXT NOT NULL,
    to_name    TEXT NOT NULL,
    merged_at  REAL NOT NULL,
    PRIMARY KEY (store, from_key)
);
-- A series' books on Audible (bookseries.py), for the ones you don't have; kept a week.
CREATE TABLE IF NOT EXISTS book_series_catalog (
    series_key TEXT PRIMARY KEY,
    members    TEXT NOT NULL,           -- JSON list: asin, seq, title, authors, released, cover, link
    fetched_at REAL NOT NULL
);
-- Live radio (radio.py): stations as the directory described them (kept for favourites), and each person's own.
CREATE TABLE IF NOT EXISTS radio_stations (
    id        TEXT PRIMARY KEY,         -- radio-browser.info's station uuid
    data      TEXT NOT NULL,            -- radio.Station as JSON
    cached_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS radio_favourites (
    profile    TEXT NOT NULL COLLATE NOCASE,
    station_id TEXT NOT NULL,
    position   INTEGER NOT NULL DEFAULT 0,
    added_at   REAL NOT NULL,
    PRIMARY KEY (profile, station_id)
);
CREATE TABLE IF NOT EXISTS radio_recent (
    profile    TEXT NOT NULL COLLATE NOCASE,
    station_id TEXT NOT NULL,
    played_at  REAL NOT NULL,
    PRIMARY KEY (profile, station_id)
);
-- Other YouTube ids of songs on the PC (1 Dec 2026): YouTube re-issues albums with new song ids (GTA VI's deluxe album:
-- 61 songs, 9 ids still the same), so a song is matched by title + artist + length too and its new id kept here.
CREATE TABLE IF NOT EXISTS video_aliases (
    store      TEXT NOT NULL,
    video_id   TEXT NOT NULL,
    track_id   INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    PRIMARY KEY (store, video_id)
);
"""

CONTENT_TYPES = {".m4a": "audio/mp4", ".opus": "audio/ogg", ".ogg": "audio/ogg",
                 ".mp3": "audio/mpeg", ".flac": "audio/flac"}


def db_path() -> Path:
    path = app_data_dir() / "dielify.db"
    legacy = path.with_name("ymp.db")  # the database's name before the rename to Dielify
    if not path.exists() and legacy.exists():
        for suffix in ("", "-wal", "-shm"):
            old = legacy.with_name(legacy.name + suffix)
            if old.exists():
                old.rename(path.with_name(path.name + suffix))
    return path


def _fold(text: str | None) -> str | None:
    return text.casefold() if text else text


def _migrate(conn: sqlite3.Connection) -> None:
    """Columns added after the first release (CREATE TABLE IF NOT EXISTS won't add them)."""
    ecols = {r[1] for r in conn.execute("PRAGMA table_info(podcast_episodes)")}
    if ecols and "audio_url" not in ecols:  # 1.1 step 6: podcasts by RSS link
        conn.execute("ALTER TABLE podcast_episodes ADD COLUMN audio_url TEXT")
        conn.execute("ALTER TABLE podcast_episodes ADD COLUMN mime TEXT")
        conn.execute("ALTER TABLE podcast_episodes ADD COLUMN explicit INTEGER")
    if ecols and "published_at" not in ecols:  # 1.0.6: episode release dates (Josh: "no idea how old they are")
        conn.execute("ALTER TABLE podcast_episodes ADD COLUMN published_at REAL")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(downloads)")}
    if "priority" not in cols:  # 0.6: "download next" (1 = jump the queue)
        conn.execute("ALTER TABLE downloads ADD COLUMN priority INTEGER NOT NULL DEFAULT 0")
    pcols = {r[1] for r in conn.execute("PRAGMA table_info(playlists)")}
    if "kind" not in pcols:  # 0.8.2: Dielify-made mixes are playlists too
        conn.execute("ALTER TABLE playlists ADD COLUMN kind TEXT NOT NULL DEFAULT 'user'")
        conn.execute("ALTER TABLE playlists ADD COLUMN mix_key TEXT")
        conn.execute("ALTER TABLE playlists ADD COLUMN description TEXT")
    tcols = {r[1] for r in conn.execute("PRAGMA table_info(tracks)")}
    bcols = {r[1] for r in conn.execute("PRAGMA table_info(books)")}
    if bcols and "who_pending" not in bcols:  # 2 Dec 2026: a new book waits for "Who is this for?" (Josh)
        conn.execute("ALTER TABLE books ADD COLUMN who_pending INTEGER NOT NULL DEFAULT 0")
    if "upgrade_tried_at" not in tcols:  # 21 Nov 2026: when a full-quality copy was last tried (upgrades.py)
        conn.execute("ALTER TABLE tracks ADD COLUMN upgrade_tried_at REAL")
    if "rules" not in pcols:  # 0.9.6: smart playlists (smart.py)
        conn.execute("ALTER TABLE playlists ADD COLUMN rules TEXT")
    if "shared" not in pcols:  # 0.9.8: shared household playlists (playlists.py)
        conn.execute("ALTER TABLE playlists ADD COLUMN shared INTEGER NOT NULL DEFAULT 0")
    ocols = {r[1] for r in conn.execute("PRAGMA table_info(playlist_ops)")}
    if ocols and "before_video" not in ocols:  # 1.0.12: songs moved in a playlist go to YouTube Music too
        conn.execute("ALTER TABLE playlist_ops ADD COLUMN before_video TEXT")
        conn.execute("ALTER TABLE playlist_ops ADD COLUMN before_set TEXT")
    icols = {r[1] for r in conn.execute("PRAGMA table_info(playlist_items)")}
    if "added_by" not in icols:  # 0.9.8: who added a song to a shared playlist
        conn.execute("ALTER TABLE playlist_items ADD COLUMN added_by TEXT")
    ycols = {r[1] for r in conn.execute("PRAGMA table_info(yt_artists)")}
    if "photo_tried_at" not in ycols:  # 0.9.9: artist photos (artwork.py)
        conn.execute("ALTER TABLE yt_artists ADD COLUMN photo_tried_at REAL")
    tcols = {r[1] for r in conn.execute("PRAGMA table_info(tracks)")}
    if "loudness" not in tcols:  # 0.9: volume levelling (leveller.py); NULL = not measured yet
        conn.execute("ALTER TABLE tracks ADD COLUMN loudness REAL")
    # lyrics were removed in 0.9.9 (Josh): drop what 0.9.0-0.9.8 kept
    conn.execute("DROP TABLE IF EXISTS lyrics_fts")
    conn.execute("DROP TABLE IF EXISTS lyrics")
    if conn.execute("PRAGMA user_version").fetchone()[0] < 1:
        _to_households(conn)


def _to_households(conn: sqlite3.Connection) -> None:
    """0.9.1: every song moves into its owner's library (library_items), with its play
    count, last play, star and pin; album/artist stars move to `stars`; every profile that
    has songs becomes a parent with its own store. The old tracks/albums/artists columns
    are left as they were (no longer read). A copy of the database is taken first."""
    if conn.execute("SELECT 1 FROM tracks LIMIT 1").fetchone():
        copy = db_path().with_name("dielify-before-0.9.1.db")
        if not copy.exists():
            conn.commit()
            try:
                conn.execute("VACUUM INTO ?", (str(copy),))
                log.info("Database copied to %s before moving to per-person libraries", copy)
            except sqlite3.Error as e:  # another thread got there first; the move itself keeps all data
                log.warning("Database copy before 0.9.1 not made: %s", e)
    conn.execute("INSERT OR IGNORE INTO library_items (profile, track_id, added_at, added_by, "
                 "play_count, last_played, starred_at, pinned) SELECT profile, id, created_at, 'scan', "
                 "play_count, last_played, starred_at, pinned FROM tracks")
    for kind, table in (("album", "albums"), ("artist", "artists")):
        conn.execute(f"INSERT OR IGNORE INTO stars (profile, kind, item_id, starred_at) "
                     f"SELECT profile, '{kind}', id, starred_at FROM {table} WHERE starred_at IS NOT NULL")
    conn.execute("INSERT OR IGNORE INTO people (profile, role, store, created_at) "
                 "SELECT DISTINCT profile, 'parent', profile, ? FROM tracks", (time.time(),))
    conn.execute("PRAGMA user_version = 1")
    conn.commit()


_ready_lock = threading.Lock()
_ready: dict = {}  # databases already set up in this process: _file_key -> user_version


def _file_key(path) -> tuple:
    try:
        st = os.stat(path)
        return (str(path), st.st_ino, st.st_dev, st.st_ctime_ns)
    except OSError:
        return (str(path), None)


@contextmanager
def connect():
    path = db_path()
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("fold", 1, _fold, deterministic=True)  # Unicode-aware lower()
    # Journal mode, tables and migrations, one thread at a time: two threads adding the same
    # column to a new database at once failed with "duplicate column name", and switching a new
    # database to WAL from many threads at once failed with "database is locked". (Run on every
    # connection, so a database restored from a backup is brought up to date too.)
    # Once per database file per process (it cost ~3.5 ms and a global lock on every one of the
    # thousands of connections a day; review 29 Nov). A restored backup is a new file: set up again.
    # (The database's user_version is part of the check: cheap, and it changes if someone puts an
    # older database in place while Dielify runs.)
    key = _file_key(path)
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if _ready.get(key) != version:
        with _ready_lock:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            _migrate(conn)
            conn.commit()
            _ready[_file_key(path)] = conn.execute("PRAGMA user_version").fetchone()[0]
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


@dataclass
class ScanResult:
    added: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    errors: list[str] = field(default_factory=list)
    kept_missing: int = 0           # files not found but NOT removed (see Library.scan)
    missing_reason: str | None = None


def _year(text) -> int | None:
    text = str(text or "")
    return int(text[:4]) if text[:4].isdigit() else None


# --- people -----------------------------------------------------------------------

ROLES = ("parent", "child")


def person(profile: str) -> dict:
    """A profile's role and music store. A profile not seen before is a parent with its
    own store (its own folder), which is how every profile worked before 0.9.1."""
    with connect() as conn:
        row = conn.execute("SELECT profile, role, store FROM people WHERE profile = ?", (profile,)).fetchone()
        if row is None:
            conn.execute("INSERT OR IGNORE INTO people (profile, role, store, created_at) "
                         "VALUES (?, 'parent', ?, ?)", (profile, profile, time.time()))
            row = conn.execute("SELECT profile, role, store FROM people WHERE profile = ?", (profile,)).fetchone()
    return dict(row)


def set_person(profile: str, role: str = "parent", store: str | None = None) -> dict:
    """Add or change a person: a child (or a second parent) can share another's store."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    store = person(store)["profile"] if store else None
    p = person(profile)
    with connect() as conn:
        conn.execute("UPDATE people SET role = ?, store = ? WHERE profile = ?",
                     (role, store or p["store"], p["profile"]))
    return person(profile)


def people() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT profile, role, store, created_at FROM people ORDER BY created_at")]


def signin_of(profile: str) -> str:
    """Whose YouTube sign-in a person uses: the owner of their store (a child uses the
    parent's, behind the scenes)."""
    return person(profile)["store"]


# Tables with one row set per person (removing a person clears these; files stay).
_PERSON_TABLES = ("library_items", "stars", "plays", "playlists", "ratings", "explore_songs",
                  "discovery_lists", "taste_out", "follows", "prefs", "book_shelf", "book_progress",
                  "book_bookmarks", "book_sessions", "book_collections")


def forget_person(profile: str) -> None:
    """Remove a person's library, history, ratings and playlists (not their files: songs
    only they had stay in the store, shown under Household). Their waiting downloads stop."""
    p = person(profile)["profile"]
    with connect() as conn:
        for table in _PERSON_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE profile = ?", (p,))
        conn.execute("DELETE FROM book_collection_items WHERE collection_id NOT IN (SELECT id FROM book_collections)")
        conn.execute("UPDATE downloads SET status = 'cancelled', error = 'Person removed' "
                     "WHERE profile = ? AND status IN ('queued', 'downloading', 'processing')", (p,))
        conn.execute("DELETE FROM people WHERE profile = ?", (p,))


def profiles() -> list[str]:
    """Everyone who has songs in their library (for the background jobs: mixes, discovery)."""
    with connect() as conn:
        return [r[0] for r in conn.execute("SELECT DISTINCT profile FROM library_items ORDER BY profile")]


def library_for(profile: str, settings=None) -> "Library":
    """The Library of this person: their own song list, over their household's store."""
    from . import settings as settings_mod
    p = person(profile)
    s = settings or settings_mod.load()
    return Library(p["profile"], s.profile_library(p["store"]), store=p["store"], role=p["role"])


# --- the same song under another YouTube id -------------------------------------------------------------------------

import re as _re  # noqa: E402
import unicodedata as _ud  # noqa: E402

_FEAT = _re.compile(r"\s*[\(\[](?:feat\.?|ft\.?|featuring|with)\s[^\)\]]*[\)\]]", _re.I)
_FROM = _re.compile(r"\s*[\(\[]from [^\)\]]*[\)\]]", _re.I)
_TAIL = _re.compile(r"\s+-\s+(?:\d{4}\s+)?(?:remaster(?:ed)?|single version|radio edit|explicit|clean)\b.*$", _re.I)


def song_title_key(title: str) -> str:
    """A title as compared across YouTube ids: no "(feat. ...)", "(from ...)", " - Remastered", accents, case or
    punctuation. Remixes, live and other versions stay different songs."""
    t = _FEAT.sub("", title or "")
    t = _FROM.sub("", t)
    t = _TAIL.sub("", t)
    t = _ud.normalize("NFKD", t).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return " ".join(_re.sub(r"[^a-z0-9]+", " ", t).split())


def _artist_words(text: str) -> str:
    t = _ud.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return " " + " ".join(_re.sub(r"[^a-z0-9$]+", " ", t).split()) + " "


class _SongIndex:
    """title key -> [(track id, artist words, length)] of one store, rebuilt when its songs change."""

    def __init__(self, rows):
        self.by_title: dict[str, list[tuple[int, str, int | None]]] = {}
        for r in rows:
            words = _artist_words(f"{r['artist']} {r['album_artist'] or ''}")
            self.by_title.setdefault(song_title_key(r["title"]), []).append((r["id"], words, r["duration_s"]))

    def match(self, title: str, artists: list[str], duration_s: int | None) -> int | None:
        cands = self.by_title.get(song_title_key(title))
        if not cands or not artists:
            return None
        lead = _artist_words(artists[0]).strip()
        best = None
        for tid, words, length in cands:
            if not lead or f" {lead} " not in words:
                continue
            if duration_s and length:
                gap = abs(duration_s - length)
                if gap > 4:      # same name, different recording (a live or extended cut)
                    continue
            else:
                gap = 5          # no length to compare: only if nothing better
            if best is None or gap < best[0]:
                best = (gap, tid)
        return best[1] if best else None


_indexes: dict[str, tuple[tuple, _SongIndex]] = {}
_index_lock = threading.Lock()


def _song_index(store: str) -> _SongIndex:
    with connect() as conn:
        stamp = tuple(conn.execute("SELECT COUNT(*), MAX(id), MAX(mtime) FROM tracks WHERE profile = ?",
                                   (store,)).fetchone())
        with _index_lock:
            hit = _indexes.get(store)
            if hit and hit[0] == stamp:
                return hit[1]
        rows = conn.execute("SELECT t.id, t.title, t.artist, t.duration_s, ar.name AS album_artist FROM tracks t "
                            "LEFT JOIN artists ar ON ar.id = t.artist_id WHERE t.profile = ?", (store,)).fetchall()
    index = _SongIndex(rows)
    with _index_lock:
        _indexes[store] = (stamp, index)
    return index


class Library:
    """One person's music. The files live in a store: `root` is the store owner's folder
    (Artist/Album/Track), and tracks.profile is that owner. The person's library is their
    own list of songs in it (library_items), with their own play counts and stars, so two
    people can share one copy of a file and still have separate libraries.
    Before 0.9.1 (and still, for one person) store = profile."""

    def __init__(self, profile: str, root: Path, store: str | None = None, role: str = "parent"):
        self.profile = profile
        self.store = store or profile
        self.role = role
        self.root = Path(root)

    def path_of(self, track: sqlite3.Row) -> Path:
        return self.root / Path(track["relpath"])

    # --- indexing (the store's files) ------------------------------------------------

    def _audio_files(self):
        if not self.root.exists():
            return
        for path in self.root.rglob("*"):
            if path.suffix.lower() not in AUDIO_EXTS or not path.is_file():
                continue
            parts = path.relative_to(self.root).parts
            if any(part.startswith(".dielify-dl-") or part.startswith(".dielify-moving-") for part in parts):
                continue  # download still in progress / files still being moved up (folders.py)
            if parts and parts[0] == "Podcasts":
                continue  # podcast episodes (podcasts.py) are not songs
            yield path

    # A scan that would remove this many songs (and this share of them) removes none unless asked:
    # the drive is more likely asleep / unplugged / a wrong folder than the music really gone.
    MISSING_MIN, MISSING_SHARE = 20, 0.25

    def scan(self, remove_missing: bool = False) -> ScanResult:
        """Bring the index in line with the store's folder. New files found this way join
        the store owner's library (whoever copied them in there).

        Removing a song's row also removes everyone's play counts and stars for it, so missing
        files are only removed when the folder is there and only a few are missing, or when
        `remove_missing` (the PC asked the person first). Review, 29 Nov 2026: a scan with drive E:
        not ready (or a mistyped music folder) used to wipe the whole library."""
        from .watch import MUSIC_LOCK
        with MUSIC_LOCK:  # never sees one of Dielify's own changes half done (watch.py)
            return self._scan(remove_missing)

    def _scan(self, remove_missing: bool) -> ScanResult:
        res = ScanResult()
        with connect() as conn:
            known = {r["relpath"]: r for r in conn.execute(
                "SELECT id, relpath, size, mtime, video_id FROM tracks WHERE profile = ?",
                (self.store,))}
            seen: set[str] = set()
            new_files = []
            for path in self._audio_files():
                rel = path.relative_to(self.root).as_posix()
                seen.add(rel)
                st = path.stat()
                row = known.get(rel)
                if row and row["size"] == st.st_size and row["mtime"] == st.st_mtime:
                    res.unchanged += 1
                    continue
                new_files.append((path, rel, row))
            # Files that disappeared; a re-download under a new name (e.g. .m4a ->
            # .opus) takes over the old row so play counts and stars survive.
            gone = {rel: row for rel, row in known.items() if rel not in seen}
            gone_by_video = {row["video_id"]: row for row in gone.values() if row["video_id"]}
            for path, rel, row in new_files:
                try:
                    tags = read_tags(path)
                except Exception as e:  # unreadable or untagged oddity: report, keep going
                    res.errors.append(f"{rel}: {e}")
                    continue
                if row is None and tags.get("video_id") in gone_by_video:
                    row = gone_by_video.pop(tags["video_id"])
                    gone.pop(row["relpath"], None)
                self._upsert(conn, path, rel, tags, row["id"] if row else None, owner=self.store, how="scan")
                if row:
                    res.updated += 1
                else:
                    res.added += 1
            if gone and not remove_missing:
                reason = None
                if not self.root.is_dir():
                    reason = f"The music folder isn't there ({self.root}): is the drive connected?"
                elif not seen:
                    reason = f"No music was found in {self.root}: is the drive ready?"
                elif len(gone) >= self.MISSING_MIN and len(gone) > self.MISSING_SHARE * len(known):
                    reason = f"{len(gone)} songs' files weren't found in {self.root}"
                if reason:
                    res.kept_missing, res.missing_reason = len(gone), reason
                    log.warning("Scan of %s: %s; kept them (nothing removed)", self.store, reason)
                    gone = {}
            for row in gone.values():  # the file is gone, so it's gone from every library
                conn.execute("DELETE FROM tracks WHERE id = ?", (row["id"],))
                res.removed += 1
            self._prune(conn)
        return res

    def index_file(self, path: Path, added_by: str = "download") -> int:
        """Add or refresh one file (called right after a download) and put it in this
        person's library."""
        rel = Path(path).relative_to(self.root).as_posix()
        tags = read_tags(Path(path))
        with connect() as conn:
            row = conn.execute("SELECT id FROM tracks WHERE profile = ? AND relpath = ?",
                               (self.store, rel)).fetchone()
            if row is None and tags.get("video_id"):
                row = conn.execute("SELECT id FROM tracks WHERE profile = ? AND video_id = ?",
                                   (self.store, tags["video_id"])).fetchone()
            track_id = self._upsert(conn, Path(path), rel, tags, row["id"] if row else None,
                                    owner=self.profile, how=added_by)
            self._join(conn, track_id, added_by)
            self._prune(conn)
        return track_id

    def moved(self, track_id: int, path: Path) -> None:
        """A song's file got a new place and new tags (details.py): update its row in place,
        so libraries, playlists and play counts stay with it. Nobody's library changes."""
        rel = Path(path).relative_to(self.root).as_posix()
        with connect() as conn:
            self._upsert(conn, Path(path), rel, read_tags(Path(path)), track_id)
            self._prune(conn)

    def _join(self, conn, track_id: int, added_by: str) -> bool:
        return conn.execute(
            "INSERT OR IGNORE INTO library_items (profile, track_id, added_at, added_by) "
            "SELECT ?, id, ?, ? FROM tracks WHERE id = ? AND profile = ?",
            (self.profile, time.time(), added_by, track_id, self.store)).rowcount > 0

    def _upsert(self, conn, path: Path, rel: str, tags: dict, track_id: int | None,
                owner: str | None = None, how: str = "scan") -> int:
        parts = Path(rel).parts
        folder_artist = parts[0] if len(parts) >= 3 else None
        folder_album = parts[1] if len(parts) >= 3 else None
        artist = tags.get("artist") or folder_artist or "Unknown Artist"
        album_artist = tags.get("album_artist") or artist
        album = tags.get("album") or folder_album or "Singles"
        now = time.time()

        conn.execute("INSERT OR IGNORE INTO artists (profile, name) VALUES (?, ?)",
                     (self.store, album_artist))
        artist_id = conn.execute("SELECT id FROM artists WHERE profile = ? AND name = ?",
                                 (self.store, album_artist)).fetchone()["id"]
        conn.execute("INSERT OR IGNORE INTO albums (profile, artist_id, name, created_at) "
                     "VALUES (?, ?, ?, ?)", (self.store, artist_id, album, now))
        album_id = conn.execute("SELECT id FROM albums WHERE artist_id = ? AND name = ?",
                                (artist_id, album)).fetchone()["id"]

        st = path.stat()
        values = dict(profile=self.store, relpath=rel, album_id=album_id, artist_id=artist_id,
                      title=tags.get("title") or path.stem, artist=artist,
                      year=_year(tags.get("year")), track_no=tags.get("track"),
                      duration_s=round(tags["length_s"]) if tags.get("length_s") else None,
                      bitrate_kbps=tags.get("bitrate_kbps"), suffix=path.suffix.lower().lstrip("."),
                      size=st.st_size, mtime=st.st_mtime, video_id=tags.get("video_id"),
                      has_cover=int(bool(tags.get("cover_bytes"))))
        if track_id is None:
            values["created_at"] = now
            cols = ", ".join(values)
            marks = ", ".join("?" * len(values))
            track_id = conn.execute(f"INSERT INTO tracks ({cols}) VALUES ({marks})",
                                    tuple(values.values())).lastrowid
            conn.execute("INSERT OR IGNORE INTO library_items (profile, track_id, added_at, added_by) "
                         "VALUES (?, ?, ?, ?)", (owner or self.store, track_id, now, how))
            return track_id
        sets = ", ".join(f"{k} = ?" for k in values)
        # the file changed: measure its loudness again (leveller.py)
        conn.execute("UPDATE tracks SET loudness = NULL WHERE id = ? AND (mtime != ? OR size != ?)",
                     (track_id, st.st_mtime, st.st_size))
        conn.execute(f"UPDATE tracks SET {sets} WHERE id = ?", (*values.values(), track_id))
        return track_id

    def _prune(self, conn) -> None:
        conn.execute("DELETE FROM albums WHERE profile = ? AND id NOT IN "
                     "(SELECT DISTINCT album_id FROM tracks WHERE profile = ?)",
                     (self.store, self.store))
        conn.execute("DELETE FROM artists WHERE profile = ? AND id NOT IN "
                     "(SELECT DISTINCT artist_id FROM albums WHERE profile = ?)",
                     (self.store, self.store))

    # --- this person's library -----------------------------------------------------

    def add(self, track_id: int, added_by: str = "added") -> bool:
        """Put a song that's already in the store into this library (no download).
        False if it isn't in the store."""
        with connect() as conn:
            self._join(conn, track_id, added_by)
            return conn.execute("SELECT 1 FROM library_items WHERE profile = ? AND track_id = ?",
                                (self.profile, track_id)).fetchone() is not None

    def add_many(self, track_ids: list[int], added_by: str = "added") -> int:
        """Put songs from the store into this library. Returns how many were new to it."""
        with connect() as conn:
            return sum(self._join(conn, int(t), added_by) for t in track_ids)

    # Songs in the store that aren't in this library (the Household shelf).
    _HOUSEHOLD_SELECT = """
        SELECT t.id, t.profile AS store, t.relpath, t.album_id, t.artist_id, t.title, t.artist,
               t.year, t.track_no, t.duration_s, t.bitrate_kbps, t.suffix, t.size, t.mtime,
               t.video_id, t.has_cover, t.loudness, t.created_at, 0 AS play_count,
               NULL AS last_played, NULL AS starred_at, 0 AS pinned,
               al.name AS album, ar.name AS album_artist
        FROM tracks t JOIN albums al ON al.id = t.album_id JOIN artists ar ON ar.id = t.artist_id
        WHERE t.profile = :store
          AND NOT EXISTS (SELECT 1 FROM library_items li WHERE li.track_id = t.id AND li.profile = :p)"""

    def household(self, query: str = "", limit: int = 200, offset: int = 0) -> list[sqlite3.Row]:
        """Songs already on the PC (in the household's store) that aren't in this library:
        newest first, or matching `query`."""
        q = query.strip().casefold()
        if q:
            return self._q(self._HOUSEHOLD_SELECT + " AND (fold(t.title) LIKE :q OR fold(t.artist) LIKE :q "
                           "OR fold(al.name) LIKE :q) ORDER BY fold(t.artist), fold(al.name), t.track_no "
                           "LIMIT :n OFFSET :o", store=self.store, q=f"%{q}%", n=limit, o=offset)
        return self._q(self._HOUSEHOLD_SELECT + " ORDER BY t.created_at DESC, t.album_id, t.track_no "
                       "LIMIT :n OFFSET :o", store=self.store, n=limit, o=offset)

    def store_track_by_video(self, video_id: str) -> sqlite3.Row | None:
        """A song in the store (whoever's library it's in) with this YouTube id."""
        sql = self._HOUSEHOLD_SELECT.split("AND NOT EXISTS")[0] + (
            " AND (t.video_id = :v OR t.id IN (SELECT track_id FROM video_aliases WHERE store = :store AND video_id = :v))"
            " ORDER BY t.video_id = :v DESC, t.id LIMIT 1")
        rows = self._q(sql, store=self.store, v=video_id)
        return rows[0] if rows else None

    def household_track(self, track_id: int) -> sqlite3.Row | None:
        rows = self._q(self._HOUSEHOLD_SELECT + " AND t.id = :id", store=self.store, id=track_id)
        return rows[0] if rows else None

    def store_video_ids(self) -> dict[str, int]:
        """video id -> track id for every song in the store, in this library or not (other ids of the same song
        included: video_aliases)."""
        with connect() as conn:
            out = {r[0]: r[1] for r in conn.execute(
                "SELECT va.video_id, va.track_id FROM video_aliases va JOIN tracks t ON t.id = va.track_id "
                "WHERE va.store = ?", (self.store,))}
            out.update({r[0]: r[1] for r in conn.execute(
                "SELECT video_id, id FROM tracks WHERE profile = ? AND video_id IS NOT NULL", (self.store,))})
            return out

    # --- queries (all scoped to this person's library) ---------------------------------

    # Per-person columns come from library_items (li); created_at = when it joined this library.
    _TRACK_SELECT = """
        SELECT t.id, t.profile AS store, t.relpath, t.album_id, t.artist_id, t.title, t.artist,
               t.year, t.track_no, t.duration_s, t.bitrate_kbps, t.suffix, t.size, t.mtime,
               t.video_id, t.has_cover, t.loudness, li.added_at AS created_at, li.play_count,
               li.last_played, li.starred_at, li.pinned, al.name AS album, ar.name AS album_artist
        FROM library_items li JOIN tracks t ON t.id = li.track_id
        JOIN albums al ON al.id = t.album_id JOIN artists ar ON ar.id = t.artist_id
        WHERE li.profile = :p"""

    _ALBUM_SELECT = """
        SELECT al.id, al.profile, al.artist_id, al.name, MIN(li.added_at) AS created_at,
               sa.starred_at AS starred_at, ar.name AS artist,
               COUNT(t.id) AS song_count, COALESCE(SUM(t.duration_s), 0) AS duration,
               MAX(t.year) AS year, COALESCE(SUM(li.play_count), 0) AS play_count,
               MAX(li.last_played) AS last_played,
               (SELECT c.id FROM tracks c JOIN library_items cl ON cl.track_id = c.id AND cl.profile = :p
                WHERE c.album_id = al.id AND c.has_cover = 1 ORDER BY c.track_no LIMIT 1) AS cover_track_id
        FROM library_items li JOIN tracks t ON t.id = li.track_id
        JOIN albums al ON al.id = t.album_id JOIN artists ar ON ar.id = al.artist_id
        LEFT JOIN stars sa ON sa.profile = :p AND sa.kind = 'album' AND sa.item_id = al.id
        WHERE li.profile = :p"""

    _ARTIST_SELECT = """
        SELECT ar.id, ar.profile, ar.name, sr.starred_at AS starred_at,
               COUNT(DISTINCT al.id) AS album_count, MIN(al.id) AS first_album_id
        FROM library_items li JOIN tracks t ON t.id = li.track_id
        JOIN albums al ON al.id = t.album_id JOIN artists ar ON ar.id = al.artist_id
        LEFT JOIN stars sr ON sr.profile = :p AND sr.kind = 'artist' AND sr.item_id = ar.id
        WHERE li.profile = :p"""

    def _q(self, sql: str, **params) -> list[sqlite3.Row]:
        with connect() as conn:
            return conn.execute(sql, {"p": self.profile, **params}).fetchall()

    def artists(self) -> list[sqlite3.Row]:
        return self._q(self._ARTIST_SELECT + " GROUP BY ar.id ORDER BY fold(ar.name)")

    def artist(self, artist_id: int) -> sqlite3.Row | None:
        rows = self._q(self._ARTIST_SELECT + " AND ar.id = :id GROUP BY ar.id", id=artist_id)
        return rows[0] if rows else None

    def albums_by_artist(self, artist_id: int) -> list[sqlite3.Row]:
        return self._q(self._ALBUM_SELECT + " AND al.artist_id = :id GROUP BY al.id "
                       "ORDER BY MAX(t.year), fold(al.name)", id=artist_id)

    def album(self, album_id: int) -> sqlite3.Row | None:
        rows = self._q(self._ALBUM_SELECT + " AND al.id = :id GROUP BY al.id", id=album_id)
        return rows[0] if rows else None

    def tracks_on_album(self, album_id: int) -> list[sqlite3.Row]:
        return self._q(self._TRACK_SELECT + " AND t.album_id = :id "
                       "ORDER BY t.track_no, fold(t.title)", id=album_id)

    def track(self, track_id: int) -> sqlite3.Row | None:
        rows = self._q(self._TRACK_SELECT + " AND t.id = :id", id=track_id)
        return rows[0] if rows else None

    def album_list(self, kind: str, size: int = 10, offset: int = 0,
                   from_year: int | None = None, to_year: int | None = None) -> list[sqlite3.Row]:
        where, order = "", {
            "newest": "MIN(li.added_at) DESC",
            "alphabeticalByName": "fold(al.name)",
            "alphabeticalByArtist": "fold(ar.name), MAX(t.year), fold(al.name)",
            "frequent": "SUM(li.play_count) DESC",
            "highest": "SUM(li.play_count) DESC",
            "recent": "MAX(li.last_played) DESC",
            "starred": "fold(al.name)",
            "random": "RANDOM()",
        }.get(kind)
        if kind == "byYear":
            lo, hi = from_year or 0, to_year or 9999
            order = "MAX(t.year) DESC" if lo > hi else "MAX(t.year)"
            lo, hi = min(lo, hi), max(lo, hi)
            where = f" HAVING MAX(t.year) BETWEEN {int(lo)} AND {int(hi)}"
        elif kind == "starred":
            where = " HAVING MAX(sa.starred_at) IS NOT NULL"
        elif kind in ("frequent", "highest"):
            where = " HAVING SUM(li.play_count) > 0"
        elif kind == "recent":
            where = " HAVING MAX(li.last_played) IS NOT NULL"
        if order is None:  # byGenre and anything unknown: no genres yet
            return []
        return self._q(self._ALBUM_SELECT + f" GROUP BY al.id{where} ORDER BY {order} "
                       "LIMIT :size OFFSET :offset", size=size, offset=offset)

    def search(self, query: str, artist_count=20, artist_offset=0, album_count=20,
               album_offset=0, song_count=20, song_offset=0) -> tuple[list, list, list]:
        """Case-insensitive substring search. An empty query returns everything
        (Symfonium and others sync the whole library this way)."""
        q = query.strip().strip('"').casefold()
        like = f"%{q}%"
        artists = self._q(self._ARTIST_SELECT + " AND fold(ar.name) LIKE :q GROUP BY ar.id "
                          "ORDER BY fold(ar.name) LIMIT :n OFFSET :o",
                          q=like, n=artist_count, o=artist_offset) if artist_count else []
        albums = self._q(self._ALBUM_SELECT + " AND (fold(al.name) LIKE :q OR fold(ar.name) LIKE :q) "
                         "GROUP BY al.id ORDER BY fold(al.name) LIMIT :n OFFSET :o",
                         q=like, n=album_count, o=album_offset) if album_count else []
        songs = self._q(self._TRACK_SELECT + " AND (fold(t.title) LIKE :q OR fold(t.artist) LIKE :q "
                        "OR fold(al.name) LIKE :q) ORDER BY fold(t.artist), fold(al.name), t.track_no "
                        "LIMIT :n OFFSET :o", q=like, n=song_count, o=song_offset) if song_count else []
        return artists, albums, songs

    def track_by_video(self, video_id: str) -> sqlite3.Row | None:
        rows = self._q(self._TRACK_SELECT + " AND (t.video_id = :v OR t.id IN (SELECT track_id FROM video_aliases "
                       "WHERE store = :store AND video_id = :v)) ORDER BY t.video_id = :v DESC, t.id LIMIT 1",
                       v=video_id, store=self.store)
        return rows[0] if rows else None

    def video_ids(self) -> dict[str, int]:
        """video id -> track id of the songs in this library (for marking discovery
        results "in your library"), other ids YouTube gave the same songs included."""
        out = {r["video_id"]: r["id"] for r in self._q(
            "SELECT va.video_id, va.track_id AS id FROM video_aliases va JOIN library_items li "
            "ON li.track_id = va.track_id AND li.profile = :p WHERE va.store = :store", store=self.store)}
        out.update({r["video_id"]: r["id"] for r in self._q(
            "SELECT t.video_id, t.id FROM library_items li JOIN tracks t ON t.id = li.track_id "
            "WHERE li.profile = :p AND t.video_id IS NOT NULL")})
        return out

    def learn(self, items) -> int:
        """Songs YouTube now lists under an id the PC doesn't know, that are on the PC under another id (same title,
        artist and length): remember the new id (video_aliases). Items need .type, .id, .title, .artists, .duration_s.
        Returns how many it learnt."""
        songs = [i for i in items if getattr(i, "type", None) in ("song", "video") and getattr(i, "id", None)]
        if not songs:
            return 0
        known = self.store_video_ids()
        new = [i for i in songs if i.id not in known]
        if not new:
            return 0
        index = _song_index(self.store)
        found = []
        for i in new:
            tid = index.match(i.title, list(i.artists or []), getattr(i, "duration_s", None))
            if tid is not None:
                found.append((self.store, i.id, tid, time.time()))
        if found:
            with connect() as conn:
                conn.executemany("INSERT OR IGNORE INTO video_aliases (store, video_id, track_id, created_at) "
                                 "VALUES (?, ?, ?, ?)", found)
            log.info("%d songs on the PC are listed by YouTube under new ids; matched by title, artist and length",
                     len(found))
        return len(found)

    def alias(self, video_id: str, track_id: int) -> None:
        """`video_id` is another YouTube id of this song on the PC (a download turned out to be a song it has)."""
        with connect() as conn:
            if conn.execute("SELECT 1 FROM tracks WHERE id = ? AND video_id = ?", (track_id, video_id)).fetchone():
                return
            conn.execute("INSERT OR IGNORE INTO video_aliases (store, video_id, track_id, created_at) VALUES (?, ?, ?, ?)",
                         (self.store, video_id, track_id, time.time()))

    def random_tracks(self, size: int) -> list[sqlite3.Row]:
        rows = self._q(self._TRACK_SELECT)
        return random.sample(rows, min(size, len(rows)))

    def starred(self) -> tuple[list, list, list]:
        return (self._q(self._ARTIST_SELECT + " AND sr.starred_at IS NOT NULL GROUP BY ar.id"),
                self._q(self._ALBUM_SELECT + " AND sa.starred_at IS NOT NULL GROUP BY al.id"),
                self._q(self._TRACK_SELECT + " AND li.starred_at IS NOT NULL"))

    def set_starred(self, table: str, item_id: int, starred: bool) -> None:
        assert table in ("tracks", "albums", "artists")
        with connect() as conn:
            if table == "tracks":
                conn.execute("UPDATE library_items SET starred_at = ? WHERE profile = ? AND track_id = ?",
                             (time.time() if starred else None, self.profile, item_id))
                return
        kind = "album" if table == "albums" else "artist"
        if starred and (self.album(item_id) if kind == "album" else self.artist(item_id)) is None:
            return  # not in this library
        with connect() as conn:
            if starred:
                conn.execute("INSERT OR IGNORE INTO stars (profile, kind, item_id, starred_at) "
                             "VALUES (?, ?, ?, ?)", (self.profile, kind, item_id, time.time()))
            else:
                conn.execute("DELETE FROM stars WHERE profile = ? AND kind = ? AND item_id = ?",
                             (self.profile, kind, item_id))

    def remove_track(self, track_id: int) -> bool:
        """Take a song out of this library. Its file is deleted (and empty album/artist
        folders with it) only when no other library has the song, and never by a child.
        Returns whether the song was in this library."""
        from .watch import MUSIC_LOCK
        with MUSIC_LOCK:
            return self._remove_track(track_id)

    def _remove_track(self, track_id: int) -> bool:
        t = self.track(track_id)
        if t is None:
            return False
        with connect() as conn:
            shared = conn.execute("SELECT COUNT(*) FROM library_items WHERE track_id = ? AND profile != ?",
                                  (track_id, self.profile)).fetchone()[0]
        if shared or self.role == "child":
            with connect() as conn:
                conn.execute("DELETE FROM library_items WHERE profile = ? AND track_id = ?",
                             (self.profile, track_id))
            return True
        path = self.path_of(t)
        from .watch import mine
        mine(path)
        with connect() as conn:  # one music folder for the whole PC: another household may use the same file
            elsewhere = conn.execute("SELECT COUNT(*) FROM tracks WHERE relpath = ? AND id != ?",
                                     (t["relpath"], track_id)).fetchone()[0]
        if elsewhere:
            with connect() as conn:
                conn.execute("DELETE FROM library_items WHERE profile = ? AND track_id = ?", (self.profile, track_id))
                conn.execute("DELETE FROM tracks WHERE id = ? AND profile = ?", (track_id, self.store))
                self._prune(conn)
            return True
        try:
            path.unlink(missing_ok=True)
        except OSError as e:
            raise OSError(f"Couldn't delete {path.name}: {e}") from e
        with connect() as conn:
            conn.execute("DELETE FROM tracks WHERE id = ? AND profile = ?", (track_id, self.store))
            self._prune(conn)
        folder = path.parent
        root = self.root.resolve()
        while folder.resolve() != root and root in folder.resolve().parents:
            try:
                folder.rmdir()  # only if empty (a cover.jpg or other files keep it)
            except OSError:
                break
            folder = folder.parent
        return True

    def record_play(self, track_id: int, when: float | None = None) -> None:
        with connect() as conn:
            conn.execute("UPDATE library_items SET play_count = play_count + 1, last_played = ? "
                         "WHERE profile = ? AND track_id = ?", (when or time.time(), self.profile, track_id))

    def stats(self) -> dict:
        with connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS tracks, COALESCE(SUM(t.size), 0) AS bytes, "
                "COUNT(DISTINCT t.album_id) AS albums, COUNT(DISTINCT t.artist_id) AS artists "
                "FROM library_items li JOIN tracks t ON t.id = li.track_id WHERE li.profile = ?",
                (self.profile,)).fetchone()
        return dict(row)


def library_profiles_of_artists() -> list[tuple[str, str]]:
    """(album artist name, store owner) for every artist in any library, most songs first."""
    with connect() as conn:
        return [(r["name"], r["profile"]) for r in conn.execute(
            "SELECT ar.name, ar.profile, COUNT(t.id) n FROM artists ar JOIN tracks t ON t.artist_id = ar.id "
            "GROUP BY ar.id ORDER BY n DESC")]
