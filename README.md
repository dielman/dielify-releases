# Dielify

Your own music service, running on your Windows PC. Dielify signs in to YouTube Music (Premium),
downloads the songs you want into your own music folder (full tags and cover art, no re-encoding),
and plays them on the PC, on Android phones, on Android / Google TVs and in the car with Android Auto.
At home over Wi-Fi, away from home over Tailscale, and offline from the phone.

Nothing is exposed to the internet: phones reach the PC on your home network or through Tailscale only.

## What it does

- **Listen**: play anything on YouTube Music straight away (streamed through the PC, downloaded in the
  background) or from your library. Shuffle, repeat, Up next, sleep timer, equaliser, even-out volume,
  thumbs up / down and "never play". Picks up where you left off.
- **Discover**: your YouTube Music home and charts, a mix for this time of day, weekly Dielify mixes
  by genre and vibe, new releases from artists you follow and play, never-ending discovery, song radio,
  YouTube Music artist pages.
- **Library**: albums, artists, playlists (synced both ways with YouTube Music, or from a Spotify /
  YouTube link), smart playlists, Liked songs, stats and yearly / monthly recaps.
- **Together**: a household with its own libraries on one music folder; kids accounts with parent
  controls; shared playlists, Blend and Jam.
- **Everywhere**: play on any device and control it from any other (like Spotify Connect), cast to
  speakers from the phone, keep songs on the phone for offline, a home-screen widget, Windows' media
  keys and media controls, Android Auto.
- **Looks after itself**: updates itself (PC, phone, TV), keeps its YouTube parts working when YouTube
  changes, daily backups, Settings > Maintenance to see how it's doing.

## Get it

1. On the PC: download `Dielify-setup-<version>.exe` from the
   [latest release](https://github.com/dielman/dielify-releases/releases/latest) and run it.
   Windows may warn that the publisher is unknown (Dielify isn't code-signed): choose More info > Run anyway.
2. Dielify opens a short setup: sign in to YouTube Music, pick the music folder, turn on backups.
3. Phones and TVs: in Dielify on the PC, open Help > "Put Dielify on a phone" (or "Add a TV").
4. Away from home: install [Tailscale](https://tailscale.com) on the PC and the phone (Help > "Listen away from home").

You need Windows 11 (Windows 10 should work but hasn't been tested), a YouTube Music Premium account (without Premium the sound quality is lower),
and Android 10 or later for the phone / TV app. iPhones can use a Subsonic app (Dielify speaks the
Subsonic API too).

## Help

The Help pages inside the PC app explain every step in plain words. Problems: Settings > Maintenance shows
what's working; Settings > About shows where the data and log files are.

## More

- [Release notes for 1.0](docs/RELEASE-NOTES-1.0.md) and the [roadmap](docs/ROADMAP.md)
- [Security review](docs/SECURITY-REVIEW-0.9.11.md), [code review](docs/CODE-REVIEW-0.9.17.md),
  [feature parity](docs/PARITY-1.0.md)
- [Developing Dielify](docs/DEVELOPING.md) (building, testing, the phase-by-phase guide) and
  [`CLAUDE.md`](CLAUDE.md) (decisions and architecture)

Dielify is a personal project for one household. You are responsible for using it within YouTube's terms
and with an active YouTube Music Premium subscription.
