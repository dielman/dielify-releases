package com.dielify.app.tv

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.OndemandVideo
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Radio
import androidx.compose.material.icons.filled.ThumbUp
import androidx.compose.material.icons.filled.Block
import com.dielify.app.dielify
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.material.icons.filled.Shuffle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dielify.app.BuildConfig
import com.dielify.app.net.Album
import com.dielify.app.net.ArtColors
import com.dielify.app.net.Item
import com.dielify.app.net.Link
import com.dielify.app.net.PlaylistSummary
import com.dielify.app.net.Track
import com.dielify.app.net.YtCollection
import com.dielify.app.ui.AppViewModel
import com.dielify.app.ui.Cover
import com.dielify.app.ui.Thumb
import com.dielify.app.ui.formatDuration
import com.dielify.app.ui.hexColor
import com.dielify.app.ui.tintBrush
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// 0.9.10: the TV's pages. Same data as the phone (and Josh's rule: no shelves of single
// songs on Home, only albums, playlists and mixes).

/** Loads [load] once per [key]; shows a message while loading or when it fails. */
@Composable
fun <T> TvLoaded(key: Any?, load: suspend () -> T, content: @Composable (T) -> Unit) {
    val state by produceState<Result<T>?>(null, key) { value = runCatching { load() } }
    when (val s = state) {
        null -> TvMessage("Loading…")
        else -> s.fold({ content(it) }, { TvMessage(it.message ?: "Something went wrong") })
    }
}

/** Play, then show Now playing (on a TV the music is the point). */
fun TvNav.playAnd(play: () -> Unit) { play(); open(TvPage.NowPlaying) }

// --- cards ------------------------------------------------------------------------------------

@Composable
fun AlbumCard(vm: AppViewModel, nav: TvNav, a: Album) =
    TvCard(a.name, a.artist, onClick = { nav.open(TvPage.Album(a.id, a.name)) }) { Cover(vm, a.coverUrl, null, pixels = 400) }

@Composable
fun PlaylistCard(vm: AppViewModel, nav: TvNav, p: PlaylistSummary) =
    TvCard(p.name, p.description ?: "${p.count} songs", onClick = { nav.open(TvPage.Playlist(p.id, p.name)) }) {
        if (p.coverUrl != null) Cover(vm, p.coverUrl, null, pixels = 400) else Thumb(p.thumbnail, null, modifier = Modifier.fillMaxSize())
    }

@Composable
fun ItemCard(nav: TvNav, vm: AppViewModel, it: Item) =
    TvCard(it.title, it.subtitle ?: it.artistText.ifEmpty { null }, round = it.type == "artist", onClick = {
        when (it.type) {
            "album" -> nav.open(TvPage.YtAlbum(it.id, it.title))
            "playlist" -> nav.open(TvPage.YtPlaylist(it.id, it.title))
            "artist" -> nav.open(TvPage.YtArtist(it.id, it.title))
            else -> nav.playAnd { vm.playItems(listOf(it), it) }
        }
    }) { Thumb(it.thumbnail, null, round = it.type == "artist", modifier = Modifier.fillMaxSize()) }

// --- Home -------------------------------------------------------------------------------------

private class HomeData(
    val forYou: com.dielify.app.net.ForYou?,
    val mixes: List<PlaylistSummary>,
    val newFor: List<Item>,
    val recent: List<Album>,
    val playlists: List<PlaylistSummary>,
    val youtube: List<com.dielify.app.net.Shelf>,
    val newEpisodes: List<com.dielify.app.net.PodNewEpisode> = emptyList(),
    val shows: List<com.dielify.app.net.PodShow> = emptyList(),
    val books: com.dielify.app.net.BookShelf? = null,
    val carryOn: List<com.dielify.app.net.ContinueItem> = emptyList(),
)

@Composable
fun TvHome(vm: AppViewModel, nav: TvNav) {
    TvLoaded("home", {
        coroutineScope {
            val forYou = async { runCatching { vm.server.forYou() }.getOrNull() }
            val mixes = async { runCatching { vm.server.mixes().mixes }.getOrDefault(emptyList()) }
            val newFor = async { runCatching { vm.server.newReleases().items }.getOrDefault(emptyList()) }
            val recent = async { runCatching { vm.server.recentAlbums().take(24) }.getOrDefault(emptyList()) }
            val lists = async { runCatching { vm.server.playlists() }.getOrDefault(emptyList()) }
            val yt = async { runCatching { vm.server.home().shelves }.getOrDefault(emptyList()) }
            val episodes = async { runCatching { vm.server.newEpisodes().episodes }.getOrDefault(emptyList()) }
            val shows = async { runCatching { vm.server.podcasts().shows }.getOrDefault(emptyList()) }
            val books = async { runCatching { vm.server.books() }.getOrNull() }
            val carryOn = async { runCatching { vm.server.homeContinue().items }.getOrDefault(emptyList()) }
            HomeData(forYou.await(), mixes.await(), newFor.await(), recent.await(),
                lists.await().filter { it.kind == "user" }, yt.await(), episodes.await(), shows.await(), books.await(), carryOn.await())
        }
    }) { d ->
        LazyColumn(contentPadding = PaddingValues(top = TvPadV, bottom = TvPadV * 2)) {
            d.forYou?.nowMix?.takeIf { it.tracks.isNotEmpty() }?.let { mix ->
                item {
                    val colors = mix.tracks.firstNotNullOfOrNull { it.colors }
                    Row(
                        Modifier.padding(horizontal = TvPadH).padding(bottom = 22.dp).fillMaxWidth().clip(RoundedCornerShape(18.dp))
                            .background(Brush.horizontalGradient(listOf(hexColor(colors?.bg), hexColor(colors?.bg).copy(alpha = 0.3f))))
                            .padding(24.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text("MADE FOR RIGHT NOW", style = MaterialTheme.typography.labelSmall)
                            Text(mix.title, style = MaterialTheme.typography.headlineLarge, maxLines = 1)
                            Text(mix.description, style = MaterialTheme.typography.bodyMedium, maxLines = 2)
                            Spacer(Modifier.height(6.dp))
                            val first = remember { FocusRequester() }
                            TvActions {
                                TvButton("Play", Icons.Filled.PlayArrow, Modifier.focusRequester(first), primary = true) {
                                    nav.playAnd { vm.play(mix.tracks) }
                                }
                                TvButton("Shuffle", Icons.Filled.Shuffle) { nav.playAnd { vm.play(mix.tracks, shuffle = true) } }
                            }
                            LaunchedEffect(Unit) { delay(100); runCatching { first.requestFocus() } }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            mix.tracks.distinctBy { it.album }.take(3).forEach { t -> Cover(vm, t.coverUrl, 92.dp, pixels = 200) }
                        }
                    }
                }
            }
            item { ContinueShelf(vm, nav, d.carryOn) }
            item { TvShelf("Made for you", d.mixes, { it.id }) { PlaylistCard(vm, nav, it) } }
            item { TvShelf("New for you", d.newFor, { it.id }) { ItemCard(nav, vm, it) } }
            item { TvShelf("Recently added", d.recent, { it.id }) { AlbumCard(vm, nav, it) } }
            item { TvShelf("More like your top songs", d.forYou?.moreLike.orEmpty(), { it.id }) { ItemCard(nav, vm, it) } }
            item { TvShelf("Your playlists", d.playlists, { it.id }) { PlaylistCard(vm, nav, it) } }
            item { TvStationsShelf(vm, nav) }
            // what's new for you in podcasts and books (all of them: the Podcasts and Books pages)
            item { TvShelf("New episodes", d.newEpisodes, { it.episode.id }) { n -> EpisodeCard(vm, nav, n) } }
            d.books?.let { s -> item { TvShelf("Next in your series", s.continueSeries.map { it.book }, { "n" + it.id }) { b -> BookCard(nav, b) } } }
            d.youtube.forEach { shelf ->
                val noSongs = shelf.items.filter { !it.isSong }
                item { TvShelf(shelf.title, noSongs, { it.id }) { ItemCard(nav, vm, it) } }
            }
        }
    }
}

// --- Library ----------------------------------------------------------------------------------

@Composable
fun TvLibrary(vm: AppViewModel, nav: TvNav) {
    var tab by rememberSaveable { mutableStateOf(0) }
    Column(Modifier.fillMaxSize().padding(top = TvPadV)) {
        Row(Modifier.padding(horizontal = TvPadH).padding(bottom = 12.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            listOf("Albums", "Artists", "Playlists", "Radio").forEachIndexed { i, label ->
                TvButton(label, primary = tab == i) { tab = i }
            }
        }
        val grid = Modifier.fillMaxSize()
        val pad = PaddingValues(horizontal = TvPadH, vertical = 16.dp)
        val gap = Arrangement.spacedBy(20.dp)
        when (tab) {
            0 -> TvLoaded("albums", { vm.server.albums() }) { list ->
                LazyVerticalGrid(GridCells.Adaptive(132.dp), grid, contentPadding = pad, horizontalArrangement = gap, verticalArrangement = gap) {
                    items(list, key = { it.id }) { AlbumCard(vm, nav, it) }
                }
            }
            1 -> TvLoaded("artists", { vm.server.artists() }) { list ->
                LazyVerticalGrid(GridCells.Adaptive(132.dp), grid, contentPadding = pad, horizontalArrangement = gap, verticalArrangement = gap) {
                    items(list, key = { it.id }) { a ->
                        TvCard(a.name, "${a.albumCount} album${if (a.albumCount == 1) "" else "s"}", round = true,
                            onClick = { nav.open(TvPage.Artist(a.id, a.name)) }) { Cover(vm, a.imageUrl ?: a.coverUrl, null, pixels = 400) }
                    }
                }
            }
            3 -> TvLoaded("radio", { vm.server.radioHome() }) { r ->
                val list = (r.favourites + r.recent + r.nearYou).distinctBy { it.id }
                if (list.isEmpty()) TvMessage(if (r.kid) "No stations yet: ask a parent to pick some." else "The radio directory isn't answering right now.")
                else LazyVerticalGrid(GridCells.Adaptive(132.dp), grid, contentPadding = pad, horizontalArrangement = gap, verticalArrangement = gap) {
                    items(list.size, key = { list[it].id }) { i -> TvStationCard(vm, nav, list, i) }
                }
            }
            else -> TvLoaded("playlists", { vm.server.playlists() }) { list ->
                LazyVerticalGrid(GridCells.Adaptive(132.dp), grid, contentPadding = pad, horizontalArrangement = gap, verticalArrangement = gap) {
                    items(list, key = { it.id }) { PlaylistCard(vm, nav, it) }
                }
            }
        }
    }
}

// --- pages for one album / artist / playlist --------------------------------------------------

/** Big cover on the cover's colours, title, line, buttons. */
@Composable
fun TvHeader(title: String, sub: String, colors: ArtColors?, art: @Composable () -> Unit, actions: @Composable () -> Unit) {
    Row(
        Modifier.fillMaxWidth().background(tintBrush(colors, 700f)).padding(horizontal = TvPadH, vertical = TvPadV),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(150.dp).clip(RoundedCornerShape(12.dp))) { art() }
        Spacer(Modifier.width(26.dp))
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, style = MaterialTheme.typography.headlineLarge, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(sub, style = MaterialTheme.typography.bodyLarge)
            Spacer(Modifier.height(6.dp))
            actions()
        }
    }
}

@Composable
private fun FocusFirst(content: @Composable (Modifier) -> Unit) {
    val first = remember { FocusRequester() }
    content(Modifier.focusRequester(first))
    LaunchedEffect(Unit) { delay(100); runCatching { first.requestFocus() } }
}

@Composable
fun TvAlbum(vm: AppViewModel, nav: TvNav, p: TvPage.Album) {
    TvLoaded(p, { vm.server.album(p.id) }) { d ->
        val tracks = d.tracks
        LazyColumn(contentPadding = PaddingValues(bottom = TvPadV * 2)) {
            item {
                TvHeader(d.album.name, listOfNotNull(d.album.artist, d.album.year?.toString(), "${tracks.size} songs").joinToString(" · "),
                    d.album.colors, { Cover(vm, d.album.coverUrl, null, pixels = 500) }) {
                    TvActions {
                        FocusFirst { m -> TvButton("Play", Icons.Filled.PlayArrow, m, primary = true) { nav.playAnd { vm.play(tracks) } } }
                        TvButton("Shuffle", Icons.Filled.Shuffle) { nav.playAnd { vm.play(tracks, shuffle = true) } }
                        TvButton(d.album.artist) { nav.open(TvPage.Artist(d.album.artistId, d.album.artist)) }
                    }
                }
            }
            itemsIndexed(tracks, key = { _, t -> t.id }) { i, t -> TrackRow(vm, nav, tracks, i, t, showArtist = t.artist != d.album.artist) }
        }
    }
}

@Composable
private fun TrackRow(vm: AppViewModel, nav: TvNav, list: List<Track>, i: Int, t: Track, showArtist: Boolean = true) =
    Box(Modifier.padding(horizontal = TvPadH - 18.dp, vertical = 2.dp)) {
        TvSongRow(t.trackNo ?: (i + 1), t.title, if (showArtist) t.artist else "", formatDuration(t.durationS?.toLong())) {
            nav.playAnd { vm.play(list, i) }
        }
    }

@Composable
fun TvArtist(vm: AppViewModel, nav: TvNav, p: TvPage.Artist) {
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    TvLoaded(p, { vm.server.artist(p.id) }) { d ->
        val gap = Arrangement.spacedBy(20.dp)
        LazyVerticalGrid(GridCells.Adaptive(132.dp), Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = TvPadV * 2),
            horizontalArrangement = gap, verticalArrangement = gap) {
            item(span = { androidx.compose.foundation.lazy.grid.GridItemSpan(maxLineSpan) }) {
                TvHeader(d.artist.name, "${d.albums.size} album${if (d.albums.size == 1) "" else "s"} in your library", d.artist.colors,
                    { Cover(vm, d.artist.imageUrl ?: d.artist.coverUrl, null, pixels = 500) }) {
                    TvActions {
                        FocusFirst { m ->
                            TvButton("Play all", Icons.Filled.PlayArrow, m, primary = true) {
                                scope.launch {
                                    val tracks = d.albums.flatMap { a -> runCatching { vm.server.album(a.id).tracks }.getOrDefault(emptyList()) }
                                    if (tracks.isNotEmpty()) nav.playAnd { vm.play(tracks) }
                                }
                            }
                        }
                    }
                }
            }
            items(d.albums, key = { it.id }) { a -> Box(Modifier.padding(horizontal = 6.dp)) { AlbumCard(vm, nav, a) } }
        }
    }
}

@Composable
fun TvPlaylist(vm: AppViewModel, nav: TvNav, p: TvPage.Playlist) {
    TvLoaded(p, { vm.server.playlist(p.id) }) { d ->
        val items = d.entries.map { it.item }.filter { it.isSong }
        LazyColumn(contentPadding = PaddingValues(bottom = TvPadV * 2)) {
            item {
                TvHeader(d.playlist.name, d.playlist.description ?: "${items.size} songs", d.playlist.colors, {
                    if (d.playlist.coverUrl != null) Cover(vm, d.playlist.coverUrl, null, pixels = 500)
                    else Thumb(d.playlist.thumbnail, null, modifier = Modifier.fillMaxSize())
                }) {
                    TvActions {
                        FocusFirst { m ->
                            TvButton("Play", Icons.Filled.PlayArrow, m, primary = true) { if (items.isNotEmpty()) nav.playAnd { vm.playItems(items, items.first()) } }
                        }
                        TvButton("Shuffle", Icons.Filled.Shuffle) {
                            if (items.isNotEmpty()) nav.playAnd { val s = items.shuffled(); vm.playItems(s, s.first()) }
                        }
                        // the music videos, one after another (each song's official video; streamed, never saved)
                        if (items.isNotEmpty()) TvButton("Watch the videos", Icons.Filled.OndemandVideo) {
                            nav.open(TvPage.Video(com.dielify.app.net.VideoRef.of(items)))
                        }
                    }
                }
            }
            itemsIndexed(items, key = { i, it -> "$i:${it.id}" }) { i, it -> ItemRow(vm, nav, items, i, it) }
        }
    }
}

@Composable
private fun ItemRow(vm: AppViewModel, nav: TvNav, list: List<Item>, i: Int, it: Item) =
    Box(Modifier.padding(horizontal = TvPadH - 18.dp, vertical = 2.dp)) {
        TvSongRow(i + 1, it.title, it.artistText, formatDuration(it.durationS?.toLong())) { nav.playAnd { vm.playItems(list, it) } }
    }

@Composable
fun TvYtCollection(vm: AppViewModel, nav: TvNav, name: String, load: suspend () -> YtCollection) {
    TvLoaded(name, load) { d ->
        val items = d.tracks.filter { it.isSong }
        LazyColumn(contentPadding = PaddingValues(bottom = TvPadV * 2)) {
            item {
                TvHeader(d.info.title, d.info.subtitle ?: d.info.artistText, null, { Thumb(d.info.thumbnail, null, modifier = Modifier.fillMaxSize()) }) {
                    TvActions {
                        FocusFirst { m ->
                            TvButton("Play", Icons.Filled.PlayArrow, m, primary = true) { if (items.isNotEmpty()) nav.playAnd { vm.playItems(items, items.first()) } }
                        }
                        TvButton("Shuffle", Icons.Filled.Shuffle) {
                            if (items.isNotEmpty()) nav.playAnd { val s = items.shuffled(); vm.playItems(s, s.first()) }
                        }
                    }
                }
            }
            itemsIndexed(items, key = { i, it -> "$i:${it.id}" }) { i, it -> ItemRow(vm, nav, items, i, it) }
        }
    }
}

/** A YouTube Music artist (Josh, 21 Nov 2026): top songs, radio, like / never play, albums, fans also like. */
@Composable
fun TvYtArtist(vm: AppViewModel, nav: TvNav, p: TvPage.YtArtist) {
    val ratings = androidx.compose.ui.platform.LocalContext.current.dielify.ratings
    val all by ratings.all.collectAsStateWithLifecycle()
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    TvLoaded(p, { vm.server.ytArtist(p.id) }) { a ->
        val v = all.let { ratings.artistValue(a.name) }
        fun rate(value: Int, msg: String) = scope.launch {
            runCatching { ratings.rate("artist", a.name, value) }.onSuccess { vm.messages.tryEmit(msg) }
        }
        LazyColumn(contentPadding = PaddingValues(bottom = TvPadV * 2)) {
            item {
                TvHeader(a.name, a.description?.take(180)?.let { if (a.description.length > 180) "$it…" else it } ?: "Artist", null,
                    { Thumb(a.thumbnail, null, round = true, modifier = Modifier.fillMaxSize()) }) {
                    TvActions {
                        FocusFirst { m ->
                            TvButton("Play", Icons.Filled.PlayArrow, m, primary = true) {
                                if (a.topSongs.isNotEmpty()) nav.playAnd { vm.playItems(a.topSongs, a.topSongs.first()) }
                            }
                        }
                        if (a.hasRadio) TvButton("Radio", Icons.Filled.Radio) {
                            nav.playAnd { vm.startRadio(com.dielify.app.net.RadioIn(artistId = a.id), "${a.name} radio") }
                        }
                        TvButton(if (v == com.dielify.app.net.Ratings.UP) "Liked" else "Like", Icons.Filled.ThumbUp) {
                            if (v == com.dielify.app.net.Ratings.UP) rate(0, "Not liked any more") else rate(com.dielify.app.net.Ratings.UP, "Liked ${a.name}")
                        }
                        TvButton(if (v == com.dielify.app.net.Ratings.BAN) "Allow again" else "Never play", Icons.Filled.Block) {
                            if (v == com.dielify.app.net.Ratings.BAN) rate(0, "${a.name} can play again")
                            else rate(com.dielify.app.net.Ratings.BAN, "${a.name} won't play any more")
                        }
                    }
                }
            }
            if (a.topSongs.isNotEmpty()) item {
                Text("Top songs", style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = TvPadH, bottom = 6.dp))
            }
            itemsIndexed(a.topSongs, key = { i, it -> "s$i${it.id}" }) { i, it -> ItemRow(vm, nav, a.topSongs, i, it) }
            a.allSongsPlaylist?.let { pl ->
                item {
                    Box(Modifier.padding(start = TvPadH, top = 8.dp)) {
                        TvButton("All top songs", Icons.Filled.PlayArrow) { nav.open(TvPage.YtPlaylist(pl, "${a.name}: top songs")) }
                    }
                }
            }
            item { Spacer(Modifier.height(24.dp)) }
            item { TvShelf("Albums", a.albums, { it.id }) { ItemCard(nav, vm, it) } }
            item { TvShelf("Singles and EPs", a.singles, { it.id }) { ItemCard(nav, vm, it) } }
            item { TvShelf("Fans also like", a.related, { it.id }) { ItemCard(nav, vm, it) } }
        }
    }
}

// --- Search -----------------------------------------------------------------------------------

@Composable
fun TvSearch(vm: AppViewModel, nav: TvNav) {
    val asked by vm.searchRequest.collectAsStateWithLifecycle()
    var q by rememberSaveable { mutableStateOf(asked ?: "") }
    LaunchedEffect(asked) { asked?.let { q = it; vm.searchRequest.value = null } }
    var query by remember { mutableStateOf(q) }
    LaunchedEffect(q) { delay(500); query = q.trim() }
    Column(Modifier.fillMaxSize().padding(top = TvPadV)) {
        val field = remember { FocusRequester() }
        OutlinedTextField(q, { q = it }, singleLine = true, label = { Text("Search music, podcasts and books") },
            keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(imeAction = androidx.compose.ui.text.input.ImeAction.Search),
            keyboardActions = androidx.compose.foundation.text.KeyboardActions(onSearch = { query = q.trim() }),
            modifier = Modifier.padding(horizontal = TvPadH).width(460.dp).focusRequester(field).leaveWithArrows())
        LaunchedEffect(Unit) { if (q.isEmpty()) runCatching { field.requestFocus() } }
        if (query.length < 2) { TvMessage("Type an artist, album, song, podcast or book."); return@Column }
        TvLoaded(query, { searchEverything(vm, query) }) { found ->
            val lib = found.library
            val songs = found.songs
            val albums = found.albums
            val artists = found.artists
            LazyColumn(contentPadding = PaddingValues(top = 20.dp, bottom = TvPadV * 2)) {
                item {
                    TvShelf("Podcasts", found.shows, { "p" + it.id }) { sh ->
                        TvCard(sh.title, sh.author, onClick = { nav.open(TvPage.Podcast(sh.id, sh.title)) }) {
                            Thumb(sh.thumbnail, null, modifier = Modifier.fillMaxSize())
                        }
                    }
                }
                item {   // music videos: watched through the PC, never saved
                    TvShelf("Music videos", found.videos, { "v" + it.id }) { v ->
                        TvCard(v.title, v.artistText.ifEmpty { null }, width = 220.dp,
                            onClick = { nav.open(TvPage.Video(com.dielify.app.net.VideoRef.of(found.videos), found.videos.indexOf(v))) }) {
                            Thumb(v.thumbnail, null, modifier = Modifier.fillMaxSize())
                        }
                    }
                }
                item { TvShelf("Your audiobooks", found.books, { "b" + it.id }) { BookCard(nav, it) } }
                item { TvShelf("Your albums", lib.albums, { it.id }) { AlbumCard(vm, nav, it) } }
                item {
                    TvShelf("Your artists", lib.artists, { it.id }) { a ->
                        TvCard(a.name, null, round = true, onClick = { nav.open(TvPage.Artist(a.id, a.name)) }) {
                            Cover(vm, a.imageUrl ?: a.coverUrl, null, pixels = 400)
                        }
                    }
                }
                if (lib.tracks.isNotEmpty()) item { Text("Your songs", style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = TvPadH, bottom = 6.dp)) }
                itemsIndexed(lib.tracks.take(20), key = { _, t -> "t${t.id}" }) { i, t -> TrackRow(vm, nav, lib.tracks, i, t) }
                item { Spacer(Modifier.height(24.dp)) }
                item { TvShelf("Artists on YouTube Music", artists, { it.id }) { ItemCard(nav, vm, it) } }
                item { TvShelf("Albums on YouTube Music", albums, { it.id }) { ItemCard(nav, vm, it) } }
                if (songs.isNotEmpty()) item { Text("Songs on YouTube Music", style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = TvPadH, bottom = 6.dp)) }
                itemsIndexed(songs, key = { i, it -> "y$i${it.id}" }) { i, it -> ItemRow(vm, nav, songs, i, it) }
            }
        }
    }
}

// --- Settings ---------------------------------------------------------------------------------

@Composable
fun TvSettings(vm: AppViewModel) {
    val account by vm.account.collectAsStateWithLifecycle()
    val link by vm.server.link.collectAsStateWithLifecycle()
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = TvPadH, vertical = TvPadV),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item { Text("Settings", style = MaterialTheme.typography.headlineLarge) }
        item { Line("Plays the music of", account?.profile ?: "") }
        item { Line("Your PC", when (val l = link) { is Link.Up -> l.address; Link.Down -> "Can't reach it right now"; Link.Unknown -> "…" }) }
        item { Line("App version", BuildConfig.VERSION_NAME) }
        item { TvUpdates(vm) }
        item {
            Text("To sign this TV out (or sign it in for someone else), sign out here, then scan the new code with a parent's phone.",
                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(560.dp))
        }
        item { TvButton("Sign out of this TV") { vm.signOut() } }
    }
}

@Composable
private fun Line(label: String, value: String) {
    Column {
        Text(label, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.titleMedium)
    }
}


@Composable
internal fun BookCard(nav: TvNav, b: com.dielify.app.net.BookSummary) {
    val left = when { b.finished -> "Finished"; b.started -> com.dielify.app.ui.minutesLong(maxOf(60.0, b.leftS)) + " left"; else -> null }
    TvCard(b.title, listOfNotNull(b.authors.firstOrNull(), left).joinToString(" · "), onClick = { nav.open(TvPage.Book(b.id, b.title)) }) {
        Thumb(if (b.coverUrl != null) com.dielify.app.playback.ArtProvider.bookArt(b.id).toString() else null, null, modifier = Modifier.fillMaxSize())
    }
}

/** An audiobook on the TV (1.2 step 3): Resume / Play, Play series, or any chapter. Your place is the same everywhere. */
@Composable
fun TvBook(vm: AppViewModel, nav: TvNav, p: TvPage.Book) {
    TvLoaded("book:${p.id}", { vm.server.book(p.id) }) { d ->
        val b = d.book
        val sub = listOfNotNull(b.authors.joinToString(", ").ifEmpty { null },
            b.narrators.takeIf { it.isNotEmpty() }?.let { "read by " + it.joinToString(", ") },
            com.dielify.app.ui.minutesLong(b.durationS),
            if (b.finished) "Finished" else if (b.started) com.dielify.app.ui.minutesLong(maxOf(60.0, b.leftS)) + " left" else null).joinToString(" · ")
        LazyColumn(contentPadding = PaddingValues(bottom = TvPadV * 2)) {
            item {
                TvHeader(b.title, sub, null, {
                    Thumb(if (b.coverUrl != null) com.dielify.app.playback.ArtProvider.bookArt(b.id).toString() else null, null, modifier = Modifier.fillMaxSize())
                }) {
                    TvActions {
                        FocusFirst { m ->
                            TvButton(if (b.started) "Resume" else "Play", Icons.Filled.PlayArrow, m, primary = true) { nav.playAnd { vm.playBook(d) } }
                        }
                        b.series.firstOrNull()?.let { s ->
                            TvButton("Play series", Icons.Filled.PlayArrow) {
                                nav.playAnd {
                                    vm.viewModelScopeLaunch {
                                        runCatching { vm.server.bookSeries(s.name) }.getOrNull()?.let { ser -> vm.playBooks(ser.books.map { it.id }, "the ${ser.name} series", ser.startBook) }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            d.description?.takeIf { it.isNotBlank() }?.let { item {
                Text(it, Modifier.padding(horizontal = TvPadH, vertical = 8.dp), maxLines = 4, style = MaterialTheme.typography.bodyMedium)
            } }
            itemsIndexed(d.chapters, key = { i, _ -> "ch$i" }) { i, c ->
                val end = d.chapters.getOrNull(i + 1)?.startS ?: b.durationS
                TvSongRow(i + 1, c.title.ifBlank { "Chapter ${i + 1}" }, "", com.dielify.app.ui.minutesLong(end - c.startS)) {
                    nav.playAnd { vm.playBook(d, c.startS) }
                }
            }
        }
    }
}

/** A podcast show on the TV (1.1): play from the first one you haven't heard, or any episode. */
@Composable
fun TvPodcast(vm: AppViewModel, nav: TvNav, p: TvPage.Podcast) {
    TvLoaded("podcast:${p.id}", { vm.server.podcast(p.id) }) { d ->
        val list = d.episodes.map { it to d.show }
        LazyColumn(contentPadding = PaddingValues(bottom = TvPadV * 2)) {
            item {
                TvHeader(d.show.title, d.show.author ?: "Podcast", null, { Thumb(d.show.thumbnail, null, modifier = Modifier.fillMaxSize()) }) {
                    TvActions {
                        FocusFirst { m ->
                            TvButton("Play", Icons.Filled.PlayArrow, m, primary = true) {
                                val i = d.episodes.indexOfFirst { !it.played }.coerceAtLeast(0)
                                if (list.isNotEmpty()) nav.playAnd { vm.playEpisodes(list, i) }
                            }
                        }
                    }
                }
            }
            itemsIndexed(d.episodes, key = { _, e -> e.id }) { i, e ->
                val left = e.durationS?.takeIf { e.positionS > 5 && !e.played }?.let { com.dielify.app.ui.minutesLong(maxOf(60.0, it - e.positionS)) + " left" }
                TvSongRow(i + 1, e.title, listOfNotNull(if (e.played) "Played" else left ?: "New", e.age).joinToString(" · "),
                    e.durationS?.let { com.dielify.app.ui.minutesLong(it.toDouble()) } ?: "") {
                    nav.playAnd { vm.playEpisodes(list, i) }
                }
            }
        }
    }
}


// --- live radio -------------------------------------------------------------------------------

@Composable
fun TvStationCard(vm: AppViewModel, nav: TvNav, list: List<com.dielify.app.net.Station>, index: Int) {
    val st = list[index]
    TvCard(st.name, st.about, onClick = { nav.playAnd { vm.playStations(list, index) } }) {
        com.dielify.app.ui.StationArt(st.favicon, null, Modifier.fillMaxSize())
    }
}

@Composable
fun TvStationsShelf(vm: AppViewModel, nav: TvNav) {
    val list by androidx.compose.runtime.produceState(emptyList<com.dielify.app.net.Station>()) {
        value = runCatching { vm.server.radioFavourites().stations }.getOrDefault(emptyList())
    }
    TvShelf("Your radio stations", list, { it.id }) { st -> TvStationCard(vm, nav, list, list.indexOf(st)) }
}
