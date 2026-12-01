"""No household subfolders (Josh, 30 Nov 2026: "libraries are database managed, we don't want multiple copies of files
because of user sub folders"). Music, podcasts and audiobooks sit straight in their folders; 1.0.6's
<folder>/<household>/... files move up at start with their play counts, places and ids kept."""

import os
from pathlib import Path

from dielify import books, folders, library, notices, podcasts
from dielify import settings as settings_mod
from dielify.library import Library, connect, library_for
from dielify.tagging import tag_file
from dielify.yt_adapter import TrackInfo
from conftest import make_audio, needs_ffmpeg
from test_api import login, make_client, setup  # noqa: F401
from test_books import no_matching, tone


def song(dest_dir: Path, artist: str, album: str, title: str, vid: str) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = make_audio(dest_dir, "aac", 1)
    f = dest_dir / f"01 {title}.m4a"
    os.replace(tmp, f)
    tag_file(f, TrackInfo(video_id=vid, title=title, artists=[artist], album=album, track_number=1), None)
    return f


@needs_ffmpeg
def test_music_moves_up_and_keeps_its_plays(tmp_path):
    music = Path(settings_mod.load().library_root)
    library.set_person("josh", "parent", "josh")
    old_root = music / "josh"   # 1.0.6: <music folder>/<household>/Artist/Album/...
    song(old_root / "Queen" / "Hot Space", "Queen", "Hot Space", "Under Pressure", "BaxnrepwXck")
    song(old_root / "Josh" / "Songs", "Josh", "Songs", "My Song", "vidjosh0001")  # an artist named like the household
    old = Library("josh", old_root, store="josh")
    assert old.scan().added == 2
    tid = old.track_by_video("BaxnrepwXck")["id"]
    old.record_play(tid)
    folders.flatten_all()
    assert (music / "Queen" / "Hot Space" / "01 Under Pressure.m4a").is_file()
    assert (music / "Josh" / "Songs" / "01 My Song.m4a").is_file()
    assert not (music / "josh" / "Queen").exists() and not any(p.name.startswith(".dielify-moving-") for p in music.iterdir())
    lib = library_for("josh")
    assert lib.root == music
    r = lib.scan()
    assert (r.added, r.removed) == (0, 0)                       # same songs, same ids
    t = lib.track(tid)
    assert lib.path_of(t).is_file() and t["play_count"] == 1
    folders.flatten_all()                                       # twice is fine
    assert lib.scan().added == 0
    # once only (review 1 Dec 2026): from now on a folder named like a person is a real artist and stays put
    assert (music / "Josh" / "Songs" / "01 My Song.m4a").is_file()
    assert lib.scan().removed == 0


def test_a_clash_is_never_overwritten_and_a_stopped_move_carries_on(tmp_path):
    root = tmp_path / "Pods"
    (root / "josh" / "Show A").mkdir(parents=True)
    (root / "josh" / "Show A" / "ep1.opus").write_bytes(b"mine")
    (root / "josh" / "Show B").mkdir()
    (root / "josh" / "Show B" / "ep2.opus").write_bytes(b"two")
    (root / "Show A").mkdir()
    (root / "Show A" / "ep1.opus").write_bytes(b"already here")   # the same name already in the folder
    moved, left = folders.flatten(root, ["josh"])
    assert (moved, left) == (1, 1)
    assert (root / "Show A" / "ep1.opus").read_bytes() == b"already here"     # not overwritten
    assert (root / ".dielify-moving-josh" / "Show A" / "ep1.opus").read_bytes() == b"mine"  # kept, hidden
    assert (root / "Show B" / "ep2.opus").read_bytes() == b"two"
    # a move that stopped half way (e.g. Dielify closed) carries on at the next start
    (root / ".dielify-moving-josh" / "Show C").mkdir()
    (root / ".dielify-moving-josh" / "Show C" / "ep3.opus").write_bytes(b"three")
    assert folders.flatten(root, ["josh"]) == (1, 1)
    assert (root / "Show C" / "ep3.opus").is_file()


def test_the_clash_notice_reaches_the_parents(tmp_path):
    library.set_person("josh", "parent", "josh")
    pods = tmp_path / "Dielify Podcasts"
    (pods / "josh" / "Show").mkdir(parents=True)
    (pods / "josh" / "Show" / "ep.opus").write_bytes(b"a")
    (pods / "Show").mkdir()
    (pods / "Show" / "ep.opus").write_bytes(b"b")
    settings_mod.set_value("podcasts_root", str(pods))
    folders.flatten_all()
    assert any(n["title"] == "Some podcasts files weren't moved" for n in notices.for_person("josh"))
    (pods / ".dielify-moving-josh" / "Show" / "ep.opus").unlink()   # Josh sorted it out
    folders.flatten_all()
    assert not any(n["title"].startswith("Some podcasts") for n in notices.for_person("josh"))


def test_podcasts_move_up_and_still_play(monkeypatch):
    from test_podcasts import client
    with client(monkeypatch) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        root = podcasts.folder("josh")
        old = root / "josh" / "Talk Talk" / "Episode 2 [ep000000002].m4a"   # 1.0.6's place
        old.parent.mkdir(parents=True)
        old.write_bytes(b"episode")
        with connect() as conn:
            conn.execute("UPDATE podcast_episodes SET store = 'josh', relpath = 'Talk Talk/Episode 2 [ep000000002].m4a' "
                         "WHERE id = 'ep000000002'")
        settings_mod.set_value("folders_flat_v", "0")   # as if updating from 1.0.6
        folders.flatten_all()
        assert podcasts.file_of("ep000000002", "josh") == root / "Talk Talk" / "Episode 2 [ep000000002].m4a"
        assert c.get("/api/podcasts/episodes/ep000000002/stream", headers=h).content == b"episode"


def test_books_straight_in_the_audiobooks_folder_are_found(monkeypatch):
    """Josh, 30 Nov: "I have books in the book folder, but scanning does nothing": Libation's layout (Title [ASIN]/
    Title.m4b, a loose .m4b, its own settings file) right in the audiobooks folder."""
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        root = books.folder("josh")
        tone(root / "A Storm of Swords [B00FEZDFMG]" / "A Storm of Swords_ Book 3 of A Song of Ice and Fire [B00FEZDFMG].m4b", 4,
             {"album": "A Storm of Swords", "artist": "George R. R. Martin", "composer": "Roy Dotrice"},
             [(0, "Prologue"), (2, "Chapter 1")])
        tone(root / "07 - Absolute Zero.m4b", 3, {"album": "Absolute Zero", "artist": "Craig Alanson"})
        (root / "AccountsSettings.json").write_text("{}", encoding="utf-8")
        assert c.post("/api/books/scan", headers=h).json()["added"] == 2
        got = {b["title"]: b for b in c.get("/api/books", headers=h).json()["books"]}
        assert set(got) == {"A Storm of Swords", "Absolute Zero"}
        page = c.get(f"/api/books/{got['A Storm of Swords']['id']}", headers=h).json()
        assert page["book"]["authors"] == ["George R. R. Martin"] and page["book"]["narrators"] == ["Roy Dotrice"]
        assert len(page["chapters"]) == 2 and page["asin"] == "B00FEZDFMG"
        assert c.get(page["files"][0]["stream_url"], headers=h).status_code == 200
        again = c.post("/api/books/scan", headers=h).json()
        assert (again["added"], again["removed"]) == (0, 0)
        # an import goes into the same folder (Author/Title/), no subfolder
        iid = c.post("/api/books/imports", headers=h).json()["id"]
        f = tone(root.parent / "upload" / "New One.m4b", 2, {"album": "New One", "artist": "Somebody"})
        c.put(f"/api/books/imports/{iid}/files", params={"path": f.name}, headers=h, content=f.read_bytes())
        c.post(f"/api/books/imports/{iid}/finish", headers=h)
        assert (root / "Somebody").is_dir() and not (root / "josh").exists()


def test_books_from_1_0_6_keep_their_ids(monkeypatch):
    """Books in 1.0.6's <audiobooks folder>/josh/... move up; their ids (and so places, bookmarks) stay the same."""
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        root = books.folder("josh")
        tone(root / "Andy Weir" / "Project Hail Mary.m4b", 3, {"album": "Project Hail Mary", "artist": "Andy Weir"})
        c.post("/api/books/scan", headers=h)
        bid = c.get("/api/books", headers=h).json()["books"][0]["id"]
        c.put(f"/api/books/{bid}/progress", headers=h, json={"position_s": 2})
        # put it where 1.0.6 kept it, then start again
        (root / "josh").mkdir()
        os.replace(root / "Andy Weir", root / "josh" / "Andy Weir")
        settings_mod.set_value("folders_flat_v", "0")   # as if updating from 1.0.6
        folders.flatten_all()
        assert (root / "Andy Weir" / "Project Hail Mary.m4b").is_file()
        assert c.post("/api/books/scan", headers=h).json()["removed"] == 0
        b = c.get("/api/books", headers=h).json()["books"][0]
        assert b["id"] == bid and b["position_s"] == 2
