package com.dielify.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.FavoriteBorder
import androidx.compose.material.icons.filled.Radio
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import coil3.compose.SubcomposeAsyncImage
import com.dielify.app.net.Station
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** A station's logo (from the station's own site), or a radio on a plain tile. */
@Composable
fun StationArt(url: String?, size: Dp?, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(if (size == null || size > 100.dp) 8.dp else 4.dp)
    val sized = if (size == null) modifier.fillMaxWidth().aspectRatio(1f) else modifier.size(size)
    val placeholder = @Composable {
        Box(Modifier.fillMaxSize(), Alignment.Center) {
            Icon(Icons.Filled.Radio, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    Box(sized.clip(shape).background(MaterialTheme.colorScheme.surfaceVariant)) {
        if (url == null || !url.startsWith("https://")) placeholder()
        else SubcomposeAsyncImage(model = url, contentDescription = null, contentScale = ContentScale.Fit,
            modifier = Modifier.fillMaxSize().padding(if (size != null && size < 60.dp) 4.dp else 12.dp),
            loading = { placeholder() }, error = { placeholder() })
    }
}

/** Hearts shown on screen: changed here at once, before the PC answers. */
private val hearts = mutableStateMapOf<String, Boolean>()

@Composable
private fun Heart(vm: AppViewModel, st: Station) {
    val scope = rememberCoroutineScope()
    val on = hearts[st.id] ?: st.favourite
    IconButton(onClick = {
        hearts[st.id] = !on
        scope.launch { if (vm.setStationFavourite(st, !on) == null) hearts[st.id] = on }
    }) {
        Icon(if (on) Icons.Filled.Favorite else Icons.Filled.FavoriteBorder,
            if (on) "Take out of your stations" else "Add to your stations",
            tint = if (on) Accent else MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** A station in a list: logo, name, genre · country, heart. Tap plays (Next / Previous move along the list). */
@Composable
fun StationRow(vm: AppViewModel, list: List<Station>, index: Int) {
    val st = list[index]
    Row(Modifier.fillMaxWidth().clickable { vm.playStations(list, index) }.padding(start = 16.dp, end = 4.dp, top = 6.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically) {
        StationArt(st.favicon, 52.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(st.name, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(st.about, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Heart(vm, st)
    }
}

/** A station as a tile (shelves on Home and the Radio page). */
@Composable
fun StationTile(vm: AppViewModel, list: List<Station>, index: Int, size: Dp = 128.dp) {
    val st = list[index]
    Column(Modifier.width(size).clickable { vm.playStations(list, index) }) {
        StationArt(st.favicon, size)
        Text(st.name, Modifier.padding(top = 6.dp), maxLines = 2, overflow = TextOverflow.Ellipsis,
            style = MaterialTheme.typography.labelLarge)
        Text(st.about, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun StationShelf(vm: AppViewModel, title: String, list: List<Station>) {
    if (list.isEmpty()) return
    Text(title, Modifier.padding(16.dp, 20.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleLarge)
    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        itemsIndexed(list, key = { _, s -> "st${s.id}" }) { i, _ -> StationTile(vm, list, i) }
    }
}

/** Music > Radio: your stations, recently played, genres, popular near you and everywhere, search by name. */
@Composable
fun RadioTab(vm: AppViewModel) {
    var query by rememberSaveable { mutableStateOf("") }
    var debounced by rememberSaveable { mutableStateOf("") }
    var genre by rememberSaveable { mutableStateOf("") }
    var refresh by remember { mutableIntStateOf(0) }
    LaunchedEffect(query) { delay(350); debounced = query.trim() }
    Column(Modifier.fillMaxSize()) {
        OutlinedTextField(query, { query = it; if (it.isNotBlank()) genre = "" },
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            placeholder = { Text("Find a station by name") }, singleLine = true)
        when {
            debounced.isNotEmpty() || genre.isNotEmpty() ->
                Loaded(vm, "radio:$debounced:$genre", { vm.server.radioSearch(debounced, genre).stations }) { found ->
                    LazyColumn(Modifier.fillMaxSize()) {
                        item {
                            Text(if (genre.isNotEmpty()) "${genre.replaceFirstChar { it.uppercase() }} stations" else "Stations called “$debounced”",
                                Modifier.padding(16.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
                        }
                        if (genre.isNotEmpty()) item {
                            AssistChip(onClick = { genre = "" }, label = { Text("All stations") }, modifier = Modifier.padding(start = 16.dp))
                        }
                        if (found.isEmpty()) item { Text("No stations found.", Modifier.padding(16.dp)) }
                        itemsIndexed(found, key = { _, s -> "f${s.id}" }) { i, _ -> StationRow(vm, found, i) }
                    }
                }
            else -> Loaded(vm, "radio-home#$refresh", { vm.server.radioHome() }, cacheMs = 60_000) { r ->
                LazyColumn(Modifier.fillMaxSize()) {
                    item {
                        Text(if (r.kid) "The radio stations picked for you." else
                            "Live radio from around the world, played through your PC. Heart a station to keep it in your stations (and in the car).",
                            Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (r.favourites.isNotEmpty()) item { StationShelf(vm, "Your stations", r.favourites) }
                    val recent = r.recent.filter { x -> r.favourites.none { it.id == x.id } }
                    if (recent.isNotEmpty()) item { StationShelf(vm, "Recently played", recent) }
                    if (r.genres.isNotEmpty()) item {
                        Text("Genres", Modifier.padding(16.dp, 20.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleLarge)
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            itemsIndexed(r.genres) { _, g -> AssistChip(onClick = { genre = g }, label = { Text(g) }) }
                        }
                    }
                    if (r.nearYou.isNotEmpty()) {
                        item {
                            Text(if (r.kid) "Your stations" else if (r.country != null) "Popular near you" else "Popular",
                                Modifier.padding(16.dp, 20.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleLarge)
                        }
                        itemsIndexed(r.nearYou, key = { _, s -> "n${s.id}" }) { i, _ -> StationRow(vm, r.nearYou, i) }
                    }
                    if (r.popular.isNotEmpty() && r.country != null) {
                        item { Text("Popular everywhere", Modifier.padding(16.dp, 20.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleLarge) }
                        itemsIndexed(r.popular, key = { _, s -> "p${s.id}" }) { i, _ -> StationRow(vm, r.popular, i) }
                    }
                    if (r.favourites.isEmpty() && r.nearYou.isEmpty() && r.popular.isEmpty()) item {
                        Text(if (r.kid) "No stations yet: ask a parent to pick some." else "The radio directory isn't answering right now.",
                            Modifier.padding(16.dp))
                    }
                }
            }
        }
    }
}

/** Home: your hearted stations (nothing shown when there are none). */
@Composable
fun FavouriteStationsShelf(vm: AppViewModel) {
    val list by androidx.compose.runtime.produceState(emptyList<Station>()) {
        value = runCatching { vm.server.radioFavourites().stations }.getOrDefault(emptyList())
    }
    if (list.isNotEmpty()) Column { StationShelf(vm, "Your radio stations", list) }
}
