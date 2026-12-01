package com.dielify.app

import com.dielify.app.net.*
import com.dielify.app.update.PcApp
import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.KSerializer
import kotlinx.serialization.descriptors.PolymorphicKind
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.descriptors.SerialKind
import kotlinx.serialization.descriptors.StructureKind
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * The phone's data types against the PC's API description (docs/openapi.json, written by
 * `dielify server openapi`; tests/test_contract.py on the PC keeps it current).
 *
 * Catches, before anyone installs anything:
 *  - a field the phone expects that the PC doesn't send (renamed on one side: silently empty),
 *  - a field the PC may send as null that the phone can't take (the app would crash reading it),
 *  - a type mismatch (number vs text...),
 *  - a field the PC needs that the phone leaves out of a request (the Jam bug of 10 Nov 2026:
 *    defaults aren't encoded, so "type" never arrived and every phone Jam add got a 422),
 *  - a field the phone sends that the PC doesn't know (ignored by the PC: silently does nothing).
 */
class ContractTest {
    private val spec = Json.parseToJsonElement(locate().readText()).jsonObject
    private val schemas = spec["components"]!!.jsonObject["schemas"]!!.jsonObject

    private fun locate(): File = generateSequence(File("").absoluteFile) { it.parentFile }
        .map { File(it, "docs/openapi.json") }.first { it.exists() }

    /** What the phone sends (encoded with Server.json: defaults and nulls left out). */
    private val requests: List<Pair<String, KSerializer<*>>> = listOf(
        "LoginRequest" to LoginRequest.serializer(), "DownloadRequest" to DownloadRequest.serializer(),
        "dielify__playlist_api__AddSongs" to AddSongs.serializer(), "SongIn" to SongIn.serializer(),
        "dielify__custom_api__AddSongs" to AddToLibrary.serializer(), "BlendIn" to BlendIn.serializer(),
        "EndlessIn" to EndlessIn.serializer(), "FollowIn" to FollowIn.serializer(),
        "ImportPlaylist" to ImportPlaylist.serializer(), "JamAdd" to JamAdd.serializer(),
        "JamStart" to JamStart.serializer(), "JamState" to JamPlaying.serializer(),
        "LinkIn" to LinkIn.serializer(), "NewPlaylist" to NewPlaylist.serializer(),
        "NewReleaseSettings" to NewReleaseSettings.serializer(), "ApproveIn" to PairApproveIn.serializer(),
        "PollIn" to PairPollIn.serializer(), "PairStartIn" to PairStartIn.serializer(),
        "PlayBatch" to PlayBatch.serializer(), "PlayReport" to PlayReport.serializer(),
        "RadioIn" to RadioIn.serializer(), "RatingIn" to RatingIn.serializer(),
        "RenamePlaylist" to RenamePlaylist.serializer(), "ShareIn" to ShareIn.serializer(),
        "TasteIn" to TasteIn.serializer(),
        "DownloadRequest" to JamSongIn.serializer(),  // Jam songs: the PC reads them as download requests
        "SmartPlaylistIn" to SmartPlaylistIn.serializer(), "SmartRules" to SmartRules.serializer(),
        "SmartRule" to SmartRule.serializer(), "ApprovalDecision" to ApprovalDecision.serializer(),
        "Subscription" to PodSubscription.serializer(), "EpisodeDownload" to PodEpisodeDownload.serializer(), "RssLink" to PodRssLink.serializer(),
        "Progress" to PodProgress.serializer(),
        "ProgressIn" to BookProgressIn.serializer(), "BookmarkIn" to BookmarkIn.serializer(), "ShelfIn" to BookShelfIn.serializer(),
        "CollectionBooks" to CollectionBooks.serializer(), "CollectionIn" to CollectionIn.serializer(),
        "Favourite" to StationFavourite.serializer(),
    )

    /** What the phone reads (decoded with Server.json: unknown fields ignored). */
    private val responses: List<Pair<String, KSerializer<*>>> = listOf(
        "LoginResult" to LoginResult.serializer(), "Added" to Added.serializer(), "Album" to Album.serializer(),
        "AlbumDetail" to AlbumDetail.serializer(), "AlbumList" to AlbumList.serializer(),
        "ArtColors" to ArtColors.serializer(), "Artist" to Artist.serializer(), "ArtistAbout" to ArtistAbout.serializer(),
        "ArtistDetail" to ArtistDetail.serializer(), "ArtistList" to ArtistList.serializer(),
        "BlendPlaylist" to BlendPlaylist.serializer(), "BlendOut" to BlendState.serializer(),
        "CastToken" to CastToken.serializer(), "Charts" to Charts.serializer(), "Cleared" to Cleared.serializer(),
        "Download" to Download.serializer(), "DownloadList" to DownloadList.serializer(), "Follow" to Follow.serializer(),
        "FollowList" to FollowList.serializer(), "ForYou" to ForYou.serializer(), "HomeFeed" to HomeFeed.serializer(),
        "ImportJob" to ImportJob.serializer(), "Item" to Item.serializer(), "ItemList" to ItemList.serializer(),
        "JamOut" to Jam.serializer(), "JamSongOut" to JamSong.serializer(), "LibrarySearch" to LibrarySearch.serializer(),
        "Me" to Me.serializer(), "MixStatus" to MixStatus.serializer(), "NewReleases" to NewReleases.serializer(),
        "Notification" to Notice.serializer(), "Notifications" to Notices.serializer(), "NowMixOut" to NowMix.serializer(),
        "OutsideDiscovery" to OutsideDiscovery.serializer(), "OutsideShelf" to OutsideShelf.serializer(),
        "PairInfo" to PairInfo.serializer(), "PairStart" to PairStart.serializer(), "PairStatus" to PairStatus.serializer(),
        "PlaylistDetail" to PlaylistDetail.serializer(), "PlaylistEntry" to PlaylistEntry.serializer(),
        "PlaylistList" to PlaylistList.serializer(), "PlaylistSummary" to PlaylistSummary.serializer(),
        "Rating" to Rating.serializer(), "RatingList" to RatingList.serializer(), "Recap" to Recap.serializer(),
        "RecapDay" to RecapDay.serializer(), "RecapFirst" to RecapFirst.serializer(), "RecapGenre" to RecapGenre.serializer(),
        "RecapPeriod" to RecapPeriod.serializer(), "RecapPeriods" to RecapPeriods.serializer(),
        "Removed" to Removed.serializer(), "Shelf" to Shelf.serializer(), "StatAlbum" to StatAlbum.serializer(),
        "StatArtist" to StatArtist.serializer(), "StatSong" to StatSong.serializer(), "Stats" to Stats.serializer(),
        "TasteList" to TasteList.serializer(), "Track" to Track.serializer(), "TrackList" to TrackList.serializer(),
        "Link" to WebLink.serializer(), "YtArtist" to YtArtist.serializer(), "Collection" to YtCollection.serializer(),
        "AndroidApp" to PcApp.serializer(), "Approved" to PairApproved.serializer(), "PairPerson" to PairPerson.serializer(),
        "TasteOut" to TasteItem.serializer(),
        "SmartPlaylistIn" to SmartPlaylistIn.serializer(), "SmartRules" to SmartRules.serializer(),
        "SmartRule" to SmartRule.serializer(), "Approval" to Approval.serializer(), "ApprovalList" to ApprovalList.serializer(),
        "Show" to PodShow.serializer(), "ShowList" to PodShowList.serializer(), "Episode" to PodEpisode.serializer(),
        "ShowPage" to PodShowPage.serializer(), "NewEpisode" to PodNewEpisode.serializer(),
        "NewEpisodes" to PodNewEpisodes.serializer(), "ProgressOut" to PodProgressOut.serializer(),
        "PodcastHome" to PodcastHome.serializer(),
        "StationOut" to Station.serializer(), "StationList" to StationList.serializer(), "RadioHome" to RadioHome.serializer(),
        "OnAirOut" to OnAir.serializer(), "SaveResult" to RadioSaveResult.serializer(),
        "VideoInfo" to VideoInfo.serializer(), "VideoFor" to VideoFor.serializer(),
        "MissingBook" to MissingBook.serializer(),
        "SeriesRef" to SeriesRef.serializer(), "Chapter" to BookChapter.serializer(), "BookSummary" to BookSummary.serializer(),
        "SeriesSummary" to SeriesSummary.serializer(), "ContinueSeries" to ContinueSeries.serializer(),
        "CollectionSummary" to CollectionSummary.serializer(), "BookShelf" to BookShelf.serializer(),
        "BookFile" to BookFile.serializer(), "Bookmark" to Bookmark.serializer(), "Person" to BookPerson.serializer(),
        "BookPage" to BookPage.serializer(), "SeriesPage" to SeriesPage.serializer(), "AuthorPage" to AuthorPage.serializer(),
        "CollectionPage" to CollectionPage.serializer(), "BookProgressOut" to BookProgressOut.serializer(),
        "ImportStart" to BookImportStart.serializer(), "ImportDone" to BookImportDone.serializer(),
        "HouseholdBook" to HouseholdBook.serializer(),
    )

    @Test fun everyPhoneTypeMatchesThePc() {
        val problems = mutableListOf<String>()
        for ((name, s) in requests) check(name, s.descriptor, request = true, problems)
        for ((name, s) in responses) check(name, s.descriptor, request = false, problems)
        assertTrue("The phone and the PC disagree:\n  " + problems.joinToString("\n  "), problems.isEmpty())
    }

    private fun check(schemaName: String, d: SerialDescriptor, request: Boolean, out: MutableList<String>) {
        val schema = schemas[schemaName]?.jsonObject
        val who = "${d.serialName.substringAfterLast('.')} (PC: $schemaName)"
        if (schema == null) { out += "$who: the PC's API has no $schemaName"; return }
        val props = schema["properties"]?.jsonObject ?: JsonObject(emptyMap())
        val required = schema["required"]?.jsonArray?.map { it.jsonPrimitive.content }?.toSet() ?: emptySet()
        for (i in 0 until d.elementsCount) {
            val field = d.getElementName(i)
            val el = d.getElementDescriptor(i)
            val prop = props[field]?.jsonObject
            if (prop == null) {
                out += if (request) "$who: sends \"$field\", which the PC doesn't know (ignored)"
                else "$who: expects \"$field\", which the PC doesn't send"
                continue
            }
            val (types, nullable) = types(prop)
            if (!request && nullable && !el.isNullable) out += "$who: \"$field\" can be null from the PC, the phone can't take null"
            val kind = kindName(el.kind)
            if (kind != null && types.isNotEmpty() && types.none { compatible(kind, it, request) })
                out += "$who: \"$field\" is $kind on the phone, ${types.joinToString("/")} on the PC"
        }
        if (request) for (field in required) {
            val i = (0 until d.elementsCount).firstOrNull { d.getElementName(it) == field }
            if (i == null) { out += "$who: never sends \"$field\", which the PC requires"; continue }
            val always = !d.isElementOptional(i) || d.getElementAnnotations(i).any { it is EncodeDefault }
            if (!always) out += "$who: leaves \"$field\" out when it has its default, but the PC requires it"
            if (d.getElementDescriptor(i).isNullable) out += "$who: may leave \"$field\" out (null), but the PC requires it"
        }
    }

    /** The JSON types a schema property allows, and whether null is one of them. */
    private fun types(prop: JsonObject): Pair<List<String>, Boolean> {
        val options = prop["anyOf"]?.jsonArray?.map { it.jsonObject } ?: listOf(prop)
        val names = options.map { o ->
            o["type"]?.jsonPrimitive?.content ?: if (o.containsKey("\$ref") || o.containsKey("allOf")) "object" else "any"
        }
        return names.filter { it != "null" } to names.contains("null")
    }

    private fun kindName(k: SerialKind): String? = when (k) {
        PrimitiveKind.STRING -> "string"
        PrimitiveKind.INT, PrimitiveKind.LONG, PrimitiveKind.SHORT, PrimitiveKind.BYTE -> "integer"
        PrimitiveKind.DOUBLE, PrimitiveKind.FLOAT -> "number"
        PrimitiveKind.BOOLEAN -> "boolean"
        StructureKind.LIST -> "array"
        StructureKind.CLASS, StructureKind.MAP, StructureKind.OBJECT -> "object"
        is PolymorphicKind -> null
        else -> null  // enums, contextual: not checked
    }

    private fun compatible(phone: String, pc: String, request: Boolean): Boolean = when {
        pc == "any" -> true
        phone == pc -> true
        // the phone reading a whole number into a Double is fine; sending 1.5 where the PC wants a whole one isn't
        !request && phone == "number" && pc == "integer" -> true
        request && phone == "integer" && pc == "number" -> true
        else -> false
    }
}
