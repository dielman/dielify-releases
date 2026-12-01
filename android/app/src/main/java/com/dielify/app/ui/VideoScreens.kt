package com.dielify.app.ui

import android.net.Uri
import android.view.SurfaceView
import androidx.annotation.OptIn
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Forward10
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Replay10
import androidx.compose.material.icons.filled.SkipNext
import androidx.compose.material.icons.filled.SkipPrevious
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.VideoSize
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.MergingMediaSource
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import com.dielify.app.net.Server
import com.dielify.app.net.VideoRef
import kotlinx.coroutines.delay

/**
 * A music video (1 Dec 2026: streamed through the PC, never saved). Its own player, apart from the music: the music
 * pauses while it plays. The picture and the sound come from the PC separately and play together (seeking works).
 * Phone: tap shows the controls. TV: OK = play / pause, left / right = 10 s, up / down = the controls, Back = close.
 */
@OptIn(UnstableApi::class)
@Composable
fun VideoPlayer(vm: AppViewModel, queue: List<VideoRef>, start: Int, tv: Boolean, onClose: () -> Unit) {
    val context = LocalContext.current
    var index by remember { mutableIntStateOf(start.coerceIn(0, (queue.size - 1).coerceAtLeast(0))) }
    val ref = queue.getOrNull(index) ?: run { onClose(); return }
    var error by remember { mutableStateOf<String?>(null) }
    var aspect by remember { mutableFloatStateOf(16f / 9f) }
    var playing by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var position by remember { mutableLongStateOf(0L) }
    var duration by remember { mutableLongStateOf(0L) }
    var controls by remember { mutableStateOf(true) }
    var touched by remember { mutableLongStateOf(System.currentTimeMillis()) }
    fun poke() { controls = true; touched = System.currentTimeMillis() }

    val sources = remember {
        ResolvingDataSource.Factory(OkHttpDataSource.Factory(vm.server.http)) { spec -> spec.withUri(vm.server.resolveMedia(spec.uri)) }
    }
    // A picture the device's own (hardware) decoder can't handle is tried again with Android's software decoder, once
    // (some TVs; emulators): softwareOnly switches the decoder list over.
    val softwareOnly = remember { java.util.concurrent.atomic.AtomicBoolean(false) }
    var retried by remember { mutableStateOf(false) }
    val player = remember {
        val selector = androidx.media3.exoplayer.mediacodec.MediaCodecSelector { mime, secure, tunneling ->
            val all = androidx.media3.exoplayer.mediacodec.MediaCodecUtil.getDecoderInfos(mime, secure, tunneling)
            if (softwareOnly.get() && mime.startsWith("video/")) all.filter { !it.hardwareAccelerated }.ifEmpty { all } else all
        }
        val renderers = androidx.media3.exoplayer.DefaultRenderersFactory(context)
            .setEnableDecoderFallback(true).setMediaCodecSelector(selector)
        ExoPlayer.Builder(context, renderers).build().also { p ->
            p.addListener(object : Player.Listener {
                override fun onVideoSizeChanged(v: VideoSize) {
                    if (v.width > 0 && v.height > 0) aspect = v.width * v.pixelWidthHeightRatio / v.height
                }
                override fun onIsPlayingChanged(isPlaying: Boolean) { playing = isPlaying }
                override fun onPlaybackStateChanged(state: Int) {
                    loading = state == Player.STATE_BUFFERING
                    if (state == Player.STATE_ENDED && index < queue.lastIndex) index++   // the next video
                }
                override fun onPlayerError(e: PlaybackException) {
                    val decoder = e.errorCode == PlaybackException.ERROR_CODE_DECODING_FAILED ||
                        e.errorCode == PlaybackException.ERROR_CODE_DECODER_INIT_FAILED
                    if (decoder && !retried) {   // once more, with the software decoder, from the same place
                        retried = true; softwareOnly.set(true)
                        p.prepare(); p.play(); return
                    }
                    error = "Can't play this video: ${e.errorCodeName}"
                }
            })
        }
    }
    DisposableEffect(Unit) {
        vm.controller?.pause()   // the music waits while a video plays
        onDispose { player.release() }
    }
    val view = LocalView.current
    DisposableEffect(Unit) { view.keepScreenOn = true; onDispose { view.keepScreenOn = false } }

    LaunchedEffect(index) {
        error = null; loading = true; position = 0; duration = 0
        // a song in the list: its official video (none: on to the next)
        val id = if (!ref.song) ref.id else runCatching { vm.server.videoFor(ref.id, ref.title, ref.artist, ref.durationS).video?.id }.getOrNull()
        if (id == null) {
            if (index < queue.lastIndex) { vm.messages.tryEmit("No music video for “${ref.title}”: on to the next"); index++ }
            else { error = "No music video for “${ref.title}”"; loading = false }
            return@LaunchedEffect
        }
        val info = runCatching { vm.server.videoInfo(id) }.getOrElse { error = it.message ?: "Couldn't get this video"; loading = false; return@LaunchedEffect }
        if (info.width != null && info.height != null && info.height > 0) aspect = info.width.toFloat() / info.height
        fun part(path: String) = ProgressiveMediaSource.Factory(sources)
            .createMediaSource(MediaItem.fromUri(Uri.parse("${Server.MEDIA_SCHEME}://server$path")))
        player.setMediaSource(MergingMediaSource(part(info.pictureUrl), part(info.soundUrl)))
        player.prepare()
        player.play()
    }
    LaunchedEffect(Unit) {
        while (true) {
            position = player.currentPosition
            duration = player.duration.takeIf { it > 0 } ?: 0L
            if (playing && System.currentTimeMillis() - touched > 4_000) controls = false
            delay(500)
        }
    }
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
    fun seekBy(ms: Long) { player.seekTo((player.currentPosition + ms).coerceIn(0, (player.duration.takeIf { it > 0 } ?: Long.MAX_VALUE))); poke() }

    Box(
        Modifier.fillMaxSize().background(Color.Black)
            .focusRequester(focus).focusable()
            .onKeyEvent { e ->
                if (e.type != KeyEventType.KeyDown) return@onKeyEvent false
                when (e.key) {
                    Key.DirectionCenter, Key.Enter, Key.MediaPlayPause, Key.Spacebar -> {
                        if (player.isPlaying) player.pause() else player.play(); poke(); true
                    }
                    Key.DirectionLeft, Key.MediaRewind -> { seekBy(-10_000); true }
                    Key.DirectionRight, Key.MediaFastForward -> { seekBy(10_000); true }
                    Key.DirectionUp, Key.DirectionDown -> { poke(); true }
                    Key.MediaNext -> { if (index < queue.lastIndex) index++; true }
                    Key.MediaPrevious -> { if (index > 0) index--; true }
                    else -> false
                }
            }
            .clickable(remember { MutableInteractionSource() }, indication = null) { if (controls) controls = false else poke() },
        contentAlignment = Alignment.Center,
    ) {
        AndroidView(factory = { ctx -> SurfaceView(ctx).also { player.setVideoSurfaceView(it) } },
            modifier = Modifier.aspectRatio(aspect, matchHeightConstraintsFirst = aspect < 1.7f))
        if (loading && error == null) CircularProgressIndicator(color = Color.White)
        error?.let { Text(it, color = Color.White, modifier = Modifier.padding(32.dp)) }
        if (controls || error != null || !playing) {
            Column(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.35f)).padding(if (tv) 32.dp else 16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (!tv) IconButton(onClick = onClose) { Icon(Icons.Filled.Close, "Close", tint = Color.White) }
                    Column(Modifier.weight(1f).padding(start = 8.dp)) {
                        Text(ref.title, color = Color.White, style = MaterialTheme.typography.titleLarge, maxLines = 1,
                            overflow = TextOverflow.Ellipsis)
                        ref.artist?.let { Text(it, color = Color.White.copy(alpha = 0.8f), maxLines = 1) }
                    }
                    if (queue.size > 1) Text("${index + 1} of ${queue.size}", color = Color.White.copy(alpha = 0.7f))
                }
                Spacer(Modifier.weight(1f))
                // the place in the video
                Box(Modifier.fillMaxWidth().padding(vertical = 8.dp).size(height = 4.dp, width = 1.dp)
                    .background(Color.White.copy(alpha = 0.3f))) {
                    val frac = if (duration > 0) (position.toFloat() / duration).coerceIn(0f, 1f) else 0f
                    Box(Modifier.fillMaxWidth(frac).size(height = 4.dp, width = 1.dp).background(Accent))
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("${formatDuration(position / 1000).ifEmpty { "0:00" }} / ${formatDuration(duration / 1000)}",
                        color = Color.White.copy(alpha = 0.8f), modifier = Modifier.weight(1f))
                    if (!tv) {
                        IconButton(onClick = { if (index > 0) index-- }, enabled = index > 0) { Icon(Icons.Filled.SkipPrevious, "Previous video", tint = Color.White) }
                        IconButton(onClick = { seekBy(-10_000) }) { Icon(Icons.Filled.Replay10, "Back 10 seconds", tint = Color.White) }
                        IconButton(onClick = { if (player.isPlaying) player.pause() else player.play(); poke() }, Modifier.size(56.dp)) {
                            Icon(if (playing) Icons.Filled.Pause else Icons.Filled.PlayArrow, if (playing) "Pause" else "Play",
                                tint = Color.White, modifier = Modifier.size(40.dp))
                        }
                        IconButton(onClick = { seekBy(10_000) }) { Icon(Icons.Filled.Forward10, "Forward 10 seconds", tint = Color.White) }
                        IconButton(onClick = { if (index < queue.lastIndex) index++ }, enabled = index < queue.lastIndex) {
                            Icon(Icons.Filled.SkipNext, "Next video", tint = Color.White)
                        }
                    } else {
                        Text(if (playing) "OK: pause  ·  ◀ ▶: 10 seconds  ·  Back: close" else "OK: play  ·  Back: close",
                            color = Color.White.copy(alpha = 0.7f))
                    }
                }
            }
        }
    }
}

/** "Watch the video" for a song: finds its official music video on the PC, then opens it (or says there's none). */
suspend fun findVideo(vm: AppViewModel, videoId: String?, title: String, artist: String?, durationS: Int?): VideoRef? {
    if (videoId == null) { vm.messages.tryEmit("Only songs from YouTube Music have videos"); return null }
    val v = runCatching { vm.server.videoFor(videoId, title, artist, durationS).video }
        .getOrElse { vm.messages.tryEmit(it.message ?: "Couldn't look for the video"); return null }
    if (v == null) vm.messages.tryEmit("No music video for “$title”")
    return v?.let { VideoRef(it.id, it.title, it.artistText.ifEmpty { artist }) }
}
