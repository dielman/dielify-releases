# Dielify 1.0

Three weeks from the first downloaded song (7 Nov 2026) to 1.0: a PC app, a phone and TV app, Android Auto,
a household with kids accounts, and an app that keeps itself working.

## What's in 1.0

**On the PC** (Windows, installer with automatic updates)
- Sign in to YouTube Music once; downloads at Premium quality (about 256 kbps Opus), never re-encoded, with
  full tags and cover art, into your own music folder.
- Play anything at once (streamed through the PC, downloaded in the background), or from the library.
- Discover: YouTube Music home and charts, a mix for this time of day, weekly mixes by genre and vibe, new
  releases from artists you follow and play, never-ending discovery, song radio, artist pages.
- Library, playlists (two-way sync with YouTube Music, from Spotify / YouTube links, smart playlists, Liked
  songs), stats and recaps.
- Player: shuffle, repeat, Up next, sleep timer, equaliser, even-out volume, thumbs and "never play",
  Windows' media keys and controls, tray controls, keyboard shortcuts, picks up where you left off.
- Settings > Maintenance: updates, the YouTube parts (updated by Dielify itself and tested before use), and
  the health of downloads, sign-in, Premium, disk space and logs. Daily backups, restore from the first-start
  wizard.

**On phones** (Android app) the same listening, discovery and library, plus: keep songs on the phone for
offline (automatically for playlists, liked and top songs), a cache that keeps playing through dead zones,
cast to speakers, a home-screen widget, sign a TV in with the camera, resume from headphones or the car.

**On TVs** (the same app, a TV layout for the remote) and **in the car** (Android Auto: browse, search,
voice, shuffle, repeat, thumbs).

**Together**: one music folder, a library per person; kids accounts with parent controls (explicit songs,
words, approvals, daily limits, quiet hours), parents control their kids' devices; shared playlists, Blend
and Jam. Play on any device and control it from any other.

**Private by design**: nothing is open to the internet. Phones reach the PC at home or through Tailscale.

## Before you give it to someone else

- A first install on a PC that has never had Dielify (or Python) hasn't been done since Phase 4.
  Try it once (Windows Sandbox works) before giving Dielify to another household.
- Windows warns about an unknown publisher (no paid code-signing certificate).
- Each household needs its own YouTube Music Premium account.

## Not in 1.0

Lyrics (removed), crossfade, podcasts (planned for 1.1), an iPhone app (a Subsonic app works instead).

## Updating

Installed copies update themselves (PC within a day, or Settings > About > Check for updates; phones and TVs
from the PC). Version numbers: 1.0.0 follows 0.9.19.
