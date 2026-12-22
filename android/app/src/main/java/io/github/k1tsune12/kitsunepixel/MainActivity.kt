package io.github.k1tsune12.kitsunepixel

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.view.WindowInsets
import android.webkit.CookieManager
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient

/** The app's window: asks for the permissions, starts the service and shows the core's interface in a WebView. */
class MainActivity : Activity() {

    private lateinit var web: WebView
    private var filePick: ValueCallback<Array<Uri>>? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
        web = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#14111A"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            webViewClient = object : WebViewClient() {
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
                        startActivityForResult(params.createIntent(), PICK_FILE)
                        true
                    } catch (_: Exception) {
                        filePick = null
                        false
                    }
                }
            }
        }
        if (Build.VERSION.SDK_INT >= 30) {
            web.setOnApplyWindowInsetsListener { view, insets ->
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                WindowInsets.CONSUMED
            }
        }
        setContentView(web)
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
            web.loadUrl("$origin/")
            askBatteryOnce()
        }
    }

    /** Android's own question to let the app run without battery limits, asked once. */
    @SuppressLint("BatteryLife")
    private fun askBatteryOnce() {
        val prefs = getSharedPreferences("kp", MODE_PRIVATE)
        if (prefs.getBoolean("askedBattery", false)) return
        prefs.edit().putBoolean("askedBattery", true).apply()
        if (getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)) return
        try {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        } catch (_: Exception) {
        }
    }

    @Deprecated("startActivityForResult is all a plain Activity has")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == PICK_FILE) {
            filePick?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultCode, data))
            filePick = null
            return
        }
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
    }

    @Deprecated("onBackPressed is all a plain Activity has before Android 13's callback")
    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else moveTaskToBack(true)
    }

    companion object {
        private const val ASK_PERMISSIONS = 1
        private const val PICK_FILE = 2
        private const val LOADING = """<!doctype html><html><body style="margin:0;height:100vh;display:flex;
            align-items:center;justify-content:center;background:#14111A;color:#FFB27A;font:600 18px sans-serif;
            text-align:center">Acordando a raposa…</body></html>"""
    }
}
