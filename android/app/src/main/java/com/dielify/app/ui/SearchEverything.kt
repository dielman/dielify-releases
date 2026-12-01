package com.dielify.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.Column

/**
 * Search's "Everything" (Josh, 1 Dec 2026): your music, YouTube Music, podcasts and your audiobooks from one box,
 * in one call to the PC. "Podcasts" / "Books" show just that part. [pick] switches the chips ("See all").
 */
@Composable
fun SearchEverything(vm: AppViewModel, query: String, type: String, pick: (String) -> Unit) {
    Loaded(vm, "searchall:$query", { vm.server.searchAll(query) }, cacheMs = 10 * 60_000) { r ->
        val nothing = r.library.tracks.isEmpty() && r.library.albums.isEmpty() && r.songs.isEmpty() && r.albums.isEmpty() &&
            r.artists.isEmpty() && r.shows.isEmpty() && r.books.isEmpty() && r.stations.isEmpty()
        if (nothing || (type == "podcast" && r.shows.isEmpty()) || (type == "book" && r.books.isEmpty())) {
            Box(Modifier.fillMaxSize(), Alignment.Center) { Text("Nothing found") }
            return@Loaded
        }
        LazyColumn(Modifier.fillMaxSize()) {
            if (type == "all") {
                section("Your music", r.library.tracks.isNotEmpty() || r.library.albums.isNotEmpty())
                itemsIndexed(r.library.tracks.take(5), key = { _, t -> "lt${t.id}" }) { i, t ->
                    TrackRow(vm, t, showArtist = true) { vm.play(r.library.tracks, i) }
                }
                items(r.library.albums.take(4), key = { "la${it.id}" }) { a ->
                    SimpleRow(vm, a.coverUrl, a.name, "Album · ${a.artist}") { vm.open(Screen.AlbumPage(a.id, a.name)) }
                }
            }
            if (type != "podcast") {
                if (type == "all") section("Your audiobooks", r.books.isNotEmpty()) { pick("book") }
                items(if (type == "all") r.books.take(4) else r.books, key = { "b${it.id}" }) { BookRow(vm, it) }
            }
            if (type != "book") {
                if (type == "all") section("Podcasts", r.shows.isNotEmpty()) { pick("podcast") }
                items(if (type == "all") r.shows.take(4) else r.shows, key = { "p${it.id}" }) { sh ->
                    SimpleRow(vm, sh.thumbnail, sh.title, listOfNotNull("Podcast", sh.author).joinToString(" · "), web = true) {
                        vm.open(Screen.PodcastPage(sh.id, sh.title))
                    }
                }
            }
            if (type == "all") {   // music videos: watched through the PC, never saved
                section("Music videos", r.videos.isNotEmpty())
                itemsIndexed(r.videos.take(4), key = { _, v -> "v${v.id}" }) { i, v ->
                    SimpleRow(vm, v.thumbnail, v.title, listOfNotNull("Video", v.artistText.ifEmpty { null }).joinToString(" · "), web = true) {
                        vm.open(Screen.VideoPage(com.dielify.app.net.VideoRef.of(r.videos), i))
                    }
                }
            }
            if (type == "all") {   // live radio
                section("Radio stations", r.stations.isNotEmpty())
                itemsIndexed(r.stations.take(4), key = { _, st -> "st${st.id}" }) { i, _ -> StationRow(vm, r.stations, i) }
            }
            if (type == "all") {   // YouTube Music after your own things
                section("Songs on YouTube Music", r.songs.isNotEmpty()) { pick("song") }
                items(r.songs.take(5), key = { "ys${it.id}" }) { ItemRow(vm, it, r.songs) }
                section("Albums", r.albums.isNotEmpty()) { pick("album") }
                items(r.albums.take(4), key = { "ya${it.id}" }) { ItemRow(vm, it, r.albums) }
                section("Artists", r.artists.isNotEmpty()) { pick("artist") }
                items(r.artists.take(3), key = { "yr${it.id}" }) { ItemRow(vm, it, r.artists) }
            }
        }
    }
}

private fun LazyListScope.section(title: String, show: Boolean, seeAll: (() -> Unit)? = null) {
    if (!show) return
    item(key = "h-$title") {
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(title, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
            if (seeAll != null) TextButton(onClick = seeAll) { Text("See all") }
        }
    }
}

@Composable
private fun SimpleRow(vm: AppViewModel, cover: String?, title: String, subtitle: String, web: Boolean = false, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        if (web) Thumb(cover, 52.dp) else Cover(vm, cover, 52.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyLarge)
            Text(subtitle, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
