"""YouTube re-issues albums with new song ids (Josh, 1 Dec 2026: GTA VI's deluxe album showed none of its songs as
downloaded and played them slowly from YouTube; 51 of its 61 ids had changed). A song on the PC is still "yours"
under its new id when the title, artist and length match."""

import pytest

from conftest import FakeAdapter, needs_ffmpeg
from dielify import settings
from dielify.downloader import download_track
from dielify.downloads import DownloadQueue
from dielify.library import connect, library_for, song_title_key
from dielify.yt_adapter import TrackInfo, YTItem


def info(video_id, title, artist="Queen", album="Hot Space"):
    return TrackInfo(video_id=video_id, title=title, artists=[artist], album=album, year="1982", track_number=1,
                     duration_s=3)


@pytest.fixture
def josh(tmp_path):
    settings.set_value("library_root", str(tmp_path / "Music"))
    download_track(FakeAdapter(info("old0000001", "Under Pressure (from Hot Space)")), "old0000001", settings.load(),
                   profile="josh")
    lib = library_for("josh")
    with connect() as conn:
        assert conn.execute("SELECT duration_s FROM tracks").fetchone()[0] == 3
    return lib


def test_title_keys():
    assert song_title_key("Starting From Zero (feat. Michael McDonald)") == "starting from zero"
    assert song_title_key("Starting From Zero [From GTAVI: Original Soundtrack]") == "starting from zero"
    assert song_title_key("RHYNO (from GTAVI: The Album)") == "rhyno"
    assert song_title_key("Tèt Kale Bobis") == "tet kale bobis"
    assert song_title_key("Cooties (Remix)") != song_title_key("Cooties")   # a remix is another song
    assert song_title_key("Under Pressure - Remastered 2011") == "under pressure"


@needs_ffmpeg
def test_new_id_of_a_song_on_the_pc_counts_as_yours(josh):
    song = josh.track_by_video("old0000001")
    new = YTItem("song", "new0000001", "Under Pressure", ["Queen", "David Bowie"], duration_s=4)
    assert josh.learn([new]) == 1
    assert josh.video_ids()["new0000001"] == song["id"]
    assert josh.store_video_ids()["new0000001"] == song["id"]
    assert josh.track_by_video("new0000001")["id"] == song["id"]
    assert josh.learn([new]) == 0          # already known


@needs_ffmpeg
def test_not_the_same_song(josh):
    others = [
        YTItem("song", "live000001", "Under Pressure", ["Queen"], duration_s=300),        # a live cut
        YTItem("song", "cover00001", "Under Pressure", ["My Chemical Romance"], duration_s=3),
        YTItem("song", "remix00001", "Under Pressure (Remix)", ["Queen"], duration_s=3),
        YTItem("album", "MPREb_x", "Under Pressure", ["Queen"]),
    ]
    assert josh.learn(others) == 0
    assert not set(josh.video_ids()) & {"live000001", "cover00001", "remix00001"}


@needs_ffmpeg
def test_asking_for_the_new_id_downloads_nothing(josh):
    q = DownloadQueue(adapter_factory=lambda p: pytest.fail("nothing should download"))
    [job] = q.enqueue("josh", [YTItem("song", "new0000001", "Under Pressure", ["Queen"], duration_s=3)], "song")
    assert job["status"] == "done"


@needs_ffmpeg
def test_a_download_that_turns_out_to_be_a_song_on_the_pc_is_remembered(josh):
    song = josh.track_by_video("old0000001")
    josh.alias("other00001", song["id"])
    josh.alias("old0000001", song["id"])   # its own id: nothing to remember
    assert josh.track_by_video("other00001")["id"] == song["id"]
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM video_aliases").fetchone()[0] == 1
    assert josh.remove_track(song["id"])
    assert "other00001" not in josh.store_video_ids()   # gone with the song


def test_album_songs_carry_the_album_cover():
    """YouTube's album listings give songs no picture; without the album's, songs played from a YouTube album page
    had no cover on the phone, the lock screen or in the car (Josh, 1 Dec)."""
    from dielify.yt_adapter import YTMusicAdapter

    class YT:
        def get_album(self, browse_id):
            return {"title": "Alb", "year": "2026", "artists": [{"name": "A"}],
                    "thumbnails": [{"url": "https://lh3.googleusercontent.com/cover=w544", "width": 544}],
                    "tracks": [{"videoId": "abcdefghijk", "title": "Song", "artists": [{"name": "A"}],
                                "thumbnails": None, "duration_seconds": 180, "isAvailable": True}]}

    a = YTMusicAdapter.__new__(YTMusicAdapter)
    a._yt = YT()
    a._pace = lambda: None
    info, [song] = a.album("MPREb_x")
    assert info.thumbnail and song.thumbnail == info.thumbnail
