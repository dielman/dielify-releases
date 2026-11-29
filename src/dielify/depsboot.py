"""Use newer copies of yt-dlp, its challenge solver, ytmusicapi and Deno that Dielify downloaded by
itself (deps.py), instead of the ones built into the installed app. YouTube breaks yt-dlp every
few weeks (25 Nov 2026: every YouTube song failed until yt-dlp 2026.11.23); this way a fixed
yt-dlp doesn't need a new Dielify build (Josh, 29 Nov).

Kept tiny on purpose: it runs when the dielify package is first imported, before anything imports
yt_dlp. Newer copies live in <data>/deps/pkgs/<name>-<version>/ and deps/state.json says which are
in use. A finder placed first in sys.meta_path loads those packages from there (PyInstaller's own
finder would otherwise always serve the built-in copy).

Fallbacks: DIELIFY_NO_DEPS=1 = built-in copies only. If the desktop app started twice in a row
without reaching "running fine" (deps.boot_ok), the previous set is put back first.
"""

from __future__ import annotations

import importlib.machinery
import json
import os
import sys
from pathlib import Path

# pip name -> the top-level import name (Deno is a program: its folder goes on PATH instead)
IMPORT_NAMES = {"yt-dlp": "yt_dlp", "yt-dlp-ejs": "yt_dlp_ejs", "ytmusicapi": "ytmusicapi"}
BOOTS_BEFORE_ROLLBACK = 2


def app_version() -> str:
    from . import __version__
    return __version__


def _vt(v: str | None) -> tuple:
    import re
    return tuple(int(x) for x in re.findall(r"\d+", v or "")) or (0,)


def builtin_version(name: str) -> str | None:
    """The version built into this Dielify (its package metadata; the downloaded copies' folders
    aren't on sys.path, so this never sees them)."""
    try:
        from importlib.metadata import version
        return version(name)
    except Exception:  # noqa: BLE001
        return None


def drop_outdated(state: dict) -> bool:
    """After Dielify itself was updated: downloaded copies no newer than the built-in ones go (a new
    build can bring a newer yt-dlp than the one downloaded before). The solver goes with yt-dlp."""
    active = dict(state.get("active") or {})
    changed = False
    for name in ("yt-dlp", "ytmusicapi", "yt-dlp-ejs"):
        e = active.get(name)
        if not e:
            continue
        built = builtin_version(name)
        outdated = built is not None and _vt(built) >= _vt(e.get("version"))
        if name == "yt-dlp-ejs":  # only together with yt-dlp, or when it's the same version
            outdated = "yt-dlp" not in active or (built is not None and _vt(built) == _vt(e.get("version")))
        if outdated:
            active.pop(name)
            changed = True
    if changed:
        state["active"] = active
    return changed


def deps_dir() -> Path:
    home = os.environ.get("DIELIFY_HOME")
    if home:
        return Path(home) / "deps"
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Dielify" / "deps"


def read_state() -> dict:
    try:
        return json.loads((deps_dir() / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_state(state: dict) -> None:
    d = deps_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, d / "state.json")


class _Overlay:
    """Finds the overridden packages (and all their submodules) in their own folders."""

    def __init__(self) -> None:
        self.roots: dict[str, str] = {}  # import name -> folder that holds it

    def find_spec(self, name, path=None, target=None):
        top = name.partition(".")[0]
        root = self.roots.get(top)
        if root is None:
            return None
        search = [root] if "." not in name else path
        return importlib.machinery.PathFinder.find_spec(name, search)

    def invalidate_caches(self) -> None:
        pass


overlay = _Overlay()
active: dict[str, dict] = {}  # what this process uses: name -> {"version", "dir" (absolute)}
deno_dir: str | None = None


def _resolve(entries: dict) -> dict[str, dict]:
    out = {}
    for name, e in (entries or {}).items():
        folder = Path(e.get("dir", ""))
        if not folder.is_absolute():
            folder = deps_dir() / folder
        if folder.is_dir() and (name == "deno" and (folder / "deno.exe").exists()
                                or name in IMPORT_NAMES and (folder / IMPORT_NAMES[name]).is_dir()):
            out[name] = {"version": e.get("version"), "dir": str(folder)}
    return out


def apply(entries: dict[str, dict]) -> None:
    """Use these copies from now on (and the built-in copy for anything not listed).
    Modules already imported keep working; callers drop them (deps.reload_modules) to switch."""
    global deno_dir
    active.clear()
    active.update(entries)
    overlay.roots = {IMPORT_NAMES[n]: e["dir"] for n, e in entries.items() if n in IMPORT_NAMES}
    if overlay not in sys.meta_path:
        sys.meta_path.insert(0, overlay)
    deno = entries.get("deno")
    deno_dir = deno["dir"] if deno else None
    put_deno_first()


def put_deno_first() -> None:
    """Deno is found on PATH (yt-dlp runs it for YouTube's challenges): the downloaded copy first."""
    if deno_dir:
        parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and p != deno_dir]
        os.environ["PATH"] = os.pathsep.join([deno_dir, *parts])


def activate() -> None:
    if os.environ.get("DIELIFY_NO_DEPS") == "1":
        return
    trial = os.environ.get("DIELIFY_DEPS_TRY")  # a self-test of a new set (deps.selftest)
    if trial:
        try:
            apply(_resolve(json.loads(trial)))
        except ValueError:
            pass
        return
    # Only the installed app uses downloaded copies by default; a development copy uses the
    # virtualenv's (set DIELIFY_DEPS_OVERLAY=1 to try them there).
    if not (getattr(sys, "frozen", False) or os.environ.get("DIELIFY_DEPS_OVERLAY") == "1"):
        return
    state = read_state()
    if not state.get("active"):
        return
    if state.get("boots", 0) >= BOOTS_BEFORE_ROLLBACK:  # started twice without getting going
        state["note"] = ("Dielify didn't start properly twice in a row after updating its YouTube parts, "
                         "so it went back to the versions it used before.")
        state["active"], state["previous"] = state.get("previous") or {}, state.get("active")
        state["boots"] = 0
        try:
            write_state(state)
        except OSError:
            pass
    if state.get("built_with") != app_version():  # Dielify was updated since: keep only newer copies
        drop_outdated(state)
        state["built_with"] = app_version()
        try:
            write_state(state)
        except OSError:
            pass
    apply(_resolve(state.get("active")))
