package com.dielify.app.ui

import android.app.Application
import com.dielify.app.net.upTo
import android.content.ComponentName
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.dielify.app.Account
import com.dielify.app.dielify
import com.dielify.app.net.ApiError
import com.dielify.app.net.Item
import com.dielify.app.net.PlaylistEntry
import com.dielify.app.net.PlaylistSummary
import com.dielify.app.net.SongIn
import com.dielify.app.net.Track
import com.dielify.app.playback.MediaItems
import com.dielify.app.playback.PlaybackService
import com.dielify.app.update.UpdateState
import com.google.common.util.concurrent.MoreExecutors
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

// Josh 30 Nov: Books took the Downloads tab's place; Downloads lives in the menu (Screen.DownloadsPage) with Settings
/** The same five places on every device (Josh, 1 Dec 2026). */
enum class Tab(val label: String) { Home("Home"), Music("Music"), Podcasts("Podcasts"), Books("Books"), Search("Search") }

sealed interface Screen {
    data object Library : Screen    // the tabs (Library / Discover / Search / Downloads)
    data class AlbumPage(val id: Long, val name: String) : Screen
    data class ArtistPage(val id: Long, val name: String) : Screen
    data object NowPlaying : Screen
    data object Settings : Screen
    data class YtAlbumPage(val browseId: String, val name: String) : Screen
    data class YtPlaylistPage(val playlistId: String, val name: String) : Screen
    data class SimilarPage(val videoId: String, val name: String) : Screen
    data class SavedAlbumPage(val album: String, val artist: String) : Screen
    data object StatsPage : Screen
    data class YtArtistPage(val id: String, val name: String) : Screen  // a YouTube Music artist (21 Nov)
    data object NotificationsPage : Screen  // things to know, e.g. Premium lapsed (21 Nov)
    data class PlaylistPage(val id: Long, val name: String) : Screen
    data object JamPage : Screen
    data class PairTv(val code: String? = null) : Screen  // sign a TV in (0.9.10)
    data class PodcastPage(val id: String, val name: String) : Screen  // a podcast show (1.1)
    data class EpisodePage(val id: String, val showId: String, val title: String) : Screen  // one episode + its notes
    data object PodcastShows : Screen      // all your shows, as covers
    data object PodcastOnPhone : Screen    // episodes kept on this phone
    data class BookPage(val id: String, val title: String) : Screen          // an audiobook (1.2)
    data class BookSeriesPage(val name: String) : Screen
    data class BookAuthorPage(val name: String) : Screen
    data class BookCollectionPage(val id: String, val name: String) : Screen
    data object DownloadsPage : Screen     // the download queue (in the menu since the Books tab)
    data class VideoPage(val queue: List<com.dielify.app.net.VideoRef>, val index: Int = 0) : Screen  // music videos
}

data class PlayerUi(
    val hasItem: Boolean = false,
    val title: String = "",
    val artist: String = "",
    val album: String = "",
    val trackId: Long? = null,
    val videoId: String? = null,
    val episode: Boolean = false,   // a podcast episode: skip 15/30, speed, skip silence
    val isPlaying: Boolean = false,
    val buffering: Boolean = false,
    val hasNext: Boolean = false,
    val hasPrevious: Boolean = false,
    val shuffle: Boolean = false,
    val repeat: Int = Player.REPEAT_MODE_OFF,
    val error: String? = null,
    val colorBg: String? = null,      // the cover's colours, when the PC knows them
    val colorAccent: String? = null,
    val artUrl: String? = null,       // a podcast episode's own picture (songs use their cover)
    val episodeId: String? = null,    // the podcast episode playing (its rows show it)
    val showId: String? = null,
    val bookId: String? = null,       // the audiobook playing (1.2): chapters, bookmarks, its page
    val stationId: String? = null,    // a live radio station: LIVE, no seeking, "Save the song on air"
)

/** A song in Up next: [index] is its place in the player's list. */
data class QueueEntry(val index: Int, val title: String, val artist: String, val art: String?)

data class UpNext(val now: QueueEntry? = null, val next: List<QueueEntry> = emptyList(), val shuffled: Boolean = false)

class AppViewModel(app: Application) : AndroidViewModel(app) {
    val server = app.dielify.server
    private val accounts = app.dielify.accounts
    val saved = app.dielify.saved
    val updater = app.dielify.updater

    /** Songs on the phone, and the ones still being copied. */
    val savedSongs = saved.songs
    val savingIds: StateFlow<Set<Long>> = saved.pending.stateIn(viewModelScope, SharingStarted.Eagerly, emptySet())

    private val _account = MutableStateFlow(server.account)
    val account: StateFlow<Account?> = _account.asStateFlow()

    private val _stack = MutableStateFlow<List<Screen>>(listOf(Screen.Library))
    val stack: StateFlow<List<Screen>> = _stack.asStateFlow()

    private val _player = MutableStateFlow(PlayerUi())
    val player: StateFlow<PlayerUi> = _player.asStateFlow()

    /** Episodes for later (1 Dec 2026): ids, filled when the Podcasts tab loads. */
    val laterIds = MutableStateFlow<Set<String>>(emptySet())

    fun setLater(e: com.dielify.app.net.PodEpisode, on: Boolean) = viewModelScope.launch {
        runCatching { server.setLater(e.id, on) }
            .onSuccess {
                laterIds.value = if (on) laterIds.value + e.id else laterIds.value - e.id
                messages.tryEmit(if (on) "Saved for later" else "Taken off Episodes for later")
            }
            .onFailure { messages.tryEmit(it.message ?: "Couldn't do that") }
    }

    private val _tab = MutableStateFlow(Tab.Home)  // the app opens on Home
    val tab: StateFlow<Tab> = _tab.asStateFlow()

    /** Results already loaded (searches, albums, Discover), so going back shows them at once. */
    val loadCache = java.util.concurrent.ConcurrentHashMap<String, Pair<Long, Any?>>()

    /** Short messages shown at the bottom ("Added to downloads", errors). */
    val messages = MutableSharedFlow<String>(extraBufferCapacity = 4)

    /** Downloads waiting or running on the PC (for the badge on the Downloads tab). */
    private val _activeDownloads = MutableStateFlow(0)
    val activeDownloads: StateFlow<Int> = _activeDownloads.asStateFlow()

    var controller: MediaController? = null
        private set

    /** Spotify Connect: the other device the player controls right now (its name), if any. */
    val playingOn: StateFlow<String?> = kotlinx.coroutines.flow.combine(
        app.dielify.remote.active, app.dielify.remote.devices,
        kotlinx.coroutines.flow.flow { while (true) { emit(Unit); kotlinx.coroutines.delay(30_000) } },
    ) { _, _, _ -> app.dielify.remote.elsewhere()?.name }
        .stateIn(viewModelScope, SharingStarted.Eagerly, null)
    val showDevices = MutableStateFlow(false)
    val showUpNext = MutableStateFlow(false)
    fun sleepAtSongEnd() {
        val c = controller ?: return
        if (c.currentMediaItem == null) { messages.tryEmit("Nothing playing"); return }
        getApplication<Application>().dielify.sleep.endOfSong(c.currentMediaItemIndex, c.currentMediaItem?.mediaId)
        messages.tryEmit("Sleep timer: stops at the end of this song")
    }
    fun positionMs(): Long = controller?.currentPosition ?: 0L
    fun durationS(): Int? = controller?.duration?.takeIf { it > 0 }?.let { (it / 1000).toInt() }
    private val _upNext = MutableStateFlow(UpNext())
    /** The song playing now and the ones coming up, in play order (shuffle included). */
    val upNext: StateFlow<UpNext> = _upNext

    // Declared before init: init's Jam loop reads it at once when the first request fails straight away
    // (signed out), which crashed a fresh start (found by the emulator tests, 30 Nov 2026).
    private val _jam = MutableStateFlow<com.dielify.app.net.Jam?>(null)
    val jam: StateFlow<com.dielify.app.net.Jam?> = _jam
    val lastAddresses: List<String> get() = accounts.lastAddresses()
    val lastUsername: String get() = accounts.lastUsername()

    init {
        app.dielify.plays.flush()
        viewModelScope.launch { app.dielify.ratings.refresh() }
        viewModelScope.launch { app.dielify.taste.refresh() }
        viewModelScope.launch {  // the household's Jam (shown in the top bar, "Add to Jam" in song menus)
            while (true) {
                runCatching { server.jam() }.onSuccess { _jam.value = it }
                kotlinx.coroutines.delay(if (_jam.value != null) 5_000 else 20_000)
            }
        }
        viewModelScope.launch {
            updater.check()
            val s = updater.state.value
            if (s is UpdateState.Available) messages.tryEmit("Dielify ${s.release.version} is available: Settings > Update")
        }
        val token = SessionToken(app, ComponentName(app, PlaybackService::class.java))
        val future = MediaController.Builder(app, token).buildAsync()
        future.addListener({
            runCatching { future.get() }.getOrNull()?.let { c ->
                controller = c
                c.addListener(object : Player.Listener {
                    override fun onEvents(player: Player, events: Player.Events) {
                        refresh()
                        if (events.containsAny(Player.EVENT_TIMELINE_CHANGED, Player.EVENT_MEDIA_ITEM_TRANSITION,
                                Player.EVENT_SHUFFLE_MODE_ENABLED_CHANGED, Player.EVENT_REPEAT_MODE_CHANGED)) refreshUpNext()
                    }
                })
                refresh()
                refreshUpNext()
            }
        }, MoreExecutors.directExecutor())
    }

    private fun refresh() {
        val c = controller ?: return
        val m = c.mediaMetadata
        _player.value = PlayerUi(
            hasItem = c.currentMediaItem != null,
            title = m.title?.toString() ?: "",
            artist = m.artist?.toString() ?: "",
            album = m.albumTitle?.toString() ?: "",
            trackId = MediaItems.trackId(c.currentMediaItem),
            videoId = MediaItems.videoId(c.currentMediaItem),
            episode = MediaItems.isSpoken(c.currentMediaItem),  // podcasts and books: speed + skip, no thumbs
            isPlaying = c.isPlaying,
            buffering = c.playbackState == Player.STATE_BUFFERING,
            hasNext = c.hasNextMediaItem(),
            hasPrevious = c.currentMediaItemIndex > 0 || c.currentPosition > 3000,
            shuffle = c.shuffleModeEnabled,
            repeat = c.repeatMode,
            error = c.playerError?.let { "Can't play this song: ${it.errorCodeName}" },
            colorBg = m.extras?.getString(MediaItems.COLOR_BG),
            colorAccent = m.extras?.getString(MediaItems.COLOR_ACCENT),
            artUrl = m.artworkUri?.toString()?.takeIf { it.startsWith("http") || it.startsWith("data:") || it.startsWith("content:") },
            episodeId = c.currentMediaItem?.mediaId?.takeIf { it.startsWith(MediaItems.EP_PREFIX) }?.removePrefix(MediaItems.EP_PREFIX),
            showId = m.extras?.getString(MediaItems.SHOW_ID),
            bookId = MediaItems.bookId(c.currentMediaItem),
            stationId = MediaItems.stationId(c.currentMediaItem),
        )
    }

    // --- navigation ----------------------------------------------------------------------

    /** Where the playing song's album / artist is: the library first, else YouTube Music (Josh, 29 Nov: parity). */
    sealed interface Place {
        data class LibAlbum(val id: Long, val name: String) : Place
        data class LibArtist(val id: Long, val name: String) : Place
        data class YtAlbum(val id: String, val name: String) : Place
        data class YtArtist(val id: String, val name: String) : Place
    }

    suspend fun placeOfPlaying(album: Boolean): Place? {
        val p = player.value
        if (!p.hasItem) return null
        val t = p.trackId?.let { runCatching { server.track(it) }.getOrNull() }
        if (album) t?.albumId?.let { return Place.LibAlbum(it, t.album) }
        else t?.artistId?.let { return Place.LibArtist(it, t.artist) }
        val artist = p.artist.substringBefore(',').trim()
        val mine = runCatching { server.search(if (album) p.album.ifBlank { p.title } else artist) }.getOrNull()
        if (album) mine?.albums?.firstOrNull { it.name.equals(p.album, true) }?.let { return Place.LibAlbum(it.id, it.name) }
        else mine?.artists?.firstOrNull { it.name.equals(artist, true) }?.let { return Place.LibArtist(it.id, it.name) }
        val q = if (album) listOf(p.album.ifBlank { p.title }, artist).filter { it.isNotBlank() }.joinToString(" ") else artist
        val hit = runCatching { server.ytSearch(q, if (album) "album" else "artist") }.getOrNull()?.firstOrNull() ?: return null
        return if (album) Place.YtAlbum(hit.id, hit.title) else Place.YtArtist(hit.id, hit.title)
    }

    fun goToPlaying(album: Boolean) = viewModelScope.launch {
        val p = _player.value
        if (p.bookId != null) { open(Screen.BookPage(p.bookId, p.title)); return@launch }
        if (p.episodeId != null && p.showId != null) {   // a podcast episode: its show (album) or its page
            open(if (album) Screen.EpisodePage(p.episodeId, p.showId, p.title) else Screen.PodcastPage(p.showId, p.artist))
            return@launch
        }
        when (val place = placeOfPlaying(album)) {
            is Place.LibAlbum -> open(Screen.AlbumPage(place.id, place.name))
            is Place.LibArtist -> open(Screen.ArtistPage(place.id, place.name))
            is Place.YtAlbum -> open(Screen.YtAlbumPage(place.id, place.name))
            is Place.YtArtist -> open(Screen.YtArtistPage(place.id, place.name))
            null -> messages.tryEmit(if (album) "Couldn't find its album" else "Couldn't find the artist")
        }
    }

    fun open(screen: Screen) {
        _stack.value = _stack.value + screen
    }

    fun selectTab(t: Tab) {
        _tab.value = t
        _stack.value = listOf(Screen.Library)
    }

    fun back(): Boolean {
        if (_stack.value.size <= 1) return false
        _stack.value = _stack.value.dropLast(1)
        return true
    }

    // --- YouTube Music: open, download, play ----------------------------------------------

    /** Tap on a YouTube item: songs play straight away (then the rest of `queue`), and the
     *  PC keeps a copy of anything it didn't have; albums/playlists open; artists search. */
    fun openItem(item: Item, queue: List<Item> = listOf(item)) {
        when {
            item.isSong -> playItems(queue, item)
            item.type == "album" -> open(Screen.YtAlbumPage(item.id, item.title))
            item.type == "playlist" -> open(Screen.YtPlaylistPage(item.id, item.title))
            item.type == "artist" -> open(Screen.YtArtistPage(item.id, item.title))
        }
    }

    /** Never-ending discovery play: new songs like the one playing (or your top songs). */
    fun startEndless() = viewModelScope.launch {
        val c = controller ?: return@launch
        messages.tryEmit("Finding new songs…")
        val seed = c.currentMediaItem?.takeIf { MediaItems.videoId(it) != null && playingOn.value == null }
        val items = try {
            getApplication<Application>().dielify.endless.batch(listOfNotNull(seed?.let(MediaItems::videoId)), emptyList())
        } catch (e: ApiError) { messages.tryEmit(e.message ?: "Couldn't reach your PC"); return@launch }
        if (items.isEmpty()) { messages.tryEmit("Couldn't find new songs right now"); return@launch }
        val media = items.map(MediaItems::fromItem)
        c.shuffleModeEnabled = false
        if (seed != null) {  // keep the song playing now, then the new ones
            val pos = c.currentPosition
            c.setMediaItems(listOf(seed) + media, 0, pos)
        } else c.setMediaItems(media, 0, 0L)
        getApplication<Application>().dielify.endless.started(media, seed)
        c.prepare()
        c.play()
        messages.tryEmit("Never-ending discovery: thumbs down removes a song for good")
    }

    /** Song radio / artist radio: plays now, then keeps going with songs like it. */
    fun startRadio(source: com.dielify.app.net.RadioIn, label: String, first: MediaItem? = null) = viewModelScope.launch {
        val c = controller ?: return@launch
        messages.tryEmit("Starting $label…")
        val items = try { server.radio(source) } catch (e: ApiError) { messages.tryEmit(e.message ?: "Couldn't reach your PC"); return@launch }
        val media = listOfNotNull(first) + items.map(MediaItems::fromItem).filter { it.mediaId != first?.mediaId }
        if (media.isEmpty()) { messages.tryEmit("Couldn't find songs for this radio right now"); return@launch }
        c.shuffleModeEnabled = false
        c.setMediaItems(media, 0, 0L)
        getApplication<Application>().dielify.endless.started(media, null, asRadio = true)
        c.prepare()
        c.play()
    }

    /** Radio of the song playing now (Now playing). */
    fun radioFromCurrent() {
        val m = controller?.currentMediaItem ?: return
        val vid = MediaItems.videoId(m) ?: return run { messages.tryEmit("No radio for this song (it isn't from YouTube Music)") }
        songRadio(vid, m.mediaMetadata.title?.toString() ?: "this song", m)
    }

    // --- Jam: one shared queue for the household --------------------------------------------------


    private fun jamDone(j: com.dielify.app.net.Jam?, what: String) {
        _jam.value = j
        if (j != null && j.leftOut.isNotEmpty()) messages.tryEmit("Not added: " + j.leftOut.joinToString("; "))
        else if (what.isNotEmpty()) messages.tryEmit(what)
    }

    private fun jamCall(what: String, block: suspend () -> com.dielify.app.net.Jam?) = viewModelScope.launch {
        try { jamDone(block(), what) } catch (e: ApiError) { messages.tryEmit(e.message ?: "Couldn't reach the Jam") }
    }

    /** Host a Jam on this phone, starting with the song playing now. */
    fun startJam() = jamCall("Jam started: others can add songs now") {
        val c = controller
        val keep = c?.currentMediaItem?.let { m ->
            MediaItems.videoId(m)?.let { v -> com.dielify.app.net.JamSongIn(id = v, title = m.mediaMetadata.title?.toString(),
                artists = listOfNotNull(m.mediaMetadata.artist?.toString())) }
        }
        val j = server.startJam(com.dielify.app.net.JamStart(jamDeviceName(), listOfNotNull(keep)))
        getApplication<Application>().dielify.jamHost.begin(j)
        j
    }

    /** The name others see for the device playing the Jam: a TV's own name ("Shed TV"), else the phone model. */
    private fun jamDeviceName(): String {
        val ctx = getApplication<Application>()
        val tv = ctx.packageManager.hasSystemFeature(android.content.pm.PackageManager.FEATURE_LEANBACK)
        return (if (tv) android.provider.Settings.Global.getString(ctx.contentResolver, android.provider.Settings.Global.DEVICE_NAME) else null)
            ?.takeIf { it.isNotBlank() } ?: android.os.Build.MODEL
    }

    fun joinJam() = jamCall("You're in the Jam") { server.joinJam() }

    fun leaveJam(host: Boolean) = jamCall(if (host) "Jam ended" else "You left the Jam") {
        if (host) { server.endJam(); getApplication<Application>().dielify.jamHost.stop() } else server.leaveJam()
        null
    }

    fun removeFromJam(id: Long) = jamCall("") { server.removeFromJam(id) }

    fun addToJam(items: List<com.dielify.app.net.Item>) = jamCall("Added to the Jam") {
        server.addToJam(items.filter { it.isSong }.map { com.dielify.app.net.JamSongIn(id = it.id, title = it.title, artists = it.artists, album = it.album) })
    }

    fun addTracksToJam(tracks: List<Track>) = jamCall("Added to the Jam") {
        server.addToJam(tracks.mapNotNull { t -> t.videoId?.let { com.dielify.app.net.JamSongIn(id = it, title = t.title, artists = listOf(t.artist), album = t.album) } })
    }

    fun playlistsChanged() { playlistsVersion.value++ }

    /** Leave a song or playlist out of your taste (or count it again). */
    fun setTaste(kind: String, key: String, name: String, out: Boolean) = viewModelScope.launch {
        try {
            getApplication<Application>().dielify.taste.set(kind, key, name, out)
            messages.tryEmit(if (out) "\u201c$name\u201d won't shape your recommendations" else "\u201c$name\u201d counts in your taste again")
        } catch (e: ApiError) {
            messages.tryEmit(e.message ?: "Couldn't change that")
        }
    }

    fun songRadio(videoId: String, title: String, first: MediaItem? = null) =
        startRadio(com.dielify.app.net.RadioIn(videoId = videoId), "radio: $title", first)

    /** Bumped when songs leave the library, so open library lists load again. */
    val libraryChanged = MutableStateFlow(0)

    fun removeTracks(ids: List<Long>, albumId: Long? = null) = viewModelScope.launch {
        try {
            var removed = 0
            var deleted = 0
            if (albumId != null) server.removeAlbum(albumId).let { removed += it.removed; deleted += it.deleted }
            else ids.forEach { id -> server.removeTrack(id).let { removed += it.removed; deleted += it.deleted } }
            libraryChanged.value++
            messages.tryEmit("Removed $removed ${if (removed == 1) "song" else "songs"} from your library" +
                if (deleted < removed) " (kept on the PC for others in your household)" else "")
            if (albumId != null) back()
        } catch (e: ApiError) {
            messages.tryEmit(e.message ?: "Couldn't remove it")
        }
    }

    // --- Up next (the queue) ---------------------------------------------------------------------

    private fun entry(c: MediaController, i: Int): QueueEntry {
        val m = c.getMediaItemAt(i)
        return QueueEntry(i, m.mediaMetadata.title?.toString() ?: "", m.mediaMetadata.artist?.toString() ?: "",
            m.mediaMetadata.artworkUri?.toString())
    }

    /** Indexes of the songs after the current one, in the order they'll play. */
    private fun comingOrder(c: MediaController, limit: Int = 1000): List<Int> {
        val tl = c.currentTimeline
        if (tl.isEmpty) return emptyList()
        val out = mutableListOf<Int>()
        var i = tl.getNextWindowIndex(c.currentMediaItemIndex, Player.REPEAT_MODE_OFF, c.shuffleModeEnabled)
        while (i != androidx.media3.common.C.INDEX_UNSET && out.size < limit) {
            out += i
            i = tl.getNextWindowIndex(i, Player.REPEAT_MODE_OFF, c.shuffleModeEnabled)
        }
        return out
    }

    private fun refreshUpNext() {
        val c = controller ?: return
        if (c.mediaItemCount == 0) { _upNext.value = UpNext(); return }
        _upNext.value = UpNext(entry(c, c.currentMediaItemIndex), comingOrder(c).map { entry(c, it) }, c.shuffleModeEnabled)
    }

    /**
     * Before changing the order while shuffled: lay the list out in the shuffled order and
     * turn shuffle off, so "Play next" really plays next. Returns where each song moved to.
     */
    private fun flattenShuffle(c: MediaController): IntArray {
        val n = c.mediaItemCount
        val moved = IntArray(n) { it }
        if (!c.shuffleModeEnabled || n < 2) return moved
        val tl = c.currentTimeline
        val order = mutableListOf<Int>()
        var i = tl.getFirstWindowIndex(true)
        while (i != androidx.media3.common.C.INDEX_UNSET && order.size < n) { order += i; i = tl.getNextWindowIndex(i, Player.REPEAT_MODE_OFF, true) }
        c.shuffleModeEnabled = false
        val now = (0 until n).toMutableList()  // now[k] = which original song is at k
        order.forEachIndexed { k, want ->
            val from = now.indexOf(want)
            if (from != k) { c.moveMediaItem(from, k); now.add(k, now.removeAt(from)) }
        }
        now.forEachIndexed { k, orig -> moved[orig] = k }
        messages.tryEmit("Shuffle is off now: the shuffled order is kept, so your changes stick")
        return moved
    }

    fun queueJump(index: Int) = controller?.run { seekTo(index, 0); play() }
    fun queueRemove(index: Int) = controller?.removeMediaItem(index)

    fun queuePlayNext(index: Int) {
        val c = controller ?: return
        val i = flattenShuffle(c)[index]
        val cur = c.currentMediaItemIndex
        if (i == cur) return
        c.moveMediaItem(i, if (i > cur) cur + 1 else cur)
    }

    /** Drag in Up next: move the song at position [from] of the coming songs to [to]. */
    fun queueMove(from: Int, to: Int) {
        val c = controller ?: return
        if (from == to) return
        flattenShuffle(c)
        val base = c.currentMediaItemIndex + 1
        val last = c.mediaItemCount - 1
        val a = (base + from).coerceIn(base, last)
        val b = (base + to).coerceIn(base, last)
        if (a != b) c.moveMediaItem(a, b)
    }

    fun queueClear() {
        val c = controller ?: return
        flattenShuffle(c)
        val cur = c.currentMediaItemIndex
        if (cur + 1 < c.mediaItemCount) c.removeMediaItems(cur + 1, c.mediaItemCount)
    }

    /** Play next / Add to queue. With nothing playing, plays them. */
    private fun addToQueue(items: List<MediaItem>, next: Boolean) {
        val c = controller ?: return
        if (items.isEmpty()) return
        if (c.mediaItemCount == 0) { c.setMediaItems(items, 0, 0L); c.prepare(); c.play(); return }
        flattenShuffle(c)
        c.addMediaItems(if (next) c.currentMediaItemIndex + 1 else c.mediaItemCount, items)
        getApplication<Application>().dielify.endless.allow(items)
        val what = if (items.size == 1) "\"${items[0].mediaMetadata.title}\"" else "${items.size} songs"
        messages.tryEmit(if (next) "$what will play next" else "Added $what to the queue")
    }

    // --- podcasts (1.1) ---
    /** Play episodes from this one on, where you stopped it last time (on any device). */
    fun playEpisodes(list: List<Pair<com.dielify.app.net.PodEpisode, com.dielify.app.net.PodShow>>, index: Int) {
        val c = controller ?: return
        if (list.isEmpty()) return
        val e = list[index].first
        c.shuffleModeEnabled = false
        val start = if (e.played) 0L else (e.positionS * 1000).toLong()
        c.setMediaItems(list.map { (ep, sh) -> MediaItems.fromEpisode(ep, sh) }, index, start)
        c.prepare()
        c.play()
    }

    /** Live radio: plays [list] from [index] (Next / Previous move between these stations). */
    fun playStations(list: List<com.dielify.app.net.Station>, index: Int) {
        val c = controller ?: return
        if (list.isEmpty()) return
        c.shuffleModeEnabled = false
        c.setMediaItems(list.map(MediaItems::fromStation), index.coerceIn(0, list.lastIndex), 0L)
        c.prepare()
        c.play()
    }

    /** Heart / un-heart a station; the new state comes back (null = couldn't). */
    suspend fun setStationFavourite(st: com.dielify.app.net.Station, on: Boolean): Boolean? = try {
        server.setStationFavourite(st.id, on)
        messages.tryEmit(if (on) "${st.name}: in your stations" else "${st.name}: taken out of your stations")
        on
    } catch (e: Exception) {
        messages.tryEmit(e.message ?: "Couldn't change it"); null
    }

    /** The song on air: found on YouTube Music and downloaded on the PC. */
    fun saveOnAir() {
        val id = _player.value.stationId ?: return
        viewModelScope.launch {
            val msg = runCatching { server.saveOnAir(id).message }.getOrElse { it.message ?: "Couldn't save it" }
            messages.tryEmit(msg)
        }
    }

    fun queueEpisode(e: com.dielify.app.net.PodEpisode, show: com.dielify.app.net.PodShow, next: Boolean) =
        addToQueue(listOf(MediaItems.fromEpisode(e, show)), next)

    /** Skip back / forward in what's playing (podcasts: 15 back, 30 forward). */
    fun skipBy(seconds: Int) {
        val c = controller ?: return
        val target = (c.currentPosition + seconds * 1000L).coerceAtLeast(0)
        c.seekTo(if (c.duration > 0) target.coerceAtMost(c.duration - 500) else target)
    }

    fun queueItems(items: List<Item>, next: Boolean) = addToQueue(items.filter { it.isSong }.map(MediaItems::fromItem), next)
    fun queueTracks(tracks: List<Track>, next: Boolean) = addToQueue(tracks.map(MediaItems::fromTrack), next)

    fun playItems(queue: List<Item>, first: Item) {
        val c = controller ?: return
        val songs = queue.filter { it.isSong }.ifEmpty { listOf(first) }
        val start = songs.indexOfFirst { it.type == first.type && it.id == first.id }.coerceAtLeast(0)
        c.shuffleModeEnabled = false
        c.setMediaItems(songs.map(MediaItems::fromItem), start, 0L)
        c.prepare()
        c.play()
        if (first.libraryTrackId == null) messages.tryEmit("Playing \"${first.title}\", and saving it on your PC")
    }

    // --- playlists --------------------------------------------------------------------------

    /** Songs waiting for the "Add to playlist" picker (shown over any screen). */
    val addToPlaylist = MutableStateFlow<List<SongIn>?>(null)

    /** A Spotify / YouTube link to make a playlist from (shared to Dielify, or typed): shows ImportLinkDialog. */
    val importLink = MutableStateFlow<String?>(null)

    /** Bumped when playlists change, so open lists reload. */
    val playlistsVersion = MutableStateFlow(0)

    fun pickPlaylistFor(items: List<Item>) {
        addToPlaylist.value = items.filter { it.isSong }.map {
            SongIn(it.id, if (it.type == "video") "video" else "song", it.title, it.artists, it.album, it.durationS, it.thumbnail)
        }.ifEmpty { null }
    }

    /** The song playing now (library or YouTube), for "Add to playlist" on Now playing. */
    fun pickPlaylistForCurrent() {
        val c = controller ?: return
        if (MediaItems.isRadio(c.currentMediaItem)) { messages.tryEmit("Radio stations can't go in playlists: heart them instead"); return }
        if (MediaItems.isSpoken(c.currentMediaItem)) { messages.tryEmit("Podcasts and audiobooks can't go in playlists"); return }
        val m = c.mediaMetadata
        val vid = MediaItems.videoId(c.currentMediaItem)
        if (vid == null) { messages.tryEmit("Only songs from YouTube Music can go in this playlist"); return }
        addToPlaylist.value = listOf(SongIn(vid, "song", m.title?.toString() ?: vid,
            listOfNotNull(m.artist?.toString()), m.albumTitle?.toString(), m.durationMs?.let { (it / 1000).toInt() }))
    }

    private fun playlistJob(done: String?, block: suspend () -> Unit) = viewModelScope.launch {
        try {
            block()
            done?.let { messages.tryEmit(it) }
            playlistsVersion.value++
        } catch (e: ApiError) {
            if (e.code == 401) tokenRejected()
            messages.tryEmit(e.message ?: "Couldn't change the playlist")
        }
    }

    fun addSongsTo(p: PlaylistSummary, songs: List<SongIn>) = playlistJob(
        if (songs.size == 1) "Added to ${p.name}" else "${songs.size} songs added to ${p.name}",
    ) { server.addToPlaylist(p.id, songs) }

    fun newPlaylistWith(name: String, onYoutube: Boolean, songs: List<SongIn>) = playlistJob("Created \"$name\"") {
        val d = server.createPlaylist(name, onYoutube)
        if (songs.isNotEmpty()) server.addToPlaylist(d.playlist.id, songs)
    }

    fun importPlaylist(item: Item) = playlistJob("Syncing \"${item.title}\": its songs will download to your PC") {
        server.importPlaylist(item.id)
    }

    fun removeEntry(p: PlaylistSummary, entry: PlaylistEntry) = playlistJob("Removed from ${p.name}") {
        server.removeFromPlaylist(p.id, entry.entryId, onYoutube = p.ytId != null)
    }

    fun renamePlaylist(p: PlaylistSummary, name: String) = playlistJob("Renamed") { server.renamePlaylist(p.id, name) }

    fun deletePlaylist(p: PlaylistSummary, onYoutube: Boolean) = playlistJob(
        if (onYoutube) "Deleted here and on YouTube Music" else "Deleted from Dielify",
    ) {
        server.deletePlaylist(p.id, onYoutube)
        back()
    }

    fun syncPlaylist(p: PlaylistSummary) = playlistJob("Synced") { server.syncPlaylist(p.id) }

    /** Set by "artist" taps so the Search tab opens with that name filled in. */
    val searchRequest = MutableStateFlow<String?>(null)

    /** Single songs download next by default (you usually want to hear them now);
     *  whole albums/playlists join the back of the line unless `next` is set. */
    fun download(item: Item, next: Boolean = item.isSong) = viewModelScope.launch {
        try {
            val jobs = server.requestDownload(item, next).downloads
            val already = jobs.count { it.status == "done" }
            val queued = jobs.size - already
            messages.tryEmit(
                when {
                    queued == 0 -> "Already in your library"
                    item.isSong -> "Downloading \"${item.title}\" on the PC" + if (next) " (next in line)" else ""
                    else -> "$queued ${if (queued == 1) "song" else "songs"} added to downloads" +
                        if (already > 0) " ($already already in your library)" else ""
                }
            )
            refreshDownloadCount()
        } catch (e: ApiError) {
            if (e.code == 401) tokenRejected()
            messages.tryEmit(e.message ?: "Couldn't start the download")
        }
    }

    /** Play downloaded songs by library id, starting with the first. */
    fun playLibrary(trackIds: List<Long>, startIndex: Int = 0) = viewModelScope.launch {
        try {
            val tracks = coroutineScope { trackIds.map { async { server.track(it) } }.awaitAll() }
            play(tracks, startIndex)
        } catch (e: ApiError) {
            messages.tryEmit(e.message ?: "Couldn't play that")
        }
    }

    // --- saving on the phone ------------------------------------------------------------------

    fun saveToPhone(tracks: List<Track>) {
        val todo = tracks.filter { it.id !in savedSongs.value }
        saved.save(todo)
        messages.tryEmit(if (todo.isEmpty()) "Already on this phone"
            else "Saving ${todo.size} ${if (todo.size == 1) "song" else "songs"} on this phone")
    }

    /** Save downloaded songs (by library id) on the phone, e.g. the downloaded part of a playlist. */
    fun saveLibraryToPhone(trackIds: List<Long>) = viewModelScope.launch {
        try {
            val tracks = coroutineScope { trackIds.map { async { server.track(it) } }.awaitAll() }
            saveToPhone(tracks)
        } catch (e: ApiError) {
            messages.tryEmit(e.message ?: "Couldn't save them")
        }
    }

    fun removeFromPhone(ids: Collection<Long>) {
        saved.remove(ids)
        messages.tryEmit("Removed from this phone")
    }

    suspend fun refreshDownloadCount() {
        runCatching { server.activeDownloads() }.onSuccess { _activeDownloads.value = it.activeTotal ?: 0 }
        if (System.currentTimeMillis() - noticesCheckedAt > 60_000) refreshNotices()
    }

    /** Unread notifications (the bell's dot in the top bar). */
    val unreadNotices = MutableStateFlow(0)
    private var noticesCheckedAt = 0L

    suspend fun refreshNotices() {
        noticesCheckedAt = System.currentTimeMillis()
        runCatching { server.notifications() }.onSuccess { unreadNotices.value = it.unread }
    }

    fun setDownloadCount(n: Int) {
        _activeDownloads.value = n
    }

    // --- account -----------------------------------------------------------------------------

    fun signedIn(account: Account) {
        _account.value = account
        _stack.value = listOf(Screen.Library)
    }

    fun signOut() = viewModelScope.launch {
        com.dielify.app.playback.ReachableService.stepAside(getApplication())   // nothing to stay reachable for
        controller?.run { stop(); clearMediaItems() }
        server.signOut()
        _account.value = null
    }

    /** The PC refused this phone's token (removed in Dielify's settings): sign in again. */
    fun tokenRejected() = viewModelScope.launch {
        server.signOut()
        _account.value = null
    }

    // --- playback ---------------------------------------------------------------------------

    fun play(tracks: List<Track>, startIndex: Int = 0, shuffle: Boolean = false) {
        val c = controller ?: return
        val items: List<MediaItem> = tracks.map(MediaItems::fromTrack)
        c.shuffleModeEnabled = shuffle
        c.setMediaItems(items, if (shuffle) (tracks.indices).random() else startIndex, 0L)
        c.prepare()
        c.play()
    }

    fun togglePlay() {
        val c = controller ?: return
        if (c.playerError != null) { c.prepare(); c.play(); return }
        if (c.isPlaying) c.pause() else c.play()
    }

    /** Next / Previous: songs and episodes move on; in an audiobook they move by chapter (like the PC). */
    fun next() {
        val c = controller ?: return
        val item = c.currentMediaItem
        if (MediaItems.isBook(item)) {
            val g = bookPosition() ?: return
            val nxt = MediaItems.chapters(item).firstOrNull { it.startS > g + 0.5 }
            if (nxt != null) { seekInBook(nxt.startS); return }
            // the last chapter: the next book (series / collection), or nothing
            val id = MediaItems.bookId(item)
            val j = (c.currentMediaItemIndex + 1 until c.mediaItemCount).firstOrNull { MediaItems.bookId(c.getMediaItemAt(it)) != id }
            if (j != null) c.seekTo(j, 0)
            return
        }
        c.seekToNextMediaItem()
    }

    fun previous() {
        val c = controller ?: return
        val item = c.currentMediaItem
        if (MediaItems.isBook(item)) {
            val g = bookPosition() ?: return
            val ch = MediaItems.chapters(item)
            val i = ch.indexOfLast { it.startS <= g + 0.25 }.coerceAtLeast(0)
            val target = when {
                ch.isEmpty() -> 0.0
                g - ch[i].startS > 3 -> ch[i].startS
                else -> ch.getOrNull(i - 1)?.startS ?: 0.0
            }
            seekInBook(target)
            return
        }
        c.seekToPrevious()
    }

    fun seekTo(ms: Long) = controller?.seekTo(ms)

    // --- audiobooks (1.2 step 3) ---
    /** For screens without their own coroutine scope (the TV's buttons). */
    fun viewModelScopeLaunch(block: suspend () -> Unit) = viewModelScope.launch { block() }

    /** Now playing / a book page asked for a bookmark at the place playing (BookmarkDialog shows it). */
    val askBookmark = MutableStateFlow(false)

    fun playBookById(id: String, fromS: Double? = null) = viewModelScope.launch {
        val page = runCatching { server.book(id) }.getOrNull() ?: com.dielify.app.saved.BookStore.page(id)
        if (page == null) messages.tryEmit("Couldn't reach your PC") else playBook(page, fromS)
    }

    /** Your place in the book playing (seconds into the whole book), or null when no book plays. */
    fun bookPosition(): Double? {
        val c = controller ?: return null
        val item = c.currentMediaItem?.takeIf(MediaItems::isBook) ?: return null
        return MediaItems.bookOffset(item) + c.currentPosition / 1000.0
    }

    /** Jump to a place in the book playing (seconds into the whole book): the right file, the right spot. */
    fun seekInBook(g: Double) {
        val c = controller ?: return
        val id = MediaItems.bookId(c.currentMediaItem) ?: return
        val j = (0 until c.mediaItemCount).lastOrNull { k ->
            val it = c.getMediaItemAt(k)
            MediaItems.bookId(it) == id && MediaItems.bookOffset(it) <= g + 0.01
        } ?: return
        c.seekTo(j, ((g - MediaItems.bookOffset(c.getMediaItemAt(j))) * 1000).toLong().coerceAtLeast(0))
    }

    /** Play a book from your place (or [fromS] seconds into it); [more] books follow (a series or a collection). */
    fun playBook(p: com.dielify.app.net.BookPage, fromS: Double? = null, more: List<com.dielify.app.net.BookPage> = emptyList()) {
        val c = controller ?: return
        val items = MediaItems.fromBook(p)
        if (items.isEmpty()) { messages.tryEmit("This book has no files on the PC: rescan the audiobooks folder"); return }
        val at = fromS ?: if (p.book.finished) 0.0 else p.book.positionS
        val idx = p.files.indexOfLast { it.startS <= at + 0.01 }.coerceAtLeast(0)
        val ms = ((at - p.files[idx].startS) * 1000).toLong().coerceAtLeast(0)
        c.shuffleModeEnabled = false   // a book never shuffles
        c.setMediaItems(items + more.flatMap(MediaItems::fromBook), idx, ms)
        c.prepare()
        c.play()
    }

    /** Play books one after another (Play series / Play collection) from the first one you haven't finished. */
    fun playBooks(ids: List<String>, label: String, startId: String? = null) = viewModelScope.launch {
        val pages = runCatching { ids.map { server.book(it) } }.getOrElse {
            messages.tryEmit(it.message ?: "Couldn't load the books"); return@launch
        }
        val start = pages.indexOfFirst { it.book.id == startId }.takeIf { it >= 0 }
            ?: upTo(pages.map { it.book }).takeIf { it >= 0 } ?: 0
        val rest = pages.drop(start)
        if (rest.isEmpty()) return@launch
        playBook(rest.first(), more = rest.drop(1).map { p -> p.copy(book = p.book.copy(positionS = 0.0)) })
        messages.tryEmit("Playing $label")
    }

    fun bookmarkHere(note: String) = viewModelScope.launch {
        val id = MediaItems.bookId(controller?.currentMediaItem) ?: return@launch
        val at = bookPosition() ?: return@launch
        runCatching { server.addBookmark(id, Math.round(at * 10) / 10.0, note) }
            .onSuccess { messages.tryEmit("Bookmarked at ${formatDuration(at.toLong())}") }
            .onFailure { messages.tryEmit(it.message ?: "Couldn't add the bookmark") }
    }
    fun toggleShuffle() = controller?.let { it.shuffleModeEnabled = !it.shuffleModeEnabled }
    fun cycleRepeat() = controller?.let {
        it.repeatMode = when (it.repeatMode) {
            Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL
            Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE
            else -> Player.REPEAT_MODE_OFF
        }
    }

    override fun onCleared() {
        controller?.release()
        controller = null
    }
}
