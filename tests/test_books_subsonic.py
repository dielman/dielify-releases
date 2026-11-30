"""Audiobooks in Subsonic apps (1.2 step 3): their own library (music folder 2), your place via Subsonic bookmarks,
never music (no plays), kids' rules apply."""

from dielify import books
from test_api import login, make_client, setup  # noqa: F401
from test_books import library, no_matching  # noqa: F401
from test_kids_accounts import add_kid, josh_is_the_pc_profile  # noqa: F401

SUB = {"u": "josh", "p": "sesame", "c": "test", "v": "1.16.1", "f": "json"}


def rest(c, method, **params):
    r = c.get(f"/rest/{method}", params={**SUB, **params})
    if r.headers.get("content-type", "").startswith("application/json"):
        return r.json()["subsonic-response"]
    return r


def test_books_are_their_own_library_with_your_place(monkeypatch, library):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        folders = rest(c, "getMusicFolders")["musicFolders"]["musicFolder"]
        assert {"id": 2, "name": "Audiobooks"} in folders
        # authors as artists, books as albums, files as songs (type audiobook)
        idx = rest(c, "getIndexes", musicFolderId="2")["indexes"]["index"]
        names = [a["name"] for g in idx for a in g["artist"]]
        assert names == ["Andy Weir", "Matt Dinniman"]
        matt = next(a for g in idx for a in g["artist"] if a["name"] == "Matt Dinniman")
        assert matt["albumCount"] == 4
        albums = rest(c, "getArtist", id=matt["id"])["artist"]["album"]
        dcc = next(a for a in albums if a["name"] == "Dungeon Crawler Carl")
        album = rest(c, "getAlbum", id=dcc["id"])["album"]
        assert [s["title"] for s in album["song"]] == ["Part 1", "Part 2"] and album["song"][0]["type"] == "audiobook"
        assert rest(c, "getMusicDirectory", id=dcc["id"])["directory"]["child"][1]["id"] == album["song"][1]["id"]
        lst = rest(c, "getAlbumList2", type="alphabeticalByName", musicFolderId="2", size="50")["albumList2"]["album"]
        assert len(lst) == 5 and all(a["genre"] == "Audiobook" for a in lst)
        # music lists stay music
        assert all(a.get("genre") != "Audiobook" for a in rest(c, "getAlbumList2", type="newest", size="50")["albumList2"]["album"])
        # play + your place: a bookmark in the second file = 1 s into it
        part2 = album["song"][1]
        r = rest(c, "stream", id=part2["id"])
        assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
        cov = rest(c, "getCoverArt", id=dcc["id"])   # the test book has no cover: Subsonic's "not found"
        assert getattr(cov, "status_code", None) == 200 or cov["error"]["code"] == 70
        assert rest(c, "createBookmark", id=part2["id"], position="1000")["status"] == "ok"
        bid = dcc["id"][3:]
        place = books.progress("josh", [bid])[bid]["position_s"]
        assert abs(place - (album["song"][0]["duration"] + 1)) < 1.5   # the same place the Dielify apps see
        marks = rest(c, "getBookmarks")["bookmarks"]["bookmark"]
        assert len(marks) == 1 and marks[0]["entry"]["id"] == part2["id"] and abs(marks[0]["position"] - 1000) <= 1
        page = c.get(f"/api/books/{bid}", headers=h).json()
        assert page["book"]["position_s"] > 1
        # scrobbles of books are never music plays
        assert rest(c, "scrobble", id=part2["id"])["status"] == "ok"
        assert c.get("/api/stats", headers=h).json().get("total_plays", 0) == 0
        assert rest(c, "deleteBookmark", id=part2["id"])["status"] == "ok"
        assert rest(c, "getBookmarks")["bookmarks"]["bookmark"] == []


def test_kids_see_only_their_books_in_subsonic_apps(monkeypatch, library, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)
        c.post("/api/books/scan", headers=h)
        phm = next(b["id"] for b in c.get("/api/books", headers=h).json()["books"] if b["title"] == "Project Hail Mary")
        from dielify import auth
        emma = {"u": "emma", "p": auth.get_user("emma").password, "c": "test", "v": "1.16.1", "f": "json"}

        def kid_rest(method, **params):
            return c.get(f"/rest/{method}", params={**emma, **params}).json()["subsonic-response"]
        assert {"id": 2, "name": "Audiobooks"} not in kid_rest("getMusicFolders")["musicFolders"]["musicFolder"]
        assert kid_rest("getAlbum", id=f"bk-{phm}")["status"] == "failed"
        c.put(f"/api/books/{phm}/shelf", headers=h, json={"people": ["josh", "emma"]})
        assert kid_rest("getAlbum", id=f"bk-{phm}")["album"]["name"] == "Project Hail Mary"
        c.put(f"/api/books/{phm}", headers=h, json={"explicit": True})
        assert kid_rest("getAlbum", id=f"bk-{phm}")["status"] == "failed"
        assert kid is not None
