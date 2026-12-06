# Dielify: road to 1.0

Agreed with Josh, 9 Nov 2026. One release at a time. Each release is confirmed by Josh
on his devices before the next one starts (CLAUDE.md working agreements). Version numbers
count up the last digit: 0.9.1, 0.9.2 ... then 1.0.0.

## The shape of it

| Release | Theme | Main contents |
|---|---|---|
| 0.9.1 | Household foundations | shared music store, per-person libraries, parent/child roles (no visible change) |
| 0.9.2 | Second person | create a profile, her own phone login, her own library, borrow from the household |
| 0.9.3 | Kids accounts | Kids discovery, parent controls (explicit, approvals, search, limits) |
| 0.9.4 | Fixes from Josh's testing | docs/ISSUES-0.9.3.md: kids Discover speed, remove from library, green bar, open on Discover, Back keeps the search, song + artist radio |
| 0.9.5 | Discovery | new releases from your artists, artist About pages, time-of-day mix, leave out of my taste |
| 0.9.6 | Library power | smart playlists, search by lyrics (removed in 0.9.9), year in review |
| 0.9.7 | Sound + phone extras | equaliser, cast to speakers, home-screen widget (no crossfade: Josh, 9 Nov) |
| 0.9.8 | Together | shared household playlists, Blend, Jam |
| 0.9.9 | Beautification | one design, real artwork, new icon; lyrics removed, Discover cached (published 10 Nov) |
| 0.9.10 | TV | Dielify on the Google TV in the shed: TV screens, QR sign-in approved from a phone, phone as remote, Jam host (published 10 Nov) |
| 0.9.11 | 1.0 hardening | security review, restore drill, first-start wizard + help, kids controls, PC updates TVs, log fixes, smaller installer (published 10 Nov) |
| 1.0.0 | Release | the last 0.9 build, renamed, once Josh is happy |

Multi-user goes first because every later feature has to know whose library, whose taste
and what a kid may see. Building those features once, with that already in place, is
cheaper than building them for one person and fixing them later.

## Accounts: the rules

- **Household** = one PC, one music store, one YouTube Premium sign-in (the parent's).
- **Parent profile** (Josh): everything Dielify does today, plus the Kids controls.
- **Child profile** (under 16): a Dielify-only experience.
  - She never sees YouTube's own home feed, "Listen again", "Mixed for you", YouTube
    charts or Josh's YouTube playlists. Nothing that comes from Josh's YouTube account
    reaches her.
  - The parent's sign-in is still used behind the scenes to find and download songs. She
    never sees it and can't change it.
  - Her playlists stay in Dielify; they are never synced to YouTube (they'd land in Josh's
    account).
- **Libraries are separate.** Each library is a list of songs pointing at files in the
  shared store. A song both people have is stored once. Removing a song takes it out of
  that person's library only. The file is deleted only when no library uses it any more,
  and never because of a child's action.
- **Separate per person:** plays, stats, thumbs and bans, mixes, For you, discovery play,
  Up next, devices / remote control, phone logins, Subsonic login.

## 0.9.1: Household foundations

No visible change. Josh's library must look and behave exactly as before.

- Database:
  - `library_items (profile, track_id, added_at, added_by)`;
  - profiles get `role` (parent / child) and `household`.
  - Every existing track is added to Josh's library. A backup is taken first, automatically.
- `tracks.profile` becomes the store owner (Josh's folder stays where it is:
  `E:\Music\ymp\josh`). Library queries go through `library_items`.
- Every API and Subsonic call is checked for "is this song in *your* library", not
  "is it on the PC". There are tests for one profile trying to reach another's data.
- Deleting a file needs "no library uses it". Thumbs down in discovery play takes the
  song out of your library and deletes the file only if no one else has it.
- Downloads record who asked. The queue takes turns between people, so one person's
  200-song playlist can't block the other's songs.

## 0.9.2: Second person

- PC Settings > People: add a person (name, parent or child), make her phone login.
- The phone app logs in as her and shows her library: empty at first.
- **Household** shelf: browse songs already on the PC and add them to her library (no
  download). For a child this is filtered by her controls (0.9.3).
- New songs she asks for download into the shared store and join her library only.
- Her stats, mixes, For you and discovery play come from her own plays only.
- ~~PC app: switch person with a PIN~~ dropped (Josh, 9 Nov: his daughter uses her phone
  at home only). Her phone uses the home Wi-Fi address; no Tailscale on her phone.
- Built in 0.9.2 as well: a kids account already gets nothing from the parent's YouTube
  account (home feed, charts, YouTube playlists are empty; her playlists never sync) and
  can't change settings. Kids discovery and the filters come in 0.9.3, so **don't hand the
  phone over until 0.9.3**.

## 0.9.3: Kids accounts

### Kids discovery (instead of YouTube's home feed)

Built only from Dielify's own data, filtered by the parent's controls:

- **Your favourites / on repeat**: from her own plays.
- **Because you like X**: radio from her top songs and artists. The results are filtered.
- **Her mixes**: genre, decade and vibe mixes from her own library (same engine as now).
- **Picked by your parent**: artists and playlists Josh chooses, shown as a shelf.
- **New from your artists**: arrives with 0.9.4, filtered.
- **Discovery play**: on or off per the controls; results filtered.

### Parent controls (PC Settings > People > her name; parent profile only)

| Control | Options | Default |
|---|---|---|
| Explicit songs | block / allow | block |
| Clean versions | when blocked, look for the clean version of a song instead | on |
| Lyrics check | also block songs whose stored lyrics contain words on the list (catches songs YouTube doesn't mark) | on |
| New downloads | download straight away / wait for parent's OK | straight away |
| Download limit | songs per day | 50 |
| YouTube search | on / off (off = she can only use the household's songs) | on |
| Discovery play | on / off | on |
| Blocked artists and songs | parent's own list; she never sees them | empty |
| Listening hours | e.g. no music after 21:00 on school nights | off |
| Parent can see her stats | on / off | off |
| Remote control | parent's devices can control hers | off |

- The **filter** runs everywhere a child gets a song:
  - search;
  - radio;
  - discovery play;
  - the Household shelf;
  - shared playlists;
  - Jam;
  - Subsonic apps.
- **Approvals**: the parent gets a list (PC Downloads + a phone notification) and taps
  Allow or Deny.
- **Explicit data**: YouTube marks explicit songs in most search and album results. To
  check while building: which YouTube calls carry the mark (radio results may not). Where
  it's missing, Dielify looks the song up again before letting it through.

### Built in 0.9.3 (9 Nov), and what changed from the plan

- All controls above except "Remote control" (parent's devices controlling hers): moved to
  after 1.0 (the device hub is per person; joining two people's devices is its own job).
- Approvals are on the PC's Downloads page only (no phone notification yet).
- Quiet hours stop streaming from the PC (Dielify app, instant play); songs saved on her
  phone still play, and Symfonium / Subsonic apps aren't covered.
- Explicit marks: search, album and playlist results carry YouTube's mark; radio results
  don't, so those songs get one YouTube search each (remembered in yt_flags). The songs
  already on the PC are checked in the background (about 1,500 an hour) while a kids
  account blocks explicit songs; until a song is checked, a child doesn't get it.

## 0.9.5: Discovery (published 9 Nov)

- **New releases from your artists**: follow artists (or use your top 20 played). A daily
  check of their YouTube artist pages builds "New for you". Optional: download new
  albums automatically. Kids get this filtered.
- **Artist About pages**: bio and links (YouTube description, MusicBrainz). Also answers
  Symfonium's getArtistInfo2.
- **Time-of-day mix**: changes through the day, from what you play at each hour.
- **Leave out of my taste**: mark a playlist or song so it doesn't shape your recommendations.

## 0.9.6: Library power (published 9 Nov)

- **Smart playlists**: rule-based lists that keep themselves up to date. Rules can use
  genre, artist, decade, play count, last played, rating, added date and length. The PC
  has a rule builder; the phone shows the lists.
- **Search by lyrics**: a full-text index of stored lyrics; search "lyrics: ..." or a
  Lyrics tab.
- **Year in review**: a recap page per person (top songs, artists, genres, minutes,
  firsts). Any month, plus a December edition. A child's recap is hers only.

## 0.9.7: Sound + phone extras (0.9.7 and 0.9.8 combined, Josh 9 Nov; published 9 Nov)

No crossfade (Josh, 9 Nov: dropped, PC and phone).
- **Equaliser**: presets plus bass and treble on the phone (Android's equaliser on
  Media3's audio session) and the PC (Web Audio filters). Set per device.

- **Cast to speakers**: Google Cast from the phone to Nest speakers and Chromecasts
  (Media3 Cast). Streams from the PC over the home network. Checked on Josh's speakers.
- **Home-screen widget**: cover, title, play/pause/next; shows the active device too.

## 0.9.8: Together (published 9 Nov)

- **Shared household playlists**: lists more than one person can edit. A child sees only
  the songs her filter allows.
- **Blend**: a weekly mix from two people's tastes. Each person opts in; a child needs the
  parent's OK and the result is filtered.
- **Jam**: one shared queue, e.g. in the car. The host plays; others add songs from their
  phones. If a child is in the Jam, every song is filtered for her.

## 0.9.9: Beautification (Josh, 10 Nov: all 27 items) - published 10 Nov

Josh picked everything on the list (artwork, colour, PC, phone, motion, brand, words). Built in
stages; Josh sees PC screenshots after stage 2 before the phone work starts.

1. **Artwork and colour, on the PC server** (both apps use it):
   - every cover's main colours worked out once (Pillow) and sent with songs, albums, playlists;
   - playlist covers = 2x2 grid of their album covers; mixes, Blends, smart playlists get
     designed covers (colour block + big title); songs/albums without art get a generated one;
   - artist photos from YouTube Music (fetched once, kept on the PC).
2. **PC app**: design tokens (one accent, type scale, spacing, radii), the chosen font,
   side navigation with your playlists, big page headers with the cover's colour behind them,
   a full-window Now playing (cover-tinted, Up next beside it since lyrics went), a calmer player bar (rare
   buttons in one menu), Discover hero, Settings in sections, loading skeletons, page
   transitions, an animated "playing" marker in lists, shorter words.
   -> screenshots of every PC screen, before/after, for Josh.
3. **Phone app**: same tokens and font, Now playing redesign (cover colour, swipe for
   next/previous, swipe down to close), mini player with progress and swipe, Settings in
   sections, tighter top bars, cover-to-player animation, playing marker, the widget restyled,
   Material You or cover colours (Josh's choice).
4. **Brand**: new app icon and splash screen (Josh picks from options), installer and update
   screens to match.
5. **Words pass** on every screen, then publish.

Status (10 Nov): stages 1-5 built and pushed (phase-8), Josh approved the PC look, the phone look
and picked the **Wave D** icon. Josh's PC runs a dist\ build with it. Not done from the list: the
phone's cover-to-player animation (pages slide instead). Also in 0.9.9 (Josh, 10 Nov):
- **Lyrics removed entirely** (server, PC, phone; stored lyrics deleted). Kids "Check words" now
  checks titles only.
- **Discover cached**: YouTube's home feed and charts kept 10 minutes, refreshed in the background
  when older, last copy shown when YouTube fails.
- **People before background jobs**: background YouTube lookups wait until nobody's call is
  running or waiting; slow YouTube calls are logged.
- Inter font fix on the PC (it never loaded before).

Published 10 Nov (v0.9.9).

## 0.9.10: TV (Josh, 10 Nov)

A Google TV in the shed, on the same network as the PC. Decisions (Josh, 10 Nov): TV goes in before
1.0 (hardening moves to 0.9.11 so its checks cover the TV); signing in = a QR code on the TV that a
phone approves, and a **parent picks which person** the TV signs in as; the Android TV emulator
image was OK'd (Google TV, Android 16, x86_64; installed on E:).

- **One app for phone and TV**: the same APK opens TV screens on a TV (Compose for TV, D-pad focus,
  10-foot text, overscan margins, launcher banner) and shares everything underneath (server client,
  Media3 playback, song cache, remote control, updater, signing key).
- **Finding the PC**: the PC announces itself on the home network (mDNS / DNS-SD, `_dielify._tcp`);
  typing the address is the fallback.
- **QR sign-in** (the TV/YouTube "device code" pattern):
  1. TV -> PC `POST /api/pair/start {device_name}` (no sign-in): a long secret only the TV keeps +
     a short code (e.g. `KDW-7RT`), 10 minutes. Few pending at once, rate-limited.
  2. The TV shows a QR code holding only the short code (and the code in text).
  3. A signed-in phone scans it (Google's code scanner, no camera permission), sees "Sign in
     <TV name> (<address>)", a parent picks the person, Allow -> `POST /api/pair/approve`.
     The PC app can approve a typed code too (Settings > People & phones > Add a TV).
  4. The TV polls with its secret and collects its device token once. The TV is then listed with
     the phones and can be signed out there. The QR alone grants nothing.
- **TV screens**: Home (mixes, new releases, recently played), Library (cover grids), Search,
  Settings; full-screen Now playing in the cover's colours with Up next; slow-moving cover display
  when idle. No "keep on this phone".
- **Together**: the TV in every "Play on" list (phone as the remote), the TV as Jam host.
- **Install**: Developer options + Wireless debugging on the TV, then installed from the PC over
  Wi-Fi (adb). Updates: the same in-app updater as the phone.

Status (10 Nov): steps 1-4 done, running on Josh's TCL Google TV. **Published 10 Nov (v0.9.10).** Also fixed: phone Jam
songs were refused by the PC since 0.9.8 (missing "type").
Also (Josh, 10 Nov): phones and TVs get app updates from the PC first (the installer carries the
phone/TV app), GitHub only as the fallback: Josh's TV can't reach GitHub.
After 0.9.10 (Josh): the PC installs app updates on TVs over the network (adb), because a kids profile on
Josh's TV blocks it installing apps. Ships with the next release.

Steps: 1 pairing + announcing + PC code entry + phone scanner -> 2 TV app (find PC, sign in, Home /
Library / Search, playback, Now playing) -> 3 Play on / Jam / idle display -> 4 install on the TV,
Josh tests in the shed.

## 0.9.11: 1.0 hardening (published 10 Nov)

Still owed by Josh before 1.0: the car check of the new Android Auto layout, and confirming 0.9.1-0.9.11 on his devices.

**Kids controls, decided by Josh (10 Nov)**, to build in 0.9.11:
- **Each child gets their own tab in PC Settings** (next to Playback, People & phones...) holding all of their
  controls, instead of the Controls page reached from People & phones.
- Explicit songs: an allow / don't-allow **toggle** (default: don't allow). Clean versions: on.
- Check words (titles): **off by default** (was on).
- New downloads: straight away. Download limit: a number Josh sets per child (default 50). YouTube search: all of
  YouTube Music. Never-ending discovery: on. Jams: on.
- Quiet hours: set per child in their tab (default off). Blend: per child in their tab ("some kids are old
  enough, some aren't"; default off).
- Parent can see the child's stats: **on by default** (was off).
- Before 1.0: **control her devices** (a parent's phone / PC sees and controls what plays on a child's devices)
  and **quiet hours everywhere** (also in Subsonic apps like Symfonium). Not before 1.0: approvals on the
  parent's phone.
Status (10 Nov): all of the above built (not released).

Also owed from earlier releases: Josh hasn't yet confirmed on his devices most of 0.9.1-0.9.8
(kids account on his daughter's phone, Jam, Blend, cast, widget, equaliser, new releases).

- **Clean-PC install test** (Windows Sandbox): install, sign in, play offline, no
  terminal. Owed since Phase 4.
- **Android Auto test** in the car (Josh).
- **Security review** (done 10 Nov: docs/SECURITY-REVIEW-0.9.11.md, 2 fixes) of the multi-user and kids code (`/security-review` plus the
  cross-profile tests), and a check that the parent's YouTube login can't leak to a child
  device.
- **Restore drill** (done 10 Nov, passed: docs/RESTORE-DRILL-0.9.11.md; backups had been off): restore last night's backup onto a test copy.
  Follow-up (Josh, 10 Nov): **backups on by default** (built): the first start picks <music folder's parent>\Dielify-backups;
  picking a folder or Turn off is remembered (settings.backup_chosen), so off stays off.
- **Help pages** in the app for a non-technical person: first setup, adding a person, kids
  controls. Built 10 Nov (not released): Help in the PC side bar (ui/help.js: first setup, phone, away from home,
  add a person, kids controls, add a TV, play on another device, backups, troubleshooting).
- **First-start wizard** (Josh, 10 Nov, built, not released): a new install opens on it (no sign-in, no songs, not
  finished before): welcome -> your name (renames the empty "default" profile) -> YouTube sign-in -> music folder ->
  backups -> start with Windows / keep awake -> add a phone (password + install steps) or TV help -> done. Or
  **Restore from a backup**: pick the zip, Dielify restarts itself with --restore (restores before the server opens the
  database), then shows what came back (people, songs, files found, which sign-ins need redoing, music folder picker).
  Help > Run the setup again. Josh tried the dist\ installer build (10 Nov): "everything looks good".
- **Phones learn the PC's addresses** (built 10 Nov, not released): /api/me gives every address the PC listens on
  (server.LISTENING, home network first); the phone keeps any it doesn't know (Server.learnAddresses, after sign-in
  and whenever it finds the PC), so a phone signed in at home gets the Tailscale address without signing in again.
  Checked on the emulator. Works once both the PC and the phone run this version.
- **Log check** (10 Nov, Josh's real server.log, read-only; built, not released):
  - YouTube's empty answers (JSONDecodeError) are now asked again for song, video, album lookups and search, not
    only the home feed. Before, a song looked up during one became a plain video: "Singles", no album, track number
    or year (33 songs on 9 Nov, ~22 still like that). `details.py` repairs those (and songs whose album lookup failed): each song with no year
    and no track number is looked up once more at quiet moments (10 min after start, then every 6 h until done);
    with an album now, tags + cover are rewritten and the file moves to its album folder, same track id (plays,
    playlists, ratings kept). Real music videos stay; each song checked once (table details_checked).
  - Instant play asks yt-dlp again when "Requested format is not available" (a 403 inside yt-dlp; downloads already
    recovered on their retry, instant play gave a 502 after 35 s).
  - Windows' "connection forcibly closed" asyncio errors (63, harmless: phones dropping connections) are left out
    of the log. The yt-dlp "Unable to download API page: 403" warnings are harmless (downloads finished).
- **Slimmer FFmpeg** (done 10 Nov, Josh's OK): FFmpeg 9.0.1 essentials (gyan.dev zip, SHA-256 = winget's) in
  E:\Legit\Code\dielify-build-toolsfmpeg, used by packaging/build.py. ffmpeg.exe 228 -> 103 MB; installer 127 -> 95 MB.
  Checked: all 214 tests with it, a real Opus and AAC remux, ebur128 filter present.

## 0.9.12: TV update fixes (published 11 Nov)

- TVs on a cable (no adb over Ethernet) update themselves when the PC asks; TVs report their app version.
- TV update screen: Allow updates button when the TV hasn't let Dielify install apps yet; says so when installs are
  switched off for the whole TV.
- Next: 1.0.0.

## 0.9.13: Playlists from a link (published 12 Nov)

- Playlists from a link (Josh, 12 Nov): Spotify or YouTube playlist / album link -> a Dielify playlist (PC "From a
  link", phone "Link" button and Share > Dielify). Spotify: first 100 songs.
- TV update screen: re-checks the PC when Settings opens; explains a greyed-out install switch.

## 0.9.14: Artist pages, Premium lapse, Notifications (published 21 Nov)

- Android Auto: shuffle and repeat buttons.
- YouTube Music Premium lapse: downloads carry on at standard quality, a notice says so, better copies are never
  replaced by worse ones, and full-quality copies replace the lower ones when Premium is back.
- Notifications section (PC side bar, phone top-bar bell).
- Downloads: Clear failed.
- Artist pages for YouTube Music artists (phone, TV, PC): top songs, radio, never play, follow, albums, fans also like.

## 0.9.15: Shuffle and repeat on the PC (published 29 Nov)

- PC player bar: Shuffle and Repeat buttons (also control the phone / PC the music is playing on).

## 0.9.16: Keeps working by itself (Josh, 29 Nov; published 29 Nov)

On 25 Nov YouTube changed its player: every song that wasn't downloaded failed to play (shown on the phone as
connection trouble), and the download queue had already stopped on 22 Nov. Josh: "Yt-dlp updating shouldn't mean
I need you to rebuild dielify."
- yt-dlp 2026.11.23 built in (fixes YouTube's change; checked with Josh's real sign-in: Premium format 774).
- The PC updates yt-dlp, its challenge solver, ytmusicapi and Deno by itself from PyPI: fingerprint checked,
  tested on the PC's own sign-in in a separate process, used only if YouTube works, switched while running
  (no restart). Daily, hourly while YouTube is broken; releases at least a day old (3 hours while broken).
  Go back to the previous or the built-in versions; two failed starts in a row go back by themselves.
- Settings > Maintenance: Dielify updates, the YouTube parts (versions, Check now / Update now / Test YouTube
  now / Go back / Use built-in, update by itself on/off), Health (download queue, failed downloads + Try them
  again, sign-in, Premium, music drive space, logs, Restart Dielify).
- YouTube breaking is recognised: downloads wait instead of failing one by one, a notice tells the parents, and
  the queue resumes by itself once a fixed version passes the test.
- The download queue can't stop any more (an error with one song stopped it for a week); a watchdog starts it
  again if it ever does; thread crashes are logged; logs keep about two weeks (was 4 days).
- Phone: when the PC can't send a song, the phone plays the next one instead of looking for the PC again.
- Safe switching (double-checked 29 Nov): a new version must pass every check the current one passes (search,
  home, charts, radio, album, artist, your playlists, audio, a real download); the switch waits until nothing is
  downloading; versions gone back from aren't taken again; a newer Dielify's built-in versions beat older
  downloads; by itself only within ytmusicapi 1.12.x and Deno 2.x.

## 0.9.17: Code review + hardening (Josh, 29 Nov; published 29 Nov)

- Full review, docs/CODE-REVIEW-0.9.17.md. A scan never wipes the library when the music drive isn't ready;
  "Cancel all" downloads on PC and phone (cancelled songs aren't re-queued by playlist sync); Pillow 13 security
  fixes; valid keys never locked out; background jobs and settings survive errors; faster database access.

## 0.9.18: Play button, phone sign-in lockout, phone tests (published 29 Nov)

- YouTube playlist / album pages: the round button plays everything (it was a hidden "Download missing"); Shuffle.
- A phone whose login was removed no longer locks its address out of signing in again.
- Phone app: Guava security fix; automatic tests (contract with the PC, logic, emulator flows) and a library
  vulnerability check before every release.

## 0.9.19: Feature parity (Josh, 29 Nov; published 29 Nov)

- PC: media keys and Windows' media controls, tray controls, keyboard shortcuts, pick up where you left off,
  go to album / artist from what's playing.
- Phone: pick up where you left off (also from headphones / the car with the app closed), go to album / artist,
  make and change smart playlists, parents allow kids' downloads. TV: go to album / artist. Car: thumbs.
- Everyone: a Liked songs playlist of their thumbs-up songs. Details: docs/PARITY-1.0.md.

## 1.0.0 (published 30 Nov)

Version 1.0.0 (phone version code 10000, after 0.9.19's 919), a README for people who use Dielify (the build guide
moved to docs/DEVELOPING.md), release notes in docs/RELEASE-NOTES-1.0.md. Still open: a first install on a PC that
never had Dielify (Windows Sandbox). `main` on GitHub now holds the 1.0 code.

## 1.1: Podcasts (Josh, 29 Nov; decided 30 Nov)

Found 29 Nov: ytmusicapi (1.12.3) already reads YouTube Music podcasts: search shows and episodes, a show with its
episodes (get_podcast), one episode (get_episode), your subscribed shows (get_library_podcasts), Episodes for later
(get_saved_episodes) and new episodes from your shows (get_episodes_playlist "RDPN"). Episodes are videos, so
yt-dlp downloads their audio like songs (checked live: Conan O'Brien Needs A Friend, 20 episodes).

Planned, in steps (each one usable on its own):
1. (**published as 1.0.1, 30 Nov**) **Shows and episodes on the PC**: search podcasts, show pages, subscribe, your shows synced with YouTube Music,
   play an episode at once (streamed through the PC), download episodes. Episodes kept apart from music:
   <music folder>/<person>/Podcasts/<show>/ ; never in music stats, mixes, recaps, Liked songs or discovery.
2. (**published 30 Nov in 1.0.2**) **Listening that suits podcasts**: remembers where you stopped in every episode (on every device), played /
   new marks, speed (0.75x-2x), skip 15 s back / 30 s forward, sleep timer "end of episode", Up next mixes
   episodes and songs.
3. (**published 30 Nov in 1.0.2**) **New episodes by themselves**: new episodes of your shows download automatically (how many: decision), old
   played ones are cleaned up (decision), a "New episodes" shelf and a notification.
4. (**published 30 Nov in 1.0.2**) **Phone, TV, car**: Podcasts in the phone app (incl. keep on phone for offline, skip silence), a Podcasts row on
   the TV, a Podcasts tab in Android Auto, Subsonic podcast calls (Symfonium shows podcasts too).
5. (**published 30 Nov in 1.0.2**) **Kids and the household**: what kids accounts may hear (decision); a household's subscriptions stay per person.
6. (**published 30 Nov in 1.0.2**) **Podcasts that aren't on YouTube Music**: add a show by its RSS link (PC
   Podcasts > RSS link, phone Podcasts > RSS button, Subsonic createPodcastChannel); episodes are the show's own
   audio files, streamed or downloaded straight from the show's host. RSS follows stay in Dielify (YouTube Music
   doesn't know them). The feed's explicit mark counts for kids accounts. Only public internet addresses.

Josh's decisions (30 Nov):
- **Source**: YouTube Music **and** RSS links (step 6 is in).
- **New episodes**: the newest **3 per show** download by themselves; played ones are removed after **7 days**.
- **Kids**: **the same rules as music** (they can find and play podcasts; explicit and word filters apply).
- **Releases**: **step by step** (1.0.1, 1.0.2, ... as each step is ready), 1.1.0 when complete.
- Not asked, assumed like playlists: subscriptions sync both ways with YouTube Music (change if Josh says).

## 1.2: Audiobooks (Josh, 30 Nov)

Found 30 Nov: YouTube has no audiobook store yet. Reports from October 2026 say one may come to Premium in 2027.
YouTube Music does list some releases as "Audiobook" (MUSIC_PAGE_TYPE_AUDIOBOOK, mostly public-domain classics
and small publishers; checked live: Sherlock Holmes yes, Harry Potter only soundtracks). Audible, Libby and Spotify
books are copy-protected, so Dielify can't use them.

Josh's decisions (30 Nov):
- **Source**: **your own files** (no copy protection: .m4b / .m4a / .mp3 / .opus / .flac, e.g. bought from
  Libro.fm or Downpour, or from CDs), plus **an import**: drag files onto Dielify or pick them, and they're added
  to the audiobook library. Not now: LibriVox, YouTube Music audiobooks.
- **Listening**: your place in every book on every device, chapters, **bookmarks**, a **finished shelf + stats**.
- **Kids**: the same rules as music.
- **Releases**: step by step, 1.2.0 when complete.

Planned, in steps (each usable on its own). Compared with Audiobookshelf in docs/AUDIOBOOKS-PARITY.md (30 Nov):
1. (**published 30 Nov as 1.0.3**) **Books on the PC**:
   - **Folder**: a folder of its own, never inside the music folder ("Dielify Audiobooks" beside it, changeable in
     Settings), laid out like Audiobookshelf's: Author/Series/Book or Author/Book. Folder names may carry the series
     number, year, {narrator} and [ASIN]; Disc / CD subfolders.
   - **Scan**: a book is one .m4b / .m4a with chapters, an .mp3 with chapter marks, or a folder of files. Details
     come from the database, then OPF, desc.txt / reader.txt, tags, folder names. The cover comes from the folder or
     the file.
   - **Import** (Josh 30 Nov): drag files or folders onto the PC window, or "Add a book". A parent's import ends with
     **"Who is this for?"**: a tick box for every person in the household (parents and kids); the book goes on the
     ticked people's shelves (changeable later on the book page). **Kids can import too, into their own library only**
     (no "Who is this for?"; parents can see and remove it; the kid's rules still apply when listening).
   - **Matching**: Audible (AU store first, then US) + Audnexus, iTunes, Open Library. Scored by length, title and
     author. Taken by itself only when clearly right; otherwise "Needs a match" and **a match screen that lists every
     result to pick from**, with search again, paste an ASIN / ISBN, choose fields, and undo. Chapters looked up for
     books without them.
   - **Series** (Josh 30 Nov): series pages in book order, a Play button for each book and **Play series** (from the
     first unfinished book at your place, then on through the rest; works on every device and in Play on).
   - **Book page and listening**: edit details; Books in the side bar; Continue listening and Recently added;
     chapters; your place on every device; speed; skip 15 / 30; a sleep timer to the end of a chapter; mark
     finished; search.
2. (**published 30 Nov in 1.0.4**) **Browsing, bookmarks, stats** (PC; phones in step 3): Continue series, authors (photo + bio),
   narrators, genres / tags, filters and sorting, collections; bookmarks with a note; a Finished shelf; listening stats
   (total, per book, per day / weekday, sessions), kept apart from music stats, recaps and mixes.
3. (**published 30 Nov in 1.0.5**) **Phone, TV, car, Subsonic** (Josh 30 Nov: Books tab in place of Downloads, which
   moved to a ☰ menu; car tabs Home, Music, Books, Podcasts): a Books tab on the phone (incl. importing from the phone and keeping a book for
   offline), books on the TV, Android Auto, phone cast, Subsonic apps (books as their own library).
4. (**published 30 Nov in 1.0.5**) **Kids and the household**: kids see only books shared with them, under the same rules as music (explicit from
   the provider's mark, blocked authors, word check, quiet hours). One shared folder; each person has their own
   place, bookmarks and finished shelf.
Built after 1.0.7 (Josh, 1 Dec): **live folder watching** (songs and books put in their folders show up within
seconds; music also scanned at start).
Built 1 Dec (Josh: "build in the not built stuff"): reorder / turn off a book's files, a chapter editor, edit many
books at once, write details into the files, merge into one .m4b (PC); TV Podcasts and Books pages; search everywhere
finds podcasts and books; one Stats page (Music / Podcasts / Books); Episodes for later. Also the same five places on
every device (Home · Music · Podcasts · Books · Search).
Was later (not 1.2): reorder / turn off a book's files, edit many books at once, write details
into the files, merge into one .m4b, a chapter editor.
Not doing: e-books / comics, RSS feeds and public share links (Dielify is never on the internet), Google Books (needs
a key), several libraries.

Rules every step keeps (docs/RULES-CHECK-1.1.md): books are never music (no plays, thumbs, playlists, Jams,
discovery); a book moved to another device ("Play on") stays a book and starts at your place.

Still to decide (asked when the step comes up):
- ~~Who may import~~: decided 30 Nov: everyone; parents tick who each book is for; kids import into their own
  library only.
- Android Auto shows at most 4 tabs (now Home, Library, Playlists, Podcasts): Books replaces one, or Podcasts
  becomes "Podcasts & books". (step 3)
- Version numbers: 1.1.0 is waiting for Josh to try podcasts (1.0.2). Book steps go out as 1.1.x after that, then
  1.2.0.

## After 1.2: finishing touches (Josh, 1 Dec; planned, not built)

Everything left over from earlier plans, except editing audiobooks on the phone or TV (that stays PC only). One
release at a time, as always. The version numbers carry on from 1.0.10 until 1.1.0 / 1.2.0 come out after the try-out
(docs/TRYOUT-1.1-1.2.md).

**1.0.11: small gaps** (published in 1.0.14)
1. **Phone: choose how much to keep from streaming.** Settings > "Kept from streaming": 250 MB / 500 MB (as now) /
   1 GB / 2 GB / 5 GB. The cache's size is fixed when the cache is set up, so a new size takes effect the next time
   playback stops, or the next time the app starts. A smaller size drops the songs played longest ago. Songs kept on the phone
   on purpose aren't affected.
2. **TV: Stats page** with Music / Podcasts / Books, the same as the phone's (`/api/stats`, `/api/podcasts/stats`,
   `/api/books/stats`), sized for the remote.
3. **TV: Downloads page** with Now / Waiting / Finished, Move up, Cancel, Cancel all, Clear finished, and for parents
   Allow / No on a kid's requests.
4. **TV reconnects at once after signing in.** RemoteClient starts its wait again from 1 s when the sign-in changes
   or the network comes back (it can be stuck at up to 60 s today).
5. **Remove the unused "cache limit" setting from the PC** (Josh: drop it). It goes from settings, the API and the
   screens. Older settings files that still have it load fine.

**1.0.12: put a playlist in your own order** (published in 1.0.14)
- Drag songs on a playlist page on the PC, and with a drag handle on the phone (like Up next). TV: no editing.
- Server: move an entry before another one. Dielify-only playlists just change their order. On synced playlists the
  move goes to YouTube Music too (ytmusicapi `edit_playlist(moveItem=...)`) and waits in playlist_ops when YouTube
  can't be reached, like other edits. The next sync then keeps YouTube's order.
- Read-only lists can't be reordered: smart playlists, Dielify mixes, Blend and Liked Music. On shared playlists
  anyone in the household can move songs. Kids can reorder only their own lists.

**1.0.13: phone stays reachable** (published in 1.0.14; Android 17 limits it: see CLAUDE.md)
- A phone setting, "Stay reachable for your other devices", keeps the remote-control connection open while the phone
  isn't playing. Then the PC can start music on the phone at any time (today that works only while playing or soon after a pause).
  It shows a small ongoing notification and asks for battery use to be Unrestricted. Off by default.
- First check on your Pixel (Android 17) which kind of background service Android allows for this, and how long the
  connection really lasts in Doze. Promise times only after that.

**1.0.14: who can reach the PC** (published in 1.0.14)
- PC Settings: **"Who can connect"** = Home network + Tailscale (as now) / Tailscale only / Home network only (the
  `server_bind` setting exists; this adds the screen). It warns that TVs and your daughter's phone use the home network.
- **Phone logins from the command line**: `dielify-cli server device list` / `revoke` (PC Settings already does
  this; the command is for when the window won't open).
- **Rate limits per device** on the heavy YouTube calls (search, instant play lookups, download requests), e.g. 60 a
  minute, with a plain "Slow down" answer. Wrong passwords are already locked out (10 per 15 min).

**1.0.15: tidy-up + review** (Josh, 1 Dec; released as **1.1.0** with podcasts and audiobooks): a code review of everything since 1.0.0 and its fixes
(see CLAUDE.md), and a refused phone now says why instead of "can't reach your PC".

**Checks (no new features; fixes only if something turns up)**
- **Fresh install on a clean PC** in Windows Sandbox. You turn Windows Sandbox on once: Windows Features, admin,
  restart. I write a sandbox file that shows dist\ read-only; you install, go through the wizard and play.
- **Android Auto**: Google's Desktop Head Unit on this PC, connected to your phone over USB (Android Auto developer
  settings > Start head unit server). I check the four tabs, shuffle / repeat, thumbs, a book and an episode, then you
  try it in the car.
- **Cast to a speaker**: you cast one of your own songs and one YouTube song. If the YouTube song won't play, the
  file type Dielify tells the speaker gets fixed.
- **The old "DPAPI decrypt failed (error 13)" warning** is gone from your real server.log (read-only, from a
  terminal tab).
- **The try-out checklist**, then 1.1.0 + 1.2.0.

**Housekeeping (with your OK)**: list the old copies of Dielify data hidden under
`%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local\Dielify*` (Claude's shell left them there; the real app never
used them) with their sizes, then delete them.

**Not doing (Josh, 1 Dec):** editing audiobooks on the phone or TV, Wake-on-LAN, a PC cache limit (the music
is permanent), two downloads at a time (one at a time stays), Spotify links past 100 songs (no Spotify developer
app).

## After 1.1 (Josh, 1 Dec: picked from seven ideas)

**1.1.1: fixes + voice play** (published 1 Dec)
- **Songs YouTube re-issued under new ids** (Josh: GTA VI's deluxe album showed none of its songs as downloaded and
  played them slowly): matched to the PC's copy by title, lead artist and length; the new id is remembered
  (video_aliases). Songs on a YouTube album page carry the album's cover (they had none).
- **"Hey Google, play ... on Dielify" on the phone** (Josh: "shouldn't this already work? make it happen"): albums,
  artists, playlists, liked songs, podcasts, audiobooks, songs; plain "music" carries on. Needs a check on Josh's Pixel
  with Gemini / Google Assistant (the emulator can only send what Google would send).

**Next, one release each:**
1. **Live radio** (Josh: "next", 1 Dec; published as 1.1.2): stations from radio-browser.info (free, no account),
   played through the PC (Icecast streams relayed with their song names taken out; HLS stations such as ABC's triple j
   joined into one AAC stream by FFmpeg, nothing re-encoded), hearts = your stations, recently played, popular near you
   (Windows' region), genres, search; the song on air (stream titles, or ABC's plays API for ABC stations); "Save the
   song on air" (YouTube Music match, downloaded like any song). PC: Music > Radio, Home shelf, search, LIVE player bar.
   Phone: Music > Radio, Home shelf, search, LIVE Now playing. Car: Music > Radio. TV: Home row + Music > Radio. Subsonic
   apps get your stations. Kids: only stations a parent allows (Settings > the child's tab > Radio), never in quiet
   hours. Radio is never counted as music plays and never kept in the phone's song cache.
2. **Music videos, streamed, never saved** (Josh; "next", 1 Dec; published as 1.1.3): "Watch the video" on Now playing
   (PC: More menu; phone; TV), "Watch the videos" on YouTube albums / playlists (each song's official video in turn,
   songs without one skipped), "Music videos" in search everywhere. A song's video = YouTube Music's own song/video
   link when signed in, else an official video (OMV) by the same artist with the same title, closest in length (no
   remix, live or fan uploads). Picture (H.264 up to 1080p) and sound (AAC) relayed separately with seeking; phones
   and TVs play them together; the PC window gets them joined by FFmpeg (copied, a seek restarts it). The music pauses
   while a video plays. Kids: same rules as songs, never in quiet hours. Nothing is downloaded.
3. ~~Alarm + bedtime~~: **skipped (Josh, 1 Dec: "skip alarms, not practical")**, after finding that Google's Clock
   takes music alarms only from YouTube Music, Spotify, Pandora and Calm (single files via "Add new"). Don't build
   alarms. Kids' bedtime (part of the same idea) not asked about separately.

**Not doing (Josh, 1 Dec):** tempo / workout mixes, Dielify in any browser over Tailscale, **scrobbling (ever)**.

## 1.1.6: audiobooks you can trust (Josh, 2 Dec; published 2 Dec)

- Adding a folder with other files in it: those files are left out, never an error.
- A dropped folder holding several books keeps its layout; a series sharing one album tag isn't "editions".
- Matching rebuilt: Audible's catalogue first, every part compared (title, author, length, narrators, series), a
  review screen, "It's right", and Settings > Audiobooks > Rebuild.
- **Matching never depends on where a book sits in the folders** (Josh: "That is not a thing"): folder names are
  only guesses, never held against a result; every name a book has is tried. A book Dielify can't find is asked
  about (another title / author or a link, and it looks again), never dropped (Josh: "Don't just abandon it"). Checked on a copy of Josh's library: the same 247 matches with every folder path hidden.

## 1.1.7: series as one, your place kept (Josh, 2-3 Dec; published 4 Dec)

- Re-released books (Audible's Old Man's War) no longer split or pad a series; parents can merge two series by hand.
- The phone keeps your place in a book (and an episode) when you move to something else part way through; before, a
  book could be marked finished.
- Continue series and Play series start at the book you're up to: part way through, else after the last you finished.

## 1.1.8: recordings no shop sells (Josh, 4 Dec; published 4 Dec)

- **Recordings no shop sells** (Josh, 4 Dec: Focus on the Family's Narnia radio dramas): when no result is your
  recording but one is surely the same book (title and author right, series number not different), Dielify takes the
  book's details (title, author, series, description, genres) and keeps your recording's narrators, length, chapters
  and cover. Done by itself; shown in the review as "Same book, another recording". Books kept with their files'
  details because nothing was found are tried once more. Trial on a copy of Josh's library: all 8 (Narnia 1-7 as The
  Chronicles of Narnia, The Folk of the Faraway Tree) matched.

## Not on the road to 1.0

Lyrics (removed in 0.9.9, Josh). Hi-res audio (YouTube's limit is ~256k), an AI DJ voice, karaoke voice removal,
audiobooks, a second PC / second household.

## Still to decide

- ~~Where the child uses Dielify~~: her phone, at home (Josh, 9 Nov).
- ~~The defaults in the parent controls table above~~: decided 10 Nov, see 0.9.11.

## 1.1.9: fixes (Josh, 6 Dec; published 6 Dec)

- YouTube Music lookups retry on a connection YouTube dropped (TV: "Loading the mix failed ... 10054"; the queue's
  sign-in check paused downloads 5 min each time, ~50 times since 4 Dec).
- TV updates: the update screen explains a second (work) profile's copy of Dielify in Install unknown apps; the PC
  lets every TV it reaches over adb install its own updates.
