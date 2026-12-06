# CLAUDE.md — working notes for Claude sessions

Read this first in every session. Keep it current: update **Current status** at the
end of each working session and record any new decision under **Decisions log**.

## What this project is

A self-hosted YouTube Music system for Josh's Windows 11 PC. It signs in to YouTube
Music (Premium), searches and discovers music, downloads audio to a configurable
local folder with full tags and cover art, plays it offline, and serves the library
over LAN and Tailscale to a custom native Android app. Multi-user: each person has
their own profile, library folder and YouTube login. Name: **Dielify** (Josh's choice, 7 Nov 2026;
the working name until then was `ymp`).

The full brief is `docs/HANDOFF.md`.

## Decisions already made — do NOT change without asking Josh

1. **Terms of service:** Josh has accepted the ToS considerations and keeps his
   YouTube subscription active. No warnings or refusals on this basis.
2. **Android app:** custom native app (Kotlin, Compose, Media3) — one app for
   discovery, search, tap-to-download, download queue and playback. Not a PWA.
3. **Server compatibility:** expose the Subsonic/OpenSubsonic API so Symfonium,
   Ultrasonic and DSub work as a fallback and test harness.
4. **Remote access:** Tailscale only. Never exposed to the public internet, no port
   forwarding.
5. **Platform:** Windows 11 PC, Android phone.
6. **Extensibility:** design for the extension list in `docs/HANDOFF.md` §10.
7. **Discovery:** YouTube Music's own home feed, mixes, similar tracks and charts.

## Working agreements

- Phase by phase. Do not start the next phase until the current phase's acceptance
  criteria pass **and Josh confirms**.
- Small, runnable steps. Run after each change and show the result.
- Explain Windows setup plainly.
- Flag security concerns directly; never quietly work around them.
- Never commit secrets, the database, or music. Never log cookies or tokens.
- **AppData is redirected for anything started from the Claude desktop app** (it's an
  MSIX package). Writes under `%LOCALAPPDATA%`/`%APPDATA%` from Claude's shell, and
  from programs Claude starts, land in
  `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local\...`, and Claude's reads
  see that copy first. Dielify started normally (Start menu, installer) uses the real
  folder, which Claude can't see. So: never "fix" Josh's data from Claude's shell, never
  judge the installed app by files Claude can read, don't start the installed app
  yourself for testing. `E:\` is not redirected. To see the real app's state, ask Josh
  (Settings > About shows data folder + log file; errors show their message on screen).
- In every instruction for Josh, list what he needs **before** the step: which
  password, which terminal (admin or not), whether `.venv` must be active (prefer
  `.venv\Scripts\python` / `.venv\Scripts\dielify` so it doesn't matter), which
  site/window. Don't let him discover a requirement by failing.

## Architecture

```
Android app (Kotlin) --Tailscale / LAN--> Server (Python, FastAPI)       [Phase 2+]
Desktop GUI (web UI in native window) --> Server (same engine)           [Phase 4]

src/dielify/
  yt_adapter.py   ytmusicapi + yt-dlp behind ONE interface. The only module that
                  imports them. When YouTube breaks something, fix it here.
  downloader.py   fetch -> tag -> move into Artist/Album/Track. (Queue/retries: Ph.3)
  tagging.py      mutagen tags + embedded cover art for m4a / opus / mp3 / flac
  credstore.py    per-profile YouTube credentials, encrypted with Windows DPAPI
  settings.py     JSON settings: library root, quality, format, cache limit
  paths.py        app data dirs + Windows-safe filename handling
  cli.py          `dielify` command (Phase 1 user interface)
  library.py      SQLite index (dielify.db); files are the truth, a scan rebuilds it
  auth.py         server users (Subsonic logins, DPAPI store "server_users"), lockout
  subsonic_api.py /rest/* Subsonic + OpenSubsonic, JSON and XML
  server.py       FastAPI app + uvicorn on explicit sockets (never 0.0.0.0)
  custom_api.py   /api/*: discovery, YouTube catalogue, downloads, library, settings,
                  device-token login. Pydantic models = the Android contract;
                  regenerate docs/openapi.json with `dielify server openapi --out ...`
  downloads.py    persistent queue, 1 worker, 3 attempts (30s/120s back-off),
                  cancel, holds jobs while the YouTube sign-in is dead
  desktop.py      the desktop app: pywebview window (WebView2) + pystray tray + server
                  on a background thread; in-window YouTube sign-in (Bridge.sign_in)
  desktop_api.py  /api/desktop/*: PC-only settings, profiles, phone logins
                  (desktop key only; phones get 403)
  remote.py       /api/remote WebSocket: devices of one profile see + control each other
  podcasts.py     podcast shows / episodes / subscriptions (YouTube Music + RSS; two-way sync, kids local-only);
                  episodes download into their own folder, <podcasts folder>/<show>/ (never the music folder)
  podcast_api.py  /api/podcasts: search, your shows, show page, follow, episode download + stream
  books.py        audiobooks (1.2): own folder (<audiobooks folder>/Author/Series/Book or any layout), scan (tags, OPF,
                  desc.txt / reader.txt, folder names, chapters), shelves (who it's for), places, import
  bookmatch.py    matching: Audible (AU, US) + Audnexus, iTunes, Open Library; scores (length 0.7); clear winner
                  taken, else "needs a match" with a pick list; apply chosen fields; undo
  book_api.py     /api/books: shelf, series, book page, import (PUT raw file), match, shelf (who for), progress
  booklog.py      bookmarks, listening sessions + stats (apart from music), collections; bookauthors.py: Audnexus bios
  subsonic_books.py  audiobooks as Subsonic music folder 2 (ba-/bk-/bf- ids), place via Subsonic bookmarks
  home_api.py     /api/home/continue (Continue listening: albums, episodes, books) + /api/home/search (everything at once)
  booktools.py    audiobook tools: file order / files off (books.chosen, applied after every scan), chapter editor,
                  edit many, write details into the files (mutagen; chapters into a single .m4b via FFmpeg), merge to .m4b
  watch.py        live folder watching (watchdog): music + audiobooks folders; scan after QUIET_S (5 s) of no changes;
                  MUSIC_LOCK / BOOKS_LOCK held by scans and by Dielify's own moves (download, re-tag, delete, import)
  folders.py      no household subfolders: flatten() moves 1.0.6's <folder>/<household>/ up at start (safe to stop)
  winint.py       single instance (named mutex + show event), HKCU Run key, MessageBox
  depsboot.py     at import: loads newer yt-dlp / yt-dlp-ejs / ytmusicapi from <data>/deps/pkgs (meta_path
                  finder ahead of PyInstaller's), Deno first on PATH; 2 failed starts -> previous set
  deps.py         updates those from PyPI (sha256), self-test in a separate process (`dielify-cli selftest`),
                  hot swap; YouTube-broken detection, notices, queue watchdog. Settings > Maintenance
  ui/             desktop screens: index.html, app.js, app.css (no build step)
  # planned (Phase 5): Tailscale binding, token management CLI, rate limits
```

### Key technical facts (verified 7 Nov 2026)

- **YouTube sign-in:** ytmusicapi *browser-header* auth (paste request headers from
  DevTools). Google removed ytmusicapi's shared OAuth client in Nov 2024; OAuth now
  needs a personal Google Cloud client and gives no cookies for stream access, so we
  do not use it. **Headers must come from an Incognito window that is then closed**
  (verified 7 Nov 2026: headers from Josh's normal Chrome went stale within hours,
  because Chrome rotates __Secure-*PSIDTS cookies and Google invalidates old copies).
  The queue re-checks the sign-in (≤ every 10 min) and holds jobs while it's dead,
  because yt-dlp otherwise silently falls back to non-Premium formats (~128k).
- **yt-dlp needs a JavaScript runtime for YouTube** (since 2025.11.12). Deno is the
  default and recommended: `winget install --id=DenoLand.Deno`. `dielify doctor` checks.
- **Premium quality:** with Premium cookies, YouTube offers ~256 kbps Opus (itag 774,
  verified live 7 Nov 2026) and 256 kbps AAC (itag 141). `auto` picked 774. Without
  Premium the best is ~160 kbps Opus (itag 251).
- **Sign-in headers must come from music.youtube.com.** Headers copied from
  www.youtube.com got a signed-out response; `parse_browser_headers` rejects them
  up front. It also normalises every DevTools copy format first, because
  ytmusicapi's own parser fails on Windows line endings and Chrome's views.
- **`get_account_info()` is broken** in ytmusicapi 1.12.3 (account-menu layout
  changed). `account_name()` falls back to searching the raw menu response. We pass the signed-in cookies to
  yt-dlp via a temporary Netscape cookie file that is deleted after each download.
- **No re-encoding:** audio is remuxed only (webm/opus -> .opus, AAC -> .m4a).
- **Custom tag `DIELIFY_VIDEOID`** (m4a: `----:com.dielify:videoId`) in every file so the
  Phase 2 library index can map files back to YouTube.

### Data locations (Windows)

- Settings: `%LOCALAPPDATA%\Dielify\settings.json`
- Credentials: `%LOCALAPPDATA%\Dielify\credentials\<profile>.dpapi` (DPAPI, current
  Windows user only)
- Music: `<library_root>\<Artist>\<Album>\<NN Title>.<ext>` (no household subfolder since 1.0.7; who has what is the database)
- Database: `%LOCALAPPDATA%\Dielify\dielify.db` (tracks keyed by store + path relative
  to the music folder, so moving `library_root` keeps play counts and stars)
- Podcasts: `<podcasts_root>\<Show>\...`; audiobooks: `<books_root>\...` as you keep them (Author/Book, Libation's
  Title [ASIN]/...). folders.py moves 1.0.6's `<folder>\<household>\` files up at start.
- Server logins: `%LOCALAPPDATA%\Dielify\server_users\<name>.dpapi`

## Phases

| # | Phase | Acceptance | Status |
|---|---|---|---|
| 1 | Server core (CLI) | CLI run produces a tagged audio file that plays in VLC with no internet | **Done** 2026-11-07 (Josh confirmed VLC offline playback) |
| 2 | Library + Subsonic API | Symfonium/Ultrasonic on the home network browses and plays | **Done** 2026-11-07 (Josh played a track in Symfonium over home Wi-Fi) |
| 3 | Discovery + request endpoints | Test client discovers, requests, watches progress, plays | **Done** 2026-11-07 (Josh's acceptance run: PASS) |
| 4 | Desktop GUI + Windows integration | Non-technical user installs, signs in, plays offline, no terminal | **Done** 2026-11-07 — 0.4.3 installed + working on Josh's PC; clean-PC test waived by Josh |
| 5 | Secure remote access | Phone plays over mobile data, no router ports open | **Done** 2026-11-07 (Josh played in Symfonium over mobile data via Tailscale) |
| 6 | Android app | Find, request and listen on the road | **Done** 2026-11-08 — closed by Josh before the car test ("assume it works"); Android Auto untested |
| 7 | Polish (scope set by Josh 8 Nov) | Backups to E:, signed phone release with in-app updates, download-next, playlists, music-video fix | **Done** 2026-11-08 — 0.6.0 published; phone self-update to be confirmed with the first Phase 8 release (Josh) |
| 8 | Listening features (Josh, 8 Nov) | 1 instant play + download, 2 play history + stats, 4 two-way playlist sync, 3 Dielify-made genre/vibe playlists, 5 outside discovery, 6 remote control between devices | In progress (branch `phase-8`) |
| 9 | Road to 1.0 (Josh, 9 Nov) | Releases 0.9.1-0.9.19 in `docs/ROADMAP.md`: household + kids accounts first, then discovery, library, sound, phone, together, TV, hardening, parity | **Done** 2026-11-30: **1.0.0 published** |
| 10 | 1.1 Podcasts (Josh, 29-30 Nov) | Steps 1-6 in `docs/ROADMAP.md`, released step by step (1.0.1, 1.0.2, ...) | All 6 built; published 1.0.1 (step 1) + **1.0.2** (steps 2-6). 1.1.0 once Josh has tried them |
| 11 | 1.2 Audiobooks (Josh, 30 Nov) | Steps 1-4 in `docs/ROADMAP.md` (own files + import, place / chapters / bookmarks / finished + stats, kids = music rules) | Steps 1-4 published (1.0.3-1.0.5); 1.0.7 = no household subfolders. 1.2.0 once Josh has tried them |

## Current status

**Phase 1 — done** (7 Nov 2026), on Josh's PC:
- Verified live: sign-in (profile `josh`, DPAPI), search, and download of
  `BaxnrepwXck` (Queen — Under Pressure) to `E:\Music\ymp\josh\Queen\Hot Space\`
  as 252 kbps Opus with title/artist/album/year/track/video-id tags and cover art.
- `pytest`: 35 pass on Windows, including a real DPAPI round-trip.
- Acceptance passed: Josh played the file in VLC with the network off, tags and
  cover art shown.

**Phase 2 — done** (7 Nov 2026):
- Built: library index + `dielify library scan`, auto-index after download, Subsonic
  API (browse, folders, search3 incl. empty-query full sync, album lists, stream
  with Range, cover art with resize, star, scrobble), server users, lockout,
  `dielify serve` (also logs to `%LOCALAPPDATA%\Dielify\logs\server.log`: each Subsonic
  call with its parameters, never p/t/s/apiKey). 52 tests pass.
- Verified live: a scripted client on the LAN address (192.168.1.249:4747) pinged,
  browsed, searched, streamed the full file, seeked (HTTP 206) and got cover art;
  wrong password rejected; server listened on 127.0.0.1 + 192.168.1.249 only; log
  showed no tokens.
- Security finding: Josh's Ethernet is categorised **Public**, and Windows'
  firewall prompt created "python.exe" allow rules for Public, any port. README
  Phase 2 step 1 has Josh switch to Private, remove those, and add a port-4747,
  Private-only rule (admin; Claude must not change firewall settings).
- Firewall fixed by Josh and verified: Ethernet is Private, python.exe Public rules
  removed, only "dielify server (private networks)" (TCP 4747, Private) remains.
- Acceptance passed: Symfonium (Subsonic API 1.13.0) synced via search3, streamed,
  fetched cover art and scrobbled; no failed or unimplemented calls in the log.
  It also called getAlbumInfo2, getArtistInfo2, getGenres, getBookmarks,
  getPlaylists (all answered empty for now).

**Phase 3 — done** (7 Nov 2026):
- Built: adapter discovery (home, similar = radio, charts = chart playlists + artists,
  typed search, album, playlist) normalised to `YTItem`; download queue; device-token
  auth (sha256-hashed, per device, revocable, die with the user); /api endpoints;
  `tools/acceptance_phase3.py`. 67 tests pass.
- Live run (127.0.0.1:4748, temp user, real YouTube): discovered "Somebody To Love"
  via Under Pressure's radio, requested, progress, done, streamed + Range. PASS.
- Found during it: Josh's saved sign-in had gone stale (normal-window cookies), so
  that download silently came out at 126 kbps Opus (itag 251) instead of Premium.
  Fixed: queue holds jobs until the sign-in works; README now says Incognito.
- Also fixed: Ctrl+C hung `dielify serve` while a paused phone held a stream open;
  graceful shutdown now caps at 3 s (`timeout_graceful_shutdown`).
- Acceptance passed (Josh, after Incognito sign-in): personalised home feed
  ("Listen again", "Mixed for you"), discovered "Loser" (Tame Impala), queued →
  downloading → processing → done, 264 kbps Opus (Premium), streamed + seek.
- Still at standard quality: track 2 "Somebody To Love" (poobWJNbucs, 126 kbps).
  Fix: `dielify download poobWJNbucs --overwrite`.

**Phase 4 — in progress** (started 7 Nov 2026, branch `phase-4`):
- Built and tested by Josh ("All worked"): `dielify-desktop` window + tray + built-in
  server; library/player/discover/downloads/settings screens; in-window YouTube
  sign-in with a "Use this account" bar; offline mode; start with Windows; profiles;
  phone logins. 75 tests pass.
- Josh decided: updates from GitHub Releases, no paid code-signing certificate for
  now, Inno Setup installed (6.7.3, per-user).
- Built: `packaging\build.py` (PyInstaller one-folder: Dielify.exe + dielify-cli.exe,
  then Inno Setup -> dist\Dielify-setup-<ver>.exe, ~172 MB with FFmpeg + Deno in
  {app}\bin). Silent install/uninstall tested OK, data kept. Version is 0.4.0.
  Found + fixed in source (not yet rebuilt): Dielify.exe vs dielify.exe clash.
- Updater wired up and tested (`updater.py`, Settings → About → Updates); releases
  via `tools\release.py` to github.com/dielman/dielify-releases (gh signed in as
  dielman; signing key now in E:\Legit\Code\dielify-release-keys, see Phase 7).
  Published 0.4.0; 0.4.2 is the first one installed copies should update to.
- Josh installed the app on his PC (route B, not Windows Sandbox). Found and fixed:
  1. 500s on every screen after in-app sign-in: cause never captured (windowed app
     discarded uvicorn errors). Now logged: uvicorn loggers -> server.log, request
     crashes logged, stderr -> logs\desktop.log.
  2. Sign-in went stale: sign-in window shared the main window's cookie store, whose
     music.youtube.com image loads rotated the cookies. Now sign-in runs in its own
     process with a private (in-memory) profile; main window clears cookies on load.
  3. Queue hammered YouTube (~1 sign-in check/s with 71 waiting): now one check per
     SIGNIN_WAIT_S (300 s) per profile; new requests join the pause.
  4. Downloads screen looked dead (newest-first list): now Now / Waiting in line (in
     download order, positions + ETA from recent pace) / Finished.
- Known: some music *videos* fail with "Track ... not found" (get_track uses the
  watch playlist); fix next. Remaining for Phase 4: Josh's clean no-terminal install
  test (Windows Sandbox suggested) and the first in-app update (0.4.1 -> 0.4.2).
- Size note: each update re-downloads ~172 MB (FFmpeg full build is 217 MB per exe);
  a slimmer FFmpeg build would need Josh's OK to download.

**Phase 6 — in progress** (started 8 Nov 2026, branch `phase-6`):
- Toolchain: Android Studio (JBR = Java 25) at C:\Program Files\Android\Android Studio,
  SDK at `E:\Android\Sdk` (kept off AppData on purpose), Gradle 9.9.0 wrapper, AGP 9.5.1,
  Kotlin 2.4.21, Compose BOM 2026.09.00, Media3 1.11.1, OkHttp 5, Coil 3. compile/target
  SDK 37, minSdk 29. Build from Claude's shell:
  `JAVA_HOME="/c/Program Files/Android/Android Studio/jbr" ./gradlew assembleDebug` in
  `android/`, install with `E:\Android\Sdk\platform-toolsdb.exe install -r ...`.
  Josh's Pixel 9 Pro (Android 17) is authorised for USB debugging.
- Step 1 done (Josh: "It plays"): sign in with a phone login (device token encrypted by
  the Android Keystore, backups off), auto-pick home vs Tailscale address via
  /api/health, library albums/artists/recent/search, streaming via `dielify://server/...`
  URIs resolved at fetch time, background playback + lock-screen controls (Media3).
- **Android 17 fact:** apps targeting SDK 37 need the runtime permission
  `ACCESS_LOCAL_NETWORK` (shown as "Nearby devices") to reach LAN addresses; without it
  connections fail silently. Symfonium (older target) isn't affected.
- Step 2 done (Josh: "It worked"): bottom tabs; Discover (home feed + charts), YouTube
  search, tap-to-download, album/playlist "download missing", similar songs, live queue.
- Step 3 built (0aab1f3): "Save on phone" (WorkManager; files in app-private
  filesDir/saved + index.json); player and covers use the phone copy first; Library
  "On phone" tab, shown automatically when the PC can't be reached. Saving verified on
  the Pixel; offline playback not yet tested by Josh.
- Step 3 done (Josh: "It plays offline").
- Step 4 built: PlaybackService is a MediaLibraryService (browse tree Recently added /
  Albums / On this phone; a song tapped in the car plays on through its album);
  ArtProvider serves covers as content://com.dielify.app.art/{track|album}/<id> (saved
  cover, else fetched once into cacheDir/art). Sideloaded apps only show in Android Auto
  with AA developer settings > "Unknown sources" ticked. Not yet tested in a car.
- Closed 8 Nov 2026 by Josh ("lets assume it works and progress, any issues arising later
  we can fix"). He turned on Android Auto "Unknown sources". Not verified: Android Auto
  in a car, and the full "request a new song and hear it on the road" run.

**Phase 7 — in progress** (started 8 Nov 2026, branch `phase-7`; scope in Decisions log):
- Built (0.6.0, all tests pass: 105): download next (`downloads.priority` = ms when marked
  next, 0 = normal; phone song taps default to next; Move up on PC + phone);
  music videos missing from YouTube Music's catalogue fall back to the video's own
  details (`get_song`, title split "Artist - Title"); Library > Playlists (your YouTube
  Music playlists, `/api/yt/my-playlists`); backups (`backup.py`: daily zip of db +
  settings + DPAPI login files, keep 14, Settings > Backups, `dielify-cli backup
  now|restore`, restore takes a non-pruning safety copy first).
- Phone release: `tools/release.py android-keygen|android-export-key|android-import-key|
  android-build`; keystore + DPAPI'd password in `E:\Legit\Code\dielify-release-keys` (beside the
  repo, not in it). Both release keys were first made under %LOCALAPPDATA% from Claude's
  shell, i.e. only in the redirected copy, invisible to Josh's terminals; moved 8 Nov
  (`release.py check-keys` unlocks both from Josh's own terminal too). Release build 4 MB (R8), test builds are
  `com.dielify.app.debug`. App checks the GitHub manifest's "android" entry daily,
  verifies SHA-256, hands the APK to Android's installer. `publish` uploads the APK too.
- 8 Nov: Josh installed PC 0.6.0 and the signed phone app (old test build uninstalled),
  "everything's working so far". Published v0.6.0 to dielman/dielify-releases (Josh's OK;
  installer + APK + signed manifest with "android" entry, verified online). Not yet: an
  end-to-end phone in-app update (needs a later release, e.g. 0.6.1).

**Phase 8 — in progress** (started 8 Nov 2026, branch `phase-8`):
- Item 1 built and published as **v0.7.0**: instant play. `GET /api/yt/stream/{video_id}`
  (media auth): yt-dlp `stream_info` (Premium cookies, same format rule as downloads),
  waits for the format's `available_at` (YouTube 403s before it; yt-dlp also sleeps),
  relays with Range, caches the address 30 min, re-resolves once on 403/410; the first
  request queues the download next in line; library songs are served from the file.
  Phone: song taps play the list from that song (`yt-<videoId>` media ids); PC app the
  same. First play ~7 s (lookup + wait), seeks ~0.1 s. **Confirmed by Josh** ("instant
  play worked"): phone self-updated 0.6.0 -> 0.7.0 in-app (Play Protect scan prompt is
  expected for sideloaded apps), PC updated via its updater (first check hit a dead
  pooled connection, ConnectionResetError 10054; fixed in 3623778 with retrying
  sessions). Real queue checked read-only via a run_in_terminal tab (sees real AppData):
  "Champion" requested by `pixel`, marked next, downloaded first try; ~265-294 songs/hour.
  Only failure in the queue: an old Riptide VEVO video (#48, from before the 0.6.0 fix).
- Item 2 built and published as **v0.8.0**: play history (`plays` table in library.py
  SCHEMA, `history.py`; counts after half the song or 240 s, skips kept, grouped by
  video id; client_id makes resends safe), `POST /api/plays` (batch), `GET /api/stats`,
  `GET /api/discover/for-you` (on repeat / forgotten favourites / more like your top
  songs via YT radio of the top seeds). Subsonic scrobbles and /played feed it. Phone:
  PlayReporter (pending_plays.json, flushed on start and after each play), Stats screen
  (top-bar Insights icon), For-you shelves on Discover. PC: Stats tab, heard-time
  reporting, For-you shelves. History starts at 0.8.0 (old plays are counts only).
  Not yet confirmed by Josh on device.
- 0.7.0 -> 0.8.0 automatic PC update did NOT install (Josh installed dist\ by hand).
  Cause (reproduced with a test installer): the app starts the silent installer, then
  quits 1.5 s later; Inno's AppMutex check found Dielify still open and, with
  /SUPPRESSMSGBOXES, defaulted to Cancel -> exit 1 in 0.5 s. Fix (in the installer, so
  it applies when updating FROM any version): [Code] InitializeSetup waits up to 60 s
  for the mutex when silent; updater passes /LOG=updates\install.log. First proof will
  be the next PC update (0.8.0 -> next).
- Item 4 built (0.8.1): two-way playlist sync. `playlists.py` (+ tables playlists /
  playlist_items / playlist_ops in library.py), `playlist_api.py` (/api/playlists...),
  adapter write calls (create/add/remove/rename/delete, playlist_entries with
  setVideoId). YouTube is master for synced lists: Dielify edits go out at once or wait in
  playlist_ops; sync every 20 min + "Sync now" pushes waiting edits then takes YouTube's
  list (+ waiting adds); new songs download; removing on a synced list / deleting on
  YouTube needs on_youtube=true (apps ask first). Liked Music (LM) is one-way. No reorder
  yet. Subsonic getPlaylists/getPlaylist (library songs only). Phone: Library >
  Playlists (yours + "on YouTube, not synced" with Sync), playlist page, Add to playlist
  (song menus + Now playing). PC: same + "+ Playlist" buttons + player-bar ＋. Tested
  with a fake YouTube (tests/test_playlists.py). Published as **v0.8.1**. **Confirmed by
  Josh** ("both work"): the PC updated 0.8.0 -> 0.8.1 by itself and restarted (the
  installer mutex-wait fix works), and playlist sync works with his real YouTube account.
- Item 3 built (0.8.2): Dielify mixes. `tags.py`: artist genres from MusicBrainz (search
  `artist:"x" OR alias:"x"`, exact name/alias match required: plain top hit gave a
  "Kanye West Tribute Band"; Kanye is "Ye" with alias; 1 req/1.1 s, backs off on 503,
  artist_tags cached 90 days; only artist names leave the PC). `mixes.py`: weekly
  read-only playlists (kind=mix, stable ids per mix_key): up to 6 genres (>=15 songs,
  <60% overlap), 3 decades, vibes Chill / High energy / Feel good guessed from genre
  words; play-weighted weekly sample of 50 + up to 10 new finds (YouTube similar) in
  genre mixes. MixMaker: every 30 min tags up to 300 artists, builds once >=80% looked
  up, rebuilds weekly. GET /api/mixes, POST /api/mixes/refresh. Apps: "Made for you"
  on Discover, "Dielify mixes" in Library > Playlists. Also fixed: settings.json save
  retries when Windows briefly locks it (intermittent Access denied). Published
  **v0.8.2**. On Josh's PC it stopped at 300 artists: tag_some had limit=300 and the loop
  waits 30 min, and his library has 1,084 album artists (so ~2 h to the 80% needed).
  0.8.3 (published): looks up the whole library in one pass (~20-25 min at 1/s), then
  builds mixes. **Confirmed by Josh** ("Mixes look good").
- Item 5 built (0.8.4): outside discovery. `discovery.py`: ABC public plays API
  (music.abcradio.net.au/api/v1/plays/search.json, station triplej / doublej / unearthed,
  from/to + offset paging, ~2,300-3,000 plays a week each; there is no charts endpoint)
  counted into "most played this week"; ListenBrainz sitewide recordings (week, max 2
  per artist: BTS filled the top); ListenBrainz labs similar-artists (algorithm string in
  LB_ALGORITHM) for the top 3 played artists with MusicBrainz ids -> artists not in the
  library -> 2 YouTube songs each. Matches cached 30 days in ext_matches (artist must
  match); lists in discovery_lists, rebuilt daily (first run 3 min after start). Live
  trial: triple j top 8 all matched correctly. GET /api/discover/outside (+ /refresh).
  Apps: "From around the web" section in Discover.
  Published **v0.8.4** (8 Nov). Removed from Discover in 0.8.9 at Josh's request.
- Bug/feature from Josh's bike ride (lost reception, nothing on the phone): 0.8.5 keeps
  streamed songs in a phone cache (`SongCache`: Media3 SimpleCache in cacheDir/songs,
  500 MB LRU, keyed by the dielify://server/... URI so cached songs play with no
  connection; the PC address is only resolved on a cache miss) and `Prefetcher` fetches
  the next 5 songs in play order (shuffle-aware, saved songs skipped, retry every 20 s).
  The player also buffers 15 min ahead, so the current song is fully read at once.
  Prefetching a YouTube song also asks the PC to download it (same as playing it).
  Shown in phone Settings ("Kept from streaming"). Published **v0.8.5** (8 Nov). **Confirmed by Josh** ("all working"): PC log showed the playing song + next 5 fetched within 75 s, then quiet; played in flight mode.
- Idea for later: pre-resolve the next song in a list so skipping feels instant (the
  0.8.5 prefetch now covers this for the phone).

- Item 6 built (0.8.6): remote control. `remote.py` hub (in memory, per profile; hello /
  state / command / transfer; songs = track_id or video_id; queue capped at 1,000; server
  extrapolates positions). PC: player-bar 📱 Devices panel (control, volume, seek, "Play
  it here", "Move my music to X"); PC is named after the computer (platform.node()).
  Phone: `RemoteClient` (OkHttp WebSocket, connected while PlaybackService runs = app
  open, playing, or recently paused), Devices screen from the top bar. Tested: 4 server
  tests; PC panel live in the browser against a fake phone (pause, next, play here, move
  there). Published **v0.8.6** (8 Nov). Not yet: phone on a device. Step 2 (phone lock screen controls the PC) not built.

- 0.8.6 was a separate control panel; Josh: "shithouse", he'd asked for Spotify Connect
  from the start. Rebuilt in 0.8.7 as Spotify Connect: the server keeps one **active
  device** per profile (whoever starts playing; the one before is paused; "select" moves
  the music; gone when it disconnects; apps ignore it after 10 min paused, `idle_s`).
  Every player bar shows and controls the active device, songs tapped anywhere play
  there, green "Playing on X" strip, speaker button opens a short "Play on" list.
  Phone: `RemoteDevicePlayer` (Media3 SimpleBasePlayer for the other device) is swapped
  into the media session while another device is active, so the app screens,
  notification, lock screen and headset buttons control the PC (= step 2). Tested: 5
  server tests; PC bar + picker live against a fake phone. Published **v0.8.7** (8 Nov). Not yet on Josh's devices.

- 0.8.7 bug (Josh: "music plays for approx 1 second and pauses, no matter how its
  played"): race in the hub. The device told to pause often had a "playing" report
  already in flight; the hub took it as a new start, made it active again and paused the
  device that had just taken over (then the late pause stopped the other: silence).
  Reproduced in test_stale_playing_report_after_a_pause_is_ignored. Fix (0.8.8): hub
  remembers each pause it sends (`told_pause_at`) and ignores "playing" reports from that
  device until it reports paused or PAUSE_GRACE_S (3 s) pass. dielify.remote now logs
  at INFO (moves, commands, connects) to server.log. Published **v0.8.8** (8 Nov).
- Still pausing on 0.8.8 (Josh: "if im on the phone and i play a song on the pc, its
  less than a second before the pause"). The new remote log showed the PHONE sending
  "Pixel 9 Pro -> Gamerig: pause" 0.05-0.5 s after each start/play. Not app code (only
  the play button pauses): Media3 pauses only for controller requests, so something
  outside the app (likely earbuds/watch auto-pause, via the platform session) paused the
  session's RemoteDevicePlayer. 0.8.9: Callback.onPlayerCommandRequest accepts
  play/pause/stop for the remote player only from this app, System UI and Android Auto,
  and every request is logged on the PC ("Remote: Pixel 9 Pro says: ... from <package>").
  Josh: "headphones on my phone shouldnt cause the pc audio to break". Also
  Callback.onMediaButtonEvent: while the session shows another device, every hardware /
  Bluetooth media button (incl. earbud auto-pause) is ignored; only the media
  notification's own buttons pass. Headphones still control music playing on the phone.
  Not yet confirmed on device.
- 0.8.9 also (Josh, 8 Nov): "From around the web" removed from Discover in both apps
  ("i wanted playlists not a fucktonne of single songs"); the daily Discovery thread is
  no longer started (discovery.py and /api/discover/outside kept). Downloads: "Clear
  finished" (POST /api/downloads/clear-finished) removes done + cancelled rows (songs
  stay in the library; failed rows stay). Published **v0.8.9** (8 Nov).
- "Nothing loading" on Discover (8 Nov, PC on 0.8.9): opening a YouTube mix (id "RD...")
  asked ytmusicapi for 5,000 songs; mixes never end, so ~50 paced pages = 97 s, and every
  other YouTube call (one at a time per profile) waited behind it (home 34 s, For you
  41 s). Fix 0.8.10: `playlist()` caps RD ids at MIX_LIMIT = 100. Lesson: I first assumed
  the PC was still on 0.8.8 from the install log; Josh had installed 0.8.9 by hand. Ask
  which version is running instead of inferring it. Published **v0.8.10** (8 Nov).
- GitHub's australiaeast edge returned 504 for .../releases/download/*/manifest.json (all
  versions; APK, .sig and the API asset route were fine) on 8 Nov evening, so the phone's
  update check failed. The APK can be installed from the release page in the phone's
  browser meanwhile. Idea offered: fall back to the API asset route.
- Seen in Josh's real server.log since 7 Nov (not new, everything still works): "Can't
  read the YouTube sign-in of josh: DPAPI decrypt failed (Windows error 13)" from
  desktop_api, several times an hour. Not investigated yet.

**Phase 9 — in progress** (started 9 Nov 2026, branch `phase-8` for now; plan in docs/ROADMAP.md):
- **Published v0.9.1** (9 Nov; not yet confirmed by Josh): household foundations, no visible change, 146 tests:
  tables `people` (profile COLLATE NOCASE, role parent|child, store), `library_items` (per-person
  song list: added_at/by, play_count, last_played, starred_at, pinned) and `stars` (album/artist).
  tracks.profile = the store's owner (folder); old per-person columns on tracks/albums/artists
  are no longer read. Migration = PRAGMA user_version 1 (`_to_households`), copies the db to
  `dielify-before-0.9.1.db` first (VACUUM INTO). `library_for(profile)` gives a person's
  Library over their store; every caller uses it. remove_track only deletes the file when no
  other library has the song, never for a child. Queue: a song already in the store joins the
  library with no download; people take turns (`_next_job`, ROW_NUMBER per profile + `_served`).
  Trial on a copy of Josh's real db (build/migrate_trial.py, real db read-only): 2,494 songs,
  1,968 albums, 1,253 artists, plays all matched; move 0.04 s. Josh's real db has one profile,
  "Josh". Also fixed: artist page showed "null" after the thumbs (since 0.8.11). Phone app unchanged.

- 0.9.2 built (second person), 149 tests, phone builds, **not published**. Josh: his daughter
  uses her phone at home only (no PC person-switch, no Tailscale for her). PC Settings >
  People: "Add a kids account" (POST /api/desktop/people: role child, store = the PC's
  active profile's store, phone login of the same name; password screen now lists the home
  Wi-Fi and Tailscale addresses), New password, Remove (DELETE /api/desktop/people/{name}:
  logins + library/history/playlists via `library.forget_person`; files stay). Kids
  account: YouTube calls use the store owner's sign-in (`signin_of`, in _YouTube.call and
  the queue's adapter); /discover/home, /discover/charts, /yt/my-playlists return empty;
  playlist import/sync 403, create/delete never touch YouTube; PUT /settings 403.
  GET /api/me (role, household). Household: GET /api/library/household (store songs not in
  your library; stream + cover allowed for preview), POST /api/library/add. PC Library tab
  "Household" and phone Library tab "Household" appear when more than one person shares the
  store. tests/test_kids_accounts.py. Also fixed the test_lyrics race (lyrics saved just
  after "done"). Filters + Kids discovery are 0.9.3: don't hand the phone over before that.

- **Published v0.9.3** (9 Nov; includes 0.9.2; not yet confirmed by Josh). Kids controls + Kids discovery, 157 tests. Was
  published** (0.9.2 wasn't either: Josh chose to go straight on). `kids.py`: Controls
  (table kid_controls, JSON; defaults explicit block, clean versions, word check, auto
  downloads, 50/day, search on, discovery play on, quiet hours off, stats private, picks),
  KidFilter (blocked songs/artists, words in titles + stored lyrics, explicit via yt_flags;
  unmarked songs looked up with a YouTube song search, capped per request; never-checked =
  withheld), Checker thread (checks store songs with no mark while a child blocks explicit).
  YTItem.explicit from ytmusicapi isExplicit (search: songs + albums only; album/playlist
  tracks yes; watch-playlist radio no). `custom_api._items` filters for children (lookups
  per endpoint); /discover/home for a child = `kids_home.shelves` (Picked for you, Your
  favourites, Because you like X, On the PC); quiet hours 403 on library stream + yt
  stream, /api/me.notice. Queue: child requests filtered, daily limit, status "approval"
  (PC Downloads: Allow / No via /api/desktop/approvals), worker re-checks unmarked songs
  and, after downloading, the lyrics (bad words -> out of her library, job failed).
  PC: Settings > People > Controls page (saves on each change), her stats if allowed.
  Phone: approval section in Downloads, quiet-hours banner (Library + Discover), endless
  button hidden when discovery play is off. Not done: remote control parent<->kid,
  approvals on the parent's phone, quiet hours for Subsonic apps.

- **Published v0.9.4** (9 Nov; not yet confirmed by Josh; GitHub's direct download link for manifest.json gave 504 right after publishing, the API asset route gave 200 and the apps fall back to it). Josh: "do some coding" after listing issues; Discovery moved to 0.9.5. 160
  tests, phone builds, PC checked in the browser, **not published**. Fixes the six issues in
  docs/ISSUES-0.9.3.md (see there). Also: a download only starts if it's still queued
  (cancel race), `_YouTube.background` (waits for 3 s without people's calls) for the kids
  Checker; kids.check_soon queues songs a child met for checking first.

- After 0.9.4 (9 Nov, committed, not released): phone Settings scrolls (since 0.9.0 the Keep-on-phone
  playlist list pushed Update off-screen, so the phone can't self-update until this ships); YouTube
  empty answers (JSONDecodeError on the home feed, seen 17:43 in Josh's log) retried once, and
  Discover falls back to the last home feed that loaded. Josh: ship these with 0.9.5 Discovery
  (not a separate fix release). Meanwhile the phone installs 0.9.4 from the release page.
  Also for 0.9.5 (Josh: playlists don't belong in Settings): "Keep on this phone" is a switch on
  each playlist's page (replaces the one-off "Save on phone" there); Settings lists only the kept
  playlists, with switches to stop keeping them.

- **Published v0.9.5** Discovery (9 Nov; Josh: "let me know when 9.5 is live"; 167 tests, PC checked in the browser
  against a dev copy; not yet tried on Josh's devices; tag v0.9.5 on phase-8 code). Includes the three fixes above.
  - Leave out of my taste: `taste.py`, table `taste_out` (song key like ratings, or playlist id = all its
    songs). Applied in history.seeds / on_repeat / forgotten / top_artists, mixes (play count 0), nowmix,
    new releases. Stats still count them. GET/PUT /api/taste. PC: song queue menu + playlist page button +
    Settings panel; phone: song ⋮ menus, playlist menu, Settings.
  - Time-of-day mix: `nowmix.py` (plays ±2 h of now, 0.5^hours, weekday/weekend x1.5, 180 days, stable per
    part of day; >= 15 songs). In GET /api/discover/for-you as `now_mix`; top of Discover in both apps.
  - New releases: `releases.py` + `artists.py`. Watched = follows + top 20 played artists (history.top_artists).
    Channel by exact-name artist search (table yt_artists), page read at most once / 20 h by ReleaseWatcher
    (youtube.background, first run 5 min after start, then every 3 h). artist_releases.first_seen: first look
    = this year's releases count as new; later looks = new. New for you = last 60 days, minus albums already
    in your library. Auto-download (prefs new_releases_auto, off by default, never kids) queues only releases
    found after the first look. Kids: explicit-blocked children see only albums marked not explicit.
    GET /api/discover/new, PUT /api/discover/new/settings, POST /api/discover/new/refresh, GET/PUT /api/follows.
  - Artist About: YouTube description + MusicBrainz url-rels (Website, Wikipedia, socials...; https only),
    table artist_about (30 days). GET /api/artists/about?name=. Subsonic getArtistInfo/2 answer from the cache
    (biography, lastFmUrl, largeImageUrl) and look it up in the background otherwise. Shared MusicBrainz
    client (artists.musicbrainz(), now thread-safe).
  - Fixed: library.connect ran table setup + migrations in parallel threads ("duplicate column name" on a
    new database); now under a process lock.

- After 0.9.5 (9 Nov, committed + pushed, **not released**): the PC froze at 19:29 (health 20-34 s, phone
  "PC not reachable", PC player "play() interrupted"). Cause from the real log: Keep on this phone for
  Bicycle (165 songs) saved all songs at once and each SaveWorker asked for lyrics; every lyrics lookup
  waits for YouTube (one call at a time), so all 40 server threads were stuck. Fixed: lyrics lookups 2 at
  a time (others 503 + Retry-After), /api/health async, thread limit 100; phone saves 2 songs at a time
  and asks for one lyric at a time; PC player ignores AbortError. Also: PRAGMA journal_mode under the
  setup lock ("database is locked" with many threads on a new db). It recovered by itself ~19:34.
- Josh's bug report (9 Nov, also unreleased): New for you never shows singles (albums + EPs only; a single
  shows up as its album once that's out). "More like your top songs" = playlists: YouTube Music's mix of
  each of the top 10 songs (id RDAMVM<videoId>, "<Song> mix"; get_playlist can't open those, so
  yt_adapter.playlist loads them via song_mix = get_watch_playlist radio; checked live: 100 songs). Josh:
  **never shelves of single songs** in discovery. These fixes and the freeze fix ship WITH 0.9.6 Library
  power (feature release numbers are never used for fix-only releases).

- **Published v0.9.6** Library power (9 Nov; 174 tests, PC checked in the browser on a dev copy, phone
  compiles; not yet tried on Josh's devices). Includes every fix since 0.9.5 (above).
  - Smart playlists: `smart.py`, playlists.kind='smart' + playlists.rules (JSON; migration adds the column),
    read-only, songs worked out again when read and older than 5 min (playlists.all_playlists / get call
    smart.refresh_stale). Rules: artist/album/title/genre (text ops), plays/year/length_s (gt/lt/eq),
    last_played/added (within/not_within days), rating (up/down/none); match all/any; sort; limit <= 1000.
    Only songs with a video id. POST /api/playlists/smart, GET/PUT /api/playlists/{id}/rules. PC: rule builder
    (Library > Playlists > Smart playlist, Edit rules on its page); phone shows them (rules edited on the PC).
  - Search by lyrics: FTS5 table lyrics_fts (lyrics.store keeps it; older lyrics indexed on first search),
    GET /api/library/lyrics-search. lyrics.Backfill thread (youtube.background, wait_s 600, one song every
    5 s, first run 10 min after start) fetches lyrics for older songs. PC + phone library search show
    "In the lyrics" with the matching line.
  - Recaps: `recap.py`, GET /api/recap?period=2026|2026-11, GET /api/recap/periods (a year from 1 Dec or once
    over). Only your own. PC: Stats > Recaps; phone: Stats > Recaps chip.

- **Published v0.9.7** Sound + phone extras (9 Nov; 175 tests, phone release build 7 MB; not yet tried
  on Josh's devices). No crossfade (Josh).
  - Equaliser: PC = Web Audio (lowshelf 120 Hz + 5 peaking bands 60/230/910/3600/14000 + highshelf 8 kHz,
    pre-gain = -max boost), built only once it isn't Flat; localStorage "eq". Phone = SoundEq on
    android.media.audiofx.Equalizer for the ExoPlayer audio session, preset curve read off at the phone's
    bands, shifted down by the max boost; prefs "playback" eq_preset/eq_bass/eq_treble. Same 12 presets.
  - Cast: media3-cast 1.11.1 (play-services-cast-framework 22.3.1), DefaultCastOptionsProvider (Default
    Media Receiver) in the manifest, Cast.initialize() in DielifyApp. The session's player is a CastPlayer
    wrapping the ExoPlayer (Spotify-Connect swap still on top). CastLinks converter: dielify://server/<path>
    -> http://<PC home address>:4747/<path>?token=<cast key>; cast keys from POST /api/cast/token
    (auth.create_cast_token: table cast_tokens, hash only, 12 h, only media_session accepts them, die with
    the phone's device token). MIME: library songs audio/ogg, YouTube audio/webm (unverified on a speaker).
    MediaRouteButton in the top bars + Now playing (hidden without Google Play services).
  - Widget: PlayerWidget (RemoteViews, 4x1): cover, title, artist / "Playing on X" / "On a speaker",
    prev/play/next as broadcasts to the running PlaybackService (PlaybackService.current.shownPlayer());
    when the service isn't running every tap opens the app.

- **Published v0.9.8** Together (9 Nov; 179 tests, PC Jam/share checked in the browser on a dev copy;
  not yet tried on Josh's devices).
  - Shared playlists: playlists.shared (+ playlist_items.added_by); playlists._visible: your own + shared
    ones of your household (same store). Only Dielify-only user playlists can be shared; only the owner
    renames / shares / deletes; everyone adds / removes. Kids see only songs their controls allow.
    PUT /api/playlists/{id}/share. PlaylistSummary.shared/owner/mine, PlaylistEntry.added_by.
  - Blend: `blend.py`, prefs "blend" per person; kids need kid_controls.blend (parent, default off).
    Pair = both on: 50 songs (both-play first, then favourites interleaved; weekly seed), kids-filtered when a
    child is in it. Read-only playlists kind='blend', one copy per person (mix_key blend:a|b). Rebuilt weekly
    in MixMaker.run_once, on PUT /api/blend and when a parent changes controls. GET/PUT /api/blend.
  - Jam: `jam.py`, in memory, one per household, ends after 6 h idle or a server restart. /api/jam (GET
    null|jam, POST start, /join, /songs add, DELETE /songs/{id}, /playing host index, /leave, DELETE end).
    With a child in the Jam every add must pass her filter; upcoming songs that don't are taken out when she
    joins (left_out says why). kid_controls.jam (default on). Host app: PC (app.js pollJam/hostJamSync every
    5 s, player.jamHost, reports index in playAt) and phone (playback/JamHost in the service: polls, rebuilds
    the queue after the playing song, reports on transitions). Phone: Jam icon in top bars, JamScreen,
    "Add to Jam" in song menus. Phone Server.send no longer sends a body with GET.

- **Published v0.9.9** Beautification (10 Nov; 178 tests; installer 123 MB, APK 8 MB; not yet confirmed by Josh on
  devices; tag v0.9.9 on phase-8). Josh, 10 Nov: all 27 items; plan in docs/ROADMAP.md. Decisions: font **Inter**
  (Josh OK'd downloading the font files from Google Fonts), phone colours from the **song's cover**
  (not Material You), app icon: "get creative" (draw options for Josh to pick).
  - Stage 1 built (not released): `artwork.py`. Colours per album (table art_colors, key al:<album id>,
    a:<artist key> for photos; palette() = Pillow median-cut: bg dark main colour, accent liveliest,
    fg white; in-memory copy) on Track/Album/Artist (`colors`) and PlaylistSummary (`colors`, `cover_url`).
    Covers always exist: album/track cover endpoints draw one (designed(): gradient from a curated hue set +
    big Segoe UI Bold title) when there's no art. GET /api/playlists/{id}/cover = 2x2 of 4 different album
    covers (1 if fewer), designed for mix/blend/smart. Artist photos: GET /api/library/artists/{id}/image
    (photo file in <data>/artists/, else first album cover); artwork.Worker: colours first (local), then
    photos via artists.photo_url (one artist search each, youtube.background, retried monthly). Subsonic
    getCoverArt ar- uses the photo. Apps don't use the new fields yet (stages 2 and 3).

  - Stage 2 built (PC, not released): index.html + app.css rewritten (tokens, Inter in ui/fonts (OFL), side bar
    with nav icons + your playlists (paintSide), floating search, cover-tinted .hero headers via tintStyle(colors),
    Now playing overlay (openNowPlaying: song colours + embedded lyrics), player bar in 3 zones with a More menu
    (add to playlist / sleep / equaliser / Now playing), Discover banner (discoverHero), Settings sections,
    skeleton(), fade-in only on page change (show: shownKey, "still"), playing bars on the song row, moreButton()
    for rare page actions). Start-up link #t=..&go=<route>[&playing] opens any screen (openRoute). Screenshots:
    build/dev_design.py (test library on :4796) + build/shots.py <label> (headless Chrome; Edge doesn't work
    from Claude's shell) -> docs/design/<label>/, side by side in docs/design/compare/. Keep no other browser tab
    on the test copy while shooting (an old key locks 127.0.0.1 out). Josh: "Looks good, go".
  - Stage 3 built (phone, bb15347, not released): Theme.kt (same tokens as app.css, Inter TTFs in res/font),
    Design.kt (PageHeader on the cover's colours, BigPlay, PlayingBars, SettingsSection, ThinSeek = thin
    white seek bar instead of M3's chunky slider), Now playing + mini player tinted with the song's colours
    (MediaItem extras COLOR_BG/COLOR_ACCENT -> PlayerUi.colorBg/colorAccent; swipe the cover / mini player
    for next/previous), album/artist/playlist/YouTube collection headers, playlist covers + artist photos in
    lists, Discover banner (NowMixShelf), Settings in sections, AnimatedContent page transitions, widget
    restyled. Checked on the emulator (AVD Medium_Phone_API_37.0, headless, signed in to 10.0.2.2:4796);
    screenshots in docs/design/phone/. Josh: "Looks good, go".
  - Stage 4 built (not released): icon = **Wave D** (Josh picked it from 6 options in docs/design/brand/board.png,
    drawn by tools/brand_concepts.py): a D made of 8 sound bars, orange -> coral -> violet, on a dark tile.
    One source: `src/dielify/brand.py` (bars(), svg(), icon_image() via Pillow). tools/make_brand.py writes
    the phone's ic_launcher_{background,foreground,monochrome}.xml (vector + gradient), ui/logo.svg (side bar +
    favicon) and packaging/wizard-{large,small}-{100,200}.bmp (Inno WizardImageFile / WizardSmallImageFile);
    rerun it after changing brand.py. Tray + dielify.ico (build.py) use icon_image. Phone start-up screen:
    values-v31/themes.xml (icon on #0E0F12). Checked: emulator drawer + start-up screen, PC side bar.
  - Stage 5 words pass (not released): every string listed (build/words_extract.py), 37 rewrites applied
    (OK/Cancel dialogs spelt out, "YouTube id" -> "from YouTube Music", raw HTTP errors -> plain "Something went
    wrong on the PC (error N)", "letters and numbers", phone sign-in pointed at the right PC section "People &
    phones", "Download later"). Found + fixed: ui/fonts/inter.css pointed at fonts/fonts/*.woff2 (404), so the PC
    app never showed Inter (stage 2 screenshots were the fallback font).
  - Josh's real server.log (read-only, build/log_load.py + log_window.py via a terminal tab), 10 Nov: health
    instant (the 9 Nov freeze fix holds); Discover home/charts/endless take 15-60 s and some 502. Cause found in
    code: one YouTube call at a time per sign-in, and `_YouTube.background` counts "quiet" from the START of the
    last person's call, so background jobs (lyrics Backfill every 5 s through ~2,500 older songs, release watcher,
    later artwork photos) slip in between people's calls (Lock isn't fair). Josh's PC runs the dist\ installer
    (0.9.8 number, 0.9.9 UI, built 10 Nov 06:09).
  - Josh (10 Nov): **lyrics removed entirely** ("prioritise the music experience, not a side feature") and
    **Discover cached 10 min**. Built (not released): lyrics.py, /api/lyrics, /api/library/lyrics-search, the
    Backfill thread, lyrics at download time, yt_adapter.lyrics, PC lyrics page + mic button + "In the lyrics",
    phone LyricsStore/LyricsSheet/prefetch/search all gone; library._migrate drops tables lyrics + lyrics_fts; the
    phone deletes filesDir/lyrics on start. Kids "Check words" now checks titles only (field still lyrics_check).
    PC Now playing's right half shows Up next instead. custom_api._cached_feed: home + charts kept 10 min
    (FEED_FRESH_S), up to 1 h old shown at once while a fresh copy loads in the background, YouTube 502 -> last
    copy; offline mode bypasses it. _YouTube: background jobs wait while any person's call runs or waits, then
    QUIET_S (3 s) after it ends; person calls over 5 s are logged ("YouTube <fn> for <profile> took N s").

- **Published v0.9.10** TV (10 Nov; 190 tests; installer 127 MB carrying the 8 MB phone/TV app, same file as the
  GitHub APK; tag v0.9.10 on phase-8). Details below. **0.9.10 TV** (Josh, 10 Nov; plan in docs/ROADMAP.md; hardening moved to 0.9.11). Decisions: one APK for phone
  + TV; QR sign-in approved from a phone, a **parent picks the person**; Android TV emulator OK'd (Google TV,
  API 36, x86_64, installed: `android sdk install system-images/android-36/google-tv/x86_64` with
  E:\Android\Sdk\cmdline-tools\latest\bin\android.exe, the new CLI; sdkmanager.bat now forwards to it and
  splits ';' package names). Command-line tools 16111833 installed there (sha1 checked).
  - Step 1 built (not released, 184 tests): `pairing.py` (in memory: secret hash + 8-char code from a no-0/O/1/I
    alphabet, 10 min, max 5 pending, 10 starts per address) + `pair_api.py`: POST /api/pair/start (no auth),
    POST /api/pair/poll {secret} (key handed over once), GET /api/pair/{code} + POST .../approve {person} /
    .../refuse (parents or the PC app only; person must be in the approver's household; key goes on that
    person's phone login, named after them if possible). `announce.py`: zeroconf (new dependency) announces
    `_dielify._tcp.local.` on home-network addresses only (not Tailscale/loopback), from AddressWatcher; checked
    live: found at 192.168.1.249 only. PC: Settings > People & phones > "Add a TV" (type the code, pick the
    person, Allow). Phone: Settings > Your PC > "Sign in a TV" (PairTvScreen: Google code scanner
    play-services-code-scanner 16.1.0, no camera permission; or type the code) and dielify://pair/<code> links
    open it (camera app). Checked end to end on the emulator + browser against the test copy. 401 text is now
    "Sign in first".
  - Step 2 built (not released): the TV app = same APK, `tv/` package: TvActivity (LEANBACK_LAUNCHER, banner
    res/drawable-xhdpi/tv_banner.png from tools/make_brand.py; manifest: leanback + touchscreen not required),
    TvSignIn (PcFinder = NsdManager "_dielify._tcp"; after 8 s or on request type the address; QR via zxing core
    3.5.4; polls every 2 s; refused/expired -> new code; Server.pairStart/pairPoll save the account), TvKit
    (Focusable = grow + white outline, TvButton, TvCard, TvShelf, TvSongRow, leaveWithArrows for text boxes),
    TvPages (Home: now mix banner, Made for you, New for you, Recently added, More like your top songs, Your
    playlists, YouTube home shelves without single songs; Library tabs; album / artist / playlist / YouTube
    album+playlist pages; Search = library + YouTube; Settings incl. the phone's UpdateSection), TvNowPlaying
    (song colours, cover, progress, controls, Up next). Uses AppViewModel for data + playback. **Sized for
    960 x 540 dp** (a 1080p TV at xhdpi). Checked on the Google TV emulator (AVD "Google_TV", made by hand in
    ~/.android/avd; can't hear mDNS behind the emulator's NAT, so it typed 10.0.2.2:4796): sign in -> approve
    -> Home -> Play -> Now playing -> Back -> Library -> album -> Settings -> sign out, all with remote keys.
    Screenshots in docs/design/tv/.
  - Step 3 built (not released, 186 tests): remote control kind "tv" (remote.py hello; unknown kinds = phone),
    RemoteClient on a TV (FEATURE_LEANBACK) says kind tv, name = Settings.Global.DEVICE_NAME, id "tv-...";
    TV icons in the phone's Play on list (Icons.Filled.Tv) and the PC (📺). TV: Jam page (start / join / leave /
    end, the queue; Jam device name = the TV's name), "Playing on X" + Play here on Now playing, idle cover
    display after IDLE_S = 90 s without a key while playing (TvActivity.dispatchKeyEvent hook: the waking key does
    nothing else, media keys still work), screen kept on while playing (view.keepScreenOn). Checked with both
    emulators at once: phone approved the TV by its link, TV played, phone showed "Playing on <TV>", paused it,
    listed it with a TV icon; TV Jam took songs added from the PC; idle display came and went.
  - **Bug found (since 0.9.8, in published phone apps):** the phone's JSON leaves out fields with default values
    (kotlinx encodeDefaults = false), so Jam songs went without "type" and the PC answered 422: starting a Jam with
    a song playing and "Add to Jam" from phones failed. Fixed both sides: DownloadRequest.type defaults to "song"
    (fixes installed phones once the PC updates), JamSongIn.type has @EncodeDefault. Other request bodies checked:
    their defaults match the PC's.
  - Step 4 (10 Nov): Josh's TV = **TCL Smart TV Pro (G05), Google TV on Android 11 (SDK 30)**, 1920x1080 @ 320 dpi,
    192.168.1.26. No "Wireless debugging" on Android 11: with USB debugging on, `adb connect 192.168.1.26:5555`
    works (Josh allowed this PC once). Its screencap prints two text lines before the PNG (strip to PNG).
    Josh installed the dist\ PC build (0.9.9 number, TV support); the TV found the PC by mDNS on the real network
    (firewall fine) and Josh signed it in from the PC. The signed release APK (dist\Dielify-0.9.9.apk, local build,
    not the published one) is on the TV. **Crash found on the real TV:** KeyEvent.isMediaSessionKey is API 31+, so
    the first remote key crashed the app on Android 11 (emulators were 36/37). Fixed with our own MEDIA_KEYS set;
    lint showed no other NewApi problems. Test on the real TV (or an API 30 emulator), not only new emulators.
  - **Phone / TV updates from the PC first** (Josh, 10 Nov: "they are compiled there to begin with"; his TV can't
    reach GitHub at all: TCP to github.com / api.github.com times out from the TV, though it pings them and Google
    works; cause unknown, likely router/TCL). packaging/build.py now builds the signed APK first (tools/release.py
    build_android) into dist/android/ (Dielify.apk + Dielify.json: version, version_code, sha256, size); the
    installer copies it to {app}\android (#if FileExists). `appshare.py` finds it (DIELIFY_ANDROID_DIR for tests,
    {app}\android when frozen, dist/android in a dev copy) and only serves it when size + SHA-256 match;
    GET /api/app/android + /api/app/android/apk (signed-in devices). AppUpdater(context, server): asks the PC first
    (if it answers, its word is final: Available "From your PC" or UpToDate), GitHub only when the PC can't be
    reached or has none; PC downloads go through server.http (sign-in), SHA-256 + size checked, Android checks the
    signature. TV Settings has its own TvUpdates button that keeps the remote's selection. publish no longer
    rebuilds the APK if build.py made it. Tested: TV emulator on a signed 0.9.9 updated itself to a signed
    "0.9.10" test build served by the test PC (909 -> 910, Android's installer prompt, no GitHub). Lesson from that
    test: the emulator CAN see the real PC's mDNS announcement and auto-pairs with it (made 2 unused codes on
    Josh's PC); type the test copy's address first. Also removed a corrupted control-character line from
    dielify.iss [InstallDelete].
    **Confirmed by Josh (10 Nov):** after installing the dist\ PC build that carries the app, his real TV's
    Check for updates says "Up to date" (from the PC, no GitHub error). TV app works with his remote.
  - After publishing 0.9.10 (10 Nov): Josh's TV **can't install updates itself**: a Google Family Link kids
    profile (user 12, profile owner com.google.android.gms kids) sets no_install_unknown_sources, and the TV's
    Settings then shows "Install unknown apps: disabled by admin" even on Josh's own profile (user 0, which has no
    restriction). I installed 0.9.10 on it over adb. Josh chose **"PC installs via USB"**: `tvupdate.py` (not
    released yet; ships with the next release): TVs are remembered with their home-network address when they
    connect for remote control (remote.Device.ip, kind tv) or are allowed in (pair approve) -> tvs.json in the data
    folder; Worker (5 min after start, then every 6 h; 10 min retry while a TV plays) runs `adb connect ip:5555`,
    reads versionCode (dumpsys package), `adb install -r` the app the PC carries if older, reopens TvActivity.
    adb = the Android SDK on this PC (ANDROID_HOME / LOCALAPPDATA / <drive>:\Android\Sdk / PATH): Google's SDK
    licence doesn't allow shipping it in the installer. PC Settings > People & phones > TVs (list, last result,
    Update TVs now, Forget, Add a TV); GET /api/desktop/tvs, POST /api/desktop/tvs/update, DELETE
    /api/desktop/tvs/{address}. The TV app's update screen says the PC installs updates when it can't. Needs the
    TV's USB debugging left on (only this PC is allowed: Josh pressed Allow once). Checked against the real TV:
    "Up to date (0.9.10)". 195 tests.
  - Second TV (10 Nov): **EKO** Google TV at 192.168.1.95, on Ethernet (its Wi-Fi is a different network). Port 5555
    refused; its Wireless debugging switches itself off on Ethernet (Android allows it on Wi-Fi only), so the PC
    can't reach it with adb. Installed from Josh's Ventoy USB stick (G:\Dielify-0.9.10.apk). Opening the app from
    the installer started MainActivity = **phone screens on the TV**: fixed, MainActivity hands over to TvActivity
    when FEATURE_LEANBACK (checked on the TCL TV). Not known yet: whether the EKO has a kids profile (if not, it
    updates itself from the PC; if so, updates need the stick).
    Opening from the apps row then still showed the phone screens (the open phone task was brought back): TvActivity
    now has its own taskAffinity (checked on the TCL: installer-style start and app-row start both open the TV
    screens). **Josh set the EKO up (signed in), 10 Nov.** It runs the stick copy (without these two fixes); they
    reach it with the next version: the EKO must install it itself from the PC (no adb over its Ethernet).
  - **Android Auto** (Josh tested in his car 10 Nov: works, but "it's shit, make it like the phone"). Android Auto
    draws media apps itself; rebuilt the browse tree (5014f73): root tabs Home / Library / Playlists / On this phone,
    Home = now mix as one play-all tile + Made for you + New for you (albums) + Recently added + More like your top
    songs with group titles (MediaConstants content-style extras, grids for covers), Library = Recently added /
    Albums / Artists, search (onSearch / onGetSearchResult, SEARCH_SUPPORTED) and voice play (requestMetadata
    .searchQuery), ArtProvider serves playlist / artist covers and YouTube thumbnails (web/<base64>, only ytimg /
    googleusercontent / ggpht). **Not seen on a car screen yet** (Josh: check in the car later). The Desktop Head Unit
    is installed (E:\Android\Sdk\extras\google\auto) but the phone emulator only has a stub Android Auto
    (gearhead 1.2 stub; the real one needs a Play Store sign-in): run the DHU against Josh's phone instead (wireless
    debugging + AA developer mode "Start head unit server").
  - **Kids controls (Josh's 10 Nov decisions) built, not released:** f50ffc0 = a Settings tab per child (app.js
    kidTab, settingsTab may be a tab name; People panel button "<name>'s controls" opens it), explicit = allow
    toggle, Controls defaults lyrics_check False / parent_sees_stats True, quiet hours refuse Subsonic stream for a
    child (error 50). Then parents control kids' devices: remote.py kids_of / parents_of (people(): same store),
    the "devices" message carries "kids" [{..., person}] for parents (a kid's change re-broadcasts to the
    parents), a parent's command may target a kid's device with KID_ACTIONS only (play/pause/next/previous/seek/
    volume, never load), a kid can't reach a parent's devices, a kid's device never becomes the parent's active
    one. PC: "<name>'s devices" in the Play on panel (pause/play, next, volume); phone: KidDevices in the device
    sheet. Tested: 197 tests; PC panel in the browser against a pretend kid phone (build/fake_kid_phone.py):
    Pause reached it. Phone sheet built, not seen on screen.
  - **Security review (0.9.11 item) done 10 Nov:** docs/SECURITY-REVIEW-0.9.11.md. Fixed: a kids account could
    read the parent's YouTube playlists (/api/yt/playlist/LM ran on his sign-in): `_parents_own_playlist` blocks
    LM / SE / RDTMAK... / his library's playlists for kids; the PC app's key only works from 127.0.0.1 / ::1
    (auth.is_desktop_token(token, client)); tests now use TestClient(client=("127.0.0.1", 50000)).
    tests/test_cross_people.py: a second household probes 23 id endpoints + Subsonic, kid vs parent. 202 tests.
    Accepted risks listed there (plain HTTP on home Wi-Fi, TV USB debugging, open cover provider).
  - **Restore drill done 10 Nov: passed** (docs/RESTORE-DRILL-0.9.11.md, build/restore_drill.py: copies the newest
    backup to a temp DIELIFY_HOME, backup.restore, integrity check, counts, every track's file, DPAPI sign-ins; prints
    no secrets). Found first: **backups were off** on Josh's PC; he turned them on (E:\Music\Dielify-backups).
    All 2,970 songs' files present, YouTube + 3 phone logins readable. Advice given: backups share drive E: with the
    music; sign-ins only restore on the same Windows user.

- **Published v0.9.11** 1.0 hardening (10 Nov; 214 tests; installer 95 MB with FFmpeg essentials, APK 8.7 MB; not yet
  confirmed by Josh on devices). Contents: everything listed above since 0.9.10 (PC installs TV updates, TV fixes, kids
  tabs + device control + Subsonic quiet hours, Android Auto rebuild, security fixes, backups on by default, first-start
  wizard + restore, Help pages, phones learn PC addresses, log fixes + details.py repair). Its tag was moved to 2101f20 on 29 Nov (below).

- **After 0.9.11 (11 Nov, not released):** Garage TV (EKO, on Ethernet) showed "Can't reach the TV" in Settings > TVs
  while playing music: adb is refused on Ethernet (Android allows network debugging on Wi-Fi only). Fixed: TVs send
  their app version in the remote hello (Device.version); tvupdate trusts it ("Up to date" with no adb), and when adb
  is refused asks a connected TV on >= 912 to update itself (remote message {"type":"update"} -> SelfUpdate.kt: check
  the PC, download, Android's install prompt, waits until TvActivity is on screen). Older TV apps get "update it once
  on the TV: Settings > Check for updates". The TV-side prompt is untested on a device. 217 tests.
- **Published v0.9.12** (11 Nov; 217 tests; Josh: "Publish"): the cable-TV self-update above, plus the TV update
  screen fix: a TV that never let Dielify install apps only showed "Check for updates" (canInstall() false on every
  fresh TV, the button never opened the switch); now it shows Allow updates (ACTION_MANAGE_UNKNOWN_APP_SOURCES), and
  AppUpdater.installBlocked() (DISALLOW_INSTALL_UNKNOWN_SOURCES[_GLOBALLY]) says when installs are off for the TV.
  The EKO's Settings has no visible Unknown sources entry, so the Garage TV (0.9.10) needs 0.9.12 from the USB stick
  once. **TV test 11 Nov (Google TV emulator + test copy serving signed 0.9.13/0.9.14 test builds): passed.** Fresh
  0.9.12 -> Allow updates -> TV's Install unknown apps list -> switch -> Back -> Update -> 0.9.13; test PC with no adb
  (find_adb patched, loopback counted as home) -> "Asked the TV to update itself" -> install prompt on the TV by itself
  -> remote Left + OK -> 0.9.14 (first remote key only focuses the prompt). Real TCL got 0.9.12 from Josh's PC over adb
  by itself (17:10). TCL fact: the kids profile's restriction is on user 12 only, user 0 shows none, so
  installBlocked() can't see it; after Allow updates it now explains a greyed-out switch (656ae3a, unreleased). Also
  unreleased: TV Settings re-checks the PC on open. Noticed, not fixed: RemoteClient keeps its back-off (up to 60 s)
  after a TV signs in; a TV with a dead key locks 127.0.0.1 out of the test copy (10 failures / 15 min).
- **Published v0.9.13** (12 Nov; 237 tests; installer 95 MB, APK 8.8 MB; not yet tried by Josh): playlists from a link
  (below) + the TV update screen fixes (656ae3a).
- **Playlists from a link (Josh, 12 Nov; in 0.9.13):** `linkimport.py` + POST /api/playlists/from-link {url}
  (202, job) and GET /api/playlists/from-link/{id}. Links: Spotify playlist/album (open.spotify.com, /intl-xx/,
  /embed/, spotify:playlist:, spotify.link short links followed), YouTube / YouTube Music playlist (list=, not RD
  mixes) or album (/browse/MPREb_). Makes a Dielify-only playlist at once, fills it in a background thread (batches of
  10), songs download as usual. Spotify = public embed page, no account, **first 100 songs only** (checked: All Out 80s
  has 150, page gives 100; longer would need Josh's own Spotify developer app); each song via discovery.find_song
  (artist must match, cached 30 days). Live check: Today's Top Hits first 15 all matched correctly. 3 lookups failing in
  a row = "YouTube Music isn't answering", job fails (keeps what it found; no empty playlist left). Kids: YouTube links
  to the parent's own playlists refused (_parents_own_playlist). PC: Library > Playlists "From a link" dialog with
  progress + not-found list. Phone: "Link" button + share target (ACTION_SEND text/plain: Share > Dielify from the
  Spotify / YouTube app starts the import at once), ImportLinkDialog. Checked on the test copy (PC in the browser,
  phone emulator incl. share). 237 tests.
- **Android Auto shuffle + repeat (Josh, 21 Nov: missing in the car; built, not released):** AA only draws play/
  pause/next/prev itself; extra buttons must be offered by the app. PlaybackService: media button preferences =
  Shuffle + Repeat CommandButtons with custom SessionCommands com.dielify.SHUFFLE / com.dielify.REPEAT (onConnect adds
  them for every controller, onCustomCommand toggles; repeat cycles off -> all -> one), refreshed from the widget
  listener on shuffle/repeat changes and device swaps. **Slot must be SLOT_OVERFLOW:** with SLOT_FORWARD/BACK_SECONDARY
  Media3 published no custom actions to the platform session (dumpsys media_session: custom actions=[]). Checked on the
  phone emulator: custom actions "Shuffle off"/"Repeat off" published; pressing them on the system media player gave
  "Shuffle on"/"Repeat all". Not seen in a car yet.
- **Premium lapse + Notifications + Clear failed (Josh, 21 Nov; built, not released):** Josh's rules: downloads
  NEVER stop when Premium lapses (standard quality ~128-160 kbps); a lower-quality copy never replaces a higher one;
  when Premium is back, lower-quality songs are re-downloaded at full quality and replace the old files. `premium.py`
  (table premium_state): every download / instant play reports whether YouTube offered itag 774/141
  (yt_adapter._note_premium, only with cookies + adapter.account = sign-in owner, set in downloads._default_adapter and
  custom_api._YouTube._call); 3 misses in a row -> re-check an earlier Premium song (ref_video), gone = lapsed; no
  ref -> 8 misses; first Premium sighting ends it. Lapse -> warning notice "YouTube Music Premium has lapsed"
  (parents only); back -> info notice + upgrades kick. `notices.py` (tables notices, notices_read): GET
  /api/notifications, POST /api/notifications/read, DELETE /api/notifications/{key} (info only). `upgrades.py`: every
  6 h + on Premium back, while premium_state.premium = 1, tracks with bitrate_kbps < 200 (LOW_KBPS) and a video id,
  not tried in 30 days (tracks.upgrade_tried_at, migration adds it) -> queue.enqueue_upgrades (request_type
  "upgrade", priority -1; NEXT_ORDER now puts priority < 0 after normal). downloader.download_track(overwrite):
  replaces the song's own file (found by video id in the store), keeps it if the new copy is more than 16 kbps lower
  (SAME_QUALITY_KBPS), replaced files keep their track row via Library.moved (no one's library changes). Clear
  failed: POST /api/downloads/clear-failed. PC: Notifications in the side bar (badge, viewNotices), "Clear failed" in
  Downloads > Finished. Phone: bell in the top bar (badge) -> NotificationsScreen, "Clear failed" in Downloads.
  Checked on the test copy (PC in the browser, phone emulator). 246 tests.
- **YouTube artist pages (Josh, 21 Nov; built, not released):** tapping a YouTube artist only searched their name
  (phone, TV) or started their radio (PC). Now GET /api/yt/artist/{channel_id} (YtArtist: description, thumbnail,
  top_songs (~5, YouTube's page) + all_songs_playlist (VLOLAK... "See all", opens as a playlist, 60 for Drake),
  albums, singles, related = fans also like, has_radio, rating, followed, library_artist_id); yt_adapter.artist_page
  adds songs / related / songs_playlist / has_radio (checked live on Drake). Phone: Screen.YtArtistPage /
  YtArtistScreen (Play top songs, Artist radio, Follow, thumbs, In your library, About, Top songs + See all, Albums,
  Singles, Fans also like). TV: TvPage.YtArtist / TvYtArtist (Play, Radio, Like, Never play / Allow again; top songs,
  All top songs, shelves) and an "Artists on YouTube Music" shelf in TV search; TvActions rows now scroll sideways
  when buttons don't fit. PC: viewYtArtist, Artists tab in YouTube search (it had none). Artist thumbs on all pages
  now show a plain "Never play" (ban) button; holding thumbs-down still bans too. Checked on the test copy: PC in the
  browser, phone + Google TV emulators. 247 tests.
- **Published v0.9.14** (21 Nov; Josh: "Publish"; 247 tests; not yet tried by Josh): Android Auto shuffle + repeat,
  Premium lapse handling + Notifications + Clear failed, YouTube artist pages (all described above).
- **Shuffle + repeat in the PC player bar (Josh, 29 Nov: "shouldnt they be obvious in the play bar?"; built, not
  released):** the PC had no shuffle/repeat modes at all (only one-off Shuffle buttons on pages). Player bar: Shuffle left
  of Previous, Repeat (off -> all -> one) right of Next, lit + dot when on, remembered in localStorage. Shuffle on =
  the songs still to come in a random order (player.unshuffled keeps the list's own order; off goes back to it from the
  song playing); a list started while shuffle is on plays the picked song first. Up next edits / lists from other
  devices forget the old order. Repeat all wraps Next/Previous (not endless / Jam host); repeat one replays (counts as a
  play). Remote: actions shuffle {on} / repeat {mode}, states carry shuffle + repeat; the bar shows and changes the
  active device's modes; phone reports + obeys them, RemoteDevicePlayer exposes them (phone Now playing / Android Auto
  buttons change the PC's). Checked: PC in the browser, phone emulator both ways. 248 tests.
- **Published v0.9.15** (29 Nov; Josh: "Publish"; 248 tests; not yet tried by Josh): shuffle + repeat in the PC player bar (above).
- **Away-from-home "connection issues" (Josh, 29 Nov) were YouTube, not Tailscale.** From the real log + db
  (read-only via terminal tabs; build/log_remote.py, log_ytfail.py, db_queue.py, pc_state.ps1): Tailscale fine
  (phone via DERP "syd" relay), PC awake. (1) YouTube changed its player ~25 Nov: yt-dlp 2026.10.26's challenge
  solver failed ("a.addOnDisposeCallback is not a function"), with cookies no formats at all -> every
  /api/yt/stream 502 (213 on 29 Nov). yt-dlp 2026.11.23 fixes it (checked on Josh's real sign-in: 774, 252 kbps).
  (2) The download queue stopped 22 Nov 14:00 (790 waiting): a non-NotSignedIn YouTubeError from the sign-in
  check escaped _process and ended the worker thread silently (no desktop.log; logs held only 4 days).
  (3) The phone treats any stream error as "PC unreachable" (forgetAddress + re-probe). Josh must not restart
  the installed 0.9.15 before the fix ships (790 songs would fail out on the broken yt-dlp).
- **Keeps working by itself (Josh, 29 Nov; built, not released, 261 tests):** deps.py + depsboot.py (above):
  PyPI wheels (py3-none-any; Deno = the "deno" win_amd64 wheel's scripts/deno.exe), ejs version = yt-dlp's
  default-extra pin, Deno >= yt-dlp's "deno" pin; auto (settings.deps_auto, default on) daily / hourly while
  broken, min age 24 h / 3 h; self-test = search + stream_info of TEST_VIDEOS, fails on a degraded lookup
  (challenge failed, fallback formats); a failing set is deleted; if the set in use fails too the message says
  so (sign-in, not the update). Switch = depsboot.apply + drop sys.modules + youtube.reset() +
  queue.reset_adapters(). YouTubeChanged (yt_adapter: _YdlLogger.challenge_failed + no formats) -> /api 503,
  queue holds all ("Waiting: YouTube changed...", attempts not used), notice "youtube-changed:<store>", fix ->
  queue.resume_after_youtube. Premium misses aren't counted when the challenge failed. Queue: _process errors
  caught, sign-in check YouTubeError pauses the profile, ensure_running watchdog (deps thread, every 60 s).
  threading.excepthook -> server.log; logs 5 MB x 7. Settings > Maintenance (app.js maintenancePanels,
  /api/desktop/maintenance[/check|/update|/test|/back|/retry-failed], PUT auto), Bridge.restart_app
  (--restart waits for the old instance), open_logs. Spec: copy_metadata for versions + the whole stdlib as
  hidden imports (newer packages may need modules the built-in ones didn't). Checked: real PyPI trial
  (build/dev_deps.py), frozen dielify-cli.exe loads downloaded copies (a deliberately broken yt-dlp copy is
  caught), Maintenance tab in the browser on the test copy. Phone: an HTTP error from the PC skips to the next
  song (max 3 in a row) instead of forgetAddress. Not yet: on Josh's PC.
- **Double check of dependency updates (Josh, 29 Nov; 267 tests):** found + fixed: (1) switching copies while a
  download runs breaks that download (checked live, build/dev_hotswap.py: yt-dlp imports parts of itself mid-
  download) -> _use holds the queue, waits for the running download (SWAP_WAIT_S 600), then pauses YouTube
  lookups (_YouTube.paused/active) for the switch; still busy = no switch, used from the next start
  (restart_needed, shown in Maintenance). (2) Self-test covered search + audio only -> now every part Dielify
  uses, read-only: search (songs/albums/artists), home, charts, radio, album, artist page, song details, your
  playlists, audio lookup, a real download read back with mutagen (~30 s); and the new set must pass every check
  the set in use passes ("broke part of Dielify (Album)"). (3) _prune lost the previous copy of the same package
  (Go back silently fell to built-in). (4) After going back, automatic updates would take the same version again
  -> state.skip. (5) A Dielify update with a newer built-in yt-dlp would keep using an older download ->
  depsboot.drop_outdated when built_with changes (metadata via copy_metadata; ejs goes with yt-dlp; Deno compared
  with {app}/bin at manager start). (6) Automatic updates of ytmusicapi only within 1.12.x, Deno within 2.x
  (yt-dlp always); requires_python checked. (7) A clean quit counts as a good start. Frozen start-up checks
  (build/frozen_checks.sh): older leftover dropped, newer kept, 2 failed starts -> previous, DIELIFY_NO_DEPS,
  damaged state, missing folder: all OK.

- **Published v0.9.16** (29 Nov; Josh: "Publish"; 267 tests; installer 98 MB, APK 8.8 MB; not yet tried by Josh):
  yt-dlp 2026.11.23, self-updating YouTube parts (deps.py), Settings > Maintenance, queue safety nets, phone skips
  songs the PC can't send (all described above). Josh's PC still runs 0.9.15 with the queue stopped since 22 Nov:
  the update (or any restart) starts it again, now on the fixed yt-dlp.

- **Code review + hardening (Josh, 29 Nov; built, not released, 275 tests):** docs/CODE-REVIEW-0.9.17.md. 0.9.16 on
  Josh's PC confirmed healthy (queue running since 15:02, Premium, no errors since restart). Fixed: library scan
  never removes missing songs when the folder is missing / empty / 20+ and >25% gone (Library.scan(remove_missing),
  PC Rescan asks); "Cancel all" downloads (Josh: no way to clear 700+; POST /api/downloads/cancel-all, PC + phone)
  + table download_skips so playlist sync doesn't re-queue cancelled songs (asking again clears it); Pillow 13
  (40 CVEs); valid keys bypass the lockout (custom_api.session, remote._authenticate); backup/discovery/mixes/
  playlist sync/releases loops survive errors; settings: .bak fallback for a damaged file, cached + retried reads,
  RLock for changes; DB setup once per file + user_version (library._ready); backup restore plain .dpapi names;
  DownloadRequest length limits. Review tools in build/tools (ruff, bandit, pip-audit; PYTHONPATH=build/tools).

- **Published v0.9.17** (29 Nov; Josh: "Publish"; 275 tests; not yet tried by Josh): the code review + hardening
  above (Cancel all, scan guard, Pillow 13, lockout, settings, background jobs, DB setup).

- **Phone tests (Josh, 29 Nov: "both"; not released):** (1) tools/android_vulns.py: Gradle's resolved release
  libraries -> api.osv.dev querybatch (OSV-Scanner itself was blocked by the permission check: no downloaded
  binaries); found Guava 33.3.1 via media3 -> pinned 33.7.2-android; now 224 clean. (2) android/app/src/test (JUnit,
  `gradlew :app:testDebugUnitTest`): ContractTest = every phone data type vs docs/openapi.json (names, nullability,
  types, required request fields incl. @EncodeDefault; proven by breaking a name), LogicTest = addresses, Tailscale,
  home-before-Tailscale, error words, pairing codes, Jam JSON, rating keys vs tests/fixtures/shared_rules.json (also
  checked by the PC). tests/test_contract.py keeps docs/openapi.json current (it was 8 releases stale). (3)
  tools/android_e2e.py: emulator (AVD Medium_Phone_API_37.0, headless) + build/dev_design.py: sign in, Library albums,
  play (media session PLAYING), Downloads Cancel all (PC queue -> 0): 4/4 pass. release.py publish runs (1)+(2) first;
  run (3) by hand before releases that change the phone app. Found by (3): wrong device keys counted as failed logins,
  so a phone with a removed key locked its own address out of signing in again: wrong keys no longer count (only
  passwords). Also fixed (Josh's screenshot): YouTube playlist/album page's round header button was "Download missing"
  with its words hidden; now Play (all, streamed where needed) + Shuffle + Download; phone page got Play too.

- **Published v0.9.18** (29 Nov; Josh: "Publish"; 277 tests; release checks ran: phone tests + 224 libraries clean;
  not yet tried by Josh): YouTube playlist Play button, phone lockout fix, Guava, phone tests (all above).

- **Release tags (Josh, 29 Nov):** gh release create without --target put v0.9.11-v0.9.18 on main's 8 Nov tip, so
  GitHub's Releases page (sorted by tag commit date) listed them below 0.9.5. Moved each tag to its "Version 0.9.x"
  commit (GitHub API, Josh's OK); release.py now passes --target <HEAD> and pushes HEAD first if needed.

- **Feature parity for 1.0 (Josh, 29 Nov: "Build all 9"; built, not released, 280 tests, phone 9/9 emulator flows):**
  docs/PARITY-1.0.md. PC: mediaSession (systemMedia in paintBar; window.dielifyControl for tray/keys), WebView2
  env WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS += HardwareMediaKeyHandling, saveSession/restoreSession (localStorage
  "session", player.resumeAt: loads on Play), goAlbum/goArtist (library ids, library search, then YouTube search;
  inLibraryTab), tray menu (desktop._now, Bridge.now_playing), keyboard shortcuts + Help "keys". Server: Track
  album_id/artist_id; /api/approvals GET/POST (parents, own kids only); smart.ensure_liked ("Liked songs", pref
  liked_made; tests switch it off in conftest). Phone: LastSession (filesDir/last_session.json) + onPlaybackResumption
  (answers with what's loaded if anything is: SystemUI's resume browser otherwise replaced the playing list) +
  androidx.media3 MediaButtonReceiver; AppViewModel.placeOfPlaying/goToPlaying (phone + TV); SmartEditorDialog;
  Downloads "Waiting for your OK"; thumbs CommandButtons (THUMB_UP/DOWN). Emulator lesson: am force-stop blocks
  media-button broadcasts (use HOME + am kill); test songs are ~20 s (pause after the play step).

- **Published v0.9.19** (29 Nov; Josh: "Publish"; 280 tests, phone 9/9 emulator flows; release checks clean; tag on
  its own commit; not yet tried by Josh): feature parity for 1.0 (all 9 gaps, above).

- **Published v1.0.0** (30 Nov; Josh: "Publish + move main"; 280 tests, release checks clean; tag on 8a97b9f): the
  README for people who use Dielify, docs/RELEASE-NOTES-1.0.md. `main` on GitHub fast-forwarded to 1.0.0 (it was at
  0.6.0). Still not done: a first install on a fresh PC (Windows Sandbox). Podcasts (1.1) next.

- **Podcasts step 1 (Josh, 30 Nov; built, not released, 285 tests):** yt_adapter search_podcasts / podcast / my_podcasts
  / set_podcast_saved (rate_playlist LIKE/INDIFFERENT = follow on YouTube Music), podcast_id ("MPSP"/"VL" stripped),
  duration_words ("25 min"). Tables podcast_shows / podcast_subs / podcast_episodes. Downloads go through the queue
  (request_type "episode" -> podcasts.download_episode, tags album=show, genre Podcast); /api/yt/stream never queues
  a music download for a known episode. PC: Podcasts in the side bar (search, Your shows, show page with Follow,
  play / keep on the PC); episodes play as kind "episode" (not reported as plays). Checked live (signed out): search
  + show + 20 episodes; follow on YouTube Music NOT yet tried with Josh's account. Next: step 2 (resume position,
  speed, skip buttons). One flaky PC test seen once in 3 full runs (not identified).

- **Published v1.0.1** (30 Nov; Josh: "Publish"; 285 tests; release checks clean; not yet tried by Josh): podcasts step 1
  (above). Not yet tried with Josh's account: following a show (writes to his YouTube Music library).

- **Podcasts step 2 (Josh, 30 Nov; built, not released, 286 tests):** table podcast_progress (per person: position_s,
  duration_s, played); PUT /api/podcasts/episodes/{id}/progress (near the end = played, position back to 0; played by
  hand); show page episodes carry position_s / played. PC: episodes resume where you stopped (any device), the place
  is saved every 10 s, on pause / change / end (end = played); speed 0.75-2x (localStorage podSpeed, episodes only);
  skip back 15 / forward 30 buttons + Shift+arrows 15/30 for episodes; sleep timer "End of this episode"; show page:
  New / "N min left" bar / Played, Resume, play next / add to queue, mark played. Checked in the browser (an episode
  backed by a library song in the test copy). Phone / TV / car podcasts are step 4.

- **Podcasts step 3 (Josh, 30 Nov; built, not released, 287 tests):** podcasts.Worker (youtube.background; 10 min after
  start, then every 3 h; following a show kicks it): sync, then each followed show's newest 3 episodes (KEEP_NEWEST)
  queue as downloads (requested_by "new episodes") unless on the PC, waiting / failed, cancelled (download_skips) or
  played; remove_played deletes a file once everyone in that store who follows the show has played it, the last
  over 7 days ago (unfollowed: anyone); the episode stays listed. "New" = unplayed, unstarted episodes of your shows
  first seen in the last 14 days; a newly seen show's back catalogue gets seen_at 0. GET /api/podcasts/new. PC: New
  episodes on the Podcasts page + a count badge on the side bar. Found + fixed: a sync right after following dropped
  the show (YouTube Music hadn't listed it yet): follows from the last hour are kept. No separate notification (the
  badge does that job).

- **Podcasts step 4 (Josh, 30 Nov; built, not released, 288 tests, phone 10/10 emulator flows):** phone: Podcasts tab
  (PodcastScreens.kt: search, New episodes, Your shows, On this phone; show page with Follow + Play from the first
  unheard; episode menu: play next / queue / mark played / keep on phone / keep on the PC); episodes are media ids
  "ep-<id>" (MediaItems.fromEpisode / episodeUri, restore, RemoteSong.episode, never PlayReports); PlaybackService
  saves the place (every 10 s, pause, change, end = played) via PUT .../progress, podcast speed + skip silence for
  episodes only (prefs pod_speed / pod_skip_silence), Now playing -15 s / +30 s / speed / silences (EpisodeControls);
  EpisodeStore (filesDir/episodes, played copies go after 7 days). Android Auto: root tab Podcasts (replaced "On this
  phone", now inside Library): new episodes + your shows -> episodes, starting where you stopped (episodeStart).
  TV: "New episodes" + "Your podcasts" rows on Home, TvPage.Podcast. Subsonic: getPodcasts, getNewestPodcasts,
  downloadPodcastEpisode, deletePodcastEpisode, refreshPodcasts, delete/createPodcastChannel, stream pe-<id>
  (downloaded episodes only, as Subsonic expects). Found by the emulator tests: AppViewModel's init read _jam before it
  was declared, crashing a fresh signed-out start when the first request failed at once (latent since 0.9.8): moved
  up. Not seen yet: the TV and car screens (compile only).

- **Podcasts step 5 (Josh, 30 Nov: kids = same rules as music; built, not released, 289 tests):** podcast_api
  _filter/_show_ok/_episode_ok (kids.KidFilter): search off -> no podcast search; blocked artists = shows by that
  author (403 on the page / follow); word check (when on) on show + episode titles; approvals + daily limits via the
  download queue; quiet hours -> episode stream 403. Same in the new-episodes job and Subsonic getPodcasts. YouTube
  Music has NO explicit mark for podcasts: episodes count as not explicit (explicit=False), else the music rule
  "not checked yet = hidden" would hide every podcast. Tell Josh.

- **Podcasts step 6 (Josh, 30 Nov; built, not released, 292 tests, phone builds + unit tests pass):** `rss.py`: ids
  "rss-" + sha1 (show = feed URL, episode = show + guid); check_address resolves every address and redirect and
  refuses non-global IPs (this PC, home network, Tailscale); feed 20 MB / episode 1.5 GB caps; parse() gives
  yt_adapter.podcast()'s shape plus audio_url / mime / explicit. podcast_episodes gained audio_url, mime, explicit
  (migration). podcasts.load_show (RSS: re-read when over 1 h old; fetch_new always re-reads), follow_rss,
  subscribe never touches YouTube for rss- ids, download_episode fetches audio_url directly. POST
  /api/podcasts/rss {url}; stream relays audio_url (Range passed on) via rss.open_url. Subsonic createPodcastChannel
  takes RSS links. PC: Podcasts > "RSS link"; phone: RSS button -> RssDialog. **PC window img-src is now any https:**
  (feed cover art lives anywhere; noted in docs/SECURITY-REVIEW-0.9.11.md). Checked live: Planet Money feed (355
  episodes) followed in the test copy, cover shown, episode played through the PC (NPR redirects -> 206).

- **Core rules check (Josh, 30 Nov; not released):** docs/RULES-CHECK-1.1.md. Fixed: remote.py dropped songs'
  "episode" mark (SONG_KEYS), so episodes moved between devices played as YouTube songs; PC songOut / remoteTrack
  carry it, Play on starts an episode at its saved place, skip 15/30 work on the active device. Episodes never
  music: podcasts.episode_ids(); downloads.enqueue leaves them out (non-EPISODE), PUT /api/ratings 400, playlist add
  400, Jam left_out, radio / endless seeds filtered (custom_api._music_only), Subsonic scrobble skips pe- ids; thumbs /
  radio / add-to-playlist off for episodes on PC, phone Now playing and the car (NOT_RATED_EPISODE keeps the buttons
  fresh). New emulator flow "Play on: an episode stays an episode" (FakePC on /api/remote): 11/11 pass.
  build/fake_phone_episode.py = a pretend phone for the PC in the browser.

- **Published v1.0.2** (30 Nov; Josh: "Publish as 1.0.2"; 294 tests, phone 11/11 emulator flows, release checks clean;
  tag on 99e00e1): podcasts steps 2-6 + the core rules fixes. Josh's call: 1.1.0 = the same code once he has tried
  on his own account and devices: follow a show (check it on YouTube Music), next day its newest 3 on the PC, place
  carries phone -> PC, an RSS follow, podcasts in the car and on the TV.
- **1.2 Audiobooks planned** (Josh, 30 Nov): docs/ROADMAP.md "1.2". Sources: own files + import (drag / pick);
  place + chapters, bookmarks, finished shelf + stats; kids = music rules; step by step. Not now: LibriVox, YouTube.

- **Podcasts get their own folder (Josh, 30 Nov: "stop potential bleed over"; built, not released, 295 tests):**
  settings.podcasts_root (default "Dielify Podcasts" beside the music folder, e.g. E:\Music\Dielify Podcasts next
  to E:\Music\ymp), episodes at <podcasts folder>/<store>/<show>/, relpath relative to <podcasts folder>/<store>.
  podcasts.ensure_folder() at server start: sets the folder once and moves 1.0.1 / 1.0.2's
  <music folder>/<store>/Podcasts/ out (file by file; a row's relpath changes only once its file is there).
  PC Settings > Music & YouTube > "Podcasts folder" (Change moves the episodes: podcasts.relocate; Open =
  Bridge.open_podcasts); refused inside the music folder or the other way round. Audiobooks plan uses the same rule.

- **Audiobooks step 1 (Josh, 30 Nov; published as v1.0.3, 301 tests, phone 11/11 flows):** books.py / bookmatch.py /
  book_api.py (above). Tables books (file_meta + chosen JSON; chosen wins, clearing it = undo), book_files,
  book_shelf, book_progress (position_s = seconds into the whole book). settings.books_root ("Dielify Audiobooks"
  beside the music folder; Settings move refused inside the music folder). Import: POST /api/books/imports, PUT
  .../files?path= (raw body, streamed to disk; 8 GB per import), POST .../finish -> Author/Title folder, scanned,
  matched (clear winner taken). Parents: "Who is this for?" (PUT /api/books/{id}/shelf); kids' imports go on their
  shelf only and they can edit / delete only those. Kids see only shelved books passing their filter (explicit =
  the match's mark; books with no mark count as not explicit). Series: GET /api/books/series?name= (seq order, 2.5
  between, unnumbered last; start_book = first unfinished). PC: Books in the side bar (badge = needs a match), Books /
  book / series pages, drag-and-drop or Add a book / Add a folder, match screen (results side by side, length vs
  yours, tick fields, search again / ASIN / ISBN / link, keep my file's details), Who is this for, Edit details.
  Player: each book file is one item (kind "book", offset_s); place saved every 10 s / pause / change, finished at
  the end; Next / Previous = chapters; Play series resumes a later book you'd started; never shuffled; sleep timer
  "end of this chapter"; speed + skip 15/30 like podcasts; no thumbs / playlists / plays. Remote: songs may carry
  book_id + part; phones show them (bk-<id>:<part>) and never report them as plays (books on phones = step 3).
  Checked live: Audible AU found "Carl's Doomsday Scenario" (100%, German edition 0.3), cover + 28 chapters + series #2;
  PC in the browser on the test copy (match screen, pick, series, Play series, import + Who is this for).
  Found + fixed: shuffle reordered a book's files (books never shuffle); preloaded items skipped the place / speed.

- **Published v1.0.3** (30 Nov; Josh: "Publish as 1.0.3"; 301 tests, release checks clean; installer 98 MB, APK 8.9 MB;
  tag on 4a54c00; not yet tried by Josh): audiobooks step 1. The phone contract test caught book_api's Shelf / ProgressOut
  clashing with custom_api / podcast_api models (FastAPI renamed both): now BookShelf / BookProgressOut, and
  tests/test_contract.py fails on any new model name clash.

- **Audiobooks step 2 (Josh, 30 Nov; built, not released, 307 tests):** server 10afdf9 + PC screens. `booklog.py`: bookmarks
  (book_bookmarks, note), listening sessions (book_sessions: players send listened_s = wall time really playing + device
  with each saved place; same book + device within 10 min carries a session on; never music plays), stats (total,
  today, 7 days, 30 days, weekdays, per book, sessions, finished, days in a row), collections (book_collections +
  items, per person, ordered). `bookauthors.py`: Audnexus /authors?name= (exact name, most-cited ASIN) -> bio + photo
  (<data>/book_authors/), book_authors table, 30 days; Worker.run_once after matching, author page kicks a lookup.
  /api/books: GET /stats, /author?name=, /author/photo, /collections CRUD + books, /{id}/bookmarks; shelf has
  continue_series (finished one, next not started), finished, collections. PC: Books tabs Home / All books (sort +
  Show / Genre / Narrator filters) / Authors / Narrators / Genres / Collections / Stats; author page (round photo,
  bio, series); collection page (Play collection from the first unfinished, move up/down, rename, delete; named
  viewBookCollection: viewCollection is the YouTube album/playlist page); book page: author/narrator links,
  Bookmarks (play from, edit note, delete, Bookmark this place while it plays), Add to a collection; player More menu
  "Bookmark this place" (books only). Routes author:<name>, collection:<id>, bookstab:<tab>. Checked in the browser
  on the test copy (build/dev_design.py has sample sessions, bookmarks, a collection, an author bio + photo).

- **Phone Podcasts tab rebuilt (Josh, 30 Nov: "half baked at best... do a fuck load better"; built, not released, phone 11/11
  emulator flows):** GET /api/podcasts/home (continue_listening = started episodes of any show, new, your shows with
  new_count + latest_at; podcasts.in_progress / show_counts). Phone (PodcastScreens.kt): search pill + topic chips when
  you follow nothing, Continue listening cards, Your shows covers with new-episode badges (See all = grid, Latest / A to Z),
  rich episode cards (show, date, title, notes, play pill with length / time left / playing bars, Up next, keep on phone
  with a progress ring (EpisodeStore.saving), played tick, menu), show page (Follow pill, Play / Resume, More/Less about,
  Newest / Oldest / Hide played, mark all played), episode page (notes with tappable links and time stamps that jump
  there), On this phone page. Player: episode art in mini player + Now playing (PlayerUi.artUrl / episodeId / showId),
  back 15 / forward 30 in the main row and the mini player, speed sheet 0.5-3x + skip silences, Notes, Go to the show.
  Screenshots: docs/design/phone/podcasts/. Not seen on Josh's phone.

- **Published v1.0.4** (30 Nov; Josh: "publish, then continue with audiobooks"; 307 tests, phone 11/11 flows, release
  checks clean; tag on 837ff8e; not yet tried by Josh): the phone Podcasts rebuild + audiobooks step 2 on the PC.

- **Audiobooks step 3 (Josh, 30 Nov; built, not released, 309 tests, phone flows incl. a new Books flow):** phone: Books tab
  (BookScreens.kt) in place of Downloads; Downloads, stats, Notifications, Jam, Settings in a ☰ drawer (Page: MenuDrawer,
  badge = running downloads; Screen.DownloadsPage). Books tab: Continue listening, Continue series, Series, collections,
  Recently added, On this phone, All books (sort + filter chips), drawn covers (BookArt) when a book has none. Book page
  (authors -> author page, series link, Play / Resume, keep on phone with progress ring = saved/BookStore.kt, finished,
  bookmarks, chapters with the playing one marked, collection + Who is this for), series page (Play series from the first
  unfinished), author page (photo + bio), collection page, import from the phone (OpenMultipleDocuments -> PUT raw upload).
  Player: MediaItems.fromBook (bk-<id>:<idx> items carry offset, length, chapters), Next / Previous = chapters
  (vm.next/previous, seekInBook), PlaybackService.saveBook (place in the whole book + real listening time + device every
  10 s / pause / change), podcast speed + silences apply to books, Now playing: chapter line, Chapters sheet, Bookmark.
  Car: tabs Home, Music (old Library + Playlists), Books (book tiles play from your place; series folders), Podcasts.
  TV: Continue listening / Next in your series / Your audiobooks rows, TvPage.Book (Resume, Play series, chapters).
  Subsonic: subsonic_books.py (music folder 2 "Audiobooks"; getBookmarks/createBookmark/deleteBookmark = your place;
  scrobbles of books ignored; kids' rules + quiet hours). Not seen on Josh's devices, the car or the TV.

- **Audiobooks step 4 (Josh, 30 Nov; built, not released, 311 tests):** most of it came with steps 1-3 (kids: their shelf +
  the music rules + quiet hours everywhere incl. Subsonic; everyone's own place, bookmarks, finished, collections). Added:
  GET /api/books/household (parents: household books not in your books, whose they are), PUT/DELETE /{id}/mine (add to /
  take out of your books; files stay, your place kept), DELETE /{id} refuses (409, names) while others have the book unless
  a parent passes everyone=true (kids never), a notice to parents when a kid imports a book, GET
  /api/desktop/people/{name}/book-stats (as music: only with parent_sees_stats). BookPage.on_my_shelf / others. PC: Books >
  Household tab, Add to / Remove from my books, delete prompt names the others, a kid's Stats page shows their audiobooks.
  Phone: In your household row, Add to my books banner, Remove from my books. 1.2 steps 1-4 all built: 1.2.0 next.

- **Published v1.0.5** (30 Nov; Josh: "Publish as 1.0.5"; 311 tests, phone 12/12 flows, release checks clean; installer
  98 MB, APK 9.3 MB; tag on 6e82b50; not yet tried by Josh): audiobooks steps 3 + 4 (phone Books tab + ☰ menu, car tabs,
  TV, Subsonic books, household). 1.2.0 = the same once Josh has tried audiobooks (like 1.1.0 for podcasts).

- **After 1.0.5 (30 Nov, Josh; published in 1.0.6, 314 tests, phone 12/12 flows):** (1) episode release dates: YouTube
  Music's line became 'views • 3d ago' and ytmusicapi took the views as the date. yt_adapter.patch_episode_dates (every
  copy of parse_episode, re-run at each YTMusicAdapter start = after ytmusicapi updates), episode_time() ('3d ago', 'Nov 9',
  'Nov 9, 2024'...), podcast_episodes.published_at (first worked out, kept; absolute dates win), API Episode.published_at,
  all apps show Today / Yesterday / 3 days ago / Nov 9 / Nov 9, 2024, New episodes ordered by release, Subsonic publishDate.
  (2) PC Settings > Audiobooks folder (Change / Open; Bridge.open_books). (3) PC Podcasts rebuilt like the phone: Continue
  listening cards, Your shows covers + new-episode badges, episode cards (show · age, title, notes, play pill that follows
  the player, Up next, keep on PC, played), show page (Follow pill, Play, Newest / Oldest / Hide played, mark all played),
  episode page viewEpisode (notes with links via Bridge.open_url and time stamps that play from there), topic chips when
  you follow nothing; search is the top bar's box.

- **Published v1.0.6** (30 Nov; Josh: "Publish as 1.0.6"; 314 tests, release checks clean; tag on f47ac59; not yet tried
  by Josh): episode release dates fixed everywhere, PC Podcasts rebuilt like the phone, PC Settings > Audiobooks folder.

- **No household subfolders (Josh, 30 Nov; published as v1.0.7, 1 Dec; 320 tests, phone 12/12 flows; tag on 15d76e6;
  not yet run on Josh's real folders: the first start after updating moves them):** his Libation books sat straight in
  E:\Music\Dielify Audiobooks and the scan only looked in ...\Josh\. Now settings.profile_library / podcasts_folder /
  books_folder = the folder itself; folders.flatten_all() at start (after podcasts.ensure_folder, before scans) renames
  <folder>/<household> to .dielify-moving-<name> and moves its contents up (same drive; clashes never overwritten,
  left there + a parents' notice; scans skip dot-folders); stored relpaths unchanged, so plays / places / book ids keep.
  desktop_api._profiles no longer reads folder names (artists!). remove_track keeps a file another household's row uses.
  Books folder change never moves files. Josh's real layout: E:\Music\ymp\josh\ (2,125 artists, nothing else),
  Dielify Podcasts\Josh\, Dielify Audiobooks\ = Libation (Title [ASIN]\Title.m4b, AccountsSettings.json).

- **Live folder watching (Josh, 1 Dec: picked from "what's next"; published as v1.0.8, 1 Dec; 324 tests; tag on c4801f3;
  not yet tried on Josh's PC):** watch.py (new dependency
  watchdog 6, WindowsApiObserver = ReadDirectoryChangesW). Watches the music folder (scan = library_for(active
  profile).scan(), also once at start: songs copied in while closed) and the audiobooks folder (books Worker.kick:
  scan + match). Ignores .dielify-dl- / .dielify-import / .dielify-moving- paths, folder "modified" events, non-audio
  files and files Dielify just wrote (watch.mine). Folders re-checked every 30 s (Settings change, drive back).
  Correctness via locks: library.scan, remove_track, downloader move+add, details rename+retag hold MUSIC_LOCK;
  books scan + import move+scan hold BOOKS_LOCK (a kid's download / import is never scanned onto the parent's
  shelf). Tests switch it off (conftest watch.ENABLED); tests/test_watch.py runs real watchers.

- **Same five places everywhere + the 1.1/1.2 gaps (Josh, 1 Dec: "yes build it, but also build in the not built stuff";
  published as v1.0.9, 1 Dec; 333 tests, phone 14/14 flows; tag on 12d3031; Josh's try-out list: docs/TRYOUT-1.1-1.2.md,
  then 1.1.0 + 1.2.0; small gaps Josh skipped: phone cache limit, book tools on phone/TV, TV Stats/Downloads, TV
  sign-in back-off, Wake-on-LAN):** Home · Music · Podcasts · Books · Search on phone (bottom bar now on EVERY page except Now
  playing; Discover became Home with Continue listening; Notifications only as the top-bar bell), PC (side bar: the five,
  your playlists, Downloads, your name -> Stats / Settings / Help; bell next to the search box; Jam in the player bar;
  the search box always searches everything, view "search"), TV (menu Music / Podcasts / Books / Search, then Now playing,
  Jam; new TvPodcasts + TvBooks pages, Home has Continue listening) and car (Home, Music, Podcasts, Books; car Home has
  Continue listening; car search also lists books + podcasts). Also built: one Stats page (Music / Podcasts / Books;
  podcast listening counted from how far saved places move on, podcast_listens table, max 15 min per save,
  GET /api/podcasts/stats), Episodes for later (podcast_later; for parents YouTube Music's "SE" list is the master copy,
  synced at most every 10 min; kids + RSS local), audiobook tools on the PC book page's More menu (The book's files,
  Edit chapters, Write the details into the files, Merge into one .m4b) and Books > All books > Edit several.
  Tests: test_home_nav.py, test_booktools.py; phone flows "Tabs: on every page", "Search: finds a book".

- **Audiobook series fixed (Josh, 1 Dec: "imports aren't correctly matching into a series"; published as v1.0.10,
  1 Dec; 349 tests; tag on 3005a79; not yet seen on Josh's PC):** found
  on his real folder (read-only, build/series_probe.py + series_probe_match.py): only 9 of 230 books got a series. Causes:
  (1) series written in titles / file names never read; (2) all-digit ASINs (Podium, e.g. 1774241285) sent to Open
  Library as ISBNs; (3) Audnexus AU often has no series (Audible's own catalogue does: response_groups=series);
  (4) searches used the full "Title: Series, Book N" title; (5) series grouped by exact spelling; (6) matching ran
  20 books per 6 h; (7) metadata.json (Audiobookshelf) not read; (8) folders like "DL" taken as authors. Now:
  books.split_title_series / series_only / series_from_name ("Title: Series, Book N", "Book N of Series", Libation
  '_' and the U+A789 colon, "Book One", "Author - Series 01 - Title" when an author leads), clean_title drops
  (Unabridged), read_abs_metadata, NOT_AUTHORS; DESCRIBE_V = 2 re-reads every book once; bookmatch.lookup_id tries
  Audnexus for any 10-character id first; audible_series fills a missing series; Matcher loops until nothing waits;
  rematch_once (settings.books_rematch_v) re-matches Open Library matches of books with an ASIN and needs/nomatch
  books; book_api.series_groups groups by books.series_key. On his folder: 124 series from files + 73 from Audible =
  197 of 230 (the rest standalone / no ASIN). tests/test_book_series.py.

- **1.0.11 small gaps (Josh, 1 Dec: "Build"; built, not released, 351 tests):** PC cache_limit_gb setting removed
  (old settings files still load; old apps' field ignored). Phone: Settings > Kept from streaming = 250 MB / 500 MB /
  1 GB / 2 GB / 5 GB (prefs playback song_cache_mb; SongCache.SizeEvictor = Media3's LRU with a size that changes at
  once). TV: Downloads + Stats in the menu (tv/TvExtras.kt: TvDownloads with move up / cancel / cancel all / clear /
  parents' Allow-No; TvStats Music (periods) / Podcasts / Books); menu tightened to fit 11 entries in 540 dp; TvActions
  scroll area reaches 8 dp past its sides (focused buttons were clipped). Server.nudges (sign-in or a network back) wakes
  RemoteClient's retry at once (TVs waited up to 60 s after signing in). Checked: Google TV emulator (Downloads move up +
  cancel, Stats all three), phone emulator (size chosen + kept after restart). Emulator lesson again: the TV emulator
  auto-paired with Josh's real PC (code WGCH-V5AY, not approved, expires).

- **1.0.12 playlist order (Josh, 1 Dec: "Do .12"; built, not released):** PUT /api/playlists/{id}/entries/{entry}/move
  {before: entry id | null = end} -> Playlists.move: renumbers positions; synced lists queue a playlist_ops "move" (new
  columns before_video / before_set, migration) pushed as yt_adapter.move_in_playlist (ytmusicapi edit_playlist
  moveItem = ACTION_MOVE_VIDEO_BEFORE; no successor = to the end); entries without a setVideoId yet are looked up at
  push time (_find_new_set_id prefers the copy this PC doesn't know: songs can be in a list twice); a waiting move goes out
  with the next sync. Refused: smart / mix / blend / Liked Music (anything not kind 'user' or read-only), and a kids
  account on someone else's shared list. PC: drag rows on the playlist page (grip on hover, line where it lands); phone:
  drag handle on each row (RowDrag, like Up next), the new order shows at once and comes back from the PC. TV: no
  editing. Checked: tests (fake YouTube incl. offline + duplicates, kids), PC in the browser (both directions, mix not
  draggable; the pane's mouse can't start HTML drags, so DragEvents were fired from a script), phone emulator (both
  directions, PC agrees).

- **1.0.13 phone stays reachable (Josh, 1 Dec: "Move on to .13"; built, not released):** phone Settings > Your PC >
  "Stay reachable for your other devices" (prefs remote stay_reachable, off by default; turning it on asks for
  Unrestricted battery). playback/ReachableService.kt: foreground service type connectedDevice (silent min notification
  with Turn off), started from MainActivity.onStart (and boot / app update via ReachableService.Boot), then left running;
  holds RemoteClient with an idle RemotePlayer whenever the playback service isn't running; music sent here ("load" /
  "play" / "jump" / "queue") starts PlaybackService by a MediaController on the app context and RemoteClient.pending
  hands the command over (flushPending if it's already running). **Android 17 background audio hardening** (target 37:
  audio focus in the background only with a foreground service that has while-in-use, i.e. started while an activity
  was visible; developer.android.com/about/versions/17/changes/bg-audio): the service records onScreenSince (started
  with onScreen = true); if it wasn't (after a restart / update, before Dielify was opened) music sent here posts "Music
  from <PC> is ready: tap to play" and plays when Dielify opens (playIfWaiting). Before this was found, audio focus was
  refused silently while the session still said PLAYING (check dumpsys audio: AudioTrack state). Checked on the phone
  emulator (API 37): PC -> phone while the app is in the background, in forced deep Doze with Unrestricted battery, and
  the tap path after an update. Not checked: Josh's Pixel (how long Wi-Fi / Tailscale keep the link in real Doze),
  whether existing Play-on-phone from the background was already silent on Android 17 without this setting.

- **1.0.14 who can connect (Josh, 1 Dec: "14, then keep going"; built, not released, 355 tests):** settings.reach
  (both | home | tailscale; settings.reach_allows: loopback always). server.bind_addresses (auto) listens only on
  allowed networks (AddressWatcher re-reads reach, so a newly allowed network is picked up within 30 s); server.ReachGuard
  (plain ASGI, HTTP + WebSocket) turns away other networks at once with 403 / close 1008. PC Settings > People &
  phones > Phone apps > Who can connect. CLI: `dielify-cli server device list [login]` / `server device remove <n>
  | --all <login>`. ratelimit.py: per device 60 a minute each for search, instant-play lookups (only real lookups,
  not seeks / cached addresses) and download requests -> 429 "Slow down" + Retry-After; the PC window isn't limited;
  /api/home/search counts once (Session.counted). Tests reset the limiter (conftest).

- **Checks after 1.0.14 (1 Dec):** Josh's real server.log (25 Nov - 1 Dec, read-only, build/log_dpapi.ps1): no "Windows
  error 13" any more (DPAPI warning fixed in 0.9.0 holds). Hidden copies under ...\Packages\Claude_pzs8sxrjxfjjc  LocalCache\Local: Dielify (98 MB: old db, settings, a credentials copy, logs, webview) and Dielify-release (the 3 release
  key files, byte-identical to E:\Legit\Code\dielify-release-keys); also 69 test-copy folders in Temp
  (dielify-design-*, 403 MB) and pytest-of-josh_ (109 MB). Not deleted (needs Josh's OK). Windows Sandbox isn't turned on
  (no WindowsSandbox.exe); tools/sandbox/Dielify-clean-install.wsb maps dist\ read-only. Josh's Pixel wasn't on adb.

- **Published v1.0.14** (1 Dec; Josh: "Publish, delete old shit and do 15"; 355 tests, phone 14/14 flows, release checks
  clean; tag on 8f61dd9; not yet tried by Josh): 1.0.11-1.0.14 (streaming cache size, TV Downloads + Stats, TV reconnect,
  playlist order, stay reachable, five buttons on Now playing, who can connect, device CLI, per-device limits). Deleted
  with Josh's OK: the hidden Dielify + Dielify-release copies under Claude's redirected AppData (keys kept in
  E:\Legit\Code\dielify-release-keys), 69 dielify-design-* test copies and pytest-of-josh_ in Temp.

- **1.0.15 tidy-up + review (Josh, 1 Dec: "Tidy-up + review"; built, not released; 358 tests, phone 14/14 flows):**
  ReachGuard lets /api/health through (a refused phone found "no PC"; now it hears why) and points at PC Settings >
  People & phones > Who can connect. Code review since v1.0.0 (8 findings, all fixed): folders.flatten_all ran EVERY
  start (an artist / author folder named like a person, e.g. a kid's name, would be broken up) -> once
  (settings.folders_flat_v), later starts only finish .dielify-moving-*; Josh's real folders checked: unharmed (no folder
  named exactly Josh). ReachableService crashed when signed out with the setting on (stopSelf before startForeground).
  Book merge cleared files_off so turned-off files rejoined the book. rss: the connected peer is checked
  (DNS rebinding). Book import bytes counted as they arrive (parallel uploads passed 8 GB). A synced-playlist move whose
  successor is gone goes to the end instead of being dropped. RemoteClient.pending expires after 30 s. Blend refusal text.

- **1.1.0 (1 Dec, Josh: "Publish as 1.1"):** = 1.0.15 + release presentation. Fresh screenshots (docs/design/v1.1: PC via
  build/shots.py, phone from the emulator with demo status bar; the test copy got drawn book covers and followed shows
  first; app.js openRoute now takes podcasts / show:<id>), tools/make_showcase.py -> docs/media/1.1 (hero, podcasts,
  audiobooks, home). The app's update screen gets the short --notes; the release page gets docs/RELEASE-NOTES-1.1.md via
  gh release edit (images from raw.githubusercontent.com at the tag).

- **Published v1.1.0** (1 Dec; tag + main on edd8925; release checks clean; not yet tried by Josh): podcasts + audiobooks +
  1.0.15. Release page titled "Dielify 1.1 — Podcasts & Audiobooks" with docs/RELEASE-NOTES-1.1.md (pictures load from
  raw.githubusercontent.com at v1.1.0, checked); main fast-forwarded to it (README with the banner); repo description,
  homepage (latest release) and topics set. GitHub's social preview image can only be set in the repo's Settings page.

 garmin/ = Connect IQ app (music controls + ride numbers from
  Activity.getActivityInfo); builds, 5 unit tests pass in the Edge 530 simulator (SDK 9.3.0 + device files + developer
  key in E:\Legit\Code\dielify-build-tools\garmin; device files downloaded by Josh's sign-in into Claude's
  redirected AppData). **Real Edge 530: Connect IQ apps can't open while a ride records**, so a separate controls
  screen is out. Offered Josh: data field (song) + Bluetooth handlebar remote, or Dielify's own ride-recording app.

- **Published v1.1.1** (1 Dec; Josh: "Publish 1.1.1"; release checks clean, 224 phone libraries; tag on 0a0cf32; not yet
  tried by Josh): the fixes and voice play below.
- **After 1.1.0 (1 Dec; released as 1.1.1, 364 tests, phone 18/18 flows):** Josh: "pretty much all music on phone
  struggles to play because it apparently isn't downloaded", no album art. NOT the folder move (checked read-only: all
  5,127 tracks' files exist, covers fine, every phone request 200). Cause: **YouTube re-issued albums with new song
  ids** (GTA VI deluxe: 61 songs, 9 ids the same), and "in your library" was by video id only, so the YouTube album page
  showed nothing downloaded, songs streamed via yt-dlp (slow) and downloads were asked for again (a third id for
  "Starting From Zero"). Fix: library.video_aliases + Library.learn (title key without feat./from/remaster tails, lead
  artist, length within 4 s; _SongIndex cached per store) in custom_api._items, downloads.enqueue, playlist sync;
  downloads remember an alias when the file already existed; video_ids / store_video_ids / track_by_video /
  store_track_by_video include aliases. Real trial (build/match_trial.py): 60 of 61. Also: album tracks had no
  thumbnail (ytmusicapi gives none) -> no cover for songs not on the PC; now the album's. Voice play on the phone
  (VoicePlayActivity + VoiceQuery, see ROADMAP "After 1.1"). Seen in Josh's log 16:32: yt-dlp's Deno solver
  "MemoryError" once (not looked into). Emulator lessons: `adb shell am ... --es query` needs the words quoted for the
  device shell; a second adb device (Josh plugged in a Samsung SM-A156E) breaks the flows: set ANDROID_SERIAL.

- **Published v1.1.2** (1 Dec; Josh: "Publish 1.1.2"; 370 tests, phone 19/19 flows, 224 phone libraries clean; tag on
  95d6bfe; not yet tried by Josh; car + TV radio screens not seen on a screen): live radio below.
- **Live radio (Josh, 1 Dec: "next"; released as 1.1.2):** radio.py (directory client: radio-browser.info mirrors
  de1/de2/fi1/nl1/at1, lists cached 6 h in memory, stations kept in radio_stations; streams via rss.open_url so every
  address + redirect must be public; ICY metadata parsed and stripped; HLS = Python fetches the pieces (checked
  addresses) and pipes them through `ffmpeg -f mpegts -i pipe:0 -c:a copy -f adts`; MAX_STREAMS 8; on air: stream
  title or ABC plays API (abc_key: triple j / unearthed / double j / jazz / classic / country); home_country =
  GetUserDefaultGeoName) + radio_api.py (/api/radio: home, search, favourites, stations/{id}[/favourite|/now|/save|
  /stream]) + tables radio_stations / radio_favourites / radio_recent; kids.Controls.radio_stations (none = no radio);
  remote songs carry "radio"; Subsonic getInternetRadioStations = favourites with the stations' own URLs. Live trial:
  triple j NSW first bytes 0.6 s, on air from ABC; SBS PopAsia (Icecast AAC) plays, sends no titles. PC: Music >
  Radio tab (radioBody), stationCard with heart, Home "Your radio stations", search section, body.live (LIVE, no
  seek), "Save the song on air" in More, pollOnAir every 15 s, reconnect 3 times on ended, kid Radio panel. Phone:
  net/Radio.kt, MediaItems.fromStation ("radio-<id>", MEDIA_TYPE_RADIO_STATION), DataSpec.FLAG_DONT_CACHE_IF_LENGTH_
  UNKNOWN for /api/radio/ URIs (never in the song cache), Prefetcher skips them, notMusic() for plays/thumbs/playlists,
  on-air artist line every 15 s via replaceMediaItem, rejoin on STATE_ENDED (3 tries), RadioScreens.kt (Music > Radio,
  StationRow/Tile/Shelf, FavouriteStationsShelf on Home), Now playing LIVE + "Save the song on air". Car: Music >
  Radio. TV: Home row + Music > Radio, TvNowPlaying LIVE.

- **Published v1.1.3** (1 Dec; Josh: "Publish 1.1.3"; 373 tests, phone 20/20 flows, 224 phone libraries clean; tag on
  fe4f00c; not yet tried by Josh; a real YouTube video end to end and the TV video screen not seen): music videos below.
- **Music videos (Josh, 1 Dec: "next"; released as 1.1.3, 373 tests):** yt_adapter.video_streams (format
  VIDEO_FORMAT: avc1 <= 1080p https + m4a; www.youtube.com page) -> VideoStreams(picture, sound StreamInfo) and
  video_for (raw "next" counterpart when signed in, else ytmusicapi search filter videos: videoType OMV +
  library.song_title_key equal + lead artist, closest duration). videos_api.py: /api/videos/for/{id}?title&artist&
  duration_s (cached 24 h), /api/videos/{id} (VideoInfo), /picture + /sound (Range relays, re-resolve once on 403/410),
  /watch?t= (FFmpeg -c copy fragmented MP4, MAX_JOINS 4) for the PC <video>. Home search has "videos". Kids:
  KidFilter.why_not + quiet hours. Phone/TV: ui/VideoScreens.kt VideoPlayer (own ExoPlayer, MergingMediaSource of
  the two progressive streams, music paused, D-pad keys on TV; a hardware decoder that fails mid-stream is retried
  once with software decoders: needed on the emulator, c2.goldfish.h264 fails headless), Screen.VideoPage /
  TvPage.Video (full screen on the TV, keeps it awake), VideoRef(song=true -> looked up as it comes up). MainActivity
  now handles rotation itself (configChanges) so a video doesn't restart. PC: watchVideos overlay (Esc, space,
  arrows, seek = /watch?t=). Live trial before YouTube rate-limited this PC's signed-out lookups (429 + "confirm
  you're not a bot", 1 Dec evening): Loser / Starting From Zero found, Under Pressure none (no matching OMV);
  137+140 offered; FFmpeg joined faster than real time. Test copy (build/dev_design.py) serves a generated test
  video on 127.0.0.1:4797 with Range; checked: PC plays + seeks, phone emulator plays (screenshot).

- **Published v1.1.4** (2 Dec; Josh: "Publish 1.1.4"; tag on fb11011; not yet tried by Josh): below.
- **Audiobooks: who is this for + missing series books (Josh, 2 Dec; released as 1.1.4, 377 tests):** Josh: "I
  CAN'T define what books are on the child's shelf" ... "should have been in numerous versions ago, we talked about
  this" (the 30 Nov decision: only drag-and-drop imports asked, one book at a time in a hidden menu). Now: books.who_pending
  (migration): set by scan for books found after the first look (books.ask_who; only households of 2+) and by a
  parent's import; cleared by set_shelf / the sharing PUT / "Keep as is". Notice "books-who:<store>" (parents). GET/PUT
  /api/books/sharing (every book x person, many changes at once, `answered`). PC: Settings > Audiobooks (the folder
  moved here + Who is this for? pop-out sharingDialog: search, grouped by series / author with tick all / untick all,
  New only, Keep as is), Books page banner whoBanner, book page button (not in More), import "Just me" answers. Phone:
  book page Group icon button (was in the menu); its import already asked. Missing series books: bookseries.py (Audible
  AU then US: a book's ASIN -> its series' id -> relationships -> products; table book_series_catalog, a week); GET
  /api/books/series has `missing` (not for kids); PC + phone series pages show them in order, greyed, "Not in your
  library", year, On Audible; header "3 of 8 books". Checked live: DCC from B08V7VS8H2 -> 8 books with covers. Josh's
  real library (read-only, build/db_books_dupes.py): DCC 3-8 are on disk twice, DL/*.m4b (20 Jul) and Matt Dinniman/
  Dungeon Crawler Carl/<book>/ (21 Jul ~3 am, copied by another tool), ~6.6 GB; not Dielify's doing. Also two
  Audible editions each of Leviathan Wakes, Life the Universe and Everything, The Martian; Thrawn: Alliances twice.

- **Published v1.1.5** (2 Dec; Josh: "Publish 1.1.5"; tag on e7f6042; not yet tried by Josh): duplicates below.
- **Duplicate audiobooks (Josh, 2 Dec: "build a duplicate detector to remove them"; released as 1.1.5, 378 tests):**
  bookdupes.py: groups by clean title + lead author; equal length (5 s or 0.1%) = "copies" (one can go), other lengths
  = "editions" (listed, never suggested). Keep suggestion: someone's place / bookmarks, then a tidy folder (not
  DL / downloads / ...: LOOSE), then matched / ASIN. remove_copy: only that book's own audio files (its folder too
  once no audio is left in it) to the Windows Recycle Bin (SHFileOperationW + FOF_ALLOWUNDO; checked live on E:),
  under BOOKS_LOCK + watch.mine; everyone's place (newest wins), bookmarks, sessions (scaled for other editions),
  collections and shelves move to the kept copy. GET /api/books/duplicates, POST /api/books/duplicates/remove
  (parents). PC: Settings > Audiobooks > Duplicates (count + GB) > Review: per book the copies with radio "keep",
  "Remove the other copy", "Remove all the extra copies" (copies only), confirm first. Dry run on a COPY of Josh's
  real database (build/dupe_trial.py): DCC 3-8 (DL/ copies go) + Thrawn: Alliances = 7.30 GB; Leviathan Wakes,
  Life the Universe and Everything, The Martian = editions.

- **Adding a folder with other files in it (Josh, 2 Dec: "files that AREN'T audiobooks cause an error"; built, not
  released, 379 tests):** import_target refused anything but audio / covers / .opf .txt .nfo .cue with a 400 that ended
  the whole import. Now books.part_of_a_book (+ .json) decides; anything else is left out (201 "skipped"), listed in
  ImportDone.left_out; the PC (BOOK_FILES) and phone don't send such files at all and say "Left out N files that
  aren't part of an audiobook: ...".

- **Duplicate review called a series "editions" (Josh, 2 Dec, with a screenshot: "how can you think these are the same
  book"; built, not released, 382 tests):** his kids' import dropped one folder holding Narnia + Harry Potter + Faraway
  Tree; finish_import moved it all under the first file's Author/Title (Focus on the Family Radio Theatre/Chronicles of
  Narnia (Audio Drama)/...), and all 7 Narnia files were titled by their shared album tag, so bookdupes grouped them.
  Fixes: books._a_collection (a dropped folder with several books keeps its layout); shared_albums + _names_it (an album
  tag shared by sibling books whose names don't carry it is a series / collection name: Narnia = series, title from
  the title tag "CoN2 - ..." via SERIES_ENTRY; Faraway Tree's "Audible Children's Collection" dropped; Libation's cut
  folder names "Thrawn [ASIN]" still count as naming it); parse_folder_name reads "Author (Year) Title (Reader)";
  NOT_SERIES ("Audio", "mp3"...); a trailing "mp3" and "Author - " come off titles; DESCRIBE_V 4 (every book re-read
  once). bookdupes editions need lengths within 15% (EDITION_SHARE) and never single files side by side.
  Dry run on a copy of Josh's DB (build/dupe_trial2.py): only the 17 books of that folder change, all right; groups =
  DCC 3-8 + Thrawn copies, 3 real editions. (The Folk of the Faraway Tree's wrong author from
  its folder was fixed by 1.1.6's "never depends on folders": it reads Enid Blyton; no folder moves needed.)

- **Audiobook matching rebuilt + Rebuild (Josh, 2 Dec: "double check everything ... we might need to wipe the
  audiobook section"; "make the matching ... more user friendly and accurate"; built, not released, 384 tests):**
  Audit of a copy of his DB (build/books_audit.py): structurally sound (443 files each in one book, shelves fine, no
  places yet). Match audit (build/match_audit.py): 9 "picked" were Apple Books (Expeditionary Force: all-digit ASINs
  read as ISBNs before 1.0.10, picks never redone); 17 needs = the kids' folder. bookmatch now: Audible's own catalogue
  (_from_audible, AUDIBLE_GROUPS: one request with runtime, every narrator, series, cover; num_results 10) instead
  of one Audnexus call per result; Audnexus 404 -> audible_product; several searches (title+author, title, keywords),
  Apple / Open Library only when Audible has no close title; JUNK (summaries, analysis, study guides) out; checks()
  per result: title (_title_forms: without "(Full-Cast Edition)", series parts), author (artist tag = narrator ->
  unknown), length (relative: _len_score, ok within 5 min or 3%), narrators (FULL_CAST hint from the book's own two
  path parts / narrators; one-voice result -0.3), series number (-0.3 if it differs); clear_winner also needs title
  ok, length ok, no narrator / series "off". doubts(r) lists matches worth a look; confirm() ("It's right").
  API: GET /api/books/matching (needs + check), POST /{id}/match/confirm, Candidates.yours/state/doubts/matched_key,
  Candidate.checks, POST/GET /api/books/rebuild (reset_for_rebuild: file_meta '{}', matches / covers / series lists
  forgotten, keep_picks optional; shelves, places, bookmarks, sessions, collections untouched). PC: matchReview queue
  (your files left, results right with ✓ ≈ ✗ chips, length in words, narrators, "Use this", "It's right", "Keep my
  files' details", Search / paste a link, Skip, n of N), Books page "Go through them", Settings > Audiobooks >
  Matching + Rebuild. Live trials: build/match_trial.py (kids' folder, his 9 picks, 20 control: all right),
  build/rebuild_trial.py (full rebuild of a copy: 2.7 min, 236 auto + 11 ask, no doubts, shelves unchanged).

- **Published v1.1.6** (2 Dec; Josh: "Publish"; 386 tests, release checks clean (224 phone libraries); installer 99 MB,
  APK 9.5 MB; tag on 04413ff; not yet tried by Josh; phone emulator flows not rerun: the phone change was two labels):
  folder-import fix, series-not-editions fix, matching rebuilt + review screen + Rebuild, matching never depends on
  folders, books not found are asked about (all below).
- **Matching never depends on folders (Josh, 2 Dec: "I should not need to worry about folder structure for matching
  to work. That is not a thing"; built, not released):** books.describe marks what it took from where a book sits as
  meta["_guessed"] (authors from the nearest "... by Author" folder, else the top folder unless NOT_A_PERSON; series
  from the parent folder, " by X" cut off); bookmatch.checks never counts a guessed author / series as "off", the score
  uses the title instead of an unknown author, find() searches by the title first when the author is a guess, and the
  hint (full cast) is the book's own name + narrators + genre only. Album-artist tags naming a company ("Focus on the
  Family Radio Theatre") aren't the author (artist is); composer = author isn't a narrator. A single file in its own
  folder uses its title tag (not "Part 1"); meta["_titles"] = every name the book has (tags, file, folder), all
  compared and searched. clear_winner also takes a match when every comparable part agrees (score >= 0.8, gap 0.1).
  No result possibly it = "nomatch" (state_after), which is **still asked about** (Josh, 2 Dec: "If you can't find a
  book, ask ... Don't just abandon it"): counted in needs_match, the notice and /api/books/matching; the review shows
  "Dielify couldn't find this book" with the title / author fields filled in to change, or a link to paste, and
  searches again; only "Keep my files' details" (kept) ends the asking. Phone shows "Couldn't find it".
  DESCRIBE_V 5. Proof on a copy of Josh's library (build/layout_trial.py): matched as they sit and again with every
  folder path hidden: 239 auto + 8 not on any shop (Narnia radio dramas, Folk of the Faraway Tree 11 h: these 8 are
  asked about), 0 books different, shelves unchanged.

- **Published v1.1.7** (4 Dec; Josh: "Publish 1.1.7"; 388 tests, release checks passed; installer 99 MB, APK 9.5 MB; tag
  on ea26935; not yet tried by Josh): the series + place fixes below.
- **Series as one + the book you're up to (Josh, 2-3 Dec; released as 1.1.7):** (1) Audible lists re-releases as
  more books of a series (Old Man's War): bookseries._one_per_book keeps one per number / title (earliest real
  release), a book you own counts by any edition, title or number; books.series_key drops "(...)", "The", "Series"...
  (shared_rules.json "series_key", mirrored in app.js / BookScreens.kt); parents merge series by hand (table
  book_series_merge, POST/DELETE /api/books/series/merge, PC series page More > Merge / Unmerge). (2) Real data (3 Dec,
  build/place_probe.py): the phone saved the END of a book file whenever you left it other than by hearing it out
  (another book, a chapter in another file, a new list): Convergence (one file) went 0 -> finished after 73 s, so
  Continue series offered book 2 though Josh was in book 3. PlaybackService.saveBook/saveEpisode now take the left
  file's own place (PositionInfo.positionMs); episodes had the mirror bug (the new item's position was saved).
  book_api.up_to (= net/Books.kt upTo): the book you're part way through (last heard), else the one after the last
  finished, else the first unfinished; used by next_book, Continue series, start_book, and phone/TV Play series
  (playBooks(startId)). Josh's Convergence is still marked finished on his PC (his to change: book page > Mark not
  finished, if he hasn't heard it).

- **Published v1.1.8** (4 Dec; Josh: "Yes"; 389 tests, release checks passed; installer 99 MB, APK 9.5 MB; tag on
  446c677; not yet tried by Josh): recordings no shop sells (below).
- **Recordings no shop sells (Josh, 4 Dec: "the radio theatre versions arent on audible, how do we match them?"; released
  as 1.1.8, 389 tests):** checked live: Focus on the Family's Narnia isn't on Audible AU / US / UK (only the novels
  and BBC's). bookmatch: same_book(checks) (title ok, series not off, author ok or series ok) + not same_recording
  (length off or narrators off) -> candidate book_only; book_winner() when no result could be the recording: the best
  book-only result (series ok, unabridged, described, Audible) taken by match_pending and import; BOOK_FIELDS only
  (title, subtitle, authors, series without "(... Order)", description, genres, language, explicit; cover only when
  the book has none); chosen.matched.book_only, no doubts; matched_from says "the book's details; your recording isn't
  sold there". _tidy: Audible AU titles "X: Abridged" -> "X" + abridged. REMATCH_V 3: kept books never matched are tried
  once ("_was_kept": only a book-only result changes them, else kept again). PC review card "Same book, another
  recording". Trial (build/bookonly_trial.py, copy of Josh's DB): 8 of 8.

- **Published v1.1.9** (6 Dec; Josh: "Publish"; 391 tests; tag on da9dc3e; not yet tried by Josh): the two fixes below.
- **TCL TV stuck on 0.9.14 + Update loop (Josh, 6 Dec; fixed on the TV, app/PC change released in 1.1.9):** Josh
  removed the kids profile, but Update kept opening "Install unknown apps". Cause (adb): the TV has an orphaned
  **managed work profile** (user 11 "new_user", QUIET_MODE, no profile owner, created ~676 days ago, i.e. from the
  TV's own setup), with its own copy of Dielify; the TV's Settings list showed ONLY that copy (briefcase badge), so
  his switch allowed user 11, never user 0 (appops get --user 0: default). Also the PC hadn't updated it since 0.9.14:
  port 5555 was closed until Josh toggled USB debugging (the TV then forgot this PC: Allow again). Fixed on the TV:
  `appops set --user 0 com.dielify.app REQUEST_INSTALL_PACKAGES allow` + adb install 1.1.8. Code: AppUpdater.
  hasOtherProfile (userProfiles > 1) -> TV update screen says to pick the copy without the badge, and after a
  fruitless trip explains the work profile; tvupdate.allow_self_update sets that appop on every adb connection.

- **"Loading the mix failed: ConnectionError ... 10054" on the TV (Josh, 6 Dec; released in 1.1.9, 391 tests):**
  Josh's real server.log (build/log_10054.ps1, read-only): ~50 since 4 Dec 12:03, mostly the queue's sign-in check
  (each paused downloads 300 s), also watch-playlist lookups. ytmusicapi's own requests session had no retries and
  YouTube Music's calls are POSTs (httpclient.retrying_session only retries GETs), so a call on a connection YouTube had
  dropped failed. httpclient.youtube_session (any method, connect 2 / read 1, timeout 30 like ytmusicapi) passed as
  YTMusic(requests_session=...). tests/test_httpclient.py (a server that resets the first connection).

## Backlog (Josh, 8 Nov; after Phase 8 item 6)

- **Published v0.8.11 (9 Nov; not yet confirmed by Josh on device): ratings + ban.** `ratings.py` (table
  `ratings`: profile, kind song|artist, key = video id / tr-<id> / artist_key(name),
  value 1 up / -1 down / -2 ban). GET/PUT /api/ratings. Discovery (home, similar, For
  you) drops banned and moves thumbs-down to the back (`Ratings.arrange`); mixes leave
  banned out and weight picks by FACTOR (up x3, down x0.2). Both players skip banned songs
  in any list (PC playAt/nextPlayable; phone onMediaItemTransition). PC: player-bar
  thumbs (hold thumbs down 0.7 s -> "ban this song / the artist"), artist-page thumbs,
  Settings > Ratings with Unban. Phone: same on Now playing (long press), artist page,
  Settings. Key rule is shared by ratings.py / app.js / Ratings.kt (NFKC, lower, & -> and).
- **Published v0.8.12 (9 Nov; not yet confirmed by Josh): never-ending discovery play.** `explore.py` +
  POST /api/discover/endless {seeds, exclude, count}: new songs (not in the library, no
  ban / thumbs down) from YouTube radio of the songs heard (thumbs-up first; else top
  plays, else random library songs), queued for download (request_type "discovery"),
  remembered in table `explore_songs`. Josh (9 Nov): thumbs down = deleted, thumbs up and
  unrated stay (no expiry). PUT /api/ratings with down/ban on an explore song cancels its
  download / deletes the file (`Library.remove_track`, empty folders go) and returns
  `removed`. Built: only songs this mode brought in are deleted, never ones Josh already
  had (ask Josh if he wants thumbs down to delete any song). Apps top up when <= 3 songs
  are left (PC player.endless; phone EndlessPlay in the playback service); thumbs down
  there also skips. Discover button "Never-ending discovery" on both. Playing on another
  device: that device gets one batch, no top-up.
  Also in 0.8.12 (Josh, 9 Nov): "On repeat" removed from Discover in both apps (YouTube's
  home has its own); PC player bar: icons centred, plain prev/next like the thumbs, only
  Play is a filled circle. **Confirmed by Josh** ("thats all working", 9 Nov).
- **Published v0.8.13 (9 Nov; not yet confirmed by Josh): Up next** (Josh: "should have been a core feature long
  ago"). PC: player-bar queue button opens a panel (now playing + coming songs; click to
  jump, drag to move, Play next, remove, Clear); song rows / album / playlist pages get
  "Play next / Add to queue". Phone: Up next sheet from Now playing (tap to jump, Play
  next, remove, Clear), Play next / Add to queue in song ⋮ menus (YouTube rows and library
  TrackRow). Works on the active device too: new remote action "queue" {queue, index} =
  new list around the playing song (it plays on); phone reports its queue in play order
  (shuffle) and maps "jump" back; phone also handles "jump" now (it ignored it before).
  Phone shuffle: the first queue edit lays the list out in the shuffled order and turns
  shuffle off (otherwise Media3 inserts at random places). No drag-to-move on the phone yet.
- **Published v0.9.0 (9 Nov; not yet confirmed by Josh; Josh: "all of them for a .9 update", 9 Nov):**
  - Lyrics: `lyrics.py` (YouTube Music timed lyrics via get_watch_playlist "lyrics" id ->
    get_lyrics(timestamps=True); else LRCLIB lrclib.net/api/get, only artist/title/album/length
    sent), table `lyrics` (none remembered 14 days), kept at download time (TrackInfo.lyrics_id,
    downloads._fetch_lyrics), GET /api/lyrics. PC: mic button = full-page lyrics, current line
    centred, click a line to seek. Phone: LyricsSheet, LyricsStore (filesDir/lyrics, 3000 max),
    fetched for the current + next 2 songs and for saved songs.
  - Sleep timer: PC moon button (15/30/45/60 min, end of song, 15 s fade); phone SleepTimer in
    DielifyApp, run by PlaybackService (pauseAtEndOfMediaItems; remote device: pause when it
    moves on).
  - Gapless + levelling: PC has two <audio> elements (next song preloaded 25 s before the end,
    swapped on "ended"); phone already gapless (Media3). `leveller.py` measures EBU R128
    loudness with FFmpeg into tracks.loudness (background, below-normal priority; -99 = none);
    Track.gain_db = -14 - LUFS; players only turn loud songs down (volume can't go over 1).
    Setting "Even out volume" (PC localStorage, phone prefs). gain_db travels in remote songs.
  - Keep on phone: GET /api/keep?liked&top&playlists; phone KeepOnPhone/KeepWorker (12 h + on
    change; Wi-Fi only by default); removes only songs it added ("auto" set).
  - Phone Up next: drag handle to move (queueMove).
  - Update downloads fall back to GitHub's API asset link on 5xx / network errors (PC + phone).
  - DPAPI warning explained + fixed: the sign-in file is Josh.dpapi / profile "Josh", the
    music folder is "josh"; _profiles added "josh" and Windows' case-insensitive path opened
    Josh.dpapi with entropy "josh" -> error 13. Profiles now dedupe case-insensitively.
  - Installer drops ffprobe.exe (228 MB; yt-dlp works without it, tested) and deletes the old
    copy. A slimmer FFmpeg (essentials build) would cut more but needs Josh's OK to download.
  - PC player bar: sleep / lyrics / queue / devices grouped; volume hidden under 1050 px.

- **Icons (Josh, 8 Nov: "this looks shit"): built in 0.8.11.** PC song rows are one line
  (tap the title to play; icons for add to playlist / download / ✓ in library / remove),
  inline SVG icons (Material Symbols paths) for the player bar, downloads and big buttons;
  phone's last text-only buttons got icons. Also: /ui files are sent with
  Cache-Control: no-cache (a cached old index.html with a new app.js broke the page in
  testing; would do the same in the WebView after an update).

## Open questions for Josh

- Default audio quality/format (currently `auto`: best available, ~256k Opus with
  Premium)

## Decisions log

- 2026-12-01 (Josh): **no alarms** ("skip alarms, not practical"); Google's Clock can't use Dielify playlists (music
  alarms only from YouTube Music / Spotify / Pandora / Calm).

- 2026-12-01 (Josh): after 1.1: **live radio, music videos (streamed, never saved), alarms + bedtime (and the phone's
  Clock app using Dielify songs / playlists), voice play on the phone**. Not: tempo mixes, browser access, **scrobbling
  ever**.

- 2026-12-01 (Josh): **podcasts and audiobooks ship together as 1.1.0** ("Publish as 1.1, the podcast and audiobook
  updates"), not 1.1.0 + 1.2.0 separately; 1.0.15's fixes are in it. The GitHub page should "look amazing": release
  pictures from real screenshots of the test copy (tools/make_showcase.py -> docs/media/<version>/), illustrated notes
  (docs/RELEASE-NOTES-1.1.md) on the release page, the README with the banner on main.
- 2026-12-01 (Josh): **plan for after 1.2** = docs/ROADMAP.md "After 1.2" (1.0.11 small gaps, 1.0.12 playlist
  order, 1.0.13 phone stays reachable, 1.0.14 who can connect + device CLI + rate limits, then checks). Not doing:
  audiobook editing off the PC, **Wake-on-LAN (never asked for it; don't raise it again)**, a PC cache limit (drop
  the setting), two downloads at a time, Spotify past 100 songs.
- 2026-12-01 (Josh): **the same five places on every device: Home · Music · Podcasts · Books · Search** (Discover is
  folded into Home; tools sit apart: ☰ on the phone, under your name on the PC). The phone's five buttons are always
  on screen. **Including Now playing** (Josh, 1 Dec: "present at all times, including now playing"; added after
  1.0.13, I had left it out). Car: Home, Music, Podcasts, Books (Android Auto allows 4; search is its own button).
- 2026-11-30 (Josh): **no household / user subfolders** in the music, podcasts or audiobooks folders ("libraries
  are database managed, we don't want multiple copies of files because of user sub folders"). One copy of each file per
  PC; each person's library is the database. Audiobook files are never moved by Dielify (they may be another app's,
  e.g. Libation's): changing the folder just looks in the new one.
- 2026-11-30 (Josh, audiobooks step 3): **phone tabs = Library, Discover, Podcasts, Search, Books**: Books takes the
  Downloads tab's place; Downloads moves into a ☰ menu with Settings and the other extras. **Android Auto tabs = Home, Music,
  Books, Podcasts**, each with its own layout inside (Music = the old Library + Playlists).
- 2026-11-30 (Josh): **audiobooks: everyone imports.** A parent's import ends with **"Who is this for?"** (tick boxes
  for each parent and kid in the household; the book goes on those shelves), after picking the right match. **Kids
  import into their own library only** (parents can see and remove it; kids' rules apply when listening).
  **Series pages with Play series** (e.g. Dungeon Crawler Carl: play the whole series in order, or any one book),
  moved into 1.2 step 1. Parity with Audiobookshelf: docs/AUDIOBOOKS-PARITY.md.
- 2026-11-30 (Josh): **podcasts (and later audiobooks) live in a folder of their own**, never inside the music folder,
  so nothing that reads the music folder sees them. Default beside the music folder; changeable in Settings.

- 2026-11-30 (Josh): **1.2 = audiobooks** from his own files (no copy protection) plus an import (drag or pick files);
  place + chapters, bookmarks, finished shelf + stats; kids = music rules; step by step. LibriVox and YouTube Music
  audiobooks not chosen. 1.0.2 published as a pre-1.1.0 (1.1.0 after Josh tries podcasts).

- 2026-11-30 (Josh): **1.1 = podcasts** (docs/ROADMAP.md): YouTube Music + RSS links; newest 3 episodes per show
  download by themselves, played ones removed after 7 days; kids: same rules as music; released step by step
  (1.0.1, 1.0.2, ...), 1.1.0 when complete. 1.0.0 prepared (not published): version, README, release notes.

- 2026-11-29 (Josh): **Dielify updates its YouTube parts itself** (yt-dlp, its solver, ytmusicapi, Deno) from
  PyPI with a self-test, plus a Maintenance tab in PC Settings ("Yt-dlp updating shouldn't mean I need you to
  rebuild dielify"). Accepted risk noted in docs/SECURITY-REVIEW-0.9.11.md.

- 2026-11-21 (Josh): **if YouTube Music Premium lapses, keep downloading at the lower quality**, with a notice in
  Notifications. Never replace a higher-quality file with a lower one; when Premium is back, re-download the
  lower-quality songs and replace them. (Decision 1's ToS premise was an active subscription; Josh chose this
  knowingly after being told downloads without Premium fall outside what YouTube allows.)

- 2026-11-11 (Josh): **Garmin dropped** ("forget it"). Facts found: Edge 530 = Connect IQ 3.3, no touchscreen (7
  buttons), no built-in music controls; data fields only talk to the phone from API 5.0; Connect IQ apps can't open
  during a recorded ride; Grit/Flow/jumps/ClimbPro aren't available to apps. garmin/ stays in the repo, unused. The
  trial Dielify.prg is still in the Edge's Garmin\Apps folder.

- 2026-11-10 (Josh): **FFmpeg essentials build** in the installer (dielify-build-toolsfmpeg beside the repo,
  picked up by packaging/build.py; installer 127 -> 95 MB).

- 2026-11-10 (Josh): **first-start wizard** with **restore from a backup** in it (desktop.py --restore restarts the
  app and restores before the server starts); help pages in the PC app. Settings.setup_done; installs with a
  YouTube sign-in or songs never see the wizard.

- 2026-11-10 (Josh): **backups on by default** for new installs (and installs that never chose):
  backup.ensure_default() at start uses the suggested folder beside the music folder; Turn off sticks
  (settings.backup_chosen). Not released yet.

- 2026-11-10 (Josh): **no HTTPS on the home network**: plain HTTP at home is an accepted risk (Tailscale
  encrypts away from home). See docs/SECURITY-REVIEW-0.9.11.md.

- 2026-11-10 (Josh): **kids controls** settled (details in docs/ROADMAP.md 0.9.11): a Settings tab per child with all
  their controls; explicit = allow/don't toggle (default don't); title word check off by default; parent sees stats
  on by default; download limit, quiet hours and Blend set per child; build parent control of a child's devices
  and quiet hours in Subsonic apps before 1.0.

- 2026-11-10 (Josh): **no lyrics in Dielify** (removed from server, PC and phone; don't bring them back
  without asking). Discover's YouTube parts are cached for 10 minutes.

- 2026-11-09 (Josh): **the code lives in github.com/dielman/dielify-releases** (remote `origin`,
  PUBLIC), the same repo the releases come from. First push 9 Nov: main (replaced the README-only
  main; release tags untouched) + phase-1-live..phase-8. Push branches there when Josh asks. Josh
  knows it's public (home/Tailscale addresses and household details in CLAUDE.md/README are visible;
  no secrets in the history, checked 9 Nov). Never commit anything private there.

- 2026-11-07: Working name `dielify`. Browser-header auth chosen over OAuth (see above).
  Pillow added as a dependency to square-crop non-square video thumbnails for cover
  art. Credentials refuse to save unencrypted on non-Windows unless the explicit
  dev-only env var `DIELIFY_INSECURE_DEV_STORE=1` is set (used by tests).
- 2026-11-07 (Phase 2): FastAPI 0.162 / Uvicorn 0.54 / Starlette 1.10 on Python 3.15.
  Subsonic passwords are random, dielify-generated and DPAPI-encrypted (token auth
  needs the plaintext, so hashing isn't possible). No transcoding: stream always
  sends the original file. Port 4747. IDs are typed strings (ar-/al-/tr-).
  Unsupported features (playlists, genres, lyrics...) return valid empty results.
- 2026-11-07 (Phase 3): Our API uses per-device bearer tokens (`dielify_` + 32 random
  bytes, stored as sha256) from POST /api/auth/login with the server user's password.
  Settings PUT allows quality/format/cache only; library_root is PC-only. Any server
  user may change settings (roles could come in Phase 7). Downloads are one at a time.
  /api/docs and /api/openapi.json are public on the LAN (they hold no data).
- 2026-11-07 (Phase 4): Josh chose a **real installer with an updater** in Phase 4.
  Sign-in: Josh rejected a hidden/headless Chrome capture ("super suspect"). Chosen:
  sign in inside Dielify's own WebView2 window and read cookies from it (Google allowed
  it, verified with Josh's account; tools/signin_window_test.py). Facts found: in
  Chrome 157 merely opening --remote-debugging-port sets navigator.webdriver=true.
  The desktop window holds a per-launch key (memory only, passed in the URL fragment);
  media URLs accept ?token= because <audio>/<img> can't send headers. UI uses
  textContent only + a strict CSP. Never put an object holding the window on the
  pywebview js_api object under a public name: pywebview walks it recursively and hangs.
- 2026-11-07: **Renamed `ymp` → Dielify** (Josh). Package `dielify`, commands `dielify` and
  `dielify-desktop`, data folder `%LOCALAPPDATA%\Dielify`, DB `dielify.db`, tags
  `DIELIFY_VIDEOID` / `----:com.dielify:videoId`, token prefixes `dielify_`. Old data is
  carried over on first run: the old `%LOCALAPPDATA%\` + `ymp` folder and `ymp.db` are
  renamed, DPAPI files saved with the old entropy prefix are re-saved, old tags are still
  read (verified on Josh's PC: 17 tracks, YouTube and phone logins intact). Kept as-is:
  Josh's music folder `E:\Music\ymp`, the project folder `E:\Legit\Code\` + `ymp`, and
  his firewall rule, still named "`ymp` server (private networks)" (works the same).
- 2026-11-07: **Phase 4 closed by Josh without the formal clean-PC acceptance test**
  ("skip"). Evidence instead: Josh installed 0.4.3 on his own PC, signed in, all screens
  work, downloads run at Premium quality; in-app update 0.4.1 -> 0.4.2 worked. Not
  verified: first install on a clean PC (Windows Sandbox), offline playback in the
  installed app. Do that before giving Dielify to someone else (Phase 7).
- 2026-11-07: Open after Phase 4: playlists in Library / YouTube playlist sync (Josh
  asked); "playlist stops at 100" not reproduced (Bicycle loads 165); faster downloads
  (measure first; optional 2-at-a-time). Josh asked for TorBox downloads: declined
  (torrent/usenet sources = unlicensed copies). Hidden duplicate data under
  `...\Packages\Claude_*\LocalCache\Local\Dielify*` still to clean up with Josh's OK.
- 2026-11-07 (Phase 5): Tailscale: PC `gamerig` 100.73.103.100, phone `pixel-9-pro`
  100.93.251.98, both Private network category; Windows' own "dielify.exe" allow rule
  (Private, any port) covers it, so no extra firewall rule. Dielify re-checks addresses
  every 30 s (AddressWatcher) so a late Tailscale connection is picked up; keep_awake
  setting added. Symfonium's form has separate host/port/HTTP fields: host must be the
  bare IP. Josh's `josh` phone login file couldn't be read by the installed app (root
  cause unknown; DPAPI wrapper made sturdier in 0.5.1); a new `pixel` login works.
  0.5.0/0.5.1 installed from dist\ locally; not published to GitHub yet.
- 2026-11-07: Default `auto` keeps the Premium Opus stream (itag 774) over 256k AAC:
  same quality class, no re-encode. Josh can set `preferred_format m4a` for AAC.
- 2026-11-08 (Phase 7 scope, Josh): multi-user / second PC **not needed yet** (skip). Backups:
  daily copy of database + settings to a folder on E:. Phone app: signed release build with
  in-app updates from the same GitHub releases. Backlog in: download next (phone requests
  jump the queue), YouTube playlists in Library, music-video "Track not found" fix. Not in:
  cache size limit enforcement.
- 2026-11-08 (Phase 8 scope, Josh): order 1 -> 2 -> 4 -> 3 -> 5.
  1. Instant play: any YouTube song plays at once (streamed through the PC with the
     Premium sign-in) and the PC downloads it next in line ("auto-download while
     streaming" = yes, answering the old open question).
  2. Play history (every play: when, device, how much) + stats + recommendations.
  4. Playlist sync: **two-way** (Dielify edits change Josh's YouTube Music playlists).
  3. Dielify-made playlists by genre/vibe; tags from MusicBrainz (free, no account).
  5. Outside discovery: **ListenBrainz** and **radio charts** (e.g. triple j). Not Last.fm
     (Josh didn't pick it), not Spotify (recommendation API closed to new apps).
- 2026-11-08 (Phase 8, Josh): **item 6 added: remote control between devices**
  (Spotify-Connect style), last in the order unless Josh moves it. Every player (PC app,
  phones) keeps a live connection to the server and reports its state; a devices
  button lists the user's own online devices: control (play/pause/skip/seek/volume,
  now playing), "Play on <device>", move playback with queue + position. Step 2: phone
  lock screen/notification controls the PC. No Google push (Firebase): the PC is always
  reachable; the phone while playing, for a while after pausing, and optionally via a
  "Stay reachable" setting (notification + Unrestricted battery). Verify Android 17
  Doze behaviour on Josh's Pixel before promising times. Volume = Dielify's own.
- 2026-11-09 (Josh): **road to 1.0** = `docs/ROADMAP.md` (all 11 competitor features +
  Blend / Jam / shared playlists + multi-user). **Household model:** one shared music
  store (Josh's folder), separate per-person libraries (membership list), parent and child
  profiles. **Child accounts (under 16) are "Dielified":** they use the parent's YouTube
  sign-in behind the scenes but never see anything from his YouTube account (no YouTube
  home feed, charts or his playlists); they get Kids discovery built from Dielify's own
  data, and the parent sets kids controls (explicit / profanity, approvals, search,
  limits...). Child playlists never sync to YouTube. Files are deleted only when no
  library uses them, never by a child.
- 2026-11-09 (Josh): roadmap changed: **0.9.7 = Sound + phone extras** (equaliser, cast, widget; crossfade
  dropped entirely, PC and phone), **0.9.8 = Together** (shared playlists, Blend, Jam), **0.9.9 = Beautification** (making both
  apps pretty; scope drafted in docs/ROADMAP.md, to agree with Josh), 0.9.10 hardening as before.
- 2026-11-08: **Version numbers** (Josh): we're far from 1.0, so releases now count up the
  last number (0.8.1, 0.8.2, ...) instead of the middle one. 0.9.0 was built but never
  published; it went out as 0.8.1.
