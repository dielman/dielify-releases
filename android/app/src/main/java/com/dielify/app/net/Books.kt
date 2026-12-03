package com.dielify.app.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Audiobooks (1.2, Josh 30 Nov 2026): /api/books/* (book_api.py). Books are never music.

@Serializable data class SeriesRef(val name: String, val seq: String? = null)
@Serializable data class BookChapter(val title: String, @SerialName("start_s") val startS: Double)

@Serializable
data class BookSummary(
    val id: String,
    val title: String,
    val subtitle: String? = null,
    val authors: List<String> = emptyList(),
    val narrators: List<String> = emptyList(),
    val series: List<SeriesRef> = emptyList(),
    @SerialName("cover_url") val coverUrl: String? = null,
    @SerialName("duration_s") val durationS: Double,
    @SerialName("position_s") val positionS: Double = 0.0,
    val finished: Boolean = false,
    @SerialName("listened_at") val listenedAt: Double? = null,
    @SerialName("added_at") val addedAt: Double,
    val explicit: Boolean? = null,
    @SerialName("match_state") val matchState: String,
    val genres: List<String> = emptyList(),
    val year: String? = null,
    @SerialName("finished_at") val finishedAt: Double? = null,
) {
    val started get() = !finished && positionS > 5
    val leftS get() = maxOf(0.0, durationS - positionS)
}

@Serializable
data class SeriesSummary(
    val name: String,
    val books: Int,
    @SerialName("cover_url") val coverUrl: String? = null,
    val authors: List<String> = emptyList(),
    @SerialName("next_book") val nextBook: String? = null,
)

@Serializable data class ContinueSeries(val series: SeriesSummary, val book: BookSummary)

@Serializable
data class CollectionSummary(
    val id: String,
    val name: String,
    val description: String = "",
    val books: Int,
    @SerialName("book_ids") val bookIds: List<String> = emptyList(),
    @SerialName("cover_url") val coverUrl: String? = null,
)

@Serializable
data class BookShelf(
    @SerialName("continue_listening") val continueListening: List<BookSummary>,
    @SerialName("continue_series") val continueSeries: List<ContinueSeries> = emptyList(),
    @SerialName("recently_added") val recentlyAdded: List<BookSummary>,
    val finished: List<BookSummary> = emptyList(),
    val books: List<BookSummary>,
    val series: List<SeriesSummary>,
    val collections: List<CollectionSummary> = emptyList(),
    @SerialName("needs_match") val needsMatch: Int,
)

@Serializable
data class BookFile(
    val idx: Int,
    @SerialName("start_s") val startS: Double,
    @SerialName("duration_s") val durationS: Double,
    @SerialName("stream_url") val streamUrl: String,
)

@Serializable
data class Bookmark(
    val id: Long,
    @SerialName("position_s") val positionS: Double,
    val note: String = "",
    @SerialName("created_at") val createdAt: Double,
)

@Serializable data class BookPerson(val name: String, val role: String, @SerialName("has_it") val hasIt: Boolean = false)

@Serializable
data class BookPage(
    val book: BookSummary,
    val description: String? = null,
    val genres: List<String> = emptyList(),
    val publisher: String? = null,
    val year: String? = null,
    val language: String? = null,
    val chapters: List<BookChapter>,
    val files: List<BookFile>,
    @SerialName("matched_from") val matchedFrom: String? = null,
    @SerialName("can_edit") val canEdit: Boolean,
    @SerialName("shared_with") val sharedWith: List<BookPerson> = emptyList(),
    val note: String? = null,
    val bookmarks: List<Bookmark> = emptyList(),
    val collections: List<String> = emptyList(),
    @SerialName("on_my_shelf") val onMyShelf: Boolean = true,
    val others: List<String> = emptyList(),
)

/** A household book that isn't in your books (parents, step 4). */
@Serializable
data class HouseholdBook(val book: BookSummary, val people: List<String>, @SerialName("imported_by") val importedBy: String? = null)

@Serializable
data class SeriesPage(
    val name: String, val books: List<BookSummary>, @SerialName("start_book") val startBook: String? = null,
    val missing: List<MissingBook> = emptyList(),   // the series' books you don't have (Audible), 2 Dec 2026
)

/** A book of a series that isn't in your books (Audible's catalogue). */
@Serializable
data class MissingBook(
    val asin: String,
    val title: String,
    val subtitle: String? = null,
    val seq: String? = null,
    val authors: List<String> = emptyList(),
    val released: String? = null,
    @SerialName("cover_url") val coverUrl: String? = null,
    val link: String? = null,
)

@Serializable
data class AuthorPage(
    val name: String,
    val description: String? = null,
    @SerialName("photo_url") val photoUrl: String? = null,
    @SerialName("looked_up") val lookedUp: Boolean = false,
    val books: List<BookSummary>,
    val series: List<SeriesSummary>,
)

@Serializable data class CollectionPage(val id: String, val name: String, val description: String = "", val books: List<BookSummary>)

@Serializable
data class BookProgressIn(
    @SerialName("position_s") val positionS: Double,
    val finished: Boolean? = null,
    @SerialName("listened_s") val listenedS: Double = 0.0,
    val device: String = "",
)

@Serializable data class BookProgressOut(@SerialName("position_s") val positionS: Double, val finished: Boolean)
@Serializable data class BookmarkIn(@SerialName("position_s") val positionS: Double, val note: String = "")
@Serializable data class BookImportStart(val id: String)
@Serializable data class BookImportDone(val books: List<BookPage>, @SerialName("left_out") val leftOut: List<String> = emptyList())
@Serializable data class BookShelfIn(val people: List<String>)
@Serializable data class CollectionBooks(val books: List<String>)
@Serializable data class CollectionIn(val name: String, val description: String = "", val books: List<String> = emptyList())

/** A book's chapters as one line each ("<start seconds>\t<title>"), carried in the player's items. */
fun chaptersText(chapters: List<BookChapter>) = chapters.joinToString("\n") { "${it.startS}\t${it.title.replace('\n', ' ')}" }
fun chaptersFrom(text: String?): List<BookChapter> = text.orEmpty().lines().mapNotNull { l ->
    val i = l.indexOf('\t')
    if (i < 0) null else l.substring(0, i).toDoubleOrNull()?.let { BookChapter(l.substring(i + 1), it) }
}

/** The book of a series / collection (in order) you're up to, as the PC works it out (book_api.up_to): the one you're
 *  part way through (the last heard), else the one after the last you finished, else the first not finished; -1 = all done. */
fun upTo(bs: List<BookSummary>): Int {
    val started = bs.indices.filter { bs[it].positionS > 0 && !bs[it].finished }
    if (started.isNotEmpty()) return started.maxBy { bs[it].listenedAt ?: 0.0 }
    val lastDone = bs.indexOfLast { it.finished }
    if (lastDone >= 0) {
        val after = (lastDone + 1 until bs.size).firstOrNull { !bs[it].finished }
        if (after != null) return after
    }
    return bs.indexOfFirst { !it.finished }
}
