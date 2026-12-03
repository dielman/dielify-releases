package com.dielify.app.ui

import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.BookmarkAdd
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Group
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.DownloadDone
import androidx.compose.material.icons.filled.DownloadForOffline
import androidx.compose.material.icons.filled.FormatListNumbered
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.UploadFile
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dielify.app.net.BookPage
import com.dielify.app.net.BookSummary
import com.dielify.app.net.CollectionSummary
import com.dielify.app.net.SeriesSummary
import com.dielify.app.playback.ArtProvider
import com.dielify.app.playback.MediaItems
import com.dielify.app.saved.BookStore
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// Audiobooks on the phone (1.2 step 3, Josh 30 Nov 2026): the Books tab (in place of Downloads, which moved to the
// menu), book / series / author / collection pages, your place on every device, chapters as Next / Previous,
// bookmarks, keep a book on the phone, and adding books from the phone. Books are never music.

private fun cover(b: BookSummary): String? = if (b.coverUrl != null) ArtProvider.bookArt(b.id).toString() else null
private fun hoursMin(s: Double): String {
    val m = Math.round(s / 60).toInt()
    return when {
        m < 1 && s > 0 -> "under a minute"
        m >= 60 -> "${m / 60} h" + (if (m % 60 > 0) " ${m % 60} min" else "")
        else -> "$m min"
    }
}
private fun BookSummary.label(): String = when {
    finished -> "Finished"
    started -> hoursMin(maxOf(60.0, leftS)) + " left"
    else -> hoursMin(durationS)
}
private fun BookSummary.progress(): Float = if (durationS > 0 && !finished) (positionS / durationS).toFloat().coerceIn(0f, 1f) else 0f
/** Two spellings of one series are one (the PC's books.series_key): "Old Man's War" / "Old Man’s War", "X Series". */
internal fun seriesKey(name: String?): String {
    var k = (name ?: "").replace(Regex("\\s*[(\\[][^)\\]]*[)\\]]\\s*"), " ").lowercase().replace("&", " and ").replace(Regex("['’]"), "")
    k = k.replace(Regex("[^a-z0-9]+"), " ").trim().replace(Regex("^the\\s+"), "")
        .replace(Regex("\\s+(?:series|saga|books|novels|collection|sequence|cycle)$"), "")
    return k.ifEmpty { (name ?: "").lowercase() }
}

private fun BookSummary.seriesLine(): String? = series.firstOrNull()?.let { s -> if (s.seq != null) "${s.name} #${s.seq}" else s.name }

// --- the Books tab -------------------------------------------------------------------------------------------

@Composable
fun BooksScreen(vm: AppViewModel) {
    var version by remember { mutableIntStateOf(0) }
    var sort by rememberSaveable { mutableStateOf("author") }
    var show by rememberSaveable { mutableStateOf("all") }
    val kept by BookStore.kept.collectAsStateWithLifecycle()
    val importer = rememberBookImport(vm) { version++ }
    Page(vm, "Books", back = false, tabs = true, actions = {
        IconButton(onClick = importer) { Icon(Icons.Filled.UploadFile, "Add a book from this phone") }
        TopActions(vm)
    }) { pad ->
        Loaded(vm, "books:$version", { vm.server.books() to runCatching { vm.server.householdBooks() }.getOrDefault(emptyList()) },
            cacheMs = 30_000) { (s, house) ->
            LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
                if (s.books.isEmpty()) item { EmptyBooks(importer); return@item }
                if (s.needsMatch > 0) item {
                    Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.fillMaxWidth().padding(16.dp, 8.dp)) {
                        Text("${s.needsMatch} book${if (s.needsMatch == 1) "" else "s"} need${if (s.needsMatch == 1) "s" else ""} the right match: pick it in Dielify on the PC (Books > Needs a match).",
                            Modifier.padding(14.dp), style = MaterialTheme.typography.bodySmall)
                    }
                }
                if (s.continueListening.isNotEmpty()) {
                    item { Heading("Continue listening") }
                    item {
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(s.continueListening, key = { it.id }) { b -> ContinueBook(vm, b) }
                        }
                    }
                }
                if (s.continueSeries.isNotEmpty()) {
                    item { Heading("Continue series") }
                    item {
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(s.continueSeries, key = { "cs" + it.book.id }) { x ->
                                BookTile(vm, x.book, 132.dp, line = "Next in ${x.series.name}")
                            }
                        }
                    }
                }
                if (s.series.isNotEmpty()) {
                    item { Heading("Series") }
                    item {
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(s.series, key = { "s" + it.name }) { x -> SeriesTile(vm, x) }
                        }
                    }
                }
                if (s.collections.isNotEmpty()) {
                    item { Heading("Your collections") }
                    item {
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(s.collections, key = { "c" + it.id }) { c -> CollectionTile(vm, c, s.books) }
                        }
                    }
                }
                if (s.recentlyAdded.isNotEmpty()) {
                    item { Heading("Recently added") }
                    item {
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(s.recentlyAdded.take(15), key = { "r" + it.id }) { b -> BookTile(vm, b, 132.dp) }
                        }
                    }
                }
                if (house.isNotEmpty()) {
                    item { Heading("In your household") }
                    item { Quiet("Your kids' imports and books in someone else's books. Open one to add it to yours.", Modifier.padding(horizontal = 16.dp)) }
                    item {
                        LazyRow(contentPadding = PaddingValues(16.dp, 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(house, key = { "h" + it.book.id }) { x ->
                                BookTile(vm, x.book, 132.dp, line = if (x.people.isEmpty()) "Nobody's" else x.people.joinToString(", ") + "'s")
                            }
                        }
                    }
                }
                if (kept.isNotEmpty()) item {
                    Heading("On this phone")
                    Column(Modifier.padding(horizontal = 16.dp)) {
                        kept.values.sortedByDescending { it.savedAt }.forEach { k ->
                            Row(Modifier.fillMaxWidth().clickable { vm.open(Screen.BookPage(k.id, k.title)) }.padding(vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                BookArt(ArtProvider.bookArt(k.id).toString(), k.title, null, 44.dp)
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(k.title, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall)
                                    Quiet("${k.authors} · ${formatBytes(k.size)}")
                                }
                            }
                        }
                    }
                }
                item {
                    Heading("All books")
                    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("author" to "Author", "title" to "Title", "added" to "Recently added", "listened" to "Recently listened")
                            .forEach { (k, l) -> FilterChip(sort == k, { sort = k }, { Text(l) }) }
                    }
                    Row(Modifier.horizontalScroll(rememberScrollState()).padding(16.dp, 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("all" to "All", "new" to "Not started", "started" to "Started", "finished" to "Finished")
                            .forEach { (k, l) -> FilterChip(show == k, { show = k }, { Text(l) }) }
                    }
                }
                val list = s.books.filter {
                    when (show) { "new" -> !it.finished && !it.started; "started" -> it.started; "finished" -> it.finished; else -> true }
                }.let { l ->
                    when (sort) {
                        "title" -> l.sortedBy { it.title.lowercase().removePrefix("the ") }
                        "added" -> l.sortedByDescending { it.addedAt }
                        "listened" -> l.sortedByDescending { it.listenedAt ?: 0.0 }
                        else -> l   // the PC's order: author, series, number, title
                    }
                }
                if (list.isEmpty()) item { Quiet("No books here.", Modifier.padding(16.dp)) }
                items(list.chunked(3), key = { r -> "row" + r.first().id }) { row ->
                    Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        row.forEach { b -> Box(Modifier.weight(1f)) { BookTile(vm, b, null) } }
                        repeat(3 - row.size) { Spacer(Modifier.weight(1f)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun EmptyBooks(importer: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(24.dp, 40.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(88.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primaryContainer), Alignment.Center) {
            Icon(Icons.AutoMirrored.Filled.MenuBook, null, Modifier.size(44.dp), tint = Accent)
        }
        Spacer(Modifier.height(16.dp))
        Text("Your audiobooks live here", style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
        Text("Add audiobook files (.m4b, .mp3 and so on) from this phone, or drop them on the Books page in Dielify on the PC. " +
            "Your place is kept on every device.", Modifier.padding(top = 6.dp), style = MaterialTheme.typography.bodyMedium,
            textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(18.dp))
        Button(onClick = importer, shape = CircleShape) { Icon(Icons.Filled.UploadFile, null); Spacer(Modifier.width(8.dp)); Text("Add a book") }
    }
}

@Composable
private fun Heading(title: String) = Text(title, Modifier.padding(16.dp, 22.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleLarge)

@Composable
private fun Quiet(text: String, modifier: Modifier = Modifier, lines: Int = 2) = Text(
    text, modifier, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    maxLines = lines, overflow = TextOverflow.Ellipsis,
)

private val COVER_HUES = listOf(0xFF7A2E3B, 0xFF2E4A7A, 0xFF2F6B4F, 0xFF6B4A2F, 0xFF4B2F6B, 0xFF2F5F6B, 0xFF6B2F5A, 0xFF5A6B2F)

/** A book's picture: its cover, or (none in the files or from the match) one drawn from its title, like the PC does. */
@Composable
fun BookArt(url: String?, title: String, author: String?, size: Dp?, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(if (size == null || size > 100.dp) 8.dp else 4.dp)
    val base = (if (size == null) modifier.fillMaxWidth().aspectRatio(1f) else modifier.size(size)).clip(shape)
    val hue = Color(COVER_HUES[Math.floorMod(title.hashCode(), COVER_HUES.size)])
    val drawn = @Composable {
        Box(Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Brush.linearGradient(listOf(hue, hue.copy(alpha = 0.55f).compositeOverBg()))).padding(10.dp)) {
            if (size != null && size < 70.dp) Icon(Icons.AutoMirrored.Filled.MenuBook, null, Modifier.align(Alignment.Center).size(size * 0.45f),
                tint = Color.White.copy(alpha = 0.85f))
            else Column(Modifier.align(Alignment.BottomStart)) {
                Text(title, maxLines = 4, overflow = TextOverflow.Ellipsis, color = Color.White, fontWeight = FontWeight.Bold,
                    style = if (size != null && size < 80.dp) MaterialTheme.typography.labelSmall else MaterialTheme.typography.titleSmall)
                if (author != null && (size == null || size >= 80.dp)) Text(author, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    color = Color.White.copy(alpha = 0.75f), style = MaterialTheme.typography.labelSmall)
            }
        }
    }
    Box(base) {
        if (url == null) drawn()
        else coil3.compose.SubcomposeAsyncImage(model = url, contentDescription = null, contentScale = androidx.compose.ui.layout.ContentScale.Crop,
            modifier = Modifier.fillMaxSize(), loading = { drawn() }, error = { drawn() })
    }
}

private fun Color.compositeOverBg(): Color = Color(red * alpha + Bg.red * (1 - alpha), green * alpha + Bg.green * (1 - alpha),
    blue * alpha + Bg.blue * (1 - alpha), 1f)

/** A book's cover, with how far you are along the bottom and a tick when finished. */
@Composable
internal fun BookCover(b: BookSummary, size: Dp?) {
    Box(if (size != null) Modifier.size(size) else Modifier.fillMaxWidth().aspectRatio(1f)) {
        BookArt(cover(b), b.title, b.authors.firstOrNull(), size, modifier = if (size == null) Modifier.fillMaxSize() else Modifier)
        if (b.started) Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(6.dp).height(4.dp)
            .clip(RoundedCornerShape(2.dp)).background(Color.Black.copy(alpha = 0.55f))) {
            Box(Modifier.fillMaxWidth(b.progress()).height(4.dp).background(Accent))
        }
        if (b.finished) Icon(Icons.Filled.CheckCircle, "Finished", Modifier.align(Alignment.TopEnd).padding(6.dp)
            .background(Bg, CircleShape), tint = Accent)
    }
}

@Composable
private fun BookTile(vm: AppViewModel, b: BookSummary, size: Dp?, line: String? = null) {
    Column((if (size != null) Modifier.width(size) else Modifier).clickable { vm.open(Screen.BookPage(b.id, b.title)) }) {
        BookCover(b, size)
        Text(b.title, Modifier.padding(top = 6.dp), maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelLarge)
        Text(line ?: b.authors.joinToString(", ").ifEmpty { "Unknown author" }, maxLines = 1, overflow = TextOverflow.Ellipsis,
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (b.matchState == "needs") Text("Needs a match", style = MaterialTheme.typography.labelSmall, color = Accent)
        else if (b.matchState == "nomatch") Text("Couldn't find it", style = MaterialTheme.typography.labelSmall, color = Accent)
    }
}

@Composable
private fun SeriesTile(vm: AppViewModel, x: SeriesSummary) {
    Column(Modifier.width(132.dp).clickable { vm.open(Screen.BookSeriesPage(x.name)) }) {
        BookArt(x.coverUrl?.let { u -> Regex("/api/books/([^/]+)/cover").find(u)?.groupValues?.get(1) }?.let { ArtProvider.bookArt(it).toString() },
            x.name, x.authors.firstOrNull(), 132.dp)
        Text(x.name, Modifier.padding(top = 6.dp), maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelLarge)
        Text("${x.books} book${if (x.books == 1) "" else "s"}", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun CollectionTile(vm: AppViewModel, c: CollectionSummary, all: List<BookSummary>) {
    val first = c.bookIds.firstOrNull()?.let { id -> all.firstOrNull { it.id == id } }
    Column(Modifier.width(132.dp).clickable { vm.open(Screen.BookCollectionPage(c.id, c.name)) }) {
        BookArt(first?.let(::cover), c.name, "${c.books} books", 132.dp)
        Text(c.name, Modifier.padding(top = 6.dp), maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelLarge)
        Text("${c.books} book${if (c.books == 1) "" else "s"}", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
internal fun ContinueBook(vm: AppViewModel, b: BookSummary) {
    val p by vm.player.collectAsStateWithLifecycle()
    val now = p.bookId == b.id
    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shape = RoundedCornerShape(16.dp),
        modifier = Modifier.width(300.dp).clickable { vm.open(Screen.BookPage(b.id, b.title)) }) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            BookArt(cover(b), b.title, null, 80.dp)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(b.title, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface)
                Quiet(b.seriesLine() ?: b.authors.joinToString(", "), lines = 1)
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator(progress = { b.progress() }, modifier = Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp)),
                    color = Accent, trackColor = Color.White.copy(alpha = 0.16f), drawStopIndicator = {})
                Text(b.label(), Modifier.padding(top = 4.dp), style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Spacer(Modifier.width(10.dp))
            Box(Modifier.size(44.dp).clip(CircleShape).background(Accent).clickable {
                if (now) vm.togglePlay() else playById(vm, b.id)
            }, Alignment.Center) {
                Icon(if (now && p.isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow, "Play", tint = Color.White)
            }
        }
    }
}

private fun playById(vm: AppViewModel, id: String, fromS: Double? = null) = vm.playBookById(id, fromS)
// --- one book -----------------------------------------------------------------------------------------------

@Composable
fun BookScreen(vm: AppViewModel, page: Screen.BookPage) {
    var version by remember { mutableIntStateOf(0) }
    val p by vm.player.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    var aboutOpen by rememberSaveable { mutableStateOf(false) }
    var whoFor by remember { mutableStateOf<BookPage?>(null) }
    var toCollection by remember { mutableStateOf<BookPage?>(null) }
    whoFor?.let { WhoForDialog(vm, it) { whoFor = null; version++ } }
    toCollection?.let { CollectionDialog(vm, it) { toCollection = null; version++ } }
    Page(vm, "Audiobook") { pad ->
        Loaded(vm, "book:${page.id}:$version", { runCatching { vm.server.book(page.id) }.getOrElse { e -> BookStore.page(page.id) ?: throw e } }) { bp ->
            val b = bp.book
            val now = p.bookId == b.id
            var here by remember { mutableDoubleStateOf(-1.0) }
            LaunchedEffect(now) { while (now) { here = vm.bookPosition() ?: -1.0; delay(1000) } }
            LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
                item {
                    Column(Modifier.fillMaxWidth().background(tintBrush(null, 900f)).padding(20.dp, 8.dp, 20.dp, 12.dp),
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        BookCover(b, 220.dp)
                        Spacer(Modifier.height(16.dp))
                        Text(b.title, style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center)
                        b.subtitle?.let { Quiet(it, Modifier.padding(top = 2.dp)) }
                        Row(Modifier.padding(top = 6.dp)) {
                            b.authors.forEachIndexed { i, a ->
                                if (i > 0) Text(", ")
                                Text(a, color = Accent, style = MaterialTheme.typography.titleSmall,
                                    modifier = Modifier.clickable { vm.open(Screen.BookAuthorPage(a)) })
                            }
                        }
                        if (b.narrators.isNotEmpty()) Quiet("Read by ${b.narrators.joinToString(", ")}", Modifier.padding(top = 2.dp))
                        b.series.firstOrNull()?.let { s ->
                            Text(if (s.seq != null) "Book ${s.seq} of ${s.name}" else s.name, Modifier.padding(top = 4.dp)
                                .clickable { vm.open(Screen.BookSeriesPage(s.name)) }, color = Accent, style = MaterialTheme.typography.labelLarge)
                        }
                        Quiet(listOfNotNull(hoursMin(b.durationS), "${bp.chapters.size} chapter${if (bp.chapters.size == 1) "" else "s"}",
                            if (b.finished) "Finished" else if (b.started) hoursMin(b.leftS) + " left" else null).joinToString(" · "), Modifier.padding(top = 6.dp))
                        if (b.started) LinearProgressIndicator(progress = { b.progress() }, color = Accent, trackColor = Color.White.copy(alpha = 0.16f),
                            modifier = Modifier.padding(top = 10.dp).width(200.dp).height(4.dp).clip(RoundedCornerShape(2.dp)), drawStopIndicator = {})
                        Spacer(Modifier.height(16.dp))
                        Button(onClick = { if (now) vm.togglePlay() else vm.playBook(bp) }, shape = CircleShape,
                            modifier = Modifier.widthIn(min = 200.dp).height(52.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = Accent, contentColor = Color.White)) {
                            Icon(if (now && p.isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow, null)
                            Spacer(Modifier.width(8.dp))
                            Text(when { now && p.isPlaying -> "Pause"; now -> "Carry on"; b.finished -> "Listen again"; b.started -> "Resume"; else -> "Play" },
                                style = MaterialTheme.typography.titleMedium)
                        }
                        Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                            KeepBookButton(vm, bp)
                            IconButton(onClick = {
                                scope.launch {
                                    runCatching { vm.server.bookProgress(b.id, com.dielify.app.net.BookProgressIn(0.0, !b.finished)) }
                                        .onSuccess { vm.messages.tryEmit(if (b.finished) "Marked not finished" else "Marked finished"); version++ }
                                        .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't do that") }
                                }
                            }) {
                                if (b.finished) Icon(Icons.Filled.CheckCircle, "Finished (tap: not finished)", tint = Accent)
                                else Icon(Icons.Outlined.CheckCircle, "Mark finished")
                            }
                            if (now) IconButton(onClick = { vm.askBookmark.value = true }) { Icon(Icons.Filled.BookmarkAdd, "Bookmark this place") }
                            // who it's for: its own button (Josh, 2 Dec: it hid in the menu)
                            if (bp.canEdit && bp.sharedWith.size > 1) IconButton(onClick = { whoFor = bp }) {
                                Icon(Icons.Filled.Group, "Who is this for?")
                            }
                            BookMenu(vm, bp, onWhoFor = { whoFor = bp }, onCollection = { toCollection = bp }) { version++ }
                        }
                    }
                }
                if (!bp.onMyShelf) item {
                    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.fillMaxWidth().padding(16.dp, 8.dp)) {
                        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text("Not in your books" + if (bp.others.isNotEmpty()) " (it's in ${bp.others.joinToString(" and ")}'s)" else "",
                                Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                            TextButton(onClick = {
                                scope.launch {
                                    runCatching { vm.server.addToMyBooks(b.id) }
                                        .onSuccess { vm.messages.tryEmit("Added to your books"); version++ }
                                        .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't add it") }
                                }
                            }) { Text("Add to my books") }
                        }
                    }
                }
                bp.description?.takeIf { it.isNotBlank() }?.let { about ->
                    item {
                        Column(Modifier.fillMaxWidth().clickable { aboutOpen = !aboutOpen }.padding(16.dp, 8.dp)) {
                            Text(about, maxLines = if (aboutOpen) Int.MAX_VALUE else 4, overflow = TextOverflow.Ellipsis,
                                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text(if (aboutOpen) "Less" else "More", Modifier.padding(top = 4.dp), color = Accent, style = MaterialTheme.typography.labelLarge)
                        }
                    }
                }
                if (bp.bookmarks.isNotEmpty()) {
                    item { Heading("Bookmarks") }
                    items(bp.bookmarks, key = { "m" + it.id }) { m ->
                        Row(Modifier.fillMaxWidth().clickable { if (now) vm.seekInBook(m.positionS) else vm.playBook(bp, m.positionS) }
                            .padding(16.dp, 6.dp, 8.dp, 6.dp), verticalAlignment = Alignment.CenterVertically) {
                            Icon(Icons.Filled.Bookmark, null, tint = Accent)
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f)) {
                                Text(m.note.ifBlank { "Bookmark" }, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                val ch = bp.chapters.lastOrNull { it.startS <= m.positionS + 0.25 }
                                Quiet(listOfNotNull(formatDuration(m.positionS.toLong()), ch?.title).joinToString(" · "), lines = 1)
                            }
                            IconButton(onClick = {
                                scope.launch { runCatching { vm.server.removeBookmark(b.id, m.id) }; version++ }
                            }) { Icon(Icons.Filled.Delete, "Delete the bookmark", tint = MaterialTheme.colorScheme.onSurfaceVariant) }
                        }
                    }
                }
                item { Heading("Chapters") }
                items(bp.chapters.size, key = { "ch$it" }) { i ->
                    val c = bp.chapters[i]
                    val end = bp.chapters.getOrNull(i + 1)?.startS ?: b.durationS
                    val playing = now && here >= c.startS - 0.25 && here < end
                    Row(Modifier.fillMaxWidth().clickable { if (now) vm.seekInBook(c.startS) else vm.playBook(bp, c.startS) }
                        .background(if (playing) MaterialTheme.colorScheme.surfaceContainerHigh else Color.Transparent)
                        .padding(16.dp, 12.dp), verticalAlignment = Alignment.CenterVertically) {
                        if (playing) PlayingBars(p.isPlaying, size = 14.dp) else Text("${i + 1}", Modifier.width(28.dp),
                            style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (playing) Spacer(Modifier.width(14.dp))
                        Text(c.title.ifBlank { "Chapter ${i + 1}" }, Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                            color = if (playing) Accent else MaterialTheme.colorScheme.onSurface,
                            fontWeight = if (playing) FontWeight.SemiBold else FontWeight.Normal)
                        Text(hoursMin(end - c.startS), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                bp.matchedFrom?.let { item { Quiet("Details from $it. Your audio files are unchanged.", Modifier.padding(16.dp)) } }
            }
        }
    }
}

/** Keep the whole book on the phone: an arrow; a ring while it copies; a tick once it's here. */
@Composable
private fun KeepBookButton(vm: AppViewModel, bp: BookPage) {
    val kept by BookStore.kept.collectAsStateWithLifecycle()
    val saving by BookStore.saving.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    var ask by remember { mutableStateOf(false) }
    val progress = saving[bp.book.id]
    when {
        progress != null -> Box(Modifier.size(48.dp), Alignment.Center) {
            CircularProgressIndicator(progress = { progress }, Modifier.size(24.dp), strokeWidth = 2.5.dp)
        }
        kept.containsKey(bp.book.id) -> IconButton(onClick = { ask = true }) { Icon(Icons.Filled.DownloadDone, "On this phone (tap to remove)", tint = Accent) }
        else -> IconButton(onClick = {
            vm.messages.tryEmit("Copying “${bp.book.title}” to this phone…")
            scope.launch {
                runCatching { BookStore.keep(vm.server, bp) }
                    .onSuccess { vm.messages.tryEmit("On this phone: it plays with no connection") }
                    .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't copy it") }
            }
        }) { Icon(Icons.Filled.DownloadForOffline, "Keep on this phone") }
    }
    if (ask) AlertDialog(
        onDismissRequest = { ask = false },
        title = { Text("Remove from this phone?") },
        text = { Text("“${bp.book.title}” stays on the PC; you can still stream it.") },
        confirmButton = { TextButton(onClick = { ask = false; BookStore.remove(bp.book.id) }) { Text("Remove") } },
        dismissButton = { TextButton(onClick = { ask = false }) { Text("Keep it") } },
    )
}

@Composable
private fun BookMenu(vm: AppViewModel, bp: BookPage, onWhoFor: () -> Unit, onCollection: () -> Unit, changed: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Box {
        IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "More") }
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("Add to a collection") }, onClick = { menu = false; onCollection() })
            if (bp.onMyShelf) DropdownMenuItem(text = { Text("Remove from my books") }, onClick = {
                menu = false
                scope.launch {
                    runCatching { vm.server.removeFromMyBooks(bp.book.id) }
                        .onSuccess { vm.messages.tryEmit("Removed from your books (the files stay on the PC)"); vm.back() }
                        .onFailure { vm.messages.tryEmit(it.message ?: "Couldn't do that") }
                }
            })
            if (bp.book.started) DropdownMenuItem(text = { Text("Remove from Continue listening") }, onClick = {
                menu = false
                scope.launch { runCatching { vm.server.forgetBookProgress(bp.book.id) }; changed() }
            })
        }
    }
}

/** A parent: whose shelf the book is on (tick boxes, like the PC). */
@Composable
private fun WhoForDialog(vm: AppViewModel, bp: BookPage, close: () -> Unit) {
    val ticks = remember { androidx.compose.runtime.mutableStateMapOf<String, Boolean>().apply { bp.sharedWith.forEach { put(it.name, it.hasIt) } } }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = close,
        title = { Text("Who is “${bp.book.title}” for?") },
        text = {
            Column {
                Quiet("It goes on the shelf of everyone ticked.")
                bp.sharedWith.forEach { pp ->
                    Row(Modifier.fillMaxWidth().clickable { ticks[pp.name] = !(ticks[pp.name] ?: false) }, verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(ticks[pp.name] ?: false, { ticks[pp.name] = it })
                        Text(pp.name + if (pp.role == "child") " (kid)" else "")
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                scope.launch {
                    runCatching { vm.server.setBookShelf(bp.book.id, ticks.filterValues { it }.keys.toList()) }
                        .onSuccess { vm.messages.tryEmit("Saved") }.onFailure { vm.messages.tryEmit(it.message ?: "Couldn't save") }
                    close()
                }
            }) { Text("Save") }
        },
        dismissButton = { TextButton(onClick = close) { Text("Cancel") } },
    )
}

@Composable
private fun CollectionDialog(vm: AppViewModel, bp: BookPage, close: () -> Unit) {
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf("") }
    var cols by remember { mutableStateOf<List<CollectionSummary>?>(null) }
    LaunchedEffect(Unit) { cols = runCatching { vm.server.books().collections }.getOrDefault(emptyList()) }
    AlertDialog(
        onDismissRequest = close,
        title = { Text("Add to a collection") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                cols?.forEach { c ->
                    val inIt = c.id in bp.collections
                    TextButton(enabled = !inIt, onClick = {
                        scope.launch {
                            runCatching { vm.server.addToCollection(c.id, bp.book.id) }
                                .onSuccess { vm.messages.tryEmit("Added to ${c.name}") }.onFailure { vm.messages.tryEmit(it.message ?: "Couldn't add it") }
                            close()
                        }
                    }) { Text(c.name + if (inIt) " (already in it)" else "") }
                }
                OutlinedTextField(name, { name = it }, label = { Text("Or a new collection") }, singleLine = true)
            }
        },
        confirmButton = {
            TextButton(enabled = name.isNotBlank(), onClick = {
                scope.launch {
                    runCatching { vm.server.newCollection(name.trim(), bp.book.id) }
                        .onSuccess { vm.messages.tryEmit("Made ${it.name}") }.onFailure { vm.messages.tryEmit(it.message ?: "Couldn't make it") }
                    close()
                }
            }) { Text("Make it") }
        },
        dismissButton = { TextButton(onClick = close) { Text("Cancel") } },
    )
}

// --- a series, an author, a collection -----------------------------------------------------------------------

@Composable
internal fun BookRow(vm: AppViewModel, b: BookSummary, lead: String? = null) {
    val p by vm.player.collectAsStateWithLifecycle()
    val now = p.bookId == b.id
    Row(Modifier.fillMaxWidth().clickable { vm.open(Screen.BookPage(b.id, b.title)) }.padding(16.dp, 8.dp, 8.dp, 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        if (lead != null) Text(lead, Modifier.width(40.dp), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        BookCover(b, 60.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(b.title, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall,
                color = if (b.finished && !now) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface)
            Quiet(listOfNotNull(b.authors.joinToString(", ").ifEmpty { null }, b.label()).joinToString(" · "), lines = 1)
        }
        IconButton(onClick = { if (now) vm.togglePlay() else playById(vm, b.id) }) {
            Icon(if (now && p.isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow, if (b.started) "Resume" else "Play", tint = Accent)
        }
    }
}

@Composable
fun BookSeriesScreen(vm: AppViewModel, page: Screen.BookSeriesPage) {
    Page(vm, page.name) { pad ->
        Loaded(vm, "bookseries:${page.name}", { vm.server.bookSeries(page.name) }) { s ->
            val start = s.books.firstOrNull { it.id == s.startBook }
            LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
                item {
                    Column(Modifier.fillMaxWidth().background(tintBrush(null, 700f)).padding(20.dp, 8.dp, 20.dp, 16.dp),
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        s.books.firstOrNull()?.let { BookCover(it, 180.dp) }
                        Spacer(Modifier.height(14.dp))
                        Text("SERIES", style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.7f))
                        Text(s.name, style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center)
                        Quiet(listOfNotNull(s.books.firstOrNull()?.authors?.joinToString(", "),
                            if (s.missing.isEmpty()) "${s.books.size} books" else "${s.books.size} of ${s.books.size + s.missing.size} books").joinToString(" · "))
                        Quiet(when {
                            s.books.all { it.finished } -> "You've finished every book"
                            start != null -> "Play series starts at “${start.title}”" + if (start.started) ", where you stopped" else ""
                            else -> ""
                        }, Modifier.padding(top = 4.dp))
                        Spacer(Modifier.height(14.dp))
                        BigPlay(label = "Play series") { vm.playBooks(s.books.map { it.id }, "the ${s.name} series", s.startBook) }
                    }
                }
                // yours and the ones you don't have, in series order (Josh, 2 Dec 2026)
                val seqOf = { q: String? -> q?.toDoubleOrNull() ?: 1e6 }
                val rows: List<Pair<Double, Any>> = (s.books.map { b -> seqOf(b.series.firstOrNull { seriesKey(it.name) == seriesKey(s.name) }?.seq) to b } +
                    s.missing.map { m -> seqOf(m.seq) to m }).sortedBy { it.first }
                items(rows.size, key = { i -> (rows[i].second as? com.dielify.app.net.BookSummary)?.id ?: ("m" + (rows[i].second as com.dielify.app.net.MissingBook).asin) }) { i ->
                    when (val x = rows[i].second) {
                        is com.dielify.app.net.BookSummary ->
                            BookRow(vm, x, lead = x.series.firstOrNull { seriesKey(it.name) == seriesKey(s.name) }?.seq?.let { "#$it" } ?: "–")
                        is com.dielify.app.net.MissingBook -> MissingBookRow(x)
                    }
                }
            }
        }
    }
}

@Composable
fun BookAuthorScreen(vm: AppViewModel, page: Screen.BookAuthorPage) {
    var open by rememberSaveable { mutableStateOf(false) }
    Page(vm, page.name) { pad ->
        Loaded(vm, "bookauthor:${page.name}", { vm.server.bookAuthor(page.name) }) { a ->
            LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
                item {
                    Column(Modifier.fillMaxWidth().background(tintBrush(null, 700f)).padding(20.dp, 8.dp, 20.dp, 8.dp),
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        Thumb(a.photoUrl?.let { vm.server.url(it) }, 160.dp, round = true)
                        Spacer(Modifier.height(14.dp))
                        Text("AUTHOR", style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.7f))
                        Text(a.name, style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center)
                        Quiet("${a.books.size} book${if (a.books.size == 1) "" else "s"} on your shelf")
                    }
                }
                item {
                    val bio = a.description
                    if (bio.isNullOrBlank()) Quiet(if (a.lookedUp) "No bio found for this author." else "Looking up a bio and photo… open this page again in a minute.",
                        Modifier.padding(16.dp))
                    else Column(Modifier.fillMaxWidth().clickable { open = !open }.padding(16.dp, 8.dp)) {
                        Text(bio, maxLines = if (open) Int.MAX_VALUE else 4, overflow = TextOverflow.Ellipsis,
                            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(if (open) "Less" else "More", Modifier.padding(top = 4.dp), color = Accent, style = MaterialTheme.typography.labelLarge)
                    }
                }
                if (a.series.isNotEmpty()) {
                    item { Heading("Series") }
                    item {
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(a.series, key = { it.name }) { x -> SeriesTile(vm, x) }
                        }
                    }
                }
                item { Heading("Books") }
                items(a.books, key = { it.id }) { b -> BookRow(vm, b) }
            }
        }
    }
}

@Composable
fun BookCollectionScreen(vm: AppViewModel, page: Screen.BookCollectionPage) {
    Page(vm, page.name) { pad ->
        Loaded(vm, "bookcol:${page.id}", { vm.server.bookCollection(page.id) }) { c ->
            LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = 24.dp)) {
                item {
                    Column(Modifier.fillMaxWidth().padding(20.dp, 8.dp, 20.dp, 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                        Text("COLLECTION", style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.7f))
                        Text(c.name, style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center)
                        if (c.description.isNotBlank()) Quiet(c.description)
                        Quiet("${c.books.size} books · ${hoursMin(c.books.sumOf { it.durationS })}")
                        Spacer(Modifier.height(12.dp))
                        BigPlay(enabled = c.books.isNotEmpty(), label = "Play collection") { vm.playBooks(c.books.map { it.id }, c.name) }
                    }
                }
                if (c.books.isEmpty()) item { Quiet("No books in it yet. Use “Add to a collection” on a book's page.", Modifier.padding(16.dp)) }
                items(c.books, key = { it.id }) { b -> BookRow(vm, b) }
            }
        }
    }
}

// --- adding books from the phone -------------------------------------------------------------------------------

/** Pick audiobook files on the phone; they go to the PC's audiobooks folder as a book (or several). */
@Composable
fun rememberBookImport(vm: AppViewModel, done: () -> Unit): () -> Unit {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var progress by remember { mutableStateOf<Pair<String, Float>?>(null) }
    var whoFor by remember { mutableStateOf<List<BookPage>>(emptyList()) }
    whoFor.firstOrNull()?.let { bp -> WhoForDialog(vm, bp) { whoFor = whoFor.drop(1); done() } }
    progress?.let { (line, f) ->
        AlertDialog(onDismissRequest = {}, title = { Text("Adding to your audiobooks") }, confirmButton = {},
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    LinearProgressIndicator(progress = { f }, modifier = Modifier.fillMaxWidth(), drawStopIndicator = {})
                    Quiet(line)
                }
            })
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        scope.launch {
            try {
                val files = uris.map { u ->
                    ctx.contentResolver.query(u, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                        c.moveToFirst()
                        Triple(u, c.getString(0) ?: "book", c.getLong(1))
                    } ?: Triple(u, "book", -1L)
                }
                // anything that isn't part of an audiobook (a PDF, a program) is left out, not an error (Josh, 2 Dec)
                val bookFile = Regex("\\.(m4b|m4a|mp3|opus|ogg|oga|flac|aac|mp4|jpe?g|png|webp|opf|txt|nfo|cue|json)$", RegexOption.IGNORE_CASE)
                val skipped = files.filter { !bookFile.containsMatchIn(it.second) }.map { it.second }
                val kept = files.filter { bookFile.containsMatchIn(it.second) }
                if (files.none { Regex("\\.(m4b|m4a|mp3|opus|ogg|oga|flac|aac|mp4)$", RegexOption.IGNORE_CASE).containsMatchIn(it.second) }) {
                    vm.messages.tryEmit("No audio files in there"); return@launch
                }
                val total = kept.sumOf { maxOf(0L, it.third) }.coerceAtLeast(1L)
                var sent = 0L
                val id = vm.server.startBookImport().id
                for ((u, name, size) in kept) {
                    progress = name to (sent.toFloat() / total)
                    val before = sent
                    vm.server.uploadBookFile(id, name, size, { ctx.contentResolver.openInputStream(u) ?: throw java.io.IOException("Can't read $name") }) { n ->
                        progress = name to ((before + n).toFloat() / total)
                    }
                    sent += maxOf(0L, size)
                }
                progress = "Looking up the book…" to 1f
                val finished = vm.server.finishBookImport(id)
                val result = finished.books
                progress = null
                val out = skipped + finished.leftOut
                if (out.isNotEmpty()) vm.messages.tryEmit("Left out ${out.size} file${if (out.size == 1) "" else "s"} that " +
                    "${if (out.size == 1) "isn't" else "aren't"} part of an audiobook: ${out.take(3).joinToString(", ")}${if (out.size > 3) "…" else ""}")
                result.forEach { bp ->
                    vm.messages.tryEmit(when (bp.book.matchState) {
                        "needs" -> "Added “${bp.book.title}”. Dielify isn't sure which book it is: pick the right one on the PC"
                        "nomatch" -> "Added “${bp.book.title}”. Dielify couldn't find it: give it another title or the Audible link on the PC"
                        "auto" -> "Added “${bp.book.title}” (details from ${bp.matchedFrom})"
                        else -> "Added “${bp.book.title}”"
                    })
                }
                whoFor = result.filter { it.canEdit && it.sharedWith.size > 1 }
                done()
            } catch (e: Exception) {
                progress = null
                vm.messages.tryEmit(e.message ?: "Couldn't add the book")
            }
        }
    }
    return { picker.launch(arrayOf("audio/*", "application/octet-stream", "video/mp4")) }
}

// --- Now playing for a book -------------------------------------------------------------------------------------

/** The chapter you're in, how much is left, the chapter list and a bookmark button. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BookNowPlaying(vm: AppViewModel) {
    val p by vm.player.collectAsStateWithLifecycle()
    var here by remember { mutableDoubleStateOf(0.0) }
    var sheet by remember { mutableStateOf(false) }
    val item = vm.controller?.currentMediaItem
    val chapters = remember(p.bookId, p.title) { MediaItems.chapters(item) }
    val length = MediaItems.bookLength(item)
    LaunchedEffect(p.bookId) { while (true) { here = vm.bookPosition() ?: 0.0; delay(1000) } }
    val i = chapters.indexOfLast { it.startS <= here + 0.25 }
    val ch = chapters.getOrNull(i)
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
        if (ch != null) Text("Chapter ${i + 1} of ${chapters.size}: ${ch.title}", maxLines = 1, overflow = TextOverflow.Ellipsis,
            style = MaterialTheme.typography.labelLarge, color = Color.White.copy(alpha = 0.85f))
        if (length > 0) Text("${hoursMin(maxOf(0.0, length - here))} left in the book", style = MaterialTheme.typography.labelSmall,
            color = Color.White.copy(alpha = 0.6f))
        Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            AssistChip(onClick = { sheet = true }, label = { Text("Chapters") }, leadingIcon = { Icon(Icons.Filled.FormatListNumbered, null, Modifier.size(18.dp)) })
            AssistChip(onClick = { vm.askBookmark.value = true }, label = { Text("Bookmark") }, leadingIcon = { Icon(Icons.Filled.BookmarkAdd, null, Modifier.size(18.dp)) })
        }
    }
    if (sheet) ModalBottomSheet(onDismissRequest = { sheet = false }) {
        Text("Chapters", Modifier.padding(16.dp, 0.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
        LazyColumn(Modifier.fillMaxWidth().height(480.dp)) {
            items(chapters.size) { k ->
                val c = chapters[k]
                val on = k == i
                Row(Modifier.fillMaxWidth().clickable { vm.seekInBook(c.startS); sheet = false }
                    .background(if (on) MaterialTheme.colorScheme.surfaceContainerHigh else Color.Transparent).padding(16.dp, 12.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Text("${k + 1}", Modifier.width(32.dp), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(c.title, Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis, color = if (on) Accent else MaterialTheme.colorScheme.onSurface)
                    Text(formatDuration(c.startS.toLong()), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (k < chapters.size - 1) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }
        }
    }
}

/** Bookmark the place playing, with an optional note (asked from Now playing or the book page). */
@Composable
fun BookmarkDialog(vm: AppViewModel) {
    val ask by vm.askBookmark.collectAsStateWithLifecycle()
    if (!ask) return
    var note by remember { mutableStateOf("") }
    val at = remember { vm.bookPosition() ?: 0.0 }
    AlertDialog(
        onDismissRequest = { vm.askBookmark.value = false },
        icon = { Icon(Icons.Filled.BookmarkAdd, null) },
        title = { Text("Bookmark at ${formatDuration(at.toLong())}") },
        text = { OutlinedTextField(note, { note = it }, label = { Text("A note (optional)") }) },
        confirmButton = { TextButton(onClick = { vm.askBookmark.value = false; vm.bookmarkHere(note) }) { Text("Save") } },
        dismissButton = { TextButton(onClick = { vm.askBookmark.value = false }) { Text("Cancel") } },
    )
}


/** A book of the series you don't have: greyed, "Not in your library", tap = the book on Audible. */
@Composable
private fun MissingBookRow(m: com.dielify.app.net.MissingBook) {
    val context = androidx.compose.ui.platform.LocalContext.current
    Row(Modifier.fillMaxWidth().clickable(enabled = m.link != null) {
        runCatching { context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(m.link))) }
    }.padding(horizontal = 16.dp, vertical = 8.dp).graphicsLayer { alpha = 0.5f }, verticalAlignment = Alignment.CenterVertically) {
        Text(m.seq?.let { "#$it" } ?: "–", Modifier.width(36.dp), style = MaterialTheme.typography.labelLarge)
        Thumb(m.coverUrl, 52.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(m.title, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(listOfNotNull("Not in your library", m.released?.take(4)?.let { "out $it" }).joinToString(" · "),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
