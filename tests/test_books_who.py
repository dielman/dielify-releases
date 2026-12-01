"""Who is this for? (Josh, 2 Dec 2026): every book that turns up after the first look asks a parent who it's for,
whether it came through Dielify or another app (Libation) put it in the folder; and a parent can tick books on and
off anyone's shelf, all books at once (Settings > Audiobooks)."""

from test_api import login, make_client, setup  # noqa: F401
from test_books import library, no_matching, store_dir, tone  # noqa: F401
from test_kids_accounts import add_kid, desk, josh_is_the_pc_profile  # noqa: F401


def notice_titles(c, h):
    r = c.get("/api/notifications", headers=h).json()
    items = r.get("notifications", r) if isinstance(r, dict) else r
    return [n["title"] for n in items]


def test_books_that_turn_up_later_ask_who_they_are_for(monkeypatch, library, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)
        c.post("/api/books/scan", headers=h)
        first = c.get("/api/books/sharing", headers=h).json()
        assert first["waiting"] == 0 and not any(b["new"] for b in first["books"])   # already there: no question
        assert {p["name"] for p in first["people"]} == {"josh", "emma"}
        assert not any("who" in t for t in notice_titles(c, h))

        # Libation puts a new book in the folder: found by the next scan, and it asks
        tone(store_dir() / "Becky Chambers" / "A Psalm for the Wild-Built.m4b", 3,
             {"album": "A Psalm for the Wild-Built", "artist": "Becky Chambers"})
        c.post("/api/books/scan", headers=h)
        sh = c.get("/api/books/sharing", headers=h).json()
        assert sh["waiting"] == 1 and sh["books"][0]["title"] == "A Psalm for the Wild-Built" and sh["books"][0]["new"]
        assert sh["books"][0]["people"] == ["josh"]                                  # on Josh's shelf meanwhile
        assert "1 new audiobook: who is it for?" in notice_titles(c, h)
        assert not any("audiobook" in t for t in notice_titles(c, kid))              # parents only
        assert c.get("/api/books/sharing", headers=kid).status_code == 403

        # Josh gives it to Emma too: answered, and the question goes
        psalm = sh["books"][0]["id"]
        sh = c.put("/api/books/sharing", headers=h, json={"changes": [{"book_id": psalm, "person": "emma", "on": True}]}).json()
        assert sh["waiting"] == 0 and next(b for b in sh["books"] if b["id"] == psalm)["people"] == ["emma", "josh"]
        assert not any("who" in t for t in notice_titles(c, h))
        assert [b["title"] for b in c.get("/api/books", headers=kid).json()["books"]] == ["A Psalm for the Wild-Built"]

        # all books at once: a whole series for Emma, then one taken back off
        carl = [b["id"] for b in sh["books"] if b["series"] and b["series"][0]["name"] == "Dungeon Crawler Carl"]
        assert len(carl) >= 3
        c.put("/api/books/sharing", headers=h, json={"changes": [{"book_id": b, "person": "emma", "on": True} for b in carl]})
        c.put("/api/books/sharing", headers=h, json={"changes": [{"book_id": carl[0], "person": "emma", "on": False}]})
        mine = {b["id"] for b in c.get("/api/books", headers=kid).json()["books"]}
        assert carl[0] not in mine and set(carl[1:]) <= mine
        # nobody outside the household, no made-up books
        assert c.put("/api/books/sharing", headers=h, json={"changes": [{"book_id": psalm, "person": "zoe", "on": True}]}).status_code == 400
        assert c.put("/api/books/sharing", headers=h, json={"changes": [{"book_id": "nope", "person": "emma", "on": True}]}).status_code == 404


def test_a_parents_import_asks_until_answered(monkeypatch, tmp_path, library, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        add_kid(c)
        c.post("/api/books/scan", headers=h)
        iid = c.post("/api/books/imports", headers=h).json()["id"]
        f = tone(tmp_path / "Dropped Book.m4b", 3, {"album": "Dropped Book", "artist": "Someone"})
        c.put(f"/api/books/imports/{iid}/files", params={"path": f.name}, headers=h, content=f.read_bytes())
        bid = c.post(f"/api/books/imports/{iid}/finish", headers=h).json()["books"][0]["book"]["id"]
        assert c.get("/api/books/sharing", headers=h).json()["waiting"] == 1
        # "Just me" is an answer too
        c.put(f"/api/books/{bid}/shelf", headers=h, json={"people": ["josh"]})
        assert c.get("/api/books/sharing", headers=h).json()["waiting"] == 0
        # and "keep it as it is" for a new book, without changes
        tone(store_dir() / "Later" / "Later Book.m4b", 3, {"album": "Later Book", "artist": "Later"})
        c.post("/api/books/scan", headers=h)
        later = next(b["id"] for b in c.get("/api/books/sharing", headers=h).json()["books"] if b["new"])
        assert c.put("/api/books/sharing", headers=h, json={"answered": [later]}).json()["waiting"] == 0


def test_one_person_households_are_never_asked(monkeypatch, library):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        tone(store_dir() / "New" / "New Book.m4b", 3, {"album": "New Book", "artist": "New"})
        c.post("/api/books/scan", headers=h)
        assert c.get("/api/books/sharing", headers=h).json()["waiting"] == 0


def test_a_series_shows_the_books_you_dont_have(monkeypatch, library):  # noqa: F811
    """Josh, 2 Dec: show a series' missing books, marked as not in the library (Audible's list, kept a week)."""
    from dielify import bookseries
    no_matching(monkeypatch)
    asked = []

    def members(asins, name):
        asked.append((tuple(asins), name))
        return [{"asin": f"B0SERIES0{n}", "seq": str(n), "title": t, "authors": ["Matt Dinniman"], "released": "2021-01-01",
                 "cover": "https://m.media-amazon.com/x.jpg", "link": f"https://www.audible.com.au/pd/B0SERIES0{n}"}
                for n, t in [(1, "Dungeon Crawler Carl"), (2, "Carl's Doomsday Scenario"), (4, "The Gate of the Feral Gods"),
                             (5, "The Butcher's Masquerade")]]
    monkeypatch.setattr(bookseries, "_members", members)
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        ids = [b["id"] for b in c.get("/api/books", headers=h).json()["books"]]
        for bid in ids:   # pretend the Carl books were matched on Audible
            c.put(f"/api/books/{bid}", headers=h, json={"asin": "B0SERIES01"})
        page = c.get("/api/books/series", headers=h, params={"name": "Dungeon Crawler Carl"}).json()
        assert [b["title"] for b in page["books"]][:2] == ["Dungeon Crawler Carl", "Carl's Doomsday Scenario"]
        assert [(m["seq"], m["title"]) for m in page["missing"]] == [("4", "The Gate of the Feral Gods"), ("5", "The Butcher's Masquerade")]
        c.get("/api/books/series", headers=h, params={"name": "Dungeon Crawler Carl"})
        assert len(asked) == 1                         # kept: Audible asked once


def test_files_that_arent_audiobooks_are_left_out_not_an_error(monkeypatch, tmp_path, library, josh_is_the_pc_profile):  # noqa: F811
    """Josh, 2 Dec: adding a folder for his daughter failed on the files in it that weren't audiobooks."""
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        add_kid(c)
        iid = c.post("/api/books/imports", headers=h).json()["id"]
        f = tone(tmp_path / "Kid Book.m4b", 3, {"album": "Kid Book", "artist": "Someone"})
        for name, body in (("Kid Book/Kid Book.m4b", f.read_bytes()), ("Kid Book/Booklet.pdf", b"%PDF-1.4"),
                           ("Kid Book/desktop.ini", b"[.ShellClassInfo]"), ("Kid Book/cover.jpg", b"\xff\xd8\xff"),
                           ("Kid Book/setup.exe", b"MZ")):
            r = c.put(f"/api/books/imports/{iid}/files", params={"path": name}, headers=h, content=body)
            assert r.status_code == 201, r.text
        done = c.post(f"/api/books/imports/{iid}/finish", headers=h).json()
        assert [p["book"]["title"] for p in done["books"]] == ["Kid Book"]
        assert sorted(done["left_out"]) == ["Booklet.pdf", "desktop.ini", "setup.exe"]
        folder = store_dir() / "Someone" / "Kid Book"
        assert sorted(p.name for p in folder.iterdir()) == ["Kid Book.m4b", "cover.jpg"]


def test_a_dropped_collection_keeps_its_layout(monkeypatch, tmp_path, library, josh_is_the_pc_profile):  # noqa: F811
    """Josh, 2 Dec: a folder holding Narnia, Harry Potter and Faraway Tree was all moved under the first book's name."""
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        iid = c.post("/api/books/imports", headers=h).json()["id"]
        a = tone(tmp_path / "a.m4b", 3, {"album": "Chronicles of Narnia", "title": "CoN1 - The Magician's Nephew",
                                          "artist": "Radio Theatre"})
        b = tone(tmp_path / "b.mp3", 2, {"title": "Part 1"})
        for name, f in (("Kids Books/Narnia/C.o.N. 1 - The Magician's Nephew.m4b", a),
                        ("Kids Books/Narnia/C.o.N. 2 - The Lion.m4b", a),
                        ("Kids Books/Faraway Tree/The Enchanted Wood/Part 1.mp3", b),
                        ("Kids Books/Faraway Tree/The Enchanted Wood/Part 2.mp3", b)):
            assert c.put(f"/api/books/imports/{iid}/files", params={"path": name}, headers=h, content=f.read_bytes()).status_code == 201
        done = c.post(f"/api/books/imports/{iid}/finish", headers=h).json()
        assert len(done["books"]) == 3
        assert (store_dir() / "Kids Books" / "Faraway Tree" / "The Enchanted Wood" / "Part 1.mp3").is_file()
        assert (store_dir() / "Kids Books" / "Narnia" / "C.o.N. 2 - The Lion.m4b").is_file()
        assert not (store_dir() / "Radio Theatre").exists()     # nothing moved under the first book's author / title

        # one book dropped as a folder of parts still goes to Author/Title
        iid = c.post("/api/books/imports", headers=h).json()["id"]
        for part in (1, 2):
            c.put(f"/api/books/imports/{iid}/files", params={"path": f"Some Book/Part {part}.mp3"}, headers=h,
                  content=tone(tmp_path / f"p{part}.mp3", 2, {"album": "Some Book", "artist": "An Author"}).read_bytes())
        one = c.post(f"/api/books/imports/{iid}/finish", headers=h).json()["books"]
        assert len(one) == 1 and (store_dir() / "An Author" / "Some Book").is_dir()
