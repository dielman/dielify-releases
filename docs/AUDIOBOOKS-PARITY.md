# Audiobooks: parity with Audiobookshelf (30 Nov 2026)

Josh: "look at Audiobookshelf for parity comparison. What do we need to implement? Include the option to select the
correct book if we import one that might have multiple matches from the metadata provider."

Audiobookshelf (ABS) is the best-known self-hosted audiobook server. What it does, from its docs, API reference and
source code (read 30 Nov), compared with what Dielify already has from podcasts, and what 1.2 needs.

Legend: **Have** = Dielify already does it (podcasts / music), **1.2-n** = planned in step n, **Later** = worth doing
after 1.2, **No** = not doing (why).

## 1. Library and scanning

| ABS | Dielify |
|---|---|
| Books are folders: `Author/Series/Book` or `Author/Book`; single-file books may sit loose | **1.2-1** (same layout in the audiobooks folder) |
| Folder names carry series number ("1 - Title", "Vol 1"), year ("1994 - Title"), narrator ("{Name}"), ASIN ("[B00…]"), subtitle (" - ") | **1.2-1** |
| Multi-file books: each file a part, `Disc 1` / `CD 2` subfolders, order from track / disc tags or file names | **1.2-1** |
| Details from, in order: its own sidecar, OPF (Calibre), `desc.txt` / `reader.txt`, NFO, audio tags, folder names | **1.2-1**: Dielify's database first, then OPF, desc.txt / reader.txt, tags, folder names (no NFO) |
| Cover from an image in the folder, else the embedded one | **1.2-1** |
| Notices folder changes by itself | **1.2-1** (scan on start, after an import, every 6 h, and a Rescan button). Live folder watching: **built after 1.0.7** (watch.py, music too) |
| Manage tracks: reorder, turn a file off | **Later** |

## 2. Book details and matching

| ABS | Dielify |
|---|---|
| Title, subtitle, authors, narrators, series + number (a book can be in several series), genres, tags, publisher, year / date, description, ISBN, ASIN, language, explicit | **1.2-1** (plus "abridged", which ABS doesn't keep) |
| Match: search a provider, see the results, pick one, choose which fields to take | **1.2-1**, see "Picking the right book" below |
| Quick match (picks by length + title + author), for one book or many | **1.2-1**: done on its own after an import or scan, but only when one result is clearly right; otherwise the book waits for you to pick |
| Providers: Audible (10 regions), Google Books, iTunes, Open Library, FantLab, AudiobookCovers, custom providers | **1.2-1**: Audible (Australian store first, then US), iTunes, Open Library. Google Books refused requests without a key in our test (HTTP 429): **No**. FantLab (Russian books), AudiobookCovers, custom providers: **No** for now |
| Chapters lookup by ASIN (Audnexus) | **1.2-1** for books whose files have no chapters, only when the length matches |
| Author photos and bios (Audnexus) | **1.2-2** |
| Edit details by hand, many books at once | **1.2-1** (one book), many at once **Later** |
| Write the details and cover into the audio files ("embed") | **Later** (Dielify keeps them in its database; your files stay as they are) |
| Merge a multi-file book into one .m4b | **Later** |
| Chapter editor | **Later** |

### Picking the right book (Josh's requirement)

Checked live 30 Nov with "Project Hail Mary": Audible's catalogue search (no key needed) gave 2 editions. For the
first, Audnexus gave narrator (Ray Porter), length (970 min) and 33 chapters. iTunes gave 5 editions, including a
Spanish one. Open Library gave 2 results. These are the kind of near-misses a picker has to sort out.

1. **After an import or scan**, Dielify reads what it can from the files (title, author, narrator, ASIN / ISBN if
   tagged, total length) and searches Audible, then iTunes, then Open Library.
2. **Each result gets a score**, like ABS: how close its length is to your files (most weight), then title, then
   author. An ASIN or ISBN in the files or the folder name counts as an exact match.
3. **Dielify takes a result by itself only when it's clearly right**: a matching ASIN / ISBN, or a high score with a
   clear gap to the next one. Otherwise the book shows "Needs a match" (a badge on Books and in Notifications) and
   plays meanwhile with its own details.
4. **The match screen** (book page > Match, or from the import) lists every result side by side. Each shows:
   - cover, title and subtitle;
   - author and narrator;
   - length next to your files' length ("16 h 10 min · yours 16 h 10 min ✓");
   - year, publisher, language, abridged / unabridged;
   - series and number;
   - where it came from.
   Best first, with the reason ("same length", "same ASIN").
5. **Not there?** Search again with a different title or author, or paste an ASIN / ISBN / Audible link. Or keep the
   file's own details.
6. **After picking**, tick what to take: cover, description, series, narrators, genres, chapters. Empty fields and
   the cover are ticked by default. Chapters only when the lengths match (otherwise they'd point at the wrong places).
7. **Undo**: the file's own details are kept, so "Use my file's details again" puts them back. A match never changes
   your audio files.
8. **Who is this for?** (Josh, 30 Nov): the last step of a parent's import. It shows a tick box for each person in
   the household: you, the other parents, each kid. The book goes on the shelves of the people ticked. A kid's tick still
   follows that kid's rules (a book marked explicit says so next to the kid's name). It can be changed later on the
   book page ("Shared with"). Books found by a scan, not imported, go on the shelf of the parent whose folder they're
   in until someone shares them.
   **Kids can import too, but only into their own library** (Josh, 30 Nov): no "Who is this for?" step, the book goes
   on that kid's shelf only. They pick the right match the same way. The files go in the household's audiobooks
   folder like any import, and parents can see and remove them. The kid's rules still apply when they listen
   (explicit mark, blocked authors, word check, quiet hours).

## 3. Import (upload)

| ABS | Dielify |
|---|---|
| Upload in the web app, drag and drop folders, many at once | **1.2-1**: drag files or folders onto the PC window, or "Add a book" to pick them; one folder = one book, loose files dropped together = one book (asks if that looks wrong). Copied into the audiobooks folder, then matched |
| Upload from the phone app | **1.2-3** (pick files on the phone, they go to the PC) |
| Who may upload: a permission per user | **1.2-1**, Josh (30 Nov): **everyone imports**. A parent's import ends with **"Who is this for?"**: a tick box for every person in the household (parents and kids), and the book goes on the shelves of the people ticked. **A kid's import goes into their own library only** |

## 4. Listening

| ABS | Dielify |
|---|---|
| Your place in every book, synced across devices | **Have** (podcasts' progress), **1.2-1** for books |
| Chapters, chapter list, jump to a chapter | **1.2-1** |
| Speed, skip back / forward | **Have** (podcasts: 0.75-2x, 15 / 30 s), **1.2-1** |
| Sleep timer | **Have** (end of episode), **1.2-1** adds "end of this chapter" |
| Bookmarks | **1.2-2** (with a note) |
| Mark finished / not finished, remove from Continue listening | **1.2-1** |
| Continue listening, Recently added, Continue series shelves | **1.2-1** (Continue listening, Recently added), **1.2-2** (Continue series) |
| Listening sessions and stats: total time, time per book, per day, per weekday, today, recent sessions | **1.2-2** (kept apart from music stats, recaps and mixes) |
| Queue | **Have** (Up next). Books can be queued, never put in playlists (core rule) |
| Play on another device (ABS: Chromecast) | **Have** (Play on, phone cast). A book moved to another device stays a book and starts at your place |

## 5. Browsing and organising

| ABS | Dielify |
|---|---|
| Series pages (sorted by number, sub-series) | **1.2-1** (moved up, Josh 30 Nov), plus **Play series**, which Audiobookshelf doesn't have: see below |
| Authors, narrators, genres, tags; filters and sorting | **1.2-2** |
| Collections (your own groups of books) | **1.2-2** |
| Playlists of books | **No** (books are never in music playlists: core rule). Collections and Up next cover it |
| Search your books | **1.2-1** |

### Play a series (Josh's requirement)

Example: the Dungeon Crawler Carl series page lists every book in order (1, 2, 3 ...; decimal numbers such as 2.5
for novellas fall in between; books without a number come last). Each book has its own Play button, and the page has
**Play series** (shuffle doesn't apply to a series).

- **Play series starts at the first book you haven't finished, at your place in it.** If you've finished every book,
  it starts again from book 1.
- **When a book ends**, it's marked finished and the next book starts from its beginning (or from your place, if
  you'd started it before).
- **Up next shows the series** as books with their chapters. Skipping goes to the next chapter, and at a book's last
  chapter to the next book.
- **Wherever it plays**: phone, TV, car and Play on all carry on through the series the same way.
- **For kids**, books the kid isn't allowed (or that weren't shared with them) are left out of their series page and
  Play series.
- Continue series (step 2) is a shelf of series you're part-way through, with the next book to play.

## 6. People and permissions

| ABS | Dielify |
|---|---|
| Per-user progress | **Have** (podcasts), **1.2-4** for books: everyone has their own place, bookmarks, finished shelf |
| Permissions: download, update, delete, upload, explicit content, tag-limited access | Imports: everyone; kids into their own library only (**1.2-1**). Edits, matches and deletes of shared books: parents (**1.2-1**); kids can match and remove their own imports. Kids (**1.2-4**): only books shared with them or that they imported, and the parent's rules as with music: explicit (from the provider's mark), blocked authors, word check, quiet hours |
| Several libraries | **No** (one audiobooks folder per household, like music) |
| Guest / admin accounts, OpenID sign-in | **No** (Dielify's people and phone logins) |

## 7. Apps and everything else

| ABS | Dielify |
|---|---|
| Phone apps, offline downloads | **1.2-3** (Books tab, keep a book on the phone) |
| Android Auto | **1.2-3** (the car shows at most 4 tabs: decide then) |
| Chromecast | **Have** on the phone (cast), **1.2-3** for books |
| TV | **1.2-3** (ABS has no TV app) |
| Subsonic apps | **1.2-3** (books as their own library, if Symfonium handles it well) |
| Backups | **Have** (the database backup covers places, bookmarks, details) |
| Notifications | **Have** (Notifications: "needs a match", import finished) |
| RSS feed of a book, public share links | **No** (Dielify is never exposed to the internet) |
| E-books and comics (epub, pdf, cbz), send to Kindle | **No** (audio only) |
| Transcoding for players that can't play a format | **No**: Dielify sends the original file. .m4b / .m4a / .mp3 / .opus / .flac all play on the PC window and Android |

## Notes

- Audible's catalogue search and Audnexus are unofficial: no keys and no promises. Like YouTube Music, they could
  change. That's why matching falls back to iTunes and Open Library, and a book never depends on a match to play.
- Only book titles, authors and ASIN / ISBN leave the PC for matching, and only to these providers.
- Sources: [Audiobookshelf docs](https://www.audiobookshelf.org/docs/documentation/introduction),
  [book metadata](https://www.audiobookshelf.org/docs/documentation/libraries/book-library/book-metadata),
  [directory structure](https://www.audiobookshelf.org/docs/documentation/libraries/book-library/directory-structure),
  [series](https://www.audiobookshelf.org/docs/documentation/libraries/book-library/series-management),
  [API reference](https://api.audiobookshelf.org/) (marked out of date by ABS),
  [server README](https://github.com/advplyr/audiobookshelf),
  [providers source](https://github.com/advplyr/audiobookshelf/tree/master/server/providers),
  [BookFinder.js](https://github.com/advplyr/audiobookshelf/blob/master/server/finders/BookFinder.js),
  [app README](https://github.com/advplyr/audiobookshelf-app).
