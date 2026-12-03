package com.dielify.app

import com.dielify.app.net.JamSongIn
import com.dielify.app.net.Ratings
import com.dielify.app.net.Server
import com.dielify.app.net.pairCode
import com.dielify.app.net.BookSummary
import com.dielify.app.net.upTo
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** The phone's own logic, run on the PC in seconds (no phone or emulator needed). */
class LogicTest {
    private fun repoFile(path: String): File = generateSequence(File("").absoluteFile) { it.parentFile }
        .map { File(it, path) }.first { it.exists() }

    // --- finding the PC ---------------------------------------------------------------------------

    @Test fun addressesAreReadTheWayPeopleTypeThem() {
        assertEquals("http://192.168.1.249:4747/", Server.parseAddress("192.168.1.249").toString())
        assertEquals("http://192.168.1.249:4747/", Server.parseAddress(" 192.168.1.249/ ").toString())
        assertEquals("http://192.168.1.249:4796/", Server.parseAddress("192.168.1.249:4796").toString())
        assertEquals("http://gamerig.tail1234.ts.net:4747/", Server.parseAddress("http://gamerig.tail1234.ts.net").toString())
        assertNull(Server.parseAddress(""))
        assertNull(Server.parseAddress("not an address at all"))
    }

    @Test fun tailscaleAddressesAreRecognised() {
        assertTrue(Server.isTailscale("100.73.103.100"))
        assertTrue(Server.isTailscale("100.127.0.1"))
        assertTrue(Server.isTailscale("gamerig.tail1234.ts.net"))
        assertFalse(Server.isTailscale("100.128.0.1"))  // outside 100.64.0.0/10
        assertFalse(Server.isTailscale("192.168.1.249"))
    }

    @Test fun homeAddressesAreTriedBeforeTailscale() {
        val merged = Server.mergeAddresses(listOf("100.73.103.100"), listOf("192.168.1.249", "100.73.103.100:4747"))
        assertEquals(listOf("192.168.1.249", "100.73.103.100"), merged)  // no duplicate, home first
    }

    @Test fun errorsReadLikeWordsNotCodes() {
        assertEquals("Sign in first", Server.errorMessage(401, """{"detail":"Sign in first"}"""))
        assertEquals("This phone's sign-in isn't accepted any more. Sign in again.", Server.errorMessage(401, ""))
        assertEquals("Something went wrong on the PC (error 500). Try again.", Server.errorMessage(500, "<html>"))
    }

    @Test fun pairingCodesFromQrLinksOrTyping() {
        assertEquals("KDW7-RT3P", pairCode("dielify://pair/KDW7-RT3P"))
        assertEquals("KDW7-RT3P", pairCode(" kdw7rt3p "))
        assertEquals("KDW7-RT3P", pairCode("kdw7 rt3p"))
    }

    // --- the same rules as the PC (tests/fixtures/shared_rules.json, checked by the PC's tests too) ---

    @Test fun ratingKeysMatchThePc() {
        val shared = Json.parseToJsonElement(repoFile("tests/fixtures/shared_rules.json").readText()).jsonObject
        for ((name, key) in shared["artist_key"]!!.jsonObject)
            assertEquals("artist key of \"$name\"", key.jsonPrimitive.content, Ratings.artistKey(name))
        for ((text, parts) in shared["split_artists"]!!.jsonObject)
            assertEquals("artists in \"$text\"", parts.jsonArray.map { it.jsonPrimitive.content }, Ratings.splitArtists(text))
        for ((name, key) in shared["series_key"]!!.jsonObject)
            assertEquals("series key of \"$name\"", key.jsonPrimitive.content, com.dielify.app.ui.seriesKey(name))
        assertEquals("tr-12", Ratings.songKey(null, 12))
        assertEquals("abc", Ratings.songKey("abc", 12))
    }

    // --- what the phone sends -----------------------------------------------------------------------

    @Test fun jamSongsAlwaysSayWhatTheyAre() {
        // defaults aren't encoded (Server.json); the PC needs "type" (the 10 Nov 2026 bug)
        val sent = Server.json.encodeToString(JamSongIn.serializer(), JamSongIn(id = "abc"))
        assertTrue(sent, sent.contains("\"type\":\"song\""))
    }

    @Test fun theBookYouAreUpTo() {  // same rule as book_api.up_to (tests/test_book_series.py)
        fun b(i: Int, pos: Double = 0.0, fin: Boolean = false, at: Double? = null) =
            BookSummary(id = "b$i", title = "Book $i", durationS = 1000.0, addedAt = 0.0, matchState = "matched", positionS = pos, finished = fin, listenedAt = at)
        org.junit.Assert.assertEquals(0, upTo(listOf(b(1), b(2), b(3))))
        org.junit.Assert.assertEquals(2, upTo(listOf(b(1, fin = true), b(2), b(3, pos = 500.0, at = 10.0))))
        org.junit.Assert.assertEquals(2, upTo(listOf(b(1, fin = true), b(2, fin = true), b(3))))
        org.junit.Assert.assertEquals(3, upTo(listOf(b(1, fin = true), b(2), b(3, fin = true), b(4))))
        org.junit.Assert.assertEquals(1, upTo(listOf(b(1, fin = true), b(2), b(3, fin = true))))
        org.junit.Assert.assertEquals(1, upTo(listOf(b(1, pos = 9.0, at = 1.0), b(2, pos = 9.0, at = 5.0))))
        org.junit.Assert.assertEquals(-1, upTo(listOf(b(1, fin = true))))
    }
}
