package com.dielify.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.dielify.app.net.DayListening

/** Stats > Podcasts and Stats > Books (Josh, 1 Dec 2026: one Stats page with Music, Podcasts and Books). */
@Composable
fun PodcastStatsBody(vm: AppViewModel) {
    Loaded(vm, "podstats", { vm.server.podcastStats() }) { st ->
        if (st.totalS == 0) { Empty("No podcast listening yet. Your time with podcasts shows here, kept apart from your music."); return@Loaded }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 16.dp)) {
            item { Tiles("Last 7 days" to hm(st.weekS.toDouble()), "Last 30 days" to hm(st.monthS.toDouble()),
                "All time" to hm(st.totalS.toDouble()), "Episodes finished" to st.finished.toString()) }
            item { Heading("The last 30 days") }
            item { Bars(st.days) }
            if (st.shows.isNotEmpty()) item { Heading("Your most listened shows") }
            items(st.shows, key = { it.id }) { x ->
                Line(x.title, hm(x.seconds.toDouble()), { Thumb(x.thumbnail, 48.dp) }) { vm.open(Screen.PodcastPage(x.id, x.title)) }
            }
        }
    }
}

@Composable
fun BookStatsBody(vm: AppViewModel) {
    Loaded(vm, "bookstats", { vm.server.bookStats() }) { st ->
        if (st.totalS <= 0) { Empty("No audiobook listening yet. Your time with books shows here, kept apart from your music."); return@Loaded }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 16.dp)) {
            item { Tiles("Today" to hm(st.todayS), "Last 7 days" to hm(st.weekS), "All time" to hm(st.totalS),
                "Finished" to st.finishedCount.toString(), "Days in a row" to st.streakDays.toString()) }
            item { Heading("The last 30 days") }
            item { Bars(st.days) }
            if (st.books.isNotEmpty()) item { Heading("Most listened") }
            items(st.books, key = { it.book.id }) { x ->
                Line(x.book.title, hm(x.seconds), { BookCover(x.book, 48.dp) }) { vm.open(Screen.BookPage(x.book.id, x.book.title)) }
            }
        }
    }
}

private fun hm(s: Double): String {
    val m = Math.round(s / 60).toInt()
    return if (m >= 60) "${m / 60} h" + (if (m % 60 > 0) " ${m % 60} min" else "") else if (m == 0 && s > 0) "under a minute" else "$m min"
}

@Composable private fun Empty(text: String) =
    Box(Modifier.fillMaxSize().padding(32.dp), Alignment.Center) { Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant) }

@Composable private fun Heading(text: String) =
    Text(text, Modifier.padding(start = 16.dp, top = 20.dp, bottom = 8.dp), style = MaterialTheme.typography.titleMedium)

@Composable
private fun Tiles(vararg tiles: Pair<String, String>) {
    Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        tiles.toList().chunked(2).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { (label, value) ->
                    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shape = RoundedCornerShape(14.dp), modifier = Modifier.weight(1f)) {
                        Column(Modifier.padding(14.dp)) {
                            Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text(value, style = MaterialTheme.typography.titleLarge)
                        }
                    }
                }
                if (row.size == 1) Spacer(Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun Bars(days: List<DayListening>) {
    val max = (days.maxOfOrNull { it.seconds } ?: 0.0).coerceAtLeast(1.0)
    Row(Modifier.fillMaxWidth().height(90.dp).padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(2.dp),
        verticalAlignment = Alignment.Bottom) {
        days.forEach { d ->
            Box(Modifier.weight(1f).fillMaxHeight((d.seconds / max).toFloat().coerceIn(0.02f, 1f))
                .clip(RoundedCornerShape(topStart = 3.dp, topEnd = 3.dp)).background(Accent))
        }
    }
}

@Composable
private fun Line(title: String, value: String, art: @Composable () -> Unit, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        art()
        Spacer(Modifier.width(12.dp))
        Text(title, Modifier.weight(1f), maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyLarge)
        Text(value, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
