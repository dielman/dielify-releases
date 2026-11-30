package com.dielify.app.tv

import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.padding
import com.dielify.app.net.ContinueItem
import com.dielify.app.net.PodNewEpisode
import com.dielify.app.ui.AppViewModel
import com.dielify.app.ui.Thumb
import androidx.compose.ui.unit.dp

/** The same five places on every device (Josh, 1 Dec 2026): Home, Music, Podcasts, Books, Search. These are the
 *  TV's Podcasts and Books pages (before, they were only rows on Home) and Home's Continue listening row. */

@Composable
fun ContinueShelf(vm: AppViewModel, nav: TvNav, items: List<ContinueItem>) {
    TvShelf("Continue listening", items, { it.kind + (it.album?.id ?: it.episode?.episode?.id ?: it.book?.id) }) { x ->
        when {
            x.album != null -> AlbumCard(vm, nav, x.album)
            x.episode != null -> EpisodeCard(vm, nav, x.episode)
            x.book != null -> BookCard(nav, x.book)
        }
    }
}

@Composable
internal fun EpisodeCard(vm: AppViewModel, nav: TvNav, n: PodNewEpisode) =
    TvCard(n.episode.title, n.show.title, onClick = { nav.playAnd { vm.playEpisodes(listOf(n.episode to n.show), 0) } }) {
        Thumb(n.episode.thumbnail ?: n.show.thumbnail, null, modifier = Modifier.fillMaxSize())
    }

@Composable
fun TvPodcasts(vm: AppViewModel, nav: TvNav) {
    TvLoaded("podcasts", { vm.server.podcastHome() to runCatching { vm.server.podcastLater() }.getOrDefault(emptyList()) }) { (home, later) ->
        if (home.shows.isEmpty() && home.continueListening.isEmpty() && later.isEmpty()) {
            TvMessage("You don't follow any podcasts yet. Find one in Search, or follow shows on your phone or PC.")
            return@TvLoaded
        }
        LazyColumn(contentPadding = PaddingValues(top = TvPadV, bottom = TvPadV * 2)) {
            item { Title("Podcasts") }
            item { TvShelf("Continue listening", home.continueListening, { "c" + it.episode.id }) { EpisodeCard(vm, nav, it) } }
            item { TvShelf("Saved for later", later, { "l" + it.episode.id }) { EpisodeCard(vm, nav, it) } }
            item { TvShelf("New episodes", home.new, { "n" + it.episode.id }) { EpisodeCard(vm, nav, it) } }
            item {
                TvShelf("Your shows", home.shows, { it.id }) { sh ->
                    val sub = listOfNotNull(sh.author, sh.newCount.takeIf { it > 0 }?.let { "$it new" }).joinToString(" · ")
                    TvCard(sh.title, sub, onClick = { nav.open(TvPage.Podcast(sh.id, sh.title)) }) {
                        Thumb(sh.thumbnail, null, modifier = Modifier.fillMaxSize())
                    }
                }
            }
        }
    }
}

@Composable
fun TvBooks(vm: AppViewModel, nav: TvNav) {
    TvLoaded("books", { vm.server.books() }) { s ->
        if (s.books.isEmpty()) {
            TvMessage("No audiobooks yet. Put them in the audiobooks folder on your PC, or add them on your PC or phone.")
            return@TvLoaded
        }
        LazyColumn(contentPadding = PaddingValues(top = TvPadV, bottom = TvPadV * 2)) {
            item { Title("Books") }
            item { TvShelf("Continue listening", s.continueListening, { "c" + it.id }) { BookCard(nav, it) } }
            item { TvShelf("Next in your series", s.continueSeries.map { it.book }, { "n" + it.id }) { BookCard(nav, it) } }
            item { TvShelf("Recently added", s.recentlyAdded, { "r" + it.id }) { BookCard(nav, it) } }
            item {
                TvShelf("Series", s.series.filter { it.nextBook != null }, { "s" + it.name }) { x ->
                    val next = s.books.firstOrNull { it.id == x.nextBook }
                    TvCard(x.name, "${x.books} books", onClick = { next?.let { nav.open(TvPage.Book(it.id, it.title)) } }) {
                        Thumb(next?.let { b -> if (b.coverUrl != null) com.dielify.app.playback.ArtProvider.bookArt(b.id).toString() else null },
                            null, modifier = Modifier.fillMaxSize())
                    }
                }
            }
            item { TvShelf("All your books", s.books, { "a" + it.id }) { BookCard(nav, it) } }
            item { TvShelf("Finished", s.finished, { "f" + it.id }) { BookCard(nav, it) } }
        }
    }
}

@Composable
private fun Title(text: String) =
    Text(text, style = MaterialTheme.typography.headlineLarge, modifier = Modifier.padding(start = TvPadH, bottom = 16.dp))

/** Search's data, all in one call (the PC answers each part with its own rules). */
internal suspend fun searchEverything(vm: AppViewModel, q: String) = vm.server.searchAll(q)
