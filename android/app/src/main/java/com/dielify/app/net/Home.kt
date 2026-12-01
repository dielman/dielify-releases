package com.dielify.app.net

import kotlinx.serialization.Serializable

/** Home's Continue listening (Josh, 1 Dec 2026): albums you played lately, episodes you started, books part way. */
@Serializable
data class ContinueItem(
    val kind: String,   // "album" | "episode" | "book"
    val at: Double,
    val album: Album? = null,
    val episode: PodNewEpisode? = null,
    val book: BookSummary? = null,
)

@Serializable
data class ContinueList(val items: List<ContinueItem>)

@Serializable data class LaterIn(val later: Boolean)

/** One search box for everything (Josh, 1 Dec 2026): your music, YouTube Music, podcasts, your audiobooks. */
@Serializable
data class SearchAll(
    val library: LibrarySearch,
    val songs: List<Item>,
    val albums: List<Item>,
    val artists: List<Item>,
    val shows: List<PodShow>,
    val books: List<BookSummary>,
    val stations: List<Station> = emptyList(),
    val videos: List<Item> = emptyList(),
)
