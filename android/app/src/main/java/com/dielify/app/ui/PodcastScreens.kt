package com.dielify.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.DownloadForOffline
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.RssFeed
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.TextButton
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dielify.app.net.PodEpisode
import com.dielify.app.net.PodShow
import com.dielify.app.dielify
import com.dielify.app.saved.EpisodeStore
import kotlinx.coroutines.launch

// Podcasts on the phone (1.1 step 4, Josh 30 Nov 2026): the same as the PC's Podcasts section, plus keeping
// episodes on the phone for offline. Episodes never count as music (stats, recaps, mixes).

fun minutesLong(seconds: Double): String {
    val m = Math.round(seconds / 60).toInt()
    return if (m >= 60) "${m / 60} hr" + (if (m % 60 > 0) " ${m % 60} min" else "") else "$m min"
}

/** The Podcasts tab: search, new episodes, your shows, kept on this phone. */
@Composable
fun PodcastsScreen(vm: AppViewModel) {
    var query by rememberSaveable { mutableStateOf("") }
    var searched by rememberSaveable { mutableStateOf("") }
    var version by remember { mutableIntStateOf(0) }
    val kept by EpisodeStore.kept.collectAsStateWithLifecycle()
    var addRss by remember { mutableStateOf(false) }
    if (addRss) RssDialog(vm, { addRss = false }) { version++ }
    Page(vm, "Podcasts", back = false, tabs = true, actions = { TopActions(vm) }) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad)) {
            item {
                Row(Modifier.fillMaxWidth().padding(16.dp, 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(query, { query = it }, singleLine = true, modifier = Modifier.weight(1f),
                        placeholder = { Text("Search for a podcast") })
                    IconButton(onClick = { searched = query.trim() }, enabled = query.isNotBlank()) { Icon(Icons.Filled.Search, "Search") }
                    IconButton(onClick = { addRss = true }) { Icon(Icons.Filled.RssFeed, "Follow by RSS link") }
                }
            }
            if (searched.isNotBlank()) item(key = "results:$searched") {
                Loaded(vm, "podsearch:$searched", { vm.server.podcastSearch(searched).shows }) { shows ->
                    Column {
                        PodSection("Podcasts: “$searched”")
                        if (shows.isEmpty()) PodSmall("No podcasts found.", Modifier.padding(16.dp))
                        shows.forEach { ShowRow(vm, it) }
                    }
                }
            }
            item(key = "new:$version") {
                Loaded(vm, "podnew:$version", { vm.server.newEpisodes() }) { fresh ->
                    if (fresh.episodes.isNotEmpty()) Column {
                        PodSection("New episodes")
                        fresh.episodes.take(15).forEach { (e, show) -> EpisodeRow(vm, e, show, withShow = true) { version++ } }
                    }
                }
            }
            item(key = "mine:$version") {
                Loaded(vm, "podmine:$version", { vm.server.podcasts().shows }) { shows ->
                    Column {
                        PodSection("Your shows")
                        if (shows.isEmpty()) PodSmall("Shows you follow on YouTube Music show here. Search for one above and tap Follow, or add any podcast by its RSS link.",
                            Modifier.padding(16.dp))
                        shows.forEach { ShowRow(vm, it) }
                    }
                }
            }
            if (kept.isNotEmpty()) {
                item { PodSection("On this phone") }
                items(kept.values.sortedByDescending { it.savedAt }, key = { "k${it.id}" }) { k ->
                    val e = PodEpisode(k.id, k.showId, k.title, durationS = k.durationS, thumbnail = k.thumbnail,
                        streamUrl = "/api/podcasts/episodes/${k.id}/stream")
                    EpisodeRow(vm, e, PodShow(k.showId, k.show, thumbnail = k.thumbnail), withShow = true) { version++ }
                }
            }
        }
    }
}

/** Follow any podcast by its RSS feed link: its episodes come straight from the show's own host. */
@Composable
private fun RssDialog(vm: AppViewModel, close: () -> Unit, followed: () -> Unit) {
    var url by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = close,
        title = { Text("Follow by RSS link") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                PodSmall("Paste the podcast's RSS feed link (podcast websites and apps list it). Episodes download " +
                    "straight from the show's own host.")
                OutlinedTextField(url, { url = it }, label = { Text("RSS link") }, singleLine = true, enabled = !busy)
                error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            }
        },
        confirmButton = {
            TextButton(enabled = url.isNotBlank() && !busy, onClick = {
                busy = true; error = null
                scope.launch {
                    runCatching { vm.server.followRss(url.trim()) }
                        .onSuccess { show ->
                            vm.messages.tryEmit("Following ${show.title}")
                            followed(); close()
                            vm.open(Screen.PodcastPage(show.id, show.title))
                        }
                        .onFailure { error = it.message ?: "That didn't work"; busy = false }
                }
            }) { Text(if (busy) "Reading…" else "Follow") }
        },
        dismissButton = { TextButton(onClick = close) { Text("Cancel") } },
    )
}

@Composable
private fun ShowRow(vm: AppViewModel, show: PodShow) {
    Row(Modifier.fillMaxWidth().clickable { vm.open(Screen.PodcastPage(show.id, show.title)) }.padding(16.dp, 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Thumb(show.thumbnail, 56.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(show.title, maxLines = 1, overflow = TextOverflow.Ellipsis, fontWeight = FontWeight.SemiBold)
            PodSmall(listOfNotNull(show.author, if (show.downloaded > 0) "${show.downloaded} on the PC" else null).joinToString(" · "))
        }
    }
}

/** A show: follow it, its episodes. */
@Composable
fun PodcastShowScreen(vm: AppViewModel, page: Screen.PodcastPage) {
    var version by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    Page(vm, page.name) { pad ->
        Loaded(vm, "podshow:${page.id}:$version", { vm.server.podcast(page.id) }) { p ->
            LazyColumn(Modifier.fillMaxSize().padding(pad)) {
                item {
                    PageHeader(vm, "Podcast", p.show.title, listOfNotNull(p.show.author, "${p.episodes.size} episodes").joinToString(" · "),
                        null, thumbnail = p.show.thumbnail) {
                        val next = p.episodes.firstOrNull { !it.played }
                        BigPlay(enabled = next != null) {
                            val list = p.episodes.map { it to p.show }
                            vm.playEpisodes(list, p.episodes.indexOf(next!!))
                        }
                        if (p.show.subscribed) OutlinedButton(onClick = {
                            scope.launch { runCatching { vm.server.followShow(p.show.id, false) }.onFailure { vm.messages.tryEmit(it.message ?: "Couldn't do that") }; version++ }
                        }) { Text("Following") }
                        else Button(onClick = {
                            scope.launch {
                                runCatching { vm.server.followShow(p.show.id, true) }
                                    .onSuccess { vm.messages.tryEmit(if (p.show.id.startsWith("rss-")) "Following" else "Following (also on YouTube Music)") }
                                    .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't do that") }
                                version++
                            }
                        }) { Text("Follow") }
                    }
                    p.show.description?.takeIf { it.isNotBlank() }?.let {
                        Text(it, Modifier.padding(16.dp, 8.dp), maxLines = 5, overflow = TextOverflow.Ellipsis,
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                items(p.episodes, key = { it.id }) { e -> EpisodeRow(vm, e, p.show) { version++ } }
            }
        }
    }
}

@Composable
fun EpisodeRow(vm: AppViewModel, e: PodEpisode, show: PodShow, withShow: Boolean = false, changed: () -> Unit) {
    val kept by EpisodeStore.kept.collectAsStateWithLifecycle()
    val onPhone = kept.containsKey(e.id)
    var menu by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Row(Modifier.fillMaxWidth().clickable { vm.playEpisodes(listOf(e to show), 0) }.padding(16.dp, 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Filled.PlayArrow, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f)) {
            Text(e.title, maxLines = 2, overflow = TextOverflow.Ellipsis, fontWeight = FontWeight.SemiBold,
                color = if (e.played) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface)
            val left = e.durationS?.takeIf { e.positionS > 5 && !e.played }?.let { minutesLong(maxOf(60.0, it - e.positionS)) + " left" }
            PodSmall(listOfNotNull(
                if (withShow) show.title else null,
                when { e.played -> "Played"; left != null -> left; else -> "New" },
                e.date, e.durationS?.let { minutesLong(it.toDouble()) },
                if (onPhone) "on this phone" else if (e.downloaded) "on the PC" else null,
            ).joinToString(" · "))
            if (left != null && e.durationS != null) LinearProgressIndicator(
                progress = { (e.positionS / e.durationS).toFloat().coerceIn(0f, 1f) },
                modifier = Modifier.width(120.dp).padding(top = 4.dp),
            )
        }
        if (onPhone) Icon(Icons.Filled.CheckCircle, "On this phone", tint = MaterialTheme.colorScheme.primary)
        Box {
            IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "More") }
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                DropdownMenuItem(text = { Text("Play next") }, onClick = { menu = false; vm.queueEpisode(e, show, true) })
                DropdownMenuItem(text = { Text("Add to queue") }, onClick = { menu = false; vm.queueEpisode(e, show, false) })
                DropdownMenuItem(text = { Text(if (e.played) "Mark as not played" else "Mark as played") }, onClick = {
                    menu = false
                    scope.launch { runCatching { vm.server.episodeProgress(e.id, 0.0, null, !e.played) }; changed() }
                })
                if (onPhone) DropdownMenuItem(text = { Text("Remove from this phone") }, onClick = { menu = false; EpisodeStore.remove(e.id) })
                else DropdownMenuItem(text = { Text("Keep on this phone") },
                    leadingIcon = { Icon(Icons.Filled.DownloadForOffline, null) }, onClick = {
                        menu = false
                        vm.messages.tryEmit("Saving the episode on this phone…")
                        scope.launch {
                            runCatching { EpisodeStore.keep(vm.server, e, show) }
                                .onSuccess { vm.messages.tryEmit("On this phone: you can play it with no connection") }
                                .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't save it") }
                        }
                    })
                if (!e.downloaded) DropdownMenuItem(text = { Text("Keep on the PC") }, onClick = {
                    menu = false
                    scope.launch {
                        runCatching { vm.server.downloadEpisodeOnPc(e.id, show.id) }
                            .onSuccess { vm.messages.tryEmit("Downloading it on the PC") }
                            .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't do that") }
                    }
                })
            }
        }
    }
}

@Composable
private fun PodSection(title: String) = Text(
    title, Modifier.padding(16.dp, 16.dp, 16.dp, 4.dp), style = MaterialTheme.typography.titleMedium,
)

@Composable
private fun PodSmall(text: String, modifier: Modifier = Modifier) = Text(
    text, modifier, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    maxLines = 2, overflow = TextOverflow.Ellipsis,
)

/** Now playing for an episode: back 15, forward 30, speed, skip silence. */
@Composable
fun EpisodeControls(vm: AppViewModel) {
    val prefs = androidx.compose.ui.platform.LocalContext.current.dielify.levelPrefs
    var speed by remember { mutableStateOf(prefs.getFloat(com.dielify.app.playback.PlaybackService.POD_SPEED, 1f)) }
    var silence by remember { mutableStateOf(prefs.getBoolean(com.dielify.app.playback.PlaybackService.POD_SKIP_SILENCE, false)) }
    val speeds = listOf(0.75f, 1f, 1.25f, 1.5f, 1.75f, 2f)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
        verticalAlignment = Alignment.CenterVertically) {
        OutlinedButton(onClick = { vm.skipBy(-15) }) { Text("−15 s") }
        OutlinedButton(onClick = { vm.skipBy(30) }) { Text("+30 s") }
        OutlinedButton(onClick = {
            speed = speeds[(speeds.indexOf(speed).coerceAtLeast(0) + 1) % speeds.size]
            prefs.edit().putFloat(com.dielify.app.playback.PlaybackService.POD_SPEED, speed).apply()
        }) { Text("${if (speed % 1f == 0f) speed.toInt() else speed}×") }
        OutlinedButton(onClick = {
            silence = !silence
            prefs.edit().putBoolean(com.dielify.app.playback.PlaybackService.POD_SKIP_SILENCE, silence).apply()
            vm.messages.tryEmit(if (silence) "Skipping silences in podcasts" else "Not skipping silences")
        }) { Text(if (silence) "Silences: skip" else "Silences: keep") }
    }
}
