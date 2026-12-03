"""Audiobooks (1.2, Josh 30 Nov 2026). Plan and Audiobookshelf comparison: docs/ROADMAP.md, docs/AUDIOBOOKS-PARITY.md.

- Books live in a folder of their own, never inside the music folder: <audiobooks folder>/<store>/..., laid out like
  Audiobookshelf's: Author/Series/Book/ or Author/Book/ (a folder of files, Disc / CD subfolders allowed) or a single
  file (.m4b ...). Folder names may carry "1 - " (series number), "1994 - " (year), "{Narrator}" and "[ASIN]".
- Details, strongest first: chosen (a match or an edit, in the database), then OPF, desc.txt / reader.txt, the audio
  tags, the folder names. Clearing chosen gives the files' own details back ("undo").
- Chapters: a single file's own chapters (MP4 / MP3 / Vorbis), else each file of a folder is a chapter; a match can
  bring Audible's chapters (bookmatch.py). Positions are seconds into the whole book.
- Who it's for: book_shelf. A parent's import goes on the shelves they tick; a kid's import on theirs only; books found
  by a scan go on the shelf of the store's owner.
- Books are never music: no plays, thumbs, playlists, Jams or discovery.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from .library import connect, people, person
from .paths import app_data_dir, safe_name

log = logging.getLogger(__name__)

AUDIO = {".m4b", ".m4a", ".mp3", ".opus", ".ogg", ".oga", ".flac", ".aac", ".mp4"}
IMAGES = (".jpg", ".jpeg", ".png", ".webp")
CONTENT_TYPES = {".m4b": "audio/mp4", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac",
                 ".mp3": "audio/mpeg", ".opus": "audio/ogg", ".ogg": "audio/ogg", ".oga": "audio/ogg",
                 ".flac": "audio/flac"}
DISC = re.compile(r"^(disc|disk|cd)\s*\d+", re.I)
STAGING = ".dielify-import"
UNKNOWN = "Unknown author"   # the folder for imported books with no author
SCAN_EVERY_S = 6 * 3600
FINISHED_LEFT_S = 30         # within this of the end = finished
EDITABLE = ("title", "subtitle", "authors", "narrators", "series", "genres", "publisher", "year", "description",
            "isbn", "asin", "language", "explicit", "abridged")


# --- where -------------------------------------------------------------------------------------------------

def folder(store: str, s=None) -> Path:
    from . import settings as settings_mod
    return (s or settings_mod.load()).books_folder(store)


def ensure_folder() -> Path:
    from . import settings as settings_mod
    s = settings_mod.load()
    if not s.books_root:
        s = settings_mod.set_value("books_root", str(s.default_books_root()))
    return Path(s.books_root)


def book_id(store: str, rel: str) -> str:
    return "bk" + hashlib.sha1(f"{store.casefold()}|{rel}".encode("utf-8"), usedforsecurity=False).hexdigest()[:14]


def covers_dir() -> Path:
    d = app_data_dir() / "book_covers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def owner_of(store: str) -> str:
    """The parent whose folder (store) it is."""
    for p in people():
        if p["profile"].casefold() == store.casefold():
            return p["profile"]
    return store


# --- reading files ---------------------------------------------------------------------------------------

def _natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def split_names(text: str | None) -> list[str]:
    if not text:
        return []
    parts = re.split(r"\s*(?:;|&|/|,| and )\s*", text.strip())
    return [p for p in (x.strip() for x in parts) if p]


DESCRIBE_V = 5   # bump when describe() reads more: every book is read again once (scan)
# 5 (2 Dec 2026): where a book sits in the folders is only a guess ("_guessed"); a company in the album-artist tag
#   isn't the author
# 3 (2 Dec 2026): books sharing one album tag in a folder (Narnia's 7 radio dramas) are a series, not one title

_ABRIDGED = re.compile(r"\s*[\(\[]\s*(un)?abridged\s*[\)\]]\s*$", re.I)
_NUM = r"(\d+(?:\.\d+)?)"
# "Title: Book 3 of A Song of Ice and Fire", "Title_ Book 3 of ..." (Libation turns ':' into '_')
_BOOK_OF = re.compile(r"^(?P<t>.+?)\s*(?:[:_꞉：]|\s-)\s+(?:book|volume|vol\.?|part)\s+" + _NUM.replace("(", "(?P<n>", 1) +
                      r"\s+of\s+(?P<s>.+?)$", re.I)
# "Title: Expeditionary Force, Book 8", "Title - Series, Book 4", "Title_ Series Book 2"
_SERIES_BOOK = re.compile(r"^(?P<t>.+?)\s*(?:[:_꞉：]|\s-)\s+(?P<s>[^:_꞉：]+?),?\s+(?:book|volume|vol\.?|part|#)\s*" +
                          _NUM.replace("(", "(?P<n>", 1) + r"$", re.I)
# a subtitle that is only the series: "Expeditionary Force, Book 8" / "Book 3 of A Song of Ice and Fire"
_ONLY_SERIES = re.compile(r"^(?:(?P<s1>.+?),?\s+(?:book|volume|vol\.?|#)\s*(?P<n1>\d+(?:\.\d+)?)|"
                          r"(?:book|volume|vol\.?)\s+(?P<n2>\d+(?:\.\d+)?)\s+of\s+(?P<s2>.+))$", re.I)
NOT_AUTHORS = {"dl", "downloads", "download", "new", "incoming", "import", "imports", "audiobooks", "audiobook", "books",
               "unsorted", "misc", "other", "temp", "tmp", "to sort", "libation"}


_FORMAT_TAIL = re.compile(r"[\s_\-]*[\(\[]?\b(?:mp3|m4b|m4a|aac|flac|audio ?book)\b[\)\]]?\s*$", re.I)


def clean_title(text: str | None) -> str | None:
    """A title without "(Unabridged)", a trailing "mp3" and the like."""
    if not text:
        return text
    t = _ABRIDGED.sub("", text).strip() or text
    return _FORMAT_TAIL.sub("", t).strip() or t


# Folders that only hold the files (Harry Potter/Audio/...): never a series' name
NOT_SERIES = {"audio", "mp3", "m4b", "m4a", "audiobook", "audiobooks", "books", "files", "media", "cd", "cds", "disc",
              "discs", "full cast", "unabridged", "abridged", "dl", "downloads"}


def split_title_series(text: str | None) -> tuple[str | None, dict | None]:
    """'Babylon's Ashes: The Expanse, Book 6 (Unabridged)' -> ("Babylon's Ashes", {name: The Expanse, seq: 6}).
    Also "Book 3 of A Song of Ice and Fire" and Libation's file names ('_' for ':'). No series: (clean title, None)."""
    if not text:
        return text, None
    t = clean_title(re.sub(r"\s*\[[A-Z0-9]{10}\]\s*", " ", text)).strip()
    t = _WORD_NUM.sub(lambda m: f"{m.group(1)} {WORDS[m.group(2).casefold()]}", t)   # "Book One" -> "Book 1"
    for pat in (_BOOK_OF, _SERIES_BOOK):
        m = pat.match(t)
        if m and m.group("t").strip() and m.group("s").strip():
            name = m.group("s").strip(" ,-_")
            if 1 < len(name) <= 120:
                return m.group("t").strip(" -_:"), {"name": name, "seq": _seq(m.group("n"))}
    return t.replace("꞉", ":").replace("：", ":"), None


WORDS = {w: i + 1 for i, w in enumerate(("one two three four five six seven eight nine ten eleven twelve thirteen "
                                          "fourteen fifteen sixteen seventeen eighteen nineteen twenty").split())}
_WORD_NUM = re.compile(r"\b(book|volume|vol\.?|part)\s+(" + "|".join(WORDS) + r")\b", re.I)
# file / folder names: "Author - Series 01 - Title", "Author-Series 3-Title", "Series 01 - Title"
_NAME_SERIES = re.compile(r"^(?P<a>[^-]+?)\s*-\s*(?P<s>[^-\d][^-]*?)\s+(?P<n>\d{1,3}(?:\.\d)?)\s*-\s*(?P<t>[^-\s].*)$")


def series_from_name(name: str | None) -> tuple[str | None, dict | None]:
    """A file or folder name: the patterns titles use, then "Author - Series 01 - Title" (like Audiobookshelf)."""
    title, ser = split_title_series(name)
    if ser or not name:
        return title, ser
    m = _NAME_SERIES.match(re.sub(r"\s*\[[A-Z0-9]{10}\]\s*", " ", name).strip())
    if m and len(m.group("s").strip()) > 1:
        return m.group("t").strip(), {"name": m.group("s").strip(), "seq": _seq(m.group("n"))}
    return title, None


def series_only(text: str | None) -> dict | None:
    """A subtitle tag that is just the series: 'Expeditionary Force, Book 8'."""
    m = _ONLY_SERIES.match(clean_title(text or "").strip())
    if not m:
        return None
    name, n = (m.group("s1"), m.group("n1")) if m.group("s1") else (m.group("s2"), m.group("n2"))
    name = (name or "").strip(" ,-_")
    return {"name": name, "seq": _seq(n)} if 1 < len(name) <= 120 else None


def read_abs_metadata(path: Path) -> dict:
    """Audiobookshelf's metadata.json beside a book: title, authors, narrators, series ("Bobiverse #2"), ..."""
    try:
        j = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(j, dict):
        return {}
    out: dict = {}
    names = lambda v: [str(x).strip() for x in (v or []) if str(x).strip()] if isinstance(v, list) else split_names(v)  # noqa: E731
    for k in ("title", "subtitle", "description", "publisher", "isbn", "asin", "language"):
        if isinstance(j.get(k), str) and j[k].strip():
            out[k] = j[k].strip()
    if j.get("authors"):
        out["authors"] = names(j["authors"])
    if j.get("narrators"):
        out["narrators"] = names(j["narrators"])
    if j.get("genres"):
        out["genres"] = names(j["genres"])[:4]
    if j.get("publishedYear"):
        out["year"] = str(j["publishedYear"])[:4]
    ser = []
    for x in j.get("series") or []:
        x = str(x).strip()
        m = re.match(r"^(.*?)\s*#\s*(\d+(?:\.\d+)?)\s*$", x)
        ser.append({"name": m.group(1).strip(), "seq": _seq(m.group(2))} if m else {"name": x, "seq": None})
    if ser:
        out["series"] = [s for s in ser if s["name"]]
    return out


# Album-artist tags that name a company / production, not a person ("Focus on the Family Radio Theatre")
NOT_A_PERSON = re.compile(r"radio|theat(?:re|er)|production|publishing|publisher|audio\b|audiobooks?\b|records|"
                          r"studios?|\bbbc\b|various|\bmedia\b|entertainment|\bltd\b|\binc\b|\bllc\b|focus on", re.I)
PART_LIKE = re.compile(r"^\s*(?:chapter|part|track|disc|cd|kapitel|file|audio)?\s*\d*\s*$|^\s*(?:chapter|part|track|disc|cd)\s*\d+\b", re.I)
_BY = re.compile(r"^(?P<t>.+?)\s+by\s+(?P<a>[^()\[\]]+?)\s*$", re.I)


def _folder_author(parts: tuple[str, ...]) -> tuple[list[str], int | None]:
    """A guess at the author from the folders a book sits in: the nearest "... by Author" folder, else the top folder
    (Author/Book). Only a guess: matching never holds it against a result. Returns (authors, index of that folder)."""
    for i in range(len(parts) - 2, -1, -1):
        m = _BY.match(parts[i])
        if m:
            return split_names(m.group("a")), i
    top = parts[0].strip()
    if len(parts) >= 2 and top.casefold() != UNKNOWN.casefold() and top.casefold() not in NOT_AUTHORS and not NOT_A_PERSON.search(top):
        return split_names(top), 0
    return [], None


def parse_folder_name(name: str) -> dict:
    """Audiobookshelf's folder-name rules: '[ASIN]', '{Narrator}', '1 - ' / 'Vol 1 - ' / '1. ' (series number),
    '1994 - ' (year)."""
    out: dict = {}
    m = re.search(r"\[([A-Z0-9]{10})\]", name)
    if m:
        out["asin"] = m.group(1)
        name = name.replace(m.group(0), " ")
    m = re.search(r"\{([^}]+)\}", name)
    if m:
        out["narrators"] = split_names(m.group(1))
        name = name.replace(m.group(0), " ")
    name = re.sub(r"\s+", " ", name).strip()
    m = re.match(r"^(?:(?:vol(?:ume)?|book)\.?\s*)?(\d+(?:\.\d+)?)\s*(?:-|\.)\s+(.*)$", name, re.I)
    if m and not (len(m.group(1)) == 4 and 1000 < float(m.group(1)) < 2200):
        out["series_seq"] = m.group(1)
        name = m.group(2)
    m = re.match(r"^((?:1[0-9]|20|21)\d\d)\s*-\s+(.*)$", name)
    if m:
        out["year"] = m.group(1)
        name = m.group(2)
    # "J.K. Rowling (1997) Harry Potter and the Philosopher's Stone (Various Artists)": author (year) title (reader)
    m = re.match(r"^([^()\d][^()]*?)\s*\(((?:1[0-9]|20|21)\d\d)\)\s*(.+?)(?:\s*\(([^()]+)\))?$", name)
    if m:
        out["authors"] = split_names(m.group(1))
        out["year"] = m.group(2)
        name = m.group(3)
        if m.group(4) and not re.search(r"abridged|mp3|m4b", m.group(4), re.I):
            out["narrators"] = split_names(m.group(4))
    out["title"] = name.strip(" -") or None
    return out


def _first(v):
    if isinstance(v, list):
        v = v[0] if v else None
    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def read_file(path: Path) -> dict:
    """Length, the tags that matter for books, chapters [(start_s, title)] and the embedded cover (bytes)."""
    import mutagen
    f = mutagen.File(path)
    if f is None:
        raise ValueError(f"Not an audio file: {path.name}")
    out: dict = {"duration_s": float(getattr(f.info, "length", 0) or 0), "chapters": [], "cover": None}
    t = f.tags
    kind = type(f).__name__
    g = lambda *keys: next((_first(t.get(k)) for k in keys if t is not None and t.get(k)), None)  # noqa: E731
    if kind in ("MP4", "EasyMP4"):
        out.update(title=g("\xa9nam"), album=g("\xa9alb"), artist=g("\xa9ART"), albumartist=g("aART"),
                   composer=g("\xa9wrt"), genre=g("\xa9gen"), date=g("\xa9day"),
                   description=g("ldes", "desc", "\xa9cmt"), subtitle=g("----:com.apple.iTunes:SUBTITLE"),
                   asin=g("----:com.apple.iTunes:ASIN", "----:com.apple.iTunes:AUDIBLE_ASIN", "----:com.apple.iTunes:CDEK"),
                   isbn=g("----:com.apple.iTunes:ISBN"), series=g("----:com.apple.iTunes:SERIES", "\xa9mvn"),
                   series_part=g("----:com.apple.iTunes:SERIES-PART", "----:com.apple.iTunes:SERIES_PART"),
                   language=g("----:com.apple.iTunes:LANGUAGE"))
        trk = t.get("trkn") if t else None
        out["track"] = trk[0][0] if trk else None
        dsk = t.get("disk") if t else None
        out["disc"] = dsk[0][0] if dsk else None
        covr = t.get("covr") if t else None
        out["cover"] = bytes(covr[0]) if covr else None
        try:
            out["chapters"] = [(float(c.start), c.title or "") for c in (f.chapters or [])]
        except Exception:  # noqa: BLE001 - no chapter list
            pass
    elif kind in ("MP3", "EasyMP3"):
        def tx(*names):
            for n in names:
                for fr in (t.getall(f"TXXX:{n}") if t else []):
                    if fr.text:
                        return _first(fr.text)
            return None
        tt = lambda k: _first(t[k].text) if t is not None and k in t else None  # noqa: E731
        comm = t.getall("COMM") if t else []
        out.update(title=tt("TIT2"), album=tt("TALB"), artist=tt("TPE1"), albumartist=tt("TPE2"), composer=tt("TCOM"),
                   genre=tt("TCON"), date=tt("TDRC") or tt("TYER"), subtitle=tt("TIT3"),
                   description=_first(comm[0].text) if comm else None, asin=tx("ASIN", "AUDIBLE_ASIN", "asin"),
                   isbn=tx("ISBN", "isbn"), series=tx("SERIES", "series") or tt("MVNM"),
                   series_part=tx("SERIES-PART", "series-part") or tt("MVIN"), language=tt("TLAN"))
        try:
            out["track"] = int(str(tt("TRCK") or "").split("/")[0])
        except ValueError:
            out["track"] = None
        try:
            out["disc"] = int(str(tt("TPOS") or "").split("/")[0])
        except ValueError:
            out["disc"] = None
        pics = t.getall("APIC") if t else []
        out["cover"] = pics[0].data if pics else None
        chaps = []
        for ch in (t.getall("CHAP") if t else []):
            title = ""
            for sub in getattr(ch, "sub_frames", {}).values():
                if getattr(sub, "FrameID", "") == "TIT2" and sub.text:
                    title = str(sub.text[0])
            chaps.append((ch.start_time / 1000.0, title))
        out["chapters"] = sorted(chaps)
    else:  # Vorbis comments: ogg / opus / flac
        out.update(title=g("title"), album=g("album"), artist=g("artist"), albumartist=g("albumartist"),
                   composer=g("composer"), genre=g("genre"), date=g("date"), description=g("description", "comment"),
                   subtitle=g("subtitle"), asin=g("asin", "audible_asin"), isbn=g("isbn"), series=g("series", "mvnm"),
                   series_part=g("series-part", "series_part", "mvin"), language=g("language"))
        for k, key in (("track", "tracknumber"), ("disc", "discnumber")):
            try:
                out[k] = int(str(g(key) or "").split("/")[0])
            except ValueError:
                out[k] = None
        pics = getattr(f, "pictures", None)
        out["cover"] = pics[0].data if pics else None
        if t is not None:
            chaps = []
            for k in list(t.keys()):
                m = re.fullmatch(r"chapter(\d+)", k, re.I)
                if m:
                    hms = _first(t.get(k)) or ""
                    try:
                        h, mi, sec = hms.split(":")
                        start = int(h) * 3600 + int(mi) * 60 + float(sec)
                    except ValueError:
                        continue
                    chaps.append((start, g(f"{k}name", f"{k.upper()}NAME") or ""))
            out["chapters"] = sorted(chaps)
    return out


def read_opf(path: Path) -> dict:
    """Calibre / OPF metadata (title, creators, narrators, series ...)."""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return {}
    out: dict = {"authors": [], "narrators": []}
    for el in root.iter():
        tag = el.tag.split("}")[-1].lower()
        text = (el.text or "").strip()
        role = next((v for k, v in el.attrib.items() if k.split("}")[-1] == "role"), "")
        if tag == "title" and text and "title" not in out:
            out["title"] = text
        elif tag == "creator" and text:
            (out["narrators"] if role in ("nrt", "narrator") else out["authors"]).append(text)
        elif tag == "description" and text:
            out["description"] = re.sub(r"<[^>]+>", " ", text).strip()
        elif tag == "publisher" and text:
            out["publisher"] = text
        elif tag == "language" and text:
            out["language"] = text
        elif tag == "date" and text[:4].isdigit():
            out["year"] = text[:4]
        elif tag == "subject" and text:
            out.setdefault("genres", []).append(text)
        elif tag == "identifier" and text:
            scheme = next((v for k, v in el.attrib.items() if k.split("}")[-1] == "scheme"), "").lower()
            if scheme == "isbn" or re.fullmatch(r"97[89]\d{10}|\d{9}[\dX]", text):
                out["isbn"] = text
            elif scheme in ("asin", "audible") or re.fullmatch(r"B0[A-Z0-9]{8}", text):
                out["asin"] = text
        elif tag == "meta":
            name = el.attrib.get("name", "")
            if name == "calibre:series":
                out["series_name"] = el.attrib.get("content")
            elif name == "calibre:series_index":
                out["series_seq"] = el.attrib.get("content")
    return {k: v for k, v in out.items() if v}


def _cut(v: str | None, n: int = 5000) -> str | None:
    return v[:n] if v else None


def _seq(v) -> str | None:
    if v is None:
        return None
    v = str(v).strip()
    m = re.match(r"^\d+(?:\.\d+)?", v)
    return m.group(0).lstrip("0") or "0" if m else (v or None)


# --- finding books ----------------------------------------------------------------------------------------

def find_books(root: Path) -> list[tuple[str, list[Path]]]:
    """(relpath of the book, its files in play order) for every book under a store's folder."""
    out: list[tuple[str, list[Path]]] = []
    if not root.is_dir():
        return out
    for dirpath, dirs, files in os.walk(root):
        d = Path(dirpath)
        dirs[:] = sorted((x for x in dirs if not x.startswith(".")), key=_natural)
        audio = sorted((d / f for f in files if Path(f).suffix.lower() in AUDIO), key=lambda p: _natural(p.name))
        discs = [x for x in dirs if DISC.match(x)]
        disc_files = [f for x in discs for f in sorted(((d / x) / n for n in os.listdir(d / x)
                                                         if Path(n).suffix.lower() in AUDIO), key=lambda p: _natural(p.name))]
        rel = d.relative_to(root)
        if d == root:  # single-file books may sit loose at the top
            out += [(f.name, [f]) for f in audio]
            continue
        if not audio and not disc_files:
            continue
        if audio and not disc_files and len(audio) > 1 and all(f.suffix.lower() == ".m4b" for f in audio):
            out += [((rel / f.name).as_posix(), [f]) for f in audio]  # Author/Book One.m4b, Author/Book Two.m4b
            dirs[:] = [x for x in dirs if not DISC.match(x)]
            continue
        out.append((rel.as_posix(), audio + disc_files))
        dirs[:] = []  # a book folder: nothing below it is another book
    return out


def _order(files: list[Path], infos: list[dict]) -> list[int]:
    def key(i):
        f, info = files[i], infos[i]
        disc_dir = next((int(re.search(r"\d+", p).group(0)) for p in f.parent.parts[-1:] if DISC.match(p)), 0)
        return (disc_dir or info.get("disc") or 0, info.get("track") or 10**6, _natural(f.name))
    return sorted(range(len(files)), key=key)


SERIES_ENTRY = re.compile(r"^\s*(?:[^\d\-–:]*?)(\d+(?:\.\d+)?)\s*[-–:.)]\s*(.+?)\s*$")


def _names_it(name: str, album: str) -> bool:
    """The file / folder name carries the album's words: the album is this book's title after all (two editions of
    "Leviathan Wakes" side by side), not a collection's name."""
    norm = lambda x: " ".join(re.sub(r"[^a-z0-9]+", " ", (x or "").lower()).split())  # noqa: E731
    a, n = norm(album), norm(re.sub(r"\[[A-Z0-9]{10}\]", " ", name or ""))
    # Libation names folders after the title cut short ("Thrawn [B077Y7PGBC]" for "Thrawn: Alliances (Star Wars)")
    return bool(a) and (a in n or (len(n) >= 4 and n in a))


def shared_albums(root: Path, found: list[tuple[str, list[Path]]]) -> dict[str, set[str]]:
    """Per folder: album tags that two or more of its single-file books share. Such an album is the series' name
    (seven Narnia radio dramas all tagged "Chronicles of Narnia (Audio Drama)"), not each book's title."""
    by_folder: dict[str, list[Path]] = {}
    for rel, files in found:
        if files and (len(files) == 1 or Path(rel).suffix.lower() not in AUDIO):   # single-file books and book folders
            by_folder.setdefault(Path(rel).parent.as_posix(), []).append(files[0])
    out: dict[str, set[str]] = {}
    for folder_rel, fs in by_folder.items():
        if len(fs) < 2:
            continue
        albums = []
        for f in fs:
            try:
                albums.append((read_file(f).get("album") or "").strip())
            except Exception:  # noqa: BLE001 - unreadable: not counted
                albums.append("")
        same = {a for a in albums if a and albums.count(a) > 1}
        if same:
            out[folder_rel] = same
    return out


def describe(root: Path, rel: str, files: list[Path], shared: set[str] | None = None) -> tuple[dict, list[dict], bytes | None]:
    """file_meta (details + chapters), the files in order with their lengths, and the embedded cover. `shared` =
    album tags this book's folder-mates share (then the album is the series and the book its own title)."""
    infos = []
    for f in files:
        try:
            infos.append(read_file(f))
        except Exception as e:  # noqa: BLE001 - a broken file: length 0, still listed
            log.info("Books: can't read %s: %s", f, e)
            infos.append({"duration_s": 0.0, "chapters": [], "cover": None})
    order = _order(files, infos)
    files = [files[i] for i in order]
    infos = [infos[i] for i in order]
    single = len(files) == 1
    parts = Path(rel).parts
    book_dir = files[0].parent if not single or Path(rel).suffix.lower() not in AUDIO else None
    if book_dir is not None and DISC.match(book_dir.name):
        book_dir = book_dir.parent
    # 1. folder names
    name = Path(rel).stem if (single and Path(rel).suffix.lower() in AUDIO) else Path(rel).name
    meta: dict = parse_folder_name(name)
    guessed: set[str] = set()   # taken from where the book sits in the folders: a guess, never held against a match
    if not meta.get("authors"):   # the book's own folder name ("Author (Year) Title") knows better
        fa, _ = _folder_author(parts)
        if fa:
            meta["authors"] = fa
            guessed.add("authors")
    if len(parts) >= 3 and parts[-2].strip().casefold() not in NOT_SERIES:
        m = _BY.match(parts[-2])
        meta["series"] = [{"name": m.group("t").strip() if m else parts[-2], "seq": meta.pop("series_seq", None)}]
        guessed.add("series")
    elif "series_seq" in meta:
        meta.pop("series_seq")
    # 2. tags (the first file)
    t = infos[0]
    # a book in its own folder: the album tag or the folder's name (a file's own title is a chapter's); a loose
    # single file (Author/Book.m4b): its album or title tag
    loose = Path(rel).suffix.lower() in AUDIO
    # one file alone in its folder: its own title tag names the book too (unless it's a "Part 1" / "Chapter 3")
    own_title = t.get("title") if (loose or single) and not PART_LIKE.match(t.get("title") or "") else None
    tag_title = (t.get("album") or own_title) or None
    if not loose and shared and (t.get("album") or "").strip() in shared and not _names_it(name, t["album"]):
        tag_title = None   # several book folders side by side with one album tag: each folder's name is its title
    aa = (t.get("albumartist") or "").strip()
    tag_authors = split_names(t.get("artist") if (not aa or (NOT_A_PERSON.search(aa) and t.get("artist"))) else aa)
    if not tag_authors and aa and not NOT_A_PERSON.search(aa):
        tag_authors = split_names(aa)
    tag_narr = [n for n in split_names(t.get("composer")) if n.casefold().replace(" ", "") not in
                {a.casefold().replace(" ", "") for a in tag_authors}]   # composer = the author in some rips
    if tag_authors:
        guessed.discard("authors")
    for k, v in (("title", tag_title), ("subtitle", t.get("subtitle")),
                 ("authors", tag_authors),
                 ("narrators", tag_narr), ("genres", split_names(t.get("genre"))),
                 ("year", (t.get("date") or "")[:4] if (t.get("date") or "")[:4].isdigit() else None),
                 ("description", _cut(t.get("description"))), ("asin", t.get("asin")), ("isbn", t.get("isbn")),
                 ("language", t.get("language"))):
        if v:
            meta[k] = v
    if t.get("series"):
        meta["series"] = [{"name": t["series"], "seq": _seq(t.get("series_part"))}]
        guessed.discard("series")
    if loose and shared and (t.get("album") or "").strip() in shared and not _names_it(files[0].stem, t["album"]):
        # one of several books tagged with the same album: the album is their series, the book is its own title
        # ("CoN2 - The Lion, the Witch and the Wardrobe" -> #2 "The Lion, the Witch and the Wardrobe")
        own = t.get("title") or files[0].stem
        m = SERIES_ENTRY.match(own) or SERIES_ENTRY.match(files[0].stem)
        meta["title"] = m.group(2) if m else own
        seq = _seq(m.group(1)) if m else _seq(t.get("track"))
        if not t.get("series"):
            meta["series"] = [{"name": t["album"].strip(), "seq": seq}]
            guessed.discard("series")
    # the series written into the title, the subtitle or the file name ("Title: Series, Book 6",
    # "Title: Book 3 of Series", Libation's "Title_ Series, Book 8 [ASIN].m4b"), like every other audiobook app
    title_now, from_title = split_title_series(meta.get("title"))
    if not from_title and any((meta.get("title") or "").casefold().startswith(a.casefold()) for a in meta.get("authors") or []):
        title_now, from_title = series_from_name(meta.get("title"))   # "Nathan Hystad - Link 01 - Ethos"
    if title_now:
        meta["title"] = title_now
    from_sub = series_only(t.get("subtitle"))
    if from_sub:
        meta.pop("subtitle", None)
    title_f, from_file = series_from_name(files[0].stem)
    title_d, from_dir = series_from_name(Path(rel).name if not loose else "")
    if from_file and (meta.get("title") or "") in (files[0].stem, clean_title(files[0].stem)):
        meta["title"] = title_f   # the title was only the file's name: "Nathan Hystad - Link 01 - Ethos" -> "Ethos"
    elif from_dir and (meta.get("title") or "") == Path(rel).name:
        meta["title"] = title_d
    found_series = from_title or from_sub or from_file or from_dir
    if found_series and not t.get("series"):
        old = (meta.get("series") or [{}])[0]
        if not old.get("name") or len(parts) < 3:   # a Series folder (Author/Series/Book) still wins
            meta["series"] = [{**found_series, "seq": found_series["seq"] or old.get("seq")}]
            guessed.discard("series")
    # 3. desc.txt / reader.txt, 4. OPF
    if book_dir is not None:
        for fname, key in (("desc.txt", "description"), ("reader.txt", "narrators")):
            p = book_dir / fname
            if p.is_file():
                text = p.read_text(encoding="utf-8", errors="replace").strip()
                if text:
                    meta[key] = split_names(text) if key == "narrators" else _cut(text)
        absj = book_dir / "metadata.json"   # Audiobookshelf's
        if absj.is_file():
            a = read_abs_metadata(absj)
            if a.get("title"):
                a["title"], in_title = split_title_series(a["title"])
                if in_title and not a.get("series"):
                    a["series"] = [in_title]
            meta.update(a)
            guessed -= set(a)
        opf = next(iter(sorted(book_dir.glob("*.opf"))), None)
        if opf:
            o = read_opf(opf)
            if o.get("series_name"):
                meta["series"] = [{"name": o.pop("series_name"), "seq": _seq(o.pop("series_seq", None))}]
                guessed.discard("series")
            o.pop("series_seq", None)
            meta.update(o)
            guessed -= set(o)
    meta.setdefault("title", name)
    # every name the book goes by (tags, file name, folder name): matching tries them all, so it never depends on
    # which of them holds the real title
    alts = []
    for x in (t.get("album"), t.get("title") if not PART_LIKE.match(t.get("title") or "") else None,
              files[0].stem if single else None, name):
        x = clean_title(split_title_series(re.sub(r"^[\d\s._-]+", "", (x or "").replace("_", " ")).strip() or x)[0])
        if x and len(x) > 2 and x.casefold() not in {a.casefold() for a in alts} and not PART_LIKE.match(x):
            alts.append(x)
    if alts:
        meta["_titles"] = alts[:5]
    for a in meta.get("authors") or []:
        m = re.match(rf"^\s*{re.escape(a)}\s*[-–:]\s+(.+)$", meta["title"] or "", re.I)
        if m:
            meta["title"] = m.group(1)   # "Enid Blyton - The Enchanted Wood" -> "The Enchanted Wood"
            break
    meta["title"] = clean_title(meta["title"])
    meta["_v"] = DESCRIBE_V
    if guessed:
        meta["_guessed"] = sorted(guessed)
    # chapters: the file's own, else one per file
    starts, at = [], 0.0
    for info in infos:
        starts.append(at)
        at += info["duration_s"]
    if single and t["chapters"]:
        ch = t["chapters"]
        meta["chapters"] = [{"title": c[1] or f"Chapter {i + 1}", "start_s": round(c[0], 3)} for i, c in enumerate(ch)]
    else:
        meta["chapters"] = [{"title": (info.get("title") if not single else None) or (files[i].stem if not single else meta["title"]),
                             "start_s": round(starts[i], 3)} for i, info in enumerate(infos)]
    meta["chapters_per_file"] = not (single and t["chapters"])
    meta["files"] = [{"relpath": f.relative_to(root).as_posix(), "duration_s": i["duration_s"]} for f, i in zip(files, infos)]
    cover = next((i["cover"] for i in infos if i.get("cover")), None)
    flist = [{"path": f, "duration_s": i["duration_s"], "start_s": starts[n]} for n, (f, i) in enumerate(zip(files, infos))]
    return meta, flist, cover


def folder_cover(root: Path, rel: str) -> Path | None:
    p = root / rel
    d = p if p.is_dir() else p.parent
    if d == root and not p.is_dir():
        return None
    imgs = sorted((x for x in d.iterdir() if x.suffix.lower() in IMAGES), key=lambda x: (
        0 if x.stem.lower() in ("cover", "folder") else 1, x.name.lower())) if d.is_dir() else []
    return imgs[0] if imgs else None


# --- the scan ---------------------------------------------------------------------------------------------

from .watch import BOOKS_LOCK as _scan_lock  # noqa: E402 - scans and imports, one at a time (watch.py)


def scan(store: str, only: str | None = None) -> dict:
    """Find the store's books (or just one, `only` = its relpath), keep the database in step. Books whose files
    are gone are dropped, unless the whole folder is missing (a drive that isn't there)."""
    root = folder(store)
    found = find_books(root)
    if only is not None:
        found = [b for b in found if b[0] == only or b[0].startswith(only.rstrip("/") + "/")]
    now = time.time()
    added = updated = removed = 0
    new_ids = []
    with _scan_lock:
        with connect() as conn:
            known = {r["id"]: dict(r) for r in conn.execute("SELECT id, relpath, file_meta, cover, updated_at FROM books "
                                                             "WHERE store = ?", (store,))}
        first_look = not known   # the books already in the folder when Dielify first looked don't ask
        shared = shared_albums(root, found)
        for rel, files in found:
            bid = book_id(store, rel)
            newest = max((f.stat().st_mtime for f in files), default=0)
            row = known.get(bid)
            if row and row["updated_at"] >= newest and row["file_meta"] != "{}" and f'"_v": {DESCRIBE_V}' in row["file_meta"]:
                with connect() as conn:
                    conn.execute("UPDATE books SET seen_at = ? WHERE id = ?", (now, bid))
                continue
            meta, flist, embedded = describe(root, rel, files, shared.get(Path(rel).parent.as_posix()))
            cover = None
            fc = folder_cover(root, rel)
            if fc is not None:
                cover = "file:" + fc.relative_to(root).as_posix()
            elif embedded:
                (covers_dir() / f"{bid}.jpg").write_bytes(embedded)
                cover = f"cache:{bid}.jpg"
            total = sum(f["duration_s"] for f in flist)
            with connect() as conn:
                if row:
                    conn.execute("UPDATE books SET file_meta = ?, duration_s = ?, cover = COALESCE(?, cover), updated_at = ?, "
                                 "seen_at = ? WHERE id = ?", (json.dumps(meta), total, cover, now, now, bid))
                    updated += 1
                else:
                    conn.execute("INSERT INTO books (id, store, relpath, file_meta, duration_s, cover, added_at, updated_at, "
                                 "seen_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                 (bid, store, rel, json.dumps(meta), total, cover, now, now, now))
                    added += 1
                    new_ids.append(bid)
                conn.execute("DELETE FROM book_files WHERE book_id = ?", (bid,))
                conn.executemany("INSERT INTO book_files (book_id, idx, relpath, duration_s, start_s) VALUES (?,?,?,?,?)",
                                 [(bid, i, f["path"].relative_to(root).as_posix(), f["duration_s"], f["start_s"])
                                  for i, f in enumerate(flist)])
                from .booktools import apply_files
                apply_files(conn, bid)   # your order / files turned off (booktools)
        if only is None and root.is_dir() and found:
            with connect() as conn:
                gone = [r["id"] for r in conn.execute("SELECT id FROM books WHERE store = ? AND (seen_at IS NULL OR seen_at < ?)",
                                                      (store, now))]
                for bid in gone:
                    conn.execute("DELETE FROM books WHERE id = ?", (bid,))
                    conn.execute("DELETE FROM book_files WHERE book_id = ?", (bid,))
                    conn.execute("DELETE FROM book_shelf WHERE book_id = ?", (bid,))
                removed = len(gone)
    if new_ids and only is None:  # found by a scan: on the shelf of the parent whose folder it is
        shelve(new_ids, [owner_of(store)], by=None)
        if not first_look:   # a book that turned up later (e.g. Libation put it there): "Who is this for?" (Josh, 2 Dec)
            ask_who(store, new_ids)
    if added or updated or removed:
        log.info("Books (%s): %d added, %d updated, %d removed", store, added, updated, removed)
    return {"added": added, "updated": updated, "removed": removed, "new": new_ids}


def stores() -> list[str]:
    return sorted({p["store"] for p in people()}, key=str.casefold)


# --- a book's details ---------------------------------------------------------------------------------------

def row(bid: str) -> dict | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM books WHERE id = ?", (bid,)).fetchone()
    return dict(r) if r else None


def details(r: dict) -> dict:
    """What a book is (its files' details, with a match / edits on top)."""
    meta = json.loads(r.get("file_meta") or "{}")
    chosen = json.loads(r.get("chosen") or "{}")
    d = {**meta, **{k: v for k, v in chosen.items() if v not in (None, "", [])}}
    for k in ("authors", "narrators", "genres", "series", "chapters"):
        d.setdefault(k, [])
    if d["series"]:
        d["series"] = _merged_series(r.get("store") or "", d["series"])
    d["title"] = d.get("title") or "Untitled"
    return d


def files_of(bid: str) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT idx, relpath, duration_s, start_s FROM book_files WHERE book_id = ? "
                                              "ORDER BY idx", (bid,))]


def file_path(bid: str, idx: int) -> Path | None:
    r = row(bid)
    if r is None:
        return None
    with connect() as conn:
        f = conn.execute("SELECT relpath FROM book_files WHERE book_id = ? AND idx = ?", (bid, idx)).fetchone()
    if f is None:
        return None
    p = folder(r["store"]) / f["relpath"]
    return p if p.is_file() else None


def cover_path(r: dict) -> Path | None:
    """The cover: a matched one (chosen), else a picture in the book's folder, else the one inside the file."""
    picked = json.loads(r.get("chosen") or "{}").get("cover")
    if picked and (covers_dir() / picked).is_file():
        return covers_dir() / picked
    c = r.get("cover") or ""
    if c.startswith("cache:"):
        p = covers_dir() / c[6:]
    elif c.startswith("file:"):
        p = folder(r["store"]) / c[5:]
    else:
        return None
    return p if p.is_file() else None


def set_chosen(bid: str, chosen: dict, state: str | None = None) -> None:
    with connect() as conn:
        if state:
            conn.execute("UPDATE books SET chosen = ?, match_state = ?, matched_at = ? WHERE id = ?",
                         (json.dumps(chosen), state, time.time(), bid))
        else:
            conn.execute("UPDATE books SET chosen = ? WHERE id = ?", (json.dumps(chosen), bid))


def edit(bid: str, changes: dict) -> None:
    """Hand edits (kept over the files' own details, like a match)."""
    r = row(bid)
    chosen = json.loads(r["chosen"] or "{}")
    for k, v in changes.items():
        if k in EDITABLE:
            chosen[k] = v
    set_chosen(bid, chosen)


# --- who it's for, and your place -------------------------------------------------------------------------

def shelve(ids: list[str], profiles: list[str], by: str | None) -> None:
    now = time.time()
    with connect() as conn:
        conn.executemany("INSERT OR IGNORE INTO book_shelf (profile, book_id, added_at, added_by) VALUES (?,?,?,?)",
                         [(p, b, now, by) for b in ids for p in profiles])


def set_shelf(bid: str, profiles: list[str], by: str) -> None:
    """Exactly these people have the book (who it's for). Answers its "Who is this for?"."""
    with connect() as conn:
        conn.execute("DELETE FROM book_shelf WHERE book_id = ?", (bid,))
    shelve([bid], profiles, by)
    answered([bid])


def unshelve(bid: str, profile: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM book_shelf WHERE book_id = ? AND profile = ?", (bid, profile))


WHO_NOTICE = "books-who:"


def ask_who(store: str, ids: list[str]) -> None:
    """New books wait for a parent's "Who is this for?" (only when the household has more than one person)."""
    household = [p for p in people() if p["store"].casefold() == store.casefold()]
    if len(household) < 2 or not ids:
        return
    with connect() as conn:
        conn.executemany("UPDATE books SET who_pending = 1 WHERE id = ?", [(b,) for b in ids])
    _who_notice(store)


def answered(ids: list[str]) -> None:
    if not ids:
        return
    with connect() as conn:
        stores = {r[0] for r in conn.execute(f"SELECT store FROM books WHERE id IN ({','.join('?' * len(ids))})", ids)}
        conn.executemany("UPDATE books SET who_pending = 0 WHERE id = ?", [(b,) for b in ids])
    for st in stores:
        _who_notice(st)


def waiting_for_who(store: str) -> list[str]:
    with connect() as conn:
        return [r[0] for r in conn.execute("SELECT id FROM books WHERE store = ? AND who_pending = 1 ORDER BY added_at",
                                           (store,))]


def _who_notice(store: str) -> None:
    from . import notices
    n = len(waiting_for_who(store))
    if n == 0:
        notices.remove(WHO_NOTICE + store.casefold())
        return
    notices.post(WHO_NOTICE + store.casefold(), store,
                 f"{n} new audiobook{'s' if n != 1 else ''}: who {'are they' if n != 1 else 'is it'} for?",
                 "Choose who gets them: Settings > Audiobooks > Who is this for? (or the banner on the Books page).",
                 level=notices.INFO)


def shelf_of(bid: str) -> list[str]:
    with connect() as conn:
        return [r[0] for r in conn.execute("SELECT profile FROM book_shelf WHERE book_id = ? ORDER BY profile", (bid,))]


def on_shelf(profile: str, bid: str) -> bool:
    with connect() as conn:
        return conn.execute("SELECT 1 FROM book_shelf WHERE profile = ? AND book_id = ?", (profile, bid)).fetchone() is not None


def shelf(profile: str) -> list[dict]:
    """A person's books, with their place in each."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT b.*, s.added_at AS shelved_at, p.position_s, p.finished, p.finished_at, p.updated_at AS listened_at "
            "FROM book_shelf s JOIN books b ON b.id = s.book_id "
            "LEFT JOIN book_progress p ON p.book_id = b.id AND p.profile = s.profile "
            "WHERE s.profile = ?", (profile,)).fetchall()
    return [dict(r) for r in rows]


def progress(profile: str, ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    with connect() as conn:
        rows = conn.execute(f"SELECT book_id, position_s, finished, finished_at, updated_at FROM book_progress "
                            f"WHERE profile = ? AND book_id IN ({','.join('?' * len(ids))})", (profile, *ids)).fetchall()
    return {r["book_id"]: dict(r) for r in rows}


def save_progress(profile: str, bid: str, position_s: float, finished: bool | None = None) -> dict:
    r = row(bid)
    total = (r or {}).get("duration_s") or 0
    if finished is None:
        finished = bool(total) and position_s >= total - min(FINISHED_LEFT_S, total * 0.02)
        if finished:
            position_s = 0.0
    elif finished:
        position_s = 0.0
    now = time.time()
    with connect() as conn:
        conn.execute("INSERT INTO book_progress (profile, book_id, position_s, finished, finished_at, updated_at) "
                     "VALUES (?,?,?,?,?,?) ON CONFLICT(profile, book_id) DO UPDATE SET position_s = excluded.position_s, "
                     "finished = excluded.finished, finished_at = CASE WHEN excluded.finished = 1 THEN "
                     "COALESCE(book_progress.finished_at, excluded.finished_at) ELSE NULL END, updated_at = excluded.updated_at",
                     (profile, bid, max(0.0, position_s), int(bool(finished)), now if finished else None, now))
    return {"position_s": max(0.0, position_s), "finished": bool(finished)}


def forget_progress(profile: str, bid: str) -> None:
    """Remove from Continue listening (the place is forgotten, not the book)."""
    with connect() as conn:
        conn.execute("DELETE FROM book_progress WHERE profile = ? AND book_id = ? AND finished = 0", (profile, bid))


# Words that don't make a series another one: "The Captive's War" = "Captive's War", "Lock In Series" = "Lock In",
# "Harry Potter (Full-Cast Editions)" = "Harry Potter", "Ascend Online [publication order]" = "Ascend Online"
_SERIES_EXTRA = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]\s*")


def series_key(name: str) -> str:
    """Two spellings of one series give the same key (Audible's "Old Man's War" / "Old Man’s War", re-releases)."""
    k = _SERIES_EXTRA.sub(" ", name or "").casefold().replace("&", " and ")
    k = re.sub(r"[^a-z0-9]+", " ", k.replace("'", "").replace("’", "")).strip()
    k = re.sub(r"^the\s+", "", k)
    k = re.sub(r"\s+(?:series|saga|books|novels|collection|sequence|cycle)$", "", k)
    return k or re.sub(r"[^a-z0-9]+", " ", (name or "").casefold()).strip()


_merges: dict[str, tuple[float, dict[str, str]]] = {}


def series_merges(store: str) -> dict[str, str]:
    """Series put together by hand: key -> the series' name (cached 30 s; merge / unmerge clear it)."""
    k = (store or "").casefold()
    got = _merges.get(k)
    if got and time.time() - got[0] < 30:
        return got[1]
    with connect() as conn:
        m = {r["from_key"]: r["to_name"] for r in conn.execute(
            "SELECT from_key, to_name FROM book_series_merge WHERE store = ? COLLATE NOCASE", (store,))}
    _merges[k] = (time.time(), m)
    return m


def merge_series(store: str, names: list[str], into: str) -> None:
    """These series are one: every book of them shows as `into` (its numbers stay)."""
    into = into.strip()
    with connect() as conn:
        for n in names:
            fk = series_key(n)
            if fk and fk != series_key(into):
                conn.execute("INSERT OR REPLACE INTO book_series_merge (store, from_key, to_name, merged_at) VALUES (?, ?, ?, ?)",
                             (store, fk, into, time.time()))
        # anything merged into one of these now goes to `into` too
        for n in names:
            conn.execute("UPDATE book_series_merge SET to_name = ? WHERE store = ? COLLATE NOCASE AND to_name = ?", (into, store, n))
    _merges.pop((store or "").casefold(), None)


def unmerge_series(store: str, into: str) -> int:
    with connect() as conn:
        n = conn.execute("DELETE FROM book_series_merge WHERE store = ? COLLATE NOCASE AND to_name = ?", (store, into)).rowcount
    _merges.pop((store or "").casefold(), None)
    return n


def merged_from(store: str, into: str) -> list[str]:
    """The series keys put into this one by hand."""
    return [k for k, v in series_merges(store).items() if series_key(v) == series_key(into)]


def _merged_series(store: str, series: list[dict]) -> list[dict]:
    """A book's series with the hand merges applied and doubles gone (Harry Potter + Harry Potter (Full-Cast
    Editions) = one); "was" keeps the name the files / match gave (to ask Audible by)."""
    m = series_merges(store) if store else {}
    out, seen = [], {}
    for x in series or []:
        name = x.get("name") or ""
        to = m.get(series_key(name))
        y = {**x, "name": to, "was": name} if to else dict(x)
        k = series_key(y.get("name") or "")
        if k in seen:
            if not seen[k].get("seq") and y.get("seq"):
                seen[k]["seq"] = y["seq"]
            continue
        seen[k] = y
        out.append(y)
    return out


def seq_value(seq) -> float:
    try:
        return float(seq)
    except (TypeError, ValueError):
        return 1e9


# --- import (a parent's import: "Who is this for?"; a kid's: their own library) ---------------------------

class BookError(Exception):
    """Something wrong with an import; the message is for the person."""


_imports: dict[str, dict] = {}
_imports_lock = threading.Lock()
IMPORT_MAX_BYTES = 8_000_000_000     # one import (a long book in many files)
IMPORT_IDLE_S = 6 * 3600


def staging(store: str, import_id: str) -> Path:
    return folder(store) / STAGING / import_id


def start_import(profile: str) -> str:
    p = person(profile)
    iid = hashlib.sha1(f"{profile}|{time.time_ns()}".encode(), usedforsecurity=False).hexdigest()[:12]
    with _imports_lock:
        for k, v in list(_imports.items()):
            if time.time() - v["at"] > IMPORT_IDLE_S:
                shutil.rmtree(staging(v["store"], k), ignore_errors=True)
                _imports.pop(k, None)
        _imports[iid] = {"profile": p["profile"], "store": p["store"], "at": time.time(), "bytes": 0, "files": []}
    staging(p["store"], iid).mkdir(parents=True, exist_ok=True)
    return iid


def _clean_rel(rel: str) -> Path:
    parts = [safe_name(x) for x in re.split(r"[\\/]+", rel or "") if x not in ("", ".", "..")]
    if not parts:
        raise BookError("A file needs a name")
    return Path(*parts)


TAKES = (".opf", ".txt", ".nfo", ".cue", ".json")   # with the audio and covers: what belongs to an audiobook


def part_of_a_book(name: str) -> bool:
    """Audio, covers and the small files that describe a book. Anything else in a folder (PDFs, programs, playlists,
    Windows' own files) is left out of an import (Josh, 2 Dec: they made adding a folder fail)."""
    ext = Path(name).suffix.lower()
    return ext in AUDIO or ext in IMAGES or ext in TAKES


def import_target(profile: str, iid: str, rel: str) -> tuple[Path | None, int]:
    """Where one uploaded file goes (rel = its name, or its path inside a dropped folder), and how many bytes the
    import may still take. None = it isn't part of an audiobook: left out (the import goes on)."""
    imp = _imports.get(iid)
    if imp is None or imp["profile"].casefold() != profile.casefold():
        raise BookError("That import isn't going any more: start again")
    relp = _clean_rel(rel)
    if not part_of_a_book(relp.name):
        imp.setdefault("left_out", []).append(relp.name)
        return None, IMPORT_MAX_BYTES - imp["bytes"]
    dest = staging(imp["store"], iid) / relp
    dest.parent.mkdir(parents=True, exist_ok=True)
    return dest, IMPORT_MAX_BYTES - imp["bytes"]


def import_take(iid: str, nbytes: int) -> bool:
    """Count bytes as they arrive (several files may be sent at once): False once the import would pass
    IMPORT_MAX_BYTES. Negative nbytes gives bytes back (a file that failed)."""
    with _imports_lock:
        imp = _imports.get(iid)
        if imp is None:
            return False
        if nbytes > 0 and imp["bytes"] + nbytes > IMPORT_MAX_BYTES:
            return False
        imp["bytes"] = max(0, imp["bytes"] + nbytes)
        imp["at"] = time.time()
        return True


def import_received(iid: str, rel: str, nbytes: int) -> dict:
    imp = _imports.get(iid)
    if imp is not None:   # its bytes were counted as they came (import_take)
        imp["at"] = time.time()
        imp["files"].append(rel)
    return {"name": rel, "bytes": nbytes}


def _a_collection(folder: Path) -> bool:
    """A dropped folder that holds several books (not one book in parts): no audio of its own at the top, or only
    separate .m4b books there, and more than one book inside."""
    top = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO]
    if top and not (len(top) > 1 and all(p.suffix.lower() == ".m4b" for p in top)):
        return False   # Book/Part 01.mp3, Part 02.mp3...: one book
    return len(find_books(folder)) > 1


def finish_import(profile: str, iid: str) -> list[str]:
    """Group what was uploaded into books, move them into the audiobooks folder (Author/Title/), scan them.
    Each top-level folder dropped = one book; loose files dropped together = one book (several .m4b files = one
    book each). Returns the new book ids (shelved: a kid's on their own shelf; a parent's waits for "Who is it for?",
    on their own shelf meanwhile)."""
    imp = _imports.pop(iid, None)
    if imp is None or imp["profile"].casefold() != profile.casefold():
        raise BookError("That import isn't going any more: start again")
    src = staging(imp["store"], iid)
    root = folder(imp["store"])
    groups: list[list[Path]] = []
    loose = sorted((p for p in src.iterdir() if p.is_file()), key=lambda p: _natural(p.name))
    loose_audio = [p for p in loose if p.suffix.lower() in AUDIO]
    if loose_audio and all(p.suffix.lower() == ".m4b" for p in loose_audio) and len(loose_audio) > 1:
        groups += [[p] for p in loose_audio]
    elif loose_audio:
        groups.append(loose)  # with any cover / txt dropped alongside
    for d in sorted((p for p in src.iterdir() if p.is_dir()), key=lambda p: _natural(p.name)):
        groups.append([d])
    ids = []
    for g in groups:
        audio = [p for x in g for p in ([x] if x.is_file() else x.rglob("*")) if p.is_file() and p.suffix.lower() in AUDIO]
        if not audio:
            continue
        try:
            info = read_file(audio[0])
        except Exception:  # noqa: BLE001
            info = {}
        single = len(g) == 1 and g[0].is_file()
        if g[0].is_dir() and _a_collection(g[0]):
            # a folder holding several books (a collection: Narnia, Harry Potter and Faraway Tree in one, Josh 2 Dec):
            # it keeps its own layout, each book inside found as it is (not all moved under the first book's name)
            dest = root / safe_name(g[0].name)[:120]
            n = 2
            while dest.exists():
                dest = root / f"{safe_name(g[0].name)[:110]} ({n})"
                n += 1
            with _scan_lock:
                shutil.move(str(g[0]), dest)
                rel = dest.relative_to(root).as_posix()
                scan(imp["store"], only=rel)
            with connect() as conn:
                inside = [r[0] for r in conn.execute("SELECT id FROM books WHERE store = ? AND (relpath = ? OR relpath LIKE ?)",
                                                     (imp["store"], rel, rel + "/%"))]
                conn.executemany("UPDATE books SET imported_by = ? WHERE id = ?", [(imp["profile"], b) for b in inside])
            shelve(inside, [imp["profile"]], by=imp["profile"])
            ids += inside
            continue
        title = (info.get("album") or (info.get("title") if single else None)
                 or (g[0].name if g[0].is_dir() else g[0].stem))
        author = split_names(info.get("albumartist") or info.get("artist"))
        author_dir = safe_name(author[0]) if author else UNKNOWN
        dest = root / author_dir / safe_name(title)[:120]
        n = 2
        while dest.exists():
            dest = root / author_dir / f"{safe_name(title)[:110]} ({n})"
            n += 1
        with _scan_lock:  # a folder-watch scan never takes the book before it's on the importer's shelf
            dest.mkdir(parents=True)
            for x in g:
                if x.is_dir():
                    for p in sorted(x.iterdir()):
                        shutil.move(str(p), dest / p.name)
                    x.rmdir()
                else:
                    shutil.move(str(x), dest / x.name)
            rel = dest.relative_to(root).as_posix()
            scan(imp["store"], only=rel)
        bid = book_id(imp["store"], rel)
        if row(bid):
            with connect() as conn:
                conn.execute("UPDATE books SET imported_by = ? WHERE id = ?", (imp["profile"], bid))
            shelve([bid], [imp["profile"]], by=imp["profile"])
            ids.append(bid)
    shutil.rmtree(src, ignore_errors=True)
    if not ids:
        raise BookError("No audiobook in there: Dielify takes " + ", ".join(sorted(AUDIO)))
    if person(imp["profile"])["role"] != "child":   # a parent's import waits for "Who is this for?" until answered
        ask_who(imp["store"], ids)
    return ids


def remove_book(bid: str) -> None:
    """Delete a book's files from the PC and forget it (parents; kids their own imports)."""
    r = row(bid)
    if r is None:
        return
    root = folder(r["store"])
    p = root / r["relpath"]
    try:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink(missing_ok=True)
        parent = p.parent
        while parent != root and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    except OSError as e:
        raise BookError(f"Couldn't delete the files: {e}") from e
    with connect() as conn:
        for t in ("books", "book_files"):
            conn.execute(f"DELETE FROM {t} WHERE {'id' if t == 'books' else 'book_id'} = ?", (bid,))
        conn.execute("DELETE FROM book_shelf WHERE book_id = ?", (bid,))
        conn.execute("DELETE FROM book_progress WHERE book_id = ?", (bid,))
    from . import booklog
    booklog.forget_book(bid)
    (covers_dir() / f"{bid}.jpg").unlink(missing_ok=True)
    (covers_dir() / f"{bid}-m.jpg").unlink(missing_ok=True)


# --- the background job --------------------------------------------------------------------------------------

class Worker:
    """Scans every household's audiobooks folder at start and every 6 h (and on request), then matches new books."""

    def __init__(self, matcher=None):
        self.matcher = matcher
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="books", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def kick(self) -> None:
        self._wake.set()

    def run_once(self) -> None:
        for store in stores():
            try:
                scan(store)
            except Exception:  # noqa: BLE001 - the next store, and again later
                log.exception("Books: scan of %s failed", store)
        if self.matcher is not None:
            try:
                self.matcher.match_pending()
            except Exception:  # noqa: BLE001
                log.exception("Books: matching failed")
            try:  # authors' bios and photos (step 2); only with the server's matcher, never in tests
                from . import bookauthors
                bookauthors.refresh(bookauthors.all_author_names())
            except Exception:  # noqa: BLE001
                log.exception("Books: author lookups failed")

    def _run(self) -> None:
        self._stop.wait(20)
        while not self._stop.is_set():
            self.run_once()
            self._wake.wait(SCAN_EVERY_S)
            self._wake.clear()
