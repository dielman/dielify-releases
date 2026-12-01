"""Audiobooks on the drive twice (Josh, 2 Dec 2026): found, the tidy copy suggested, the other moved out (Recycle Bin
on Windows; here a pretend bin), and everyone's place, bookmarks and shelves carried over to the copy that stays."""

import pytest

from dielify import bookdupes
from test_api import login, make_client, setup  # noqa: F401
from test_books import no_matching, store_dir, tone  # noqa: F401
from test_kids_accounts import add_kid, josh_is_the_pc_profile  # noqa: F401


@pytest.fixture
def binned(monkeypatch):
    gone = []

    def fake_recycle(paths):
        import shutil
        for p in paths:
            gone.append(p.name)
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    monkeypatch.setattr(bookdupes, "recycle", fake_recycle)
    return gone


@pytest.fixture
def doubled():
    root = store_dir()
    tags = {"album": "The Gate of the Feral Gods", "artist": "Matt Dinniman"}
    tone(root / "DL" / "The Gate of the Feral Gods, Book 4.m4b", 6, tags)                                      # loose copy
    tone(root / "DL" / "Something Else.m4b", 4, {"album": "Something Else", "artist": "Another"})              # (stays)
    tone(root / "Matt Dinniman" / "Dungeon Crawler Carl" / "The Gate of the Feral Gods" / "Book 4.m4b", 6, tags)  # tidy copy
    tone(root / "James Corey" / "Leviathan Wakes A" / "a.m4b", 60, {"album": "Leviathan Wakes", "artist": "James Corey"})
    tone(root / "James Corey" / "Leviathan Wakes B" / "b.m4b", 68, {"album": "Leviathan Wakes", "artist": "James Corey"})
    tone(root / "Someone" / "Only Once" / "x.m4b", 3, {"album": "Only Once", "artist": "Someone"})
    return root


def test_finds_copies_and_editions_and_removes_a_copy(monkeypatch, doubled, binned, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)
        c.post("/api/books/scan", headers=h)
        d = c.get("/api/books/duplicates", headers=h).json()
        kinds = [(g["kind"], g["title"]) for g in d["groups"]]
        assert kinds == [("copies", "The Gate of the Feral Gods"), ("editions", "Leviathan Wakes")]
        gate = d["groups"][0]
        keep = next(x for x in gate["copies"] if x["id"] == gate["keep"])
        loose = next(x for x in gate["copies"] if x["id"] != gate["keep"])
        assert keep["relpath"].startswith("Matt Dinniman/") and loose["relpath"].startswith("DL")    # the tidy one stays
        assert d["can_free"] == loose["size"] > 0 and d["groups"][1]["extra_bytes"] == 0             # editions: never suggested
        assert c.get("/api/books/duplicates", headers=kid).status_code == 403

        # Josh listened to the loose copy and bookmarked it; Emma had it on her shelf
        c.put(f"/api/books/{loose['id']}/progress", headers=h, json={"position_s": 3})
        c.post(f"/api/books/{loose['id']}/bookmarks", headers=h, json={"position_s": 2, "note": "good bit"})
        c.put(f"/api/books/{loose['id']}/shelf", headers=h, json={"people": ["josh", "emma"]})
        d = c.get("/api/books/duplicates", headers=h).json()
        assert d["groups"][0]["keep"] == loose["id"]   # someone's listening there: that copy is suggested now
        r = c.post("/api/books/duplicates/remove", headers=h, json={"keep": keep["id"], "remove": [loose["id"]]}).json()
        assert r["removed"] == 1 and r["freed"] == loose["size"]
        assert binned == ["The Gate of the Feral Gods, Book 4.m4b"]
        assert [p.name for p in (doubled / "DL").iterdir()] == ["Something Else.m4b"]   # nothing else touched
        page = c.get(f"/api/books/{keep['id']}", headers=h).json()
        assert page["book"]["position_s"] == 3 and [b["note"] for b in page["bookmarks"]] == ["good bit"]
        assert keep["id"] in [b["id"] for b in c.get("/api/books", headers=kid).json()["books"]]
        assert c.get(f"/api/books/{loose['id']}", headers=h).status_code == 404
        assert c.get("/api/books/duplicates", headers=h).json()["groups"][0]["kind"] == "editions"
        # a different book can't be "removed as a copy" of another
        lev = c.get("/api/books/duplicates", headers=h).json()["groups"][0]["copies"]
        other = next(b["id"] for b in c.get("/api/books", headers=h).json()["books"] if b["title"] == "Only Once")
        assert c.post("/api/books/duplicates/remove", headers=h, json={"keep": lev[0]["id"], "remove": [other]}).status_code == 400


def test_a_series_named_alike_is_not_editions_and_gets_its_own_titles(monkeypatch, binned):  # noqa: F811
    """Josh, 2 Dec: seven Narnia radio dramas, all tagged album "Chronicles of Narnia (Audio Drama)", came out as one
    title and the duplicate review called them editions of each other."""
    no_matching(monkeypatch)
    root = store_dir()
    folder = root / "Focus on the Family Radio Theatre" / "Narnia (Radio Theatre)"
    for n, t, secs in ((1, "The Magician's Nephew", 5), (2, "The Lion, the Witch and the Wardrobe", 6), (3, "The Horse and His Boy", 8)):
        tone(folder / f"C.o.N. {n} - {t}.m4b", secs, {"album": "Chronicles of Narnia (Audio Drama)", "title": f"CoN{n} - {t}",
                                                   "artist": "Focus on the Family Radio Theatre", "track": str(n)})
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        got = sorted((b["title"], b["series"][0]["name"], b["series"][0]["seq"]) for b in c.get("/api/books", headers=h).json()["books"])
        assert got == [("The Horse and His Boy", "Chronicles of Narnia (Audio Drama)", "3"),
                       ("The Lion, the Witch and the Wardrobe", "Chronicles of Narnia (Audio Drama)", "2"),
                       ("The Magician's Nephew", "Chronicles of Narnia (Audio Drama)", "1")]
        assert c.get("/api/books/duplicates", headers=h).json()["groups"] == []


def test_collection_folder_names(monkeypatch):  # noqa: F811
    """Josh's kids' collection (2 Dec): "Author (Year) Title (Reader)" folders inside a generic "Audio" folder, and
    book folders that all carry one collection album tag."""
    no_matching(monkeypatch)
    root = store_dir()
    hp = root / "Kids" / "Harry Potter - Full Cast" / "Audio"
    for y, t in ((1997, "Harry Potter and the Philosopher's Stone"), (1998, "Harry Potter and the Chamber of Secrets")):
        tone(hp / f"J.K. Rowling ({y}) {t} (Various Artists)" / "01.mp3", 2, {"title": "Chapter 1"})
        tone(hp / f"J.K. Rowling ({y}) {t} (Various Artists)" / "02.mp3", 2, {"title": "Chapter 2"})
    ft = root / "Kids" / "The Magic Faraway Tree by Enid Blyton"
    tone(ft / "1. Enid Blyton - The Enchanted Wood" / "a.m4b", 3, {"album": "Audible Children's Collection", "artist": "Enid Blyton"})
    tone(ft / "2. Enid Blyton - The Magic Faraway Tree" / "a.m4b", 4, {"album": "Audible Children's Collection", "artist": "Enid Blyton"})
    tone(ft / "3. The Folk of the Faraway Tree mp3" / "a.mp3", 5, {"title": "Part 1"})
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        got = {b["title"]: (b["authors"], [(s["name"], s["seq"]) for s in b["series"]], b.get("narrators"))
               for b in c.get("/api/books", headers=h).json()["books"]}
        assert got["Harry Potter and the Philosopher's Stone"][0] == ["J.K. Rowling"]
        assert got["Harry Potter and the Philosopher's Stone"][1] == []                     # "Audio" isn't a series
        assert got["The Enchanted Wood"][1] == [("The Magic Faraway Tree by Enid Blyton", "1")]
        assert got["The Magic Faraway Tree"][1] == [("The Magic Faraway Tree by Enid Blyton", "2")]
        assert "The Folk of the Faraway Tree" in got                                        # no trailing "mp3"
        assert "Audible Children's Collection" not in got
