package com.dielify.app.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Podcast and audiobook listening (Stats, 1 Dec 2026), kept apart from music stats. */
@Serializable data class DayListening(val day: String, val seconds: Double)
@Serializable data class ShowListening(val id: String, val title: String, val thumbnail: String? = null, val seconds: Int)

@Serializable
data class PodcastStats(
    @SerialName("total_s") val totalS: Int,
    @SerialName("week_s") val weekS: Int,
    @SerialName("month_s") val monthS: Int,
    val days: List<DayListening>,
    val shows: List<ShowListening>,
    val finished: Int,
)

@Serializable data class BookTime(val book: BookSummary, val seconds: Double)

@Serializable
data class BookStats(
    @SerialName("total_s") val totalS: Double,
    @SerialName("today_s") val todayS: Double,
    @SerialName("week_s") val weekS: Double,
    val days: List<DayListening>,
    val books: List<BookTime>,
    @SerialName("finished_count") val finishedCount: Int,
    @SerialName("streak_days") val streakDays: Int,
)
