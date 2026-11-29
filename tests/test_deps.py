"""Dielify keeps yt-dlp & co. working by itself (deps.py, depsboot.py), and the download queue
survives YouTube breaking (29 Nov 2026: YouTube changed its player; the queue had stopped)."""

import hashlib
import io
import json
import sys
import time
import zipfile

import pytest

from dielify import deps, depsboot, downloads, settings
from dielify.deps import Release
from dielify.downloads import DownloadQueue
from dielify.library import connect
from test_api import login, make_client, setup  # noqa: F401
from dielify.yt_adapter import NotSignedIn, YouTubeChanged, YouTubeError, YTItem, _changed, _YdlLogger


# --- loading downloaded copies -------------------------------------------------------------------

def test_overlay_loads_a_package_and_its_submodules_from_its_folder(tmp_path):
    pkg = tmp_path / "v2" / "dielify_fakepkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("VERSION = 2\n")
    (pkg / "sub.py").write_text("WHERE = 'v2'\n")
    o = depsboot._Overlay()
    o.roots = {"dielify_fakepkg": str(tmp_path / "v2")}
    sys.meta_path.insert(0, o)
    try:
        import dielify_fakepkg
        import dielify_fakepkg.sub
        assert dielify_fakepkg.VERSION == 2 and dielify_fakepkg.sub.WHERE == "v2"
    finally:
        sys.meta_path.remove(o)
        for m in [m for m in sys.modules if m.startswith("dielify_fakepkg")]:
            del sys.modules[m]


def test_two_failed_starts_go_back_to_the_previous_set(monkeypatch, isolated_home):
    for name in ("yt-dlp-9999.2", "yt-dlp-9999.1"):
        (isolated_home / "deps" / "pkgs" / name / "yt_dlp").mkdir(parents=True)
    depsboot.write_state({"active": {"yt-dlp": {"version": "9999.2", "dir": "pkgs/yt-dlp-9999.2"}},
                          "previous": {"yt-dlp": {"version": "9999.1", "dir": "pkgs/yt-dlp-9999.1"}}, "boots": 2,
                          "built_with": depsboot.app_version()})
    monkeypatch.setenv("DIELIFY_DEPS_OVERLAY", "1")
    monkeypatch.setattr(depsboot, "apply", lambda entries: applied.append(entries))
    applied = []
    depsboot.activate()
    assert applied[0]["yt-dlp"]["version"] == "9999.1"
    st = depsboot.read_state()
    assert st["active"]["yt-dlp"]["version"] == "9999.1" and st["boots"] == 0 and "went back" in st["note"]


# --- what to update ----------------------------------------------------------------------------

def rel(name, version, age_h=48, requires=()):
    return Release(name, version, f"https://files.pythonhosted.org/{name}-{version}.whl", "0" * 64, 10,
                   time.time() - age_h * 3600, list(requires))


def test_plan_takes_newer_old_enough_releases_and_the_solver_yt_dlp_wants(monkeypatch):
    monkeypatch.setattr(deps, "running_versions", lambda: {"yt-dlp": "2026.10.26", "yt-dlp-ejs": "0.7.0",
                                                           "ytmusicapi": "1.12.3", "deno": "2.9.8"})
    found = {"yt-dlp": rel("yt-dlp", "2026.11.23", requires=["yt-dlp-ejs==0.8.0; extra == 'default'",
                                                              "deno>=2.9.9; extra == 'deno'"]),
             "yt-dlp-ejs": rel("yt-dlp-ejs", "0.8.0"), "ytmusicapi": rel("ytmusicapi", "1.12.4", age_h=2),
             "deno": rel("deno", "2.9.9")}
    m = deps.Manager()
    names = sorted(r.name for r in m.plan(found, None, deps.AUTO_MIN_AGE_S))
    assert names == ["deno", "yt-dlp", "yt-dlp-ejs"]          # ytmusicapi is only 2 hours old
    assert "ytmusicapi" in [r.name for r in m.plan(found, None, 0)]  # "Update now" takes it
    assert [r.name for r in m.plan(found, ["ytmusicapi"], 0)] == ["ytmusicapi"]


def test_nothing_to_do_when_up_to_date(monkeypatch):
    monkeypatch.setattr(deps, "running_versions", lambda: {"yt-dlp": "2026.11.23", "yt-dlp-ejs": "0.8.0",
                                                           "ytmusicapi": "1.12.4", "deno": "2.9.8"})
    found = {"yt-dlp": rel("yt-dlp", "2026.11.23"), "yt-dlp-ejs": rel("yt-dlp-ejs", "0.8.0"),
             "ytmusicapi": rel("ytmusicapi", "1.12.4"), "deno": rel("deno", "2.9.8")}
    assert deps.Manager().plan(found, None, 0) == []


# --- download + unpack -------------------------------------------------------------------------

def wheel_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


class FakeHTTP:
    def __init__(self, data: bytes):
        self.data = data

    def get(self, url, stream=False, timeout=None):
        data = self.data

        class R:
            def raise_for_status(self):
                pass

            def iter_content(self, n):
                yield data

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass
        return R()


def test_download_must_match_pypis_fingerprint(isolated_home):
    data = wheel_bytes({"yt_dlp/__init__.py": b"x = 1\n"})
    good = Release("yt-dlp", "9", "https://files.pythonhosted.org/yt_dlp-9-py3-none-any.whl",
                   hashlib.sha256(data).hexdigest(), len(data), 0, [])
    folder = deps._unpack(deps._download(FakeHTTP(data), good), good)
    assert (folder / "yt_dlp" / "__init__.py").exists()
    bad = Release(**{**good.__dict__, "sha256": "1" * 64})
    with pytest.raises(deps.DepsError, match="fingerprint"):
        deps._download(FakeHTTP(data), bad)


def test_unpack_refuses_files_outside_its_folder_and_keeps_only_deno_exe(isolated_home, tmp_path):
    evil = tmp_path / "evil.whl"
    evil.write_bytes(wheel_bytes({"yt_dlp/__init__.py": b"", "../../outside.py": b"bad"}))
    with pytest.raises(deps.DepsError, match="outside"):
        deps._unpack(evil, rel("yt-dlp", "9"))
    w = tmp_path / "deno.whl"
    w.write_bytes(wheel_bytes({"deno/__init__.py": b"", "deno-2.9.9.data/scripts/deno.exe": b"MZ"}))
    folder = deps._unpack(w, rel("deno", "2.9.9"))
    assert sorted(p.name for p in folder.iterdir()) == ["deno.exe"]


def test_a_set_that_fails_the_youtube_test_is_not_used(monkeypatch, isolated_home):
    m = deps.Manager()
    monkeypatch.setattr(m, "check", lambda: {"yt-dlp": rel("yt-dlp", "9")})
    monkeypatch.setattr(m, "plan", lambda found, names, age, auto=False: [found["yt-dlp"]])
    folder = isolated_home / "deps" / "pkgs" / "yt-dlp-9"

    def fake_download(http, r):
        (folder / "yt_dlp").mkdir(parents=True)
        return folder
    monkeypatch.setattr(deps, "_download", fake_download)
    monkeypatch.setattr(deps, "_unpack", lambda w, r: w)
    monkeypatch.setattr(deps, "selftest", lambda entries: {"ok": False, "detail": "No audio came back"} if "yt-dlp" in entries
                        else {"ok": True, "detail": "YouTube works"})
    assert "didn't pass" in m.update()
    assert not folder.exists() and not depsboot.read_state().get("active")

    used = []
    monkeypatch.setattr(deps, "_download", fake_download)
    monkeypatch.setattr(deps, "selftest", lambda entries: used.append(entries) or {"ok": True, "detail": "YouTube works",
                                                                                    "passed": ["Search"]})
    monkeypatch.setattr(deps, "reload_modules", lambda: None)
    monkeypatch.setattr(depsboot, "apply", lambda entries: None)
    assert m.update() == "Now using yt-dlp 9"
    assert depsboot.read_state()["active"]["yt-dlp"] == {"version": "9", "dir": str(folder.relative_to(isolated_home / "deps"))}
    assert used[1]["yt-dlp"]["dir"] == str(folder) and "yt-dlp" not in used[0]  # in use first, then the new


# --- spotting YouTube's change -----------------------------------------------------------------

def test_failed_challenge_without_audio_is_youtube_changing():
    log = _YdlLogger()
    log.warning('[youtube] [jsc] Error solving 2 challenge requests using "deno" provider: ...')
    assert log.challenge_failed
    assert _changed(log, Exception("ERROR: [youtube] x: Requested format is not available."))
    assert not _changed(_YdlLogger(), Exception("Requested format is not available."))  # a one-off hiccup
    assert not _changed(log, Exception("Video unavailable"))


# --- the download queue keeps going --------------------------------------------------------------

class Adapter:
    def __init__(self, fail=None, check_fail=None):
        self.fail, self.check_fail = fail, check_fail

    def account_name(self):
        if self.check_fail:
            raise self.check_fail
        return "Josh"


@pytest.fixture
def queue(tmp_path, monkeypatch):
    settings.set_value("library_root", str(tmp_path / "Music"))
    holder = {"adapter": Adapter()}
    q = DownloadQueue(adapter_factory=lambda p: holder["adapter"])
    q.holder = holder
    q.enqueue("josh", [YTItem("song", "abc123", "Under Pressure"), YTItem("song", "def456", "Loser")], "song")
    return q


def test_youtube_changing_holds_downloads_without_using_up_attempts(queue, monkeypatch):
    def broken(*a, **k):
        raise YouTubeChanged("YouTube changed something")
    monkeypatch.setattr(downloads, "download_track", broken)
    job, _ = queue._next_job()
    queue._process(job)
    with connect() as conn:
        rows = conn.execute("SELECT status, attempts, error, not_before FROM downloads").fetchall()
    assert all(r["status"] == "queued" and r["attempts"] == 0 for r in rows)
    assert all(r["error"].startswith("Waiting: YouTube changed") and r["not_before"] > time.time() for r in rows)
    queue.resume_after_youtube()
    assert queue._next_job()[0] is not None


def test_a_sign_in_check_that_cant_reach_youtube_doesnt_stop_the_queue(queue):
    queue.holder["adapter"] = Adapter(check_fail=YouTubeError("Couldn't confirm the sign-in: timeout"))
    job, _ = queue._next_job()
    queue._process(job)  # used to raise and end the worker thread
    assert queue.held() and "couldn't reach YouTube" in queue.held()[0]["reason"]


def test_worker_survives_anything_and_the_watchdog_restarts_it(queue, monkeypatch):
    calls = []

    def boom(job):
        calls.append(job["id"])
        raise RuntimeError("something unexpected")
    monkeypatch.setattr(queue, "_process", boom)
    monkeypatch.setattr(queue._stop, "wait", lambda t: queue._stop.is_set())
    queue.start()
    for _ in range(100):
        if len(calls) >= 2:
            break
        time.sleep(0.02)
    assert queue.running() and len(calls) >= 2  # both songs tried, the thread lives on
    queue.stop()
    queue._stop.clear()  # a thread that died by itself (not stopped) is started again
    queue._thread = type("Dead", (), {"is_alive": lambda self: False})()
    started = []
    monkeypatch.setattr(queue, "start", lambda: started.append(1))
    queue.ensure_running()
    assert started == [1]


def test_maintenance_page_and_settings(monkeypatch, setup):
    monkeypatch.setattr(deps, "running_versions", lambda: {"yt-dlp": "2026.11.23", "yt-dlp-ejs": "0.8.0",
                                                           "ytmusicapi": "1.12.3", "deno": "2.9.8"})
    from dielify import auth
    with make_client() as c:
        h = {"Authorization": f"Bearer {auth.enable_desktop_token()}"}
        m = c.get("/api/desktop/maintenance", headers=h).json()
        assert m["queue"]["running"] and m["deps"]["auto"] is True
        assert [i["name"] for i in m["deps"]["items"]] == ["yt-dlp", "yt-dlp-ejs", "ytmusicapi", "deno"]
        assert c.put("/api/desktop/maintenance", json={"auto": False}, headers=h).json()["deps"]["auto"] is False
        phone = login(c)
        assert c.get("/api/desktop/maintenance", headers=phone).status_code == 403


def test_youtube_breaking_tells_the_household_and_fixing_it_resumes_downloads(setup, monkeypatch):
    from dielify import notices
    settings.set_value("active_profile", "josh")
    m = deps.Manager()
    m.started = True
    resumed = []
    m.queue = type("Q", (), {"resume_after_youtube": lambda self: resumed.append(1)})()
    m.youtube_broken("yt-dlp couldn't read YouTube's player")
    m.youtube_broken("again")  # one notice, one wake-up
    [n] = notices.for_person("josh")
    assert n["title"] == "YouTube changed something" and m._wake.is_set()
    m.youtube_ok(fixed_by="yt-dlp 2026.11.23")
    [n] = notices.for_person("josh")
    assert n["title"] == "YouTube works again" and "2026.11.23" in n["body"] and resumed == [1]
    m.youtube_ok()  # nothing more happens
    assert resumed == [1]


def test_a_new_set_that_breaks_any_part_dielify_uses_is_refused(monkeypatch, isolated_home):
    m = deps.Manager()
    monkeypatch.setattr(m, "check", lambda: {"ytmusicapi": rel("ytmusicapi", "9")})
    monkeypatch.setattr(m, "plan", lambda found, names, age, auto=False: [found["ytmusicapi"]])
    folder = isolated_home / "deps" / "pkgs" / "ytmusicapi-9"

    def fake_download(http, r):
        (folder / "ytmusicapi").mkdir(parents=True)
        return folder
    monkeypatch.setattr(deps, "_download", fake_download)
    monkeypatch.setattr(deps, "_unpack", lambda w, r: w)
    everything = ["Album", "Audio lookup", "Download", "Home feed", "Search"]
    monkeypatch.setattr(deps, "selftest", lambda entries: {"ok": True, "detail": "YouTube works",
                        "passed": everything if "ytmusicapi" not in entries else everything[1:]})
    assert m.update() == "ytmusicapi 9 broke part of Dielify (Album), so Dielify kept what it had"
    assert not folder.exists()


def test_automatic_updates_stay_careful(monkeypatch):
    monkeypatch.setattr(deps, "running_versions", lambda: {"yt-dlp": "2026.11.23", "yt-dlp-ejs": "0.8.0",
                                                           "ytmusicapi": "1.12.3", "deno": "2.9.8"})
    found = {"yt-dlp": rel("yt-dlp", "2026.12.1"), "yt-dlp-ejs": rel("yt-dlp-ejs", "0.8.0"),
             "ytmusicapi": rel("ytmusicapi", "1.13.0"), "deno": rel("deno", "3.0.0")}
    m = deps.Manager()
    # by itself: yt-dlp (date numbers), not ytmusicapi 1.13 or Deno 3 (may change how they work)
    assert [r.name for r in m.plan(found, None, 0, auto=True)] == ["yt-dlp"]
    assert sorted(r.name for r in m.plan(found, None, 0)) == ["deno", "yt-dlp", "ytmusicapi"]  # Update now
    depsboot.write_state({"skip": {"yt-dlp": "2026.12.1"}})  # gone back from it before
    assert m.plan(found, None, 0, auto=True) == []
    found["yt-dlp"].requires_python = ">=3.99"  # needs a newer Python than Dielify has
    assert "yt-dlp" not in [r.name for r in m.plan(found, None, 0)]


def test_a_dielify_update_with_newer_built_in_copies_drops_older_downloads(monkeypatch):
    builtin = {"yt-dlp": "2026.12.20", "yt-dlp-ejs": "0.9.0", "ytmusicapi": "1.12.3"}
    monkeypatch.setattr(depsboot, "builtin_version", lambda n: builtin.get(n))
    state = {"active": {"yt-dlp": {"version": "2026.11.23"}, "yt-dlp-ejs": {"version": "0.8.0"},
                        "ytmusicapi": {"version": "1.12.4"}, "deno": {"version": "2.9.9"}}}
    assert depsboot.drop_outdated(state)
    assert sorted(state["active"]) == ["deno", "ytmusicapi"]  # newer ytmusicapi stays; Deno is checked later


def test_previous_copy_of_the_same_package_is_kept_for_going_back(isolated_home):
    pk = isolated_home / "deps" / "pkgs"
    for n in ("yt-dlp-1", "yt-dlp-2", "yt-dlp-0"):
        (pk / n).mkdir(parents=True)
    deps._prune({"yt-dlp": {"dir": str(pk / "yt-dlp-2")}}, {"yt-dlp": {"dir": str(pk / "yt-dlp-1")}})
    assert sorted(p.name for p in pk.iterdir()) == ["yt-dlp-1", "yt-dlp-2"]


def test_switching_waits_for_a_running_download(monkeypatch, isolated_home):
    events = []

    class Q:
        working = True

        def hold_for_swap(self, on):
            events.append(("hold", on))

        def reset_adapters(self):
            pass
    q = Q()
    m = deps.Manager()
    m.queue = q
    monkeypatch.setattr(deps.time, "sleep", lambda s: (events.append("waited"), setattr(q, "working", False)))
    monkeypatch.setattr(depsboot, "apply", lambda e: events.append("switched"))
    monkeypatch.setattr(deps, "reload_modules", lambda: None)
    m._use({}, {})
    assert events == [("hold", True), "waited", "switched", ("hold", False)]


def test_nothing_is_switched_under_a_download_that_never_ends(monkeypatch, isolated_home):
    class Q:
        working = True

        def hold_for_swap(self, on):
            pass
    m = deps.Manager()
    m.queue = Q()
    monkeypatch.setattr(deps, "SWAP_WAIT_S", 0)
    monkeypatch.setattr(depsboot, "apply", lambda e: pytest.fail("switched under a running download"))
    m._use({"yt-dlp": {"version": "9", "dir": str(isolated_home / "x")}}, {})
    assert m.restart_needed and depsboot.read_state()["active"]["yt-dlp"]["version"] == "9"  # from the next start
