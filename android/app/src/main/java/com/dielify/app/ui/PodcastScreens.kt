package com.dielify.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.PlaylistAdd
import androidx.compose.material.icons.automirrored.filled.PlaylistPlay
import androidx.compose.material.icons.filled.BookmarkAdd
import androidx.compose.material.icons.filled.BookmarkRemove
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Computer
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.DownloadDone
import androidx.compose.material.icons.filled.DownloadForOffline
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PhoneAndroid
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Podcasts
import androidx.compose.material.icons.filled.Replay
import androidx.compose.material.icons.filled.RssFeed
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Speed
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Badge
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withLink
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dielify.app.dielify
import com.dielify.app.net.PodEpisode
import com.dielify.app.net.PodNewEpisode
import com.dielify.app.net.PodShow
import com.dielify.app.playback.PlaybackService
import com.dielify.app.saved.EpisodeStore
import kotlinx.coroutines.launch

// Podcasts on the phone (1.1; rebuilt 30 Nov 2026 after Josh: "half baked at best... do a fuck load better").
// Laid out the way the big podcast apps do it: carry on listening first, your shows as covers with new-episode
// badges, rich episode cards (show, date, title, notes, a play button that says how long is left, keep on the
// phone with progress, Up next, played), a show page with sorting and "hide played", an episode page with its
// notes, and a page for what's kept on the phone. Episodes never count as music (stats, recaps, mixes).

fun minutesLong(seconds: Double): String {
    val m = Math.round(seconds / 60).toInt()
    if (m < 1 && seconds > 0) return "1 min"
    return if (m >= 60) "${m / 60} hr" + (if (m % 60 > 0) " ${m % 60} min" else "") else "$m min"
}

private fun plainText(s: String?): String = (s ?: "")
    .replace(Regex("<br\\s*/?>|</p>", RegexOption.IGNORE_CASE), "\n").replace(Regex("<[^>]+>"), "")
    .replace("&amp;", "&").replace("&quot;", "\"").replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">")
    .replace("&nbsp;", " ").replace(Regex("\n{3,}"), "\n\n").trim()

private fun oneLine(s: String?) = plainText(s).replace(Regex("\\s+"), " ")

/** Show notes: web links open, and times like 04:10 or 1:02:30 jump there (like the big podcast apps). */
private fun linked(text: String, onTime: (Double) -> Unit): AnnotatedString = buildAnnotatedString {
    val found = Regex("https?://[^\\s)\\]>\"]+|\\b(?:(\\d{1,2}):)?([0-5]?\\d):([0-5]\\d)\\b").findAll(text).toList()
    var at = 0
    val style = TextLinkStyles(SpanStyle(color = Accent))
    for (m in found) {
        append(text.substring(at, m.range.first))
        if (m.value.startsWith("http")) withLink(LinkAnnotation.Url(m.value.trimEnd('.', ','), style)) { append(m.value) }
        else {
            val (h, mm, ss) = m.destructured
            val secs = (h.toIntOrNull() ?: 0) * 3600.0 + mm.toInt() * 60 + ss.toInt()
            withLink(LinkAnnotation.Clickable("t$secs", style) { onTime(secs) }) { append(m.value) }
        }
        at = m.range.last + 1
    }
    append(text.substring(at))
}

private fun PodEpisode.started() = !played && positionS > 5
private fun PodEpisode.leftS(): Double? = durationS?.let { maxOf(0.0, it - positionS) }
private fun PodEpisode.label(): String = when {
    played -> "Played"
    started() && durationS != null -> minutesLong(maxOf(60.0, leftS()!!)) + " left"
    durationS != null -> minutesLong(durationS.toDouble())
    else -> "Play"
}

private fun keptEpisode(k: EpisodeStore.Kept) = PodEpisode(k.id, k.showId, k.title, durationS = k.durationS,
    thumbnail = k.thumbnail, streamUrl = "/api/podcasts/episodes/${k.id}/stream")

private val CATEGORIES = listOf("Comedy", "News", "True crime", "Science", "History", "Sport", "Business", "Health",
    "Technology", "Society & culture", "Kids & family", "Music")

// --- the Podcasts tab --------------------------------------------------------------------------------------

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PodcastsScreen(vm: AppViewModel) {
    var query by rememberSaveable { mutableStateOf("") }
    var searched by rememberSaveable { mutableStateOf("") }
    var version by remember { mutableIntStateOf(0) }
    val kept by EpisodeStore.kept.collectAsStateWithLifecycle()
    var addRss by remember { mutableStateOf(false) }
    if (addRss) RssDialog(vm, { addRss = false }) { version++ }
    val search = { q: String -> query = q; searched = q.trim() }
    Page(vm, "Podcasts", back = false, tabs = true, actions = { TopActions(vm) }) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
            item(key = "search") {
                Row(Modifier.fillMaxWidth().padding(16.dp, 4.dp, 8.dp, 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(
                        query, { query = it }, singleLine = true, modifier = Modifier.weight(1f),
                        shape = RoundedCornerShape(28.dp), placeholder = { Text("Search podcasts") },
                        leadingIcon = { Icon(Icons.Filled.Search, null) },
                        trailingIcon = {
                            if (query.isNotEmpty() || searched.isNotEmpty()) IconButton(onClick = { query = ""; searched = "" }) {
                                Icon(Icons.Filled.Close, "Clear the search")
                            }
                        },
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                        keyboardActions = KeyboardActions(onSearch = { search(query) }),
                    )
                    IconButton(onClick = { addRss = true }) { Icon(Icons.Filled.RssFeed, "Follow a podcast by its RSS link") }
                }
            }
            if (searched.isNotBlank()) {
                item(key = "results:$searched") {
                    Loaded(vm, "podsearch:$searched", { vm.server.podcastSearch(searched).shows }) { shows ->
                        Column {
                            SectionTitle("Podcasts for “$searched”")
                            if (shows.isEmpty()) Quiet("Nothing found. Try other words, or add the show by its RSS link.", Modifier.padding(16.dp))
                            ShowGrid(vm, shows)
                        }
                    }
                }
                return@LazyColumn
            }
            item(key = "home:$version") {
                Loaded(vm, "podhome:$version", {
                    val later = runCatching { vm.server.podcastLater() }.getOrDefault(emptyList())
                    vm.laterIds.value = later.map { it.episode.id }.toSet()
                    vm.server.podcastHome() to later
                }, cacheMs = 60_000) { (home, later) ->
                    Column {
                        if (home.shows.isEmpty() && home.continueListening.isEmpty() && later.isEmpty()) {
                            EmptyPodcasts(search)
                            return@Column
                        }
                        if (home.continueListening.isNotEmpty()) {
                            SectionTitle("Continue listening")
                            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                items(home.continueListening, key = { "c" + it.episode.id }) { x -> ContinueCard(vm, x) }
                            }
                        }
                        val laterNow by vm.laterIds.collectAsStateWithLifecycle()
                        val shown = later.filter { it.episode.id in laterNow }
                        if (shown.isNotEmpty()) {   // Episodes for later (the same list as YouTube Music's)
                            SectionTitle("Saved for later")
                            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                items(shown, key = { "l" + it.episode.id }) { x -> ContinueCard(vm, x) }
                            }
                        }
                        if (home.shows.isNotEmpty()) {
                            SectionTitle("Your shows", action = "See all") { vm.open(Screen.PodcastShows) }
                            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                items(home.shows, key = { "s" + it.id }) { s -> ShowCover(vm, s, 116.dp) }
                            }
                        }
                        SectionTitle("New episodes", action = if (home.new.size > 1) "Play all" else null) {
                            vm.playEpisodes(home.new.map { it.episode to it.show }, 0)
                        }
                        if (home.new.isEmpty()) Quiet("You're all caught up. New episodes of your shows show up here (the newest 3 of each also download to the PC by themselves).",
                            Modifier.padding(horizontal = 16.dp))
                        val list = home.new.map { it.episode to it.show }
                        home.new.take(30).forEachIndexed { i, x ->
                            if (i > 0) HorizontalDivider(Modifier.padding(start = 16.dp), color = MaterialTheme.colorScheme.outlineVariant)
                            EpisodeCard(vm, x.episode, x.show, withShow = true, onPlay = { vm.playEpisodes(list, i) }) { version++ }
                        }
                    }
                }
            }
            item(key = "phone") { OnPhoneRow(vm, kept) }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EmptyPodcasts(search: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(24.dp, 32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(88.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primaryContainer), Alignment.Center) {
            Icon(Icons.Filled.Podcasts, null, Modifier.size(44.dp), tint = Accent)
        }
        Spacer(Modifier.height(16.dp))
        Text("Find your next favourite show", style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
        Text("Follow shows and their new episodes wait here for you, on every device. Shows you follow on YouTube Music appear by themselves.",
            Modifier.padding(top = 6.dp), style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(18.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            CATEGORIES.forEach { c -> AssistChip(onClick = { search(c) }, label = { Text(c) }) }
        }
    }
}

@Composable
private fun SectionTitle(title: String, action: String? = null, onAction: () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 22.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
        if (action != null) TextButton(onClick = onAction) { Text(action) }
    }
}

@Composable
private fun Quiet(text: String, modifier: Modifier = Modifier, lines: Int = 3) = Text(
    text, modifier, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    maxLines = lines, overflow = TextOverflow.Ellipsis,
)

/** A started episode: cover, show, title, how far, and a play button. */
@Composable
internal fun ContinueCard(vm: AppViewModel, x: PodNewEpisode) {
    val e = x.episode
    val p by vm.player.collectAsStateWithLifecycle()
    val now = p.episodeId == e.id
    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shape = RoundedCornerShape(16.dp),
        modifier = Modifier.width(300.dp).clickable { vm.open(Screen.EpisodePage(e.id, x.show.id, e.title)) }) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Thumb(e.thumbnail ?: x.show.thumbnail, 76.dp)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(x.show.title, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(e.title, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface)
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    ProgressLine(e, Modifier.width(64.dp))
                    Spacer(Modifier.width(8.dp))
                    Text(e.label(), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Spacer(Modifier.width(8.dp))
            RoundPlay(now && p.isPlaying, 44.dp) {
                if (now) vm.togglePlay() else vm.playEpisodes(listOf(e to x.show), 0)
            }
        }
    }
}

@Composable
private fun ProgressLine(e: PodEpisode, modifier: Modifier) {
    val f = e.durationS?.takeIf { it > 0 }?.let { (e.positionS / it).toFloat().coerceIn(0f, 1f) } ?: 0f
    Box(modifier.height(4.dp).clip(RoundedCornerShape(2.dp)).background(Color.White.copy(alpha = 0.16f))) {
        Box(Modifier.fillMaxWidth(f).height(4.dp).background(Accent))
    }
}

@Composable
private fun RoundPlay(playing: Boolean, size: Dp, onClick: () -> Unit) {
    Box(Modifier.size(size).clip(CircleShape).background(Accent).clickable(onClick = onClick), Alignment.Center) {
        Icon(if (playing) Icons.Filled.Pause else Icons.Filled.PlayArrow, if (playing) "Pause" else "Play",
            Modifier.size(size * 0.55f), tint = Color.White)
    }
}

/** A show's cover with its name, and how many new episodes it has. */
@Composable
private fun ShowCover(vm: AppViewModel, s: PodShow, size: Dp?, modifier: Modifier = Modifier) {
    Column(modifier.then(if (size != null) Modifier.width(size) else Modifier).clickable { vm.open(Screen.PodcastPage(s.id, s.title)) }) {
        Box {
            if (size != null) Thumb(s.thumbnail, size) else Box(Modifier.fillMaxWidth().aspectRatio(1f)) { Thumb(s.thumbnail, null, modifier = Modifier.fillMaxSize()) }
            if (s.newCount > 0) Badge(Modifier.align(Alignment.TopEnd).offset((-6).dp, 6.dp), containerColor = Accent) {
                Text(if (s.newCount > 99) "99+" else s.newCount.toString(), fontSize = 12.sp, fontWeight = FontWeight.Bold)
            }
        }
        Text(s.title, Modifier.padding(top = 6.dp), maxLines = 2, overflow = TextOverflow.Ellipsis,
            style = MaterialTheme.typography.labelLarge)
        s.author?.let {
            Text(it, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** Search results: covers, three to a row. */
@Composable
private fun ShowGrid(vm: AppViewModel, shows: List<PodShow>) {
    Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        shows.chunked(3).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                row.forEach { s ->
                    Box(Modifier.weight(1f)) {
                        ShowCover(vm, s, null)
                        if (s.subscribed) Icon(Icons.Filled.CheckCircle, "Following", Modifier.align(Alignment.TopEnd).padding(6.dp)
                            .background(Bg, CircleShape), tint = Accent)
                    }
                }
                repeat(3 - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

@Composable
private fun OnPhoneRow(vm: AppViewModel, kept: Map<String, EpisodeStore.Kept>) {
    if (kept.isEmpty()) return
    val size = kept.values.sumOf { it.size }
    Surface(color = MaterialTheme.colorScheme.surfaceContainer, shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth().padding(16.dp, 24.dp, 16.dp, 0.dp).clickable { vm.open(Screen.PodcastOnPhone) }) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.PhoneAndroid, null, tint = Accent)
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text("On this phone", style = MaterialTheme.typography.titleSmall)
                Quiet("${kept.size} episode${if (kept.size == 1) "" else "s"} · ${formatBytes(size)} · play with no connection")
            }
            Icon(Icons.Filled.ChevronRight, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

// --- an episode as a card ------------------------------------------------------------------------------------

/**
 * One episode: (show ·) date, title, the start of its notes; a play button that says how long it is or how much is
 * left (and shows when it's the one playing); Up next; keep on this phone (with progress); played; more.
 * Tapping the card opens the episode's page.
 */
@Composable
fun EpisodeCard(vm: AppViewModel, e: PodEpisode, show: PodShow, withShow: Boolean = false, onPlay: (() -> Unit)? = null,
                changed: () -> Unit) {
    val p by vm.player.collectAsStateWithLifecycle()
    val now = p.episodeId == e.id
    var played by remember(e.id, e.played) { mutableStateOf(e.played) }
    val scope = rememberCoroutineScope()
    val dim = played && !now
    Column(Modifier.fillMaxWidth().clickable { vm.open(Screen.EpisodePage(e.id, show.id, e.title)) }.padding(16.dp, 12.dp, 8.dp, 6.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            Thumb(e.thumbnail ?: show.thumbnail, 60.dp)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f).padding(end = 8.dp)) {
                val meta = listOfNotNull(if (withShow) show.title else null, e.age).joinToString(" · ")
                if (meta.isNotBlank()) Text(meta.uppercase(), maxLines = 1, overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(e.title, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall,
                    color = if (dim) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.padding(top = 2.dp))
                oneLine(e.description).takeIf { it.isNotBlank() }?.let { Quiet(it, Modifier.padding(top = 4.dp), lines = 2) }
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            PlayPill(e.copy(played = played), now, now && p.isPlaying) {
                when {
                    now -> vm.togglePlay()
                    onPlay != null -> onPlay()
                    else -> vm.playEpisodes(listOf(e to show), 0)
                }
            }
            if (e.started() && !played) { Spacer(Modifier.width(10.dp)); ProgressLine(e, Modifier.width(56.dp)) }
            Spacer(Modifier.weight(1f))
            IconButton(onClick = { vm.queueEpisode(e, show, false) }) {
                Icon(Icons.AutoMirrored.Filled.PlaylistAdd, "Add to Up next", tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            KeepButton(vm, e, show)
            IconButton(onClick = {
                val to = !played
                played = to
                scope.launch {
                    runCatching { vm.server.episodeProgress(e.id, 0.0, null, to) }
                        .onSuccess { vm.messages.tryEmit(if (to) "Marked as played" else "Marked as not played"); changed() }
                        .onFailure { played = !to; vm.messages.tryEmit(it.message ?: "Couldn't do that") }
                }
            }) {
                if (played) Icon(Icons.Filled.CheckCircle, "Played (tap: not played)", tint = Accent)
                else Icon(Icons.Outlined.CheckCircle, "Mark as played", tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            EpisodeMenu(vm, e, show, withShow)
        }
    }
}

/** Play / Resume / Playing: how long it is, or how much is left. */
@Composable
private fun PlayPill(e: PodEpisode, current: Boolean, playing: Boolean, onClick: () -> Unit) {
    Surface(
        color = if (current) Accent else MaterialTheme.colorScheme.surfaceContainerHighest, shape = CircleShape,
        modifier = Modifier.clip(CircleShape).clickable(onClick = onClick),
    ) {
        Row(Modifier.padding(start = 10.dp, end = 14.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            when {
                playing -> PlayingBars(true, color = Color.White, size = 14.dp)
                else -> Icon(Icons.Filled.PlayArrow, null, Modifier.size(18.dp), tint = if (current) Color.White else MaterialTheme.colorScheme.onSurface)
            }
            Spacer(Modifier.width(6.dp))
            Text(if (current && !playing) "Paused · ${e.label()}" else e.label(), style = MaterialTheme.typography.labelLarge,
                color = if (current) Color.White else MaterialTheme.colorScheme.onSurface)
        }
    }
}

/** Keep on this phone: an arrow; a ring while it copies; a tick once it's here. */
@Composable
private fun KeepButton(vm: AppViewModel, e: PodEpisode, show: PodShow) {
    val kept by EpisodeStore.kept.collectAsStateWithLifecycle()
    val saving by EpisodeStore.saving.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    var ask by remember { mutableStateOf(false) }
    val progress = saving[e.id]
    when {
        progress != null -> Box(Modifier.size(48.dp), Alignment.Center) {
            if (progress > 0f) CircularProgressIndicator(progress = { progress }, Modifier.size(22.dp), strokeWidth = 2.5.dp)
            else CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.5.dp)
        }
        kept.containsKey(e.id) -> IconButton(onClick = { ask = true }) { Icon(Icons.Filled.DownloadDone, "On this phone (tap to remove)", tint = Accent) }
        else -> IconButton(onClick = {
            scope.launch {
                runCatching { EpisodeStore.keep(vm.server, e, show) }
                    .onSuccess { vm.messages.tryEmit("On this phone: it plays with no connection") }
                    .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't save it") }
            }
        }) { Icon(Icons.Filled.DownloadForOffline, "Keep on this phone", tint = MaterialTheme.colorScheme.onSurfaceVariant) }
    }
    if (ask) AlertDialog(
        onDismissRequest = { ask = false },
        title = { Text("Remove from this phone?") },
        text = { Text("“${e.title}” stays on the PC and you can still stream it.") },
        confirmButton = { TextButton(onClick = { ask = false; EpisodeStore.remove(e.id) }) { Text("Remove") } },
        dismissButton = { TextButton(onClick = { ask = false }) { Text("Keep it") } },
    )
}

@Composable
private fun EpisodeMenu(vm: AppViewModel, e: PodEpisode, show: PodShow, withShow: Boolean) {
    var menu by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Box {
        IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "More", tint = MaterialTheme.colorScheme.onSurfaceVariant) }
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("Play next") }, leadingIcon = { Icon(Icons.AutoMirrored.Filled.PlaylistPlay, null) },
                onClick = { menu = false; vm.queueEpisode(e, show, true) })
            val later by vm.laterIds.collectAsStateWithLifecycle()
            val saved = e.id in later
            DropdownMenuItem(text = { Text(if (saved) "Take off Episodes for later" else "Save for later") },
                leadingIcon = { Icon(if (saved) Icons.Filled.BookmarkRemove else Icons.Filled.BookmarkAdd, null) },
                onClick = { menu = false; vm.setLater(e, !saved) })
            if (withShow) DropdownMenuItem(text = { Text("Go to the show") }, leadingIcon = { Icon(Icons.Filled.Podcasts, null) },
                onClick = { menu = false; vm.open(Screen.PodcastPage(show.id, show.title)) })
            if (!e.downloaded) DropdownMenuItem(text = { Text("Keep on the PC") }, leadingIcon = { Icon(Icons.Filled.Computer, null) }, onClick = {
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

// --- a show --------------------------------------------------------------------------------------------------

@Composable
fun PodcastShowScreen(vm: AppViewModel, page: Screen.PodcastPage) {
    var version by remember { mutableIntStateOf(0) }
    var newestFirst by rememberSaveable { mutableStateOf(true) }
    var hidePlayed by rememberSaveable { mutableStateOf(false) }
    var aboutOpen by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    val kept by EpisodeStore.kept.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    Page(vm, page.name) { pad ->
        Loaded(vm, "podshow:${page.id}:$version", { vm.server.podcast(page.id) }) { p ->
            val sorted = if (newestFirst) p.episodes else p.episodes.reversed()
            val shown = if (hidePlayed) sorted.filter { !it.played } else sorted
            val unplayed = p.episodes.count { !it.played }
            val onPhone = p.episodes.count { kept.containsKey(it.id) }
            // Play: the newest you haven't finished (Resume if started); an "oldest first" list plays from the oldest
            val start = (if (newestFirst) p.episodes else p.episodes.reversed()).firstOrNull { !it.played }
            LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
                item(key = "head") {
                    PageHeader(vm, "Podcast", p.show.title, p.show.author, null, thumbnail = p.show.thumbnail, extra = {
                        Text(listOfNotNull("${p.episodes.size} episodes", if (unplayed in 1 until p.episodes.size) "$unplayed not played" else null,
                            if (onPhone > 0) "$onPhone on this phone" else null).joinToString(" · "),
                            style = MaterialTheme.typography.labelMedium, color = Color.White.copy(alpha = 0.6f), modifier = Modifier.padding(top = 6.dp))
                    }) {
                        BigPlay(enabled = start != null, label = if (start?.started() == true) "Resume" else "Play") {
                            val list = sorted.filter { !it.played }.map { it to p.show }
                            vm.playEpisodes(list, list.indexOfFirst { it.first.id == start!!.id }.coerceAtLeast(0))
                        }
                        FollowButton(vm, p.show) { version++ }
                        ShowMenu(vm, p.show, busy, onMarkAll = {
                            busy = true
                            scope.launch {
                                p.episodes.filter { !it.played }.forEach { runCatching { vm.server.episodeProgress(it.id, 0.0, null, true) } }
                                vm.messages.tryEmit("Marked every episode as played"); busy = false; version++
                            }
                        })
                    }
                }
                plainText(p.show.description).takeIf { it.isNotBlank() }?.let { about ->
                    item(key = "about") {
                        Column(Modifier.fillMaxWidth().clickable { aboutOpen = !aboutOpen }.padding(16.dp, 8.dp)) {
                            Text(about, maxLines = if (aboutOpen) Int.MAX_VALUE else 3, overflow = TextOverflow.Ellipsis,
                                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text(if (aboutOpen) "Less" else "More", style = MaterialTheme.typography.labelLarge, color = Accent,
                                modifier = Modifier.padding(top = 4.dp))
                        }
                    }
                }
                item(key = "controls") {
                    Row(Modifier.fillMaxWidth().padding(16.dp, 12.dp, 16.dp, 4.dp).horizontalScroll(rememberScrollState()),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Episodes", style = MaterialTheme.typography.titleLarge)
                        Spacer(Modifier.width(8.dp))
                        FilterChip(newestFirst, { newestFirst = true }, { Text("Newest") })
                        FilterChip(!newestFirst, { newestFirst = false }, { Text("Oldest") })
                        FilterChip(hidePlayed, { hidePlayed = !hidePlayed }, { Text("Hide played") },
                            leadingIcon = if (hidePlayed) ({ Icon(Icons.Filled.Check, null, Modifier.size(16.dp)) }) else null)
                    }
                }
                if (shown.isEmpty()) item { Quiet(if (hidePlayed) "You've heard every episode." else "No episodes yet.", Modifier.padding(16.dp)) }
                val list = shown.map { it to p.show }
                items(shown, key = { it.id }) { e ->
                    EpisodeCard(vm, e, p.show, onPlay = { vm.playEpisodes(list, list.indexOfFirst { it.first.id == e.id }) }) { version++ }
                    HorizontalDivider(Modifier.padding(start = 16.dp), color = MaterialTheme.colorScheme.outlineVariant)
                }
            }
        }
    }
}

@Composable
private fun FollowButton(vm: AppViewModel, show: PodShow, changed: () -> Unit) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    val toggle = {
        busy = true
        scope.launch {
            runCatching { vm.server.followShow(show.id, !show.subscribed) }
                .onSuccess {
                    vm.messages.tryEmit(when {
                        show.subscribed -> "Not following ${show.title} any more"
                        show.id.startsWith("rss-") -> "Following. New episodes show up on the Podcasts tab"
                        else -> "Following (also on YouTube Music). New episodes show up on the Podcasts tab"
                    })
                }
                .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't do that") }
            busy = false
            changed()
        }
    }
    if (show.subscribed) OutlinedButton(onClick = { toggle() }, enabled = !busy, shape = CircleShape) {
        Icon(Icons.Filled.Check, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Following")
    } else Button(onClick = { toggle() }, enabled = !busy, shape = CircleShape,
        colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Bg)) { Text("Follow") }
}

@Composable
private fun ShowMenu(vm: AppViewModel, show: PodShow, busy: Boolean, onMarkAll: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { menu = true }, enabled = !busy) {
            if (busy) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp) else Icon(Icons.Filled.MoreVert, "More")
        }
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("Mark every episode as played") }, leadingIcon = { Icon(Icons.Filled.CheckCircle, null) },
                onClick = { menu = false; onMarkAll() })
        }
    }
}

// --- one episode -----------------------------------------------------------------------------------------------

@Composable
fun EpisodeScreen(vm: AppViewModel, page: Screen.EpisodePage) {
    var version by remember { mutableIntStateOf(0) }
    val p by vm.player.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    Page(vm, "Episode") { pad ->
        Loaded(vm, "podep:${page.showId}:$version", { vm.server.podcast(page.showId) }) { sp ->
            val e = sp.episodes.firstOrNull { it.id == page.id }
            val kept = EpisodeStore.kept.collectAsStateWithLifecycle().value[page.id]
            if (e == null && kept == null) {
                Quiet("This episode isn't listed by the show any more.", Modifier.padding(pad).padding(16.dp))
                return@Loaded
            }
            val ep = e ?: keptEpisode(kept!!)
            val now = p.episodeId == ep.id
            var played by remember(ep.id, ep.played) { mutableStateOf(ep.played) }
            Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState())) {
                Column(Modifier.fillMaxWidth().background(tintBrush(null, 900f)).padding(20.dp, 8.dp, 20.dp, 16.dp),
                    horizontalAlignment = Alignment.CenterHorizontally) {
                    Thumb(ep.thumbnail ?: sp.show.thumbnail, 200.dp)
                    Spacer(Modifier.height(16.dp))
                    Text(sp.show.title, style = MaterialTheme.typography.labelLarge, color = Accent, textAlign = TextAlign.Center,
                        modifier = Modifier.clickable { vm.open(Screen.PodcastPage(sp.show.id, sp.show.title)) })
                    Text(ep.title, style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 6.dp))
                    Text(listOfNotNull(ep.age, ep.durationS?.let { minutesLong(it.toDouble()) },
                        if (played) "Played" else if (ep.started()) "${minutesLong(maxOf(60.0, ep.leftS() ?: 0.0))} left" else null).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp))
                    if (ep.started() && !played) ProgressLine(ep, Modifier.padding(top = 10.dp).width(180.dp))
                    Spacer(Modifier.height(18.dp))
                    Button(
                        onClick = { if (now) vm.togglePlay() else vm.playEpisodes(listOf(ep.copy(played = played) to sp.show), 0) },
                        shape = CircleShape, modifier = Modifier.widthIn(min = 200.dp).height(52.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = Accent, contentColor = Color.White),
                    ) {
                        Icon(if (now && p.isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow, null)
                        Spacer(Modifier.width(8.dp))
                        Text(when {
                            now && p.isPlaying -> "Pause"
                            now -> "Carry on"
                            played -> "Play again"
                            ep.started() -> "Resume"
                            else -> "Play"
                        }, style = MaterialTheme.typography.titleMedium)
                    }
                    Spacer(Modifier.height(10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = { vm.queueEpisode(ep, sp.show, true) }) { Icon(Icons.AutoMirrored.Filled.PlaylistPlay, "Play next") }
                        IconButton(onClick = { vm.queueEpisode(ep, sp.show, false) }) { Icon(Icons.AutoMirrored.Filled.PlaylistAdd, "Add to Up next") }
                        KeepButton(vm, ep, sp.show)
                        IconButton(onClick = {
                            val to = !played
                            played = to
                            scope.launch {
                                runCatching { vm.server.episodeProgress(ep.id, 0.0, null, to) }
                                    .onSuccess { vm.messages.tryEmit(if (to) "Marked as played" else "Marked as not played") }
                                    .onFailure { played = !to }
                            }
                        }) {
                            if (played) Icon(Icons.Filled.CheckCircle, "Played (tap: not played)", tint = Accent)
                            else Icon(Icons.Outlined.CheckCircle, "Mark as played")
                        }
                        EpisodeMenu(vm, ep, sp.show, withShow = false)
                    }
                }
                val notes = plainText(ep.description)
                Text("Episode notes", Modifier.padding(16.dp, 16.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
                if (notes.isBlank()) Quiet("This episode has no notes.", Modifier.padding(horizontal = 16.dp))
                else SelectionContainer {
                    Text(linked(notes) { t ->
                        if (now) vm.seekTo((t * 1000).toLong())
                        else vm.playEpisodes(listOf(ep.copy(positionS = t, played = false) to sp.show), 0)
                    }, Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.85f))
                }
                Spacer(Modifier.height(32.dp))
            }
        }
    }
}

// --- all your shows ------------------------------------------------------------------------------------------

@Composable
fun PodcastShowsScreen(vm: AppViewModel) {
    var byName by rememberSaveable { mutableStateOf(false) }
    Page(vm, "Your shows") { pad ->
        Loaded(vm, "podhome:shows", { vm.server.podcastHome().shows }) { shows ->
            val list = if (byName) shows.sortedBy { it.title.lowercase().removePrefix("the ") } else shows
            Column(Modifier.fillMaxSize().padding(pad)) {
                Row(Modifier.padding(16.dp, 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(!byName, { byName = false }, { Text("Latest episode") })
                    FilterChip(byName, { byName = true }, { Text("A to Z") })
                }
                LazyVerticalGrid(GridCells.Adaptive(108.dp), contentPadding = PaddingValues(16.dp),
                    horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
                    items(list, key = { it.id }) { s -> ShowCover(vm, s, null) }
                }
            }
        }
    }
}

// --- kept on this phone ----------------------------------------------------------------------------------------

@Composable
fun PodcastOnPhoneScreen(vm: AppViewModel) {
    val kept by EpisodeStore.kept.collectAsStateWithLifecycle()
    val p by vm.player.collectAsStateWithLifecycle()
    val list = kept.values.sortedByDescending { it.savedAt }
    val played = list.filter { it.playedAt != null }
    Page(vm, "On this phone") { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
            item {
                Column(Modifier.padding(16.dp)) {
                    Text("${list.size} episode${if (list.size == 1) "" else "s"} · ${formatBytes(list.sumOf { it.size })}",
                        style = MaterialTheme.typography.titleMedium)
                    Quiet("These play with no connection. An episode you've heard to the end is removed from the phone 7 days later.")
                    if (played.isNotEmpty()) OutlinedButton(onClick = { played.forEach { EpisodeStore.remove(it.id) } },
                        modifier = Modifier.padding(top = 10.dp), shape = CircleShape) {
                        Icon(Icons.Filled.Delete, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
                        Text("Remove the ${played.size} played")
                    }
                }
            }
            if (list.isEmpty()) item { Quiet("Nothing yet. Tap the arrow on an episode to keep it on the phone.", Modifier.padding(16.dp)) }
            items(list, key = { it.id }) { k ->
                val e = keptEpisode(k)
                val show = PodShow(k.showId, k.show, thumbnail = k.thumbnail)
                val now = p.episodeId == k.id
                Row(Modifier.fillMaxWidth().clickable { vm.open(Screen.EpisodePage(k.id, k.showId, k.title)) }.padding(16.dp, 10.dp, 8.dp, 10.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Thumb(k.thumbnail, 52.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(k.title, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall)
                        Quiet(listOfNotNull(k.show, k.durationS?.let { minutesLong(it.toDouble()) }, formatBytes(k.size),
                            if (k.playedAt != null) "played" else null).joinToString(" · "), lines = 1)
                    }
                    RoundPlay(now && p.isPlaying, 40.dp) { if (now) vm.togglePlay() else vm.playEpisodes(listOf(e to show), 0) }
                    IconButton(onClick = { EpisodeStore.remove(k.id) }) { Icon(Icons.Filled.Delete, "Remove from this phone") }
                }
            }
        }
    }
}

// --- follow by RSS ----------------------------------------------------------------------------------------------

/** Follow any podcast by its RSS feed link: its episodes come straight from the show's own host. */
@Composable
private fun RssDialog(vm: AppViewModel, close: () -> Unit, followed: () -> Unit) {
    var url by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = close,
        icon = { Icon(Icons.Filled.RssFeed, null) },
        title = { Text("Follow by RSS link") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Quiet("For shows that aren't on YouTube Music. Paste the podcast's RSS feed link (the show's website or any podcast app lists it).")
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

// --- Now playing for an episode ------------------------------------------------------------------------------------

/** Skip back / forward N seconds: the round arrow with the number inside, like every podcast app. */
@Composable
fun SkipIcon(back: Boolean, seconds: Int, size: Dp = 36.dp, onClick: () -> Unit) {
    IconButton(onClick = onClick, modifier = Modifier.size(size + 20.dp)) {
        Box(contentAlignment = Alignment.Center) {
            Icon(Icons.Filled.Replay, null, Modifier.size(size).graphicsLayer { if (!back) scaleX = -1f })
            Text("$seconds", fontSize = (size.value * 0.3f).sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = (size.value * 0.12f).dp))
        }
    }
}

/** Now playing for an episode: speed, skip silences, the episode's page (notes). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EpisodeControls(vm: AppViewModel) {
    val prefs = LocalContext.current.dielify.levelPrefs
    val p by vm.player.collectAsStateWithLifecycle()
    var speed by remember { mutableFloatStateOf(prefs.getFloat(PlaybackService.POD_SPEED, 1f)) }
    var silence by remember { mutableStateOf(prefs.getBoolean(PlaybackService.POD_SKIP_SILENCE, false)) }
    var sheet by remember { mutableStateOf(false) }
    val setSpeed = { v: Float ->
        speed = (Math.round(v * 20) / 20f).coerceIn(0.5f, 3f)
        prefs.edit().putFloat(PlaybackService.POD_SPEED, speed).apply()
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
        verticalAlignment = Alignment.CenterVertically) {
        AssistChip(onClick = { sheet = true }, label = { Text("${speedText(speed)}×") },
            leadingIcon = { Icon(Icons.Filled.Speed, null, Modifier.size(18.dp)) })
        FilterChip(silence, {
            silence = !silence
            prefs.edit().putBoolean(PlaybackService.POD_SKIP_SILENCE, silence).apply()
            vm.messages.tryEmit(if (silence) "Skipping silences in podcasts and books" else "Not skipping silences")
        }, { Text("Skip silences") }, leadingIcon = if (silence) ({ Icon(Icons.Filled.Check, null, Modifier.size(16.dp)) }) else null)
        if (p.episodeId != null && p.showId != null) AssistChip(onClick = { vm.goToPlaying(album = true) }, label = { Text("Notes") })
    }
    if (sheet) ModalBottomSheet(onDismissRequest = { sheet = false }) {
        Column(Modifier.fillMaxWidth().padding(24.dp, 0.dp, 24.dp, 24.dp).navigationBarsPadding(), horizontalAlignment = Alignment.CenterHorizontally) {
            Text("Playback speed", style = MaterialTheme.typography.titleMedium)
            Text("${speedText(speed)}×", style = MaterialTheme.typography.displaySmall, modifier = Modifier.padding(top = 8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = { setSpeed(speed - 0.05f) }) { Text("−", fontSize = 24.sp) }
                Slider(speed, { setSpeed(it) }, valueRange = 0.5f..3f, modifier = Modifier.weight(1f))
                TextButton(onClick = { setSpeed(speed + 0.05f) }) { Text("+", fontSize = 24.sp) }
            }
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(0.8f, 1f, 1.2f, 1.5f, 1.8f, 2f, 2.5f).forEach { v ->
                    FilterChip(kotlin.math.abs(speed - v) < 0.01f, { setSpeed(v) }, { Text("${speedText(v)}×") })
                }
            }
            Text("For podcasts and audiobooks only; music always plays at its own speed.", Modifier.padding(top = 12.dp),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
            Row(Modifier.fillMaxWidth().padding(top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Skip silences", style = MaterialTheme.typography.titleSmall)
                    Quiet("Trims the quiet gaps between sentences.")
                }
                Switch(silence, {
                    silence = it
                    prefs.edit().putBoolean(PlaybackService.POD_SKIP_SILENCE, it).apply()
                })
            }
        }
    }
}

private fun speedText(v: Float): String {
    val r = Math.round(v * 100) / 100f
    return if (r % 1f == 0f) r.toInt().toString() else r.toString().trimEnd('0')
}
