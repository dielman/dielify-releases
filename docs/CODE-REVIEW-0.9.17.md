# Code review and hardening, 29 Nov 2026 (for 0.9.17)

Scope: the whole server (15.5k lines of Python), the PC window (3.2k lines of JS) and the phone/TV app's
exposed parts (10.8k lines of Kotlin). Done after 0.9.16 was installed on Josh's PC (healthy: downloads
running again at Premium quality since 15:02, no errors since the restart).

## How

- Tools: ruff (bug and security rules), pip-audit (known vulnerabilities in the Python packages), a script
  that lists every endpoint and the login check it uses.
- By hand: login and keys, every endpoint without the standard login check, every SQL statement built from
  strings, every place the PC fetches an address, file paths (serving, backups, downloads), subprocesses
  (adb, Deno, FFmpeg, the self-test), background threads, settings and database handling, the PC window's
  HTML handling, and the phone's exposed parts (manifest, pairing links).

## Fixed

| # | Problem | Risk | Fix |
|---|---|---|---|
| 1 | **A library scan with the music folder missing or empty deleted every song's record**, and with it everyone's play counts, stars and library lists (files untouched). A scan runs from the PC's Rescan, from changing the music folder, from a Subsonic app's scan button and from `dielify serve`. | Lost data if drive E: is asleep / unplugged or the folder is mistyped | When the folder is missing, holds no music, or 20+ songs and over a quarter would go, nothing is removed. The PC's Rescan asks before removing them. |
| 2 | **No way to clear the download queue** (Josh: 700+ songs), and playlist sync re-queued cancelled songs every 20 minutes. | Usability | "Cancel all" on PC and phone (POST /api/downloads/cancel-all). Songs a person cancels are remembered (table download_skips): sync leaves them alone; asking for one again works. |
| 3 | **Pillow 12.3 had 40 known security fixes in 13.0.** Pillow reads every cover from YouTube. | Malicious image files | Pillow 13 (all tests pass). |
| 4 | **The lockout blocked by address before checking the key**: one device with an old key at an address (the TV seen on 11 Nov, or the PC itself) locked out every device there, the PC app included. | Lockout of the PC app | A valid key always works (keys are 256-bit random); the lockout stays for wrong keys and passwords. |
| 5 | **Five background jobs stopped for good on any unexpected error**: backups, mixes, playlist sync, new releases, outside discovery (the download queue had the same problem until 0.9.16). | Silent stops | Each round's error is logged and the job carries on. |
| 6 | **A damaged settings.json stopped Dielify starting**; reads could fail at random on Windows while another thread saved; two changes at once could lose one. | Start-up failure, lost settings | The last good copy is kept (.bak) and used if needed (the damaged file is kept aside); reads retry and are cached until the file changes; changes go one at a time. |
| 7 | **Every database connection redid the table setup under a global lock** (thousands a day, while downloads write). | Slow-down, "database is locked" | Once per database file (and again if its version changes, e.g. a restore). |
| 8 | **Backup restore accepted any login file name**, so a crafted backup could write outside Dielify's folder (e.g. `C:\...`). | Only with a crafted backup | Plain file names only. |
| 9 | **Song requests had no length limits** on title, artists and album. | Huge rows from a faulty client | Limits (title / album 500, 30 artists of 300). |

Tests: tests/test_hardening.py (8 new). 275 tests pass; the phone app compiles.

## Checked, no problem found

- **SQL:** all 39 statements built from strings use constants or column names from code; every value from a
  request is a bound parameter. Smart playlist rules are checked against fixed lists and matched in Python.
- **Endpoints:** 134 routes; all but 6 use the standard login check. The 6 are login itself, TV pairing
  start/poll (by design, rate-limited), health (version only), and the Subsonic gateway and remote-control
  connection, which check the login themselves for every method.
- **Keys:** random 256-bit, stored as SHA-256, compared in constant time; the PC app's key works only from
  127.0.0.1; cast keys expire after 12 h and die with the phone's key.
- **Addresses the PC fetches:** only YouTube's own data, Spotify's short-link hosts for pasted links, PyPI
  and GitHub; no endpoint makes the PC fetch an address a device chooses.
- **Subprocesses:** adb gets only home-network IPv4 addresses, as separate arguments (no shell); Deno,
  FFmpeg and the self-test likewise.
- **PC window:** no raw HTML anywhere (text only), strict content policy (scripts from the PC only, pictures
  only from YouTube's hosts), external links open with noopener.
- **Cover sizes** are capped (3000 px; playlist grids 1200 px).
- **Phone:** pairing links only look the code up; signing a TV in still needs a person picked and Allow
  tapped. Backups of the app are off; keys are encrypted with the Android Keystore.
- **Weak hashes** (MD5 / SHA-1) are only where a protocol requires them (Subsonic tokens, YouTube's
  SAPISIDHASH) or as cache names.

## Not done (noted)

- Android libraries weren't checked against a vulnerability database (no offline tool for Gradle here).
- Plain HTTP on home Wi-Fi, the TV's USB debugging and the open cover provider stay accepted risks (see
  SECURITY-REVIEW-0.9.11.md).

## Re-run after 0.9.18 (29 Nov 2026)

| Check | Result |
|---|---|
| PC tests | 277 pass (4 full runs, after fixing a test-isolation problem below) |
| ruff + bandit (security rules) | Clean. The 5 "weak hash" notes were cache names / protocol-required: now marked `usedforsecurity=False`. 4 unused imports removed. |
| Endpoints without the standard login | Same 6 as before, all by design (135 endpoints, 33 PC-only) |
| Python packages (pip-audit) | No known vulnerabilities |
| Phone libraries (tools/android_vulns.py, osv.dev) | 224 checked, none known |
| Phone unit + contract tests | 8 / 8 |
| Phone emulator flows (tools/android_e2e.py) | 4 / 4: sign in, library, play, Cancel all |
| Installed 0.9.18 build start-up (build/frozen_checks.sh on dist/) | 7 / 7: older leftover download dropped, newer kept, 2 failed starts go back, safe mode, damaged state, missing folder |
| Dependency update trial (real PyPI) and live switch | Pass; switching under a running download still breaks it, which is why Dielify waits |

Found and fixed: the PC test suite failed about every other run. A test pressed "refresh outside discovery", which
started a real rebuild over the internet; it kept running for minutes and wrote into later tests' databases (a fresh
install already had "josh"). The test now only checks the refresh was asked for, and tests wait for one-off
background jobs to end (tests/conftest.py). Not a product bug: the app has one database.
