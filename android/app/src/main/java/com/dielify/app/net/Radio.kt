package com.dielify.app.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Live radio (1 Dec 2026): stations from radio-browser.info, played through the PC (api/radio). */
@Serializable
data class Station(
    val id: String,
    val name: String,
    val favicon: String? = null,
    val homepage: String? = null,
    val tags: List<String> = emptyList(),
    val country: String? = null,
    val countrycode: String? = null,
    val codec: String? = null,
    val bitrate: Int = 0,
    val favourite: Boolean = false,
    @SerialName("stream_url") val streamUrl: String,
) {
    /** "pop, hits · AU" */
    val about: String get() = listOfNotNull(tags.take(2).joinToString(", ").ifEmpty { null }, countrycode).joinToString(" · ")
        .ifEmpty { "Live radio" }
}

@Serializable data class StationList(val stations: List<Station>)

@Serializable
data class RadioHome(
    val favourites: List<Station>,
    val recent: List<Station>,
    @SerialName("near_you") val nearYou: List<Station>,
    val country: String? = null,
    val popular: List<Station>,
    val genres: List<String>,
    val kid: Boolean = false,
)

@Serializable
data class OnAir(val text: String? = null, val artist: String? = null, val title: String? = null, val since: Double? = null) {
    /** "Title · Artist", or null when the station isn't saying. */
    val line: String? get() = title?.let { t -> listOfNotNull(t, artist).joinToString(" · ") }
}

@Serializable data class StationFavourite(val favourite: Boolean)

@Serializable
data class RadioSaveResult(val song: Item? = null, val queued: Boolean = false, val message: String)
