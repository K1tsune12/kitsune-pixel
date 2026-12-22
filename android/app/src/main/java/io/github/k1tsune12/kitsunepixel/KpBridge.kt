package io.github.k1tsune12.kitsunepixel

import android.annotation.SuppressLint
import android.bluetooth.BluetoothManager
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap

/** What the Python core asks of Android: new Bluetooth links, a scan for displays and what Spotify plays. */
@SuppressLint("MissingPermission")
class KpBridge(private val context: Context) {

    private val music = Music(context)

    fun newLink(): BleLink = BleLink(context)

    fun keepAwake(on: Boolean) = Awake.hold(context, on)

    fun say(text: String) = CoreService.say(text)

    fun nowPlaying(): String? = music.now()

    fun cover(): ByteArray? = music.cover()

    /** Looks for iDotMatrix displays (names starting with IDM-) for timeoutMs. Returns a JSON list. */
    fun scan(timeoutMs: Long): String {
        val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
            ?: throw IOException("this phone has no Bluetooth")
        if (!adapter.isEnabled) throw IOException("Bluetooth is turned off")
        val scanner = adapter.bluetoothLeScanner ?: throw IOException("Bluetooth is turned off")
        val found = ConcurrentHashMap<String, JSONObject>()
        var failure = 0
        val callback = object : ScanCallback() {
            override fun onScanResult(callbackType: Int, result: ScanResult) = add(result)
            override fun onBatchScanResults(results: MutableList<ScanResult>) = results.forEach(::add)
            override fun onScanFailed(errorCode: Int) {
                failure = errorCode
            }

            private fun add(result: ScanResult) {
                val name = result.scanRecord?.deviceName
                    ?: try { result.device.name } catch (_: SecurityException) { null }
                    ?: return
                if (!name.startsWith("IDM-")) return
                found[result.device.address] = JSONObject()
                    .put("address", result.device.address)
                    .put("name", name)
                    .put("rssi", result.rssi)
            }
        }
        val settings = ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build()
        // one empty filter matches everything, and Android runs a scan with a filter while the screen is off too
        scanner.startScan(listOf(ScanFilter.Builder().build()), settings, callback)
        try {
            Thread.sleep(timeoutMs)
        } finally {
            try {
                scanner.stopScan(callback)
            } catch (e: IllegalStateException) {
                Log.w("KpBle", "stopScan: ${e.message}")
            }
        }
        if (failure != 0 && found.isEmpty()) throw IOException("scan failed ($failure)")
        return JSONArray(found.values.toList()).toString()
    }
}
