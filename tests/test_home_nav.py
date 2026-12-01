"""Home · Music · Podcasts · Books · Search on every device (Josh, 1 Dec 2026): Home's Continue listening, one search
for everything, podcast listening stats, and Episodes for later (the same list as YouTube Music's)."""

from dielify.yt_adapter import YTItem
from test_api import login, setup  # noqa: F401
from test_books import library, no_matching  # noqa: F401
from test_kids_accounts import add_kid, josh_is_the_pc_profile  # noqa: F401
from test_podcasts import SHOW, PodYT, client


class LaterYT(PodYT):
    """YouTube Music's Episodes for later (the "SE" list)."""
    se: list = []
    other = {"id": "PLshow2", "title": "Other Show", "author": "Someone", "episodes": [
        {"video_id": "epother0001", "title": "Saved elsewhere", "duration_s": 600, "date": "Nov 2, 2026", "thumbnail": None}]}

    def saved_episodes(self, limit=200):
        return [{"video_id": v, "set_video_id": f"set-{v}", "title": v, "thumbnail": None} for v in LaterYT.se]

    def episode_show(self, video_id):
        return LaterYT.other

    def save_episode_for_later(self, video_id, saved, set_video_id=None):
        if saved:
            LaterYT.se.insert(0, video_id)
        else:
            assert set_video_id == f"set-{video_id}"
            LaterYT.se.remove(video_id)

    def search(self, q, filter="songs", limit=20):
        return [YTItem("song", "ytsong00001", "A Song", artists=["Band"])]


def test_episodes_for_later_are_youtube_musics_list(monkeypatch, josh_is_the_pc_profile):  # noqa: F811
    from dielify import podcasts
    LaterYT.se = ["epother0001"]   # saved on YouTube Music, from a show Dielify hasn't seen
    with client(monkeypatch, None) as c:
        from dielify import custom_api
        monkeypatch.setattr(custom_api, "YTMusicAdapter", LaterYT)
        custom_api.youtube.reset()
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        got = c.get("/api/podcasts/later", headers=h).json()
        assert [(x["episode"]["id"], x["show"]["title"]) for x in got] == [("epother0001", "Other Show")]
        # saving from Dielify saves it on YouTube Music too
        assert c.put("/api/podcasts/episodes/ep000000002/later", headers=h, json={"later": True}).status_code == 204
        assert LaterYT.se[0] == "ep000000002"
        podcasts._later_synced.clear()
        assert [x["episode"]["id"] for x in c.get("/api/podcasts/later", headers=h).json()] == ["ep000000002", "epother0001"]
        # and taking it off takes it off there (with YouTube's id for the entry)
        c.put("/api/podcasts/episodes/epother0001/later", headers=h, json={"later": False})
        assert LaterYT.se == ["ep000000002"]
        assert [x["episode"]["id"] for x in c.get("/api/podcasts/later", headers=h).json()] == ["ep000000002"]
        # a kid's list stays in Dielify
        kid = add_kid(c)
        c.put("/api/podcasts/episodes/ep000000001/later", headers=kid, json={"later": True})
        assert LaterYT.se == ["ep000000002"]
        assert [x["episode"]["id"] for x in c.get("/api/podcasts/later", headers=kid).json()] == ["ep000000001"]
        assert c.put("/api/podcasts/episodes/nope0000000/later", headers=h, json={"later": True}).status_code == 404


def test_podcast_listening_counts_for_stats(monkeypatch):
    with client(monkeypatch) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        put = lambda pos, **kw: c.put("/api/podcasts/episodes/ep000000002/progress", headers=h,  # noqa: E731
                                      json={"position_s": pos, "duration_s": 1500, **kw})
        put(10)
        put(310)          # 5 min on
        put(1400)         # a jump of 18 min: not counted
        put(1480)         # near the end = played: the 80 s heard
        st = c.get("/api/podcasts/stats", headers=h).json()
        assert st["total_s"] == 10 + 300 + 80 and st["week_s"] == st["total_s"] and st["finished"] == 1
        assert st["shows"] == [{"id": "PLshow1", "title": "Talk Talk", "thumbnail": None, "seconds": 390}]
        assert len(st["days"]) == 30 and st["days"][-1]["seconds"] == 390
        assert c.get("/api/podcasts/stats", headers=add_kid(c)).json()["total_s"] == 0   # per person


def test_home_continue_listening_mixes_music_episodes_and_books(monkeypatch, library):  # noqa: F811
    no_matching(monkeypatch)
    with client(monkeypatch) as c:
        h = login(c)
        c.get("/api/podcasts/PLshow1", headers=h)
        c.put("/api/podcasts/episodes/ep000000002/progress", headers=h, json={"position_s": 300, "duration_s": 1500})
        c.post("/api/books/scan", headers=h)
        bid = c.get("/api/books", headers=h).json()["books"][0]["id"]
        c.put(f"/api/books/{bid}/progress", headers=h, json={"position_s": 2, "listened_s": 2})
        items = c.get("/api/home/continue", headers=h).json()["items"]
        kinds = [x["kind"] for x in items]
        assert kinds == ["book", "episode"]               # the last heard first
        assert items[1]["episode"]["episode"]["id"] == "ep000000002" and items[0]["book"]["id"] == bid


def test_one_search_finds_music_podcasts_and_books(monkeypatch, library):  # noqa: F811
    no_matching(monkeypatch)
    with client(monkeypatch) as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        r = c.get("/api/home/search", headers=h, params={"q": "Hail"}).json()
        assert [b["title"] for b in r["books"]] == ["Project Hail Mary"]
        assert set(r) == {"library", "songs", "albums", "artists", "shows", "books", "stations", "videos"}
        r = c.get("/api/home/search", headers=h, params={"q": "talk"}).json()
        assert [x["title"] for x in r["shows"]] == ["Talk Talk"] and r["books"] == []
        assert c.get("/api/home/search", headers=h, params={"q": ""}).status_code == 422
