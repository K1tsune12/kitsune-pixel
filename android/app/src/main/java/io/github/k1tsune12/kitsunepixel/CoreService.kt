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
import android.os.Process
import android.util.Log
import kotlin.concurrent.thread

/**
 * Keeps the core alive with the phone locked: a foreground service of the connectedDevice type. The processor
 * is kept on only while a live screen needs its timing (Awake).
 */
class CoreService : Service() {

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
        running = this
        Awake.hold(this, true)  // while it starts; from then on the core says when (KpBridge.keepAwake)
        Core.start(this)
        Core.whenReady {
            Core.error?.let {
                show("Erro: $it")
                Awake.hold(this, false)
            }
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
        running = null
        Awake.hold(this, false)
        super.onDestroy()
    }

    private fun show(text: String) =
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification(text))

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
            .setOnlyAlertOnce(true)
            .addAction(Notification.Action.Builder(null, getString(R.string.notif_stop), stop).build())
            .build()
    }

    companion object {
        private const val TAG = "KpService"
        private const val CHANNEL = "core"
        private const val NOTIFICATION_ID = 1
        const val ACTION_STOP = "io.github.k1tsune12.kitsunepixel.STOP"

        @Volatile private var running: CoreService? = null

        /** What the notification says. */
        fun say(text: String) {
            running?.show(text)
        }

        fun start(context: Context) {
            context.startForegroundService(Intent(context, CoreService::class.java))
        }
    }
}
