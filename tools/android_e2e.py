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


def type_into(label: str, text: str) -> None:
    tap(label)
    time.sleep(0.3)
    adb("shell", "input", "text", text.replace(" ", "%s"))


def media_state() -> str:
    out = adb("shell", "dumpsys", "media_session", check=False)
    m = re.search(r"package=" + re.escape(APP) + r".*?state=PlaybackState \{state=(\w+)", out, re.S)
    return m.group(1) if m else "none"


def pc_queue(key: str) -> int:
    req = urllib.request.Request("http://127.0.0.1:4796/api/downloads?active=true",
                                 headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - the local test copy
        return json.load(r)["active_total"]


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
            find("Library", timeout=30)
        step("Sign in", sign_in)
        def library():
            tap("Library", last=True)  # the bottom tab (the app opens on Discover)
            find("Afterglow Avenue", timeout=30)
        step("Library shows the albums", library)

        def play():
            tap("Afterglow Avenue")
            tap("Paper Satellites")
            for _ in range(20):
                if media_state() == "PLAYING":
                    return "(media session: PLAYING)"
                time.sleep(1)
            raise AssertionError(f"the song didn't start (media session: {media_state()})")
        step("Open an album and play a song", play)

        def cancel_all():
            waiting = pc_queue(key)
            adb("shell", "input", "keyevent", "KEYCODE_BACK")  # the album page has no tabs
            tap("Downloads", last=True)
            tap("Cancel all", timeout=20)
            find("Cancel all downloads?")
            tap("Cancel all", last=True)  # the dialog's button
            for _ in range(15):
                if pc_queue(key) == 0:
                    return f"({waiting} -> 0 on the PC)"
                time.sleep(1)
            raise AssertionError(f"the PC still has {pc_queue(key)} waiting")
        step("Downloads: Cancel all", cancel_all)
    finally:
        pc.kill()
        adb("shell", "am", "force-stop", APP, check=False)
    return results


if __name__ == "__main__":
    res = run()
    failed = [r for r in res if not r[1]]
    print(f"\n{len(res) - len(failed)} of {len(res)} phone flows passed")
    sys.exit(1 if failed else 0)
