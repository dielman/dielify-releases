package com.dielify.app.playback

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.dielify.app.R
import com.dielify.app.dielify
import com.dielify.app.net.RemoteCommand
import com.dielify.app.net.RemotePlayer
import com.dielify.app.net.RemoteState
import com.dielify.app.ui.MainActivity

/**
 * "Stay reachable for your other devices" (1.0.13, Josh 1 Dec 2026): keeps the remote-control connection to the PC
 * open while nothing plays on this phone, so the PC (or another phone) can start music here at any time. Without it
 * the connection only lives while the playback service runs (playing, or soon after a pause).
 *
 * A small foreground service (type connectedDevice) with an ongoing notification, started whenever Dielify is on screen
 * and then left running. Android 17 only gives sound to an app in the background while a foreground service it started
 * WHILE ON SCREEN runs ("background audio hardening"); one Android starts after a restart or an update doesn't count, so
 * the PC can start music here only once Dielify has been opened since. The playback service holds the connection while
 * it runs; this one takes it back when it stops. Music sent here starts the playback service, which then runs the
 * command. Starting music from the background also needs battery use Unrestricted, so the setting asks for that.
 */
class ReachableService : Service() {
    private val idle = object : RemotePlayer {
        override fun state() = RemoteState(playing = false)
        override fun run(command: RemoteCommand, from: String) {
            when (command.action) {
                // only things that start music wake the player; pause / seek / volume mean nothing here
                "load", "play", "jump", "queue" -> wakePlayer(command, from)
            }
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_TURN_OFF) {
            setEnabled(this, false)
            stopSelf()
            return START_NOT_STICKY
        }
        // foreground first, always: a service started with startForegroundService that stops without it crashes the
        // app (review 1 Dec 2026: signed out with the setting on)
        try {
            val type = if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE else 0
            androidx.core.app.ServiceCompat.startForeground(this, NOTIFICATION_ID, notification(), type)
        } catch (e: Exception) {  // Android refused (e.g. started from the background without Unrestricted battery)
            Log.w(TAG, "Couldn't stay reachable: $e")
            stopSelf()
            return START_NOT_STICKY
        }
        if (!isEnabled(this) || dielify.server.account == null) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (intent?.getBooleanExtra(EXTRA_ON_SCREEN, false) == true) onScreenSince = true
        if (PlaybackService.current == null) dielify.remote.start(idle)
        return START_STICKY
    }

    private fun wakePlayer(command: RemoteCommand, from: String) {
        if (!onScreenSince) {
            // Android 17 gives no sound to an app in the background unless this service was started while Dielify was
            // on screen; it wasn't (the phone restarted, or Dielify was updated): one tap opens Dielify and plays
            Log.i(TAG, "Music sent here by $from (${command.action}): waiting for a tap (Dielify not opened since start)")
            waitingCommand = command to from
            waiting(from)
            return
        }
        Log.i(TAG, "Music sent here by $from (${command.action}): starting the player")
        startPlayer(this, command, from)
    }

    private fun waiting(from: String) {
        val nm = getSystemService(NotificationManager::class.java)
        val open = PendingIntent.getActivity(this, 2, Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        if (nm.getNotificationChannel(CHANNEL_WAITING) == null) nm.createNotificationChannel(
            NotificationChannel(CHANNEL_WAITING, "Music sent from your other devices", NotificationManager.IMPORTANCE_HIGH))
        nm.notify(WAITING_ID, NotificationCompat.Builder(this, CHANNEL_WAITING)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle("Music from $from is ready")
            .setContentText("Tap to play it here. (Android needs Dielify opened once after the phone restarts.)")
            .setContentIntent(open)
            .setAutoCancel(true)
            .setCategory(NotificationCompat.CATEGORY_TRANSPORT)
            .build())
    }

    override fun onDestroy() {
        dielify.remote.stopIf(idle)
        super.onDestroy()
    }

    private fun notification(): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Reachable for your other devices",
                NotificationManager.IMPORTANCE_MIN).apply {
                description = "Shown while your PC can start music on this phone. Turn it off in Dielify's Settings."
                setShowBadge(false)
            })
        }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val off = PendingIntent.getService(this, 1, Intent(this, ReachableService::class.java).setAction(ACTION_TURN_OFF),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle("Ready to play from your other devices")
            .setContentText("Your PC can start music on this phone")
            .setContentIntent(open)
            .addAction(0, "Turn off", off)
            .setOngoing(true)
            .setSilent(true)
            .setPriority(NotificationCompat.PRIORITY_MIN)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .build()
    }

    /** Starts it again after the phone restarts (when it's on). */
    class Boot : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) start(context)
        }
    }

    companion object {
        private const val TAG = "Reachable"
        private const val CHANNEL = "reachable"
        private const val NOTIFICATION_ID = 7341
        private const val ACTION_TURN_OFF = "com.dielify.REACHABLE_OFF"
        private const val CHANNEL_WAITING = "reachable_waiting"
        private const val WAITING_ID = 7342
        private const val EXTRA_ON_SCREEN = "on_screen"
        /** This process's service was (re)started while Dielify was on screen, so Android 17 allows sound. */
        @Volatile private var onScreenSince = false
        @Volatile private var waitingCommand: Pair<RemoteCommand, String>? = null

        /** Start the playback service; it runs [command] as soon as it's connected (RemoteClient.pending). */
        private fun startPlayer(c: Context, command: RemoteCommand, from: String) {
            val app = c.applicationContext   // not the service: it may stop while the controller connects
            app.dielify.remote.pending = command to from
            if (PlaybackService.current != null) {   // already running (and holding the connection): run it there
                app.dielify.remote.flushPending()
                return
            }
            val token = SessionToken(app, ComponentName(app, PlaybackService::class.java))
            val f = MediaController.Builder(app, token).buildAsync()
            f.addListener({
                // the playback service is up and holds the connection; let go a little later (it keeps itself running
                // while it plays)
                android.os.Handler(app.mainLooper).postDelayed({ runCatching { MediaController.releaseFuture(f) } }, 10_000)
            }, ContextCompat.getMainExecutor(app))
        }

        /** Dielify is on screen: play what another device sent while Android wouldn't let it start. */
        fun playIfWaiting(c: Context) {
            val (command, from) = waitingCommand ?: return
            waitingCommand = null
            c.getSystemService(NotificationManager::class.java).cancel(WAITING_ID)
            startPlayer(c, command, from)
        }
        private const val KEY = "stay_reachable"

        private fun prefs(c: Context) = c.getSharedPreferences("remote", Context.MODE_PRIVATE)
        fun isEnabled(c: Context) = prefs(c).getBoolean(KEY, false)
        fun setEnabled(c: Context, on: Boolean) {
            prefs(c).edit().putBoolean(KEY, on).apply()
            if (on) start(c, onScreen = true) else c.stopService(Intent(c, ReachableService::class.java))
        }

        /** Battery use is Unrestricted (Android then lets the phone start music when the PC asks). */
        fun unrestricted(c: Context) = c.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(c.packageName)

        /** Start (or keep) it when it's on. [onScreen]: Dielify is on screen now (Android 17 needs that for sound). */
        fun start(c: Context, onScreen: Boolean = false) {
            if (!isEnabled(c) || c.dielify.server.account == null) return   // nothing to stay reachable for
            try {
                ContextCompat.startForegroundService(c, Intent(c, ReachableService::class.java).putExtra(EXTRA_ON_SCREEN, onScreen))
            } catch (e: Exception) {  // started from the background without permission: next time the app opens
                Log.w(TAG, "Couldn't start: $e")
            }
        }

        /** Signed out: nothing to stay reachable for. */
        fun stepAside(c: Context) = c.stopService(Intent(c, ReachableService::class.java))
    }
}
