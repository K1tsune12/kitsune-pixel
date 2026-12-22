package io.github.k1tsune12.kitsunepixel

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.Process
import android.util.Log
import kotlin.concurrent.thread

/**
 * Keeps the core alive with the phone locked: a foreground service of the connectedDevice type, with a partial wake
 * lock so the live screens keep their timing while the screen is off.
 */
class CoreService : Service() {

    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL, getString(R.string.channel_core), NotificationManager.IMPORTANCE_LOW).apply {
                setShowBadge(false)
            },
        )
        goForeground(getString(R.string.notif_starting))
        wakeLock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "KitsunePixel:core")
            .apply { setReferenceCounted(false); acquire() }
        Core.start(this)
        Core.whenReady {
            val text = Core.error?.let { "Erro: $it" } ?: getString(R.string.notif_running)
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification(text))
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            Log.i(TAG, "stop asked from the notification")
            thread(name = "kp-stop") {
                Core.stop()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                // the Python core starts once per process: a clean process for the next start
                Process.killProcess(Process.myPid())
            }
            return START_NOT_STICKY
        }
        return START_STICKY
    }

    override fun onDestroy() {
        wakeLock?.let { if (it.isHeld) it.release() }
        super.onDestroy()
    }

    private fun goForeground(text: String) {
        val notification = notification(text)
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun notification(text: String): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        val stop = PendingIntent.getService(
            this, 1, Intent(this, CoreService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notif)
            .setContentTitle(getString(R.string.notif_title))
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, getString(R.string.notif_stop), stop).build())
            .build()
    }

    companion object {
        private const val TAG = "KpService"
        private const val CHANNEL = "core"
        private const val NOTIFICATION_ID = 1
        const val ACTION_STOP = "io.github.k1tsune12.kitsunepixel.STOP"

        fun start(context: Context) {
            context.startForegroundService(Intent(context, CoreService::class.java))
        }
    }
}
