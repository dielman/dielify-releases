"""Code review + hardening, 29 Nov 2026."""

import json
import time

import pytest

from dielify import auth, settings
from dielify.downloads import DownloadQueue, skipped
from dielify.library import connect, library_for
from dielify.yt_adapter import YTItem
from test_api import FakeYT, login, make_client, setup  # noqa: F401
from test_household import household  # noqa: F401


# --- Cancel all (Josh: 700+ songs and no way to clear them) ------------------------------------

def test_cancel_all_clears_the_queue_and_sync_leaves_those_songs_alone(tmp_path):
    settings.set_value("library_root", str(tmp_path / "Music"))
    q = DownloadQueue(adapter_factory=lambda p: pytest.fail("nothing should download"))
    q.enqueue("josh", [YTItem("song", f"s{i}", f"Song {i}") for i in range(5)], "playlist", "Bicycle", "playlist sync")
    q.enqueue("josh", [YTItem("song", "mine", "Asked for")], "song")
    assert q.cancel_all("josh") == 6
    assert q.list("josh", active_only=True) == []
    assert skipped("josh") >= {"s0", "s4", "mine"}

    from dielify.playlists import Playlists
    sync = Playlists(lambda *a: None, q)
    sync._download("josh", "Bicycle", [YTItem("song", f"s{i}", f"Song {i}") for i in range(5)] + [YTItem("song", "new", "New")])
    assert [j["video_id"] for j in q.list("josh", active_only=True)] == ["new"]  # only the new song

    q.enqueue("josh", [YTItem("song", "s2", "Song 2")], "song")  # asked for again: downloads
    assert "s2" in [j["video_id"] for j in q.list("josh", active_only=True)] and "s2" not in skipped("josh")


def test_cancel_all_over_the_api(setup):
    with make_client() as c:
        h = login(c)
        c.post("/api/downloads", json={"type": "song", "id": "abc123", "title": "x"}, headers=h)
        r = c.post("/api/downloads/cancel-all", headers=h)
        assert r.status_code == 200 and r.json()["removed"] >= 0
        too_long = c.post("/api/downloads", json={"type": "song", "id": "abc123", "title": "x" * 5000}, headers=h)
        assert too_long.status_code == 422  # request text has limits now


# --- a scan never wipes the library because the drive isn't there ------------------------------

def test_scan_with_the_music_folder_missing_removes_nothing(household, tmp_path):
    josh, _ = household
    before = josh.stats()["tracks"]
    assert before >= 1
    with connect() as conn:
        conn.execute("UPDATE library_items SET play_count = 7")
    settings.set_value("library_root", str(tmp_path / "unplugged"))  # E: asleep / wrong folder
    res = library_for("josh").scan()
    assert res.removed == 0 and res.kept_missing == before and "isn't there" in res.missing_reason
    settings.set_value("library_root", str(tmp_path / "Music"))
    assert library_for("josh").stats()["tracks"] == before
    with connect() as conn:
        assert conn.execute("SELECT MAX(play_count) FROM library_items").fetchone()[0] == 7


def test_scan_removes_missing_files_only_when_few_or_confirmed(household, tmp_path):
    josh, _ = household
    with connect() as conn:  # one song whose file is gone, the real one still there
        conn.execute("INSERT INTO tracks (profile, relpath, album_id, artist_id, title, artist, suffix, size, mtime, created_at) "
                     "SELECT 'josh', 'gone/one.opus', album_id, artist_id, 't', artist, 'opus', 1, 0, 0 FROM tracks LIMIT 1")
    res = library_for("josh").scan()
    assert res.removed == 1 and res.kept_missing == 0  # the folder is there and one is missing: removed

    lib = library_for("josh")
    assert lib.MISSING_MIN == 20  # many missing at once: kept unless asked
    with connect() as conn:
        for i in range(30):
            conn.execute("INSERT INTO tracks (profile, relpath, album_id, artist_id, title, artist, suffix, size, mtime, "
                         "created_at) SELECT 'josh', ?, album_id, artist_id, 't', artist, 'opus', 1, 0, 0 FROM tracks LIMIT 1",
                         (f"gone/{i}.opus",))
    res = lib.scan()
    assert res.removed == 0 and res.kept_missing == 30
    assert lib.scan(remove_missing=True).removed == 30


# --- a valid key always works ----------------------------------------------------------------

def test_wrong_keys_never_lock_anyone_out_but_wrong_passwords_do(setup):
    """A phone whose key was removed retries it in the background; that used to lock its own address out
    of signing in again (found by the emulator tests, 29 Nov). Keys can't be guessed; passwords can."""
    from dielify import custom_api
    with make_client() as c:
        for _ in range(15):
            r = c.get("/api/library/albums", headers={"Authorization": "Bearer dielify_dead"})
        assert r.status_code == 401
        h = login(c)  # the right password still works
        assert c.get("/api/library/albums", headers=h).status_code == 200
        for _ in range(10):
            c.post("/api/auth/login", json={"username": "josh", "password": "wrong", "device_name": "x"})
        r = c.post("/api/auth/login", json={"username": "josh", "password": "sesame", "device_name": "x"})
        assert r.status_code == 429  # guessing passwords is still stopped
        assert c.get("/api/library/albums", headers=h).status_code == 200  # signed-in devices carry on
        desk = {"Authorization": f"Bearer {auth.enable_desktop_token()}"}
        assert c.get("/api/desktop/maintenance", headers=desk).status_code == 200  # and the PC app
    custom_api.lockout.succeeded("127.0.0.1")


# --- settings --------------------------------------------------------------------------------

def test_damaged_settings_fall_back_to_the_last_good_copy(isolated_home):
    settings.set_value("library_root", str(isolated_home / "Music"))
    settings.set_value("request_delay_s", "2.0")  # the save keeps the previous file as .bak
    path = settings.settings_path()
    time.sleep(0.01)
    path.write_text("{ broken", encoding="utf-8")
    s = settings.load()
    assert s.library_root == str((isolated_home / "Music").resolve())
    assert json.loads(path.read_text(encoding="utf-8"))  # put back
    assert list(isolated_home.glob("settings.damaged-*.json"))


def test_settings_changes_from_many_threads_all_stick(isolated_home):
    import threading
    keys = ["keep_awake", "offline", "deps_auto"]
    ts = [threading.Thread(target=settings.set_value, args=(k, "true")) for k in keys]
    [t.start() for t in ts]
    [t.join() for t in ts]
    s = settings.load()
    assert s.keep_awake and s.offline and s.deps_auto


def test_backup_restore_writes_only_plain_login_file_names(isolated_home, tmp_path):
    import zipfile
    from dielify import backup
    from dielify.library import db_path
    with connect():
        pass
    z = tmp_path / "dielify-backup-x.zip"
    outside = tmp_path / "evil.dpapi"
    with zipfile.ZipFile(z, "w") as f:
        f.write(db_path(), "dielify.db")
        f.writestr(f"credentials/{outside}", b"bad")
        f.writestr("credentials/josh.dpapi", b"ok")
    backup.restore(z)
    assert not outside.exists() and (isolated_home / "credentials" / "josh.dpapi").read_bytes() == b"ok"
