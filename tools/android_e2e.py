"""The phone app's key flows on the Android emulator, against a throwaway test copy of the PC.

Usage (from the repo):  .venv\\Scripts\\python tools\\android_e2e.py
Needs: the Android SDK at E:\\Android\\Sdk with the AVD "Medium_Phone_API_37.0" (started headless if no
emulator is running). Nothing touches Josh's real data: the PC side is build/dev_design.py (a temporary data
folder with a made-up library and fake YouTube), the phone side is the test build com.dielify.app.debug,
cleared first.

Flows: sign in -> Library shows the albums -> open an album -> play a song (Android's media session says
PLAYING) -> Downloads -> Cancel all -> the PC's queue is empty. Exit code 1 if any step fails.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SDK = Path(os.environ.get("ANDROID_HOME") or r"E:\Android\Sdk")
ADB = str(SDK / "platform-tools" / "adb.exe")
EMULATOR = str(SDK / "emulator" / "emulator.exe")
AVD = "Medium_Phone_API_37.0"
APP = "com.dielify.app.debug"
JBR = r"C:\Program Files\Android\Android Studio\jbr"
URL_FILE = ROOT / "build" / "dev_design_url.txt"
PC = "10.0.2.2:4796"  # the PC as the emulator sees it


def adb(*args: str, check: bool = True) -> str:
    p = subprocess.run([ADB, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)}: {p.stderr.strip() or p.stdout.strip()}")
    return p.stdout


def ensure_emulator() -> None:
    if re.search(r"^emulator-\d+\s+device", adb("devices"), re.M):
        return
    print("Starting the emulator (headless)…")
    subprocess.Popen([EMULATOR, "-avd", AVD, "-no-window", "-no-audio", "-no-snapshot-save"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    adb("wait-for-device")
    for _ in range(180):
        if adb("shell", "getprop", "sys.boot_completed", check=False).strip() == "1":
            return
        time.sleep(2)
    raise RuntimeError("the emulator didn't finish starting")


def build_and_install() -> None:
    env = dict(os.environ, JAVA_HOME=os.environ.get("JAVA_HOME") or JBR)
    subprocess.run([str(ROOT / "android" / "gradlew.bat"), "-q", ":app:assembleDebug"], cwd=ROOT / "android",
                   env=env, check=True)
    apk = ROOT / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    adb("install", "-r", str(apk))
    adb("shell", "pm", "clear", APP)
    for perm in ("android.permission.ACCESS_LOCAL_NETWORK", "android.permission.POST_NOTIFICATIONS"):
        adb("shell", "pm", "grant", APP, perm, check=False)


def start_pc() -> tuple[subprocess.Popen, str]:
    URL_FILE.unlink(missing_ok=True)
    proc = subprocess.Popen([sys.executable, str(ROOT / "build" / "dev_design.py")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if URL_FILE.exists() and URL_FILE.read_text().strip():
            return proc, URL_FILE.read_text().strip().split("#t=")[1]
        time.sleep(1)
    proc.kill()
    raise RuntimeError("the test copy of the PC didn't start")


# --- reading and tapping the screen ------------------------------------------------------------------

def screen() -> list[dict]:
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", check=False)
    xml = adb("exec-out", "cat", "/sdcard/ui.xml", check=False)
    nodes = []
    for m in re.finditer(r'<node [^>]*?text="([^"]*)"[^>]*?content-desc="([^"]*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml):
        text, desc, x1, y1, x2, y2 = m.groups()
        nodes.append({"text": text, "desc": desc, "x": (int(x1) + int(x2)) // 2, "y": (int(y1) + int(y2)) // 2})
    return nodes


def find(label: str, timeout: float = 20, last: bool = False) -> dict:
    end = time.time() + timeout
    seen: list[dict] = []
    while time.time() < end:
        seen = screen()
        hits = [n for n in seen if label in (n["text"], n["desc"])]
        if hits:
            return hits[-1] if last else hits[0]
        time.sleep(1)
    shown = [n["text"] or n["desc"] for n in seen if n["text"] or n["desc"]][:25]
    raise AssertionError(f'"{label}" never showed up on the screen (it showed: {shown})')


def tap(label: str, **kw) -> None:
    n = find(label, **kw)
    adb("shell", "input", "tap", str(n["x"]), str(n["y"]))


def scroll_to(label: str, tries: int = 6) -> dict:
    """Swipe up until `label` is on the screen (the tab bar is on every page since 1 Dec, so less fits)."""
    for _ in range(tries):
        try:
            return find(label, timeout=3)
        except AssertionError:
            adb("shell", "input", "swipe", "540", "1500", "540", "900", "400")
            time.sleep(0.8)
    return find(label, timeout=3)


def type_into(label: str, text: str) -> None:
    tap(label)
    time.sleep(0.3)
    adb("shell", "input", "text", text.replace(" ", "%s"))


def to_tabs() -> None:
    """Back until a tab's start page (the one with the ☰ menu)."""
    for _ in range(6):
        if any(n["desc"] == "Menu" for n in screen()):  # a tab's start page (☰); the tab bar is on every page since 1 Dec
            return
        adb("shell", "input", "keyevent", "KEYCODE_BACK")
        time.sleep(0.8)


def open_downloads() -> None:
    """Downloads is in the ☰ menu since the Books tab took its place (Josh, 30 Nov)."""
    tap("Menu")
    tap("Downloads", last=True)


def media_state() -> str:
    out = adb("shell", "dumpsys", "media_session", check=False)
    m = re.search(r"package=" + re.escape(APP) + r".*?state=PlaybackState \{state=(\w+)", out, re.S)
    return m.group(1) if m else "none"


def api(key: str, path: str, body: dict | None = None, method: str | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("http://127.0.0.1:4796" + path, data=data, method=method or ("POST" if data else "GET"),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 - the local test copy
        return json.load(r) if r.status != 204 else {}


def make_kid_request(desk_key: str) -> str:
    """A child (emma) whose downloads need a parent's OK asks for a song: returns her key."""
    pw = api(desk_key, "/api/desktop/people", {"name": "emma"})["password"]
    cur = api(desk_key, "/api/desktop/people/emma/controls")
    api(desk_key, "/api/desktop/people/emma/controls", {**cur, "downloads": "approve"}, method="PUT")
    kid = api("", "/api/auth/login", {"username": "emma", "password": pw, "device_name": "e2e"})["token"]
    api(kid, "/api/downloads", {"type": "song", "id": "BaxnrepwXck", "title": "Under Pressure"})
    return kid


def pc_queue(key: str) -> int:
    req = urllib.request.Request("http://127.0.0.1:4796/api/downloads?active=true",
                                 headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - the local test copy
        return json.load(r)["active_total"]


# --- a pretend PC on the remote-control link (Play on / Spotify-Connect checks) ------------------------

class FakePC:
    """Connects to /api/remote as a PC, plays a song (so it becomes the active device), and keeps every message."""

    def __init__(self, key: str):
        import threading
        from websockets.sync.client import connect
        self.ws = connect(f"ws://127.0.0.1:4796/api/remote?token={key}").__enter__()
        self.got: list[dict] = []
        self.ws.send(json.dumps({"type": "hello", "device": "e2e-pc", "name": "Test PC", "kind": "pc"}))
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            for raw in self.ws:
                self.got.append(json.loads(raw))
        except Exception:  # noqa: BLE001 - closed
            pass

    def play_a_song(self) -> None:
        self.ws.send(json.dumps({"type": "state", "state": {"playing": True, "position_ms": 1000, "duration_ms": 200000,
                                                            "volume": 0.5, "index": 0,
                                                            "queue": [{"video_id": "BaxnrepwXck", "title": "Under Pressure"}]}}))

    def wait(self, pred, timeout: float = 25):
        end = time.time() + timeout
        while time.time() < end:
            for m in list(self.got):
                if pred(m):
                    return m
            time.sleep(0.3)
        return None

    def close(self) -> None:
        self.ws.close()


# --- the flows -----------------------------------------------------------------------------------

def run() -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    def step(name: str, fn) -> None:
        try:
            note = fn() or ""
            results.append((name, True, note))
            print(f"  PASS  {name} {note}")
        except Exception as e:  # noqa: BLE001 - report and go on
            results.append((name, False, str(e)))
            print(f"  FAIL  {name}: {e}")
            adb("exec-out", "screencap", "-p", check=False)

    ensure_emulator()
    print("Building and installing the test build…")
    build_and_install()
    pc, key = start_pc()
    try:
        adb("shell", "am", "start", "-n", f"{APP}/com.dielify.app.ui.MainActivity")

        def sign_in():
            type_into("Home address", PC)
            type_into("Phone login name", "josh")
            type_into("Password", "sesame")
            adb("shell", "input", "keyevent", "KEYCODE_BACK")  # close the keyboard
            tap("Sign in", last=True)
            find("Music", timeout=30)
        step("Sign in", sign_in)
        def library():
            tap("Music", last=True)  # the bottom tab (the app opens on Home)
            find("Afterglow Avenue", timeout=30)
        step("Library shows the albums", library)

        def play():
            tap("Afterglow Avenue")
            tap("Paper Satellites")
            for _ in range(20):
                if media_state() == "PLAYING":
                    adb("shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE")  # the test songs are ~20 s long
                    return "(media session: PLAYING)"
                time.sleep(1)
            raise AssertionError(f"the song didn't start (media session: {media_state()})")
        step("Open an album and play a song", play)

        def go_to_album():
            tap("Paper Satellites", last=True)  # the mini player -> Now playing
            tap("Go to album", timeout=15)
            find("Afterglow Avenue", timeout=20)
            adb("shell", "input", "keyevent", "KEYCODE_BACK")
            adb("shell", "input", "keyevent", "KEYCODE_BACK")
        step("Now playing: Go to album", go_to_album)

        def tabs_everywhere():
            """The five tabs stay on every page (Josh, 1 Dec: "always be seen")."""
            to_tabs()
            tap("Music", last=True)
            tap("Afterglow Avenue")
            find("Paper Satellites", timeout=20)
            shown = {n["text"] for n in screen()}
            missing = [t for t in ("Home", "Music", "Podcasts", "Books", "Search") if t not in shown]
            if missing:
                raise AssertionError(f"tabs missing on the album page: {missing}")
            tap("Books", last=True)       # a tab from a page goes to that tab
            find("Menu", timeout=10)
            return "(all five on an album page)"
        step("Tabs: on every page", tabs_everywhere)

        def search_everything():
            """One search box: your music, YouTube Music, podcasts and your books."""
            to_tabs()
            tap("Search", last=True)
            type_into("Music, podcasts, books", "Hail")
            adb("shell", "input", "keyevent", "KEYCODE_ENTER")
            find("Your audiobooks", timeout=30)
            find("Project Hail Mary", timeout=5)
            adb("shell", "input", "keyevent", "KEYCODE_BACK")
            return "(found the audiobook)"
        step("Search: finds a book", search_everything)


        def car_thumbs():
            out = adb("shell", "dumpsys", "media_session")
            if "Thumbs up" not in out and "Liked" not in out:
                raise AssertionError("no thumbs buttons in the media session's custom actions")
            return "(custom actions published)"
        step("Car / system controls: thumbs buttons", car_thumbs)

        def parent_allows():
            kid_key = make_kid_request(key)
            to_tabs()
            open_downloads()
            find("Waiting for your OK", timeout=20)
            tap("Allow", last=True)
            for _ in range(15):
                st = api(kid_key, "/api/downloads?active=true")
                if not any(d["status"] == "approval" for d in st["downloads"]):
                    return "(the child's request left 'approval')"
                time.sleep(1)
            raise AssertionError("the request is still waiting")
        step("Downloads: a parent allows a child's request", parent_allows)

        def cancel_all():
            waiting = pc_queue(key)
            to_tabs()
            open_downloads()
            tap("Cancel all", timeout=20)
            find("Cancel all downloads?")
            tap("Cancel all", last=True)  # the dialog's button
            for _ in range(15):
                if pc_queue(key) == 0:
                    return f"({waiting} -> 0 on the PC)"
                time.sleep(1)
            raise AssertionError(f"the PC still has {pc_queue(key)} waiting")
        step("Downloads: Cancel all", cancel_all)

        def smart_playlist():
            to_tabs()
            tap("Music", last=True)
            tap("Playlists")
            tap("Smart")
            find("Smart playlist")
            type_into("Name", "Neon songs")
            tap("Type a word")
            adb("shell", "input", "text", "Neon")
            tap("Save")
            find("Neon songs", timeout=20)
        step("Playlists: make a smart playlist", smart_playlist)

        def podcasts_on_phone():
            to_tabs()
            tap("Podcasts", last=True)
            type_into("Search podcasts", "tape")
            adb("shell", "input", "keyevent", "KEYCODE_ENTER")
            tap("Late Night Tape Talk")
            find("Episode 12: Drum machines", timeout=20)
            tap("Follow")
            find("Following", timeout=20)
            time.sleep(1)
            scroll_to("25 min")
            tap("25 min")  # the episode's play button (tapping the card opens the episode's page)
            for _ in range(20):
                if media_state() == "PLAYING":
                    break
                time.sleep(1)
            else:
                raise AssertionError(f"the episode didn't play (media session: {media_state()})")
            time.sleep(4)
            adb("shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE")
            time.sleep(2)
            page = api(key, "/api/podcasts/PLpod0")
            ep = next(e for e in page["episodes"] if e["id"] == "pod0ep00000")
            if not page["show"]["subscribed"]:
                raise AssertionError("Follow didn't reach the PC")
            if ep["position_s"] < 2:
                raise AssertionError(f"the place in the episode wasn't saved ({ep['position_s']})")
            return f"(followed; played and paused at {ep['position_s']:.0f} s, saved on the PC)"
        step("Podcasts: search, follow, play, place saved", podcasts_on_phone)

        def resume():
            adb("shell", "am", "force-stop", APP)
            time.sleep(1)
            adb("shell", "am", "start", "-n", f"{APP}/com.dielify.app.ui.MainActivity")
            # the mini player shows what played last again (the song, or the podcast flow's episode if it ran first)
            for _ in range(30):
                shown = {x["text"] for x in screen()}
                if shown & {"Paper Satellites", "Episode 12: Drum machines"}:
                    break
                time.sleep(1)
            else:
                raise AssertionError("the mini player didn't show what played last")
            # Android ends the app in the background (not force-stop: that blocks every broadcast, headset
            # buttons included, until the app is opened by hand)
            adb("shell", "input", "keyevent", "KEYCODE_HOME")
            time.sleep(2)
            adb("shell", "am", "kill", APP)
            time.sleep(2)
            adb("logcat", "-c", check=False)
            adb("shell", "input", "keyevent", "KEYCODE_MEDIA_PLAY")  # a headset's play, app not running
            for _ in range(25):
                if media_state() == "PLAYING":
                    return "(restored; headset play with the app closed: PLAYING)"
                time.sleep(1)
            pid = adb("shell", "pidof", APP, check=False).strip()
            log = [l for l in adb("logcat", "-d", check=False).splitlines()
                   if (pid and f" {pid} " in l) and "MediaPlayerWrapper" not in l][-25:]
            raise AssertionError(f"restored, but a headset play didn't resume it (media session: {media_state()}) | "
                                 + " | ".join(l[:200] for l in log))
        step("Pick up where you left off", resume)

        def episode_moves_between_devices():
            """Core rule: things play where you choose. An episode started on the phone while the PC is the active
            device plays on the PC as an episode; one the PC sends to the phone plays there as an episode."""
            fake = FakePC(key)
            try:
                fake.play_a_song()  # the PC is now the active device
                if not fake.wait(lambda m: m.get("type") == "devices" and m.get("active") == "e2e-pc"):
                    raise AssertionError("the pretend PC didn't become the active device")
                adb("shell", "am", "start", "-n", f"{APP}/com.dielify.app.ui.MainActivity")
                find("Playing on Test PC", timeout=30)
                to_tabs()
                tap("Podcasts", last=True)
                tap("Late Night Tape Talk")  # Continue listening opens the episode's page; Your shows the show's
                find("Episode 12: Drum machines", timeout=20)
                shown = {n["text"] or n["desc"] for n in screen()}
                tap(next(b for b in ("Resume", "25 min left", "25 min", "Play") if b in shown))
                cmd = fake.wait(lambda m: m.get("type") == "command" and m["command"].get("action") == "load")
                if not cmd:
                    raise AssertionError("tapping an episode didn't send it to the active device")
                q, i = cmd["command"]["queue"], cmd["command"]["index"]
                if not (q[i].get("episode") is True and q[i].get("video_id") == "pod0ep00000"):
                    raise AssertionError(f"the PC was sent {q[i]}, not the episode")
                # the other way: the PC sends an episode to the phone
                phone = next(d for d in fake.wait(lambda m: m.get("type") == "devices")["devices"] if d["kind"] == "phone")
                fake.got.clear()
                fake.ws.send(json.dumps({"type": "command", "to": phone["device"], "command": {
                    "action": "load", "index": 0, "position_ms": 0, "playing": True,
                    "queue": [{"video_id": "pod0ep00000", "title": "Episode 12: Drum machines", "artist": "Late Night Tape Talk",
                               "episode": True}]}}))

                def phone_plays_episode(m):
                    if m.get("type") != "devices":
                        return False
                    for d in m["devices"]:
                        st = d.get("state") or {}
                        if d["kind"] == "phone" and st.get("playing") and st.get("queue"):
                            return (st["queue"][st.get("index", 0)] or {}).get("episode") is True
                    return False
                if not fake.wait(phone_plays_episode, timeout=30):
                    raise AssertionError(f"the phone didn't play the episode it was sent (media session: {media_state()})")
                adb("shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE")
                return "(phone -> PC and PC -> phone: played as an episode both ways)"
            finally:
                fake.close()
        step("Play on: an episode stays an episode on the other device", episode_moves_between_devices)

        def books_on_phone():
            """Audiobooks (1.2 step 3): the Books tab, a book page, play it; your place reaches the PC."""
            to_tabs()
            tap("Books", last=True)
            for _ in range(8):
                if any(n["text"] == "Project Hail Mary" for n in screen()):
                    break
                adb("shell", "input", "swipe", "540", "1700", "540", "900", "400")
                time.sleep(0.8)
            tap("Project Hail Mary")
            find("Mark finished", timeout=20)   # the book page (its chapter list is further down)
            shown = {n["text"] or n["desc"] for n in screen()}
            tap(next(b for b in ("Resume", "Play", "Listen again") if b in shown))
            for _ in range(20):
                if media_state() == "PLAYING":
                    break
                time.sleep(1)
            else:
                raise AssertionError(f"the book didn't play (media session: {media_state()})")
            time.sleep(5)
            adb("shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE")
            time.sleep(2)
            shelf = api(key, "/api/books")
            b = next(x for x in shelf["books"] if x["title"] == "Project Hail Mary")
            if b["position_s"] < 2:
                raise AssertionError(f"the place in the book wasn't saved ({b['position_s']})")
            stats = api(key, "/api/books/stats")
            if stats["today_s"] <= 0:
                raise AssertionError("no listening time reached the book stats")
            to_tabs()
            return f"(played and paused at {b['position_s']:.0f} s, saved on the PC; {stats['today_s']:.0f} s in today's stats)"
        step("Books: play a book, place + listening time saved", books_on_phone)
        def radio():
            """Live radio (1 Dec 2026): Music > Radio, find a station, it plays live, the heart keeps it (real directory)."""
            to_tabs()
            tap("Music", last=True)
            scroll = 0
            while not any(n["text"] == "Radio" for n in screen()) and scroll < 3:
                adb("shell", "input", "swipe", "900", "300", "200", "300"); scroll += 1   # the tab row scrolls sideways
            tap("Radio")
            type_into("Find a station by name", "triple j")
            adb("shell", "input", "keyevent", "KEYCODE_BACK")   # close the keyboard
            tap("ABC triple j (NSW)", timeout=40)
            for _ in range(30):
                out = adb("shell", "dumpsys", "media_session", check=False)
                m = re.search(r"package=" + re.escape(APP) + r".*?metadata: [^\n]*description=([^\n]*)", out, re.S)
                if media_state() == "PLAYING" and m and "triple j" in m.group(1).lower():
                    break
                time.sleep(1)
            else:
                raise AssertionError(f"the station didn't play (media session: {media_state()})")
            hearts = [n for n in screen() if n["desc"] == "Add to your stations"]
            if not hearts:
                raise AssertionError("no heart buttons on the Radio page")
            key_ = api(key, "/api/radio/favourites")
            n0 = len(key_["stations"])
            adb("shell", "input", "tap", str(hearts[0]["x"]), str(hearts[0]["y"]))
            time.sleep(2)
            n1 = len(api(key, "/api/radio/favourites")["stations"])
            adb("shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE")
            if n1 != n0 + 1:
                raise AssertionError(f"the heart didn't keep the station ({n0} -> {n1})")
            to_tabs()
            return "(played live; hearted)"
        step("Radio: find a station, it plays live, the heart keeps it", radio)

        def video():
            """Music videos (1 Dec 2026): search finds one, it plays (picture + sound through the PC), nothing saved."""
            to_tabs()
            tap("Search", last=True)
            type_into("Music, podcasts, books", "Midnight")
            adb("shell", "input", "keyevent", "KEYCODE_ENTER")
            find("Music videos", timeout=30)
            tap("Midnight Drive (Official Video)")
            time.sleep(10)
            shot = ROOT / "build" / "e2e_video.png"
            shot.write_bytes(subprocess.run([ADB, "-s", os.environ.get("ANDROID_SERIAL", "emulator-5554"), "exec-out",
                                             "screencap", "-p"], capture_output=True).stdout)
            texts = [n["text"] for n in screen()]
            bad = [t for t in texts if t.startswith("Can't play") or t.startswith("No music video") or "Couldn't" in t]
            if bad:
                raise AssertionError(f"the video didn't play: {bad}")
            if any(str(d.get("video_id", "")).startswith("devvideo") for d in api(key, "/api/downloads")["downloads"]):
                raise AssertionError("a video was downloaded")
            adb("shell", "input", "keyevent", "KEYCODE_BACK")
            return f"(played; screenshot {shot.name})"
        step("Music videos: search finds one and it plays", video)

        def voice(words: str, expect: str) -> str:
            """What Google sends for "Hey Google, play <words> on Dielify", with Dielify in the background."""
            adb("shell", "input", "keyevent", "KEYCODE_HOME")
            adb("logcat", "-c", check=False)
            adb("shell", "am", "start", "-a", "android.media.action.MEDIA_PLAY_FROM_SEARCH", "-n",
                f"{APP}/com.dielify.app.playback.VoicePlayActivity", "--es", "query", f"'{words}'")  # quoted: the device shell splits words
            for _ in range(40):
                out = adb("shell", "dumpsys", "media_session", check=False)
                m = re.search(r"package=" + re.escape(APP) + r".*?metadata: [^\n]*description=([^\n]*)", out, re.S)
                if media_state() == "PLAYING" and m and m.group(1).lower().startswith(expect.lower()):
                    adb("shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE")
                    return f"(playing {expect!r})"
                time.sleep(1)
            said = [x for x in adb("logcat", "-d", "-s", "Dielify", check=False).splitlines() if "Voice:" in x][-3:]
            raise AssertionError(f"not playing {expect!r} (media session: {media_state()}); app said: {said}")
        step("Voice: play an audiobook", lambda: voice("the audiobook Project Hail Mary", "Project Hail Mary"))
        step("Voice: play an album", lambda: voice("the album Dust and Diesel", "Dust & Diesel"))
        step("Voice: play an artist", lambda: voice("songs by Mara Okafor", ""))
        step("Voice: play a song by name", lambda: voice("Velvet Hour", "Velvet Hour"))
    finally:
        pc.kill()
        adb("shell", "am", "force-stop", APP, check=False)
    return results


if __name__ == "__main__":
    res = run()
    failed = [r for r in res if not r[1]]
    print(f"\n{len(res) - len(failed)} of {len(res)} phone flows passed")
    sys.exit(1 if failed else 0)
