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
from pathlib import Path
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
AUTO_SCORE_AGREES = 0.8   # every part that can be compared agrees (title, length, and the author or the narrator)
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

_FORMAT_TAIL = re.compile(r"\s*[:(\[-]\s*(un)?abridged\s*[)\]]?\s*$", re.I)


def _tidy(c: dict) -> dict:
    """Audible Australia writes the format into the title ("Prince Caspian: Abridged"): take it out, into abridged."""
    m = _FORMAT_TAIL.search(c.get("title") or "")
    if m and c["title"][:m.start()].strip():
        c["title"] = c["title"][:m.start()].strip()
        if c.get("abridged") is None:
            c["abridged"] = not m.group(1)
    return c


def _from_audnexus(b: dict, region: str) -> dict | None:
    if not b or b.get("error") or not b.get("asin"):
        return None
    series = []
    for k in ("seriesPrimary", "seriesSecondary"):
        sr = b.get(k)
        if sr and sr.get("name"):
            series.append({"name": sr["name"], "seq": books._seq(sr.get("position"))})
    year = (b.get("releaseDate") or "")[:4] or None
    return _tidy({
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
    })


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


AUDIBLE_GROUPS = "product_desc,media,contributors,series,product_attrs,category_ladders"


def _from_audible(p: dict, region: str) -> dict | None:
    """A result from Audible's own catalogue (2 Dec 2026: one request gives length, every narrator, series, cover)."""
    if not p or not p.get("asin") or not p.get("title"):
        return None
    genres = []
    for ladder in p.get("category_ladders") or []:
        for rung in ladder.get("ladder") or []:
            if rung.get("name") and rung["name"] not in genres:
                genres.append(rung["name"])
    imgs = p.get("product_images") or {}
    return _tidy({
        "source": f"Audible ({region.upper()})", "key": f"audible:{region}:{p['asin']}", "asin": p["asin"], "region": region,
        "title": p.get("title"), "subtitle": p.get("subtitle"),
        "authors": [a["name"] for a in p.get("authors") or [] if a.get("name")],
        "narrators": [a["name"] for a in p.get("narrators") or [] if a.get("name")],
        "series": [{"name": x["title"], "seq": books._seq(x.get("sequence"))} for x in p.get("series") or [] if x.get("title")],
        "genres": genres[:4], "publisher": p.get("publisher_name"),
        "year": (p.get("release_date") or p.get("issue_date") or "")[:4] or None,
        "description": books._cut(re.sub(r"<[^>]+>", " ", p.get("publisher_summary") or p.get("merchandising_summary") or "").strip()),
        "isbn": None, "language": (p.get("language") or "").capitalize() or None,
        "abridged": (p.get("format_type") or "").lower() == "abridged" if p.get("format_type") else None,
        "explicit": bool(p.get("is_adult_product")) if p.get("is_adult_product") is not None else None,
        "duration_s": (p.get("runtime_length_min") or 0) * 60 or None,
        "cover_url": imgs.get("500") or next(iter(imgs.values()), None),
    })


def audible_product(asin: str, region: str) -> dict | None:
    tld = dict(AUDIBLE).get(region, ".com")
    return _from_audible(_get(f"https://api.audible{tld}/1.0/catalog/products/{asin}",
                              {"response_groups": AUDIBLE_GROUPS}).get("product") or {}, region)


def audible_search(title: str, author: str | None, keywords: str | None = None) -> list[dict]:
    """Audible's catalogue (Australian store first, then the US one): up to 10 results, each with all its details."""
    out = []
    for region, tld in AUDIBLE:
        params = {"num_results": 10, "products_sort_by": "Relevance", "response_groups": AUDIBLE_GROUPS}
        if keywords:
            params["keywords"] = keywords
        else:
            params["title"] = title
            if author:
                params["author"] = author
        for p in _get(f"https://api.audible{tld}/1.0/catalog/products", params).get("products", []):
            c = _from_audible(p, region)
            if c:
                out.append(c)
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
            if not c:
                try:   # Audnexus doesn't know every book (new releases): Audible's own catalogue does
                    c = audible_product(asin, region)
                except requests.RequestException:
                    c = None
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


JUNK = re.compile(r"\b(summary|analysis|study guide|workbook|sparknotes|cliffsnotes|book review|quiz|trivia|"
                  r"companion guide|unofficial guide)\b", re.I)


def _junk(c: dict, title: str) -> bool:
    """A summary, study guide or quiz book about the book, not the book (Apple Books' 'Harry Potter ... (Book
    Analysis)')."""
    return bool(JUNK.search(f"{c.get('title') or ''} {c.get('subtitle') or ''}")) and not JUNK.search(title or "")


def search_providers(title: str, author: str | None) -> list[dict]:
    """Audible first, asked several ways (title + author, title alone, keywords); Apple Books and Open Library only
    when Audible has nothing with this title. Summaries / study guides are left out. A provider that fails is left out."""
    out: list[dict] = []
    seen: set = set()

    def add(found):
        for c in found:
            if c["key"] not in seen and not _junk(c, title):
                seen.add(c["key"])
                out.append(c)

    tries = [(title, author, None)]
    if author:
        tries.append((title, None, None))
    tries.append((title, None, f"{title} {author or ''}".strip()))
    for t, a, kw in tries:
        try:
            add(audible_search(t, a, kw))
        except Exception as e:  # noqa: BLE001 - the others still count
            log.info("Books: Audible search failed: %s", e)
            break
        if any(_sim(title, c.get("title")) >= 0.85 for c in out):
            break   # found it: no need to ask again
    if not any(_sim(title, c.get("title")) >= 0.85 for c in out):
        for fn in (itunes_search, openlibrary_search):
            try:
                add(fn(title, author))
            except Exception as e:  # noqa: BLE001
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


FULL_CAST = re.compile(r"full[ -]?cast|dramati[sz]|radio theat|audio drama|radio play|various artists|bbc radio", re.I)


def _seq_of(series: list[dict], name: str | None = None) -> str | None:
    for x in series or []:
        if x.get("seq") and (name is None or books.series_key(x.get("name") or "") == books.series_key(name)):
            return str(x["seq"])
    return None


_EDITION = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")


def _title_forms(t: str | None) -> list[str]:
    """A result's title as it may be written: as is, without "(Full-Cast Edition)" and the like, without its series
    ("Confessions of a Trash Droid, Book 7: Absolute Zero" -> "Absolute Zero"), the part after a colon."""
    t = t or ""
    forms = [t, _EDITION.sub("", t)]
    plain, _ = books.split_title_series(t)
    if plain:
        forms.append(plain)
    if ":" in t:
        forms += [t.split(":", 1)[1], _EDITION.sub("", t.split(":", 1)[1])]
    forms.append(re.sub(r",?\s*(?:book|volume|vol\.?|part)\s*\d+(?:\.\d+)?\s*$", "", _EDITION.sub("", t), flags=re.I))
    return [x.strip() for x in forms if x and x.strip()]


def _title_sim(mine: str | None, c: dict) -> float:
    ts = 0.0
    for f in _title_forms(c.get("title")) + [f"{c.get('title')} {c.get('subtitle') or ''}"]:
        ts = max(ts, _sim(mine, f), _sim(_EDITION.sub("", mine or ""), f))
    return ts


def checks(c: dict, d: dict, duration_s: float, hint: str = "") -> dict:
    """Each part compared, for the person and for the score: "ok" / "near" / "off" / "?" (not known)."""
    title, authors = d.get("title"), d.get("authors") or []
    ts = max([_title_sim(title, c)] + [_title_sim(x, c) * 0.98 for x in d.get("_titles") or []])
    au = max((_sim(a, b) for a in authors for b in c.get("authors") or []), default=None if not authors else 0.0)
    if au is not None and au < 0.6 and any(_sim(a, n) >= 0.85 for a in authors for n in c.get("narrators") or []):
        au = None   # the files' "artist" is the narrator (common in rips): no author to compare
    guessed = set(d.get("_guessed") or [])   # from where the book sits in the folders: never held against a result
    if au is not None and au < 0.85 and "authors" in guessed:
        au = None
    out = {"title": "ok" if ts >= 0.9 else "near" if ts >= 0.7 else "off",
           "author": "?" if au is None or not c.get("authors") else "ok" if au >= 0.85 else "near" if au >= 0.6 else "off"}
    if c.get("duration_s") and duration_s:
        diff = abs(c["duration_s"] - duration_s)
        out["length"] = "ok" if diff <= max(300, 0.03 * duration_s) else "near" if diff <= 0.1 * duration_s else "off"
    else:
        out["length"] = "?"
    mine = d.get("narrators") or []
    theirs = c.get("narrators") or []
    cast = bool(FULL_CAST.search(" ".join([hint, " ".join(mine)])))
    if cast:   # a full-cast / dramatised recording: one with many voices
        out["narrators"] = "ok" if len(theirs) >= 3 or FULL_CAST.search(f"{c.get('title')} {c.get('subtitle') or ''}") else "off"
    elif mine and theirs:
        out["narrators"] = "ok" if max(_sim(a, b) for a in mine for b in theirs) >= 0.85 else "off"
    else:
        out["narrators"] = "?"
    my_seq = _seq_of(d.get("series") or [])
    their_seq = None
    for x in d.get("series") or []:
        their_seq = their_seq or _seq_of(c.get("series") or [], x.get("name"))
    out["series"] = "?" if not (my_seq and their_seq) else "ok" if books.seq_value(my_seq) == books.seq_value(their_seq) else "off"
    if out["series"] == "off" and "series" in guessed:
        out["series"] = "?"
    out["_ts"], out["_au"] = ts, au or 0.0
    return out


def _len_score(diff_s: float, duration_s: float) -> float:
    """1 within 0.5% (or a minute), falling to 0.6 at 3% and 0 at 10%: Audible's listed lengths and the files'
    differ by a few minutes on long books (8.5 h full-cast Harry Potter: 11 min, 2%)."""
    share = diff_s / max(duration_s, 1)
    if diff_s <= 60 or share <= 0.005:
        return 1.0
    if share <= 0.03:
        return 1.0 - 0.4 * (share - 0.005) / 0.025
    if share <= 0.10:
        return 0.6 * (0.10 - share) / 0.07
    return 0.0


def score(cands: list[dict], d: dict, duration_s: float, hint: str = "") -> list[dict]:
    """Score and sort results for a book (d = what its files say; hint = its folder / file names). Each result gets a
    score (0-1), reasons (words) and checks (each part compared: title, author, length, narrators, series)."""
    seen = set()
    out = []
    for c in cands:
        reasons = []
        ck = checks(c, d, duration_s, hint)
        ts, au = ck.pop("_ts"), ck.pop("_au")
        if c.get("exact") or (d.get("asin") and c.get("asin") == d.get("asin")) or (d.get("isbn") and c.get("isbn") == d.get("isbn")):
            s = 1.0
            reasons.append("same ASIN" if c.get("asin") and c.get("asin") == d.get("asin") else
                           "same ISBN" if c.get("isbn") and c.get("isbn") == d.get("isbn") else "the one you asked for")
        else:
            if c.get("duration_s") and duration_s:
                diff = abs(c["duration_s"] - duration_s) / 60
                # no author to compare (none in the files, or only a guess from the folders): the title counts for it
                s = 0.6 * _len_score(diff * 60, duration_s) + (0.25 * ts + 0.15 * au if ck["author"] != "?" else 0.4 * ts)
                reasons.append("same length" if diff <= 1 else f"{round(diff)} min {'longer' if c['duration_s'] > duration_s else 'shorter'}")
            else:
                s = 0.8 * (0.65 * ts + 0.35 * au)  # without a length it never counts as certain
                reasons.append("length not known")
            if ck["narrators"] == "ok":
                s += 0.05
                reasons.append("full cast" if FULL_CAST.search(hint + " ".join(d.get("narrators") or [])) else "same narrator")
            elif ck["narrators"] == "off":
                cast = bool(FULL_CAST.search(hint + " " + " ".join(d.get("narrators") or [])))
                s -= 0.3 if cast else 0.15   # Stephen Fry's reading isn't the full-cast edition (2 Dec 2026)
                reasons.append("not the full cast" if cast else "other narrator")
            if ck["series"] == "off":
                s -= 0.3    # book 4 of a series isn't book 5
                reasons.append("another book of the series")
            if ts >= 0.95:
                reasons.append("same title")
            if au >= 0.95:
                reasons.append("same author")
        c = {**c, "score": round(max(0.0, min(1.0, s)), 3), "reasons": reasons, "checks": ck,
             "book_only": same_book(ck) and not same_recording(ck)}
        if c["book_only"]:
            c["reasons"] = reasons + ["same book, another recording"]
        dup = c.get("asin") or c["key"]
        if dup in seen:
            continue  # the same edition twice (another store, another search)
        seen.add(dup)
        out.append(c)
    out.sort(key=lambda c: c["score"], reverse=True)
    return out


def same_book(ck: dict) -> bool:
    """The same book (title right, the author right or the series number agreeing, no other book of the series),
    whatever the recording."""
    return (ck.get("title") == "ok" and ck.get("series") != "off"
            and (ck.get("author") == "ok" or (ck.get("author") == "?" and ck.get("series") == "ok")))


def same_recording(ck: dict) -> bool:
    """Could be this very recording: the length not far off and no narrator that disagrees."""
    return ck.get("length") != "off" and ck.get("narrators") != "off"


# a recording no shop sells (Focus on the Family's Narnia radio dramas, a BBC broadcast, a home recording): the book's
# details come from an edition that is sold; the recording's own narrators, length, chapters (and cover) stay (Josh, 4 Dec)
_ORDER = re.compile(r"\s*\([^()]*\border\)\s*$", re.I)   # "(Author's Preferred Order)", "(Publication Order)"
BOOK_FIELDS = ("title", "subtitle", "authors", "series", "description", "genres", "language", "explicit")


def book_winner(cands: list[dict]) -> dict | None:
    """No result is this recording, but one is surely the same book: the best of those (unabridged, with a series and
    a description, from Audible first)."""
    if any(c.get("checks", {}).get("title") in ("ok", "near") and same_recording(c.get("checks") or {}) for c in cands):
        return None   # a result might be this very recording: the person picks
    books_ = [c for c in cands if c.get("book_only")
              and "ok" in ((c.get("checks") or {}).get("author"), (c.get("checks") or {}).get("series"))]
    if not books_:
        return None
    return max(books_, key=lambda c: ((c.get("checks") or {}).get("series") == "ok", bool(c.get("series")),
                                      c.get("abridged") is not True, bool(c.get("description")),
                                      (c.get("source") or "").startswith("Audible"), c.get("score") or 0))


def clear_winner(cands: list[dict]) -> dict | None:
    """Taken without asking only when it's certain: the same ASIN / ISBN, or a high score well ahead of the next with
    the title right, the length within 5 min (or 3%), and no narrator or series that disagrees."""
    if not cands:
        return None
    top = cands[0]
    if top["score"] >= 1.0 and any(r.startswith("same AS") or r.startswith("same IS") or r == "the one you asked for"
                                   for r in top["reasons"]):
        return top
    ck = top.get("checks") or {}
    if ck.get("title") != "ok" or ck.get("length") != "ok" or ck.get("narrators") == "off" or ck.get("series") == "off":
        return None
    nxt = cands[1]["score"] if len(cands) > 1 else 0.0
    if top["score"] - nxt < AUTO_GAP:
        return None
    if top["score"] >= AUTO_SCORE:
        return top
    agrees = "off" not in ck.values() and "near" not in ck.values() and "ok" in (ck.get("author"), ck.get("narrators"))
    return top if agrees and top["score"] >= AUTO_SCORE_AGREES else None


def plausible(cands: list[dict]) -> bool:
    """Is any result possibly this book (the title close and the length not far off)? If not, there's nothing to ask:
    the book keeps its files' details ("nomatch") and nobody is bothered with it."""
    for c in cands:
        ck = c.get("checks") or {}
        if ck.get("title") in ("ok", "near") and ck.get("length") != "off" and ck.get("narrators") != "off":
            return True
        if c.get("book_only"):
            return True
    return False


def state_after(cands: list[dict]) -> str:
    """No clear winner: "needs" (a result might be it: pick one) or "nomatch" (nothing anywhere looks like it: the
    person is asked for another title / author or a link, so Dielify can look again). Both are put to a parent;
    only "Keep my files' details" ("kept") ends the asking (Josh, 2 Dec 2026: "don't just abandon it")."""
    return "needs" if plausible(cands) else "nomatch"


def doubts(r: dict) -> list[str]:
    """Why a book's details might be wrong (an automatic match to look at): words for the person; [] = fine."""
    chosen = json.loads(r.get("chosen") or "{}")
    m = chosen.get("matched")
    if not m or r.get("match_state") not in ("auto", "picked") or chosen.get("confirmed"):
        return []
    meta = json.loads(r.get("file_meta") or "{}")
    c = next((x for x in json.loads(r.get("candidates") or "[]") if x.get("key") == m.get("key")), None)
    out = []
    if m.get("book_only"):
        return out   # only the book's details were taken: the recording was never meant to agree
    if meta.get("asin") and c and c.get("asin") and c["asin"] != meta["asin"]:
        out.append(f"your files say Audible {meta['asin']}, the match is {c['asin']}")
    if c and c.get("duration_s") and r.get("duration_s"):
        diff = abs(c["duration_s"] - r["duration_s"])
        if diff > max(600, 0.05 * r["duration_s"]):
            out.append(f"{round(diff / 60)} min {'longer' if c['duration_s'] > r['duration_s'] else 'shorter'} than your files")
    elif c is not None and not c.get("duration_s") and not (meta.get("asin") and c.get("asin") == meta.get("asin")):
        out.append(f"matched from {m.get('source')}, which doesn't know the length")
    if meta.get("asin") and not (m.get("source") or "").startswith("Audible"):
        out.append(f"your files have an Audible id ({meta['asin']}) but the details came from {m.get('source')}")
    return out


def default_fields(r: dict, d: dict, c: dict) -> list[str]:
    """What a match takes unless the person says otherwise: empty fields and the cover; chapters only when the
    lengths match and the book has no real chapters of its own; the title only when it came from file names."""
    meta = json.loads(r.get("file_meta") or "{}")
    if c.get("book_only"):
        out = ["cover"] if c.get("cover_url") and not r.get("cover") else []   # the recording's own cover stays
        for f in BOOK_FIELDS:
            if c.get(f) in (None, "", []):
                continue
            if f in ("title", "authors") and meta.get("asin"):
                continue
            out.append(f)
        return out
    out = ["cover"] if c.get("cover_url") else []
    for f in FIELDS:
        if f in ("cover", "chapters"):
            continue
        if c.get(f) in (None, "", []):
            continue
        if f in ("title", "authors"):
            if not meta.get("asin") and (f not in meta or f == "title" or f in (meta.get("_guessed") or [])):
                out.append(f)  # a better title than a file name; an author from the provider when the files had none
            continue
        if d.get(f) in (None, "", []) or f in (meta.get("_guessed") or []) or f in ("series", "genres", "narrators", "description", "abridged", "explicit"):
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
            who = author if author is not None else (d.get("authors") or [None])[0]
            if author is None and "authors" in (d.get("_guessed") or []):
                # the author is only a guess from the folders: ask by the title first
                cands += search_providers(plain or "", None)
                if not any(_sim(plain, c.get("title")) >= 0.85 for c in cands):
                    cands += search_providers(plain or "", who)
            else:
                cands += search_providers(plain or "", who)
            if not title and not any(_sim(x, c.get("title")) >= 0.85
                                     for c in cands for x in [plain] + (d.get("_titles") or [])):
                for alt in (d.get("_titles") or [])[:3]:   # the files' other names (folder, file name, tags)
                    if _sim(alt, plain) < 0.85:
                        cands += search_providers(alt, None)
                        if any(_sim(alt, c.get("title")) >= 0.85 for c in cands):
                            break
    # the book's own names, narrators and genre ("Audio Drama"): never the folders it sits in
    hint = " ".join([Path(r["relpath"]).name] + (d.get("narrators") or []) + (d.get("genres") or []) + (d.get("_titles") or []))
    found = score(cands, d, r["duration_s"], hint)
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
    if c.get("book_only") and chosen.get("series"):
        chosen["series"] = [{**x, "name": _ORDER.sub("", x.get("name") or "") or x.get("name")} for x in chosen["series"]]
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
    if c.get("book_only"):
        chosen["matched"]["book_only"] = True
    books.set_chosen(bid, chosen, state)
    return {"note": note}


def confirm(bid: str) -> None:
    """The person says the match is right: it stays, and isn't listed as worth a look any more."""
    r = books.row(bid)
    if r is None:
        raise MatchError("That book isn't here any more")
    chosen = json.loads(r["chosen"] or "{}")
    chosen["confirmed"] = True
    books.set_chosen(bid, chosen, "picked" if r["match_state"] == "auto" else r["match_state"])


def reset_for_rebuild(store: str, keep_picks: bool = True) -> int:
    """Forget what was worked out about every book (details read from the files, matches, covers fetched, series
    lists) so the next scan reads them all again and matching starts over. Your order / files turned off stay; hand
    picks stay when keep_picks. Who it's for, places, bookmarks, listening time and collections aren't touched.
    Returns how many books will be matched again."""
    n = 0
    with connect() as conn:
        rows = [dict(x) for x in conn.execute("SELECT id, chosen, match_state FROM books WHERE store = ?", (store,))]
        for r in rows:
            chosen = json.loads(r["chosen"] or "{}")
            if keep_picks and r["match_state"] in ("picked", "kept"):
                conn.execute("UPDATE books SET file_meta = '{}' WHERE id = ?", (r["id"],))
                continue
            keep = {k: v for k, v in chosen.items() if k in ("file_order", "files_off")}
            conn.execute("UPDATE books SET file_meta = '{}', chosen = ?, candidates = NULL, match_state = 'none', "
                         "matched_at = NULL WHERE id = ?", (json.dumps(keep), r["id"]))
            (books.covers_dir() / f"{r['id']}-m.jpg").unlink(missing_ok=True)
            n += 1
        conn.execute("DELETE FROM book_series_catalog")
    log.info("Books: rebuilding %d books' details from scratch", n)
    return n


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
        was_kept = json.loads(books.row(x["id"])["chosen"] or "{}").pop("_was_kept", False)
        win = clear_winner(found) or book_winner(found)
        if was_kept:
            # "keep my files' details" before: only a book found for sure changes it; otherwise it stays as it was
            r = books.row(x["id"])
            chosen = json.loads(r["chosen"] or "{}")
            chosen.pop("_was_kept", None)
            books.set_chosen(x["id"], chosen, "kept")
            # a recording match was there before (and turned down, or not found); the book's details are new
            if win and win.get("book_only"):
                apply(x["id"], win["key"], None, state="auto")
            done += 1
            continue
        if win:
            apply(x["id"], win["key"], None, state="auto")
        else:
            with connect() as conn:
                state = state_after(found)
                conn.execute("UPDATE books SET match_state = ? WHERE id = ?", (state, x["id"]))
            if True:   # needs or nomatch: both are asked about
                needs[x["store"]] = needs.get(x["store"], 0) + 1
        done += 1
    for store in needs:
        notice_needs(store)
    return done


REMATCH_V = 3   # 3: recordings no shop sells get the book's details (4 Dec 2026)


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
        if r["match_state"] == "kept" and not chosen.get("matched") and REMATCH_V >= 3:
            books.set_chosen(r["id"], {**chosen, "_was_kept": True}, "none")
            n += 1
            continue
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
        n = conn.execute("SELECT COUNT(*) FROM books WHERE store = ? AND match_state IN ('needs', 'nomatch')",
                         (store,)).fetchone()[0]
    key = f"books-needs-match:{store.casefold()}"
    if n:
        notices.post(key, store, f"{n} audiobook{'s' if n != 1 else ''} need{'' if n != 1 else 's'} a match",
                     "Dielify wasn't sure which book some are, or couldn't find them. Open Books > Needs a match: pick the "
                     "right one, or give another title or the Audible link so it can look again.",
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
