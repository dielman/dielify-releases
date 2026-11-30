"""Live folder watching (Josh, 1 Dec 2026): songs and audiobooks put in their folders show up by themselves."""

import os
import time
from pathlib import Path

from dielify import books, library, watch
from dielify import settings as settings_mod
from dielify.library import library_for
from conftest import needs_ffmpeg
from test_books import no_matching, tone
from test_folders import song


def wait_for(check, limit_s=20.0):
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.2)
    return False


class BookJob:
    """Stands in for the books job: kick() = scan every household's books (the real one also matches)."""
    def __init__(self):
        self.kicks = 0

    def kick(self):
        self.kicks += 1
        for st in books.stores():
            books.scan(st)


def running(monkeypatch, job=None):
    monkeypatch.setattr(watch, "ENABLED", True)
    monkeypatch.setattr(watch, "QUIET_S", 0.5)
    monkeypatch.setattr(watch, "RECHECK_S", 0.5)
    w = watch.for_server(job or BookJob())
    w.start()
    return w


def josh():
    library.set_person("josh", "parent", "josh")
    settings_mod.set_value("active_profile", "josh")


@needs_ffmpeg
def test_songs_copied_in_show_up_and_deleted_ones_go(monkeypatch):
    josh()
    music = Path(settings_mod.load().library_root)
    song(music / "Before" / "Start", "Before", "Start", "Was Here", "vidbefore01")  # copied in while closed
    w = running(monkeypatch)
    try:
        lib = library_for("josh")
        assert wait_for(lambda: lib.track_by_video("vidbefore01"))        # the scan at start
        song(music / "Queen" / "Hot Space", "Queen", "Hot Space", "Under Pressure", "BaxnrepwXck")
        assert wait_for(lambda: lib.track_by_video("BaxnrepwXck"))
        os.remove(music / "Queen" / "Hot Space" / "01 Under Pressure.m4a")
        assert wait_for(lambda: lib.track_by_video("BaxnrepwXck") is None)
        assert lib.track_by_video("vidbefore01")                          # the other one stays
    finally:
        w.stop()


def test_books_put_in_the_folder_show_up(monkeypatch):
    josh()
    no_matching(monkeypatch)
    job = BookJob()
    w = running(monkeypatch, job)
    try:
        root = books.folder("josh")
        root.mkdir(parents=True, exist_ok=True)
        time.sleep(1.0)  # being watched
        tone(root / "Craig Alanson" / "Columbus Day.m4b", 2, {"album": "Columbus Day", "artist": "Craig Alanson"})
        assert wait_for(lambda: any(b["relpath"].startswith("Craig Alanson") for b in _books()))
        assert job.kicks >= 1
    finally:
        w.stop()


def test_a_folder_changed_in_settings_is_watched(monkeypatch, tmp_path):
    josh()
    no_matching(monkeypatch)
    w = running(monkeypatch)
    try:
        new = tmp_path / "Elsewhere" / "Books"
        settings_mod.set_value("books_root", str(new))
        new.mkdir(parents=True)                      # appears after Dielify started (like a drive plugged in)
        time.sleep(1.5)
        tone(new / "Andy Weir" / "Artemis.m4b", 2, {"album": "Artemis", "artist": "Andy Weir"})
        assert wait_for(lambda: any(b["relpath"].startswith("Andy Weir") for b in _books()))
    finally:
        w.stop()


def test_what_counts_as_a_change(tmp_path):
    assert watch.counts(str(tmp_path / "A" / "B" / "01 x.opus"), False)
    assert watch.counts(str(tmp_path / "A"), True)                                # a folder copied in
    assert not watch.counts(str(tmp_path / "cover.jpg"), False)
    assert not watch.counts(str(tmp_path / ".dielify-dl-abc" / "x.opus"), False)  # a download under way
    assert not watch.counts(str(tmp_path / ".dielify-import" / "1" / "x.m4b"), False)
    assert not watch.counts(str(tmp_path / ".dielify-moving-josh" / "x.opus"), False)
    mine = tmp_path / "Q" / "01 Song.opus"
    watch.mine(mine)                                                               # Dielify's own download
    assert not watch.counts(str(mine), False)


def _books():
    from dielify.library import connect
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT relpath FROM books")]
