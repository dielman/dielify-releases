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
