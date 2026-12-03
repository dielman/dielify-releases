package com.dielify.app.playback

import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.async
import androidx.media3.session.MediaConstants
import android.content.SharedPreferences
import android.app.PendingIntent
import android.content.Intent
import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.AudioAttributes
import com.dielify.app.net.Ratings
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSourceBitmapLoader
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.CacheBitmapLoader
import androidx.media3.session.DefaultMediaNotificationProvider
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaLibraryService.MediaLibrarySession
import androidx.media3.session.MediaSession
import com.dielify.app.R
import com.dielify.app.dielify
import com.dielify.app.net.Album
import com.dielify.app.net.Item
import com.dielify.app.net.RemoteCommand
import com.dielify.app.net.RemotePlayer
import com.dielify.app.net.RemoteSong
import com.dielify.app.net.RemoteState
import com.dielify.app.net.Server
import com.dielify.app.net.Track
import com.dielify.app.saved.SavedSongs
import com.dielify.app.saved.groupAlbums
import com.dielify.app.ui.MainActivity
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.MoreExecutors
import com.google.common.util.concurrent.SettableFuture
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/** Builds player items for library tracks. */
object MediaItems {
    private const val PREFIX = "tr-"

    private fun mediaUri(path: String): Uri = Uri.parse("${Server.MEDIA_SCHEME}://server$path")

    private const val YT_PREFIX = "yt-"
    const val EP_PREFIX = "ep-"              // a podcast episode (1.1): never a song, never in play history
    const val SHOW_ID = "show_id"
    const val VIDEO_ID = "video_id"
    const val GAIN_DB = "gain_db"
    const val COLOR_BG = "color_bg"         // the cover's colours (Now playing, mini player)
    const val COLOR_ACCENT = "color_accent"

    /** Volume levelling (leveller.py on the PC): dB to add, if the song has been measured. */
    fun gainDb(item: MediaItem?): Double? =
        item?.mediaMetadata?.extras?.takeIf { it.containsKey(GAIN_DB) }?.getDouble(GAIN_DB)

    fun videoId(item: MediaItem?): String? =
        item?.mediaMetadata?.extras?.getString(VIDEO_ID) ?: item?.mediaId?.takeIf { it.startsWith(YT_PREFIX) }?.removePrefix(YT_PREFIX)

    fun streamUri(trackId: Long) = mediaUri("/api/library/tracks/$trackId/stream")

    fun episodeUri(id: String) = mediaUri("/api/podcasts/episodes/$id/stream")
    fun isEpisode(item: MediaItem?) = item?.mediaId?.startsWith(EP_PREFIX) == true

    /** One file of an audiobook (1.2): "bk-<book id>:<file index>". Never music (no plays, thumbs, playlists). */
    const val BOOK_PREFIX = "bk-"
    fun isBook(item: MediaItem?) = item?.mediaId?.startsWith(BOOK_PREFIX) == true
    /** Spoken word: podcast episodes and audiobooks. */
    fun isSpoken(item: MediaItem?) = isEpisode(item) || isBook(item)

    /** A live radio station (1 Dec 2026): "radio-<station id>". Never music: no plays, thumbs, playlists or cache. */
    const val RADIO_PREFIX = "radio-"
    fun isRadio(item: MediaItem?) = item?.mediaId?.startsWith(RADIO_PREFIX) == true
    fun stationId(item: MediaItem?): String? = item?.mediaId?.takeIf { it.startsWith(RADIO_PREFIX) }?.removePrefix(RADIO_PREFIX)
    /** Not a song: podcast episodes, audiobooks and radio (no plays, thumbs or playlists). */
    fun notMusic(item: MediaItem?) = isSpoken(item) || isRadio(item)
    fun stationUri(id: String) = mediaUri("/api/radio/stations/$id/stream")
    fun isStationUri(uri: Uri) = uri.scheme == Server.MEDIA_SCHEME && uri.path?.startsWith("/api/radio/") == true
    const val STATION_NAME = "station_name"
    fun fromStation(st: com.dielify.app.net.Station): MediaItem = stationItem(st.id, st.name, st.favicon)
    fun stationItem(id: String, name: String, favicon: String?, onAir: String? = null): MediaItem = MediaItem.Builder()
        .setMediaId(RADIO_PREFIX + id)
        .setUri(stationUri(id))
        .setMediaMetadata(MediaMetadata.Builder()
            .setTitle(name).setArtist(onAir ?: "Live radio").setStation(name)
            .setArtworkUri(favicon?.takeIf { it.startsWith("https://") }?.let(Uri::parse))
            .setExtras(android.os.Bundle().apply { putString(STATION_NAME, name) })
            .setIsPlayable(true).setIsBrowsable(false)
            .setMediaType(MediaMetadata.MEDIA_TYPE_RADIO_STATION).build())
        .build()
    fun bookUri(bookId: String, part: Int) = mediaUri("/api/books/$bookId/files/$part/stream")
    const val BOOK_OFFSET = "book_offset"      // where this file starts in the whole book (seconds)
    const val BOOK_LENGTH = "book_length"      // the whole book's length (seconds)
    const val BOOK_CHAPTERS = "book_chapters"  // chaptersText(): one "<start> TAB <title>" line per chapter
    const val BOOK_TITLE = "book_title"
    fun bookId(item: MediaItem?): String? = bookPart(item)?.first
    fun bookOffset(item: MediaItem?): Double = item?.mediaMetadata?.extras?.getDouble(BOOK_OFFSET, 0.0) ?: 0.0
    fun bookLength(item: MediaItem?): Double = item?.mediaMetadata?.extras?.getDouble(BOOK_LENGTH, 0.0) ?: 0.0
    fun chapters(item: MediaItem?): List<com.dielify.app.net.BookChapter> =
        com.dielify.app.net.chaptersFrom(item?.mediaMetadata?.extras?.getString(BOOK_CHAPTERS))

    /** Every file of a book as player items (a book is one long story; chapters ride along for the screens). */
    fun fromBook(p: com.dielify.app.net.BookPage): List<MediaItem> {
        val b = p.book
        val chapters = com.dielify.app.net.chaptersText(p.chapters)
        return p.files.map { f ->
            MediaItem.Builder().setMediaId("$BOOK_PREFIX${b.id}:${f.idx}").setUri(bookUri(b.id, f.idx))
                .setMediaMetadata(MediaMetadata.Builder()
                    .setTitle(b.title).setArtist(b.authors.joinToString(", ").ifEmpty { null })
                    .setAlbumTitle(if (b.narrators.isEmpty()) null else "Read by " + b.narrators.joinToString(", "))
                    .setDurationMs((f.durationS * 1000).toLong())
                    .setArtworkUri(if (b.coverUrl != null) ArtProvider.bookArt(b.id) else null)
                    .setExtras(android.os.Bundle().apply {
                        putDouble(BOOK_OFFSET, f.startS); putDouble(BOOK_LENGTH, b.durationS)
                        putString(BOOK_CHAPTERS, chapters); putString(BOOK_TITLE, b.title)
                    })
                    .setIsPlayable(true).setIsBrowsable(false)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_AUDIO_BOOK_CHAPTER).build())
                .build()
        }
    }
    private fun bookPart(item: MediaItem?): Pair<String, Int>? = item?.mediaId?.takeIf { it.startsWith(BOOK_PREFIX) }
        ?.removePrefix(BOOK_PREFIX)?.split(":")?.takeIf { it.size == 2 }?.let { it[0] to (it[1].toIntOrNull() ?: 0) }
    fun episodeId(item: MediaItem?): String? = item?.mediaId?.takeIf { it.startsWith(EP_PREFIX) }?.removePrefix(EP_PREFIX)

    /** A podcast episode: plays from the phone copy if kept, else through the PC. */
    fun fromEpisode(e: com.dielify.app.net.PodEpisode, show: com.dielify.app.net.PodShow): MediaItem = episodeItem(
        e.id, e.title, show.title, show.author, e.durationS, e.thumbnail ?: show.thumbnail, show.id)

    fun episodeItem(id: String, title: String, show: String?, author: String?, durationS: Int?, thumbnail: String?,
                    showId: String?): MediaItem = MediaItem.Builder()
        .setMediaId(EP_PREFIX + id)
        .setUri(episodeUri(id))
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(title).setArtist(show).setAlbumTitle(author)
                .setDurationMs(durationS?.let { it * 1000L })
                .setArtworkUri(thumbnail?.let(Uri::parse))
                .setExtras(android.os.Bundle().apply { showId?.let { putString(SHOW_ID, it) } })
                .setIsPlayable(true).setIsBrowsable(false)
                .setMediaType(MediaMetadata.MEDIA_TYPE_PODCAST_EPISODE)
                .build()
        ).build()

    /** Any YouTube song: the PC relays it (and downloads it next in line). */
    fun ytStreamUri(videoId: String) = mediaUri("/api/yt/stream/$videoId")

    /** A song from YouTube Music lists (Discover, search, playlists, similar). */
    fun fromItem(i: Item): MediaItem {
        val id = i.libraryTrackId
        return MediaItem.Builder()
            .setMediaId(if (id != null) PREFIX + id else YT_PREFIX + i.id)
            .setUri(if (id != null) streamUri(id) else ytStreamUri(i.id))
            .setMediaMetadata(
                MediaMetadata.Builder()
                    .setTitle(i.title)
                    .setArtist(i.artistText.ifEmpty { null })
                    .setAlbumTitle(i.album)
                    .setDurationMs(i.durationS?.let { it * 1000L })
                    .setArtworkUri(if (id != null) ArtProvider.trackArt(id) else i.thumbnail?.let(Uri::parse))
                    .setExtras(android.os.Bundle().apply { putString(VIDEO_ID, i.id) })
                    .setIsPlayable(true)
                    .setIsBrowsable(false)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
                    .build()
            )
            .build()
    }

    fun fromTrack(t: Track): MediaItem = MediaItem.Builder()
        .setMediaId(PREFIX + t.id)
        .setUri(streamUri(t.id))
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(t.title)
                .setArtist(t.artist)
                .setAlbumTitle(t.album)
                .setAlbumArtist(t.albumArtist.ifEmpty { null })
                .setExtras(android.os.Bundle().apply {
                    t.videoId?.let { putString(VIDEO_ID, it) }
                    t.gainDb?.let { putDouble(GAIN_DB, it) }
                    t.colors?.let { putString(COLOR_BG, it.bg); putString(COLOR_ACCENT, it.accent) }
                })
                .setTrackNumber(t.trackNo)
                .setReleaseYear(t.year)
                .setDurationMs(t.durationS?.let { it * 1000L })
                .setArtworkUri(t.coverUrl?.let { ArtProvider.trackArt(t.id) })
                .setIsPlayable(true)
                .setIsBrowsable(false)
                .setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
                .build()
        )
        .build()

    private val pathPattern = Regex("""^/api/library/tracks/(\d+)/(stream|cover)$""")

    /** The phone's own copy of a song or its cover, if it has been saved. */
    private val episodePath = Regex("^/api/podcasts/episodes/([A-Za-z0-9_-]+)/stream$")
    private val bookPath = Regex("^/api/books/([A-Za-z0-9_-]+)/files/(\\d+)/stream$")

    fun localFile(uri: Uri, saved: SavedSongs): java.io.File? {
        if (uri.scheme != Server.MEDIA_SCHEME) return null
        episodePath.find(uri.path ?: return null)?.let { return com.dielify.app.saved.EpisodeStore.file(it.groupValues[1]) }
        bookPath.find(uri.path ?: return null)?.let { return com.dielify.app.saved.BookStore.file(it.groupValues[1], it.groupValues[2].toInt()) }
        val m = pathPattern.find(uri.path ?: return null) ?: return null
        val id = m.groupValues[1].toLong()
        return if (m.groupValues[2] == "stream") saved.audioFile(id) else saved.coverFile(id)
    }

    fun trackId(item: MediaItem?): Long? = item?.mediaId?.takeIf { it.startsWith(PREFIX) }?.removePrefix(PREFIX)?.toLongOrNull()

    /** A song sent by another device (remote control). */
    fun fromSong(s: RemoteSong): MediaItem? {
        if (s.radio != null) return stationItem(s.radio, s.title, s.thumbnail)
        if (s.bookId != null) {
            val part = s.part ?: 0
            return MediaItem.Builder().setMediaId("$BOOK_PREFIX${s.bookId}:$part").setUri(bookUri(s.bookId, part))
                .setMediaMetadata(MediaMetadata.Builder().setTitle(s.title).setArtist(s.artist).setAlbumTitle(s.album)
                    .setDurationMs(s.durationS?.let { it * 1000L }).setIsPlayable(true).setIsBrowsable(false)
                    .setArtworkUri(ArtProvider.bookArt(s.bookId))
                    .setMediaType(MediaMetadata.MEDIA_TYPE_AUDIO_BOOK_CHAPTER).build())
                .build()
        }
        if (s.episode && s.videoId != null) return episodeItem(s.videoId, s.title, s.artist, s.album, s.durationS, s.thumbnail, null)
        val id = s.trackId
        val video = s.videoId
        if (id == null && video == null) return null
        return MediaItem.Builder()
            .setMediaId(if (id != null) PREFIX + id else YT_PREFIX + video)
            .setUri(if (id != null) streamUri(id) else ytStreamUri(video!!))
            .setMediaMetadata(
                MediaMetadata.Builder()
                    .setTitle(s.title)
                    .setArtist(s.artist)
                    .setAlbumTitle(s.album)
                    .setDurationMs(s.durationS?.let { it * 1000L })
                    .setArtworkUri(if (id != null) ArtProvider.trackArt(id) else s.thumbnail?.let(Uri::parse))
                    .setExtras(android.os.Bundle().apply {
                        video?.let { putString(VIDEO_ID, it) }
                        s.gainDb?.let { putDouble(GAIN_DB, it) }
                    })
                    .setIsPlayable(true)
                    .setIsBrowsable(false)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
                    .build()
            )
            .build()
    }

    fun toSong(i: MediaItem): RemoteSong {
        val m = i.mediaMetadata
        stationId(i)?.let { id ->
            return RemoteSong(radio = id, title = m.extras?.getString(STATION_NAME) ?: m.title?.toString() ?: "",
                thumbnail = m.artworkUri?.takeIf { it.scheme == "https" }?.toString())
        }
        return RemoteSong(
            trackId = trackId(i), videoId = episodeId(i) ?: videoId(i), title = m.title?.toString() ?: "",
            artist = m.artist?.toString(), album = m.albumTitle?.toString(),
            durationS = m.durationMs?.let { (it / 1000).toInt() },
            thumbnail = m.artworkUri?.takeIf { it.scheme == "https" }?.toString(),
            gainDb = gainDb(i),
            episode = isEpisode(i),
            bookId = bookPart(i)?.first, part = bookPart(i)?.second,
        )
    }

    /** Items sent from the app's screens (or the car) arrive without their URI; put it back. */
    fun restore(item: MediaItem, known: MediaItem? = null): MediaItem {
        val base = if (item.mediaMetadata.title == null && known != null) known else item
        if (base.localConfiguration != null) return base
        bookPart(base)?.let { (id, part) -> return base.buildUpon().setUri(bookUri(id, part)).build() }
        stationId(base)?.let { return base.buildUpon().setUri(stationUri(it)).build() }
        if (base.mediaId.startsWith(EP_PREFIX)) {
            return base.buildUpon().setUri(episodeUri(base.mediaId.removePrefix(EP_PREFIX))).build()
        }
        if (base.mediaId.startsWith(YT_PREFIX)) {
            return base.buildUpon().setUri(ytStreamUri(base.mediaId.removePrefix(YT_PREFIX))).build()
        }
        val id = trackId(base) ?: return base
        return base.buildUpon().setUri(streamUri(id)).build()
    }
}

/**
 * Plays music in the background, with the notification, lock-screen and Android Auto
 * controls. Saved songs play from the phone; the rest streams from the PC.
 *
 * For Android Auto it is also a browsable library:
 *   Recently added / Albums (from the PC) / On this phone (works with no connection).
 */
@OptIn(UnstableApi::class)
class PlaybackService : MediaLibraryService() {
    private var session: MediaLibrarySession? = null
    private var watcher: Watcher? = null
    private var prefetcher: Prefetcher? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    /** Items handed to the car, so a tap (which sends only the id) can be played in full. */
    private val known = ConcurrentHashMap<String, MediaItem>()
    /** The album each song was shown in, so tapping a song in the car plays on through the album. */
    private val siblings = ConcurrentHashMap<String, List<MediaItem>>()

    override fun onCreate() {
        super.onCreate()
        val server = dielify.server
        val saved = dielify.saved
        // Saved songs -> file:// (read by DefaultDataSource itself, like content:// cover art).
        // Everything else goes through the song cache, still as dielify://server/... so a
        // cached song plays with no connection; the PC's real address is looked up only
        // when bytes are missing.
        val network = ResolvingDataSource.Factory(OkHttpDataSource.Factory(server.http)) { spec ->
            spec.withUri(server.resolveMedia(spec.uri))
        }
        val songs = dielify.songCache
        val dataSource = ResolvingDataSource.Factory(DefaultDataSource.Factory(this, songs.forPlayer(network))) { spec ->
            val local = MediaItems.localFile(spec.uri, saved)
            when {
                local != null -> spec.withUri(Uri.fromFile(local))
                // a live station never ends: never kept in the song cache (it would fill it, then replay old radio)
                MediaItems.isStationUri(spec.uri) ->
                    spec.buildUpon().setFlags(spec.flags or androidx.media3.datasource.DataSpec.FLAG_DONT_CACHE_IF_LENGTH_UNKNOWN).build()
                else -> spec
            }
        }
        val player = ExoPlayer.Builder(this)
            .setMediaSourceFactory(DefaultMediaSourceFactory(dataSource))
            // Read the whole song as soon as it starts (not just the next 50 s), so it is
            // already on the phone if reception drops halfway through.
            .setLoadControl(
                DefaultLoadControl.Builder()
                    .setBufferDurationsMs(BUFFER_MS, BUFFER_MS, 2_500, 5_000)
                    .setTargetBufferBytes(48 * 1024 * 1024)
                    .setPrioritizeTimeOverSizeThresholds(true)
                    .build()
            )
            .setAudioAttributes(
                AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build(),
                /* handleAudioFocus = */ true,
            )
            .setHandleAudioBecomingNoisy(true)  // pause when headphones are unplugged
            .setWakeMode(C.WAKE_MODE_NETWORK)
            .build()
        watcher = Watcher(player, server)
        player.addListener(watcher!!)
        // the equaliser (Settings), on this player's audio
        soundEq.attach(player.audioSessionId)
        dielify.levelPrefs.registerOnSharedPreferenceChangeListener(eqPrefs)
        player.addListener(object : Player.Listener {
            override fun onAudioSessionIdChanged(audioSessionId: Int) = soundEq.attach(audioSessionId)
        })
        // pick up where you left off: the last list, paused at the same place (nothing loads until Play)
        if (player.mediaItemCount == 0) lastSession.load()?.let { (items, index, pos) ->
            player.setMediaItems(items, index, pos)
        }
        player.addListener(object : Player.Listener {
            override fun onEvents(p: Player, events: Player.Events) {
                if (events.containsAny(Player.EVENT_MEDIA_ITEM_TRANSITION, Player.EVENT_TIMELINE_CHANGED))
                    lastSession.save(player, force = true)
                else if (events.contains(Player.EVENT_IS_PLAYING_CHANGED) || events.contains(Player.EVENT_POSITION_DISCONTINUITY))
                    lastSession.save(player, force = !player.isPlaying)
            }
        })
        prefetcher = Prefetcher(player, songs, songs.forPrefetch(network), saved, scope)
        player.addListener(prefetcher!!)
        startRemote(player)
        local = player
        startSleepTimer(player)
        startEpisodes(player)
        startRadio(player)
        player.addListener(object : Player.Listener {
            override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
                dielify.endless.onTransition(player, mediaItem, scope)
                applyVolume()
                val m = mediaItem ?: return
                if (reason == Player.MEDIA_ITEM_TRANSITION_REASON_REPEAT) return
                if (dielify.ratings.banned(MediaItems.videoId(m), MediaItems.trackId(m), m.mediaMetadata.artist?.toString())) {
                    if (player.hasNextMediaItem()) player.seekToNextMediaItem() else player.pause()
                }
            }
        })

        bitmaps = CacheBitmapLoader(
            DataSourceBitmapLoader.Builder(this)
                .setDataSourceFactory(dataSource)
                .setExecutorService(MoreExecutors.listeningDecorator(Executors.newSingleThreadExecutor()))
                .build()
        )
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        // Cast to speakers: the session's player moves the queue to a Chromecast / Nest and back
        // (Media3 Cast); songs reach the speaker through short-lived cast links (CastLinks).
        val shown: Player = runCatching {
            androidx.media3.cast.CastPlayer.Builder(this).setLocalPlayer(player)
                .setRemotePlayer(androidx.media3.cast.RemoteCastPlayer.Builder(this)
                    .setMediaItemConverter(CastLinks(server, scope)).build())
                .build()
        }.getOrElse { android.util.Log.w("Dielify", "No casting: $it"); player }
        session = MediaLibrarySession.Builder(this, shown, Callback())
            .setBitmapLoader(bitmaps!!)
            .setSessionActivity(open)
            .setMediaButtonPreferences(modeButtons(shown))
            .build()
        setMediaNotificationProvider(
            DefaultMediaNotificationProvider.Builder(this).build().apply { setSmallIcon(R.drawable.ic_notification) }
        )
        followActiveDevice(shown)
        // the home-screen widget follows whatever the session shows
        current = this
        dielify.jamHost.attach(shown, scope)  // this phone hosting a Jam
        shown.addListener(widgetListener)
        refreshWidget()
    }

    // --- the home-screen widget (PlayerWidget) ---------------------------------------------

    private var bitmaps: CacheBitmapLoader? = null
    private var coverKey: Any? = null
    private var cover: android.graphics.Bitmap? = null
    private val widgetListener = object : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) {
            if (events.containsAny(Player.EVENT_MEDIA_METADATA_CHANGED, Player.EVENT_IS_PLAYING_CHANGED,
                    Player.EVENT_MEDIA_ITEM_TRANSITION, Player.EVENT_PLAYBACK_STATE_CHANGED, Player.EVENT_DEVICE_INFO_CHANGED,
                    Player.EVENT_SHUFFLE_MODE_ENABLED_CHANGED, Player.EVENT_REPEAT_MODE_CHANGED)) refreshWidget()
        }
    }

    /** The player the app, notification and widget control right now (this phone, a speaker or another device). */
    fun shownPlayer(): Player? = session?.player

    // --- shuffle + repeat buttons ------------------------------------------------------------
    // Android Auto draws play/pause/next/previous by itself; anything else (shuffle, repeat) only
    // shows when the app offers it as a button of its own (Josh, 21 Nov: missing in the car).
    // They also show on the phone's media notification.

    private var shownModes: Triple<Boolean, Int, Int>? = null
    private val lastSession by lazy { LastSession(this) }

    private fun modeButtons(p: Player): List<androidx.media3.session.CommandButton> {
        val shuffle = p.shuffleModeEnabled
        val repeat = p.repeatMode
        val rated = currentRating(p)
        shownModes = Triple(shuffle, repeat, rated)
        val b = androidx.media3.session.CommandButton.Builder(
            if (shuffle) androidx.media3.session.CommandButton.ICON_SHUFFLE_ON else androidx.media3.session.CommandButton.ICON_SHUFFLE_OFF)
            .setDisplayName(if (shuffle) "Shuffle on" else "Shuffle off")
            .setSessionCommand(SHUFFLE_COMMAND)
            .setSlots(androidx.media3.session.CommandButton.SLOT_OVERFLOW)
            .build()
        val r = androidx.media3.session.CommandButton.Builder(when (repeat) {
            Player.REPEAT_MODE_ALL -> androidx.media3.session.CommandButton.ICON_REPEAT_ALL
            Player.REPEAT_MODE_ONE -> androidx.media3.session.CommandButton.ICON_REPEAT_ONE
            else -> androidx.media3.session.CommandButton.ICON_REPEAT_OFF
        })
            .setDisplayName(when (repeat) { Player.REPEAT_MODE_ALL -> "Repeat all"; Player.REPEAT_MODE_ONE -> "Repeat one"; else -> "Repeat off" })
            .setSessionCommand(REPEAT_COMMAND)
            .setSlots(androidx.media3.session.CommandButton.SLOT_OVERFLOW)
            .build()
        // thumbs (Josh, 29 Nov: parity; the car had none). Thumbs down also skips the song.
        val up = androidx.media3.session.CommandButton.Builder(
            if (rated == Ratings.UP) androidx.media3.session.CommandButton.ICON_THUMB_UP_FILLED
            else androidx.media3.session.CommandButton.ICON_THUMB_UP_UNFILLED)
            .setDisplayName(if (rated == Ratings.UP) "Liked" else "Thumbs up")
            .setSessionCommand(THUMB_UP_COMMAND)
            .setSlots(androidx.media3.session.CommandButton.SLOT_OVERFLOW)
            .build()
        val down = androidx.media3.session.CommandButton.Builder(androidx.media3.session.CommandButton.ICON_THUMB_DOWN_UNFILLED)
            .setDisplayName("Thumbs down")
            .setSessionCommand(THUMB_DOWN_COMMAND)
            .setSlots(androidx.media3.session.CommandButton.SLOT_OVERFLOW)
            .build()
        return if (MediaItems.notMusic(p.currentMediaItem)) listOf(b, r) else listOf(b, r, up, down)
    }

    private fun currentRating(p: Player): Int {
        val m = p.currentMediaItem ?: return 0
        if (MediaItems.notMusic(m)) return NOT_RATED_EPISODE  // its own value: the buttons change for episodes
        return dielify.ratings.songValue(MediaItems.videoId(m), MediaItems.trackId(m))
    }

    private fun rateCurrent(value: Int) {
        val p = session?.player ?: return
        val m = p.currentMediaItem ?: return
        if (MediaItems.notMusic(m)) return  // podcasts, books and radio aren't music
        val now = currentRating(p)
        val v = if (value == Ratings.UP && now == Ratings.UP) 0 else value  // thumbs up again = take it back
        scope.launch {
            runCatching {
                dielify.ratings.rate("song", m.mediaMetadata.title?.toString() ?: "", v, MediaItems.videoId(m), MediaItems.trackId(m))
            }
            shownModes = null
            refreshModeButtons()
        }
        if (value == Ratings.DOWN && p.hasNextMediaItem()) p.seekToNextMediaItem()
    }

    private fun refreshModeButtons() {
        val s = session ?: return
        val p = s.player
        if (shownModes == Triple(p.shuffleModeEnabled, p.repeatMode, currentRating(p))) return
        s.setMediaButtonPreferences(modeButtons(p))
    }

    private fun refreshWidget() {
        refreshModeButtons()
        val p = session?.player ?: return
        val meta = p.mediaMetadata
        val title = meta.title?.toString()
        val artist = meta.artist?.toString()
        val subtitle = when {
            p is RemoteDevicePlayer -> "Playing on ${dielify.remote.elsewhere()?.name ?: "another device"}"
            p.deviceInfo.playbackType == androidx.media3.common.DeviceInfo.PLAYBACK_TYPE_REMOTE ->
                listOfNotNull("On a speaker", artist).joinToString(" · ")
            else -> artist
        }
        val key = meta.artworkUri ?: meta.artworkData?.contentHashCode()
        if (key != coverKey) {
            coverKey = key
            cover = null
            val loader = bitmaps
            if (key != null && loader != null) {
                val future = loader.loadBitmapFromMetadata(meta)
                future?.addListener({
                    val b = runCatching { future.get() }.getOrNull()
                    if (b != null && coverKey == key) {
                        val scale = 256f / maxOf(b.width, b.height)
                        cover = if (scale < 1f) android.graphics.Bitmap.createScaledBitmap(b, (b.width * scale).toInt(),
                            (b.height * scale).toInt(), true) else b
                        refreshWidget()
                    }
                }, androidx.core.content.ContextCompat.getMainExecutor(this))
            }
        }
        PlayerWidget.show(this, PlayerWidget.State(title, subtitle.takeIf { title != null }, p.isPlaying, cover, active = true))
    }

    /**
     * Spotify Connect: while another device is the active one, the session (and so the app,
     * notification, lock screen and headphone buttons) controls that device instead.
     */
    private fun followActiveDevice(local: Player) {
        val remote = dielify.remote
        val other = RemoteDevicePlayer(remote)
        other.addListener(widgetListener)
        fun pick() {
            refreshWidget()
            val s = session ?: return
            val d = remote.elsewhere()
            if (d != null) {
                other.update(d)
                if (s.player !== other) {
                    if (local.isPlaying) local.pause()
                    s.player = other
                }
            } else {
                if (s.player !== local) s.player = local
                other.update(null)
            }
        }
        scope.launch { remote.devices.collect { pick() } }
        scope.launch { remote.active.collect { pick() } }
        scope.launch {  // an idle device stops counting as active after a while
            while (true) { kotlinx.coroutines.delay(30_000); pick() }
        }
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaLibrarySession? = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        // Swiping the app away keeps music playing; if nothing is playing, stop.
        val player = session?.player
        if (player == null || !player.playWhenReady || player.mediaItemCount == 0) stopSelf()
    }

    private val soundEq by lazy { SoundEq(dielify.levelPrefs) }
    private val eqPrefs = SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        if (key != null && key.startsWith("eq_")) soundEq.apply()
    }

    // --- podcasts (1.1): podcast speed + skip silence for episodes only, your place saved on the PC ------------
    private var episodeTicker: kotlinx.coroutines.Job? = null

    private fun applyEpisodeSettings(player: ExoPlayer) {
        val ep = MediaItems.isSpoken(player.currentMediaItem)   // podcasts and audiobooks share speed + silences
        val prefs = dielify.levelPrefs
        player.setPlaybackSpeed(if (ep) prefs.getFloat(POD_SPEED, 1f) else 1f)
        player.skipSilenceEnabled = ep && prefs.getBoolean(POD_SKIP_SILENCE, false)
    }

    private fun saveEpisode(player: Player, item: MediaItem? = player.currentMediaItem, ended: Boolean = false, atMs: Long? = null) {
        val id = MediaItems.episodeId(item) ?: return
        val dur = player.duration.takeIf { it > 0 && item == player.currentMediaItem }?.let { it / 1000.0 }
            ?: item?.mediaMetadata?.durationMs?.let { it / 1000.0 }
        // an episode just left: its own place, not the position of what plays now
        val pos = when {
            ended -> dur ?: 0.0
            atMs != null -> atMs / 1000.0
            item == player.currentMediaItem -> player.currentPosition / 1000.0
            else -> return
        }
        if (ended) com.dielify.app.saved.EpisodeStore.played(id)
        scope.launch { runCatching { dielify.server.episodeProgress(id, pos, dur, if (ended) true else null) } }
    }

    // --- audiobooks (1.2 step 3): your place in the whole book + real listening time for the stats ------------
    private var bookHeardMs = 0L          // listened since the last save (wall time while playing)
    private var bookPlayingSince = 0L

    private fun bookListened(player: Player): Double {
        val now = android.os.SystemClock.elapsedRealtime()
        if (bookPlayingSince > 0) bookHeardMs += now - bookPlayingSince
        bookPlayingSince = if (player.isPlaying && MediaItems.isBook(player.currentMediaItem)) now else 0L
        return (bookHeardMs / 1000.0).also { bookHeardMs = 0 }
    }

    /** Saves your place in [item]'s book. [atMs] = where in that file you were (a file you just left: the player has
     *  moved on, so its position is gone); otherwise the player's position, or the file's end when [ended]. */
    private fun saveBook(player: Player, item: MediaItem? = player.currentMediaItem, ended: Boolean = false, atMs: Long? = null) {
        val id = MediaItems.bookId(item) ?: return
        val offset = MediaItems.bookOffset(item)
        val here = item == player.currentMediaItem
        val fileLen = (if (here) player.duration.takeIf { it > 0 } else null) ?: item?.mediaMetadata?.durationMs ?: 0L
        // never the file's end unless it was heard to the end: leaving a book part way (another book, a chapter in
        // another file, a new list) used to save "the end", i.e. finished (Josh, 3 Dec)
        val ms = when { ended -> fileLen; atMs != null -> atMs; here -> player.currentPosition; else -> return }
        val pos = offset + ms / 1000.0
        val length = item?.mediaMetadata?.extras?.getDouble(MediaItems.BOOK_LENGTH, 0.0) ?: 0.0
        // the last file heard to the end = the book is finished (the PC also works it out from the place)
        val finished = if (ended && length > 0 && pos >= length - 30) true else null
        val heard = minOf(bookListened(player), 600.0)
        val device = android.provider.Settings.Global.getString(contentResolver, "device_name") ?: android.os.Build.MODEL
        scope.launch {
            runCatching {
                dielify.server.bookProgress(id, com.dielify.app.net.BookProgressIn(maxOf(0.0, pos), finished, heard, device.take(60)))
            }
        }
    }

    /** Live radio: what's on air goes under the station's name (here, lock screen, car) every 15 s while it plays. */
    private fun startRadio(player: ExoPlayer) {
        // a live station never ends: the stream dropped, so join it again (3 tries, counted again after a minute)
        var drops = 0
        var since = 0L
        player.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(state: Int) {
                if (state != Player.STATE_ENDED || !MediaItems.isRadio(player.currentMediaItem)) return
                val now = android.os.SystemClock.elapsedRealtime()
                if (now - since > 60_000) drops = 0
                since = now
                if (++drops > 3) return
                scope.launch {
                    kotlinx.coroutines.delay(2_000)
                    if (!MediaItems.isRadio(player.currentMediaItem)) return@launch
                    player.seekToDefaultPosition(); player.prepare(); player.play()
                }
            }
        })
        scope.launch {
            while (true) {
                kotlinx.coroutines.delay(15_000)
                val item = player.currentMediaItem
                val id = MediaItems.stationId(item) ?: continue
                if (!player.isPlaying) continue
                val line = runCatching { dielify.server.onAir(id).line }.getOrNull() ?: "Live radio"
                val now = player.currentMediaItem
                if (now?.mediaId != item?.mediaId || now?.mediaMetadata?.artist?.toString() == line) continue
                player.replaceMediaItem(player.currentMediaItemIndex,
                    now!!.buildUpon().setMediaMetadata(now.mediaMetadata.buildUpon().setArtist(line).build()).build())
            }
        }
    }

    private fun startEpisodes(player: ExoPlayer) {
        dielify.levelPrefs.registerOnSharedPreferenceChangeListener { _, key ->
            if (key == POD_SPEED || key == POD_SKIP_SILENCE) applyEpisodeSettings(player)
        }
        player.addListener(object : Player.Listener {
            override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
                applyEpisodeSettings(player)
            }
            override fun onPositionDiscontinuity(old: Player.PositionInfo, new: Player.PositionInfo, reason: Int) {
                // finished an episode and moved on by itself: heard to the end
                if (reason == Player.DISCONTINUITY_REASON_AUTO_TRANSITION && old.mediaItem != new.mediaItem) {
                    saveEpisode(player, old.mediaItem, ended = true)
                    saveBook(player, old.mediaItem, ended = true)
                } else if (old.mediaItem != new.mediaItem) { saveEpisode(player, old.mediaItem, atMs = old.positionMs); saveBook(player, old.mediaItem, atMs = old.positionMs) }
            }
            override fun onIsPlayingChanged(isPlaying: Boolean) {
                if (isPlaying && MediaItems.isBook(player.currentMediaItem)) bookListened(player)  // starts the clock
                if (!isPlaying && player.playbackState != Player.STATE_ENDED) { saveEpisode(player); saveBook(player) }
            }
            override fun onPlaybackStateChanged(state: Int) {
                if (state == Player.STATE_ENDED) { saveEpisode(player, ended = true); saveBook(player, ended = true) }
            }
        })
        episodeTicker = scope.launch {
            while (true) {
                kotlinx.coroutines.delay(10_000)
                if (player.isPlaying && MediaItems.isEpisode(player.currentMediaItem)) saveEpisode(player)
                if (player.isPlaying && MediaItems.isBook(player.currentMediaItem)) saveBook(player)
            }
        }
    }

    override fun onDestroy() {
        local?.let { lastSession.save(it, force = true) }
        current = null
        PlayerWidget.show(this, PlayerWidget.State())
        dielify.levelPrefs.unregisterOnSharedPreferenceChangeListener(eqPrefs)
        soundEq.release()
        watcher?.finish()
        prefetcher?.stop()
        dielify.remote.stop()
        ReachableService.start(this)       // "Stay reachable": it takes the connection back while nothing plays
        scope.cancel()
        session?.run {
            player.release()
            release()
        }
        session = null
        super.onDestroy()
    }

    // --- volume: other devices' volume x levelling (only turns loud songs down) x sleep fade ---

    private var local: ExoPlayer? = null
    private var userVolume = 1f
    private var fade = 1f

    private fun applyVolume() {
        val p = local ?: return
        val g = MediaItems.gainDb(p.currentMediaItem)?.takeIf { dielify.levelPrefs.getBoolean("level", true) } ?: 0.0
        val level = Math.pow(10.0, minOf(0.0, g) / 20).toFloat()
        p.volume = (userVolume * level * fade).coerceIn(0f, 1f)
    }

    // --- sleep timer -------------------------------------------------------------------------------

    private fun startSleepTimer(player: ExoPlayer) {
        val timer = dielify.sleep
        player.addListener(object : Player.Listener {
            override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
                if (reason == Player.PLAY_WHEN_READY_CHANGE_REASON_END_OF_MEDIA_ITEM && timer.state.value.songEnd) {
                    player.pauseAtEndOfMediaItems = false
                    timer.off()
                }
            }
        })
        scope.launch {
            timer.state.collect { s ->  // end of song on this phone: Media3 stops exactly there
                player.pauseAtEndOfMediaItems = s.songEnd
                if (!s.on && fade != 1f) { fade = 1f; applyVolume() }
            }
        }
        scope.launch {
            while (true) {
                kotlinx.coroutines.delay(1000)
                val s = timer.state.value
                val p = session?.player ?: continue
                val here = p === player
                if (s.songEnd && !here &&
                    (p.currentMediaItemIndex != s.songIndex || p.currentMediaItem?.mediaId != s.songId)) {
                    p.pause(); timer.off()  // another device moved on to the next song
                } else if (s.endsAt > 0) {
                    val left = s.endsAt - System.currentTimeMillis()
                    if (left <= 0) { p.pause(); timer.off(); fade = 1f; applyVolume() }
                    else if (here) {
                        val f = if (left < SleepTimer.FADE_MS) maxOf(0.05f, left.toFloat() / SleepTimer.FADE_MS) else 1f
                        if (f != fade) { fade = f; applyVolume() }
                    }
                }
            }
        }
    }

    // --- remote control: other devices see and control this phone ------------------------------

    private fun startRemote(player: ExoPlayer) {
        val remote = dielify.remote
        remote.start(object : RemotePlayer {
            // The list as the other devices see it: in play order (shuffle included), so their
            // Up next is right; `order` maps their positions back to the player's.
            var order: List<Int> = emptyList()

            override fun state(): RemoteState {
                val count = player.mediaItemCount
                val tl = player.currentTimeline
                val o = mutableListOf<Int>()
                if (!tl.isEmpty) {
                    var i = tl.getFirstWindowIndex(player.shuffleModeEnabled)
                    while (i != C.INDEX_UNSET && o.size < minOf(count, 1000)) {
                        o += i; i = tl.getNextWindowIndex(i, Player.REPEAT_MODE_OFF, player.shuffleModeEnabled)
                    }
                }
                order = o
                val at = o.indexOf(player.currentMediaItemIndex)
                return RemoteState(
                    playing = player.isPlaying || (player.playWhenReady && player.playbackState == Player.STATE_BUFFERING),
                    positionMs = player.currentPosition,
                    durationMs = player.duration.takeIf { it > 0 },
                    volume = userVolume,
                    index = if (count > 0) at else -1,
                    queue = o.map { MediaItems.toSong(player.getMediaItemAt(it)) },
                    shuffle = player.shuffleModeEnabled,
                    repeat = when (player.repeatMode) {
                        Player.REPEAT_MODE_ALL -> "all"
                        Player.REPEAT_MODE_ONE -> "one"
                        else -> "off"
                    },
                )
            }

            override fun run(command: RemoteCommand, from: String) {
                when (command.action) {
                    "play" -> { if (player.playbackState == Player.STATE_IDLE) player.prepare(); player.play() }
                    "pause" -> player.pause()
                    "next" -> player.seekToNextMediaItem()
                    "previous" -> player.seekToPrevious()
                    "seek" -> command.positionMs?.let { player.seekTo(it) }
                    "volume" -> command.value?.let { userVolume = it.coerceIn(0f, 1f); applyVolume() }
                    "shuffle" -> command.on?.let { player.shuffleModeEnabled = it }
                    "repeat" -> player.repeatMode = when (command.mode) {
                        "all" -> Player.REPEAT_MODE_ALL
                        "one" -> Player.REPEAT_MODE_ONE
                        else -> Player.REPEAT_MODE_OFF
                    }
                    "jump" -> {
                        val i = command.index?.let { order.getOrNull(it) } ?: return
                        player.seekTo(i, command.positionMs ?: 0)
                        if (player.playbackState == Player.STATE_IDLE) player.prepare()
                        player.play()
                    }
                    "queue" -> {  // a new list around the song playing now, which plays on
                        val songs = command.queue.orEmpty().mapNotNull(MediaItems::fromSong)
                        val k = command.index ?: return
                        if (k !in songs.indices || player.mediaItemCount == 0) return
                        player.shuffleModeEnabled = false
                        val cur = player.currentMediaItemIndex
                        if (cur + 1 < player.mediaItemCount) player.removeMediaItems(cur + 1, player.mediaItemCount)
                        if (cur > 0) player.removeMediaItems(0, cur)
                        player.addMediaItems(0, songs.subList(0, k))
                        player.addMediaItems(songs.subList(k + 1, songs.size))
                        dielify.endless.allow(songs)
                    }
                    "load" -> {
                        val items = command.queue.orEmpty().mapNotNull(MediaItems::fromSong)
                        if (items.isEmpty()) return
                        player.setMediaItems(items, (command.index ?: 0).coerceIn(0, items.size - 1), command.positionMs ?: 0)
                        player.prepare()
                        player.playWhenReady = command.playing != false
                    }
                }
            }
        })
        player.addListener(object : Player.Listener {
            override fun onEvents(p: Player, events: Player.Events) {
                if (events.containsAny(
                        Player.EVENT_IS_PLAYING_CHANGED, Player.EVENT_MEDIA_ITEM_TRANSITION, Player.EVENT_TIMELINE_CHANGED,
                        Player.EVENT_POSITION_DISCONTINUITY, Player.EVENT_VOLUME_CHANGED, Player.EVENT_PLAYBACK_STATE_CHANGED,
                    )
                ) remote.stateChanged()
            }
        })
        scope.launch {  // keeps positions right on the other devices, and the connection busy
            while (true) {
                kotlinx.coroutines.delay(15_000)
                remote.stateChanged()
            }
        }
    }

    // --- the browse tree (Android Auto) ---------------------------------------------------------
    // Android Auto draws every media app itself (driver safety): an app only gives it tabs (the root's
    // children, at most 4), lists, covers and layout hints. So this mirrors the phone app's layout:
    // Home (Discover), Library, Playlists, On this phone; covers as grids, sections with titles.

    private fun style(b: android.os.Bundle = android.os.Bundle(), browsable: Int? = null, single: Int? = null,
                      group: String? = null): android.os.Bundle = b.apply {
        browsable?.let { putInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_BROWSABLE, it) }
        single?.let { putInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_SINGLE_ITEM, it) }
        group?.let { putString(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_GROUP_TITLE, it) }
    }

    private val grid = MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_GRID_ITEM
    private val list = MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_LIST_ITEM

    /** A tab or a folder. [children]: how what's inside is shown (covers in a grid by default). */
    private fun folder(id: String, title: String, children: Int = grid, art: Uri? = null, group: String? = null): MediaItem =
        MediaItem.Builder()
            .setMediaId(id)
            .setMediaMetadata(
                MediaMetadata.Builder().setTitle(title).setIsBrowsable(true).setIsPlayable(false)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_FOLDER_MIXED)
                    .setArtworkUri(art)
                    .setExtras(style(browsable = children, group = group))
                    .build()
            ).build()

    /** An audiobook in the car: one tile that plays the whole book from your place (any device's). */
    private fun bookNode(b: com.dielify.app.net.BookSummary, group: String? = null): MediaItem = MediaItem.Builder()
        .setMediaId(CAR_BOOK + b.id)
        .setMediaMetadata(
            MediaMetadata.Builder().setTitle(b.title)
                .setSubtitle(listOfNotNull(b.authors.joinToString(", ").ifEmpty { null },
                    when { b.finished -> "Finished"; b.started -> com.dielify.app.ui.minutesLong(maxOf(60.0, b.leftS)) + " left"; else -> null })
                    .joinToString(" · "))
                .setIsBrowsable(false).setIsPlayable(true)
                .setMediaType(MediaMetadata.MEDIA_TYPE_AUDIO_BOOK)
                .setArtworkUri(if (b.coverUrl != null) ArtProvider.bookArt(b.id) else null)
                .setExtras(style(single = grid, group = group))
                .build()
        ).build()

    /** Where to start each episode listed in the car (where you stopped it, on any device). */
    private val episodeStart = java.util.concurrent.ConcurrentHashMap<String, Long>()

    private fun episodeNode(e: com.dielify.app.net.PodEpisode, show: com.dielify.app.net.PodShow, group: String? = null): MediaItem {
        val base = MediaItems.fromEpisode(e, show)
        episodeStart[base.mediaId] = if (e.played) 0L else (e.positionS * 1000).toLong()
        val left = e.durationS?.takeIf { e.positionS > 5 && !e.played }?.let { com.dielify.app.ui.minutesLong(maxOf(60.0, it - e.positionS)) + " left" }
        val sub = listOfNotNull(show.title, e.age, if (e.played) "Played" else left).joinToString(" · ")
        return base.buildUpon().setMediaMetadata(base.mediaMetadata.buildUpon().setSubtitle(sub)
            .setExtras(style(android.os.Bundle(base.mediaMetadata.extras ?: android.os.Bundle()), group = group)).build()).build()
    }

    private fun albumItem(a: Album, group: String? = null): MediaItem = MediaItem.Builder()
        .setMediaId("$ALBUM${a.id}")
        .setMediaMetadata(
            MediaMetadata.Builder().setTitle(a.name).setArtist(a.artist).setAlbumTitle(a.name)
                .setSubtitle(a.artist)
                .setIsBrowsable(true).setIsPlayable(false)
                .setMediaType(MediaMetadata.MEDIA_TYPE_ALBUM)
                .setArtworkUri(ArtProvider.albumArt(a.id))
                .setExtras(style(single = grid, group = group))
                .build()
        ).build()

    private fun playlistItem(p: com.dielify.app.net.PlaylistSummary, group: String? = null): MediaItem = MediaItem.Builder()
        .setMediaId("$PLAYLIST${p.id}")
        .setMediaMetadata(
            MediaMetadata.Builder().setTitle(p.name)
                .setSubtitle(p.description?.takeIf { it.isNotBlank() } ?: "${p.count} songs")
                .setIsBrowsable(true).setIsPlayable(false)
                .setMediaType(MediaMetadata.MEDIA_TYPE_PLAYLIST)
                .setArtworkUri(if (p.coverUrl != null) ArtProvider.playlistArt(p.id) else p.thumbnail?.let(ArtProvider::webArt))
                .setExtras(style(single = grid, group = group))
                .build()
        ).build()

    /** A YouTube Music album or playlist (New for you, More like your top songs). */
    private fun ytItem(i: com.dielify.app.net.Item, group: String? = null): MediaItem = MediaItem.Builder()
        .setMediaId((if (i.type == "album") YT_ALBUM else YT_PLAYLIST) + i.id)
        .setMediaMetadata(
            MediaMetadata.Builder().setTitle(i.title)
                .setSubtitle(i.subtitle ?: i.artistText.ifEmpty { null })
                .setIsBrowsable(true).setIsPlayable(false)
                .setMediaType(if (i.type == "album") MediaMetadata.MEDIA_TYPE_ALBUM else MediaMetadata.MEDIA_TYPE_PLAYLIST)
                .setArtworkUri(i.thumbnail?.let(ArtProvider::webArt))
                .setExtras(style(single = grid, group = group))
                .build()
        ).build()

    private fun artistItem(a: com.dielify.app.net.Artist): MediaItem = MediaItem.Builder()
        .setMediaId("$ARTIST${a.id}")
        .setMediaMetadata(
            MediaMetadata.Builder().setTitle(a.name).setSubtitle("${a.albumCount} album${if (a.albumCount == 1) "" else "s"}")
                .setIsBrowsable(true).setIsPlayable(false)
                .setMediaType(MediaMetadata.MEDIA_TYPE_ARTIST)
                .setArtworkUri(ArtProvider.artistArt(a.id))
                .setExtras(style(browsable = grid))
                .build()
        ).build()

    /** One tile that plays a whole list (the "Made for right now" mix). */
    private fun playAllItem(id: String, title: String, subtitle: String, songs: List<MediaItem>, group: String): MediaItem {
        collections[id] = songs
        songs.forEach { known[it.mediaId] = it }
        return MediaItem.Builder().setMediaId(id)
            .setMediaMetadata(
                MediaMetadata.Builder().setTitle(title).setSubtitle(subtitle)
                    .setIsBrowsable(false).setIsPlayable(true)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_PLAYLIST)
                    .setArtworkUri(songs.firstOrNull()?.mediaMetadata?.artworkUri)
                    .setExtras(style(single = grid, group = group))
                    .build()
            ).build()
    }

    private fun songs(tracks: List<Track>): List<MediaItem> = remember(tracks.map(MediaItems::fromTrack))
    private fun ytSongs(items: List<com.dielify.app.net.Item>): List<MediaItem> =
        remember(items.filter { it.isSong }.map(MediaItems::fromItem))

    private fun remember(items: List<MediaItem>, group: String? = null): List<MediaItem> {
        val shown = if (group == null) items else items.map { m ->
            m.buildUpon().setMediaMetadata(m.mediaMetadata.buildUpon()
                .setExtras(style(android.os.Bundle(m.mediaMetadata.extras ?: android.os.Bundle()), group = group)).build()).build()
        }
        shown.forEach { known[it.mediaId] = it; siblings[it.mediaId] = shown }
        return shown
    }

    private suspend fun children(parentId: String): List<MediaItem> {
        val server = dielify.server
        val saved = dielify.saved
        fun <T> safe(block: suspend () -> T): suspend () -> T? = { runCatching { block() }.getOrNull() }
        return when {
            // Android Auto shows at most 4 tabs: the same order as every other screen (Josh 1 Dec: Home, Music,
            // Podcasts, Books; Search is the car's own search button and voice)
            parentId == ROOT -> listOf(
                folder(HOME, "Home"),
                folder(LIBRARY, "Music", children = list),
                folder(PODCASTS, "Podcasts", children = list),
                folder(BOOKS, "Books"),
            )
            parentId == BOOKS -> runCatching {
                val s = server.books()
                buildList {
                    s.continueListening.forEach { add(bookNode(it, "Continue listening")) }
                    s.continueSeries.forEach { add(bookNode(it.book, "Next in your series")) }
                    s.series.forEach { x ->
                        add(folder(BOOK_SERIES + x.name, x.name, art = x.coverUrl?.let { u -> Regex("/api/books/([^/]+)/cover").find(u)?.groupValues?.get(1) }
                            ?.let(ArtProvider::bookArt), group = "Series"))
                    }
                    s.books.filter { b -> s.series.none { x -> b.series.any { it.name == x.name } } }.forEach { add(bookNode(it, "Books")) }
                }
            }.getOrElse {
                // no connection: the books kept on this phone
                com.dielify.app.saved.BookStore.kept.value.values.mapNotNull { k -> com.dielify.app.saved.BookStore.page(k.id)?.let { bookNode(it.book, "On this phone") } }
            }
            parentId.startsWith(BOOK_SERIES) -> runCatching {
                server.bookSeries(parentId.removePrefix(BOOK_SERIES)).books.map { bookNode(it) }
            }.getOrDefault(emptyList())
            parentId == PODCASTS -> coroutineScope {
                val fresh = async { safe { server.newEpisodes().episodes }() }
                val shows = async { safe { server.podcasts().shows }() }
                buildList {
                    fresh.await()?.take(20)?.forEach { (e, sh) -> add(episodeNode(e, sh, "New episodes")) }
                    shows.await()?.forEach { sh ->
                        add(folder(POD_SHOW + sh.id, sh.title, children = list, art = sh.thumbnail?.let(Uri::parse), group = "Your shows"))
                    }
                }
            }
            parentId.startsWith(POD_SHOW) -> runCatching {
                val page = server.podcast(parentId.removePrefix(POD_SHOW))
                page.episodes.map { episodeNode(it, page.show) }
            }.getOrDefault(emptyList())
            parentId == HOME -> coroutineScope {
                val forYou = async { safe { server.forYou() }() }
                val mixes = async { safe { server.mixes().mixes }() }
                val fresh = async { safe { server.newReleases().items }() }
                val recent = async { safe { server.recentAlbums().take(12) }() }
                val carryOn = async { safe { server.homeContinue().items }() }
                buildList {
                    carryOn.await()?.forEach { x ->   // an album, an episode or a book, the last one heard first
                        when {
                            x.album != null -> add(albumItem(x.album, "Continue listening"))
                            x.episode != null -> add(episodeNode(x.episode.episode, x.episode.show, "Continue listening"))
                            x.book != null -> add(bookNode(x.book, "Continue listening"))
                        }
                    }
                    forYou.await()?.nowMix?.takeIf { it.tracks.isNotEmpty() }?.let { m ->
                        add(playAllItem(NOW_MIX, m.title, m.description, songs(m.tracks), "Made for right now"))
                    }
                    mixes.await()?.forEach { add(playlistItem(it, "Made for you")) }
                    fresh.await()?.filter { it.type == "album" }?.take(12)?.forEach { add(ytItem(it, "New for you")) }
                    recent.await()?.forEach { add(albumItem(it, "Recently added")) }
                    forYou.await()?.moreLike?.take(10)?.forEach { add(ytItem(it, "More like your top songs")) }
                }
            }
            parentId == LIBRARY -> listOf(   // the Music tab
                folder(RECENT, "Recently added"),
                folder(ALBUMS, "Albums"),
                folder(ARTISTS, "Artists", children = list),
                folder(PLAYLISTS, "Playlists"),
                folder(RADIO, "Radio", children = list),
                folder(PHONE, "On this phone"),
            )
            parentId == RADIO -> coroutineScope {   // live radio: your stations, recently played, popular near you
                val home = runCatching { server.radioHome() }.getOrNull()
                if (home == null) emptyList() else {
                    val recent = home.recent.filter { r -> home.favourites.none { it.id == r.id } }
                    remember(home.favourites.map(MediaItems::fromStation), "Your stations") +
                        remember(recent.map(MediaItems::fromStation), "Recently played") +
                        remember(home.nearYou.take(20).map(MediaItems::fromStation), if (home.kid) "Your stations" else "Popular near you")
                }
            }
            parentId == RECENT -> runCatching { server.recentAlbums().take(100).map { albumItem(it) } }.getOrDefault(emptyList())
            parentId == ALBUMS -> runCatching { server.albums().map { albumItem(it) } }.getOrDefault(emptyList())
            parentId == ARTISTS -> runCatching { server.artists().map(::artistItem) }.getOrDefault(emptyList())
            parentId == PLAYLISTS -> runCatching {
                val all = server.playlists()
                all.filter { it.kind == "user" }.map { playlistItem(it, "Your playlists") } +
                    all.filter { it.kind != "user" }.map { playlistItem(it, "Made for you") }
            }.getOrDefault(emptyList())
            parentId == PHONE -> groupAlbums(saved.songs.value.values).mapIndexed { i, a ->
                MediaItem.Builder().setMediaId("$PHONE_ALBUM$i")
                    .setMediaMetadata(
                        MediaMetadata.Builder().setTitle(a.album).setArtist(a.artist).setAlbumTitle(a.album).setSubtitle(a.artist)
                            .setIsBrowsable(true).setIsPlayable(false)
                            .setMediaType(MediaMetadata.MEDIA_TYPE_ALBUM)
                            .setArtworkUri(a.tracks.first().coverUrl?.let { ArtProvider.trackArt(a.tracks.first().id) })
                            .setExtras(style(single = grid))
                            .build()
                    ).build()
            }
            parentId.startsWith(ALBUM) -> parentId.removePrefix(ALBUM).toLongOrNull()
                ?.let { id -> runCatching { songs(server.album(id).tracks) }.getOrNull() } ?: emptyList()
            parentId.startsWith(ARTIST) -> parentId.removePrefix(ARTIST).toLongOrNull()
                ?.let { id -> runCatching { server.artist(id).albums.map { albumItem(it) } }.getOrNull() } ?: emptyList()
            parentId.startsWith(PLAYLIST) -> parentId.removePrefix(PLAYLIST).toLongOrNull()
                ?.let { id -> runCatching { ytSongs(server.playlist(id).entries.map { it.item }) }.getOrNull() } ?: emptyList()
            parentId.startsWith(YT_ALBUM) -> runCatching { ytSongs(server.ytAlbum(parentId.removePrefix(YT_ALBUM)).tracks) }
                .getOrDefault(emptyList())
            parentId.startsWith(YT_PLAYLIST) -> runCatching { ytSongs(server.ytPlaylist(parentId.removePrefix(YT_PLAYLIST)).tracks) }
                .getOrDefault(emptyList())
            parentId.startsWith(PHONE_ALBUM) -> parentId.removePrefix(PHONE_ALBUM).toIntOrNull()
                ?.let { groupAlbums(saved.songs.value.values).getOrNull(it) }
                ?.let { songs(it.tracks) } ?: emptyList()
            else -> emptyList()
        }
    }

    /** Search in the car (typed or spoken): your songs and albums first, then YouTube Music. */
    private suspend fun search(query: String): List<MediaItem> = coroutineScope {
        val server = dielify.server
        val lib = async { runCatching { server.search(query) }.getOrNull() }
        val yt = async { runCatching { server.ytSearch(query, "song") }.getOrDefault(emptyList()) }
        val all = async { runCatching { server.searchAll(query) }.getOrNull() }   // podcasts + your books (1 Dec)
        val l = lib.await()
        buildList {
            if (l != null) {
                addAll(remember(l.tracks.take(20).map(MediaItems::fromTrack), "Your songs"))
                l.albums.take(10).forEach { add(albumItem(it, "Your albums")) }
            }
            addAll(remember(yt.await().filter { it.isSong }.take(20).map(MediaItems::fromItem), "On YouTube Music"))
            all.await()?.let { a ->
                a.books.take(10).forEach { add(bookNode(it, "Your audiobooks")) }
                a.shows.take(10).forEach { sh ->
                    add(folder(POD_SHOW + sh.id, sh.title, children = list, art = sh.thumbnail?.let(Uri::parse), group = "Podcasts"))
                }
            }
        }
    }

    /** A whole audiobook, starting at your place (from the PC, else the copy kept on this phone). */
    private suspend fun bookFromPlace(id: String): MediaSession.MediaItemsWithStartPosition {
        val page = runCatching { dielify.server.book(id) }.getOrNull() ?: com.dielify.app.saved.BookStore.page(id)
            ?: throw IllegalStateException("Book not reachable")
        val at = if (page.book.finished) 0.0 else page.book.positionS
        val idx = page.files.indexOfLast { it.startS <= at + 0.01 }.coerceAtLeast(0)
        return MediaSession.MediaItemsWithStartPosition(MediaItems.fromBook(page), idx,
            ((at - (page.files.getOrNull(idx)?.startS ?: 0.0)) * 1000).toLong().coerceAtLeast(0))
    }

    private fun startAt(items: List<MediaItem>, index: Int = 0, posMs: Long = 0L) =
        MediaSession.MediaItemsWithStartPosition(items.map { MediaItems.restore(it) }, index, posMs)

    /**
     * Voice play: what the words asked for, in this order of trust: the kind they named (podcast, book, playlist,
     * album, artist, song), then a name that matches one of your playlists, albums, artists, books or shows exactly,
     * then songs. Nothing found for the named kind = try the words as a whole.
     */
    private suspend fun voice(q: VoiceQuery): MediaSession.MediaItemsWithStartPosition {
        val server = dielify.server
        suspend fun <T> best(list: List<T>?, name: String, min: Int, key: (T) -> String): T? =
            list.orEmpty().map { it to VoiceQuery.fit(name, key(it)) }.filter { it.second >= min }.maxByOrNull { it.second }?.first

        // your library's search matches the words as written; spoken words say "and" for "&" and drop punctuation,
        // so try those too, then the longest word (the results are checked with VoiceQuery.fit either way)
        val libCache = HashMap<String, com.dielify.app.net.LibrarySearch?>()
        suspend fun lib(name: String): com.dielify.app.net.LibrarySearch {
            val tries = listOf(name, name.replace(" and ", " & "),
                name.split(' ').filter { it.length >= 3 }.maxByOrNull { it.length } ?: name).distinct()
            val artists = LinkedHashMap<Long, com.dielify.app.net.Artist>()
            val albums = LinkedHashMap<Long, com.dielify.app.net.Album>()
            val tracks = LinkedHashMap<Long, Track>()
            for (t in tries) {
                val r = libCache.getOrPut(t) {
                    runCatching { server.search(t) }.onFailure { android.util.Log.w("Dielify", "Voice: search \"$t\" failed: $it") }.getOrNull()
                } ?: continue
                r.artists.forEach { artists[it.id] = it }; r.albums.forEach { albums[it.id] = it }; r.tracks.forEach { tracks[it.id] = it }
            }
            return com.dielify.app.net.LibrarySearch(artists.values.toList(), albums.values.toList(), tracks.values.toList())
        }

        suspend fun resume(): MediaSession.MediaItemsWithStartPosition {
            lastSession.load()?.let { (items, i, pos) -> return MediaSession.MediaItemsWithStartPosition(items, i, pos) }
            val mix = runCatching { server.forYou().nowMix?.tracks }.getOrNull().orEmpty()
            if (mix.isNotEmpty()) return startAt(songs(mix))
            val any = runCatching { server.recentAlbums().take(3).flatMap { server.album(it.id).tracks } }.getOrDefault(emptyList())
            return startAt(songs(any.shuffled()))
        }
        suspend fun playlist(name: String, min: Int): MediaSession.MediaItemsWithStartPosition? {
            val pl = best(runCatching { server.playlists() }.getOrNull(), name, min) { it.name } ?: return null
            val entries = runCatching { server.playlist(pl.id).entries.map { it.item } }.getOrNull() ?: return null
            return ytSongs(entries).takeIf { it.isNotEmpty() }?.let { startAt(it) }
        }
        suspend fun album(name: String, min: Int, youtube: Boolean): MediaSession.MediaItemsWithStartPosition? {
            val lib = lib(name)
            best(lib.albums, name, min) { it.name }?.let { a ->
                runCatching { songs(server.album(a.id).tracks) }.getOrNull()?.takeIf { it.isNotEmpty() }?.let { return startAt(it) }
            }
            if (!youtube) return null
            val yt = best(runCatching { server.ytSearch(name, "album") }.getOrNull()?.filter { it.type == "album" }, name, 1) { it.title }
                ?: return null
            return runCatching { ytSongs(server.ytAlbum(yt.id).tracks) }.getOrNull()?.takeIf { it.isNotEmpty() }?.let { startAt(it) }
        }
        suspend fun artist(name: String, min: Int, youtube: Boolean): MediaSession.MediaItemsWithStartPosition? {
            val lib = lib(name)
            best(lib.artists, name, min) { it.name }?.let { a ->
                val tracks = runCatching {
                    server.artist(a.id).albums.take(12).flatMap { server.album(it.id).tracks }
                }.getOrDefault(emptyList())
                if (tracks.isNotEmpty()) return startAt(songs(tracks.shuffled()))
            }
            if (!youtube) return null
            val yt = best(runCatching { server.ytSearch(name, "artist") }.getOrNull()?.filter { it.type == "artist" }, name, 2) { it.title }
                ?: return null
            val top = runCatching { server.ytArtist(yt.id) }.getOrNull() ?: return null
            val all = top.allSongsPlaylist?.let { id -> runCatching { server.ytPlaylist(id).tracks }.getOrNull() }
            return ytSongs(all ?: top.topSongs).takeIf { it.isNotEmpty() }?.let { startAt(it.shuffled()) }
        }
        suspend fun book(name: String, min: Int): MediaSession.MediaItemsWithStartPosition? {
            val books = runCatching { server.searchAll(name).books }.getOrNull()
            val b = best(books, name, min) { it.title } ?: return null
            return runCatching { bookFromPlace(b.id) }.getOrNull()
        }
        suspend fun podcast(name: String, min: Int): MediaSession.MediaItemsWithStartPosition? {
            val mine = runCatching { server.podcasts().shows }.getOrNull()
            val show = best(mine, name, min) { it.title }
                ?: best(runCatching { server.searchAll(name).shows }.getOrNull(), name, maxOf(min, 2)) { it.title }
                ?: return null
            val page = runCatching { server.podcast(show.id) }.getOrNull() ?: return null
            // the episode you're in the middle of, else the newest you haven't heard, else the newest
            val eps = page.episodes
            val pick = eps.firstOrNull { it.positionS > 5 && !it.played } ?: eps.firstOrNull { !it.played } ?: eps.firstOrNull()
                ?: return null
            val item = episodeNode(pick, page.show)
            return MediaSession.MediaItemsWithStartPosition(listOf(MediaItems.restore(item)), 0, episodeStart[item.mediaId] ?: 0L)
        }
        suspend fun matching(name: String): MediaSession.MediaItemsWithStartPosition? {
            val found = search(name).filter { it.mediaMetadata.isPlayable == true && !MediaItems.isEpisode(it) }
            return found.takeIf { it.isNotEmpty() }?.let { startAt(it) }
        }

        val n = q.name
        android.util.Log.i("Dielify", "Voice: $q")
        val got = when (q.kind) {
            VoiceQuery.Kind.RESUME -> return resume()
            VoiceQuery.Kind.PODCAST -> podcast(n, 1)
            VoiceQuery.Kind.BOOK -> book(n, 1)
            VoiceQuery.Kind.PLAYLIST -> playlist(n, 1)
            VoiceQuery.Kind.ALBUM -> album(n, 1, youtube = true)
            VoiceQuery.Kind.ARTIST -> artist(n, 1, youtube = true)
            VoiceQuery.Kind.SONG -> matching(n)
            VoiceQuery.Kind.ANY -> null
        }
        android.util.Log.i("Dielify", "Voice: ${q.kind} \"$n\" -> ${got?.mediaItems?.size ?: "nothing, trying the words as a whole"}")
        if (got != null) return got
        val w = q.words
        // the words as a whole: an exact name first, then songs
        return playlist(w, 3) ?: album(w, 3, youtube = false) ?: artist(w, 3, youtube = false)
            ?: book(w, 3) ?: podcast(w, 3) ?: matching(w) ?: artist(w, 2, youtube = true)
            ?: throw IllegalStateException("Nothing found for \"$w\"")
    }

    private val searchResults = ConcurrentHashMap<String, List<MediaItem>>()
    /** Tiles that play a whole list (mediaId -> its songs). */
    private val collections = ConcurrentHashMap<String, List<MediaItem>>()

    private fun <T> later(block: suspend () -> T): ListenableFuture<T> {
        val f = SettableFuture.create<T>()
        scope.launch {
            try { f.set(block()) } catch (e: Throwable) { f.setException(e) }
        }
        return f
    }

    private inner class Callback : MediaLibrarySession.Callback {
        /** Every controller (the car, the notification, this app) may use the shuffle + repeat buttons. */
        override fun onConnect(session: MediaSession, controller: MediaSession.ControllerInfo): MediaSession.ConnectionResult {
            val commands = MediaSession.ConnectionResult.DEFAULT_SESSION_AND_LIBRARY_COMMANDS.buildUpon()
                .add(SHUFFLE_COMMAND).add(REPEAT_COMMAND).add(THUMB_UP_COMMAND).add(THUMB_DOWN_COMMAND).build()
            return MediaSession.ConnectionResult.AcceptedResultBuilder(session)
                .setAvailableSessionCommands(commands).build()
        }

        override fun onPlaybackResumption(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            isForPlayback: Boolean,
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> {
            // Something is loaded already (restored at start, or playing): hand that back unchanged. The system's
            // media-resume part asks too, and answering with the saved list replaced what was playing (it stopped).
            val p = mediaSession.player
            if (p.mediaItemCount > 0) return Futures.immediateFuture(MediaSession.MediaItemsWithStartPosition(
                (0 until p.mediaItemCount).map(p::getMediaItemAt), p.currentMediaItemIndex, p.currentPosition))
            val saved = lastSession.load()
                ?: return Futures.immediateFailedFuture(UnsupportedOperationException("Nothing played yet"))
            val (items, index, pos) = saved
            return Futures.immediateFuture(MediaSession.MediaItemsWithStartPosition(items, index, pos))
        }

        override fun onCustomCommand(
            session: MediaSession,
            controller: MediaSession.ControllerInfo,
            customCommand: androidx.media3.session.SessionCommand,
            args: android.os.Bundle,
        ): ListenableFuture<androidx.media3.session.SessionResult> {
            val p = session.player
            when (customCommand.customAction) {
                SHUFFLE_COMMAND.customAction ->
                    if (p.isCommandAvailable(Player.COMMAND_SET_SHUFFLE_MODE)) p.shuffleModeEnabled = !p.shuffleModeEnabled
                REPEAT_COMMAND.customAction ->
                    if (p.isCommandAvailable(Player.COMMAND_SET_REPEAT_MODE)) p.repeatMode = when (p.repeatMode) {
                        Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL
                        Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE
                        else -> Player.REPEAT_MODE_OFF
                    }
                THUMB_UP_COMMAND.customAction -> rateCurrent(Ratings.UP)
                THUMB_DOWN_COMMAND.customAction -> rateCurrent(Ratings.DOWN)
                else -> return Futures.immediateFuture(
                    androidx.media3.session.SessionResult(androidx.media3.session.SessionError.ERROR_NOT_SUPPORTED))
            }
            refreshModeButtons()
            return Futures.immediateFuture(androidx.media3.session.SessionResult(androidx.media3.session.SessionResult.RESULT_SUCCESS))
        }

        /**
         * While the session controls another device, play/pause/stop only count from this
         * app, the notification / lock screen (System UI) and Android Auto. Anything else
         * (e.g. earbuds or a watch pausing because "music started" while they're not in
         * use) would otherwise pause the PC the moment it starts. Each request is noted in
         * the PC's log with who sent it.
         */
        /**
         * Headphone / Bluetooth / earbud buttons (including automatic "pause" when earbuds
         * come out) only ever control music on this phone. While the session shows another
         * device they're ignored: taking your earbuds out must not stop the PC.
         * The notification's own buttons arrive here too and still work.
         */
        override fun onMediaButtonEvent(
            session: MediaSession,
            controllerInfo: MediaSession.ControllerInfo,
            intent: Intent,
        ): Boolean {
            if (session.player is RemoteDevicePlayer && !session.isMediaNotificationController(controllerInfo)) {
                dielify.remote.note("ignored a headphone/media button for the other device from ${controllerInfo.packageName}")
                return true  // handled: do nothing
            }
            return super.onMediaButtonEvent(session, controllerInfo, intent)
        }

        @Deprecated("Media3 still calls it; used to filter remote play/pause")
        override fun onPlayerCommandRequest(
            session: MediaSession,
            controller: MediaSession.ControllerInfo,
            playerCommand: Int,
        ): Int {
            if (session.player is RemoteDevicePlayer &&
                (playerCommand == Player.COMMAND_PLAY_PAUSE || playerCommand == Player.COMMAND_STOP)
            ) {
                val pkg = controller.packageName
                val ok = pkg == packageName || pkg in TRUSTED_CONTROLLERS
                dielify.remote.note("${if (ok) "accepted" else "ignored"} play/pause/stop for the other device from $pkg")
                if (!ok) return androidx.media3.session.SessionResult.RESULT_ERROR_PERMISSION_DENIED
            }
            return androidx.media3.session.SessionResult.RESULT_SUCCESS
        }

        override fun onGetLibraryRoot(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            params: LibraryParams?,
        ): ListenableFuture<LibraryResult<MediaItem>> =
            Futures.immediateFuture(LibraryResult.ofItem(folder(ROOT, "Dielify"), LibraryParams.Builder()
                .setExtras(android.os.Bundle().apply {
                    putBoolean("android.media.browse.SEARCH_SUPPORTED", true)   // the car's search button
                    putInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_BROWSABLE, grid)
                    putInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_PLAYABLE, list)
                }).build()))

        override fun onSearch(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            query: String,
            params: LibraryParams?,
        ): ListenableFuture<LibraryResult<Void>> {
            scope.launch {
                val found = search(query)
                searchResults[query] = found
                session.notifySearchResultChanged(browser, query, found.size, params)
            }
            return Futures.immediateFuture(LibraryResult.ofVoid())
        }

        override fun onGetSearchResult(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            query: String,
            page: Int,
            pageSize: Int,
            params: LibraryParams?,
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> = later {
            val all = searchResults[query] ?: search(query).also { searchResults[query] = it }
            val from = (page.toLong() * pageSize).coerceAtMost(all.size.toLong()).toInt()
            val to = (from.toLong() + pageSize).coerceAtMost(all.size.toLong()).toInt()
            LibraryResult.ofItemList(ImmutableList.copyOf(all.subList(from, to)), params)
        }

        override fun onGetChildren(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            parentId: String,
            page: Int,
            pageSize: Int,
            params: LibraryParams?,
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> = later {
            val all = children(parentId)
            val from = (page.toLong() * pageSize).coerceAtMost(all.size.toLong()).toInt()
            val to = (from.toLong() + pageSize).coerceAtMost(all.size.toLong()).toInt()
            LibraryResult.ofItemList(ImmutableList.copyOf(all.subList(from, to)), params)
        }

        override fun onGetItem(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            mediaId: String,
        ): ListenableFuture<LibraryResult<MediaItem>> {
            val item = known[mediaId]
            return Futures.immediateFuture(
                if (item != null) LibraryResult.ofItem(item, null)
                else LibraryResult.ofError(LibraryResult.RESULT_ERROR_BAD_VALUE)
            )
        }

        override fun onAddMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>,
        ): ListenableFuture<MutableList<MediaItem>> =
            Futures.immediateFuture(mediaItems.map { MediaItems.restore(it, known[it.mediaId]) }.toMutableList())

        override fun onSetMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>,
            startIndex: Int,
            startPositionMs: Long,
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> {
            // "Hey Google, play <something> on Dielify" (phone: VoicePlayActivity; car: the session): only words,
            // sometimes with a hint in the extras
            val asked = mediaItems.singleOrNull()?.takeIf { it.mediaId.isEmpty() }?.requestMetadata
            if (asked != null && (asked.searchQuery != null || asked.extras != null)) {
                val x = asked.extras
                val q = VoiceQuery.parse(asked.searchQuery, x?.getString(android.provider.MediaStore.EXTRA_MEDIA_FOCUS),
                    x?.getString(android.provider.MediaStore.EXTRA_MEDIA_ARTIST),
                    x?.getString(android.provider.MediaStore.EXTRA_MEDIA_ALBUM),
                    x?.getString(android.provider.MediaStore.EXTRA_MEDIA_PLAYLIST))
                val p = mediaSession.player
                if (q.kind == VoiceQuery.Kind.RESUME && p.mediaItemCount > 0) return Futures.immediateFuture(
                    MediaSession.MediaItemsWithStartPosition((0 until p.mediaItemCount).map(p::getMediaItemAt),
                        p.currentMediaItemIndex, p.currentPosition))
                return later { voice(q) }
            }
            // An audiobook tile: the whole book, from your place
            if (mediaItems.size == 1 && mediaItems[0].mediaId.startsWith(CAR_BOOK)) return later {
                bookFromPlace(mediaItems[0].mediaId.removePrefix(CAR_BOOK))
            }
            // A "play the whole list" tile (Made for right now)
            if (mediaItems.size == 1) collections[mediaItems[0].mediaId]?.let { all ->
                return Futures.immediateFuture(MediaSession.MediaItemsWithStartPosition(all.map { MediaItems.restore(it) }, 0, 0L))
            }
            // One song tapped in the car: play the album it was listed in, starting there.
            if (mediaItems.size == 1 && mediaItems[0].mediaMetadata.title == null) {
                val id = mediaItems[0].mediaId
                val album = siblings[id]
                if (album != null) {
                    val index = album.indexOfFirst { it.mediaId == id }.coerceAtLeast(0)
                    // an episode starts where you stopped it
                    val start = if (MediaItems.isEpisode(album[index])) episodeStart[id] ?: startPositionMs else startPositionMs
                    return Futures.immediateFuture(
                        MediaSession.MediaItemsWithStartPosition(album.map { MediaItems.restore(it) }, index, start)
                    )
                }
            }
            val items = mediaItems.map { MediaItems.restore(it, known[it.mediaId]) }
            return Futures.immediateFuture(MediaSession.MediaItemsWithStartPosition(items, startIndex, startPositionMs))
        }
    }

    /**
     * - Network trouble: find the PC again (maybe the phone left home Wi-Fi) and carry on
     *   from the same spot, up to 3 times in a row.
     * - Play history: how long each song was actually heard goes to the PC (the PC decides
     *   what counts as a play; skips are kept too).
     */
    private inner class Watcher(private val player: ExoPlayer, private val server: Server) : Player.Listener {
        private var retries = 0
        private var skipped = 0  // songs skipped in a row because the PC couldn't send them
        private var current: MediaItem? = null
        private var startedAt = 0.0
        private var heardMs = 0L
        private var playingSince: Long? = null

        private fun pause() {
            playingSince?.let { heardMs += android.os.SystemClock.elapsedRealtime() - it }
            playingSince = null
        }

        /** The song in `current` is over (finished, skipped or stopped): report it. */
        fun finish() {
            pause()
            val item = current
            val played = (heardMs / 1000).toInt()
            heardMs = 0
            if (item == null || played < 1) return
            if (MediaItems.notMusic(item)) return  // podcasts, books, radio aren't music: no stats, history or recaps
            val m = item.mediaMetadata
            dielify.plays.add(
                com.dielify.app.net.PlayReport(
                    trackId = MediaItems.trackId(item), videoId = MediaItems.videoId(item),
                    title = m.title?.toString() ?: return, artist = m.artist?.toString(),
                    album = m.albumTitle?.toString(), durationS = m.durationMs?.let { (it / 1000).toInt() },
                    playedS = played, startedAt = startedAt, clientId = java.util.UUID.randomUUID().toString(),
                )
            )
        }

        override fun onPlayerError(error: PlaybackException) {
            // The PC answered with an error for this song (e.g. 503 while YouTube is broken, 29 Nov
            // 2026): the connection is fine, so don't go looking for the PC again; play the next song.
            var cause: Throwable? = error.cause
            while (cause != null && cause !is androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException) cause = cause.cause
            if (cause is androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException && cause.responseCode != 401) {
                if (skipped < 3 && player.hasNextMediaItem()) {
                    skipped++
                    player.seekToNextMediaItem()
                    player.prepare()
                    player.play()
                }
                return
            }
            val network = error.errorCode in 2000..2999
            if (network && retries < 3) {
                retries++
                server.forgetAddress()
                player.prepare()
            }
        }

        override fun onIsPlayingChanged(isPlaying: Boolean) {
            if (isPlaying) {
                retries = 0
                skipped = 0
                if (current == null) { current = player.currentMediaItem; startedAt = System.currentTimeMillis() / 1000.0 }
                if (playingSince == null) playingSince = android.os.SystemClock.elapsedRealtime()
            } else pause()
        }

        override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
            finish()
            current = mediaItem
            startedAt = System.currentTimeMillis() / 1000.0
            if (player.isPlaying) playingSince = android.os.SystemClock.elapsedRealtime()
        }

        override fun onPlaybackStateChanged(playbackState: Int) {
            if (playbackState == Player.STATE_ENDED) { finish(); current = null }
        }
    }

    companion object {
        /** The running service, for the home-screen widget's buttons (main thread only). */
        @Volatile var current: PlaybackService? = null

        const val ROOT = "root"
        const val HOME = "home"
        const val LIBRARY = "library"
        const val PLAYLISTS = "playlists"
        const val RECENT = "recent"
        const val ALBUMS = "albums"
        const val ARTISTS = "artists"
        const val PHONE = "phone"
        const val RADIO = "radio"
        const val NOW_MIX = "now-mix"
        const val ALBUM = "album:"
        const val ARTIST = "artist:"
        const val PLAYLIST = "playlist:"
        const val YT_ALBUM = "yt-album:"
        const val YT_PLAYLIST = "yt-playlist:"
        const val PHONE_ALBUM = "phone-album:"
        const val PODCASTS = "podcasts"
        const val POD_SHOW = "pod-show:"
        const val BOOKS = "books"
        const val BOOK_SERIES = "book-series:"
        const val CAR_BOOK = "car-book:"
        val SHUFFLE_COMMAND = androidx.media3.session.SessionCommand("com.dielify.SHUFFLE", android.os.Bundle.EMPTY)
        val REPEAT_COMMAND = androidx.media3.session.SessionCommand("com.dielify.REPEAT", android.os.Bundle.EMPTY)
        const val NOT_RATED_EPISODE = Int.MIN_VALUE  // currentRating() for a podcast episode (no thumbs)
        val THUMB_UP_COMMAND = androidx.media3.session.SessionCommand("com.dielify.THUMB_UP", android.os.Bundle.EMPTY)
        const val POD_SPEED = "pod_speed"                 // in the "playback" prefs
        const val POD_SKIP_SILENCE = "pod_skip_silence"
        val THUMB_DOWN_COMMAND = androidx.media3.session.SessionCommand("com.dielify.THUMB_DOWN", android.os.Bundle.EMPTY)
        val TRUSTED_CONTROLLERS = setOf("com.android.systemui", "com.google.android.projection.gearhead")
        const val BUFFER_MS = 15 * 60_000
    }
}
