package io.github.k1tsune12.kitsunepixel

import android.app.Application
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import kotlin.concurrent.thread

class KitsuneApp : Application() {
    override fun onCreate() {
        super.onCreate()
        if (!Python.isStarted()) Python.start(AndroidPlatform(this))
    }
}

/** The Python core (app/android_core.py): started once per process, by the service. */
object Core {
    @Volatile var port = 0
        private set
    @Volatile var cookie: String? = null
        private set
    @Volatile var error: String? = null
        private set

    private var started = false
    private var ready = false
    private val waiting = mutableListOf<() -> Unit>()
    private val main = Handler(Looper.getMainLooper())

    fun start(context: Context) {
        synchronized(this) {
            if (started) return
            started = true
        }
        val app = context.applicationContext
        thread(name = "kp-core") {
            try {
                val module = Python.getInstance().getModule("app.android_core")
                val info = JSONObject(module.callAttr("start", app.filesDir.absolutePath, KpBridge(app)).toString())
                port = info.getInt("port")
                cookie = info.getString("cookie")
                Log.i(TAG, "core ready on port $port")
            } catch (e: Throwable) {
                error = e.toString()
                Log.e(TAG, "core failed to start", e)
            }
            val callbacks = synchronized(this) {
                ready = true
                waiting.toList().also { waiting.clear() }
            }
            callbacks.forEach { main.post(it) }
        }
    }

    /** Runs on the main thread once the core is up (or failed to come up). */
    fun whenReady(callback: () -> Unit) {
        synchronized(this) {
            if (!ready) {
                waiting.add(callback)
                return
            }
        }
        main.post(callback)
    }

    /** Lets the display go. Blocks: call it off the main thread. */
    fun stop() {
        if (!Python.isStarted()) return
        try {
            Python.getInstance().getModule("app.android_core").callAttr("stop")
        } catch (e: Throwable) {
            Log.e(TAG, "core failed to stop", e)
        }
    }

    private const val TAG = "KpCore"
}
