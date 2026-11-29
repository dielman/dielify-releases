"""Feature parity before 1.0 (Josh, 29 Nov 2026): docs/PARITY-1.0.md."""

import importlib

from dielify import ratings, smart
from dielify.library import connect
from test_api import login, make_client, setup  # noqa: F401
from dielify import kids
from dielify.yt_adapter import YTItem
from test_kids_accounts import add_kid, controls, josh_is_the_pc_profile  # noqa: F401


def test_everyone_gets_liked_songs_from_their_thumbs_up(setup, monkeypatch):
    real = importlib.reload(smart).ensure_liked  # the conftest switched it off for other tests
    monkeypatch.setattr(smart, "ensure_liked", real)
    with make_client() as c:
        h = login(c)
        with connect() as conn:
            t = conn.execute("SELECT id, video_id, artist FROM tracks WHERE video_id IS NOT NULL LIMIT 1").fetchone()
        if t:
            ratings.set_rating("josh", "song", t["video_id"], "x", ratings.UP)
        lists = c.get("/api/playlists", headers=h).json()["playlists"]
        assert lists[0]["name"] == "Liked songs" and lists[0]["kind"] == "smart"
        c.delete(f"/api/playlists/{lists[0]['id']}", headers=h)  # deleted stays deleted
        assert all(p["name"] != "Liked songs" for p in c.get("/api/playlists", headers=h).json()["playlists"])


def test_library_songs_say_their_album_and_artist(setup):
    with make_client() as c:
        h = login(c)
        albums = c.get("/api/library/albums", headers=h).json()["albums"]
        if albums:
            t = c.get(f"/api/library/albums/{albums[0]['id']}", headers=h).json()["tracks"][0]
            assert t["album_id"] == albums[0]["id"] and t["artist_id"]


def test_parents_allow_kids_downloads_from_their_phone():
    kids.remember([YTItem("song", "s1", "s1", explicit=False)])
    with make_client() as c:
        h = login(c)  # Josh's phone (not the PC app)
        kid = add_kid(c)
        controls(c, downloads="approve")
        job = c.post("/api/downloads", headers=kid, json={"type": "song", "id": "s1"}).json()["downloads"][0]
        assert c.get("/api/approvals", headers=kid).status_code == 403  # a child can't
        waiting = c.get("/api/approvals", headers=h).json()["approvals"]
        assert [(a["person"], a["video_id"]) for a in waiting] == [("emma", "s1")]
        r = c.post("/api/approvals", headers=h, json={"ids": [job["id"], 999999], "allow": False}).json()
        assert r["approvals"] == []  # refused (and an id that isn't hers is ignored)
        assert c.get(f"/api/downloads/{job['id']}", headers=kid).json()["status"] == "cancelled"
