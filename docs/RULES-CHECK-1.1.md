# Core rules check (30 Nov 2026, after podcasts steps 1-6)

Josh: "Do a full check of features, make sure core rules such as controlling where things play are functional."
The rules every feature must follow, checked against everything built since the 1.0 parity pass (docs/PARITY-1.0.md),
mostly podcasts. ✓ = checked and working, **Fixed** = was broken, fixed here.

## 1. Things play where you choose (Spotify Connect style)

| Check | Result |
|---|---|
| Every PC way of starting playback goes to the active device: lists, Play next / Add to queue, jump, radio, never-ending discovery, keyboard / tray / Windows media keys, restore after restart | ✓ (code: playList / setQueue / control / dielifyControl all check `elsewhere()`) |
| Phone, TV, widget, Android Auto all go through the media session, whose player is swapped for the other device while one is active | ✓ |
| A podcast episode sent to another device (Play on, Move my music, tapping one while the PC is active) | **Fixed.** The hub dropped the "episode" mark, so the other device would play it as a YouTube song: counted as a music play, place not saved, RSS episodes wouldn't play at all. Now kept by remote.py and read by both apps. |
| An episode sent from the PC to another device starts where you stopped it | **Fixed** (it started from 0). |
| Skip 15 / 30 on the PC while an episode plays on the active device | **Fixed** (they were hidden; they now seek the other device). Speed stays per device. |
| Kids' devices: parents can pause / skip / volume, never load songs onto them | ✓ (tests) |
| A Jam plays on its host device | ✓ (by design) |

Checked live: phone emulator + a pretend PC on the real remote-control link (new emulator flow: phone -> PC and
PC -> phone, played as an episode both ways); PC in the browser + a pretend phone (the phone got the episode with
`episode: true` and the saved place, 120 s).

## 2. Podcasts are never music

| Check | Result |
|---|---|
| Not in play history, stats, recaps, mixes (PC, phone, Android Auto) | ✓ |
| Subsonic apps reporting an episode as heard | **Fixed** (returned an error; now ignored quietly, never a play) |
| A song download of an episode id (any app, any old version) | **Fixed** (the queue now leaves episodes out; they have their own download) |
| Thumbs / ban on an episode | **Fixed**: the server refuses; PC player bar, phone Now playing and the car's thumbs buttons are off while an episode plays (a liked episode would have seeded music radio and discovery) |
| Episodes in playlists or a Jam | **Fixed**: refused by the server; "Add to playlist" and song radio hidden for episodes on the phone, explained on the PC |
| Episodes as discovery seeds (radio top-ups, never-ending discovery) | **Fixed**: left out by the server |
| Episodes in the music library / scan | ✓ (Podcasts/ folder skipped) |

## 3. Kids accounts follow the parent's rules

✓ Podcast search off, blocked authors, title word check, approvals and daily limits, quiet hours (tests). RSS feeds'
own explicit marks now count (YouTube Music podcasts have none).

## Not covered here

- Real devices: the TV and car screens for podcasts, phone RSS button on a real phone, media keys in the installed
  PC app.
- The phone pre-fetches the next 5 items in a list into its 500 MB cache. For long episodes that can be a lot of
  data on mobile; not changed.
