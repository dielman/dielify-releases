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
)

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
