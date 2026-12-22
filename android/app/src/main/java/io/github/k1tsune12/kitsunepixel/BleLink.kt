package io.github.k1tsune12.kitsunepixel

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.BluetoothStatusCodes
import android.content.Context
import android.os.Build
import android.os.SystemClock
import android.util.Log
import java.io.IOException
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * One GATT connection to the display, with blocking calls for the Python core (app/android_core.py), which runs
 * them on worker threads. Android allows one GATT operation at a time, so every call waits for its callback before
 * the next one starts.
 */
@SuppressLint("MissingPermission")
class BleLink(private val context: Context) {

    interface Listener {
        fun onNotify(data: ByteArray)
        fun onDisconnected()
    }

    private class Op(val kind: String) {
        val done = CountDownLatch(1)
        @Volatile var status = -1
        @Volatile var value: ByteArray? = null
    }

    private val opLock = Object()
    @Volatile private var pending: Op? = null
    @Volatile private var gatt: BluetoothGatt? = null
    @Volatile private var listener: Listener? = null
    @Volatile private var linked = false
    @Volatile private var mtu = 23

    fun connected(): Boolean = linked
    fun mtu(): Int = mtu

    private fun complete(kind: String, status: Int, value: ByteArray? = null) {
        val op = pending ?: return
        if (op.kind != kind) return
        op.value = value
        op.status = status
        op.done.countDown()
    }

    private val callback = object : BluetoothGattCallback() {
        override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
            Log.i(TAG, "state $newState status $status")
            if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                linked = true
                complete("connect", status)
                return
            }
            if (newState == BluetoothProfile.STATE_DISCONNECTED || status != BluetoothGatt.GATT_SUCCESS) {
                val was = linked
                linked = false
                pending?.let { op ->
                    op.status = if (op.kind == "disconnect") BluetoothGatt.GATT_SUCCESS
                    else if (status == BluetoothGatt.GATT_SUCCESS) LOST else status
                    op.done.countDown()
                }
                g.close()
                if (gatt === g) gatt = null
                if (was) {
                    Awake.nudge(context)
                    listener?.onDisconnected()
                }
            }
        }

        override fun onServicesDiscovered(g: BluetoothGatt, status: Int) = complete("services", status)

        override fun onMtuChanged(g: BluetoothGatt, value: Int, status: Int) {
            if (status == BluetoothGatt.GATT_SUCCESS) mtu = value
            complete("mtu", status)
        }

        override fun onCharacteristicWrite(g: BluetoothGatt, ch: BluetoothGattCharacteristic, status: Int) =
            complete("write", status)

        override fun onDescriptorWrite(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) =
            complete("descriptor", status)

        override fun onCharacteristicRead(
            g: BluetoothGatt, ch: BluetoothGattCharacteristic, value: ByteArray, status: Int,
        ) = complete("read", status, value)

        @Deprecated("Android 12 and earlier")
        override fun onCharacteristicRead(g: BluetoothGatt, ch: BluetoothGattCharacteristic, status: Int) {
            @Suppress("DEPRECATION")
            complete("read", status, ch.value)
        }

        override fun onCharacteristicChanged(g: BluetoothGatt, ch: BluetoothGattCharacteristic, value: ByteArray) {
            listener?.onNotify(value)
        }

        @Deprecated("Android 12 and earlier")
        override fun onCharacteristicChanged(g: BluetoothGatt, ch: BluetoothGattCharacteristic) {
            @Suppress("DEPRECATION")
            ch.value?.let { listener?.onNotify(it) }
        }
    }

    /** Starts one operation and waits for its callback. */
    private fun run(kind: String, timeoutMs: Long, start: (BluetoothGatt) -> Boolean): Op {
        synchronized(opLock) {
            val g = gatt ?: throw IOException("not connected")
            val op = Op(kind)
            pending = op
            try {
                if (!start(g)) throw IOException("$kind could not start")
                if (!op.done.await(timeoutMs, TimeUnit.MILLISECONDS)) throw IOException("$kind timed out")
                if (op.status != BluetoothGatt.GATT_SUCCESS) throw IOException("$kind failed (status ${op.status})")
                return op
            } finally {
                pending = null
            }
        }
    }

    private fun characteristic(uuid: UUID): BluetoothGattCharacteristic? =
        gatt?.services?.firstNotNullOfOrNull { it.getCharacteristic(uuid) }

    fun connect(address: String, timeoutMs: Long, listener: Listener) {
        this.listener = listener
        val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
            ?: throw IOException("this phone has no Bluetooth")
        if (!adapter.isEnabled) throw IOException("Bluetooth is turned off")
        val device = adapter.getRemoteDevice(address)
        val deadline = SystemClock.elapsedRealtime() + timeoutMs
        var attempt = 0
        while (true) {
            attempt++
            val op = Op("connect")
            val status: Int
            synchronized(opLock) {
                pending = op
                try {
                    gatt = device.connectGatt(context, false, callback, BluetoothDevice.TRANSPORT_LE)
                    val left = deadline - SystemClock.elapsedRealtime()
                    status = if (op.done.await(left.coerceAtLeast(1), TimeUnit.MILLISECONDS)) op.status else TIMEOUT
                } finally {
                    pending = null
                }
            }
            if (status == BluetoothGatt.GATT_SUCCESS) break
            gatt?.let { it.disconnect(); it.close() }
            gatt = null
            // 133 is Android's catch-all for a connect that did not take: another try usually works
            if (status == 133 && attempt < 3 && SystemClock.elapsedRealtime() < deadline - 2000) {
                SystemClock.sleep(600)
                continue
            }
            throw IOException(if (status == TIMEOUT) "the display was not found" else "connect failed (status $status)")
        }
        try {
            run("services", 10_000) { it.discoverServices() }
            if (characteristic(WRITE) == null) throw IOException("this is not an iDotMatrix display")
        } catch (e: IOException) {
            disconnect(2_000)
            throw e
        }
        try {
            run("mtu", 5_000) { it.requestMtu(517) }
        } catch (e: IOException) {
            Log.w(TAG, "MTU stays at $mtu: ${e.message}")
        }
        hurry(false)
        Log.i(TAG, "connected to $address, MTU $mtu")
    }

    /** The fast link costs battery on both ends: only for a long send. The balanced one carries the live screens. */
    fun hurry(on: Boolean) {
        gatt?.requestConnectionPriority(
            if (on) BluetoothGatt.CONNECTION_PRIORITY_HIGH else BluetoothGatt.CONNECTION_PRIORITY_BALANCED)
    }

    fun write(data: ByteArray, withResponse: Boolean) {
        val type = if (withResponse) BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
        else BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE
        val ch = characteristic(WRITE) ?: throw IOException("not connected")
        run("write", 10_000) { g ->
            if (Build.VERSION.SDK_INT >= 33) {
                var code = g.writeCharacteristic(ch, data, type)
                var tries = 0
                while (code == BluetoothStatusCodes.ERROR_GATT_WRITE_REQUEST_BUSY && tries++ < 100) {
                    SystemClock.sleep(5)
                    code = g.writeCharacteristic(ch, data, type)
                }
                code == BluetoothStatusCodes.SUCCESS
            } else {
                @Suppress("DEPRECATION")
                run {
                    ch.writeType = type
                    ch.value = data
                    g.writeCharacteristic(ch)
                }
            }
        }
    }

    fun read(uuid: String): ByteArray {
        val ch = characteristic(UUID.fromString(uuid)) ?: throw IOException("no characteristic $uuid")
        return run("read", 5_000) { it.readCharacteristic(ch) }.value ?: ByteArray(0)
    }

    fun startNotify() {
        val ch = characteristic(NOTIFY) ?: throw IOException("not connected")
        val g = gatt ?: throw IOException("not connected")
        if (!g.setCharacteristicNotification(ch, true)) throw IOException("notifications refused")
        val d = ch.getDescriptor(CCCD) ?: return
        val on = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
        run("descriptor", 5_000) {
            if (Build.VERSION.SDK_INT >= 33) {
                it.writeDescriptor(d, on) == BluetoothStatusCodes.SUCCESS
            } else {
                @Suppress("DEPRECATION")
                run {
                    d.value = on
                    it.writeDescriptor(d)
                }
            }
        }
    }

    fun disconnect(timeoutMs: Long) {
        val g = gatt ?: return
        if (linked) {
            try {
                run("disconnect", timeoutMs) { it.disconnect(); true }
            } catch (e: IOException) {
                Log.w(TAG, "disconnect: ${e.message}")
            }
        }
        gatt?.close()
        if (gatt === g) gatt = null
        linked = false
    }

    companion object {
        private const val TAG = "KpBle"
        private const val LOST = -2
        private const val TIMEOUT = -3
        val WRITE: UUID = UUID.fromString("0000fa02-0000-1000-8000-00805f9b34fb")
        val NOTIFY: UUID = UUID.fromString("0000fa03-0000-1000-8000-00805f9b34fb")
        val CCCD: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
    }
}
