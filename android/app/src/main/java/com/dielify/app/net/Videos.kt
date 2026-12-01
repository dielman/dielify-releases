package com.dielify.app.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** A music video (1 Dec 2026): streamed through the PC, never saved (api/videos). */
@Serializable
data class VideoInfo(
    val id: String,
    val title: String,
    val artist: String? = null,
    @SerialName("duration_s") val durationS: Int? = null,
    val width: Int? = null,
    val height: Int? = null,
    val thumbnail: String? = null,
    @SerialName("picture_url") val pictureUrl: String,
    @SerialName("sound_url") val soundUrl: String,
    @SerialName("watch_url") val watchUrl: String,
)

@Serializable data class VideoFor(val video: Item? = null)

/** A video in a list to watch (a song's video, a search result, a playlist played as videos). */
@Serializable
data class VideoRef(
    val id: String, val title: String, val artist: String? = null,
    val song: Boolean = false,          // a song's id: its official video is looked up when it comes up (none = skipped)
    val durationS: Int? = null,
) {
    companion object {
        /** YouTube items to watch in order: videos as they are, songs by their official video. */
        fun of(items: List<Item>): List<VideoRef> = items.filter { it.isSong }.map {
            VideoRef(it.id, it.title, it.artistText.ifEmpty { null }, song = it.type == "song", durationS = it.durationS)
        }
    }
}
