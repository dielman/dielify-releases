"""A series' books you don't have (Josh, 2 Dec 2026: "fill out series with missing books ... an indication that we
don't have it in our library").

Audible knows every book in a series: one of your books with an Audible id (ASIN) gives the series' own id, which
lists its members in order. Kept for a week in book_series_catalog. Only Audible's public catalogue is asked (the
Australian store first, then the US one); nothing about you is sent."""

from __future__ import annotations

import json
import logging
import re
import time

import requests

from . import __version__, books
from .library import connect

log = logging.getLogger(__name__)
FRESH_S = 7 * 24 * 3600
TIMEOUT_S = 10
STORES = ((".com.au", "au"), (".com", "us"))
UA = {"User-Agent": f"Dielify/{__version__} (+https://github.com/dielman/dielify-releases)"}


def _get(url: str, params: dict) -> dict:
    r = requests.get(url, params=params, headers=UA, timeout=TIMEOUT_S)
    r.raise_for_status()
    return r.json()


def _members(asins: list[str], name: str) -> list[dict] | None:
    """The series' books (Audible), from any of these books' ids; None if Audible doesn't know it."""
    want = books.series_key(name)
    for tld, region in STORES:
        for asin in asins[:3]:
            try:
                p = _get(f"https://api.audible{tld}/1.0/catalog/products/{asin}", {"response_groups": "series"}).get("product") or {}
            except (requests.RequestException, ValueError):
                continue
            ser = next((x for x in p.get("series") or [] if books.series_key(x.get("title") or "") == want), None)
            if not ser:
                continue
            try:
                sp = _get(f"https://api.audible{tld}/1.0/catalog/products/{ser['asin']}",
                          {"response_groups": "relationships"}).get("product") or {}
                rel = [x for x in sp.get("relationships") or [] if x.get("relationship_type") == "series" and x.get("asin")]
                if not rel:
                    continue
                info = _get(f"https://api.audible{tld}/1.0/catalog/products",
                            {"asins": ",".join(x["asin"] for x in rel[:50]),
                             "response_groups": "product_desc,media,contributors,product_attrs"}).get("products") or []
            except (requests.RequestException, ValueError) as e:
                log.info("Series %s on Audible%s: %s", name, tld, e)
                continue
            by = {x["asin"]: x for x in info}
            out = []
            for x in rel:
                p2 = by.get(x["asin"]) or {}
                imgs = p2.get("product_images") or {}
                out.append({"asin": x["asin"], "seq": books._seq(x.get("sequence")),
                            "title": p2.get("title") or "", "subtitle": p2.get("subtitle"),
                            "authors": [a.get("name") for a in p2.get("authors") or [] if a.get("name")],
                            "released": p2.get("release_date") or p2.get("issue_date"),
                            "cover": imgs.get("500") or next(iter(imgs.values()), None),
                            "link": f"https://www.audible{tld}/pd/{x['asin']}", "region": region})
            return [m for m in out if m["title"]]
    return None


def members(name: str, asins: list[str]) -> list[dict]:
    """The series' books on Audible (kept a week); [] when it can't be found (offline, no Audible ids)."""
    key = books.series_key(name)
    with connect() as conn:
        row = conn.execute("SELECT members, fetched_at FROM book_series_catalog WHERE series_key = ?", (key,)).fetchone()
    if row and time.time() - row["fetched_at"] < FRESH_S:
        return json.loads(row["members"] or "[]")
    if not asins:
        return json.loads(row["members"]) if row else []
    try:
        found = _members(asins, name)
    except Exception as e:  # noqa: BLE001 - only extra: the series page works without it
        log.info("Series %s: %s", name, e)
        found = None
    if found is None:
        if row:
            return json.loads(row["members"] or "[]")
        found = []
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO book_series_catalog (series_key, members, fetched_at) VALUES (?, ?, ?)",
                     (key, json.dumps(found), time.time()))
    return found


def _title_key(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def missing(name: str, have: list[dict]) -> list[dict]:
    """The series' books that aren't among `have` (books.details() of yours in the series), in series order."""
    asins = [d.get("asin") for d in have if d.get("asin")]
    ours_asin = {a.upper() for a in asins}
    ours_title = {_title_key(d.get("title") or "") for d in have}
    out = [m for m in members(name, asins)
           if m["asin"].upper() not in ours_asin and _title_key(m["title"]) not in ours_title]
    out.sort(key=lambda m: (books.seq_value(m["seq"]), m["title"].casefold()))
    return out
