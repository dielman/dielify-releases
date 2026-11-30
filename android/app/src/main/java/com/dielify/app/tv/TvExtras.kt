package com.dielify.app.tv

import androidx.compose.foundation.background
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
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.dielify.app.net.ApiError
import com.dielify.app.net.Approval
import com.dielify.app.net.DayListening
import com.dielify.app.net.Download
import com.dielify.app.net.DownloadList
import com.dielify.app.net.Item
import com.dielify.app.ui.Accent
import com.dielify.app.ui.AppViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// 1.0.11 (Josh, 1 Dec 2026): the TV gets the phone's Stats and Downloads pages, sized for the remote.

/** Your stats: Music (this week / month / year / all time), Podcasts, Books. */
@Composable
fun TvStats(vm: AppViewModel, nav: TvNav) {
    var kind by remember { mutableStateOf("music") }
    var period by remember { mutableStateOf("month") }
    val first = remember { FocusRequester() }
    Column(Modifier.fillMaxSize().padding(top = TvPadV)) {
        Text("Your stats", style = MaterialTheme.typography.headlineLarge, modifier = Modifier.padding(horizontal = TvPadH))
        Spacer(Modifier.height(12.dp))
        Box(Modifier.padding(horizontal = TvPadH)) {
            TvActions {
                listOf("music" to "Music", "podcasts" to "Podcasts", "books" to "Books").forEachIndexed { i, (k, label) ->
                    TvButton(label, modifier = if (i == 0) Modifier.focusRequester(first) else Modifier, primary = kind == k) { kind = k }
                }
                if (kind == "music") {
                    Spacer(Modifier.width(18.dp))
                    listOf("week" to "This week", "month" to "This month", "year" to "This year", "all" to "All time").forEach { (p, label) ->
                        TvButton(label, primary = period == p) { period = p }
                    }
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        when (kind) {
            "podcasts" -> TvLoaded("tv-podstats", { vm.server.podcastStats() }) { st ->
                if (st.totalS == 0) TvMessage("No podcast listening yet.")
                else StatsList(
                    tiles = listOf("Last 7 days" to hm(st.weekS.toDouble()), "Last 30 days" to hm(st.monthS.toDouble()),
                        "All time" to hm(st.totalS.toDouble()), "Episodes finished" to st.finished.toString()),
                    days = st.days, heading = "Your most listened shows",
                ) {
                    items(st.shows, key = { it.id }) { x ->
                        TvSongRow(null, x.title, "", hm(x.seconds.toDouble())) { nav.open(TvPage.Podcast(x.id, x.title)) }
                    }
                }
            }
            "books" -> TvLoaded("tv-bookstats", { vm.server.bookStats() }) { st ->
                if (st.totalS <= 0) TvMessage("No audiobook listening yet.")
                else StatsList(
                    tiles = listOf("Today" to hm(st.todayS), "Last 7 days" to hm(st.weekS), "All time" to hm(st.totalS),
                        "Finished" to st.finishedCount.toString(), "Days in a row" to st.streakDays.toString()),
                    days = st.days, heading = "Most listened",
                ) {
                    items(st.books, key = { it.book.id }) { x ->
                        TvSongRow(null, x.book.title, x.book.authors.joinToString(", "), hm(x.seconds)) {
                            nav.open(TvPage.Book(x.book.id, x.book.title))
                        }
                    }
                }
            }
            else -> TvLoaded("tv-stats-$period", { vm.server.stats(period) }) { st ->
                if (st.plays == 0) TvMessage(if (st.historyStarts == null) "No plays recorded yet." else "Nothing played in this period.")
                else StatsList(
                    tiles = listOf("Listened" to hm(st.minutes * 60.0), "Plays" to st.plays.toString(),
                        "Songs" to st.songs.toString(), "Artists" to st.artists.toString()),
                    days = null, heading = "Top songs",
                ) {
                    itemsIndexed(st.topSongs, key = { i, s -> "s$i" + s.title }) { i, s ->
                        TvSongRow(i + 1, s.title, listOfNotNull(s.artist, s.album).joinToString(" · "), "${s.plays}×") {
                            val list = st.topSongs.mapNotNull { x ->
                                x.videoId?.let { Item("song", it, x.title, listOfNotNull(x.artist), x.album, thumbnail = x.thumbnail,
                                    libraryTrackId = x.trackId) }
                            }
                            val start = list.firstOrNull { it.id == s.videoId }
                            nav.playAnd {
                                if (start != null) vm.openItem(start, list) else s.trackId?.let { vm.playLibrary(listOf(it)) }
                            }
                        }
                    }
                    item { Heading("Top artists") }
                    itemsIndexed(st.topArtists, key = { i, a -> "a$i" + a.name }) { i, a ->
                        TvSongRow(i + 1, a.name, "${a.minutes} min", "${a.plays}×") {
                            a.artistId?.let { nav.open(TvPage.Artist(it, a.name)) }
                        }
                    }
                    item { Heading("Top albums") }
                    itemsIndexed(st.topAlbums, key = { i, a -> "al$i" + a.name }) { i, a ->
                        TvSongRow(i + 1, a.name, a.artist ?: "", "${a.plays}×") {
                            a.albumId?.let { nav.open(TvPage.Album(it, a.name)) }
                        }
                    }
                }
            }
        }
    }
    LaunchedEffect(Unit) { runCatching { first.requestFocus() } }
}

@Composable
private fun StatsList(
    tiles: List<Pair<String, String>>,
    days: List<DayListening>?,
    heading: String,
    rows: androidx.compose.foundation.lazy.LazyListScope.() -> Unit,
) {
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = TvPadH, end = TvPadH, bottom = TvPadV),
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        item {
            Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                tiles.forEach { (label, value) ->
                    Column(Modifier.weight(1f).clip(RoundedCornerShape(14.dp)).background(Color.White.copy(alpha = 0.08f)).padding(14.dp)) {
                        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(value, style = MaterialTheme.typography.titleLarge, maxLines = 1)
                    }
                }
            }
        }
        if (days != null) {
            item { Heading("The last 30 days") }
            item { Bars(days) }
        }
        item { Heading(heading) }
        rows()
    }
}

@Composable
private fun Heading(text: String) =
    Text(text, style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(top = 14.dp, bottom = 4.dp))

@Composable
private fun Bars(days: List<DayListening>) {
    val max = (days.maxOfOrNull { it.seconds } ?: 0.0).coerceAtLeast(1.0)
    Row(Modifier.fillMaxWidth().height(80.dp), horizontalArrangement = Arrangement.spacedBy(3.dp), verticalAlignment = Alignment.Bottom) {
        days.forEach { d ->
            Box(Modifier.weight(1f).fillMaxHeight((d.seconds / max).toFloat().coerceIn(0.02f, 1f))
                .clip(RoundedCornerShape(topStart = 3.dp, topEnd = 3.dp)).background(Accent))
        }
    }
}

private fun hm(s: Double): String {
    val m = Math.round(s / 60).toInt()
    return if (m >= 60) "${m / 60} h" + (if (m % 60 > 0) " ${m % 60} min" else "") else if (m == 0 && s > 0) "under a minute" else "$m min"
}

/** Downloads on the PC: now, waiting in line (move up / cancel / cancel all), finished, and a parent's OK for a kid's requests. */
@Composable
fun TvDownloads(vm: AppViewModel) {
    var active by remember { mutableStateOf<DownloadList?>(null) }
    var finished by remember { mutableStateOf<List<Download>>(emptyList()) }
    var forMe by remember { mutableStateOf<List<Approval>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var tick by remember { mutableIntStateOf(0) }
    var askCancelAll by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val first = remember { FocusRequester() }
    fun act(what: String, block: suspend () -> Unit) = scope.launch {
        try { block() } catch (e: ApiError) { vm.messages.tryEmit(e.message ?: "Couldn't $what") }
        tick++
        delay(300)
        runCatching { first.requestFocus() }   // the button pressed may be gone (moved / cancelled): stay on this page
    }
    LaunchedEffect(tick) {
        while (true) {
            try {
                val a = vm.server.activeDownloads()
                active = a
                vm.setDownloadCount(a.activeTotal ?: 0)
                finished = vm.server.finishedDownloads().downloads
                forMe = runCatching { vm.server.approvals().approvals }.getOrDefault(emptyList())   // kids: 403
                error = null
            } catch (e: ApiError) {
                if (e.code == 401) vm.tokenRejected()
                error = e.message
            }
            delay(if ((active?.activeTotal ?: 0) > 0) 2_000 else 5_000)
        }
    }
    val a = active ?: return TvMessage(error ?: "Loading…")
    val running = a.downloads.firstOrNull { it.status == "downloading" || it.status == "processing" }
    val waiting = a.downloads.filter { it.status == "queued" }
    val asked = a.downloads.filter { it.status == "approval" }
    val total = a.activeTotal ?: a.downloads.size
    val pace = a.secondsPerSong ?: 20.0
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = TvPadH, vertical = TvPadV),
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        item { Text("Downloads", style = MaterialTheme.typography.headlineLarge) }
        item {
            Text(when {
                error != null -> error!!
                total == 0 -> "Nothing downloading. Songs you play or pick download to the PC."
                else -> "$total to go · about ${minutes(total * pace)} left"
            }, color = if (error != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(bottom = 8.dp))
        }
        item {
            TvActions {
                // something to land on first, whatever the lists hold
                TvButton("Clear finished", modifier = Modifier.focusRequester(first)) { act("clear") { vm.server.clearFinishedDownloads() } }
                if (finished.any { it.status == "failed" }) TvButton("Clear failed") { act("clear") { vm.server.clearFailedDownloads() } }
                if (waiting.isNotEmpty()) {
                    if (askCancelAll) {
                        TvButton("Yes, cancel all ${waiting.size + (total - a.downloads.size).coerceAtLeast(0)}", primary = true) {
                            askCancelAll = false
                            act("cancel") { vm.messages.tryEmit("Cancelled ${vm.server.cancelAllDownloads()} downloads") }
                        }
                        TvButton("Keep them") { askCancelAll = false }
                    } else TvButton("Cancel all") { askCancelAll = true }
                }
            }
        }
        if (forMe.isNotEmpty()) {
            item { Heading("Waiting for your OK") }
            items(forMe, key = { "ok${it.id}" }) { x ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Column(Modifier.weight(1f)) {
                        Text(x.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Small("${x.person} asked" + (x.artist?.let { " · $it" } ?: ""))
                    }
                    TvButton("Allow", Icons.Filled.Check, primary = true) { act("allow") { forMe = vm.server.decideApprovals(listOf(x.id), true).approvals } }
                    TvButton("No", Icons.Filled.Close) { act("refuse") { forMe = vm.server.decideApprovals(listOf(x.id), false).approvals } }
                }
            }
        }
        if (asked.isNotEmpty()) {
            item { Heading("Waiting for a parent's OK") }
            items(asked, key = { "a${it.id}" }) { d ->
                DownloadLine(d, "A parent will say yes or no", onCancel = { act("cancel") { vm.server.cancelDownload(d.id) } })
            }
        }
        if (running != null) {
            item { Heading("Now") }
            item(key = "run${running.id}") {
                Column {
                    DownloadLine(running, if (running.status == "processing") "Saving to the library…" else "${(running.progress * 100).toInt()}%",
                        onCancel = { act("cancel") { vm.server.cancelDownload(running.id) } })
                    LinearProgressIndicator(progress = { running.progress.toFloat() }, modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp))
                }
            }
        }
        if (waiting.isNotEmpty()) {
            item { Heading("Waiting in line") }
            itemsIndexed(waiting, key = { _, d -> "w${d.id}" }) { i, d ->
                val pos = i + 1
                DownloadLine(d, "#$pos · in about ${minutes(pos * pace)}" + (if (d.next) " · next" else "") + (d.error?.let { " · $it" } ?: ""),
                    onMoveUp = if (pos > 1 && !d.next) ({ act("move it") { vm.server.moveDownloadNext(d.id) } }) else null,
                    onCancel = { act("cancel") { vm.server.cancelDownload(d.id) } })
            }
            if (total > a.downloads.size) item { Small("…and ${total - a.downloads.size} more") }
        }
        if (finished.isNotEmpty()) {
            item { Heading("Finished") }
            items(finished, key = { "f${it.id}" }) { d ->
                val line = when (d.status) {
                    "done" -> "Done"
                    "cancelled" -> "Cancelled"
                    else -> "Failed: ${d.error ?: "unknown error"}"
                }
                TvSongRow(null, d.title, listOfNotNull(d.artist, line).joinToString(" · "), "") {
                    d.trackId?.let { vm.playLibrary(listOf(it)) }
                }
            }
        }
    }
    LaunchedEffect(Unit) { runCatching { first.requestFocus() } }
}

@Composable
private fun DownloadLine(d: Download, line: String, onMoveUp: (() -> Unit)? = null, onCancel: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Column(Modifier.weight(1f)) {
            Text(d.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Small(listOfNotNull(d.artist, line).joinToString(" · "))
        }
        onMoveUp?.let { TvIconButton(Icons.Filled.KeyboardArrowUp, "Download next", size = 40.dp, onClick = it) }
        TvIconButton(Icons.Filled.Close, "Cancel", size = 40.dp, onClick = onCancel)
    }
}

@Composable
private fun Small(text: String) = Text(text, style = MaterialTheme.typography.bodySmall,
    color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)

private fun minutes(seconds: Double): String {
    val m = (seconds / 60).toInt()
    return when {
        m < 1 -> "a minute"
        m < 60 -> "$m min"
        else -> "${m / 60} h ${m % 60} min"
    }
}
