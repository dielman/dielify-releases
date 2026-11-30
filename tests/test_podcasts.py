"""Podcasts step 1 (1.1, Josh 30 Nov 2026): YouTube Music shows and episodes on the PC, kept apart from music."""

import time
from pathlib import Path

from dielify import custom_api, podcasts
from dielify.library import connect, library_for
from dielify.yt_adapter import YTItem, duration_words, podcast_id
from test_api import FakeDownloader, FakeYT, login, make_client, setup  # noqa: F401
from test_kids_accounts import add_kid, josh_is_the_pc_profile  # noqa: F401

SHOW = {"id": "PLshow1", "title": "Talk Talk", "author": "Two People", "description": "A chat.", "thumbnail": None,
        "saved": False, "episodes": [
            {"video_id": "ep000000002", "title": "Episode 2", "description": "New", "duration_s": 1500, "date": "Nov 28, 2026",
             "thumbnail": None},
            {"video_id": "ep000000001", "title": "Episode 1", "description": "Old", "duration_s": 1320, "date": None,
             "thumbnail": None}]}


class PodYT(FakeYT):
    saved: dict = {}  # show id -> subscribed on "YouTube Music"
    calls: list = []

    def search_podcasts(self, q, limit=20):
        return [YTItem("podcast", "PLshow1", "Talk Talk", subtitle="Comedy")]

    def podcast(self, pid, limit=100):
        return {**SHOW, "saved": PodYT.saved.get(pid, False)}

    def my_podcasts(self):
        return [YTItem("podcast", k, "Talk Talk" if k == "PLshow1" else k, subtitle="Two People")
                for k, v in PodYT.saved.items() if v]

    def set_podcast_saved(self, pid, saved):
        PodYT.calls.append((pid, saved))
        PodYT.saved[pid] = saved


def client(monkeypatch, fake=None):
    PodYT.saved, PodYT.calls = {}, []
    monkeypatch.setattr(custom_api, "YTMusicAdapter", PodYT)
    custom_api.youtube.reset()
    return make_client(fake)


def test_helpers():
    assert podcast_id("MPSPPLabc") == "PLabc" and podcast_id("VLPLx") == "PLx"
    assert duration_words("1 hr 5 min") == 3900 and duration_words("22 min") == 1320 and duration_words("1:02:03") == 3723
    assert duration_words("live") is None


def test_search_show_and_follow_both_ways(monkeypatch):
    with client(monkeypatch) as c:
        h = login(c)
        assert [s["title"] for s in c.get("/api/podcasts/search?q=talk", headers=h).json()["shows"]] == ["Talk Talk"]
        page = c.get("/api/podcasts/PLshow1", headers=h).json()
        assert [e["id"] for e in page["episodes"]] == ["ep000000002", "ep000000001"]  # newest first
        assert page["show"]["subscribed"] is False and page["episodes"][0]["duration_s"] == 1500
        r = c.put("/api/podcasts/PLshow1/subscription", headers=h, json={"subscribed": True})
        assert r.json()["subscribed"] and PodYT.calls == [("PLshow1", True)]  # on YouTube Music too
        assert [s["id"] for s in c.get("/api/podcasts", headers=h).json()["shows"]] == ["PLshow1"]
        # unfollowed on YouTube Music: the next sync takes it away here too (not within the first hour:
        # YouTube Music can take a moment to list a show you just followed)
        PodYT.saved["PLshow1"] = False
        podcasts.sync("josh", custom_api.youtube.call, force=True)
        assert [s["id"] for s in c.get("/api/podcasts", headers=h).json()["shows"]] == ["PLshow1"]
        with connect() as conn:
            conn.execute("UPDATE podcast_subs SET subscribed_at = subscribed_at - 7200")
        podcasts.sync("josh", custom_api.youtube.call, force=True)
        assert c.get("/api/podcasts", headers=h).json()["shows"] == []
        # followed on YouTube Music: it shows up here
        PodYT.saved["PLother"] = True
        podcasts.sync("josh", custom_api.youtube.call, force=True)
        assert [s["id"] for s in c.get("/api/podcasts", headers=h).json()["shows"]] == ["PLother"]


def test_a_kids_follows_stay_in_dielify(monkeypatch):
    with client(monkeypatch) as c:
        kid = add_kid(c)
        c.get("/api/podcasts/PLshow1", headers=kid)
        assert c.put("/api/podcasts/PLshow1/subscription", headers=kid, json={"subscribed": True}).status_code == 200
        assert PodYT.calls == []  # never on the parent's YouTube Music
        assert [s["id"] for s in c.get("/api/podcasts", headers=kid).json()["shows"]] == ["PLshow1"]


def test_episodes_download_apart_from_music_and_play_from_the_pc(monkeypatch):
    with client(monkeypatch, FakeDownloader()) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        r = c.post("/api/podcasts/episodes/ep000000002/download", headers=h, json={"show_id": "PLshow1"})
        assert r.status_code == 202
        for _ in range(100):
            if podcasts.file_of("ep000000002", "josh"):
                break
            time.sleep(0.05)
        path = podcasts.file_of("ep000000002", "josh")
        assert path and path.parent.name == "Talk Talk" and path.parent.parent.name == "josh"
        # a folder of its own, never inside the music folder (Josh, 30 Nov: no bleed-over)
        from dielify import settings as settings_mod
        cfg = settings_mod.load()
        music = Path(cfg.library_root).resolve()
        assert music not in path.resolve().parents and path.parent.parent.parent.name == "Dielify Podcasts"
        page = c.get("/api/podcasts/PLshow1", headers=h).json()
        assert [e["downloaded"] for e in page["episodes"]] == [True, False]
        assert c.post("/api/podcasts/episodes/ep000000002/download", headers=h, json={"show_id": "PLshow1"}).json()["already"]
        # never a song: not in the library, and a rescan leaves it out
        lib = library_for("josh")
        assert not lib.track_by_video("ep000000002")
        lib.scan()
        with connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM tracks WHERE relpath LIKE 'Podcasts/%'").fetchone()[0] == 0
        r = c.get("/api/podcasts/episodes/ep000000002/stream", headers=h)
        assert r.status_code == 200 and r.content == path.read_bytes()


def test_playing_an_episode_through_the_song_route_doesnt_file_it_as_music(monkeypatch):
    with client(monkeypatch) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        assert podcasts.is_episode("ep000000001") and not podcasts.is_episode("s1")


def test_your_place_in_every_episode_and_played_marks(monkeypatch):
    with client(monkeypatch) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        r = c.put("/api/podcasts/episodes/ep000000002/progress", headers=h, json={"position_s": 600, "duration_s": 1500})
        assert r.json() == {"position_s": 600, "duration_s": 1500, "played": False}
        eps = {e["id"]: e for e in c.get("/api/podcasts/PLshow1", headers=h).json()["episodes"]}
        assert eps["ep000000002"]["position_s"] == 600 and not eps["ep000000002"]["played"]
        assert eps["ep000000001"]["position_s"] == 0  # not started
        # near the end counts as heard; the next play starts from the beginning
        r = c.put("/api/podcasts/episodes/ep000000002/progress", headers=h, json={"position_s": 1480, "duration_s": 1500})
        assert r.json()["played"] and r.json()["position_s"] == 0
        # by hand: not played again, then played
        assert not c.put("/api/podcasts/episodes/ep000000002/progress", headers=h,
                         json={"position_s": 0, "played": False}).json()["played"]
        assert c.put("/api/podcasts/episodes/ep000000001/progress", headers=h,
                     json={"position_s": 0, "played": True}).json()["played"]
        # it's per person
        from test_kids_accounts import add_kid
        kid = add_kid(c)
        assert not c.get("/api/podcasts/PLshow1", headers=kid).json()["episodes"][1]["played"]


BIG = {**SHOW, "episodes": [{"video_id": f"ep{n:09d}", "title": f"Episode {10 - n}", "description": "", "duration_s": 1800,
                             "date": None, "thumbnail": None} for n in range(10)]}  # newest first


def test_new_episodes_download_by_themselves_and_played_ones_go(monkeypatch, tmp_path):
    class Many(PodYT):
        def podcast(self, pid, limit=100):
            return {**BIG, "saved": True}
    PodYT.saved, PodYT.calls = {}, []
    monkeypatch.setattr(custom_api, "YTMusicAdapter", Many)
    custom_api.youtube.reset()
    with make_client(FakeDownloader()) as c:
        h = login(c)
        c.put("/api/podcasts/PLshow1/subscription", headers=h, json={"subscribed": True})
        # only the newest 3 of a show you just followed count as new (not the 10-episode back catalogue)
        fresh = c.get("/api/podcasts/new", headers=h).json()
        assert [x["episode"]["id"] for x in fresh["episodes"]] == ["ep000000000", "ep000000001", "ep000000002"]
        # you've already heard one of them
        c.put("/api/podcasts/episodes/ep000000001/progress", headers=h, json={"position_s": 0, "played": True})
        queue = c.app.state.queue
        assert podcasts.fetch_new("josh", custom_api.youtube.call, queue) == 2
        assert podcasts.fetch_new("josh", custom_api.youtube.call, queue) == 0  # already waiting
        for _ in range(200):
            if podcasts.file_of("ep000000000", "josh") and podcasts.file_of("ep000000002", "josh"):
                break
            time.sleep(0.05)
        path = podcasts.file_of("ep000000000", "josh")
        assert path and not podcasts.file_of("ep000000001", "josh")
        # played a week ago by everyone who follows it: the file goes, the episode stays listed
        c.put("/api/podcasts/episodes/ep000000000/progress", headers=h, json={"position_s": 0, "played": True})
        assert podcasts.remove_played() == 0  # played just now: kept a week
        assert podcasts.remove_played(now=time.time() + 8 * 86400) == 1
        assert not path.exists() and not podcasts.file_of("ep000000000", "josh")
        assert any(e["id"] == "ep000000000" for e in c.get("/api/podcasts/PLshow1", headers=h).json()["episodes"])
        # a played episode isn't downloaded again
        assert podcasts.fetch_new("josh", custom_api.youtube.call, queue) == 0


def test_subsonic_apps_list_shows_and_play_downloaded_episodes(monkeypatch):
    with client(monkeypatch, FakeDownloader()) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        c.put("/api/podcasts/PLshow1/subscription", headers=h, json={"subscribed": True})
        sub = {"u": "josh", "p": "sesame", "c": "test", "v": "1.16.1", "f": "json"}
        r = c.get("/rest/getPodcasts", params=sub).json()["subsonic-response"]
        [ch] = r["podcasts"]["channel"]
        assert ch["id"] == "pc-PLshow1" and [e["status"] for e in ch["episode"]] == ["skipped", "skipped"]
        assert "streamId" not in ch["episode"][0]
        assert c.get("/rest/stream", params={**sub, "id": "pe-ep000000002"}).json()["subsonic-response"]["status"] == "failed"
        c.get("/rest/downloadPodcastEpisode", params={**sub, "id": "pe-ep000000002"})
        for _ in range(100):
            if podcasts.file_of("ep000000002", "josh"):
                break
            time.sleep(0.05)
        ch = c.get("/rest/getPodcasts", params=sub).json()["subsonic-response"]["podcasts"]["channel"][0]
        assert ch["episode"][0]["status"] == "completed" and ch["episode"][0]["streamId"] == "pe-ep000000002"
        r = c.get("/rest/stream", params={**sub, "id": "pe-ep000000002"})
        assert r.status_code == 200 and r.content == podcasts.file_of("ep000000002", "josh").read_bytes()
        # an app reporting it heard an episode: fine, and not a music play
        assert c.get("/rest/scrobble", params={**sub, "id": "pe-ep000000002"}).json()["subsonic-response"]["status"] == "ok"
        with connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 0
        newest = c.get("/rest/getNewestPodcasts", params=sub).json()["subsonic-response"]["newestPodcasts"]["episode"]
        assert [e["id"] for e in newest] == ["pe-ep000000002", "pe-ep000000001"]
        c.get("/rest/deletePodcastEpisode", params={**sub, "id": "pe-ep000000002"})
        assert not podcasts.file_of("ep000000002", "josh")
        c.get("/rest/deletePodcastChannel", params={**sub, "id": "pc-PLshow1"})
        assert c.get("/rest/getPodcasts", params=sub).json()["subsonic-response"]["podcasts"]["channel"] == []


def test_kids_get_the_same_rules_as_music(monkeypatch):
    from test_kids_accounts import controls
    with client(monkeypatch, FakeDownloader()) as c:
        kid = add_kid(c)
        # search off = no podcast search
        controls(c, youtube_search=False)
        assert c.get("/api/podcasts/search?q=talk", headers=kid).json()["shows"] == []
        controls(c, youtube_search=True)
        assert c.get("/api/podcasts/search?q=talk", headers=kid).json()["shows"]
        # podcasts have no explicit mark: they aren't hidden as "not checked yet" (explicit blocked by default)
        page = c.get("/api/podcasts/PLshow1", headers=kid).json()
        assert len(page["episodes"]) == 2
        # the word check (when on) covers episode titles
        controls(c, lyrics_check=True, extra_words=["new"])
        SHOW["episodes"][0]["title"] = "Episode 2: something new"
        try:
            assert [e["id"] for e in c.get("/api/podcasts/PLshow1", headers=kid).json()["episodes"]] == ["ep000000001"]
            assert c.get("/api/podcasts/episodes/ep000000002/stream", headers=kid).status_code == 403
        finally:
            SHOW["episodes"][0]["title"] = "Episode 2"
        controls(c, lyrics_check=False, extra_words=[])
        # a blocked artist = the shows by them
        controls(c, blocked_artists=["Two People"])
        assert c.get("/api/podcasts/PLshow1", headers=kid).status_code == 403
        assert c.put("/api/podcasts/PLshow1/subscription", headers=kid, json={"subscribed": True}).status_code == 403
        controls(c, blocked_artists=[])
        # approvals: her episode download waits for a parent
        controls(c, downloads="approve")
        c.get("/api/podcasts/PLshow1", headers=kid)
        c.post("/api/podcasts/episodes/ep000000001/download", headers=kid, json={"show_id": "PLshow1"})
        assert [d["status"] for d in c.get("/api/downloads?active=true", headers=kid).json()["downloads"]] == ["approval"]
        # quiet hours: no episodes either
        controls(c, quiet_hours=True, quiet_from="00:00", quiet_to="23:59")
        assert c.get("/api/podcasts/episodes/ep000000001/stream", headers=kid).status_code == 403


# --- step 6: podcasts by RSS link ----------------------------------------------------------------------

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel><title>Feed Show</title><itunes:author>Host Person</itunes:author><description>&lt;p&gt;About it&lt;/p&gt;</description>
<itunes:image href="https://cdn.example.com/art.jpg"/>
<item><title>Old one</title><guid>g1</guid><pubDate>Mon, 02 Nov 2026 10:00:00 +0000</pubDate>
  <enclosure url="https://cdn.example.com/ep1.mp3" type="audio/mpeg" length="5"/><itunes:duration>1:02:03</itunes:duration></item>
<item><title>New one</title><guid>g2</guid><pubDate>Fri, 27 Nov 2026 10:00:00 +0000</pubDate><itunes:explicit>yes</itunes:explicit>
  <enclosure url="https://cdn.example.com/ep2.m4a" type="audio/x-m4a" length="5"/><itunes:duration>1500</itunes:duration></item>
<item><title>No audio</title><guid>g3</guid></item>
</channel></rss>"""


class FakeResp:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def iter_content(self, n):
        yield self._body

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def fake_web(monkeypatch, audio=b"ID3fake-audio"):
    from dielify import rss
    seen = []

    def get(url, headers=None, **kw):
        seen.append((url, headers))
        if url == "https://feeds.example.com/show":
            return FakeResp(302, headers={"location": "https://feeds.example.com/show.xml"})
        if url == "https://feeds.example.com/show.xml":
            return FakeResp(200, FEED)
        if url.startswith("https://cdn.example.com/"):
            return FakeResp(206 if headers and headers.get("Range") else 200, audio, {"Content-Type": "audio/mpeg"})
        return FakeResp(404)

    def addr(host, port, **kw):
        ip = "127.0.0.1" if host in ("localhost", "inside.example.com") else "93.184.215.14"
        return [(None, None, None, None, (ip, port))]

    monkeypatch.setattr(rss.requests, "get", get)
    monkeypatch.setattr(rss.socket, "getaddrinfo", addr)
    return seen


def test_rss_feeds_parse_and_stay_on_the_internet(monkeypatch):
    from dielify import rss
    show = rss.parse("https://feeds.example.com/show.xml", FEED)
    assert show["title"] == "Feed Show" and show["author"] == "Host Person" and show["description"] == "About it"
    assert [e["title"] for e in show["episodes"]] == ["New one", "Old one"]  # newest first; no audio = left out
    new, old = show["episodes"]
    assert new["explicit"] and not old["explicit"] and old["duration_s"] == 3723 and new["duration_s"] == 1500
    assert new["video_id"].startswith("rss-") and new["thumbnail"] == "https://cdn.example.com/art.jpg"
    assert rss.ext_for(new["audio_url"], new["mime"]) == ".m4a" and rss.ext_for("https://x/y?z", "audio/mpeg") == ".mp3"
    fake_web(monkeypatch)
    for bad in ("http://localhost/feed", "https://inside.example.com/feed", "ftp://x.example.com/f"):
        try:
            rss.check_address(bad)
            raise AssertionError(bad)
        except rss.FeedError:
            pass
    try:
        rss.parse("https://x", b"<html>not a feed</html>")
        raise AssertionError
    except rss.FeedError:
        pass


def test_follow_by_rss_link_play_and_download(monkeypatch):
    seen = fake_web(monkeypatch)
    with client(monkeypatch, FakeDownloader()) as c:
        h = login(c)
        r = c.post("/api/podcasts/rss", headers=h, json={"url": "feeds.example.com/show"})
        assert r.status_code == 200, r.text
        sid = r.json()["id"]
        assert sid.startswith("rss-") and r.json()["subscribed"]
        assert PodYT.calls == []  # not on YouTube Music
        # a YouTube Music sync keeps it (it isn't YouTube's)
        with connect() as conn:
            conn.execute("UPDATE podcast_subs SET subscribed_at = subscribed_at - 7200")
        podcasts.sync("josh", custom_api.youtube.call, force=True)
        assert [s["id"] for s in c.get("/api/podcasts", headers=h).json()["shows"]] == [sid]
        page = c.get(f"/api/podcasts/{sid}", headers=h).json()
        assert [e["title"] for e in page["episodes"]] == ["New one", "Old one"]
        ep = page["episodes"][0]["id"]
        # streamed from the show's host, Range passed on
        r = c.get(f"/api/podcasts/episodes/{ep}/stream", headers={**h, "Range": "bytes=0-"})
        assert r.status_code == 206 and r.content == b"ID3fake-audio"
        assert seen[-1][0] == "https://cdn.example.com/ep2.m4a" and seen[-1][1]["Range"] == "bytes=0-"
        # downloaded straight from the host (not yt-dlp)
        assert c.post(f"/api/podcasts/episodes/{ep}/download", headers=h, json={"show_id": sid}).status_code == 202
        for _ in range(100):
            if podcasts.file_of(ep, "josh"):
                break
            time.sleep(0.05)
        path = podcasts.file_of(ep, "josh")
        assert path and path.suffix == ".m4a" and path.read_bytes() == b"ID3fake-audio"
        assert path.parent.name == "Feed Show"
        # unfollow stays in Dielify too
        assert c.put(f"/api/podcasts/{sid}/subscription", headers=h, json={"subscribed": False}).status_code == 200
        assert PodYT.calls == [] and c.get("/api/podcasts", headers=h).json()["shows"] == []
        # home-network / bad links get plain words
        r = c.post("/api/podcasts/rss", headers=h, json={"url": "http://localhost/feed.xml"})
        assert r.status_code == 400 and "home network" in r.json()["detail"]
        r = c.post("/api/podcasts/rss", headers=h, json={"url": "https://feeds.example.com/nothing"})
        assert r.status_code == 400 and "404" in r.json()["detail"]


def test_rss_explicit_marks_count_for_kids(monkeypatch):
    fake_web(monkeypatch)
    with client(monkeypatch, FakeDownloader()) as c:
        kid = add_kid(c)
        sid = c.post("/api/podcasts/rss", headers=kid, json={"url": "https://feeds.example.com/show.xml"}).json()["id"]
        titles = [e["title"] for e in c.get(f"/api/podcasts/{sid}", headers=kid).json()["episodes"]]
        assert titles == ["Old one"]  # the feed marks "New one" explicit; kids accounts block explicit by default


def test_episodes_never_become_music(monkeypatch):
    """Core rule (checked 30 Nov): an episode never goes through a music path, wherever it's asked for: not a
    song download, no thumbs, not in playlists or Jams, not a discovery seed."""
    with client(monkeypatch) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)  # the episodes are known now
        ep = {"type": "song", "id": "ep000000002", "title": "Episode 2", "artists": ["Two People"]}
        # a song download of an episode: nothing queued
        assert c.post("/api/downloads", headers=h, json=ep).json().get("downloads", []) in ([], None) or \
            not [d for d in c.get("/api/downloads?active=true", headers=h).json()["downloads"] if d["video_id"] == "ep000000002"]
        assert not [d for d in c.get("/api/downloads?active=true", headers=h).json()["downloads"]
                    if d["video_id"] == "ep000000002"]
        # no thumbs
        r = c.put("/api/ratings", headers=h, json={"kind": "song", "name": "Episode 2", "video_id": "ep000000002", "value": 1})
        assert r.status_code == 400 and "Podcast" in r.json()["detail"]
        # not in playlists
        pl = c.post("/api/playlists", headers=h, json={"name": "Mine", "on_youtube": False}).json()
        r = c.post(f"/api/playlists/{pl['playlist']['id']}/songs", headers=h, json={"songs": [ep]})
        assert r.status_code == 400 and "Podcast" in r.json()["detail"]
        # not in a Jam
        j = c.post("/api/jam", headers=h, json={"device": "PC", "songs": []})
        assert j.status_code == 200, j.text
        r = c.post("/api/jam/songs", headers=h, json={"songs": [ep]}).json()
        assert r["songs"] == [] and "podcast" in r["left_out"][0]
        # discovery seeds leave episodes out
        from dielify import custom_api as ca
        assert ca._music_only(["ep000000002", "abc"]) == ["abc"]


def test_episodes_from_1_0_2_move_out_of_the_music_folder(monkeypatch):
    """1.0.1 / 1.0.2 kept episodes in <music folder>/<store>/Podcasts/. At start they move to the podcasts folder
    (beside the music folder) and still play; the folder can be changed, never to inside the music folder."""
    from dielify import settings as settings_mod
    with client(monkeypatch) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        cfg = settings_mod.load()
        old = Path(cfg.library_root) / "josh" / "Podcasts" / "Talk Talk" / "Episode 2 [ep000000002].m4a"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"old episode")
        with connect() as conn:
            conn.execute("UPDATE podcast_episodes SET store = 'josh', relpath = 'Podcasts/Talk Talk/Episode 2 [ep000000002].m4a' "
                         "WHERE id = 'ep000000002'")
        settings_mod.set_value("podcasts_root", "")  # as installs from before had it
        root = podcasts.ensure_folder()
        assert root == Path(cfg.library_root).parent / "Dielify Podcasts" and settings_mod.load().podcasts_root
        assert not (Path(cfg.library_root) / "josh" / "Podcasts").exists()  # nothing left in the music folder
        path = podcasts.file_of("ep000000002", "josh")
        assert path == root / "josh" / "Talk Talk" / "Episode 2 [ep000000002].m4a" and path.read_bytes() == b"old episode"
        assert c.get("/api/podcasts/episodes/ep000000002/stream", headers=h).content == b"old episode"
        assert podcasts.ensure_folder() == root  # twice is fine
        # Settings > Podcasts folder: moved along; never inside the music folder
        from dielify import auth
        d = {"Authorization": f"Bearer {auth.enable_desktop_token()}"}
        new = Path(cfg.library_root).parent / "Elsewhere" / "Pods"
        r = c.put("/api/desktop/settings", headers=d, json={"podcasts_root": str(new)})
        assert r.status_code == 200, r.text
        assert r.json()["podcasts_root"] == str(new)
        assert podcasts.file_of("ep000000002", "josh") == new / "josh" / "Talk Talk" / "Episode 2 [ep000000002].m4a"
        r = c.put("/api/desktop/settings", headers=d, json={"podcasts_root": str(Path(cfg.library_root) / "pods")})
        assert r.status_code == 400 and "separate" in r.json()["detail"]


def test_the_podcasts_home_carries_on_new_and_your_shows(monkeypatch):
    """The phone's Podcasts tab (Josh 30 Nov: "do a fuck load better"): one call with carry on listening, new episodes
    and your shows (newest first, with how many new episodes each)."""
    class Many(PodYT):
        def podcast(self, pid, limit=100):
            return {**BIG, "saved": True}
    PodYT.saved, PodYT.calls = {}, []
    monkeypatch.setattr(custom_api, "YTMusicAdapter", Many)
    custom_api.youtube.reset()
    with make_client() as c:
        h = login(c)
        c.put("/api/podcasts/PLshow1/subscription", headers=h, json={"subscribed": True})
        home = c.get("/api/podcasts/home", headers=h).json()
        assert home["continue_listening"] == [] and len(home["new"]) == 3
        assert [(x["id"], x["new_count"]) for x in home["shows"]] == [("PLshow1", 3)] and home["shows"][0]["latest_at"]
        c.put("/api/podcasts/episodes/ep000000001/progress", headers=h, json={"position_s": 300, "duration_s": 1800})
        c.put("/api/podcasts/episodes/ep000000005/progress", headers=h, json={"position_s": 60, "duration_s": 1800})
        home = c.get("/api/podcasts/home", headers=h).json()
        assert [x["episode"]["id"] for x in home["continue_listening"]] == ["ep000000005", "ep000000001"]
        assert home["continue_listening"][0]["episode"]["position_s"] == 60
        assert [x["episode"]["id"] for x in home["new"]] == ["ep000000000", "ep000000002"]  # started = not new
        assert home["shows"][0]["new_count"] == 2


def test_episode_dates_are_read_from_the_right_place():
    """Josh, 30 Nov: podcasts gave "no idea how old they are". YouTube Music's episode line is "172K views • 3d ago"
    and ytmusicapi took the views as the date, so Dielify had none. Release times are worked out once and kept."""
    import datetime as dt
    from dielify.yt_adapter import _episode, _episode_date, episode_time, patch_episode_dates
    now = dt.datetime(2026, 11, 30, 18).timestamp()
    day = lambda t: dt.date.fromtimestamp(t).isoformat()  # noqa: E731
    assert day(episode_time("3d ago", now)) == "2026-11-27" and day(episode_time("2 weeks ago", now)) == "2026-11-16"
    assert day(episode_time("Yesterday", now)) == "2026-11-29" and day(episode_time("Nov 9", now)) == "2026-11-09"
    assert day(episode_time("Dec 30", now)) == "2025-12-30"            # not in the future: last year
    assert day(episode_time("Nov 9, 2024", now)) == "2024-11-09" and day(episode_time("9 Nov 2024", now)) == "2024-11-09"
    assert episode_time("172K views", now) is None and episode_time(None) is None
    runs = [{"text": "172K views"}, {"text": " • "}, {"text": "3d ago"}]
    assert _episode_date(runs, "172K views") == "3d ago"
    assert _episode_date([{"text": "1.2M views"}], "1.2M views") is None
    # the patched ytmusicapi parser (the real one, with YouTube's Nov 2026 layout)
    patch_episode_dates()
    from ytmusicapi.mixins import podcasts as mp
    item = {"title": {"runs": [{"text": "Ep"}]}, "subtitle": {"runs": runs},
            "onTap": {"watchEndpoint": {"videoId": "abcdefghijk"}}}
    parsed = mp.parse_episode(item)
    assert parsed["date"] == "3d ago" and _episode(parsed)["published_at"] is not None
    patch_episode_dates()   # twice is fine (after a ytmusicapi update)
    assert mp.parse_episode(item)["date"] == "3d ago"


def test_release_times_are_kept_and_shown(monkeypatch):
    with client(monkeypatch) as c:
        h = login(c)
        eps = c.get("/api/podcasts/PLshow1", headers=h).json()["episodes"]
        first = eps[0]["published_at"]
        assert first and eps[1]["published_at"] is None   # "Nov 28, 2026" -> a time; no date -> none
        page = c.get("/api/podcasts/PLshow1", headers=h).json()["episodes"]
        assert page[0]["published_at"] == first           # stays put
        sub = {"u": "josh", "p": "sesame", "c": "test", "v": "1.16.1", "f": "json"}
        c.put("/api/podcasts/PLshow1/subscription", headers=h, json={"subscribed": True})
        ch = c.get("/rest/getPodcasts", params=sub).json()["subsonic-response"]["podcasts"]["channel"][0]
        assert ch["episode"][0]["publishDate"].startswith("2026-11-28")
