"""Audiobooks step 2 (1.2, Josh 30 Nov 2026): bookmarks with notes, a Finished shelf, Continue series, listening
sessions + stats (kept apart from music), authors with bio + photo, and collections."""

from datetime import date, datetime

from dielify import bookauthors, booklog, books
from test_api import login, make_client, setup  # noqa: F401
from test_books import library, no_matching, tone  # noqa: F401
from test_kids_accounts import add_kid, josh_is_the_pc_profile  # noqa: F401


def _ids(c, h):
    c.post("/api/books/scan", headers=h)
    return {b["title"]: b["id"] for b in c.get("/api/books", headers=h).json()["books"]}


def test_bookmarks_finished_shelf_and_continue_series(monkeypatch, library):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        ids = _ids(c, h)
        phm = ids["Project Hail Mary"]
        # bookmarks: yours, in book order, with a note you can change
        b1 = c.post(f"/api/books/{phm}/bookmarks", headers=h, json={"position_s": 8.5, "note": "Rocky!"}).json()
        c.post(f"/api/books/{phm}/bookmarks", headers=h, json={"position_s": 2})
        marks = c.get(f"/api/books/{phm}", headers=h).json()["bookmarks"]
        assert [m["position_s"] for m in marks] == [2, 8.5] and marks[1]["note"] == "Rocky!"
        assert c.put(f"/api/books/{phm}/bookmarks/{b1['id']}", headers=h, json={"note": "Amaze"}).status_code == 204
        assert c.get(f"/api/books/{phm}", headers=h).json()["bookmarks"][1]["note"] == "Amaze"
        assert c.delete(f"/api/books/{phm}/bookmarks/{b1['id']}", headers=h).status_code == 204
        assert c.delete(f"/api/books/{phm}/bookmarks/{b1['id']}", headers=h).status_code == 404
        assert c.post(f"/api/books/{phm}/bookmarks", headers=h, json={"position_s": -1}).status_code == 422
        # finishing: book 1 of the series -> Finished shelf + Continue series offers book 2
        dcc = ids["Dungeon Crawler Carl"]
        c.put(f"/api/books/{dcc}/progress", headers=h, json={"finished": True})
        shelf = c.get("/api/books", headers=h).json()
        assert [b["title"] for b in shelf["finished"]] == ["Dungeon Crawler Carl"] and shelf["finished"][0]["finished_at"]
        assert [(x["series"]["name"], x["book"]["title"]) for x in shelf["continue_series"]] == \
            [("Dungeon Crawler Carl", "Carl's Doomsday Scenario")]
        # once book 2 is started it's in Continue listening instead
        c.put(f"/api/books/{ids[chr(67) + 'arl' + chr(39) + 's Doomsday Scenario']}/progress", headers=h, json={"position_s": 1})
        shelf = c.get("/api/books", headers=h).json()
        assert shelf["continue_series"] == [] and [b["title"] for b in shelf["continue_listening"]] == ["Carl's Doomsday Scenario"]
        # deleting a book takes its bookmarks with it
        books.remove_book(phm)
        assert booklog.bookmarks("josh", phm) == []


def test_listening_sessions_and_stats(monkeypatch, library):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        ids = _ids(c, h)
        phm = ids["Project Hail Mary"]
        for pos in (2, 4, 6):   # three saves 10 s apart = one session of 30 s
            r = c.put(f"/api/books/{phm}/progress", headers=h, json={"position_s": pos, "listened_s": 10, "device": "Gamerig"})
            assert r.status_code == 200
        c.put(f"/api/books/{phm}/progress", headers=h, json={"position_s": 7})   # a place with no listening: no time
        st = c.get("/api/books/stats", headers=h).json()
        assert st["total_s"] == 30 and st["today_s"] == 30 and st["week_s"] == 30 and st["sessions_count"] == 1
        assert st["sessions"][0]["device"] == "Gamerig" and st["sessions"][0]["end_pos"] == 6
        assert st["books"][0]["book"]["title"] == "Project Hail Mary" and st["books"][0]["seconds"] == 30
        assert len(st["days"]) == 30 and st["days"][-1]["seconds"] == 30 and st["streak_days"] == 1
        assert st["weekdays"][date.today().weekday()] == 30
        # one save never counts more than 2 minutes; a long pause starts a new session
        booklog.note_listening("josh", phm, 500, 9, "Gamerig", now=datetime.now().timestamp() + 3600)
        st = c.get("/api/books/stats", headers=h).json()
        assert st["sessions_count"] == 2 and st["total_s"] == 150
        # kept apart from music: no plays
        assert c.get("/api/stats", headers=h).json().get("total_plays", 0) == 0


def test_stats_days_and_streak():
    today = date(2026, 11, 30)
    for d, secs in ((date(2026, 11, 28), 60), (date(2026, 11, 29), 120), (date(2026, 11, 26), 30)):
        booklog.note_listening("josh", "bkx", secs, 100, "", now=datetime(d.year, d.month, d.day, 20).timestamp())
    st = booklog.stats("josh", None, today=today)
    assert st["streak_days"] == 2 and st["today_s"] == 0 and st["week_s"] == 210
    assert [d["seconds"] for d in st["days"][-5:]] == [30, 0, 60, 120, 0]
    hidden = booklog.stats("josh", set(), today=today)
    assert hidden["books"] == [] and hidden["sessions"] == [] and hidden["total_s"] == 210  # counted, never named


def test_author_pages_with_bio_and_photo(monkeypatch, library):  # noqa: F811
    no_matching(monkeypatch)
    calls = []

    def fake(url, params=None):
        calls.append((url, params))
        if url.endswith("/authors"):
            return [{"asin": "B0OTHER", "name": "Matt Dinnimann"}, {"asin": "B002BLP1QY", "name": "Matt Dinniman"},
                    {"asin": "B002BLP1QY", "name": "matt dinniman"}]
        return {"asin": "B002BLP1QY", "description": "<p>A writer from <b>Gig Harbor</b>.</p>", "image": None}

    monkeypatch.setattr(bookauthors, "refresh_soon", lambda names: None)
    with make_client() as c:
        h = login(c)
        _ids(c, h)
        page = c.get("/api/books/author", params={"name": "matt dinniman"}, headers=h).json()
        assert page["name"] == "Matt Dinniman" and not page["looked_up"] and page["description"] is None
        assert [b["title"] for b in page["books"]] == ["Dungeon Crawler Carl", "Carl's Doomsday Scenario", "Side Story",
                                                       "The Unnumbered One"]
        assert [x["name"] for x in page["series"]] == ["Dungeon Crawler Carl"]
        bookauthors.lookup("Matt Dinniman", fetch=fake)
        assert calls[0][1] == {"name": "Matt Dinniman", "region": "au"}  # only the name leaves the PC
        page = c.get("/api/books/author", params={"name": "Matt Dinniman"}, headers=h).json()
        assert page["looked_up"] and page["description"] == "A writer from  Gig Harbor ."
        assert bookauthors.info("Matt Dinniman")["asin"] == "B002BLP1QY"
        # nobody of that name: remembered as not found
        bookauthors.lookup("Andy Weir", fetch=lambda u, p=None: [])
        assert bookauthors.info("Andy Weir")["found"] == 0
        assert c.get("/api/books/author", params={"name": "Nobody"}, headers=h).status_code == 404


def test_collections_are_yours_and_kids_see_only_their_books(monkeypatch, library, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)
        ids = _ids(c, h)
        col = c.post("/api/books/collections", headers=h, json={"name": "Road trip",
                                                                "books": [ids["Project Hail Mary"], ids["Side Story"]]})
        assert col.status_code == 201
        cid = col.json()["id"]
        assert [b["title"] for b in col.json()["books"]] == ["Project Hail Mary", "Side Story"]
        r = c.post(f"/api/books/collections/{cid}/books", headers=h, json={"books": [ids["Dungeon Crawler Carl"],
                                                                                      ids["Side Story"]]})
        assert [b["title"] for b in r.json()["books"]] == ["Project Hail Mary", "Side Story", "Dungeon Crawler Carl"]
        r = c.put(f"/api/books/collections/{cid}", headers=h, json={"name": "Long drive",
                                                                     "order": [ids["Dungeon Crawler Carl"]]})
        assert r.json()["name"] == "Long drive" and r.json()["books"][0]["title"] == "Dungeon Crawler Carl"
        assert c.get(f"/api/books/{ids['Side Story']}", headers=h).json()["collections"] == [cid]
        shelf = c.get("/api/books", headers=h).json()
        assert shelf["collections"][0]["books"] == 3
        assert c.delete(f"/api/books/collections/{cid}/books/{ids['Side Story']}", headers=h).json()["books"][-1]["title"] == \
            "Project Hail Mary"
        # a kid: can't see or change Josh's, can't put books she can't see in hers
        assert c.get(f"/api/books/collections/{cid}", headers=kid).status_code == 404
        assert c.delete(f"/api/books/collections/{cid}", headers=kid).status_code == 404
        assert c.post("/api/books/collections", headers=kid, json={"name": "Mine",
                                                                  "books": [ids["Project Hail Mary"]]}).status_code == 404
        c.put(f"/api/books/{ids['Project Hail Mary']}/shelf", headers=h, json={"people": ["josh", "emma"]})
        kc = c.post("/api/books/collections", headers=kid, json={"name": "Mine", "books": [ids["Project Hail Mary"]]})
        assert kc.status_code == 201
        assert [x["name"] for x in c.get("/api/books/collections", headers=h).json()] == ["Long drive"]
        # deleting a collection never deletes books
        assert c.delete(f"/api/books/collections/{cid}", headers=h).status_code == 204
        assert len(c.get("/api/books", headers=h).json()["books"]) == 5
