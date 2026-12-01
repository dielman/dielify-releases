"""PC-only endpoints (/api/desktop/...) for the desktop app's settings screens.

Only the desktop window's own key works here (see auth.enable_desktop_token);
phones and other devices get 403.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from . import __version__, auth, credstore, winint
from . import settings as settings_mod
from .custom_api import Session, desktop_session, youtube
from . import library as library_mod
from .library import library_for
from .paths import app_data_dir, safe_name

router = APIRouter(prefix="/api/desktop", tags=["desktop"])


class ProfileInfo(BaseModel):
    name: str
    youtube_signed_in: bool
    library_path: str
    tracks: int


class PhoneDevice(BaseModel):
    id: int
    device_name: str
    created_at: float
    last_used_at: float | None


class PhoneUser(BaseModel):
    name: str
    profile: str
    devices: list[PhoneDevice]


class PersonInfo(BaseModel):
    name: str
    role: Literal["parent", "child"]
    store: str = Field(description="Whose music folder (and YouTube sign-in) this person uses")
    tracks: int = Field(description="Songs in their library")
    logins: list[str] = Field(description="Their phone logins")
    waiting: int = Field(0, description="Download requests waiting for a parent's OK")


class NewPerson(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class DesktopStatus(BaseModel):
    version: str
    data_folder: str
    log_file: str
    active_profile: str
    profiles: list[ProfileInfo]
    library_root: str
    podcasts_root: str = Field("", description="Podcast episodes' own folder (never inside the music folder)")
    books_root: str = Field("", description="Audiobooks' own folder (never inside the music folder)")
    quality: str
    preferred_format: str
    offline: bool
    keep_awake: bool
    reach: str = Field("both", description="Who can connect: both | home | tailscale")
    start_with_windows: bool
    server_port: int
    addresses: list[str] = Field(description="Addresses phones can use")
    phone_users: list[PhoneUser]
    people: list[PersonInfo] = Field(default_factory=list, description="Everyone sharing this PC's music")
    backup_folder: str = Field("", description='"" = backups off')
    backup_suggested: str = Field("", description="A sensible folder to offer when backups are off")
    last_backup: str | None = None
    last_backup_at: float | None = None
    backup_error: str | None = None
    setup_needed: bool = Field(False, description="Show the first-start wizard")


class DesktopChange(BaseModel):
    library_root: str | None = None
    podcasts_root: str | None = None
    books_root: str | None = None
    active_profile: str | None = None
    quality: Literal["auto", "high", "standard"] | None = None
    preferred_format: Literal["auto", "m4a", "opus"] | None = None
    offline: bool | None = None
    keep_awake: bool | None = None
    reach: Literal["both", "home", "tailscale"] | None = None
    start_with_windows: bool | None = None
    backup_folder: str | None = Field(None, description='"" turns backups off')


class NewProfile(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class NewPhoneUser(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    profile: str | None = None


class PhoneLogin(BaseModel):
    name: str
    profile: str
    password: str = Field(description="Shown once; type it into the phone app")


class ScanResult(BaseModel):
    added: int
    updated: int
    removed: int
    unchanged: int
    errors: list[str]
    kept_missing: int = Field(0, description="Songs whose files weren't found but were kept (ask, then "
                                             "scan again with remove_missing=true)")
    missing_reason: str | None = None


def _profiles(s: settings_mod.Settings) -> list[str]:
    """Profiles: sign-in files, the active one, and folders in the music folder. Windows
    names ignore case, so "josh" (a folder) and "Josh" (the sign-in) are one profile, named
    as the sign-in / settings have it (checking "josh" against Josh.dpapi failed: the file
    is locked to its exact name)."""
    names: dict[str, str] = {}
    # (folders in the music folder used to count too; since 1.0.7 they're artists, not people)
    for n in [*credstore.list_profiles(), s.active_profile, *(p["profile"] for p in library_mod.people()
                                                              if p["role"] == "parent")]:
        names.setdefault(n.casefold(), n)
    return sorted(names.values(), key=str.casefold)


def _waiting(profile: str) -> int:
    from .library import connect
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM downloads WHERE profile = ? AND status = 'approval'",
                            (profile,)).fetchone()[0]


def _signed_in(profile: str) -> bool:
    """A login file that can't be read counts as signed out (and is logged), so one bad
    file can't break every screen."""
    try:
        return credstore.load(profile) is not None
    except credstore.CredentialError as e:
        import logging
        logging.getLogger(__name__).warning("Can't read the YouTube sign-in of %s: %s", profile, e)
        return False


def _status() -> DesktopStatus:
    from .server import bind_addresses
    s = settings_mod.load()
    profiles = []
    for name in _profiles(s):
        lib = library_for(name, s)
        profiles.append(ProfileInfo(name=name, youtube_signed_in=_signed_in(name),
                                    library_path=str(lib.root), tracks=lib.stats()["tracks"]))
    users = [PhoneUser(name=u.name, profile=u.profile,
                       devices=[PhoneDevice(**{k: d[k] for k in ("id", "device_name", "created_at", "last_used_at")})
                                for d in auth.list_tokens(u.name)])
             for u in auth.list_users()]
    store = library_mod.person(s.active_profile)["store"]
    people = [PersonInfo(name=p["profile"], role=p["role"], store=p["store"],
                         tracks=library_for(p["profile"], s).stats()["tracks"],
                         logins=[u.name for u in users if u.profile.casefold() == p["profile"].casefold()],
                         waiting=_waiting(p["profile"]) if p["role"] == "child" else 0)
              for p in library_mod.people() if p["store"].casefold() == store.casefold()]
    from . import backup
    folder = Path(s.backup_folder) if s.backup_folder else None
    last = backup.last_backup(folder) if folder else None
    suggested = str(backup.suggested_folder(s))
    return DesktopStatus(
        backup_folder=s.backup_folder, backup_suggested=suggested,
        last_backup=str(last) if last else None, last_backup_at=last.stat().st_mtime if last else None,
        backup_error=backup.scheduler.last_error,
        version=__version__, data_folder=str(app_data_dir()),
        log_file=str(app_data_dir() / "logs" / "server.log"),
        active_profile=s.active_profile, profiles=profiles,
        library_root=s.library_root, podcasts_root=s.podcasts_root or str(s.default_podcasts_root()),
        books_root=s.books_root or str(s.default_books_root()), quality=s.quality, preferred_format=s.preferred_format,
        offline=s.offline, keep_awake=s.keep_awake, reach=s.reach, start_with_windows=winint.start_with_windows(),
        server_port=s.server_port,
        addresses=[f"http://{a}:{s.server_port}" for a in bind_addresses(s) if not a.startswith("127.")],
        phone_users=users, people=people, setup_needed=setup_needed(s))


# --- first start ---------------------------------------------------------------------------
def setup_needed(s: settings_mod.Settings | None = None) -> bool:
    """A new install: nobody has finished the wizard, there is no YouTube sign-in and no song.
    (Installs from before the wizard have a sign-in or songs, so they never see it.)"""
    s = s or settings_mod.load()
    if s.setup_done or credstore.list_profiles():
        return False
    with library_mod.connect() as conn:
        return conn.execute("SELECT 1 FROM tracks LIMIT 1").fetchone() is None


class SetupName(BaseModel):
    name: str = Field(min_length=1, max_length=40)


@router.post("/setup/name", response_model=DesktopStatus)
def setup_name(body: SetupName, s: Session = Depends(desktop_session)) -> DesktopStatus:
    """The wizard's "What's your name?": renames the empty first profile ("default")."""
    name = body.name.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use letters and numbers (and - or _), no spaces")
    if not setup_needed():
        raise HTTPException(status.HTTP_409_CONFLICT, "Dielify is already set up: add people in Settings > People & phones")
    cfg = settings_mod.load()
    old = cfg.active_profile
    if old.casefold() != name.casefold():
        with library_mod.connect() as conn:  # the old name was never used: nothing to carry over
            conn.execute("DELETE FROM people WHERE profile = ? COLLATE NOCASE", (old,))
    cfg.profile_library().mkdir(parents=True, exist_ok=True)  # one music folder (no per-person folders)
    settings_mod.set_value("active_profile", name)
    return _status()


@router.post("/setup/done", response_model=DesktopStatus)
def setup_done(s: Session = Depends(desktop_session)) -> DesktopStatus:
    settings_mod.set_value("setup_done", "true")
    return _status()


class RestoredPerson(BaseModel):
    name: str
    role: str
    songs: int
    youtube: bool | None = Field(None, description="Their YouTube sign-in works on this PC (parents only)")


class Restored(BaseModel):
    people: list[RestoredPerson]
    songs: int
    files_found: int
    playlists: int
    plays: int
    library_root: str
    phone_logins: int
    phone_logins_readable: int = Field(description="How many still work here (DPAPI: same PC + Windows user)")


@router.get("/setup/restored", response_model=Restored)
def restored(s: Session = Depends(desktop_session)) -> Restored:
    """What came back from a backup (the wizard's last page after a restore)."""
    cfg = settings_mod.load()
    people, found, total = [], 0, 0
    for p in library_mod.people():
        lib = library_for(p["profile"], cfg)
        youtube_ok = None
        if p["role"] == "parent":
            try:
                youtube_ok = bool(credstore.load(p["profile"]))
            except Exception:  # noqa: BLE001 - another PC / Windows user: DPAPI can't read it
                youtube_ok = False
        people.append(RestoredPerson(name=p["profile"], role=p["role"], songs=lib.stats()["tracks"], youtube=youtube_ok))
    with library_mod.connect() as conn:
        stores = {p["store"] for p in library_mod.people()} or {cfg.active_profile}
        for store in stores:
            lib = library_for(store, cfg)
            for t in conn.execute("SELECT * FROM tracks WHERE profile = ? COLLATE NOCASE", (store,)):
                total += 1
                found += lib.path_of(t).exists()
        playlists = conn.execute("SELECT COUNT(*) FROM playlists").fetchone()[0]
        plays = conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0]
    logins, readable = len(credstore.list_profiles(auth.STORE)), len(auth.list_users())
    return Restored(people=people, songs=total, files_found=found, playlists=playlists, plays=plays,
                    library_root=cfg.library_root, phone_logins=logins, phone_logins_readable=readable)


@router.get("/status", response_model=DesktopStatus)
def status_(s: Session = Depends(desktop_session)) -> DesktopStatus:
    return _status()


@router.put("/settings", response_model=DesktopStatus)
def change(body: DesktopChange, s: Session = Depends(desktop_session)) -> DesktopStatus:
    changes = body.model_dump(exclude_none=True)
    if "start_with_windows" in changes:
        winint.set_start_with_windows(changes.pop("start_with_windows"))
    if "library_root" in changes:
        root = Path(changes["library_root"]).expanduser()
        if not root.is_absolute():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a full folder path, e.g. D:\\Music")
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Can't use that folder: {e}") from e
    if "library_root" in changes or "podcasts_root" in changes:  # podcasts never inside the music folder
        cur = settings_mod.load()
        music = Path(changes.get("library_root") or cur.library_root).expanduser().resolve()
        pods = Path(changes.get("podcasts_root") or cur.podcasts_root or cur.default_podcasts_root()).expanduser()
        if not pods.is_absolute():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a full folder path, e.g. E:\\Podcasts")
        pods = pods.resolve()
        if pods == music or music in pods.parents or pods in music.parents:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "Keep podcasts and music in separate folders (neither inside the other)")
    if changes.get("podcasts_root"):
        from . import podcasts
        new = Path(changes.pop("podcasts_root")).expanduser().resolve()
        try:
            new.mkdir(parents=True, exist_ok=True)
            podcasts.relocate(new)
        except OSError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Can't use that folder: {e}") from e
    changes.pop("podcasts_root", None)
    if changes.get("books_root"):  # audiobooks: the same rule; their files move along
        cur = settings_mod.load()
        new = Path(changes.pop("books_root")).expanduser()
        if not new.is_absolute():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a full folder path, e.g. E:\\Audiobooks")
        new = new.resolve()
        music = Path(cur.library_root).resolve()
        if new == music or music in new.parents or new in music.parents:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "Keep audiobooks and music in separate folders (neither inside the other)")
        try:
            new.mkdir(parents=True, exist_ok=True)
            # audiobooks are your own files, often kept by another app (Libation...): never moved, Dielify just
            # looks in the new folder
            settings_mod.set_value("books_root", str(new))
            from . import books as books_mod
            for st in books_mod.stores():
                books_mod.scan(st)
        except OSError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Can't use that folder: {e}") from e
    changes.pop("books_root", None)
    if changes.get("backup_folder"):
        folder = Path(changes["backup_folder"]).expanduser()
        if not folder.is_absolute():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a full folder path, e.g. E:\\Dielify-backups")
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Can't use that folder: {e}") from e
        changes["backup_folder"] = str(folder)
    if "active_profile" in changes and safe_name(changes["active_profile"]) != changes["active_profile"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Names can use letters, numbers, - and _ only")
    for key, value in changes.items():
        settings_mod.set_value(key, str(value))
    if "backup_folder" in changes:  # a choice, incl. "off": never turned on by default again
        settings_mod.set_value("backup_chosen", "true")
    if changes.get("backup_folder"):
        from . import backup
        backup.scheduler.run_once()  # first backup straight away
    if "library_root" in changes or "active_profile" in changes:
        cfg = settings_mod.load()
        library_for(cfg.active_profile, cfg).scan()
    return _status()


@router.post("/backup", response_model=DesktopStatus)
def backup_now(s: Session = Depends(desktop_session)) -> DesktopStatus:
    from . import backup
    cfg = settings_mod.load()
    if not cfg.backup_folder:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a backup folder first")
    try:
        backup.make_backup(Path(cfg.backup_folder))
        backup.scheduler.last_error = None
    except Exception as e:
        backup.scheduler.last_error = f"{type(e).__name__}: {e}"
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Backup failed: {e}") from e
    return _status()


@router.post("/profiles", response_model=DesktopStatus)
def add_profile(body: NewProfile, s: Session = Depends(desktop_session)) -> DesktopStatus:
    if safe_name(body.name) != body.name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Names can use letters, numbers, - and _ only")
    cfg = settings_mod.load()
    cfg.profile_library(body.name).mkdir(parents=True, exist_ok=True)
    settings_mod.set_value("active_profile", body.name)
    return _status()


@router.post("/people", response_model=PhoneLogin)
def add_child(body: NewPerson, s: Session = Depends(desktop_session)) -> PhoneLogin:
    """A kids account: shares this PC's music folder and YouTube sign-in (behind the
    scenes), has its own library, and a phone login of the same name."""
    name = body.name.strip()
    if safe_name(name) != name or not name.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Names can use letters, numbers, - and _ only")
    cfg = settings_mod.load()
    taken = {n.casefold() for n in _profiles(cfg)} | {p["profile"].casefold() for p in library_mod.people()}
    taken |= {u.name.casefold() for u in auth.list_users()}
    if name.casefold() in taken:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{name} is already used on this PC; choose another name")
    store = library_mod.person(cfg.active_profile)["store"]
    library_mod.set_person(name, "child", store=store)
    try:
        u = auth.add_user(name, name)
    except ValueError as e:
        library_mod.forget_person(name)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return PhoneLogin(name=u.name, profile=u.profile, password=u.password)


@router.delete("/people/{name}", status_code=204)
def remove_child(name: str, s: Session = Depends(desktop_session)) -> Response:
    """Remove a kids account: its phone logins, library, history and playlists. Music
    files stay (songs only they had show under Household)."""
    p = next((p for p in library_mod.people() if p["profile"].casefold() == name.casefold()), None)
    if p is None or p["role"] != "child":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such kids account")
    for u in auth.list_users():
        if u.profile.casefold() == p["profile"].casefold():
            auth.remove_user(u.name)
    library_mod.forget_person(p["profile"])
    return Response(status_code=204)


# --- kids accounts: the parent's controls, approvals, stats -------------------------------

class KidControls(BaseModel):
    explicit: Literal["block", "allow"] = "block"
    clean_versions: bool = True
    lyrics_check: bool = True
    extra_words: list[str] = []
    downloads: Literal["auto", "approve"] = "auto"
    daily_limit: int = Field(50, ge=0, le=1000)
    youtube_search: bool = True
    discovery_play: bool = True
    blocked_artists: list[str] = []
    blocked_songs: list[dict] = []
    quiet_hours: bool = False
    quiet_from: str = Field("21:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    quiet_to: str = Field("07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    parent_sees_stats: bool = False
    blend: bool = Field(False, description="May make a Blend with someone in the household")
    jam: bool = Field(True, description="May join a Jam (every song in it is filtered for her)")
    picks: list[dict] = Field([], description="The parent's picks: YouTube items (album, artist, playlist, song)")
    radio_stations: list[str] = Field([], description="Live radio stations she may play (radio-browser ids); "
                                                      "none = no radio")


def _child(name: str) -> dict:
    p = next((p for p in library_mod.people() if p["profile"].casefold() == name.casefold()), None)
    if p is None or p["role"] != "child":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such kids account")
    return p


@router.get("/people/{name}/controls", response_model=KidControls)
def get_controls(name: str, s: Session = Depends(desktop_session)) -> KidControls:
    from . import kids
    from dataclasses import asdict
    return KidControls(**asdict(kids.load(_child(name)["profile"])))


@router.put("/people/{name}/controls", response_model=KidControls)
def put_controls(name: str, body: KidControls, s: Session = Depends(desktop_session)) -> KidControls:
    from . import kids, kids_home
    from dataclasses import asdict
    profile = _child(name)["profile"]
    try:
        c = kids.save(profile, kids.Controls.from_dict(body.model_dump()))
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    kids_home.forget(profile)
    import threading
    from . import blend
    threading.Thread(target=blend.rebuild_all, daemon=True, name="dielify-blend").start()  # Blend allowed / not
    return KidControls(**asdict(c))


from .custom_api import Approval, ApprovalList  # noqa: E402 (shared with the phone's /api/approvals)


class Decision(BaseModel):
    ids: list[int] = Field(min_length=1)
    allow: bool


@router.get("/approvals", response_model=ApprovalList)
def approvals(request: Request, s: Session = Depends(desktop_session)) -> ApprovalList:
    kids_ = [p["profile"] for p in library_mod.people() if p["role"] == "child" and p["store"] == s.lib.store]
    return ApprovalList(approvals=[Approval(id=j["id"], person=j["profile"], title=j["title"], artist=j["artist"],
                                            video_id=j["video_id"], requested_at=j["created_at"])
                                   for j in request.app.state.queue.approvals(kids_)])


@router.post("/approvals", response_model=ApprovalList)
def decide(body: Decision, request: Request, s: Session = Depends(desktop_session)) -> ApprovalList:
    request.app.state.queue.decide(body.ids, body.allow)
    return approvals(request, s)


@router.get("/people/{name}/stats")
def kid_stats(name: str, period: Literal["week", "month", "year", "all"] = "month",
              limit: int = Query(10, ge=1, le=50), s: Session = Depends(desktop_session)):
    """A kids account's stats, if its controls let the parent see them."""
    from . import kids
    from .custom_api import get_stats
    p = _child(name)
    if not kids.load(p["profile"]).parent_sees_stats:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{p['profile']}'s stats are private (Controls)")
    return get_stats(period, limit, Session(auth.ServerUser(p["profile"], p["profile"], ""), 0))


@router.get("/people/{name}/book-stats")
def kid_book_stats(name: str, s: Session = Depends(desktop_session)):
    """A kids account's audiobook listening, if its controls let the parent see stats (as with music)."""
    from . import booklog, books, kids
    from .book_api import _allowed
    p = _child(name)
    c = kids.load(p["profile"])
    if not c.parent_sees_stats:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{p['profile']}'s stats are private (Controls)")
    f = kids.KidFilter(p["profile"])
    seen = {r["id"]: books.details(r)["title"] for r in books.shelf(p["profile"]) if _allowed(f, books.details(r))}
    st = booklog.stats(p["profile"], set(seen))
    return {"total_s": st["total_s"], "week_s": st["week_s"], "finished_count": st["finished_count"],
            "books": [{"title": seen[b["book_id"]], "seconds": b["seconds"]} for b in st["books"][:10]]}


@router.delete("/youtube/{profile}", response_model=DesktopStatus)
def youtube_sign_out(profile: str, s: Session = Depends(desktop_session)) -> DesktopStatus:
    credstore.delete(profile)
    youtube.reset()
    return _status()


@router.post("/scan", response_model=ScanResult)
def scan(remove_missing: bool = False, s: Session = Depends(desktop_session)) -> ScanResult:
    res = s.lib.scan(remove_missing=remove_missing)
    return ScanResult(added=res.added, updated=res.updated, removed=res.removed,
                      unchanged=res.unchanged, errors=res.errors, kept_missing=res.kept_missing,
                      missing_reason=res.missing_reason)


@router.post("/phone-users", response_model=PhoneLogin)
def add_phone_user(body: NewPhoneUser, s: Session = Depends(desktop_session)) -> PhoneLogin:
    try:
        u = auth.add_user(body.name, body.profile or s.user.profile)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return PhoneLogin(name=u.name, profile=u.profile, password=u.password)


@router.post("/phone-users/{name}/password", response_model=PhoneLogin)
def new_phone_password(name: str, s: Session = Depends(desktop_session)) -> PhoneLogin:
    if auth.get_user(name) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such phone login")
    u = auth.set_password(name)
    return PhoneLogin(name=u.name, profile=u.profile, password=u.password)


@router.delete("/phone-users/{name}", status_code=204)
def remove_phone_user(name: str, s: Session = Depends(desktop_session)) -> Response:
    if not auth.remove_user(name):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such phone login")
    return Response(status_code=204)


@router.delete("/devices/{device_id}", status_code=204)
def remove_device(device_id: int, s: Session = Depends(desktop_session)) -> Response:
    if not auth.revoke_token(device_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such device")
    return Response(status_code=204)


# --- updates (installed app only; see updater.py) --------------------------------------

class UpdateInfo(BaseModel):
    current: str
    latest: str | None
    available: bool
    notes: str | None
    size: int | None
    configured: bool
    checked_at: float | None
    error: str | None
    installing: bool


@router.get("/update", response_model=UpdateInfo)
def update_status(s: Session = Depends(desktop_session)) -> UpdateInfo:
    from .updater import updater
    return UpdateInfo(**updater.as_dict())


@router.post("/update/check", response_model=UpdateInfo)
def update_check(s: Session = Depends(desktop_session)) -> UpdateInfo:
    from .updater import updater
    updater.check()
    return UpdateInfo(**updater.as_dict())


@router.post("/update/install", response_model=UpdateInfo)
def update_install(s: Session = Depends(desktop_session)) -> UpdateInfo:
    """Download + verify, start the installer; Dielify then closes and restarts updated."""
    from .updater import UpdateError, updater
    try:
        updater.install()
    except (UpdateError, OSError) as e:  # OSError includes download/network errors
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return UpdateInfo(**updater.as_dict())


# --- Maintenance (Josh, 29 Nov): Dielify's YouTube parts, health of the PC side -------------------

class DepsChoice(BaseModel):
    names: list[str] | None = Field(None, description="only these (yt-dlp, ytmusicapi, deno); none = all")


class DepsBack(BaseModel):
    builtin: bool = Field(False, description="True: the versions built into this Dielify")


class DepsSettings(BaseModel):
    auto: bool


def _in_background(name: str, fn) -> None:
    import threading
    threading.Thread(target=fn, name=name, daemon=True).start()


@router.get("/maintenance")
def maintenance(request: Request, s: Session = Depends(desktop_session)) -> dict:
    """Everything Settings > Maintenance shows: the YouTube parts and how the PC side is doing."""
    import shutil
    import time as _time
    from . import deps
    from .library import connect
    q = request.app.state.queue
    with connect() as conn:
        counts = dict(conn.execute("SELECT status, COUNT(*) FROM downloads GROUP BY status").fetchall())
        prem = conn.execute("SELECT premium FROM premium_state WHERE account = ? COLLATE NOCASE",
                            (library_mod.signin_of(s.user.profile),)).fetchone()
    cfg = settings_mod.load()
    try:
        disk = shutil.disk_usage(cfg.library_root)
        free = {"free_gb": round(disk.free / 1e9, 1), "total_gb": round(disk.total / 1e9, 1)}
    except OSError:
        free = None
    logs = app_data_dir() / "logs"
    log_bytes = sum(p.stat().st_size for p in logs.glob("*.log*")) if logs.is_dir() else 0
    return {
        "deps": deps.manager.as_dict(),
        "queue": {"running": q.running(), "held": q.held(), "waiting": counts.get("queued", 0),
                  "downloading": counts.get("downloading", 0) + counts.get("processing", 0),
                  "failed": counts.get("failed", 0)},
        "youtube_signed_in": credstore.load(library_mod.signin_of(s.user.profile)) is not None,
        "premium": None if prem is None else bool(prem[0]),
        "disk": free, "library_root": cfg.library_root,
        "logs": {"folder": str(logs), "mb": round(log_bytes / 1e6, 1)},
        "started_at": _started_at, "now": _time.time(), "version": __version__,
    }


@router.post("/maintenance/check")
def maintenance_check(request: Request, s: Session = Depends(desktop_session)) -> dict:
    from . import deps
    try:
        deps.manager.check()
    except deps.DepsError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    return maintenance(request, s)


@router.post("/maintenance/update", status_code=202)
def maintenance_update(body: DepsChoice, s: Session = Depends(desktop_session)) -> dict:
    """Download, test and switch to newer versions (takes a minute or two: poll GET /maintenance)."""
    from . import deps
    _in_background("dielify-deps-update", lambda: deps.manager.update(body.names))
    return {"started": True}


@router.post("/maintenance/test", status_code=202)
def maintenance_test(s: Session = Depends(desktop_session)) -> dict:
    from . import deps
    _in_background("dielify-deps-test", deps.manager.test_now)
    return {"started": True}


@router.post("/maintenance/back", status_code=202)
def maintenance_back(body: DepsBack, s: Session = Depends(desktop_session)) -> dict:
    from . import deps
    _in_background("dielify-deps-back", lambda: deps.manager.go_back(body.builtin))
    return {"started": True}


@router.put("/maintenance")
def maintenance_settings(body: DepsSettings, request: Request, s: Session = Depends(desktop_session)) -> dict:
    settings_mod.set_value("deps_auto", str(body.auto))
    return maintenance(request, s)


@router.post("/maintenance/retry-failed")
def maintenance_retry_failed(request: Request, s: Session = Depends(desktop_session)) -> dict:
    """Put failed downloads back in the queue (e.g. after YouTube was broken)."""
    from .library import connect
    with connect() as conn:
        n = conn.execute("UPDATE downloads SET status = 'queued', attempts = 0, error = NULL, not_before = 0, "
                         "progress = 0 WHERE status = 'failed' AND error NOT LIKE 'Daily download limit%' "
                         "AND error NOT LIKE 'Not allowed%'").rowcount
    request.app.state.queue.wake()
    return {"requeued": n}


import time as _t  # noqa: E402
_started_at = _t.time()


# --- 0.9.10: the PC installs app updates on the TVs (tvupdate.py) ------------------------------

class Tv(BaseModel):
    address: str
    name: str
    last_seen: float | None = None
    version_code: int | None = Field(None, description="Dielify's version on the TV when last checked")
    result: str | None = Field(None, description="What happened last time the PC checked it")
    checked: float | None = None


class Tvs(BaseModel):
    tvs: list[Tv]
    app_version: str | None = Field(None, description="The TV app this PC carries")
    adb: bool = Field(description="False: the Android tools (adb) aren't on this PC, so it can't update TVs")


def _tvs() -> Tvs:
    from . import appshare, tvupdate
    app = appshare.available()
    return Tvs(tvs=[Tv(address=ip, **{k: v.get(k) for k in ("name", "last_seen", "version_code", "result", "checked")})
                    for ip, v in sorted(tvupdate.known().items())],
               app_version=app["version"] if app else None, adb=tvupdate.find_adb() is not None)


@router.get("/tvs", response_model=Tvs)
def tvs(s: Session = Depends(desktop_session)) -> Tvs:
    """The TVs this PC knows (every TV that connected), for Settings > People & phones."""
    return _tvs()


@router.post("/tvs/update", response_model=Tvs)
def tvs_update(s: Session = Depends(desktop_session)) -> Tvs:
    """Install the TV app this PC carries on every TV that's older (not ones playing music)."""
    from . import tvupdate
    from .remote import tv_playing
    tvupdate.update_all(tv_playing)
    return _tvs()


@router.delete("/tvs/{address}", status_code=204)
def tvs_forget(address: str, s: Session = Depends(desktop_session)) -> Response:
    from . import tvupdate
    if not tvupdate.forget(address):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such TV")
    return Response(status_code=204)
