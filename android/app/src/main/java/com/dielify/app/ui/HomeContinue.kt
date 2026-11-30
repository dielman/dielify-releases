package com.dielify.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.dielify.app.net.Album
import com.dielify.app.net.ContinueItem
import kotlinx.coroutines.launch

/** Home's first row: carry on with an album, an episode or a book, the last one heard first. */
@Composable
fun ContinueRow(vm: AppViewModel, items: List<ContinueItem>) {
    if (items.isEmpty()) return
    Text("Continue listening", Modifier.padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 8.dp),
        style = MaterialTheme.typography.titleMedium)
    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        items(items, key = { it.kind + (it.album?.id ?: it.episode?.episode?.id ?: it.book?.id) }) { x ->
            when {
                x.album != null -> ContinueAlbum(vm, x.album)
                x.episode != null -> ContinueCard(vm, x.episode)
                x.book != null -> ContinueBook(vm, x.book)
            }
        }
    }
}

@Composable
private fun ContinueAlbum(vm: AppViewModel, a: Album) {
    val scope = rememberCoroutineScope()
    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shape = RoundedCornerShape(16.dp),
        modifier = Modifier.width(300.dp).clickable { vm.open(Screen.AlbumPage(a.id, a.name)) }) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Cover(vm, a.coverUrl, 76.dp)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text("Album", maxLines = 1, style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(a.name, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface)
                Text(a.artist, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Spacer(Modifier.width(8.dp))
            Box(Modifier.size(44.dp).clip(CircleShape).background(Accent).clickable {
                scope.launch { runCatching { vm.server.album(a.id) }.getOrNull()?.let { vm.play(it.tracks) } }
            }, Alignment.Center) {
                Icon(Icons.Filled.PlayArrow, "Play", tint = Color.White)
            }
        }
    }
}
