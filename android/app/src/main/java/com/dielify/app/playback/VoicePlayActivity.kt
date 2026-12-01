package com.dielify.app.playback

import android.app.Activity
import android.content.ComponentName
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.dielify.app.dielify
import com.dielify.app.ui.MainActivity
import com.google.common.util.concurrent.ListenableFuture

/**
 * "Hey Google, play <something> on Dielify" on the phone (MEDIA_PLAY_FROM_SEARCH). No screen of its own: it hands the
 * words to the playback service (PlaybackService.voice works out what they mean) and stays, invisible, until the music
 * plays. Android 17 only lets an app start sound while one of its screens is showing, so it doesn't leave earlier.
 */
class VoicePlayActivity : Activity() {
    private var future: ListenableFuture<MediaController>? = null
    private val handler = Handler(Looper.getMainLooper())
    private var done = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (dielify.server.account == null) {   // not signed in: show the sign-in screen instead
            startActivity(Intent(this, MainActivity::class.java))
            finish()
            return
        }
        val words = intent.getStringExtra(android.app.SearchManager.QUERY)?.trim().orEmpty()
        val extras = Bundle().apply {
            intent.extras?.let { x ->
                for (k in listOf(MediaStore.EXTRA_MEDIA_FOCUS, MediaStore.EXTRA_MEDIA_ARTIST, MediaStore.EXTRA_MEDIA_ALBUM,
                    MediaStore.EXTRA_MEDIA_TITLE, MediaStore.EXTRA_MEDIA_PLAYLIST)) x.getString(k)?.let { putString(k, it) }
            }
        }
        val item = MediaItem.Builder().setMediaId("").setRequestMetadata(
            MediaItem.RequestMetadata.Builder().setSearchQuery(words).setExtras(extras).build()
        ).build()

        val f = MediaController.Builder(this, SessionToken(this, ComponentName(this, PlaybackService::class.java))).buildAsync()
        future = f
        f.addListener({
            val c = runCatching { f.get() }.getOrNull() ?: return@addListener finishWith(null)
            c.addListener(object : Player.Listener {
                override fun onIsPlayingChanged(isPlaying: Boolean) { if (isPlaying) finishWith(null) }
                override fun onPlayerError(error: PlaybackException) { finishWith("Dielify couldn't play that") }
            })
            c.setMediaItem(item)
            c.prepare()
            c.play()
        }, ContextCompat.getMainExecutor(this))
        // looking things up on the PC can take a while; give up after 20 s
        handler.postDelayed({
            finishWith(if (words.isEmpty()) "Dielify couldn't start playing" else "Dielify couldn't find \"$words\"")
        }, 20_000)
    }

    private fun finishWith(message: String?) {
        if (done) return
        done = true
        message?.let { Toast.makeText(applicationContext, it, Toast.LENGTH_LONG).show() }
        finish()
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        future?.let { MediaController.releaseFuture(it) }   // the service keeps itself running while it plays
        super.onDestroy()
    }
}
