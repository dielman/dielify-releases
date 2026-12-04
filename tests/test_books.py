"""Audiobooks step 1 (1.2, Josh 30 Nov 2026): the audiobooks folder, scanning, matching with a pick list, import with
"Who is this for?", kids' own imports, your place, series and Play series order."""

import json
import subprocess
from pathlib import Path

import pytest

from dielify import bookmatch, books
from dielify import settings as settings_mod
from test_api import login, make_client, setup  # noqa: F401
from test_kids_accounts import add_kid, controls, josh_is_the_pc_profile  # noqa: F401


def tone(dest: Path, seconds: int, tags: dict | None = None, chapters: list[tuple[int, str]] | None = None) -> Path:
    """A real audio file (FFmpeg): .m4b / .mp3, with tags and chapters."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    meta = dest.parent / (dest.name + ".meta")
    lines = [";FFMETADATA1"] + [f"{k}={v}" for k, v in (tags or {}).items()]
    for i, (start, title) in enumerate(chapters or []):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else seconds
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start * 1000}", f"END={end * 1000}", f"title={title}"]
    meta.write_text("\n".join(lines) + "\n", encoding="utf-8")
    codec = ["-c:a", "aac", "-b:a", "48k", "-f", "mp4"] if dest.suffix in (".m4b", ".m4a") else ["-c:a", "libmp3lame", "-b:a", "48k"]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}",
                    "-i", str(meta), "-map_metadata", "1", "-map_chapters", "1", *codec, str(dest)], check=True)
    meta.unlink()
    return dest


def store_dir() -> Path:
    return books.folder("josh")


@pytest.fixture
def library(tmp_path):
    """Josh's audiobooks folder: an .m4b with chapters, and a series folder of mp3 parts."""
    root = store_dir()
    tone(root / "Andy Weir" / "Project Hail Mary.m4b", 12,
         {"album": "Project Hail Mary", "artist": "Andy Weir", "composer": "Ray Porter"},
         [(0, "Opening Credits"), (4, "Chapter 1"), (8, "Chapter 2")])
    s = root / "Matt Dinniman" / "Dungeon Crawler Carl"
    for n, folder in ((1, "1 - Dungeon Crawler Carl {Jeff Hays}"), (2, "2 - Carl's Doomsday Scenario"),
                      (3, "2.5 - Side Story"), (4, "The Unnumbered One")):
        for part in (1, 2):
            tone(s / folder / f"Part {part:02}.mp3", 3, {"title": f"Part {part}", "track": str(part)})
    (s / "1 - Dungeon Crawler Carl {Jeff Hays}" / "desc.txt").write_text("Carl and his cat.", encoding="utf-8")
    return root


def no_matching(monkeypatch):
    monkeypatch.setattr(bookmatch, "search_providers", lambda title, author: [])
    monkeypatch.setattr(bookmatch, "lookup_id", lambda text: [])


def test_the_folder_is_its_own_and_a_scan_finds_books(monkeypatch, library):
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        cfg = settings_mod.load()
        music = Path(cfg.library_root).resolve()
        assert music not in library.resolve().parents and library.name == "Dielify Audiobooks"
        r = c.post("/api/books/scan", headers=h).json()
        assert r["added"] == 5
        shelf = c.get("/api/books", headers=h).json()
        titles = [b["title"] for b in shelf["books"]]
        assert "Project Hail Mary" in titles and "Dungeon Crawler Carl" in titles
        phm = next(b for b in shelf["books"] if b["title"] == "Project Hail Mary")
        assert phm["authors"] == ["Andy Weir"] and phm["narrators"] == ["Ray Porter"] and 11 < phm["duration_s"] < 13
        page = c.get(f"/api/books/{phm['id']}", headers=h).json()
        assert [ch["title"] for ch in page["chapters"]] == ["Opening Credits", "Chapter 1", "Chapter 2"]
        assert len(page["files"]) == 1 and page["can_edit"]
        dcc = next(b for b in shelf["books"] if b["title"] == "Dungeon Crawler Carl")
        assert dcc["narrators"] == ["Jeff Hays"] and dcc["series"] == [{"name": "Dungeon Crawler Carl", "seq": "1"}]
        dpage = c.get(f"/api/books/{dcc['id']}", headers=h).json()
        assert dpage["description"] == "Carl and his cat." and [f["start_s"] for f in dpage["files"]][0] == 0
        assert [ch["title"] for ch in dpage["chapters"]] == ["Part 1", "Part 2"] and len(dpage["files"]) == 2
        r = c.get(dpage["files"][1]["stream_url"], headers=h)
        assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
        # a series in order: 2.5 between 2 and the unnumbered one last
        ser = c.get("/api/books/series", params={"name": "Dungeon Crawler Carl"}, headers=h).json()
        assert [b["title"] for b in ser["books"]] == ["Dungeon Crawler Carl", "Carl's Doomsday Scenario", "Side Story",
                                                       "The Unnumbered One"]
        assert ser["start_book"] == ser["books"][0]["id"]
        # finishing book 1 moves Play series on to book 2; a place shows in Continue listening
        assert c.put(f"/api/books/{ser['books'][0]['id']}/progress", headers=h, json={"position_s": ser["books"][0]["duration_s"]}).json()["finished"]
        c.put(f"/api/books/{ser['books'][1]['id']}/progress", headers=h, json={"position_s": 2})
        ser = c.get("/api/books/series", params={"name": "dungeon crawler carl"}, headers=h).json()
        assert ser["start_book"] == ser["books"][1]["id"] and ser["books"][0]["finished"]
        assert [b["title"] for b in c.get("/api/books", headers=h).json()["continue_listening"]] == ["Carl's Doomsday Scenario"]
        # files gone from the folder: dropped by the next scan
        import shutil
        shutil.rmtree(library / "Andy Weir")
        assert c.post("/api/books/scan", headers=h).json()["removed"] == 1


def cand(key, title, duration_s, **kw):
    base = {"source": "Audible (AU)", "key": key, "title": title, "subtitle": None, "authors": ["Andy Weir"],
            "narrators": ["Ray Porter"], "series": [], "genres": ["Science Fiction"], "publisher": "Audible Studios",
            "year": "2021", "description": "A lone astronaut.", "isbn": None, "asin": key.split(":")[-1], "region": "au",
            "language": "English", "abridged": False, "explicit": False, "duration_s": duration_s, "cover_url": None}
    return {**base, **kw}


def test_matching_takes_a_clear_winner_and_otherwise_lets_you_pick(monkeypatch, library):
    no_matching(monkeypatch)
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        bid = next(b["id"] for b in c.get("/api/books", headers=h).json()["books"] if b["title"] == "Project Hail Mary")
        # two editions of the same length: not clear, so the person picks
        monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: [
            cand("audible:au:B0AAAAAAA1", "Project Hail Mary", 12),
            cand("audible:au:B0AAAAAAA2", "Project Hail Mary", 12, narrators=["Ray Porter", "A Cast"]),   # same narrator too: nothing tells them apart
            cand("itunes:1", "Project Hail Mary", None, source="Apple Books", asin=None)] if "Hail" in t else [])
        assert bookmatch.match_pending() == 5  # every book in the folder was waiting
        page = c.get(f"/api/books/{bid}", headers=h).json()
        assert page["book"]["match_state"] == "needs"
        assert c.get("/api/books", headers=h).json()["needs_match"] == 5   # 1 to pick + 4 not found: all asked about
        lst = c.get(f"/api/books/{bid}/match", headers=h).json()
        assert [x["key"] for x in lst["candidates"]][:2] == ["audible:au:B0AAAAAAA1", "audible:au:B0AAAAAAA2"]
        assert "same length" in lst["candidates"][0]["reasons"] and lst["candidates"][2]["reasons"] == ["length not known", "same narrator", "same title", "same author"]
        # pick the second, taking only some fields
        page = c.post(f"/api/books/{bid}/match", headers=h, json={"key": "audible:au:B0AAAAAAA2",
                                                                   "fields": ["narrators", "description"]}).json()
        assert page["book"]["narrators"] == ["Ray Porter", "A Cast"] and page["description"] == "A lone astronaut."
        assert page["book"]["title"] == "Project Hail Mary" and page["matched_from"] == "Audible (AU)"
        assert page["book"]["match_state"] == "picked"
        # undo: the file's own details again
        page = c.delete(f"/api/books/{bid}/match", headers=h).json()
        assert page["book"]["narrators"] == ["Ray Porter"] and page["description"] is None
        # search again by ASIN: exact, and chapters only when the lengths match
        monkeypatch.setattr(bookmatch, "lookup_id", lambda text: [cand("audible:au:B0AAAAAAA9", "Project Hail Mary", 12, exact=True)])
        monkeypatch.setattr(bookmatch, "audible_chapters", lambda asin, region: (12.4, [
            {"title": "Opening", "start_s": 0}, {"title": "One", "start_s": 6}]))
        found = c.post(f"/api/books/{bid}/match/search", headers=h, json={"ident": "B0AAAAAAA9"}).json()["candidates"]
        assert found[0]["score"] == 1.0 and "chapters" not in found[0]["fields"]  # the file has real chapters
        page = c.post(f"/api/books/{bid}/match", headers=h, json={"key": found[0]["key"], "fields": ["chapters"]}).json()
        assert [ch["title"] for ch in page["chapters"]] == ["Opening", "One"]
        # a clear winner is taken by itself
        c.delete(f"/api/books/{bid}/match", headers=h)
        from dielify.library import connect
        with connect() as conn:
            conn.execute("UPDATE books SET match_state = 'none'")
        monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: [
            cand("audible:au:B0AAAAAAA1", "Project Hail Mary", 12), cand("itunes:2", "Hail Mary", None, source="Apple Books")])
        bookmatch.match_pending()
        assert c.get(f"/api/books/{bid}", headers=h).json()["book"]["match_state"] == "auto"


def test_import_who_is_it_for_and_kids_import_their_own(monkeypatch, tmp_path, josh_is_the_pc_profile):  # noqa: F811
    no_matching(monkeypatch)
    src = tmp_path / "incoming"
    one = tone(src / "Part 1.mp3", 3, {"album": "The Hobbit", "artist": "J.R.R. Tolkien", "track": "1"})
    two = tone(src / "Part 2.mp3", 3, {"album": "The Hobbit", "artist": "J.R.R. Tolkien", "track": "2"})
    with make_client() as c:
        h = login(c)
        kid = add_kid(c)

        def upload(headers, files, folder=None):
            iid = c.post("/api/books/imports", headers=headers).json()["id"]
            for f in files:
                name = f"{folder}/{f.name}" if folder else f.name
                r = c.put(f"/api/books/imports/{iid}/files", params={"path": name}, headers=headers, content=f.read_bytes())
                assert r.status_code == 201, r.text
            return c.post(f"/api/books/imports/{iid}/finish", headers=headers)

        r = upload(h, [one, two])
        assert r.status_code == 200, r.text
        page = r.json()["books"][0]
        assert page["book"]["title"] == "The Hobbit" and len(page["files"]) == 2
        assert (store_dir() / "J.R.R. Tolkien" / "The Hobbit" / "Part 1.mp3").is_file()
        # who is it for: the importer has it; the household is listed
        assert {p["name"]: p["has_it"] for p in page["shared_with"]} == {"josh": True, "emma": False}
        bid = page["book"]["id"]
        assert c.get("/api/books", headers=kid).json()["books"] == []
        assert c.get(f"/api/books/{bid}", headers=kid).status_code == 404
        page = c.put(f"/api/books/{bid}/shelf", headers=h, json={"people": ["josh", "Emma"]}).json()
        assert all(p["has_it"] for p in page["shared_with"])
        kp = c.get(f"/api/books/{bid}", headers=kid).json()
        assert kp["can_edit"] is False and kp["shared_with"] == []
        assert c.put(f"/api/books/{bid}", headers=kid, json={"title": "Mine"}).status_code == 403
        assert c.put(f"/api/books/{bid}/shelf", headers=kid, json={"people": ["emma"]}).status_code == 403
        # a kid imports: their own library only, and theirs to fix
        r = upload(kid, [tone(tmp_path / "k" / "Book.m4b", 3, {"album": "Kid Book", "artist": "Someone"})])
        kb = r.json()["books"][0]
        assert kb["can_edit"] and kb["shared_with"] == []
        assert [b["title"] for b in c.get("/api/books", headers=kid).json()["books"]] == ["The Hobbit", "Kid Book"]  # by author
        assert "Kid Book" not in [b["title"] for b in c.get("/api/books", headers=h).json()["books"]]
        assert c.get(f"/api/books/{kb['book']['id']}", headers=h).json()["can_edit"]  # a parent can see and fix it
        assert c.put(f"/api/books/{kb['book']['id']}", headers=kid, json={"title": "My Book"}).json()["book"]["title"] == "My Book"
        # a parent's rules still count: an explicit book disappears for her
        c.put(f"/api/books/{bid}", headers=h, json={"explicit": True})
        assert c.get(f"/api/books/{bid}", headers=kid).status_code == 404
        # quiet hours: no books either
        c.put(f"/api/books/{bid}", headers=h, json={"explicit": False})
        controls(c, quiet_hours=True, quiet_from="00:00", quiet_to="23:59")
        assert c.get(f"/api/books/{bid}/files/0/stream", headers=kid).status_code == 403
        # bad uploads
        iid = c.post("/api/books/imports", headers=h).json()["id"]
        r = c.put(f"/api/books/imports/{iid}/files", params={"path": "evil.exe"}, headers=h, content=b"MZ")
        assert r.status_code == 201 and r.json()["skipped"]          # left out (2 Dec: not an error any more)
        assert not any(p.name == "evil.exe" for p in books.staging("josh", iid).rglob("*"))
        r = c.put(f"/api/books/imports/{iid}/files", params={"path": "../../escape.mp3"}, headers=h, content=one.read_bytes())
        assert r.status_code == 201 and not (store_dir().parent / "escape.mp3").exists()
        # delete: kids can't delete a parent's book
        assert c.delete(f"/api/books/{bid}", headers=kid).status_code == 403
        assert c.delete(f"/api/books/{bid}", headers=h).status_code == 409   # Emma has it too (step 4)
        assert c.delete(f"/api/books/{bid}", headers=h, params={"everyone": "true"}).status_code == 204
        assert not (store_dir() / "J.R.R. Tolkien").exists()


def test_folder_names_and_scoring():
    p = books.parse_folder_name("Vol 3 - 1994 - The Title {Sam Reader} [B002V0QK4C]")
    assert p == {"asin": "B002V0QK4C", "narrators": ["Sam Reader"], "series_seq": "3", "year": "1994", "title": "The Title"}
    assert books.parse_folder_name("2.5 - Side Story")["series_seq"] == "2.5"
    assert books.parse_folder_name("1984 - Nineteen")["year"] == "1984" and "series_seq" not in books.parse_folder_name("1984 - Nineteen")
    d = {"title": "Project Hail Mary", "authors": ["Andy Weir"]}
    out = bookmatch.score([cand("audible:au:B1", "Project Hail Mary", 58_200),
                           cand("audible:us:B1", "Project Hail Mary", 58_210),  # the same edition, US store: dropped
                           cand("audible:au:B3", "Project Hail Mary", 30_000)], d, 58_190)
    assert [x["key"] for x in out] == ["audible:au:B1", "audible:au:B3"] and out[0]["score"] > 0.95
    assert bookmatch.clear_winner(out)["key"] == "audible:au:B1"
    assert out[1]["reasons"][0].endswith("min shorter")
    assert json.dumps(out)  # serialisable


def test_an_imported_folder_is_named_after_the_folder(monkeypatch, tmp_path):
    """A file's own title is a chapter's ("Part 1"): the book takes the folder's name; no author = no author."""
    no_matching(monkeypatch)
    f = tone(tmp_path / "x" / "Part 1.mp3", 3, {"title": "Part 1"})
    with make_client() as c:
        h = login(c)
        iid = c.post("/api/books/imports", headers=h).json()["id"]
        c.put(f"/api/books/imports/{iid}/files", params={"path": "The Long Way Home/Part 1.mp3"}, headers=h, content=f.read_bytes())
        b = c.post(f"/api/books/imports/{iid}/finish", headers=h).json()["books"][0]["book"]
        assert b["title"] == "The Long Way Home" and b["authors"] == []
        assert (store_dir() / books.UNKNOWN / "The Long Way Home" / "Part 1.mp3").is_file()


def test_import_cap_counts_files_sent_at_once(monkeypatch):
    """Review 1 Dec 2026: bytes are counted as they arrive, so files sent at the same time can't pass the cap."""
    iid = books.start_import("josh")
    monkeypatch.setattr(books, "IMPORT_MAX_BYTES", 100)
    assert books.import_take(iid, 60) and not books.import_take(iid, 60)   # a second file sent meanwhile
    books.import_take(iid, -60)                                               # the first one failed: given back
    assert books.import_take(iid, 90)


def test_a_recording_no_shop_sells_gets_the_books_details(monkeypatch, library):
    """Josh, 4 Dec 2026: Focus on the Family's Narnia radio dramas aren't sold anywhere; the novels are. The book's
    details come from the novel; the recording's narrators, length and chapters stay."""
    no_matching(monkeypatch)
    novel = [cand("audible:au:B0NOVEL001", "Project Hail Mary: Unabridged", 16 * 3600, narrators=["Someone Else"],
                  series=[{"name": "Hail Mary (Publication Order)", "seq": "1"}], description="The novel."),
             cand("audible:au:B0NOVEL002", "Project Hail Mary: Abridged", 6 * 3600, narrators=["Someone Else"],
                  series=[{"name": "Hail Mary (Publication Order)", "seq": "1"}], description=None)]
    assert bookmatch._tidy(dict(novel[0]))["title"] == "Project Hail Mary"
    with make_client() as c:
        h = login(c)
        c.post("/api/books/scan", headers=h)
        bid = next(b["id"] for b in c.get("/api/books", headers=h).json()["books"] if b["title"] == "Project Hail Mary")
        monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: [bookmatch._tidy(dict(x)) for x in novel] if "Hail" in t else [])
        bookmatch.match_pending()
        page = c.get(f"/api/books/{bid}", headers=h).json()
        assert page["book"]["match_state"] == "auto" and "recording isn't sold there" in page["matched_from"]
        assert page["book"]["title"] == "Project Hail Mary" and page["description"] == "The novel."   # unabridged, described
        assert page["book"]["series"] == [{"name": "Hail Mary", "seq": "1"}]
        assert page["book"]["narrators"] == ["Ray Porter"] and 11 < page["book"]["duration_s"] < 13   # the recording's own
        assert [ch["title"] for ch in page["chapters"]] == ["Opening Credits", "Chapter 1", "Chapter 2"]
        assert c.get("/api/books/matching", headers=h).json()["check"] == []   # not "worth a look"
        lst = c.get(f"/api/books/{bid}/match", headers=h).json()["candidates"]
        assert lst[0]["book_only"] and "narrators" not in lst[0]["fields"] and "chapters" not in lst[0]["fields"]

        # a result that might be this very recording: the person picks, nothing taken by itself
        from dielify.library import connect
        c.delete(f"/api/books/{bid}/match", headers=h)
        with connect() as conn:
            conn.execute("UPDATE books SET match_state = 'none' WHERE id = ?", (bid,))
        mine = cand("itunes:9", "Project Hail Mary", None, source="Apple Books", asin=None)   # length not known
        monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: [mine] + [bookmatch._tidy(dict(x)) for x in novel] if "Hail" in t else [])
        bookmatch.match_pending()
        assert c.get(f"/api/books/{bid}", headers=h).json()["book"]["match_state"] == "needs"

        # kept before (nothing was found then): tried once more after updating; only the book's details change it
        monkeypatch.setattr(bookmatch, "search_providers", lambda t, a: [bookmatch._tidy(dict(x)) for x in novel] if "Hail" in t else [])
        c.delete(f"/api/books/{bid}/match", headers=h)
        settings_mod.set_value("books_rematch_v", 2)
        assert bookmatch.rematch_once() >= 1
        bookmatch.match_pending(limit=100)
        assert c.get(f"/api/books/{bid}", headers=h).json()["book"]["match_state"] == "auto"
        # ... and a kept book with no such result stays kept
        dcc = next(b["id"] for b in c.get("/api/books", headers=h).json()["books"] if b["title"] == "Dungeon Crawler Carl")
        c.delete(f"/api/books/{dcc}/match", headers=h)
        settings_mod.set_value("books_rematch_v", 2)
        bookmatch.rematch_once()
        bookmatch.match_pending(limit=100)
        assert c.get(f"/api/books/{dcc}", headers=h).json()["book"]["match_state"] == "kept"
