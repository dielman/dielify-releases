"""Audiobook tools (Josh, 1 Dec 2026): files in another order / turned off, a chapter editor, many books at once,
writing the details into the files, and merging a book into one .m4b."""

import time

import mutagen

from dielify import books
from test_api import login, make_client, setup  # noqa: F401
from test_books import no_matching, store_dir, tone
from test_kids_accounts import add_kid, josh_is_the_pc_profile  # noqa: F401


def parts_book(n=3, ext=".m4a"):
    root = store_dir()
    for i in range(1, n + 1):
        tone(root / "Craig Alanson" / "Columbus Day" / f"Part {i:02}{ext}", 2, {"title": f"Part {i}", "track": str(i),
                                                                                  "album": "Columbus Day", "artist": "Craig Alanson"})
    return root


def book_named(c, h, title):
    return next(b for b in c.get("/api/books", headers=h).json()["books"] if b["title"] == title)


def test_files_in_another_order_or_left_out(monkeypatch):
    no_matching(monkeypatch)
    parts_book()
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        b = book_named(c, h, "Columbus Day")
        files = c.get(f"/api/books/{b['id']}/files", headers=h).json()
        names = [f["name"] for f in files]
        assert names == ["Part 01.m4a", "Part 02.m4a", "Part 03.m4a"] and all(f["on"] for f in files)
        rel = {f["name"]: f["relpath"] for f in files}
        got = c.put(f"/api/books/{b['id']}/files", headers=h, json={
            "order": [rel["Part 03.m4a"], rel["Part 01.m4a"], rel["Part 02.m4a"]], "off": [rel["Part 02.m4a"]]}).json()
        assert [(f["name"], f["on"]) for f in got] == [("Part 03.m4a", True), ("Part 01.m4a", True), ("Part 02.m4a", False)]
        page = c.get(f"/api/books/{b['id']}", headers=h).json()
        assert [f["duration_s"] for f in page["files"]] and len(page["files"]) == 2
        assert [x["title"] for x in page["chapters"]] == ["Part 03", "Part 01"]      # one chapter per file follows
        assert 3.5 < page["book"]["duration_s"] < 4.5
        # a rescan keeps it, even after the files change
        for f in (store_dir() / "Craig Alanson" / "Columbus Day").iterdir():
            f.touch()
        c.post("/api/books/scan", headers=h)
        assert [f["name"] for f in c.get(f"/api/books/{b['id']}/files", headers=h).json() if f["on"]] == ["Part 03.m4a", "Part 01.m4a"]
        # back to the files' own order
        c.put(f"/api/books/{b['id']}/files", headers=h, json={"order": [], "off": []})
        assert [f["name"] for f in c.get(f"/api/books/{b['id']}/files", headers=h).json()] == ["Part 01.m4a", "Part 02.m4a", "Part 03.m4a"]
        assert len(c.get(f"/api/books/{b['id']}", headers=h).json()["files"]) == 3


def test_chapter_editor(monkeypatch):
    no_matching(monkeypatch)
    tone(store_dir() / "Andy Weir" / "Project Hail Mary.m4b", 12, {"album": "Project Hail Mary", "artist": "Andy Weir"},
         [(0, "Opening Credits"), (4, "Chapter 1"), (8, "Chapter 2")])
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        bid = book_named(c, h, "Project Hail Mary")["id"]
        page = c.put(f"/api/books/{bid}/chapters", headers=h, json={"chapters": [
            {"title": "Part two", "start_s": 6}, {"title": "  ", "start_s": 0.5}]}).json()
        assert [(x["title"], x["start_s"]) for x in page["chapters"]] == [("Chapter 2", 0.0), ("Part two", 6.0)]
        page = c.put(f"/api/books/{bid}/chapters", headers=h, json={"chapters": None}).json()
        assert [x["title"] for x in page["chapters"]] == ["Opening Credits", "Chapter 1", "Chapter 2"]


def test_many_books_at_once(monkeypatch, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    tone(store_dir() / "A" / "One.m4b", 2, {"album": "One", "artist": "Jim Butcher"})
    tone(store_dir() / "A" / "Two.m4b", 2, {"album": "Two", "artist": "Jim Butchr"})
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        ids = [b["id"] for b in c.get("/api/books", headers=h).json()["books"]]
        r = c.post("/api/books/edit-many", headers=h, json={"ids": ids, "changes": {"authors": ["Jim Butcher"],
                                                                                    "series": [{"name": "The Files"}]}}).json()
        assert r == {"changed": 2, "skipped": 0}
        got = c.get("/api/books", headers=h).json()["books"]
        assert {tuple(b["authors"]) for b in got} == {("Jim Butcher",)}
        assert all(b["series"][0]["name"] == "The Files" for b in got)
        kid = add_kid(c)   # a kid can't change books they didn't import
        assert c.post("/api/books/edit-many", headers=kid, json={"ids": ids, "changes": {"title": "x"}}).json() == {"changed": 0, "skipped": 2}


def test_write_the_details_into_the_file(monkeypatch):
    no_matching(monkeypatch)
    f = tone(store_dir() / "Andy Weir" / "Project Hail Mary.m4b", 12, {"album": "Project Hail Mary", "artist": "Andy Weir"},
             [(0, "Opening Credits"), (4, "Chapter 1"), (8, "Chapter 2")])
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        bid = book_named(c, h, "Project Hail Mary")["id"]
        c.put(f"/api/books/{bid}", headers=h, json={"narrators": ["Ray Porter"], "title": "Project Hail Mary (2021)"})
        c.put(f"/api/books/{bid}/chapters", headers=h, json={"chapters": [{"title": "Start", "start_s": 0}, {"title": "Middle", "start_s": 6}]})
        assert c.post(f"/api/books/{bid}/write-files", headers=h).json() == {"files": 1, "chapters": True}
        m = mutagen.File(f)
        assert m.tags["\xa9alb"] == ["Project Hail Mary (2021)"] and m.tags["\xa9wrt"] == ["Ray Porter"]
        assert [ch.title for ch in m.chapters] == ["Start", "Middle"]
        assert 11 < m.info.length < 13
        # the same book afterwards (same id, its chapters now the file's own)
        page = c.put(f"/api/books/{bid}/chapters", headers=h, json={"chapters": None}).json()
        assert [x["title"] for x in page["chapters"]] == ["Start", "Middle"]   # the file's own now


def test_merge_into_one_m4b_keeps_the_book(monkeypatch):
    no_matching(monkeypatch)
    parts_book(3, ".mp3")
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        b = book_named(c, h, "Columbus Day")
        c.put(f"/api/books/{b['id']}/progress", headers=h, json={"position_s": 3})
        assert c.get(f"/api/books/{b['id']}/merge", headers=h).json()["can"] is True
        assert c.post(f"/api/books/{b['id']}/merge", headers=h).status_code == 202
        end = time.monotonic() + 60
        while c.get(f"/api/books/{b['id']}/merge", headers=h).json()["state"] == "running" and time.monotonic() < end:
            time.sleep(0.3)
        st = c.get(f"/api/books/{b['id']}/merge", headers=h).json()
        assert st["state"] == "done", st
        folder = store_dir() / "Craig Alanson" / "Columbus Day"
        assert [p.name for p in folder.iterdir()] == ["Columbus Day.m4b"]
        m = mutagen.File(folder / "Columbus Day.m4b")
        assert [ch.title for ch in m.chapters] == ["Part 1", "Part 2", "Part 3"] or len(m.chapters) == 3
        page = c.get(f"/api/books/{b['id']}", headers=h).json()       # same id, your place kept
        assert len(page["files"]) == 1 and page["book"]["position_s"] == 3
        assert st["can"] is False and "one file" in st["why_not"]
        assert books.row(b["id"]) is not None


def test_merge_leaves_files_that_were_turned_off_out(monkeypatch):
    """Review 1 Dec 2026: a turned-off file isn't merged, stays in the folder and stays out of the book."""
    no_matching(monkeypatch)
    parts_book(3, ".mp3")
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        b = book_named(c, h, "Columbus Day")
        rel = {f["name"]: f["relpath"] for f in c.get(f"/api/books/{b['id']}/files", headers=h).json()}
        c.put(f"/api/books/{b['id']}/files", headers=h, json={"order": [], "off": [rel["Part 03.mp3"]]})
        assert c.post(f"/api/books/{b['id']}/merge", headers=h).status_code == 202
        end = time.monotonic() + 60
        while c.get(f"/api/books/{b['id']}/merge", headers=h).json()["state"] == "running" and time.monotonic() < end:
            time.sleep(0.3)
        assert c.get(f"/api/books/{b['id']}/merge", headers=h).json()["state"] == "done"
        folder = store_dir() / "Craig Alanson" / "Columbus Day"
        assert sorted(p.name for p in folder.iterdir()) == ["Columbus Day.m4b", "Part 03.mp3"]
        c.post("/api/books/scan", headers=h)
        page = c.get(f"/api/books/{b['id']}", headers=h).json()
        assert len(page["files"]) == 1
