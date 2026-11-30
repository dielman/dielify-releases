"""Matching an audiobook to its real details (1.2, Josh 30 Nov 2026: "include the option to select the correct book if
we import one that might have multiple matches"). docs/AUDIOBOOKS-PARITY.md "Picking the right book".

Providers (checked live 30 Nov; no keys): Audible's catalogue search (AU store first, then US) with Audnexus for each
result (length, narrators, series, genres, abridged, adult; chapters on request), iTunes (media=audiobook; no length)
and Open Library (no length). Google Books refused requests without a key (HTTP 429), so it isn't used.

Scoring is Audiobookshelf's: length counts most (0.7), then title (0.2) and author (0.1); an ASIN / ISBN that
matches the files is certain. A result is taken by itself only when it's clearly right (AUTO_SCORE with a clear gap
to the next, or a matching ASIN / ISBN); otherwise the book "needs a match" and the person picks from the list.
Only titles, authors and ASIN / ISBN leave the PC, and only to these providers.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import time
from urllib.parse import urlparse

import requests

from . import books
from .library import connect

log = logging.getLogger(__name__)

UA = {"User-Agent": "Dielify (audiobook details)"}
TIMEOUT_S = 20
AUDIBLE = (("au", ".com.au"), ("us", ".com"))
ITUNES_COUNTRY = "AU"
AUTO_SCORE = 0.9
AUTO_GAP = 0.1
CHAPTERS_MATCH_S = 15            # Audible's chapters only fit a book whose length is within this
COVER_HOSTS = ("m.media-amazon.com", "images-na.ssl-images-amazon.com", "mzstatic.com", "covers.openlibrary.org")
COVER_MAX_BYTES = 15_000_000
FIELDS = ("cover", "title", "subtitle", "authors", "narrators", "series", "description", "genres", "publisher", "year",
          "language", "isbn", "asin", "explicit", "abridged", "chapters")


class MatchError(Exception):
    """The message is for the person."""


def _get(url: str, params: dict | None = None) -> dict:
    r = requests.get(url, params=params, headers=UA, timeout=TIMEOUT_S)
    if r.status_code == 404:
        return {}
    r.raise_for_status()
    return r.json()


# --- providers -------------------------------------------------------------------------------------------

def _from_audnexus(b: dict, region: str) -> dict | None:
    if not b or b.get("error") or not b.get("asin"):
        return None
    series = []
    for k in ("seriesPrimary", "seriesSecondary"):
        sr = b.get(k)
        if sr and sr.get("name"):
            series.append({"name": sr["name"], "seq": books._seq(sr.get("position"))})
    year = (b.get("releaseDate") or "")[:4] or None
    return {
        "source": f"Audible ({region.upper()})", "key": f"audible:{region}:{b['asin']}", "asin": b["asin"], "region": region,
        "title": b.get("title"), "subtitle": b.get("subtitle"),
        "authors": [a["name"] for a in b.get("authors") or [] if a.get("name")],
        "narrators": [a["name"] for a in b.get("narrators") or [] if a.get("name")],
        "series": series, "genres": [g["name"] for g in b.get("genres") or [] if g.get("type") == "genre"][:4],
        "publisher": b.get("publisherName"), "year": year,
        "description": books._cut(re.sub(r"<[^>]+>", " ", b.get("summary") or b.get("description") or "").strip()),
        "isbn": b.get("isbn"), "language": (b.get("language") or "").capitalize() or None,
        "abridged": (b.get("formatType") or "").lower() == "abridged" if b.get("formatType") else None,
        "explicit": bool(b.get("isAdult")) if b.get("isAdult") is not None else None,
        "duration_s": (b.get("runtimeLengthMin") or 0) * 60 or None, "cover_url": b.get("image"),
    }


def audnexus_book(asin: str, region: str) -> dict | None:
    c = _from_audnexus(_get(f"https://api.audnex.us/books/{asin}", {"region": region}), region)
    if c and not c["series"]:
        try:   # Audnexus sometimes has no series where Audible's own catalogue does (Hitchhiker's Guide, The Witcher)
            c["series"] = audible_series(asin, region)
        except Exception as e:  # noqa: BLE001 - the match still counts, without a series
            log.info("Books: Audible series lookup for %s failed: %s", asin, e)
    return c


def audible_series(asin: str, region: str) -> list[dict]:
    tld = dict(AUDIBLE).get(region, ".com")
    p = _get(f"https://api.audible{tld}/1.0/catalog/products/{asin}", {"response_groups": "series"}).get("product") or {}
    return [{"name": x["title"], "seq": books._seq(x.get("sequence"))} for x in p.get("series") or [] if x.get("title")]


def audible_search(title: str, author: str | None) -> list[dict]:
    out = []
    for region, tld in AUDIBLE:
        params = {"num_results": 5, "products_sort_by": "Relevance", "title": title}
        if author:
            params["author"] = author
        asins = [p["asin"] for p in _get(f"https://api.audible{tld}/1.0/catalog/products", params).get("products", [])]
        for a in asins[:5]:
            c = audnexus_book(a, region)
            if c:
                out.append(c)
            time.sleep(0.15)  # Audnexus asks for at most 100 a minute
        if out:
            break  # the Australian store had it
    return out


def itunes_search(title: str, author: str | None) -> list[dict]:
    res = _get("https://itunes.apple.com/search", {"term": f"{title} {author or ''}".strip(), "media": "audiobook",
                                                   "entity": "audiobook", "limit": 5, "country": ITUNES_COUNTRY})
    out = []
    for x in res.get("results", []):
        name = x.get("collectionName") or ""
        out.append({
            "source": "Apple Books", "key": f"itunes:{x.get('collectionId')}",
            "title": re.sub(r"\s*\((?:un)?abridged\)\s*$", "", name, flags=re.I), "subtitle": None,
            "authors": books.split_names(x.get("artistName")), "narrators": [], "series": [],
            "genres": [x["primaryGenreName"]] if x.get("primaryGenreName") else [], "publisher": None,
            "year": (x.get("releaseDate") or "")[:4] or None,
            "description": books._cut(re.sub(r"<[^>]+>", " ", x.get("description") or "").strip()),
            "isbn": None, "asin": None, "language": None,
            "abridged": True if re.search(r"\(abridged\)", name, re.I) else (False if re.search(r"\(unabridged\)", name, re.I) else None),
            "explicit": x.get("collectionExplicitness") == "explicit" if x.get("collectionExplicitness") else None,
            "duration_s": None, "cover_url": (x.get("artworkUrl100") or "").replace("100x100bb", "600x600bb") or None,
        })
    return out


def openlibrary_search(title: str, author: str | None, isbn: str | None = None) -> list[dict]:
    params = {"limit": 5, "fields": "key,title,subtitle,author_name,first_publish_year,cover_i,isbn,publisher,language,subject"}
    if isbn:
        params["isbn"] = isbn
    else:
        params["title"] = title
        if author:
            params["author"] = author
    out = []
    for d in _get("https://openlibrary.org/search.json", params).get("docs", []):
        out.append({
            "source": "Open Library", "key": f"openlibrary:{d.get('key')}",
            "title": d.get("title"), "subtitle": d.get("subtitle"), "authors": d.get("author_name") or [], "narrators": [],
            "series": [], "genres": (d.get("subject") or [])[:3], "publisher": (d.get("publisher") or [None])[0],
            "year": str(d["first_publish_year"]) if d.get("first_publish_year") else None, "description": None,
            "isbn": isbn or next((i for i in d.get("isbn") or [] if len(i) == 13), None), "asin": None,
            "language": None, "abridged": None, "explicit": None, "duration_s": None,
            "cover_url": f"https://covers.openlibrary.org/b/id/{d['cover_i']}-L.jpg" if d.get("cover_i") else None,
        })
    return out


def lookup_id(text: str) -> list[dict]:
    """An ASIN, an Audible link or an ISBN typed / pasted by the person."""
    text = (text or "").strip()
    # ASINs aren't always B0...: some publishers' are all digits (1774241285 = Expeditionary Force 8), the same shape
    # as an ISBN-10, so Audible is asked first and Open Library only if Audible doesn't know it
    m = (re.search(r"\b(B0[A-Z0-9]{8})\b", text) or re.search(r"/([A-Z0-9]{10})(?:[/?]|$)", text)
         or re.fullmatch(r"\s*([0-9]{9}[0-9X]|[A-Z0-9]{10})\s*", text.upper()))
    if m:
        asin = m.group(1)
        regions = ["au", "us"]
        host = urlparse(text).hostname or ""
        if host.endswith("audible.com") or host.endswith("audible.ca"):
            regions = ["us", "au"]
        for region in regions:
            c = audnexus_book(asin, region)
            if c:
                c["exact"] = True
                return [c]
        if not re.fullmatch(r"[0-9]{9}[0-9X]", asin):
            return []
    isbn = re.sub(r"[^0-9X]", "", text.upper())
    if len(isbn) in (10, 13):
        found = openlibrary_search("", None, isbn=isbn)
        for c in found:
            c["exact"] = True
        return found
    return []


def search_providers(title: str, author: str | None) -> list[dict]:
    """Every provider, best first is worked out by score(). A provider that fails is left out."""
    out: list[dict] = []
    for fn in (audible_search, itunes_search, openlibrary_search):
        try:
            out += fn(title, author)
        except Exception as e:  # noqa: BLE001 - the others still count
            log.info("Books: %s failed: %s", fn.__name__, e)
    return out


# --- scoring ---------------------------------------------------------------------------------------------

def _norm(s: str | None) -> str:
    s = (s or "").casefold()
    s = re.sub(r"\((?:un)?abridged\)|\bunabridged\b", " ", s)
    s = s.split(":")[0]
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _sim(a: str | None, b: str | None) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _dur_score(diff_min: float) -> float:
    """Audiobookshelf's BookFinder: within a minute = 1; then falls to 0 at 10 minutes."""
    if diff_min <= 1:
        return 1.0
    if diff_min <= 5:
        return 1.1 - 0.1 * diff_min
    if diff_min <= 10:
        return max(0.0, 1.2 - 0.12 * diff_min)
    return 0.0


def score(cands: list[dict], d: dict, duration_s: float) -> list[dict]:
    """Score and sort results for a book (d = its details now). Each gets score (0-1) and reasons (words)."""
    title, authors = d.get("title"), d.get("authors") or []
    seen = set()
    out = []
    for c in cands:
        reasons = []
        if c.get("exact") or (d.get("asin") and c.get("asin") == d.get("asin")) or (d.get("isbn") and c.get("isbn") == d.get("isbn")):
            s = 1.0
            reasons.append("same ASIN" if c.get("asin") and c.get("asin") == d.get("asin") else
                           "same ISBN" if c.get("isbn") and c.get("isbn") == d.get("isbn") else "the one you asked for")
        else:
            ts = max(_sim(title, c.get("title")), _sim(title, f"{c.get('title')} {c.get('subtitle') or ''}"))
            au = max((_sim(a, b) for a in authors for b in c.get("authors") or []), default=0.0)
            if c.get("duration_s") and duration_s:
                diff = abs(c["duration_s"] - duration_s) / 60
                s = 0.7 * _dur_score(diff) + 0.2 * ts + 0.1 * au
                reasons.append("same length" if diff <= 1 else f"{round(diff)} min {'longer' if c['duration_s'] > duration_s else 'shorter'}")
            else:
                s = 0.8 * (0.65 * ts + 0.35 * au)  # without a length it never counts as certain
                reasons.append("length not known")
            if ts >= 0.95:
                reasons.append("same title")
            if au >= 0.95:
                reasons.append("same author")
        c = {**c, "score": round(max(0.0, min(1.0, s)), 3), "reasons": reasons}
        dup = (_norm(c.get("title")), _norm((c.get("authors") or [""])[0]), round((c.get("duration_s") or 0) / 120))
        if dup in seen and c["source"].startswith("Audible"):
            continue  # the same edition from another Audible store
        seen.add(dup)
        out.append(c)
    out.sort(key=lambda c: c["score"], reverse=True)
    return out


def clear_winner(cands: list[dict]) -> dict | None:
    if not cands:
        return None
    top = cands[0]
    if top["score"] >= 1.0 and any(r.startswith("same AS") or r.startswith("same IS") or r == "the one you asked for"
                                   for r in top["reasons"]):
        return top
    nxt = cands[1]["score"] if len(cands) > 1 else 0.0
    return top if top["score"] >= AUTO_SCORE and top["score"] - nxt >= AUTO_GAP else None


def default_fields(r: dict, d: dict, c: dict) -> list[str]:
    """What a match takes unless the person says otherwise: empty fields and the cover; chapters only when the
    lengths match and the book has no real chapters of its own; the title only when it came from file names."""
    meta = json.loads(r.get("file_meta") or "{}")
    out = ["cover"] if c.get("cover_url") else []
    for f in FIELDS:
        if f in ("cover", "chapters"):
            continue
        if c.get(f) in (None, "", []):
            continue
        if f in ("title", "authors"):
            if not meta.get("asin") and (f not in meta or f == "title"):
                out.append(f)  # a better title than a file name; an author from the provider when the files had none
            continue
        if d.get(f) in (None, "", []) or f in ("series", "genres", "narrators", "description", "abridged", "explicit"):
            out.append(f)
    own = len(meta.get("chapters") or [])
    files = len(books.files_of(r["id"]))
    if c.get("asin") and c.get("duration_s") and abs(c["duration_s"] - r["duration_s"]) <= 60 and (own <= 1 or own == files):
        out.append("chapters")
    return out


# --- per book --------------------------------------------------------------------------------------------

def find(bid: str, title: str | None = None, author: str | None = None, ident: str | None = None) -> list[dict]:
    """Search for a book (its own details, or what the person typed / pasted) and keep the results on it."""
    r = books.row(bid)
    if r is None:
        raise MatchError("That book isn't here any more")
    d = books.details({**r, "chosen": "{}"})  # match against what the files say
    if ident:
        cands = lookup_id(ident)
        if not cands:
            raise MatchError("Nothing found for that ASIN / ISBN / link")
    else:
        if d.get("asin") and not title and not author:
            cands = lookup_id(d["asin"])
        else:
            cands = []
        if not any(c.get("exact") and c.get("asin") for c in cands):
            # "Carl's Doomsday Scenario: Dungeon Crawler Carl, Book 2" -> "Carl's Doomsday Scenario"
            plain, _ = books.split_title_series(title or d.get("title") or "")
            cands += search_providers(plain or "", author if author is not None else (d.get("authors") or [None])[0])
    found = score(cands, d, r["duration_s"])
    for c in found:
        c["fields"] = default_fields(r, books.details(r), c)
    with connect() as conn:
        conn.execute("UPDATE books SET candidates = ? WHERE id = ?", (json.dumps(found[:12]), bid))
    return found[:12]


def candidates(bid: str) -> list[dict]:
    r = books.row(bid)
    return json.loads(r["candidates"] or "[]") if r else []


def _cover(bid: str, url: str) -> str | None:
    host = urlparse(url).hostname or ""
    if urlparse(url).scheme != "https" or not any(host == h or host.endswith("." + h) for h in COVER_HOSTS):
        return None
    r = requests.get(url, headers=UA, timeout=TIMEOUT_S, stream=True)
    if r.status_code != 200:
        return None
    data = b""
    for chunk in r.iter_content(1 << 16):
        data += chunk
        if len(data) > COVER_MAX_BYTES:
            return None
    name = f"{bid}-m.jpg"
    (books.covers_dir() / name).write_bytes(data)
    return name


def audible_chapters(asin: str, region: str) -> tuple[float, list[dict]]:
    j = _get(f"https://api.audnex.us/books/{asin}/chapters", {"region": region})
    chs = [{"title": c.get("title") or f"Chapter {i + 1}", "start_s": round((c.get("startOffsetMs") or 0) / 1000, 3)}
           for i, c in enumerate(j.get("chapters") or [])]
    return (j.get("runtimeLengthSec") or 0), chs


def apply(bid: str, key: str, fields: list[str] | None = None, state: str = "picked") -> dict:
    """Take a result (by its key) for a book: only the fields given (default_fields if None)."""
    r = books.row(bid)
    if r is None:
        raise MatchError("That book isn't here any more")
    c = next((x for x in candidates(bid) if x["key"] == key), None)
    if c is None:
        raise MatchError("Search again: that result isn't in the list any more")
    fields = [f for f in (fields if fields is not None else c.get("fields") or []) if f in FIELDS]
    chosen = json.loads(r["chosen"] or "{}")
    for f in fields:
        if f in ("cover", "chapters"):
            continue
        if c.get(f) not in (None, "", []):
            chosen[f] = c[f]
    note = None
    if "cover" in fields and c.get("cover_url"):
        try:
            name = _cover(bid, c["cover_url"])
            if name:
                chosen["cover"] = name
        except requests.RequestException as e:
            note = f"The cover couldn't be fetched ({e.__class__.__name__})"
    if "chapters" in fields and c.get("asin"):
        try:
            length, chs = audible_chapters(c["asin"], c.get("region") or "us")
            if chs and abs(length - r["duration_s"]) <= CHAPTERS_MATCH_S:
                chosen["chapters"] = chs
            else:
                note = "Audible's chapters are for a recording of a different length, so your file's chapters stay"
        except requests.RequestException:
            note = "Audible's chapters couldn't be fetched; your file's chapters stay"
    chosen["matched"] = {"source": c["source"], "key": c["key"]}
    books.set_chosen(bid, chosen, state)
    return {"note": note}


def unmatch(bid: str) -> None:
    """Use my file's details again (a match never changed the files)."""
    r = books.row(bid)
    if r is None:
        return
    (books.covers_dir() / f"{bid}-m.jpg").unlink(missing_ok=True)
    books.set_chosen(bid, {}, "kept")


def match_pending(limit: int = 20) -> int:
    """Books nobody matched yet (new imports, new folders): search; take a clear winner, else "needs a match"."""
    with connect() as conn:
        rows = [dict(x) for x in conn.execute("SELECT id, store FROM books WHERE match_state = 'none' ORDER BY added_at LIMIT ?",
                                              (limit,))]
    done = 0
    needs: dict[str, int] = {}
    for x in rows:
        try:
            found = find(x["id"])
        except MatchError:
            continue
        except Exception as e:  # noqa: BLE001 - offline / providers down: tried again next time
            log.info("Books: matching %s failed: %s", x["id"], e)
            break
        win = clear_winner(found)
        if win:
            apply(x["id"], win["key"], None, state="auto")
        else:
            with connect() as conn:
                conn.execute("UPDATE books SET match_state = ? WHERE id = ?", ("needs" if found else "nomatch", x["id"]))
            if found:
                needs[x["store"]] = needs.get(x["store"], 0) + 1
        done += 1
    for store in needs:
        notice_needs(store)
    return done


REMATCH_V = 2


def rematch_once() -> int:
    """Once after the series fix (1 Dec 2026): books matched through Open Library although they have an ASIN (all-digit
    ASINs were taken for ISBNs) and books left as "needs a match" / "no match" are matched again. Hand edits, picks and
    "keep my file's details" stay."""
    from . import settings as settings_mod
    s = settings_mod.load()
    if int(getattr(s, "books_rematch_v", 0) or 0) >= REMATCH_V:
        return 0
    n = 0
    with connect() as conn:
        rows = [dict(x) for x in conn.execute("SELECT id, chosen, file_meta, match_state FROM books")]
    for r in rows:
        chosen = json.loads(r["chosen"] or "{}")
        meta = json.loads(r["file_meta"] or "{}")
        src = (chosen.get("matched") or {}).get("source") or ""
        if r["match_state"] in ("needs", "nomatch") or (r["match_state"] == "auto" and meta.get("asin") and not src.startswith("Audible")):
            keep = {k: v for k, v in chosen.items() if k in ("file_order", "files_off")}
            if r["match_state"] == "auto":
                (books.covers_dir() / f"{r['id']}-m.jpg").unlink(missing_ok=True)
            else:
                keep = {**chosen, **keep}
            books.set_chosen(r["id"], keep, "none")
            n += 1
    settings_mod.set_value("books_rematch_v", REMATCH_V)
    if n:
        log.info("Books: matching %d books again after the series fix", n)
    return n


def notice_needs(store: str) -> None:
    from . import notices
    with connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM books WHERE store = ? AND match_state = 'needs'", (store,)).fetchone()[0]
    key = f"books-needs-match:{store.casefold()}"
    if n:
        notices.post(key, store, f"{n} audiobook{'s' if n != 1 else ''} need{'' if n != 1 else 's'} a match",
                     "Dielify found more than one possible book. Open Books > Needs a match and pick the right one.",
                     level=notices.INFO, parents_only=True)
    else:
        notices.remove(key)


class Matcher:
    """What books.Worker calls after a scan."""

    def match_pending(self) -> int:
        rematch_once()
        total = 0
        for _ in range(200):   # every book waiting, 20 at a time (was: 20 every 6 hours)
            n = match_pending()
            total += n
            if n < 20:
                break
        return total
