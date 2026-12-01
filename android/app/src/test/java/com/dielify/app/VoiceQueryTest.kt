package com.dielify.app

import com.dielify.app.playback.VoiceQuery
import com.dielify.app.playback.VoiceQuery.Kind
import org.junit.Assert.assertEquals
import org.junit.Test

/** "Hey Google, play ... on Dielify": what the words ask for. */
class VoiceQueryTest {
    private fun check(words: String, kind: Kind, name: String) {
        val q = VoiceQuery.parse(words)
        assertEquals(words, kind, q.kind)
        assertEquals(words, name, q.name)
    }

    @Test fun plainWordsResume() {
        check("", Kind.RESUME, "")
        check("music", Kind.RESUME, "")
        check("Some Music", Kind.RESUME, "")
    }

    @Test fun namedKinds() {
        check("the latest episode of Planet Money", Kind.PODCAST, "planet money")
        check("podcast The Daily", Kind.PODCAST, "the daily")
        check("Planet Money podcast", Kind.PODCAST, "planet money")
        check("the audiobook Project Hail Mary", Kind.BOOK, "project hail mary")
        check("Dungeon Crawler Carl audiobook", Kind.BOOK, "dungeon crawler carl")
        check("my Bicycle playlist", Kind.PLAYLIST, "bicycle")
        check("playlist road trip", Kind.PLAYLIST, "road trip")
        check("my liked songs", Kind.PLAYLIST, "liked songs")
        check("the album Hot Space", Kind.ALBUM, "hot space")
        check("songs by Queen", Kind.ARTIST, "queen")
        check("music by AC/DC", Kind.ARTIST, "ac dc")
        check("the song Under Pressure", Kind.SONG, "under pressure")
    }

    @Test fun ordinaryTitlesStayWhole() {
        check("The Book Thief", Kind.ANY, "the book thief")
        check("The Book of Love", Kind.ANY, "the book of love")
        // misread kinds fall back to the whole words (PlaybackService.voice), so they keep them
        assertEquals("the album leaf", VoiceQuery.parse("The Album Leaf").words)
    }

    @Test fun anythingElseIsTheWords() {
        check("Under Pressure", Kind.ANY, "under pressure")
        check("Beyoncé", Kind.ANY, "beyonce")
        check("Simon & Garfunkel", Kind.ANY, "simon and garfunkel")
    }

    @Test fun googleHints() {
        assertEquals(VoiceQuery(Kind.ARTIST, "queen"),
            VoiceQuery.parse("Queen", focus = "vnd.android.cursor.item/artist", artist = "Queen"))
        assertEquals(Kind.ALBUM, VoiceQuery.parse("x", focus = "vnd.android.cursor.item/album", album = "Hot Space").kind)
        assertEquals(Kind.RESUME, VoiceQuery.parse("", focus = "vnd.android.cursor.item/*").kind)
    }

    @Test fun fit() {
        assertEquals(3, VoiceQuery.fit("the beatles", "The Beatles"))
        assertEquals(2, VoiceQuery.fit("hot space", "Hot Space (Remastered)"))
        assertEquals(1, VoiceQuery.fit("pressure", "Under Pressure"))
        assertEquals(0, VoiceQuery.fit("abc", "Something else"))
    }
}
