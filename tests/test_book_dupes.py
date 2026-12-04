"""Audiobooks on the drive twice (Josh, 2 Dec 2026): found, the tidy copy suggested, the other moved out (Recycle Bin
on Windows; here a pretend bin), and everyone's place, bookmarks and shelves carried over to the copy that stays."""

import json

import pytest

from dielify import bookdupes, books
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
        assert got["The Enchanted Wood"][1] == [("The Magic Faraway Tree", "1")]
        assert got["The Magic Faraway Tree"][1] == [("The Magic Faraway Tree", "2")]
        assert "The Folk of the Faraway Tree" in got                                        # no trailing "mp3"
        assert got["The Folk of the Faraway Tree"][0] == ["Enid Blyton"]                    # "... by Enid Blyton" folder
        assert "Audible Children's Collection" not in got


def test_matching_looks_at_narrators_series_and_leaves_out_junk():
    """2 Dec 2026: length alone picked Stephen Fry's reading for a full-cast Harry Potter; summaries came up as
    results; book 4 of a series could be taken for book 5."""
    from dielify import bookmatch

    def c(key, title, mins, narrators, series=None):
        return {"source": "Audible (AU)", "key": key, "title": title, "subtitle": None, "authors": ["J.K. Rowling"],
                "narrators": narrators, "series": series or [], "asin": key.split(":")[-1], "duration_s": mins * 60}
    mine = {"title": "Harry Potter and the Philosopher's Stone", "authors": ["J.K. Rowling"], "narrators": ["Various Artists"]}
    out = bookmatch.score([c("audible:au:FRY", "Harry Potter and the Philosopher's Stone", 505, ["Stephen Fry"]),
                           c("audible:au:CAST", "Harry Potter and the Philosopher's Stone", 521,
                             ["Hugh Laurie", "Matthew Macfadyen", "Riz Ahmed", "Michelle Gomez"])],
                          mine, 510 * 60, hint="Harry Potter - Full Cast Audio Editions/J.K. Rowling (1997) ...")
    assert out[0]["key"] == "audible:au:CAST" and out[0]["checks"]["narrators"] == "ok"
    assert out[1]["checks"]["narrators"] == "off"
    assert bookmatch.clear_winner(out) is None or bookmatch.clear_winner(out)["key"] == "audible:au:CAST"

    # the series number decides between two books of one series of the same length
    mine = {"title": "Gate", "authors": ["Matt Dinniman"], "series": [{"name": "Dungeon Crawler Carl", "seq": "4"}]}
    out = bookmatch.score([c("audible:au:B5", "Gate", 600, [], [{"name": "Dungeon Crawler Carl", "seq": "5"}]),
                           c("audible:au:B4", "Gate", 600, [], [{"name": "Dungeon Crawler Carl", "seq": "4"}])], mine, 600 * 60)
    assert out[0]["key"] == "audible:au:B4" and out[1]["checks"]["series"] == "off"

    # a summary / study guide is never a result
    assert bookmatch._junk({"title": "Harry Potter and the Chamber of Secrets by J.K. Rowling (Book Analysis)"}, "Harry Potter")
    assert not bookmatch._junk({"title": "The Summary of Everything"}, "The Summary of Everything")

    # a length 30 min out is never taken by itself, however good the title
    mine = {"title": "Spell or High Water", "authors": ["Scott Meyer"]}
    out = bookmatch.score([c("audible:au:X", "Spell or High Water", 600, [])], {**mine}, 630 * 60)
    out[0]["authors"] = ["Scott Meyer"]
    assert out[0]["checks"]["length"] == "near" and bookmatch.clear_winner(out) is None


def test_review_list_confirm_and_rebuild(monkeypatch, josh_is_the_pc_profile):  # noqa: F811
    """Settings > Audiobooks > Matching (books to pick, automatic matches worth a look) and Rebuild (2 Dec 2026)."""
    import time
    from dielify import bookmatch
    no_matching(monkeypatch)
    root = store_dir()
    tone(root / "Andy Weir" / "Project Hail Mary" / "a.m4b", 4, {"album": "Project Hail Mary", "artist": "Andy Weir"})
    tone(root / "Scott Meyer" / "Spell or High Water" / "a.m4b", 6, {"album": "Spell or High Water", "artist": "Scott Meyer"})
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)
        c.post("/api/books/scan", headers=h)
        ids = {b["title"]: b["id"] for b in c.get("/api/books", headers=h).json()["books"]}
        phm, spell = ids["Project Hail Mary"], ids["Spell or High Water"]

        def cand(key, title, secs, author):
            return {"source": "Audible (AU)", "key": key, "title": title, "authors": [author], "narrators": [],
                    "series": [], "asin": key.split(":")[-1], "duration_s": secs, "region": "au"}
        # Spell matched by itself long ago to a recording far longer than the files: worth a look
        monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: [cand("audible:au:SPELL", "Spell or High Water", 3000, "Scott Meyer")]
                            if "Spell" in t else [cand("audible:au:P1", "Project Hail Mary", 4, "Andy Weir"),
                                                  cand("audible:au:P2", "Project Hail Mary", 4, "Andy Weir")])
        bookmatch.find(spell)
        bookmatch.apply(spell, "audible:au:SPELL", None, state="auto")
        r0 = books.row(spell)   # matched before 1.1.8 (whole recording taken): no "book only" mark
        ch = json.loads(r0["chosen"]); ch["matched"].pop("book_only", None); books.set_chosen(spell, ch, "auto")
        bookmatch.match_pending()
        r = c.get("/api/books/matching", headers=h).json()
        assert [x["title"] for x in r["needs"]] == ["Project Hail Mary"]          # two equal results: you pick
        assert [x["title"] for x in r["check"]] == ["Spell or High Water"] and "longer" in r["check"][0]["doubts"][0]
        assert c.get("/api/books/matching", headers=kid).status_code == 403
        # a book nothing looks like is asked about too ("don't just abandon it"), and a new title finds it
        tone(root / "Home recordings" / "Grandpa's stories" / "a.m4b", 5, {"album": "Grandpa's stories"})
        c.post("/api/books/scan", headers=h)
        lost = next(b["id"] for b in c.get("/api/books", headers=h).json()["books"] if b["title"] == "Grandpa's stories")
        bookmatch.match_pending()
        assert books.row(lost)["match_state"] == "nomatch"
        assert lost in [x["id"] for x in c.get("/api/books/matching", headers=h).json()["needs"]]
        assert c.get("/api/books", headers=h).json()["needs_match"] == 2
        before = bookmatch.search_providers
        monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: [cand("audible:au:G1", "Tales from the Hill", 5, "Grandpa")]
                            if "Tales" in t else before(t, a))
        got = c.post(f"/api/books/{lost}/match/search", headers=h, json={"title": "Tales from the Hill"}).json()
        assert got["candidates"][0]["key"] == "audible:au:G1"
        c.post(f"/api/books/{lost}/match", headers=h, json={"key": "audible:au:G1"})
        assert lost not in [x["id"] for x in c.get("/api/books/matching", headers=h).json()["needs"]]
        monkeypatch.setattr(bookmatch, "search_providers", before)
        m = c.get(f"/api/books/{spell}/match", headers=h).json()
        assert m["yours"]["title"] == "Spell or High Water" and m["matched_key"] == "audible:au:SPELL" and m["doubts"]
        assert m["candidates"][0]["checks"]["length"] == "off"
        c.post(f"/api/books/{spell}/match/confirm", headers=h)                    # "It's right"
        assert c.get("/api/books/matching", headers=h).json()["check"] == []

        # Rebuild: everything read and matched again; who it's for and places stay; hand picks stay if asked
        c.put(f"/api/books/{phm}/shelf", headers=h, json={"people": ["josh", "emma"]})
        c.put(f"/api/books/{phm}/progress", headers=h, json={"position_s": 2})
        c.post(f"/api/books/{phm}/match", headers=h, json={"key": "audible:au:P1"})   # a hand pick
        st = c.post("/api/books/rebuild", headers=h, json={"keep_picks": True}).json()
        assert st["total"] == 0          # both are hand picks (Spell was confirmed): kept, nothing to match again
        for _ in range(100):
            st = c.get("/api/books/rebuild", headers=h).json()
            if not st["running"]:
                break
            time.sleep(0.1)
        assert st["message"] == "Done"
        page = c.get(f"/api/books/{phm}", headers=h).json()
        assert page["book"]["match_state"] == "picked" and page["book"]["position_s"] == 2
        assert phm in [b["id"] for b in c.get("/api/books", headers=kid).json()["books"]]
        c.post("/api/books/rebuild", headers=h, json={"keep_picks": False})
        for _ in range(100):
            if not c.get("/api/books/rebuild", headers=h).json()["running"]:
                break
            time.sleep(0.1)
        assert c.get(f"/api/books/{phm}", headers=h).json()["book"]["match_state"] == "needs"   # asked again
        assert c.get(f"/api/books/{phm}", headers=h).json()["book"]["position_s"] == 2


def test_where_a_book_sits_never_decides_its_match(monkeypatch):  # noqa: F811
    """Josh, 2 Dec 2026: "I should not need to worry about folder structure for matching to work". The same book,
    put under unrelated folders, gets the same match; a company in the album-artist tag isn't the author."""
    from dielify import bookmatch, books
    root = store_dir()
    tone(root / "Focus on the Family Radio Theatre" / "Narnia" / "Kids stuff" / "Folk.mp3", 6, {"title": "The Folk of the Faraway Tree"})
    tone(root / "Folk2.mp3", 6, {"title": "The Folk of the Faraway Tree"})
    tone(root / "Some Folder" / "CoN1.m4b", 5, {"title": "CoN1 - The Magician's Nephew", "album": "Narnia",
                                                "artist": "C.S. Lewis", "albumartist": "Focus on the Family Radio Theatre",
                                                "composer": "C.S. Lewis"})
    no_matching(monkeypatch)
    books.scan("josh")
    with books.connect() as conn:
        found = [dict(r) for r in conn.execute("SELECT * FROM books")]
    pick = lambda start: next(r for r in found if r["relpath"].startswith(start))  # noqa: E731
    rows = {k: pick(k) for k in ("Focus on the Family Radio Theatre", "Folk2", "Some Folder")}
    deep = books.details(rows["Focus on the Family Radio Theatre"])
    assert set(deep.get("_guessed") or []) >= {"series"}
    assert deep["authors"] == []                       # a company folder is no one's name
    con = books.details(rows["Some Folder"])
    assert con["authors"] == ["C.S. Lewis"] and con["narrators"] == []
    result = {"key": "audible:AU:B0FOLK", "source": "Audible (AU)", "title": "The Folk of the Faraway Tree",
              "authors": ["Enid Blyton"], "narrators": ["Kate Winslet"], "duration_s": 6.0, "series": []}
    for rel in ("Focus on the Family Radio Theatre", "Folk2"):
        d = books.details(rows[rel])
        got = bookmatch.score([result], d, rows[rel]["duration_s"], "")
        assert got[0]["checks"]["author"] in ("?", "ok") and got[0]["checks"]["series"] != "off", rel
        assert bookmatch.clear_winner(got), (rel, d.get("title"), got)


def test_nothing_close_is_still_asked_about():
    """A book nothing looks like (Josh, 2 Dec: "If you can't find a book, ask ... don't just abandon it"): "nomatch",
    which is put to a parent with a search, never quietly given up on."""
    from dielify import bookmatch
    far = [{"key": "a", "title": "The Magician's Nephew", "score": 0.0,
            "checks": {"title": "ok", "author": "ok", "length": "off", "narrators": "off", "series": "?"}}]
    assert bookmatch.state_after(far) == "nomatch"
    near = [{"key": "a", "title": "The Magician's Nephew", "score": 0.7,
             "checks": {"title": "ok", "author": "ok", "length": "near", "narrators": "?", "series": "?"}}]
    assert bookmatch.state_after(near) == "needs"
