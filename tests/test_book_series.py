"""Series from everywhere a book has one (Josh, 1 Dec 2026: "everyone else can do series, you can too"): the title
and subtitle tags, Libation's file names, "Author - Series 01 - Title", Audiobookshelf's metadata.json; all-digit
ASINs go to Audible; Audible's catalogue fills a series Audnexus lacks; series group whatever their spelling."""

import json

import pytest

from dielify import bookmatch, books
from test_api import login, make_client, setup  # noqa: F401
from test_books import no_matching, store_dir, tone


@pytest.mark.parametrize("text, title, series", [
    ("Babylon's Ashes: The Expanse, Book 6 (Unabridged)", "Babylon's Ashes", ("The Expanse", "6")),
    ("A Storm of Swords: Book 3 of A Song of Ice and Fire (Unabridged)", "A Storm of Swords", ("A Song of Ice and Fire", "3")),
    ("Armageddon_ Expeditionary Force, Book 8 [1774241285]", "Armageddon", ("Expeditionary Force", "8")),
    ("Primal Override - Confessions of a Trash Droid, Book 4 [B0G99MHP68]", "Primal Override", ("Confessions of a Trash Droid", "4")),
    ("Not Till We Are Lost꞉ Bobiverse, Book 5", "Not Till We Are Lost", ("Bobiverse", "5")),
    ("Live Free or Die: Troy Rising, Book One", "Live Free or Die", ("Troy Rising", "1")),
    ("Aftermath: Star Wars (Unabridged)", "Aftermath: Star Wars", None),
    ("Crown of Midnight: A Throne of Glass Novel", "Crown of Midnight: A Throne of Glass Novel", None),
    ("Catch-22: 50th Anniversary Edition", "Catch-22: 50th Anniversary Edition", None),
])
def test_titles(text, title, series):
    got_title, got = books.split_title_series(text)
    assert got_title == title
    assert (got and (got["name"], got["seq"])) == (series or None)


def test_file_names():
    assert books.series_from_name("Nathan Hystad - Link 01 - Ethos") == ("Ethos", {"name": "Link", "seq": "1"})
    assert books.series_from_name("Michael Cheney-Confessions of a Trash Droid 3-Sector Zero")[1] == \
        {"name": "Confessions of a Trash Droid", "seq": "3"}
    assert books.series_from_name("Area 7 - Something")[1] is None          # no author in front: not a series
    assert books.series_only("Expeditionary Force, Book 8") == {"name": "Expeditionary Force", "seq": "8"}
    assert books.series_only("A Novel") is None


def test_libation_folders_downloads_and_audiobookshelf(monkeypatch):
    no_matching(monkeypatch)
    root = store_dir()
    tone(root / "Armageddon [1774241285]" / "Armageddon_ Expeditionary Force, Book 8 [1774241285].m4b", 2,
         {"album": "Armageddon: Expeditionary Force, Book 8 (Unabridged)", "artist": "Craig Alanson"})
    tone(root / "DL" / "The Butcher's Masquerade, Book 5.m4b", 2,
         {"album": "The Butcher's Masquerade: Dungeon Crawler Carl, Book 5", "artist": "Matt Dinniman"})
    tone(root / "DL" / "The Gate of the Feral Gods, Book 4.m4b", 2, {"album": "The Gate of the Feral Gods: Dungeon Crawler Carl, Book 4"})
    bob = root / "Bobiverse 2"
    tone(bob / "2 For We Are Many.mp3", 2, {"title": "2 For We Are Many"})
    (bob / "metadata.json").write_text(json.dumps({"title": "For We Are Many: Bobiverse, Book 2", "authors": ["Dennis E. Taylor"],
                                                   "series": ["Bobiverse #2"], "asin": "B01N6XUKV9"}), encoding="utf-8")
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        got = {b["title"]: b for b in c.get("/api/books", headers=h).json()["books"]}
        assert set(got) == {"Armageddon", "The Butcher's Masquerade", "The Gate of the Feral Gods", "For We Are Many"}
        assert got["Armageddon"]["series"] == [{"name": "Expeditionary Force", "seq": "8"}]
        assert got["The Butcher's Masquerade"]["series"] == [{"name": "Dungeon Crawler Carl", "seq": "5"}]
        assert got["The Gate of the Feral Gods"]["authors"] == []          # "DL" isn't an author
        assert got["For We Are Many"]["series"] == [{"name": "Bobiverse", "seq": "2"}]
        assert got["For We Are Many"]["authors"] == ["Dennis E. Taylor"]
        shelf = c.get("/api/books", headers=h).json()
        assert [(s["name"], s["books"]) for s in shelf["series"]] == [("Bobiverse", 1), ("Dungeon Crawler Carl", 2), ("Expeditionary Force", 1)]
        page = c.get("/api/books/series", headers=h, params={"name": "Dungeon Crawler Carl"}).json()
        assert [b["title"] for b in page["books"]] == ["The Gate of the Feral Gods", "The Butcher's Masquerade"]


def test_series_spelt_differently_are_one(monkeypatch):
    no_matching(monkeypatch)
    root = store_dir()
    tone(root / "MC" / "Remote Command.m4b", 2, {"album": "Remote Command: Confessions of a Trash Droid, Book 5", "artist": "Michael Cheney"})
    tone(root / "MC" / "Fallout Zone.m4b", 2, {"album": "Fallout Zone: Confessions of A Trash Droid, Book 6", "artist": "Michael Cheney"})
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        ser = c.get("/api/books", headers=h).json()["series"]
        assert [(s["name"], s["books"]) for s in ser] == [("Confessions of a Trash Droid", 2)]


def test_all_digit_asins_go_to_audible_and_its_catalogue_fills_the_series(monkeypatch):
    asked = []

    def fake_get(url, params=None):
        asked.append(url)
        if "audnex.us/books/1774241285" in url:
            return {"asin": "1774241285", "title": "Armageddon", "authors": [{"name": "Craig Alanson"}],
                    "seriesPrimary": {"name": "Expeditionary Force", "position": "8"}}
        if "audnex.us/books/B00FEZH09K" in url:
            return {"asin": "B00FEZH09K", "title": "Hitchhiker's Guide to the Galaxy", "authors": [{"name": "Douglas Adams"}]}
        if "audible.com.au/1.0/catalog/products/B00FEZH09K" in url:
            return {"product": {"series": [{"title": "Hitchhiker's Guide", "sequence": "1"}]}}
        return {}
    monkeypatch.setattr(bookmatch, "_get", fake_get)
    monkeypatch.setattr(bookmatch, "openlibrary_search", lambda *a, **k: pytest.fail("an ASIN Audible knows isn't an ISBN"))
    c = bookmatch.lookup_id("1774241285")[0]
    assert c["source"] == "Audible (AU)" and c["series"] == [{"name": "Expeditionary Force", "seq": "8"}] and c["exact"]
    c = bookmatch.lookup_id("B00FEZH09K")[0]
    assert c["series"] == [{"name": "Hitchhiker's Guide", "seq": "1"}]


def test_a_real_isbn_still_goes_to_open_library(monkeypatch):
    monkeypatch.setattr(bookmatch, "_get", lambda url, params=None: {})
    monkeypatch.setattr(bookmatch, "openlibrary_search", lambda t, a, isbn=None: [{"source": "Open Library", "key": f"ol:{isbn}"}])
    assert bookmatch.lookup_id("0-553-38016-8")[0]["key"] == "ol:0553380168"


def test_search_uses_the_title_without_its_series(monkeypatch):
    seen = []
    monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: seen.append(t) or [])
    no_matching(monkeypatch)
    tone(store_dir() / "DL" / "Carl.m4b", 2, {"album": "Carl's Doomsday Scenario: Dungeon Crawler Carl, Book 2", "artist": "Matt Dinniman"})
    books.scan("josh")
    monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: seen.append(t) or [])   # after no_matching's own
    bookmatch.find(books.book_id("josh", "DL"))   # one file in a folder: the folder is the book
    assert seen[0] == "Carl's Doomsday Scenario"   # then its other names (file / folder) when nothing came up


def test_everything_is_matched_in_one_go_and_old_matches_are_redone(monkeypatch):
    from dielify import settings as settings_mod
    from dielify.library import connect
    root = store_dir()
    for i in range(2):
        tone(root / f"Book {i} [17742412{i:02d}]" / "x.m4b", 1, {"album": f"Book {i}"})
    no_matching(monkeypatch)
    books.scan("josh")
    with connect() as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM books ORDER BY relpath")]
    with connect() as conn:   # a book wrongly matched through Open Library (all-digit ASIN taken for an ISBN)
        conn.execute("UPDATE books SET match_state = 'auto', chosen = ? WHERE id = ?",
                     (json.dumps({"matched": {"source": "Open Library"}, "title": "Wrong", "files_off": []}), ids[0]))
        conn.execute("UPDATE books SET match_state = 'needs' WHERE id = ?", (ids[1],))
    assert bookmatch.rematch_once() == 2 and bookmatch.rematch_once() == 0
    assert settings_mod.load().books_rematch_v == bookmatch.REMATCH_V
    with connect() as conn:
        states = dict(conn.execute("SELECT id, match_state FROM books").fetchall())
    assert states[ids[0]] == "none" and states[ids[1]] == "none"
    assert "Wrong" not in books.row(ids[0])["chosen"]
    # the matcher keeps going until every waiting book was tried (not 20 every 6 hours)
    calls = []
    monkeypatch.setattr(bookmatch, "match_pending", lambda limit=20: (calls.append(1), 20 if len(calls) < 3 else 5)[1])
    assert bookmatch.Matcher().match_pending() == 45 and len(calls) == 3


def test_re_releases_and_merged_series_are_one(monkeypatch):
    """Josh, 2 Dec 2026: Audible re-releases books (Old Man's War: 2007, 2017, 2025 "Book 1"...) and spells the series
    two ways; he owns them all. One series, nothing he has listed as missing; a hand merge for the rest."""
    from dielify import bookseries
    no_matching(monkeypatch)
    root = store_dir()
    for n, (t, q) in enumerate((("Old Man's War", "Old Man's War"), ("The Ghost Brigades", "Old Man’s War"),
                                ("The Last Colony", "The Old Man's War Series"))):
        tone(root / "John Scalzi" / t / "a.m4b", 3, {"album": t, "artist": "John Scalzi"})
        tone(root / "John Scalzi" / "Starship" / "a.m4b", 3, {"album": "Starship Unrelated", "artist": "John Scalzi"})
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        ids = {b["title"]: b["id"] for b in c.get("/api/books", headers=h).json()["books"]}
        for n, (t, q) in enumerate((("Old Man's War", "Old Man's War"), ("The Ghost Brigades", "Old Man’s War"),
                                    ("The Last Colony", "The Old Man's War Series"))):
            books.edit(ids[t], {"series": [{"name": q, "seq": str(n + 1)}]})
        books.edit(ids["Starship Unrelated"], {"series": [{"name": "Colonial Union Re-release", "seq": "4"}]})
        cat = [{"asin": a, "seq": q, "title": t, "authors": ["John Scalzi"], "released": r, "cover": None, "link": None}
               for a, q, t, r in (("A1", "1", "Old Man's War", "2007-10-02"), ("A1b", "1", "Old Man's War: Book 1", "2025-01-10"),
                                  ("A1c", "1", "Old Man's War (Unabridged)", "2200-01-01"),
                                  ("A2b", "2", "The Ghost Brigades: Old Man's War Book 2", "2025-11-28"),
                                  ("A3", "3", "The Last Colony", "2008-10-13"), ("A4", "4", "Zoe's Tale", "2008-09-10"),
                                  ("A45", "4.5", "The Sagan Diary", "2008-04-21"))]
        monkeypatch.setattr(bookseries, "members", lambda name, asins: cat)
        names = [x["name"] for x in c.get("/api/books", headers=h).json()["series"]]
        assert len([n for n in names if books.series_key(n) == "old mans war"]) == 1      # one series, three spellings
        p = c.get("/api/books/series", headers=h, params={"name": "Old Man's War"}).json()
        assert [b["title"] for b in p["books"]] == ["Old Man's War", "The Ghost Brigades", "The Last Colony"]
        assert [(m["seq"], m["title"]) for m in p["missing"]] == [("4", "Zoe's Tale"), ("4.5", "The Sagan Diary")]
        # a re-release under another series name: merged by hand, its number keeps its place; Unmerge splits it again
        p = c.post("/api/books/series/merge", headers=h, json={"names": ["Colonial Union Re-release"], "into": p["name"]}).json()
        assert [b["title"] for b in p["books"]] == ["Old Man's War", "The Ghost Brigades", "The Last Colony", "Starship Unrelated"]
        assert p["merged"] == ["Colonial Union Re-release"] and [m["seq"] for m in p["missing"]] == ["4.5"]
        assert c.get(f"/api/books/{ids['Starship Unrelated']}", headers=h).json()["book"]["series"][0]["name"] == p["name"]
        p = c.request("DELETE", "/api/books/series/merge", headers=h, params={"name": p["name"]}).json()
        assert len(p["books"]) == 3 and p["merged"] == []


def test_the_book_you_are_up_to():
    """Continue series / Play series start at the book you're in, not the first unfinished (Josh, 3 Dec: book 1 marked
    finished by mistake showed book 2, though he was in book 3)."""
    from dielify.book_api import BookSummary, up_to

    def b(i, pos=0.0, fin=False, at=None):
        return BookSummary.model_construct(id=f"b{i}", title=f"Book {i}", position_s=pos, finished=fin, listened_at=at)

    assert up_to([b(1), b(2), b(3)]).id == "b1"                                   # nothing heard: the first
    assert up_to([b(1, fin=True), b(2), b(3, pos=500, at=10)]).id == "b3"         # part way through 3: 3
    assert up_to([b(1, fin=True), b(2, fin=True), b(3)]).id == "b3"               # after the last finished
    assert up_to([b(1, fin=True), b(2), b(3, fin=True), b(4)]).id == "b4"         # a skipped book doesn't pull back
    assert up_to([b(1, fin=True), b(2), b(3, fin=True)]).id == "b2"               # ... unless it's all that's left
    assert up_to([b(1, pos=9, at=1), b(2, pos=9, at=5)]).id == "b2"               # two started: the last heard
    assert up_to([b(1, fin=True), b(2, fin=True)]) is None
