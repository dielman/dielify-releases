"""Audiobooks step 2 (1.2, Josh 30 Nov 2026): bookmarks, listening sessions + stats, collections.

- Bookmarks: a place in a book with a note, per person.
- Listening sessions: players send how long they really listened (listened_s) with each place they save; a save
  within SESSION_GAP_S of the last one on the same book and device carries that session on, else a new one starts.
  Kept apart from music: no plays, history, recaps or mixes ever read these.
- Collections: a person's own groups of books, in their order (Play collection plays them one after another).
"""

from __future__ import annotations

import secrets
import time
from datetime import date, datetime, timedelta

from .library import connect

SESSION_GAP_S = 10 * 60     # a pause longer than this starts a new session
MAX_STEP_S = 120            # one save never counts more than this (players save every ~10 s)
NOTE_MAX = 2000


# --- bookmarks -----------------------------------------------------------------------------------------------

def bookmarks(profile: str, bid: str) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, position_s, note, created_at FROM book_bookmarks WHERE profile = ? AND book_id = ? "
            "ORDER BY position_s, id", (profile, bid))]


def add_bookmark(profile: str, bid: str, position_s: float, note: str = "") -> dict:
    now = time.time()
    with connect() as conn:
        cur = conn.execute("INSERT INTO book_bookmarks (profile, book_id, position_s, note, created_at) VALUES (?,?,?,?,?)",
                           (profile, bid, max(0.0, position_s), (note or "").strip()[:NOTE_MAX], now))
        return {"id": cur.lastrowid, "position_s": max(0.0, position_s), "note": (note or "").strip()[:NOTE_MAX],
                "created_at": now}


def change_bookmark(profile: str, bid: str, mark_id: int, note: str | None = None,
                    position_s: float | None = None) -> bool:
    sets, args = [], []
    if note is not None:
        sets.append("note = ?")
        args.append(note.strip()[:NOTE_MAX])
    if position_s is not None:
        sets.append("position_s = ?")
        args.append(max(0.0, position_s))
    if not sets:
        return True
    with connect() as conn:
        cur = conn.execute(f"UPDATE book_bookmarks SET {', '.join(sets)} WHERE id = ? AND profile = ? AND book_id = ?",
                           (*args, mark_id, profile, bid))
        return cur.rowcount > 0


def remove_bookmark(profile: str, bid: str, mark_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM book_bookmarks WHERE id = ? AND profile = ? AND book_id = ?",
                            (mark_id, profile, bid)).rowcount > 0


# --- listening sessions ---------------------------------------------------------------------------------------

def note_listening(profile: str, bid: str, listened_s: float, position_s: float, device: str = "",
                   now: float | None = None) -> None:
    """Count listened_s seconds of real listening, ending at position_s (called with each saved place)."""
    step = min(max(0.0, listened_s or 0.0), MAX_STEP_S)
    if step <= 0:
        return
    now = now or time.time()
    device = (device or "")[:60]
    with connect() as conn:
        last = conn.execute("SELECT id, ended_at FROM book_sessions WHERE profile = ? AND book_id = ? AND device = ? "
                            "ORDER BY ended_at DESC LIMIT 1", (profile, bid, device)).fetchone()
        if last and 0 <= now - last["ended_at"] <= SESSION_GAP_S:
            conn.execute("UPDATE book_sessions SET ended_at = ?, listened_s = listened_s + ?, end_pos = ? WHERE id = ?",
                         (now, step, position_s, last["id"]))
        else:
            conn.execute("INSERT INTO book_sessions (profile, book_id, device, started_at, ended_at, listened_s, "
                         "start_pos, end_pos) VALUES (?,?,?,?,?,?,?,?)",
                         (profile, bid, device, now - step, now, step, max(0.0, position_s - step), position_s))


def _day(ts: float) -> date:
    return datetime.fromtimestamp(ts).date()


def stats(profile: str, books_ok: set[str] | None = None, days: int = 30, today: date | None = None) -> dict:
    """Your listening: total, today, this week, each of the last `days` days, by weekday (Mon = 0), by book, recent
    sessions. books_ok = the books this person may see (sessions of other books are counted, never named)."""
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, book_id, device, started_at, ended_at, listened_s, start_pos, end_pos FROM book_sessions "
            "WHERE profile = ? ORDER BY ended_at DESC", (profile,))]
        fin = [dict(r) for r in conn.execute(
            "SELECT book_id, finished_at FROM book_progress WHERE profile = ? AND finished = 1", (profile,))]
    today = today or date.today()
    per_day: dict[date, float] = {}
    weekdays = [0.0] * 7
    per_book: dict[str, float] = {}
    for r in rows:
        d = _day(r["started_at"])
        per_day[d] = per_day.get(d, 0.0) + r["listened_s"]
        weekdays[d.weekday()] += r["listened_s"]
        per_book[r["book_id"]] = per_book.get(r["book_id"], 0.0) + r["listened_s"]
    week_start = today - timedelta(days=6)
    named = (lambda b: True) if books_ok is None else (lambda b: b in books_ok)
    streak, d = 0, today
    if per_day.get(d, 0) <= 0:
        d -= timedelta(days=1)        # today not started yet: the streak still counts up to yesterday
    while per_day.get(d, 0) > 0:
        streak += 1
        d -= timedelta(days=1)
    year = today.year
    return {
        "total_s": sum(r["listened_s"] for r in rows),
        "today_s": per_day.get(today, 0.0),
        "week_s": sum(v for k, v in per_day.items() if week_start <= k <= today),
        "days": [{"day": (today - timedelta(days=i)).isoformat(), "seconds": per_day.get(today - timedelta(days=i), 0.0)}
                 for i in range(days - 1, -1, -1)],
        "weekdays": weekdays,
        "books": sorted(({"book_id": b, "seconds": v} for b, v in per_book.items() if named(b)),
                        key=lambda x: -x["seconds"])[:20],
        "sessions": [r for r in rows if named(r["book_id"])][:25],
        "sessions_count": len(rows),
        "finished_count": len(fin),
        "finished_this_year": sum(1 for f in fin if f["finished_at"] and _day(f["finished_at"]).year == year),
        "streak_days": streak,
    }


# --- collections ------------------------------------------------------------------------------------------------

def collections(profile: str) -> list[dict]:
    with connect() as conn:
        cols = [dict(r) for r in conn.execute(
            "SELECT id, name, description, created_at, updated_at FROM book_collections WHERE profile = ? "
            "ORDER BY name COLLATE NOCASE", (profile,))]
        for c in cols:
            c["books"] = [r[0] for r in conn.execute(
                "SELECT book_id FROM book_collection_items WHERE collection_id = ? ORDER BY pos", (c["id"],))]
    return cols


def collection(profile: str, cid: str) -> dict | None:
    return next((c for c in collections(profile) if c["id"] == cid), None)


def create_collection(profile: str, name: str, description: str = "", book_ids: list[str] | None = None) -> str:
    cid = "bc" + secrets.token_hex(7)
    now = time.time()
    with connect() as conn:
        conn.execute("INSERT INTO book_collections (id, profile, name, description, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?)", (cid, profile, name.strip()[:200], (description or "").strip()[:2000], now, now))
    if book_ids:
        add_to_collection(profile, cid, book_ids)
    return cid


def change_collection(profile: str, cid: str, name: str | None = None, description: str | None = None,
                      order: list[str] | None = None) -> bool:
    c = collection(profile, cid)
    if c is None:
        return False
    with connect() as conn:
        if name is not None:
            conn.execute("UPDATE book_collections SET name = ? WHERE id = ?", (name.strip()[:200], cid))
        if description is not None:
            conn.execute("UPDATE book_collections SET description = ? WHERE id = ?", (description.strip()[:2000], cid))
        if order is not None:
            have = c["books"]
            new = [b for b in order if b in have] + [b for b in have if b not in order]
            conn.executemany("UPDATE book_collection_items SET pos = ? WHERE collection_id = ? AND book_id = ?",
                             [(i, cid, b) for i, b in enumerate(new)])
        conn.execute("UPDATE book_collections SET updated_at = ? WHERE id = ?", (time.time(), cid))
    return True


def add_to_collection(profile: str, cid: str, book_ids: list[str]) -> bool:
    c = collection(profile, cid)
    if c is None:
        return False
    now = time.time()
    pos = len(c["books"])
    with connect() as conn:
        for b in book_ids:
            if b in c["books"]:
                continue
            conn.execute("INSERT OR IGNORE INTO book_collection_items (collection_id, book_id, pos, added_at) "
                         "VALUES (?,?,?,?)", (cid, b, pos, now))
            pos += 1
        conn.execute("UPDATE book_collections SET updated_at = ? WHERE id = ?", (now, cid))
    return True


def remove_from_collection(profile: str, cid: str, bid: str) -> bool:
    if collection(profile, cid) is None:
        return False
    with connect() as conn:
        conn.execute("DELETE FROM book_collection_items WHERE collection_id = ? AND book_id = ?", (cid, bid))
    return True


def delete_collection(profile: str, cid: str) -> bool:
    with connect() as conn:
        if conn.execute("DELETE FROM book_collections WHERE id = ? AND profile = ?", (cid, profile)).rowcount == 0:
            return False
        conn.execute("DELETE FROM book_collection_items WHERE collection_id = ?", (cid,))
    return True


def forget_book(bid: str) -> None:
    """A deleted book: its bookmarks and collection places go; listening time stays in the stats."""
    with connect() as conn:
        conn.execute("DELETE FROM book_bookmarks WHERE book_id = ?", (bid,))
        conn.execute("DELETE FROM book_collection_items WHERE book_id = ?", (bid,))
