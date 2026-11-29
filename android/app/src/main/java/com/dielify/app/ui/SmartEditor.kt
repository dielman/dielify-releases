package com.dielify.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.dielify.app.net.SmartPlaylistIn
import com.dielify.app.net.SmartRule
import com.dielify.app.net.SmartRules
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull

// Smart playlists on the phone (Josh, 29 Nov: parity; they could only be made on the PC).
// The same rules as the PC (smart.py): fields, what each can be compared with, sort orders.
private val FIELDS = listOf(
    "artist" to "Artist", "album" to "Album", "title" to "Title", "genre" to "Genre", "plays" to "Plays",
    "year" to "Year", "length_s" to "Length (seconds)", "last_played" to "Last played", "added" to "Added",
    "rating" to "Rating",
)
private val TEXT_OPS = listOf("contains" to "contains", "not_contains" to "doesn't contain", "is" to "is", "is_not" to "is not")
private val NUMBER_OPS = listOf("gt" to "more than", "lt" to "less than", "eq" to "exactly")
private val DAY_OPS = listOf("within" to "in the last (days)", "not_within" to "not in the last (days)")
private val RATINGS = listOf("up" to "Thumbs up", "down" to "Thumbs down", "none" to "Not rated")
private val SORTS = listOf(
    "random" to "Random", "most_played" to "Most played", "least_played" to "Least played",
    "recently_added" to "Recently added", "recently_played" to "Recently played", "title" to "Title",
    "artist" to "Artist", "year" to "Year",
)

private fun opsOf(field: String) = when (field) {
    "artist", "album", "title", "genre" -> TEXT_OPS
    "plays", "year", "length_s" -> NUMBER_OPS
    "last_played", "added" -> DAY_OPS
    else -> listOf("is" to "is")
}

private class RuleRow(field: String, op: String, value: String) {
    var field by mutableStateOf(field)
    var op by mutableStateOf(op)
    var value by mutableStateOf(value)
}

/** Make a smart playlist (playlistId null) or change one's name and rules. */
@Composable
fun SmartEditorDialog(vm: AppViewModel, playlistId: Long?, onDismiss: () -> Unit) {
    var name by remember { mutableStateOf("") }
    var match by remember { mutableStateOf("all") }
    var sort by remember { mutableStateOf("random") }
    var limit by remember { mutableStateOf("100") }
    val rules = remember { mutableStateListOf(RuleRow("artist", "contains", "")) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(playlistId) {
        if (playlistId == null) return@LaunchedEffect
        runCatching { vm.server.smartRules(playlistId) }.onSuccess { s ->
            name = s.name; match = s.rules.match; sort = s.rules.sort; limit = s.rules.limit.toString()
            rules.clear()
            s.rules.rules.forEach { r ->
                val v = r.value.doubleOrNull?.let { if (it % 1.0 == 0.0) it.toLong().toString() else it.toString() } ?: r.value.content
                rules += RuleRow(r.field, r.op, v)
            }
        }.onFailure { error = it.message }
    }
    fun save() {
        busy = true; error = null
        val body = SmartPlaylistIn(name.trim(), SmartRules(match, rules.map { r ->
            val v = if (r.field in setOf("plays", "year", "length_s", "last_played", "added"))
                r.value.trim().toDoubleOrNull()?.let { JsonPrimitive(it) } ?: JsonPrimitive(r.value.trim())
            else JsonPrimitive(r.value.trim())
            SmartRule(r.field, r.op, v)
        }, sort, limit.toIntOrNull() ?: 100))
        scope.launch {
            try {
                val d = if (playlistId == null) vm.server.createSmart(body) else vm.server.saveSmartRules(playlistId, body)
                vm.playlistsVersion.value++
                onDismiss()
                if (playlistId == null) vm.open(Screen.PlaylistPage(d.playlist.id, d.playlist.name))
            } catch (e: Exception) {
                error = e.message ?: "That didn't work"; busy = false
            }
        }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (playlistId == null) "Smart playlist" else "Change the rules") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Songs from your library that match, worked out again as your library and plays change.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedTextField(name, { name = it }, label = { Text("Name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Songs that match ")
                    Choice(listOf("all" to "all the rules", "any" to "any rule"), match) { match = it }
                }
                rules.forEachIndexed { i, r ->
                    Column(Modifier.fillMaxWidth()) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Choice(FIELDS, r.field) { f ->
                                r.field = f
                                if (opsOf(f).none { it.first == r.op }) r.op = opsOf(f).first().first
                                if (f == "rating") r.value = "up" else if (r.value in RATINGS.map { it.first }) r.value = ""
                            }
                            Choice(opsOf(r.field), r.op) { r.op = it }
                            Spacer(Modifier.weight(1f))
                            if (rules.size > 1) IconButton(onClick = { rules.removeAt(i) }) { Icon(Icons.Filled.Close, "Remove this rule") }
                        }
                        if (r.field == "rating") Choice(RATINGS, r.value) { r.value = it }
                        else OutlinedTextField(
                            r.value, { r.value = it }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                            placeholder = { Text(if (r.field in setOf("artist", "album", "title", "genre")) "Type a word" else "A number") },
                            keyboardOptions = KeyboardOptions(keyboardType = if (r.field in setOf("artist", "album", "title", "genre"))
                                KeyboardType.Text else KeyboardType.Number),
                        )
                    }
                }
                OutlinedButton(onClick = { rules += RuleRow("artist", "contains", "") }) {
                    Icon(Icons.Filled.Add, null); Spacer(Modifier.width(4.dp)); Text("Add a rule")
                }
                Row(verticalAlignment = Alignment.CenterVertically) { Text("Order: "); Choice(SORTS, sort) { sort = it } }
                OutlinedTextField(limit, { limit = it.filter(Char::isDigit).take(4) }, label = { Text("At most (songs)") },
                    singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                error?.let { Spacer(Modifier.height(4.dp)); Text(it, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = { TextButton(enabled = !busy && name.isNotBlank(), onClick = { save() }) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun Choice(options: List<Pair<String, String>>, value: String, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    TextButton(onClick = { open = true }) { Text(options.firstOrNull { it.first == value }?.second ?: value) }
    DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
        options.forEach { (k, label) -> DropdownMenuItem(text = { Text(label) }, onClick = { open = false; onPick(k) }) }
    }
}
