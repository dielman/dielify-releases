"""Music videos (videos_api.py): streamed through the PC, never saved (Josh, 1 Dec 2026). No network: YouTube and
its video servers are pretend."""

import io

import pytest

from dielify import auth, custom_api, settings, videos_api, ytstream
from dielify.yt_adapter import StreamInfo, VideoStreams, YTItem
from test_api import FakeYT, login, make_client, setup  # noqa: F401

PIC = bytes(range(256)) * 40
SND = b"sound" * 300


def streams(video_id):
    return VideoStreams(video_id=video_id,
                        picture=StreamInfo(video_id, "https://v.example/pic", {}, "video/mp4", len(PIC), "Loser"),
                        sound=StreamInfo(video_id, "https://v.example/snd", {}, "audio/mp4", len(SND), "Loser"),
                        title="Loser", artist="Tame Impala", duration_s=224, width=1920, height=1080)


class Up:
    """A pretend video server answer (Range honoured)."""

    def __init__(self, data, rng):
        start = int(rng.split("=")[1].split("-")[0]) if rng else 0
        self.status_code = 206 if rng else 200
        self.body = data[start:]
        self.headers = {"content-length": str(len(self.body)), "accept-ranges": "bytes"}
        if rng:
            self.headers["content-range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"

    def iter_content(self, n):
        b = io.BytesIO(self.body)
        while c := b.read(n):
            yield c

    def close(self):
        pass


@pytest.fixture(autouse=True)
def fake_videos(monkeypatch):
    videos_api._cache.clear()
    videos_api._found.clear()
    calls = {"streams": 0, "for": 0}

    def video_streams(self, video_id):
        calls["streams"] += 1
        return streams(video_id)

    def video_for(self, video_id, title, artist, duration_s=None):
        calls["for"] += 1
        return YTItem("video", "ESIAjR25d70", "Loser", ["Tame Impala"], duration_s=224) if title == "Loser" else None
    monkeypatch.setattr(FakeYT, "video_streams", video_streams, raising=False)
    monkeypatch.setattr(FakeYT, "video_for", video_for, raising=False)
    monkeypatch.setattr(ytstream, "open_upstream",
                        lambda info, rng: Up(PIC if info.url.endswith("pic") else SND, rng))
    return calls


def test_a_video_plays_through_the_pc_and_nothing_is_kept(fake_videos):
    with make_client() as c:
        h = login(c)
        found = c.get("/api/videos/for/s1abcdefghi?title=Loser&artist=Tame%20Impala&duration_s=224", headers=h).json()
        assert found["video"]["id"] == "ESIAjR25d70" and found["video"]["type"] == "video"
        c.get("/api/videos/for/s1abcdefghi?title=Loser&artist=Tame%20Impala", headers=h)
        assert fake_videos["for"] == 1                                   # remembered for a day
        assert c.get("/api/videos/for/s2abcdefghi?title=Nope&artist=X", headers=h).json() == {"video": None}

        v = c.get("/api/videos/ESIAjR25d70", headers=h).json()
        assert (v["title"], v["width"], v["height"]) == ("Loser", 1920, 1080)
        pic = c.get(v["picture_url"], headers=h)
        assert pic.status_code == 200 and pic.content == PIC and pic.headers["content-type"] == "video/mp4"
        part = c.get(v["sound_url"], headers={**h, "Range": "bytes=100-"})
        assert part.status_code == 206 and part.content == SND[100:]
        assert fake_videos["streams"] == 1                               # one lookup, reused
        # a video is never downloaded, nor counted as a play
        assert c.get("/api/downloads", headers=h).json()["downloads"] == []
        assert c.get("/api/videos/nope/picture", headers=h).status_code == 400


def test_the_pc_window_gets_picture_and_sound_joined(fake_videos, monkeypatch):
    seen = {}

    class Proc:
        def __init__(self, args, **kw):
            seen["args"] = args
            self.stdout = io.BytesIO(b"joined-mp4")

        def kill(self):
            seen["killed"] = True

        def wait(self, timeout=None):
            return 0
    monkeypatch.setattr(videos_api.subprocess, "Popen", Proc)
    monkeypatch.setattr(videos_api, "_ffmpeg", lambda: "ffmpeg")
    with make_client() as c:
        h = login(c)
        r = c.get("/api/videos/ESIAjR25d70/watch?t=30", headers=h)
        assert r.status_code == 200 and r.content == b"joined-mp4"
        a = seen["args"]
        assert a.count("-ss") == 2 and "30.00" in a and "copy" in a     # copied, never re-encoded
        assert seen["killed"]
        assert videos_api._joins.acquire(blocking=False)                # its place is free again
        videos_api._joins.release()


def test_kids_videos_follow_their_rules(fake_videos, monkeypatch):
    settings.set_value("active_profile", "josh")
    with make_client() as c:
        desk = {"Authorization": f"Bearer {auth.enable_desktop_token()}"}
        r = c.post("/api/desktop/people", headers=desk, json={"name": "emma"})
        kid = login(c, "emma", r.json()["password"], device="emma's phone")
        ctl = c.get("/api/desktop/people/emma/controls", headers=desk).json()
        ctl["blocked_artists"] = ["Tame Impala"]
        c.put("/api/desktop/people/emma/controls", headers=desk, json=ctl)
        assert c.get("/api/videos/ESIAjR25d70", headers=kid).status_code == 403
        assert c.get("/api/videos/ESIAjR25d70/picture", headers=kid).status_code == 403
        ctl.update(blocked_artists=[], quiet_hours=True, quiet_from="00:00", quiet_to="23:59")
        c.put("/api/desktop/people/emma/controls", headers=desk, json=ctl)
        assert c.get("/api/videos/ESIAjR25d70", headers=kid).status_code == 403
