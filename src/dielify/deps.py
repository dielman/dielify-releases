"""Keeps the parts that talk to YouTube working without a new Dielify build (Josh, 29 Nov 2026).

yt-dlp (audio), its challenge solver yt-dlp-ejs, ytmusicapi (search, home feed, playlists) and
Deno (runs YouTube's JavaScript challenges) have to follow YouTube's changes; on 25 Nov 2026 YouTube
changed its player and every song that wasn't downloaded yet failed until yt-dlp 2026.11.23.

How an update goes:
  1. Ask PyPI (pypi.org, HTTPS) for the newest release; the wheel's size and SHA-256 come from PyPI
     and the download (files.pythonhosted.org, HTTPS) must match both.
  2. Unpack it into <data>/deps/pkgs/<name>-<version>/ (nothing outside that folder).
  3. Self-test in a separate process with the new set: a YouTube Music search and a real audio
     lookup on the PC's own sign-in. Only a set that passes is used; a failing one is deleted.
  4. Switch over while running (modules dropped and loaded again), so no restart is needed.
The set used before is kept: Settings > Maintenance can go back to it, or to the built-in copies.

Automatic updates take a release only once it's a day old (a bad release is usually pulled by
then), or 3 hours old while YouTube is broken. "Update now" takes the newest at once.

Trust: this runs code published on PyPI by those projects' maintainers, the same code a Dielify
build would bundle. Security note in docs/SECURITY-REVIEW-0.9.11.md.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from . import depsboot
from .depsboot import IMPORT_NAMES

log = logging.getLogger(__name__)

NAMES = ("yt-dlp", "yt-dlp-ejs", "ytmusicapi", "deno")
LABELS = {
    "yt-dlp": "yt-dlp: gets the audio from YouTube",
    "yt-dlp-ejs": "yt-dlp's challenge solver",
    "ytmusicapi": "ytmusicapi: search, home feed, playlists",
    "deno": "Deno: runs YouTube's challenges for yt-dlp",
}
PYPI = "https://pypi.org/pypi/{name}/json"
PYPI_VERSION = "https://pypi.org/pypi/{name}/{version}/json"
FILES_HOST = "files.pythonhosted.org"
MAX_WHEEL_BYTES = 200_000_000
FIRST_CHECK_S = 120
CHECK_EVERY_S = 24 * 3600
BROKEN_CHECK_S = 3600          # while YouTube is broken: look for a fix every hour
WATCHDOG_S = 60
AUTO_MIN_AGE_S = 24 * 3600
BROKEN_MIN_AGE_S = 3 * 3600
SELFTEST_TIMEOUT_S = 300
BOOT_OK_AFTER_S = 90
NOTICE_BROKEN = "youtube-changed"
NOTICE_FIXED = "youtube-fixed"
TEST_VIDEOS = ("BaxnrepwXck", "fJ9rUzIMcZQ")  # Queen: Under Pressure, Bohemian Rhapsody
TEST_SEARCH = "Queen Under Pressure"


class DepsError(Exception):
    pass


@dataclass
class Release:
    name: str
    version: str
    url: str
    sha256: str
    size: int
    uploaded: float  # unix time
    requires: list[str]
    requires_python: str | None = None


def version_tuple(v: str | None) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")) or (0,)


# --- what's running ---------------------------------------------------------------------------

def _deno_version() -> str | None:
    exe = shutil.which("deno")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"deno (\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def running_versions() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    try:
        import yt_dlp.version
        out["yt-dlp"] = yt_dlp.version.__version__
    except Exception:  # noqa: BLE001
        out["yt-dlp"] = None
    try:
        import yt_dlp_ejs
        out["yt-dlp-ejs"] = str(getattr(yt_dlp_ejs, "version", "") or "") or None
    except Exception:  # noqa: BLE001
        out["yt-dlp-ejs"] = None
    try:
        import ytmusicapi
        out["ytmusicapi"] = getattr(ytmusicapi, "__version__", None)
    except Exception:  # noqa: BLE001
        out["ytmusicapi"] = None
    out["deno"] = _deno_version()
    # a downloaded copy knows its own version (ytmusicapi reads its version from package metadata,
    # which still describes the built-in copy)
    for name, e in depsboot.active.items():
        if name != "deno" and e.get("version"):
            out[name] = e["version"]
    return out


# --- PyPI ----------------------------------------------------------------------------------------

def _session():
    from .httpclient import retrying_session
    return retrying_session()


def fetch_release(http, name: str, version: str | None = None) -> Release:
    url = (PYPI_VERSION.format(name=name, version=version) if version else PYPI.format(name=name))
    r = http.get(url, timeout=20)
    r.raise_for_status()
    data = r.json()
    info = data["info"]
    want = "win_amd64.whl" if name == "deno" else "py3-none-any.whl"
    files = [f for f in data.get("urls", []) if f.get("filename", "").endswith(want) and not f.get("yanked")]
    if not files:
        raise DepsError(f"PyPI has no {want} file for {name} {info.get('version')}")
    f = files[0]
    u = urlparse(f["url"])
    if u.scheme != "https" or u.hostname != FILES_HOST:
        raise DepsError(f"{name}: unexpected download address")
    uploaded = datetime.fromisoformat(f["upload_time_iso_8601"].replace("Z", "+00:00")).timestamp()
    return Release(name, info["version"], f["url"], f["digests"]["sha256"].lower(), int(f["size"]), uploaded,
                   list(info.get("requires_dist") or []), info.get("requires_python"))


def _python_ok(spec: str | None) -> bool:
    """Does this Python meet a package's requires_python (">=3.10", ">=3.9,<4")?"""
    here = sys.version_info[:3]
    for part in (spec or "").split(","):
        m = re.match(r"\s*(>=|<=|==|!=|>|<|~=)\s*([\d.]+)", part)
        if not m:
            continue
        op, v = m.groups()
        want = tuple(int(x) for x in v.split("."))
        have = here[:len(want)]
        if not {">=": have >= want, "<=": have <= want, ">": have > want, "<": have < want,
                "==": have == want, "!=": have != want, "~=": have >= want}[op]:
            return False
    return True


def _pin(requires: list[str], name: str, op: str) -> str | None:
    """The version yt-dlp's "default" extra wants for a package (op "==" or ">=")."""
    for line in requires:
        m = re.match(rf"^{re.escape(name)}\s*{re.escape(op)}\s*([\w.]+)\s*;(.*)$", line.strip())
        if m and ("default" in m.group(2) if name == "yt-dlp-ejs" else True):
            return m.group(1)
    return None


# --- download + unpack ---------------------------------------------------------------------------

def pkgs_dir() -> Path:
    return depsboot.deps_dir() / "pkgs"


def _download(http, rel: Release) -> Path:
    if not 0 < rel.size <= MAX_WHEEL_BYTES:
        raise DepsError(f"{rel.name} {rel.version}: implausible size")
    folder = depsboot.deps_dir() / "downloads"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / Path(urlparse(rel.url).path).name
    tmp = dest.with_suffix(".part")
    digest, total = hashlib.sha256(), 0
    with http.get(rel.url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                total += len(chunk)
                if total > rel.size:
                    break
                digest.update(chunk)
                f.write(chunk)
    if total != rel.size or digest.hexdigest() != rel.sha256:
        tmp.unlink(missing_ok=True)
        raise DepsError(f"{rel.name} {rel.version}: the download didn't match PyPI's fingerprint, so it was "
                        "deleted")
    tmp.replace(dest)
    return dest


def _unpack(wheel: Path, rel: Release) -> Path:
    final = pkgs_dir() / f"{rel.name}-{rel.version}"
    if final.is_dir():
        shutil.rmtree(final, ignore_errors=True)
    tmp = final.with_name(final.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    root = tmp.resolve()
    with zipfile.ZipFile(wheel) as z:
        for m in z.infolist():
            name = m.filename
            if name.endswith("/"):
                continue
            if rel.name == "deno":  # only the program
                if name.endswith("/scripts/deno.exe"):
                    with z.open(m) as src, open(tmp / "deno.exe", "wb") as dst:
                        shutil.copyfileobj(src, dst)
                continue
            target = (tmp / name).resolve()
            if root not in target.parents:
                raise DepsError(f"{rel.name}: the package has a file outside its folder ({name})")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    need = tmp / ("deno.exe" if rel.name == "deno" else IMPORT_NAMES[rel.name])
    if not need.exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise DepsError(f"{rel.name} {rel.version}: the package doesn't contain what Dielify needs")
    tmp.rename(final)
    wheel.unlink(missing_ok=True)
    return final


# --- self-test (runs in its own process) --------------------------------------------------------

def _selftest_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).with_name("dielify-cli.exe")), "selftest"]
    return [sys.executable, "-m", "dielify.cli", "selftest"]


def selftest(entries: dict[str, dict] | None) -> dict:
    """Try YouTube with this set of copies (None = the set in use now) in a fresh process."""
    env = dict(os.environ)
    env.pop("DIELIFY_DEPS_TRY", None)
    env.pop("DIELIFY_NO_DEPS", None)
    if entries is None:
        entries = dict(depsboot.active)
    if entries:
        env["DIELIFY_DEPS_TRY"] = json.dumps(entries)
    else:
        env["DIELIFY_NO_DEPS"] = "1"
    try:
        p = subprocess.run(_selftest_command(), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=SELFTEST_TIMEOUT_S, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return {"ok": False, "detail": "The test took too long", "checks": []}
    except OSError as e:
        return {"ok": False, "detail": f"The test couldn't start: {e}", "checks": []}
    for line in reversed(p.stdout.splitlines()):
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                break
    tail = " ".join((p.stderr or p.stdout or "").split())[-300:]
    return {"ok": False, "detail": f"The test stopped with an error: {tail}", "checks": []}


def selftest_here() -> dict:
    """The test itself (dielify-cli selftest), on the PC's own sign-in. Reads only (nothing is
    added to YouTube or the library) and prints no addresses or cookies. Every part of YouTube that
    Dielify uses gets one call: search, home, charts, radio, an album, an artist page, song details,
    your playlists, an audio lookup and a real download (yt-dlp + FFmpeg, then read back)."""
    import tempfile
    from . import credstore
    from . import settings as settings_mod
    from .yt_adapter import YouTubeChanged, YTMusicAdapter, _short_error
    checks: list[dict] = []
    res: dict = {"ok": False, "versions": running_versions(), "checks": checks, "youtube_changed": False}
    s = settings_mod.load()
    if s.offline:
        res["detail"] = "Offline mode is on"
        return res
    auth = None
    try:
        from .library import signin_of
        auth = credstore.load(signin_of(s.active_profile))
    except Exception:  # noqa: BLE001 - test signed out then
        try:
            auth = credstore.load(s.active_profile)
        except Exception:  # noqa: BLE001
            auth = None
    res["signed_in"] = auth is not None
    try:
        a = YTMusicAdapter(auth=auth, request_delay_s=0.3)
    except Exception as e:  # noqa: BLE001
        checks.append({"name": "Sign-in", "ok": False, "detail": _short_error(e)})
        res["detail"] = "ytmusicapi couldn't start"
        return res

    def check(name: str, fn, describe=lambda r: f"{len(r)} items") -> object:
        try:
            r = fn()
            ok = bool(r)
            checks.append({"name": name, "ok": ok, "detail": describe(r) if ok else "nothing came back"})
            return r
        except YouTubeChanged:
            raise
        except Exception as e:  # noqa: BLE001
            checks.append({"name": name, "ok": False, "detail": _short_error(e)})
            return None

    try:
        check("Search", lambda: a.search(TEST_SEARCH, limit=3), lambda r: f"{len(r)} results")
        albums = check("Search albums", lambda: a.search_items(TEST_SEARCH, kind="album", limit=3))
        artists = check("Search artists", lambda: a.search_items("Queen", kind="artist", limit=3))
        check("Home feed", lambda: [x for sh in a.home(3) for x in sh.items], lambda r: f"{len(r)} items")
        check("Charts", lambda: a.charts().get("playlists") or a.charts().get("artists"))
        check("Radio", lambda: a.similar(TEST_VIDEOS[0], limit=5))
        if albums:
            check("Album", lambda: a.album(albums[0].id)[1], lambda r: f"{len(r)} songs")
        if artists:
            check("Artist page", lambda: a.artist_page(artists[0].id), lambda r: r.get("name") or "ok")
        check("Song details", lambda: a.get_track(TEST_VIDEOS[0]), lambda r: f"{r.title} - {r.artist}")
        if auth is not None:
            check("Your playlists", lambda: a.my_playlists() or [True], lambda r: "read")
        info = None
        for vid in TEST_VIDEOS:
            info = check("Audio lookup", lambda: a.stream_info(vid, s.quality, s.preferred_format),
                         lambda r: f"format {r.format_id}" + (f", {round(r.kbps)} kbps" if r.kbps else ""))
            if info:
                break
        if info is not None and info.degraded:  # some audio, but yt-dlp couldn't read YouTube's player
            raise YouTubeChanged("yt-dlp can't read YouTube's player (only fallback audio)")
        if info is not None:
            res.update(format=info.format_id, kbps=info.kbps)
            with tempfile.TemporaryDirectory(prefix="dielify-selftest-") as tmp:
                def download():
                    import mutagen
                    path = a.fetch_audio(TEST_VIDEOS[0], Path(tmp), s.quality, s.preferred_format)
                    f = mutagen.File(path)
                    return f"{path.suffix}, {round(f.info.length)} s" if f is not None and f.info.length > 30 else None
                check("Download", download, lambda r: r)
    except YouTubeChanged as e:
        res["youtube_changed"] = True
        checks.append({"name": "Audio lookup", "ok": False, "detail": "yt-dlp can't read YouTube's player"})
        res["detail"] = str(e)
        return res
    must = {"Search", "Audio lookup", "Download"}
    res["ok"] = must <= {c["name"] for c in checks if c["ok"]}
    failed = [c["name"] for c in checks if not c["ok"]]
    res["detail"] = ("YouTube works" + (f" (not working: {', '.join(failed)})" if failed else "")) if res["ok"] \
        else f"Not working: {', '.join(failed) or 'audio'}"
    res["passed"] = sorted({c["name"] for c in checks if c["ok"]})
    return res


# --- switching copies while running --------------------------------------------------------------

def reload_modules() -> None:
    """Drop the loaded yt-dlp / ytmusicapi so the next use loads the copies now in use. Calls that
    are running finish on the old ones; cached YouTube connections are made again."""
    tops = set(IMPORT_NAMES.values())
    for mod in [m for m in list(sys.modules) if m.partition(".")[0] in tops]:
        sys.modules.pop(mod, None)
    import importlib
    importlib.invalidate_caches()
    try:
        from .custom_api import youtube
        youtube.reset()
    except Exception:  # noqa: BLE001
        log.debug("couldn't reset the YouTube connections", exc_info=True)
    if manager.queue is not None:
        manager.queue.reset_adapters()


SWAP_WAIT_S = 600  # a song download takes a minute or two


def _youtube():
    try:
        from .custom_api import youtube
        return youtube
    except Exception:  # noqa: BLE001
        return None


def _wait_until(idle, limit_s: float) -> bool:
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        if idle():
            return True
        time.sleep(1)
    return False


def _relative(entries: dict[str, dict]) -> dict[str, dict]:
    base = depsboot.deps_dir()
    out = {}
    for n, e in entries.items():
        d = Path(e["dir"])
        try:
            d = d.relative_to(base)
        except ValueError:
            pass
        out[n] = {"version": e["version"], "dir": str(d)}
    return out


def _prune(*keep: dict[str, dict]) -> None:
    """Delete copies that are neither in use nor the set before (and leftovers)."""
    folder = pkgs_dir()
    if not folder.is_dir():
        return
    wanted = {Path(e["dir"]).name for k in keep for e in k.values()}
    for d in folder.iterdir():
        if d.is_dir() and d.name not in wanted:
            shutil.rmtree(d, ignore_errors=True)


# --- the manager ---------------------------------------------------------------------------------

class Manager:
    def __init__(self, http=None):
        self._http = http
        self._busy = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.started = False
        self.queue = None  # the download queue (server.py), for its watchdog and to resume it
        self.restart_needed = False  # new versions saved but not switched to (YouTube stayed busy)
        self.status: dict = {"checking": False, "working": None, "checked_at": None, "latest": {},
                             "error": None, "last_update": None, "last_test": None,
                             "broken_since": None, "broken_detail": None, "fixed_at": None}

    @property
    def http(self):
        if self._http is None:
            self._http = _session()
        return self._http

    # settings --------------------------------------------------------------------------------
    @staticmethod
    def auto() -> bool:
        from . import settings as settings_mod
        return settings_mod.load().deps_auto

    # checking --------------------------------------------------------------------------------
    def check(self) -> dict[str, Release]:
        """The newest release of each (yt-dlp's solver: the version that yt-dlp asks for)."""
        from . import settings as settings_mod
        if settings_mod.load().offline:
            raise DepsError("Offline mode is on, so Dielify didn't check.")
        self.status["checking"] = True
        try:
            found: dict[str, Release] = {}
            for name in ("yt-dlp", "ytmusicapi", "deno"):
                found[name] = fetch_release(self.http, name)
            ejs = _pin(found["yt-dlp"].requires, "yt-dlp-ejs", "==")
            found["yt-dlp-ejs"] = fetch_release(self.http, "yt-dlp-ejs", ejs)
            self.status.update(latest={n: asdict(r) for n, r in found.items()}, checked_at=time.time(), error=None)
            return found
        except DepsError as e:
            self.status["error"] = str(e)
            raise
        except Exception as e:  # noqa: BLE001 - network, PyPI
            self.status["error"] = f"Couldn't check PyPI: {e}"
            raise DepsError(self.status["error"]) from e
        finally:
            self.status["checking"] = False

    def plan(self, found: dict[str, Release], names: list[str] | None, min_age_s: float,
             auto: bool = False) -> list[Release]:
        running = running_versions()
        skip = depsboot.read_state().get("skip") or {}
        now = time.time()
        todo: list[Release] = []
        for name in ("yt-dlp", "ytmusicapi", "deno"):
            r = found.get(name)
            if not r or (names and name not in names):
                continue
            if not (version_tuple(r.version) > version_tuple(running.get(name)) and now - r.uploaded >= min_age_s):
                continue
            if not _python_ok(r.requires_python):
                continue
            if auto and skip.get(name) == r.version:  # gone back from it before
                continue
            # By itself only within the same series: ytmusicapi 1.12.x (a 1.13 may change what it
            # returns), Deno 2.x. yt-dlp's numbers are dates: always. "Update now" takes any.
            if auto and name != "yt-dlp" and running.get(name):
                keep = 2 if name == "ytmusicapi" else 1
                if version_tuple(r.version)[:keep] != version_tuple(running[name])[:keep]:
                    continue
            todo.append(r)
        ytdlp = next((r for r in todo if r.name == "yt-dlp"), None)
        if ytdlp:  # the solver version and the Deno it needs go with yt-dlp
            ejs = found.get("yt-dlp-ejs")
            if ejs and ejs.version != running.get("yt-dlp-ejs"):
                todo.append(ejs)
            need_deno = _pin(ytdlp.requires, "deno", ">=")
            if (need_deno and found.get("deno") and not any(r.name == "deno" for r in todo)
                    and version_tuple(running.get("deno")) < version_tuple(need_deno)):
                todo.append(found["deno"])
        return todo

    # updating --------------------------------------------------------------------------------
    def update(self, names: list[str] | None = None, auto: bool = False) -> str:
        """Check, then download + test + switch to newer copies. Returns what happened."""
        if not self._busy.acquire(blocking=False):
            return "Already working on it"
        try:
            found = self.check()
            min_age = 0 if not auto else (BROKEN_MIN_AGE_S if self.status["broken_since"] else AUTO_MIN_AGE_S)
            todo = self.plan(found, names, min_age, auto=auto)
            if not todo:
                return "Everything is up to date" if not auto else "Nothing new to install"
            label = ", ".join(f"{r.name} {r.version}" for r in todo)
            self.status["working"] = f"Downloading {label}"
            fresh: dict[str, dict] = {}
            for r in todo:
                folder = _unpack(_download(self.http, r), r)
                fresh[r.name] = {"version": r.version, "dir": str(folder)}
            candidate = {**depsboot.active, **fresh}
            self.status["working"] = "Testing YouTube with the versions in use"
            base = selftest(dict(depsboot.active))
            self.status["working"] = f"Testing {label} with YouTube"
            test = selftest(candidate)
            self.status["last_test"] = {**test, "at": time.time(), "of": label}
            # the new set must work AND do everything the set in use does (no part of Dielify gets worse)
            lost = sorted(set(base.get("passed") or []) - set(test.get("passed") or []))
            if not test.get("ok") or lost:
                for e in fresh.values():
                    shutil.rmtree(e["dir"], ignore_errors=True)
                if not test.get("ok") and not base.get("ok") and not base.get("youtube_changed"):
                    msg = (f"Couldn't test {label}: YouTube doesn't work with the versions in use either "
                           f"({base.get('detail')}). Check the YouTube sign-in, then try again.")
                elif lost:
                    msg = f"{label} broke part of Dielify ({', '.join(lost)}), so Dielify kept what it had"
                else:
                    msg = f"{label} didn't pass the YouTube test, so Dielify kept what it had: {test.get('detail')}"
                self.status["last_update"] = {"at": time.time(), "ok": False, "text": msg}
                log.warning("Dependencies: %s", msg)
                return msg
            self.status["working"] = f"Switching to {label} (waiting for downloads and YouTube lookups to finish)"
            self._use(candidate, previous=dict(depsboot.active))
            msg = (f"{label} passed the test; Dielify uses it from its next start" if self.restart_needed
                   else f"Now using {label}")
            self.status["last_update"] = {"at": time.time(), "ok": True, "text": msg}
            log.warning("Dependencies: %s (self-test: %s)", msg, test.get("detail"))
            self.youtube_ok(fixed_by=label)
            return msg
        except DepsError as e:
            self.status["last_update"] = {"at": time.time(), "ok": False, "text": str(e)}
            log.warning("Dependencies: %s", e)
            return str(e)
        except Exception as e:  # noqa: BLE001 - never takes Dielify down
            log.exception("Dependencies: update failed")
            self.status["last_update"] = {"at": time.time(), "ok": False, "text": f"Update failed: {e}"}
            return f"Update failed: {e}"
        finally:
            self.status["working"] = None
            self._busy.release()

    def _use(self, entries: dict[str, dict], previous: dict[str, dict], skip: dict[str, str] | None = None) -> None:
        """Switch at a quiet moment: a download or lookup half-way through on the old copies could
        load part of the new ones mid-call. New downloads wait meanwhile (at most SWAP_WAIT_S)."""
        state = depsboot.read_state()
        state.update(active=_relative(entries), previous=_relative(previous), boots=0,
                     built_with=depsboot.app_version())
        if skip:  # versions gone back from: automatic updates don't take them again
            state["skip"] = {**(state.get("skip") or {}), **skip}
        state.pop("note", None)
        # Nothing may be half-way through on the old copies (checked live 29 Nov: a download running
        # during a switch fails, yt-dlp loads parts of itself as it goes). First the running download
        # finishes (no new one starts), then YouTube lookups pause for the few seconds of the switch.
        q, yt = self.queue, _youtube()
        switched = False
        if q is not None:
            q.hold_for_swap(True)
        try:
            depsboot.write_state(state)  # the next start uses them in any case
            if _wait_until(lambda: q is None or not q.working, SWAP_WAIT_S):
                if yt is not None:
                    yt.paused = True
                try:
                    if _wait_until(lambda: yt is None or yt.active == 0, 60):
                        depsboot.apply(entries)
                        reload_modules()
                        switched = True
                finally:
                    if yt is not None:
                        yt.paused = False
        finally:
            if q is not None:
                q.hold_for_swap(False)
        self.restart_needed = not switched
        if not switched:
            log.warning("Dependencies: YouTube stayed busy; the new versions are used from the next start")
        _prune(entries, previous, dict(depsboot.active))

    def go_back(self, builtin: bool = False) -> str:
        """Use the set from before (or the built-in copies), if it passes the test."""
        if not self._busy.acquire(blocking=False):
            return "Already working on it"
        try:
            state = depsboot.read_state()
            target = {} if builtin else depsboot._resolve(state.get("previous") or {})
            self.status["working"] = "Testing the versions to go back to"
            test = selftest(target)
            self.status["last_test"] = {**test, "at": time.time(), "of": "built-in" if builtin else "previous"}
            if not test.get("ok") and not test.get("youtube_changed"):
                return f"Those versions didn't pass the YouTube test either: {test.get('detail')}"
            gone = {n: e["version"] for n, e in depsboot.active.items()
                    if (target.get(n) or {}).get("version") != e["version"]}
            self._use(target, previous=dict(depsboot.active), skip=gone)
            return "Now using the built-in versions" if builtin else "Back to the versions used before"
        finally:
            self.status["working"] = None
            self._busy.release()

    def test_now(self) -> dict:
        if not self._busy.acquire(blocking=False):
            return {"ok": False, "detail": "Already working on it", "checks": []}
        try:
            self.status["working"] = "Testing YouTube"
            test = selftest(None)
            self.status["last_test"] = {**test, "at": time.time(), "of": "in use"}
        finally:
            self.status["working"] = None
            self._busy.release()
        if test.get("ok"):
            self.youtube_ok()
        elif test.get("youtube_changed"):
            self.youtube_broken(test.get("detail") or "self-test")
        return test

    # YouTube broke / works again --------------------------------------------------------------
    def youtube_broken(self, detail: str) -> None:
        if not self.started:
            return
        if self.status["broken_since"] is None:
            self.status.update(broken_since=time.time(), broken_detail=detail)
            log.warning("YouTube changed its player (%s): downloads wait, looking for a fixed yt-dlp", detail)
            _notice(NOTICE_BROKEN, "YouTube changed something",
                    "Songs that aren't downloaded yet can't play and downloads are on hold. Dielify is "
                    "looking for a fixed yt-dlp by itself and tests it before using it. See Settings > "
                    "Maintenance on the PC.")
            self._wake.set()

    def youtube_ok(self, fixed_by: str | None = None) -> None:
        if self.status["broken_since"] is None:
            return
        self.status.update(broken_since=None, broken_detail=None, fixed_at=time.time())
        _remove_notice(NOTICE_BROKEN)
        _notice(NOTICE_FIXED, "YouTube works again",
                (f"Dielify fixed itself with {fixed_by}. " if fixed_by else "")
                + "Downloads have started again.", level="info")
        if self.queue is not None:
            self.queue.resume_after_youtube()

    # boot protection (desktop app) -----------------------------------------------------------
    @staticmethod
    def boot_ok() -> None:
        """Dielify got going (or quit cleanly): the downloaded copies are fine to start with."""
        s = depsboot.read_state()
        if s.get("boots"):
            s["boots"] = 0
            depsboot.write_state(s)

    @staticmethod
    def boot_begin() -> None:
        state = depsboot.read_state()
        if state.get("active"):
            state["boots"] = int(state.get("boots", 0)) + 1
            depsboot.write_state(state)

            t = threading.Timer(BOOT_OK_AFTER_S, Manager.boot_ok)
            t.daemon = True
            t.start()

    # background --------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self.started = True
        try:
            _drop_outdated_deno()
        except Exception:  # noqa: BLE001
            log.exception("Dependencies: couldn't compare Deno versions")
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="dielify-deps", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(5)

    def _run(self) -> None:
        next_check = time.time() + FIRST_CHECK_S
        while not self._stop.is_set():
            self._wake.wait(WATCHDOG_S)
            woke = self._wake.is_set()
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                if self.queue is not None:
                    self.queue.ensure_running()
                broken = self.status["broken_since"] is not None
                if woke and broken:  # just broke: look for a fix now
                    next_check = time.time()
                if time.time() < next_check:
                    continue
                next_check = time.time() + (BROKEN_CHECK_S if broken else CHECK_EVERY_S)
                if self.auto():
                    self.update(auto=True)
                else:
                    try:
                        self.check()
                    except DepsError:
                        pass
                if self.status["broken_since"] is not None:  # still broken: did YouTube recover?
                    self.test_now()
            except Exception:  # noqa: BLE001
                log.exception("Dependencies: background check failed")

    def as_dict(self) -> dict:
        running = running_versions()
        state = depsboot.read_state()
        latest = self.status.get("latest") or {}
        items = []
        for n in NAMES:
            lat = latest.get(n)
            items.append({
                "name": n, "label": LABELS[n], "running": running.get(n),
                "source": "downloaded" if n in depsboot.active else "built-in",
                "latest": lat["version"] if lat else None,
                "latest_uploaded": lat["uploaded"] if lat else None,
                # the solver isn't updated on its own: it follows yt-dlp
                "newer": bool(lat) and n != "yt-dlp-ejs" and version_tuple(lat["version"]) > version_tuple(running.get(n)),
            })
        return {**{k: v for k, v in self.status.items() if k != "latest"}, "auto": self.auto(), "items": items,
                "has_previous": bool(state.get("previous")), "using_downloaded": bool(depsboot.active),
                "restart_needed": self.restart_needed,
                "note": state.get("note")}


def _drop_outdated_deno() -> None:
    """A downloaded Deno no newer than the one in the app's bin folder (after a Dielify update) goes."""
    e = depsboot.active.get("deno")
    built = Path(sys.executable).parent / "bin" / "deno.exe"
    if not e or not getattr(sys, "frozen", False) or not built.exists():
        return
    out = subprocess.run([str(built), "--version"], capture_output=True, text=True, timeout=15,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    m = re.search(r"deno (\d+\.\d+\.\d+)", out)
    if m and version_tuple(m.group(1)) >= version_tuple(e["version"]):
        state = depsboot.read_state()
        (state.get("active") or {}).pop("deno", None)
        depsboot.write_state(state)
        entries = dict(depsboot.active)
        entries.pop("deno")
        depsboot.apply(entries)
        os.environ["PATH"] = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep) if p != e["dir"])
        log.info("Dependencies: the built-in Deno %s is newer than the downloaded %s", m.group(1), e["version"])


def _stores() -> list[str]:
    try:
        from . import settings as settings_mod
        from .library import people, signin_of
        return sorted({p["store"] for p in people()} or {signin_of(settings_mod.load().active_profile)})
    except Exception:  # noqa: BLE001
        return []


def _notice(key: str, title: str, body: str, level: str = "warning") -> None:
    try:
        from . import notices
        if level == "info":
            _remove_notice(NOTICE_FIXED)
        for store in _stores():
            notices.post(f"{key}:{store}", store, title, body, level=level, parents_only=True)
    except Exception:  # noqa: BLE001
        log.debug("notice failed", exc_info=True)


def _remove_notice(key: str) -> None:
    try:
        from . import notices
        for store in _stores():
            notices.remove(f"{key}:{store}")
    except Exception:  # noqa: BLE001
        log.debug("notice failed", exc_info=True)


manager = Manager()
