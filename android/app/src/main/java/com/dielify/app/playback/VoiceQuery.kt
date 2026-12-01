package com.dielify.app.playback

import java.text.Normalizer

/**
 * "Hey Google, play <words> on Dielify" (phone or car): what the words ask for.
 * Google sends the spoken words, sometimes with a hint (artist / album / playlist / title)
 * in MEDIA_PLAY_FROM_SEARCH's extras. Pure, so it's unit-tested (LogicTest).
 */
data class VoiceQuery(val kind: Kind, val name: String, val words: String = name) {
    enum class Kind { RESUME, ANY, SONG, ALBUM, ARTIST, PLAYLIST, PODCAST, BOOK }

    companion object {
        // android.provider.MediaStore EXTRA_MEDIA_FOCUS values
        private const val FOCUS_ARTIST = "vnd.android.cursor.item/artist"
        private const val FOCUS_ALBUM = "vnd.android.cursor.item/album"
        private const val FOCUS_PLAYLIST = "vnd.android.cursor.item/playlist"
        private const val FOCUS_SONG = "vnd.android.cursor.item/audio"
        private const val FOCUS_ANY = "vnd.android.cursor.item/*"

        private val PATTERNS: List<Pair<Regex, Kind>> = listOf(
            Regex("^(?:the )?(?:latest |newest |new |next )?episode of (?:the )?(.+?)(?: podcast)?$") to Kind.PODCAST,
            Regex("^(?:the )?podcast (.+)$") to Kind.PODCAST,
            Regex("^(?:the )?(.+) podcast$") to Kind.PODCAST,
            Regex("^(?:the |my )?audio ?book (.+)$") to Kind.BOOK,
            Regex("^book (.+)$") to Kind.BOOK,
            Regex("^(?:the )?(.+) (?:audio ?book|book)$") to Kind.BOOK,
            Regex("^(?:my |the )?playlist (.+)$") to Kind.PLAYLIST,
            Regex("^(?:my |the )?(.+) playlist$") to Kind.PLAYLIST,
            Regex("^(?:the )?album (.+)$") to Kind.ALBUM,
            Regex("^(?:the )?(.+) album$") to Kind.ALBUM,
            Regex("^(?:songs|music|something|anything|some songs|some music|tracks) (?:by|from) (.+)$") to Kind.ARTIST,
            Regex("^(?:the )?artist (.+)$") to Kind.ARTIST,
            Regex("^(?:the )?song (.+)$") to Kind.SONG,
        )
        private val RESUME = setOf("", "music", "some music", "something", "anything", "dielify", "my music",
            "songs", "some songs", "a song")
        private val LIKED = Regex("^(?:my )?(?:liked|favourite|favorite) (?:songs|music)$")

        /** [focus] = EXTRA_MEDIA_FOCUS; [artist] / [album] / [playlist] = the matching MediaStore extras. */
        fun parse(words: String?, focus: String? = null, artist: String? = null, album: String? = null,
                  playlist: String? = null): VoiceQuery {
            val q = clean(words ?: "")
            when (focus) {
                FOCUS_ARTIST -> (artist ?: q).takeIf { it.isNotBlank() }?.let { return VoiceQuery(Kind.ARTIST, clean(it)) }
                FOCUS_ALBUM -> (album ?: q).takeIf { it.isNotBlank() }?.let { return VoiceQuery(Kind.ALBUM, clean(it)) }
                FOCUS_PLAYLIST -> (playlist ?: q).takeIf { it.isNotBlank() }?.let { return VoiceQuery(Kind.PLAYLIST, clean(it)) }
                FOCUS_SONG -> if (q.isNotBlank()) return VoiceQuery(Kind.SONG, q)
                FOCUS_ANY -> return VoiceQuery(Kind.RESUME, "")
            }
            if (q in RESUME) return VoiceQuery(Kind.RESUME, "")
            if (LIKED.matches(q)) return VoiceQuery(Kind.PLAYLIST, "liked songs")
            for ((re, kind) in PATTERNS) re.matchEntire(q)?.let { m ->
                val name = m.groupValues[1].trim()
                if (name.isNotEmpty()) return VoiceQuery(kind, name, q)
            }
            return VoiceQuery(Kind.ANY, q)
        }

        /** Lower case, accents and punctuation gone, "&" = "and", single spaces. Also used to compare names. */
        fun clean(s: String): String = Normalizer.normalize(s, Normalizer.Form.NFKD)
            .replace(Regex("\\p{M}+"), "")
            .lowercase()
            .replace("&", " and ")
            .replace(Regex("[^\\p{L}\\p{N} ]+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()

        /** How well [candidate] fits the spoken [name]: 3 = same, 2 = starts with it, 1 = contains it, 0 = no. */
        fun fit(name: String, candidate: String): Int {
            val a = clean(name).removePrefix("the ")
            val b = clean(candidate).removePrefix("the ")
            return when {
                a.isEmpty() || b.isEmpty() -> 0
                a == b -> 3
                b.startsWith(a) || a.startsWith(b) && b.length >= 4 -> 2
                b.contains(a) && a.length >= 4 -> 1
                else -> 0
            }
        }
    }
}
