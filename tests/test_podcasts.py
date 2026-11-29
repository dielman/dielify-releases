"""Podcasts step 1 (1.1, Josh 30 Nov 2026): YouTube Music shows and episodes on the PC, kept apart from music."""

import time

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
        assert path and path.parent.name == "Talk Talk" and path.parent.parent.name == "Podcasts"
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
