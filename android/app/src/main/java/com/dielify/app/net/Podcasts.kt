package com.dielify.app.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Podcasts (1.1, Josh 30 Nov 2026): /api/podcasts/* (podcast_api.py). Kept apart from music.

@Serializable
data class PodShow(
    val id: String,
    val title: String,
    val author: String? = null,
    val description: String? = null,
    val thumbnail: String? = null,
    val subscribed: Boolean = false,
    val downloaded: Int = 0,
    @SerialName("new_count") val newCount: Int = 0,
    @SerialName("latest_at") val latestAt: Double? = null,
)

@Serializable data class PodShowList(val shows: List<PodShow>)

@Serializable
data class PodEpisode(
    val id: String,
    @SerialName("show_id") val showId: String,
    val title: String,
    val description: String? = null,
    val date: String? = null,
    @SerialName("duration_s") val durationS: Int? = null,
    val thumbnail: String? = null,
    val downloaded: Boolean = false,
    @SerialName("stream_url") val streamUrl: String,
    @SerialName("position_s") val positionS: Double = 0.0,
    val played: Boolean = false,
    @SerialName("published_at") val publishedAt: Double? = null,
) {
    /** How old it is: "Today", "Yesterday", "3 days ago", "Nov 9", "Nov 9, 2024" (falls back to the PC's words). */
    val age: String? get() = publishedAt?.let { ageWords(it) } ?: date?.takeIf { !it.contains("view", true) }
}

fun ageWords(unix: Double, now: Long = System.currentTimeMillis()): String {
    val then = java.time.Instant.ofEpochMilli((unix * 1000).toLong()).atZone(java.time.ZoneId.systemDefault()).toLocalDate()
    val today = java.time.Instant.ofEpochMilli(now).atZone(java.time.ZoneId.systemDefault()).toLocalDate()
    val days = java.time.temporal.ChronoUnit.DAYS.between(then, today)
    return when {
        days <= 0 -> "Today"
        days == 1L -> "Yesterday"
        days < 7 -> "$days days ago"
        then.year == today.year -> then.format(java.time.format.DateTimeFormatter.ofPattern("MMM d"))
        else -> then.format(java.time.format.DateTimeFormatter.ofPattern("MMM d, yyyy"))
    }
}

@Serializable data class PodShowPage(val show: PodShow, val episodes: List<PodEpisode>)
@Serializable data class PodNewEpisode(val episode: PodEpisode, val show: PodShow)
@Serializable data class PodNewEpisodes(val episodes: List<PodNewEpisode>, val count: Int)
/** The Podcasts tab in one call (GET /api/podcasts/home). */
@Serializable data class PodcastHome(
    @SerialName("continue_listening") val continueListening: List<PodNewEpisode>,
    val new: List<PodNewEpisode>,
    val shows: List<PodShow>,
)
@Serializable data class PodSubscription(val subscribed: Boolean)
@Serializable data class PodRssLink(val url: String)
@Serializable data class PodEpisodeDownload(@SerialName("show_id") val showId: String)

@Serializable
data class PodProgress(
    @SerialName("position_s") val positionS: Double,
    @SerialName("duration_s") val durationS: Double? = null,
    val played: Boolean? = null,
)

@Serializable
data class PodProgressOut(
    @SerialName("position_s") val positionS: Double,
    @SerialName("duration_s") val durationS: Double? = null,
    val played: Boolean,
)
