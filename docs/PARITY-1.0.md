# Feature parity before 1.0 (29 Nov 2026)

Josh: "I shouldn't have had to get shuffle and repeat on PC." A full pass over the PC app, the phone app, the TV
app and Android Auto: every server feature each one uses (compared against docs/openapi.json), and every player /
screen feature checked in the code.

## Already the same everywhere it matters

Player: play/pause/next/previous/seek, shuffle, repeat (off / all / one), volume, thumbs up/down, never play,
Up next (view, jump, reorder, remove, clear, play next, add to queue), sleep timer, equaliser, even out volume,
Now playing view, add to playlist from the player, play on another device.
Discover: time-of-day mix, made for you, new for you, more like your top songs, YouTube home + charts, never-ending
discovery, song radio, YouTube search (songs, albums, artists, playlists, videos), YouTube artist pages, follow,
artist About, leave out of my taste.
Library: albums, artists, playlists, recent, household, search, star, remove from library.
Playlists: create, rename, delete, YouTube sync, from a link, share with the household, Blend.
Together: Jam, Blend, shared playlists. Also: downloads (next, move up, cancel, Cancel all, clear finished /
failed), notifications, stats, recaps, ratings list with Unban.

## Gaps

| # | Gap | Where it's missing | Has it |
|---|---|---|---|
| 1 | **Media keys and the system media controls**: keyboard play/pause/next keys, headphone buttons, Windows' media overlay (song, cover, controls) | PC | Phone (lock screen, notification, headset), TV (remote), car |
| 2 | **Pick up where you left off**: after closing and reopening the app the queue and position are gone; on the phone, a headset / car "play" with the app closed starts nothing | PC, phone | (nowhere) |
| 3 | **Go to the album / artist of the song that's playing** (player bar, Now playing) | PC, phone, TV | (nowhere) |
| 4 | **Smart playlists: create and change the rules** | Phone (shows "change the rules on the PC") | PC |
| 5 | **Allow / refuse a child's download request** | Phone (parents) | PC |
| 6 | **Thumbs up / down in the car** | Android Auto | Phone, PC, TV |
| 7 | **Liked songs**: a list of your thumbs-up songs to open and play | PC, phone, TV | (only in Settings > Ratings and Keep on phone) |
| 8 | **Tray menu controls** (play/pause, next, what's playing) | PC | (the phone has its notification) |
| 9 | **Keyboard shortcuts** beyond Space (seek, next/previous, volume, search) | PC | n/a |

TV: it leaves out managing things (downloads, playlists editing, stats, sleep timer, settings beyond updates) on
purpose: it's a remote-controlled screen for playing. It has shuffle, repeat, Up next, Jam, Play here, search,
library, playlists and YouTube artist pages.

## Not gaps (one device only, on purpose)

- PC only: music folder, profiles, people and kids controls, phone logins, YouTube sign-in, backups, Maintenance,
  TV updates (the PC is the place that owns the music and the accounts).
- Phone only: keep on this phone (offline), cast to speakers (needs Google's Cast library, which the PC window
  can't use; the PC can send music to a phone or TV with Play on), home-screen widget, sign a TV in with the camera.
- Removed on purpose everywhere: lyrics, crossfade, "From around the web".

## Built (29 Nov, not released yet)

All 9 gaps, Josh: "Build all 9".

| # | What was built | Checked |
|---|---|---|
| 1 | PC: navigator.mediaSession (song, artist, cover, play/pause, next, previous, seek) for Windows' media overlay and media keys; WebView2 started with HardwareMediaKeyHandling. Follows whichever device is playing. | Browser: metadata, state and actions. Not yet: real keys in the installed app (Josh) |
| 2 | PC: the list and place are saved and come back paused after a restart (nothing loads until Play). Phone: the same (LastSession), plus resume from a headset / car / system "play" while the app isn't running (onPlaybackResumption + MediaButtonReceiver). A list that played to the end restarts that song. | Browser (24 s -> resumed at 24 s); emulator (restored; headset play with the app closed -> PLAYING) |
| 3 | Go to album / artist: PC player bar (click title / artist) and Now playing; phone Now playing (tap, or the buttons); TV Now playing buttons. Library first (songs now carry album_id / artist_id), else YouTube Music. | Browser (library + YouTube songs); emulator (Go to album) |
| 4 | Phone: make smart playlists and change their rules (SmartEditorDialog). | Emulator |
| 5 | Phone: parents allow / refuse kids' download requests (Downloads > Waiting for your OK; GET/POST /api/approvals, own household's kids only). | Tests + emulator |
| 6 | Android Auto / system controls: thumbs up (again = undo) and thumbs down (also skips). | Emulator: published as custom actions. Not yet: a car |
| 7 | Liked songs: everyone gets a smart playlist of their thumbs-up songs, first in Playlists on every device (incl. the car's Playlists tab). Deleting it is remembered. | Tests |
| 8 | PC tray: the song, Play/Pause, Next, Previous; the tray tooltip shows the song. | Menu built and checked without showing it |
| 9 | PC keyboard shortcuts (Help > Keyboard shortcuts): Space, Ctrl+arrows, Shift+arrows, Ctrl+S / R / L / Q / P, /. | Browser |
