package io.github.k1tsune12.kitsunepixel

import android.content.Context
import android.os.PowerManager

/** Keeps the processor on with the screen off, only while something needs its timing (android_core.needs_awake). */
object Awake {
    private var lock: PowerManager.WakeLock? = null
    private var short: PowerManager.WakeLock? = null

    private fun make(context: Context, name: String) = context.applicationContext
        .getSystemService(PowerManager::class.java)
        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "KitsunePixel:$name")
        .apply { setReferenceCounted(false) }

    @Synchronized
    fun hold(context: Context, on: Boolean) {
        val lock = lock ?: make(context, "core").also { lock = it }
        if (on && !lock.isHeld) lock.acquire() else if (!on && lock.isHeld) lock.release()
    }

    /** A few seconds for the core to see what just happened (the display went away). */
    @Synchronized
    fun nudge(context: Context) {
        val short = short ?: make(context, "nudge").also { short = it }
        short.acquire(5_000)
    }
}
