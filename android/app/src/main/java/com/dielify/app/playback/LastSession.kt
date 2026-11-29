package com.dielify.app.playback

import android.content.Context
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import com.dielify.app.net.RemoteSong
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File

/**
 * Pick up where you left off (Josh, 29 Nov: parity): the list that was playing and the place in the song,
 * kept on the phone. Restored (paused) when the app starts, and handed to Android when a headset, the car
 * or the media controls press play while the app isn't running (MediaSession playback resumption).
 */
class LastSession(context: Context) {
    @Serializable
    data class Saved(val songs: List<RemoteSong>, val index: Int, val positionMs: Long)

    private val file = File(context.filesDir, "last_session.json")
    private val json = Json { ignoreUnknownKeys = true }
    private var lastSave = 0L

    fun save(player: Player, force: Boolean = false) {
        val now = System.currentTimeMillis()
        if (!force && now - lastSave < 5_000) return
        if (player.mediaItemCount == 0) return
        lastSave = now
        val n = player.mediaItemCount
        val start = (player.currentMediaItemIndex - 200).coerceAtLeast(0)
        val end = (start + MAX).coerceAtMost(n)
        val songs = (start until end).map { MediaItems.toSong(player.getMediaItemAt(it)) }
        // played to the very end: next time that song starts again from the beginning
        val pos = if (player.playbackState == Player.STATE_ENDED) 0L else player.currentPosition.coerceAtLeast(0)
        val saved = Saved(songs, player.currentMediaItemIndex - start, pos)
        runCatching {
            val tmp = File(file.path + ".tmp")
            tmp.writeText(json.encodeToString(Saved.serializer(), saved))
            tmp.renameTo(file) || run { file.delete(); tmp.renameTo(file) }
        }
    }

    /** The saved list as media items, the song to start at, and where in it. */
    fun load(): Triple<List<MediaItem>, Int, Long>? = runCatching {
        val s = json.decodeFromString(Saved.serializer(), file.readText())
        val items = s.songs.mapNotNull(MediaItems::fromSong)
        if (items.isEmpty()) null else Triple(items, s.index.coerceIn(0, items.size - 1), s.positionMs)
    }.getOrNull()

    companion object { const val MAX = 1000 }
}
