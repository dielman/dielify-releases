"""Audiobooks step 4 (1.2): the household. Parents see every book in the household and can add one to their books;
anyone can take a book out of their books; files aren't deleted while someone else has the book; a kid's import
tells the parents; parents see a kid's book listening when the kid's controls allow stats."""

from dielify import booklog
from test_api import login, make_client, setup  # noqa: F401
from test_books import library, no_matching, tone  # noqa: F401
from test_kids_accounts import add_kid, controls, desk, josh_is_the_pc_profile  # noqa: F401


def test_household_books_mine_and_deleting(monkeypatch, library, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)
        c.post("/api/books/scan", headers=h)
        ids = {b["title"]: b["id"] for b in c.get("/api/books", headers=h).json()["books"]}
        phm = ids["Project Hail Mary"]
        assert c.get("/api/books/household", headers=h).json() == []          # everything is Josh's (the scan)
        # share with Emma, then Josh takes it out of his books: the files stay, Emma keeps it
        c.put(f"/api/books/{phm}/shelf", headers=h, json={"people": ["josh", "emma"]})
        assert c.get(f"/api/books/{phm}", headers=h).json()["others"] == ["emma"]
        page = c.delete(f"/api/books/{phm}/mine", headers=h).json()
        assert page["on_my_shelf"] is False
        assert "Project Hail Mary" not in [b["title"] for b in c.get("/api/books", headers=h).json()["books"]]
        house = c.get("/api/books/household", headers=h).json()
        assert [(x["book"]["title"], x["people"]) for x in house] == [("Project Hail Mary", ["emma"])]
        assert c.get(f"/api/books/{phm}", headers=kid).status_code == 200
        # a kid can't see the household or take books; a parent can
        assert c.get("/api/books/household", headers=kid).json() == []
        assert c.put(f"/api/books/{ids['Side Story']}/mine", headers=kid).status_code == 404
        assert c.put(f"/api/books/{phm}/mine", headers=h).json()["on_my_shelf"] is True
        # deleting: not while Emma has it, unless a parent says everyone
        r = c.delete(f"/api/books/{phm}", headers=h)
        assert r.status_code == 409 and r.json()["people"] == ["emma"]
        assert c.delete(f"/api/books/{phm}", headers=h, params={"everyone": "true"}).status_code == 204
        assert c.get(f"/api/books/{phm}", headers=kid).status_code == 404
        # removing a book from your books keeps your place, for if you add it again
        side = ids["Side Story"]
        c.put(f"/api/books/{side}/progress", headers=h, json={"position_s": 2})
        c.delete(f"/api/books/{side}/mine", headers=h)
        assert c.put(f"/api/books/{side}/mine", headers=h).json()["book"]["position_s"] == 2


def test_a_kids_import_tells_the_parents_and_their_stats(monkeypatch, tmp_path, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)
        iid = c.post("/api/books/imports", headers=kid).json()["id"]
        f = tone(tmp_path / "Kid Book.m4b", 3, {"album": "Kid Book", "artist": "Someone"})
        c.put(f"/api/books/imports/{iid}/files", params={"path": f.name}, headers=kid, content=f.read_bytes())
        bid = c.post(f"/api/books/imports/{iid}/finish", headers=kid).json()["books"][0]["book"]["id"]
        notes = c.get("/api/notifications", headers=h).json()
        items = notes.get("notifications", notes) if isinstance(notes, dict) else notes
        assert any("emma added an audiobook" == n["title"] for n in items)
        kid_notes = c.get("/api/notifications", headers=kid).json()
        kid_items = kid_notes.get("notifications", kid_notes) if isinstance(kid_notes, dict) else kid_notes
        assert not any(n["title"].endswith("added an audiobook") for n in kid_items)
        assert [x["book"]["title"] for x in c.get("/api/books/household", headers=h).json()] == ["Kid Book"]
        # her listening, for a parent (stats are visible by default)
        booklog.note_listening("emma", bid, 90, 3, "Emma's phone")
        st = c.get("/api/desktop/people/emma/book-stats", headers=desk(c)).json()
        assert st["total_s"] == 90 and st["books"] == [{"title": "Kid Book", "seconds": 90}]
        controls(c, parent_sees_stats=False)
        assert c.get("/api/desktop/people/emma/book-stats", headers=desk(c)).status_code == 403
        # a kid can't delete her own import once a parent has it too
        c.put(f"/api/books/{bid}/mine", headers=h)
        assert c.delete(f"/api/books/{bid}", headers=kid).status_code == 409


def test_the_audiobooks_folder_can_be_changed_and_books_move(monkeypatch, library):  # noqa: F811
    """Josh, 30 Nov: "pc doesn't have a location for audiobooks". Settings > Audiobooks folder: Dielify looks in the
    new folder; your files are never moved (they may be another app's, e.g. Libation's); never inside the music
    folder."""
    from pathlib import Path

    from dielify import auth, books
    from dielify import settings as settings_mod
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        d = {"Authorization": f"Bearer {auth.enable_desktop_token()}"}
        cfg = settings_mod.load()
        assert c.get("/api/desktop/status", headers=d).json()["books_root"].endswith("Dielify Audiobooks")
        before = {x["title"]: x["id"] for x in c.get("/api/books", headers=h).json()["books"]}
        new = Path(cfg.library_root).parent / "Elsewhere" / "Books"
        import shutil
        shutil.copytree(library, new)                                           # your books are there already
        r = c.put("/api/desktop/settings", headers=d, json={"books_root": str(new)})
        assert r.status_code == 200, r.text
        assert (library / "Andy Weir" / "Project Hail Mary.m4b").is_file()     # the old folder isn't touched
        after = {x["title"]: x["id"] for x in c.get("/api/books", headers=h).json()["books"]}
        assert after == before                                                   # same books, same ids
        assert books.file_path(after["Project Hail Mary"], 0) == new / "Andy Weir" / "Project Hail Mary.m4b"
        r = c.put("/api/desktop/settings", headers=d, json={"books_root": str(Path(cfg.library_root) / "books")})
        assert r.status_code == 400
