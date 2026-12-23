package io.github.k1tsune12.kitsunepixel

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.ComponentName
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.WindowInsets
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast

/** The app's window: asks for the permissions, starts the service and shows the core's interface in a WebView. */
class MainActivity : Activity() {

    private lateinit var web: WebView
    private var loaded = false
    private var filePick: ValueCallback<Array<Uri>>? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
        web = WebView(this).apply {
            setBackgroundColor(BACKGROUND)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String?) {
                    if (loaded || url == null || !url.startsWith("http://127.0.0.1")) return
                    loaded = true
                    view.clearHistory()  // or going back from the first page lands on the loading one
                }

                /** Android ends the page's process when memory runs short; unanswered, that ends the whole app. */
                override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                    if (!isDestroyed) recreate()
                    return true
                }

                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    if (request.url.host == "127.0.0.1") return false
                    startActivity(Intent(Intent.ACTION_VIEW, request.url))
                    return true
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(
                    view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams,
                ): Boolean {
                    filePick?.onReceiveValue(null)
                    filePick = callback
                    return try {
                        // the page's own intent asks for its first type only, which was GIF: photos were left out
                        startActivityForResult(Intent(Intent.ACTION_GET_CONTENT).apply {
                            addCategory(Intent.CATEGORY_OPENABLE)
                            type = "image/*"
                            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.mode == FileChooserParams.MODE_OPEN_MULTIPLE)
                        }, PICK_FILE)
                        true
                    } catch (_: Exception) {
                        filePick = null
                        false
                    }
                }
            }
        }
        web.addJavascriptInterface(Phone(), "KPAndroid")
        // a WebView does not honor its own padding, so the frame around it keeps clear of the system bars
        val frame = FrameLayout(this).apply {
            setBackgroundColor(BACKGROUND)
            addView(web, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        }
        if (Build.VERSION.SDK_INT >= 30) {
            frame.setOnApplyWindowInsetsListener { view, insets ->
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                WindowInsets.CONSUMED
            }
        }
        setContentView(frame)
        web.loadDataWithBaseURL(null, LOADING, "text/html", "utf-8", null)
        if (askPermissions()) startCore()
    }

    private fun missingPermissions(): List<String> {
        val wanted = mutableListOf<String>()
        if (Build.VERSION.SDK_INT >= 31) {
            wanted += Manifest.permission.BLUETOOTH_SCAN
            wanted += Manifest.permission.BLUETOOTH_CONNECT
        } else {
            wanted += Manifest.permission.ACCESS_FINE_LOCATION
        }
        if (Build.VERSION.SDK_INT >= 33) wanted += Manifest.permission.POST_NOTIFICATIONS
        return wanted.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
    }

    /** True when everything is already granted. */
    private fun askPermissions(): Boolean {
        val missing = missingPermissions()
        if (missing.isEmpty()) return true
        requestPermissions(missing.toTypedArray(), ASK_PERMISSIONS)
        return false
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, results)
        if (requestCode == ASK_PERMISSIONS) startCore()
    }

    private fun startCore() {
        CoreService.start(this)
        Core.whenReady {
            val error = Core.error
            if (error != null) {
                web.loadDataWithBaseURL(null, LOADING.replace("Acordando a raposa…", "O núcleo não abriu:<br><small>${
                    android.text.Html.escapeHtml(error)}</small>"), "text/html", "utf-8", null)
                return@whenReady
            }
            val origin = "http://127.0.0.1:${Core.port}"
            CookieManager.getInstance().apply {
                setCookie(origin, "${Core.cookie}; Path=/")
                flush()
            }
            openPage("$origin/m/index.html", 6)
            askBatteryOnce()
        }
    }

    /** Once in a while, right after an install, the first load goes nowhere: it is asked for again until it is there. */
    private fun openPage(url: String, tries: Int) {
        web.loadUrl(url)
        web.postDelayed({ if (!loaded && tries > 1 && !isDestroyed) openPage(url, tries - 1) }, 4000)
    }

    /** What the interface asks of the phone: the settings pages it cannot open by itself. */
    private inner class Phone {
        @JavascriptInterface
        fun battery() = runOnUiThread {
            if (getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)) {
                Toast.makeText(this@MainActivity, R.string.battery_ok, Toast.LENGTH_SHORT).show()
            } else if (!open(batteryQuestion())) {
                open(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
            }
        }

        /** Xiaomi's list of apps allowed to start by themselves; other phones open the app's own page. */
        @JavascriptInterface
        fun autostart() = runOnUiThread {
            val xiaomi = Intent().setClassName("com.miui.securitycenter",
                "com.miui.permcenter.autostart.AutoStartManagementActivity")
            if (!open(xiaomi)) open(appPage())
        }

        /** Whether Spotify's song can be read (Android's notification access). */
        @JavascriptInterface
        fun musicAllowed(): Boolean = Music(this@MainActivity).allowed()

        /** The song on now as JSON (see Music.now), or null. */
        @JavascriptInterface
        fun song(): String? = Music(this@MainActivity).now()

        @JavascriptInterface
        fun askMusic() = runOnUiThread {
            val own = Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS).putExtra(
                Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME,
                ComponentName(this@MainActivity, MusicAccess::class.java).flattenToString())
            if (Build.VERSION.SDK_INT < 30 || !open(own)) open(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
        }

        @JavascriptInterface
        fun appSettings() = runOnUiThread { open(appPage()) }
    }

    private fun appPage() = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))

    @SuppressLint("BatteryLife")
    private fun batteryQuestion() =
        Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName"))

    private fun open(intent: Intent): Boolean = try {
        startActivity(intent)
        true
    } catch (_: Exception) {
        false
    }

    /** Android's own question to let the app run without battery limits, asked once. */
    private fun askBatteryOnce() {
        val prefs = getSharedPreferences("kp", MODE_PRIVATE)
        if (prefs.getBoolean("askedBattery", false)) return
        prefs.edit().putBoolean("askedBattery", true).apply()
        if (getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)) return
        open(batteryQuestion())
    }

    @Deprecated("startActivityForResult is all a plain Activity has")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == PICK_FILE) {
            val several = data?.clipData  // where the pictures come when more than one can be picked
            filePick?.onReceiveValue(when {
                resultCode != RESULT_OK || data == null -> null
                several != null && several.itemCount > 0 -> Array(several.itemCount) { several.getItemAt(it).uri }
                else -> data.data?.let { arrayOf(it) }
            })
            filePick = null
            return
        }
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
    }

    /** Out of sight the page stands still: no scripts, no drawing. The core goes on by itself. */
    private val rest = Runnable {
        web.onPause()
        web.pauseTimers()
    }

    override fun onStop() {
        super.onStop()
        web.postDelayed(rest, 1500)  // the page first hears that it is hidden and lets its connection go
    }

    override fun onStart() {
        super.onStart()
        web.removeCallbacks(rest)
        web.resumeTimers()
        web.onResume()
    }

    /** The timers are stopped for every page of the app: one left waiting here would freeze the next window's page. */
    override fun onDestroy() {
        web.removeCallbacks(rest)
        web.destroy()
        super.onDestroy()
    }

    @Deprecated("onBackPressed is all a plain Activity has before Android 13's callback")
    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else moveTaskToBack(true)
    }

    companion object {
        private const val ASK_PERMISSIONS = 1
        private const val PICK_FILE = 2
        private val BACKGROUND = Color.parseColor("#0C0A10")
        private const val LOADING = """<!doctype html><html><body style="margin:0;height:100vh;display:flex;
            align-items:center;justify-content:center;background:#0C0A10;color:#FFB35C;font:600 18px sans-serif;
            text-align:center">Acordando a raposa…</body></html>"""
    }
}
