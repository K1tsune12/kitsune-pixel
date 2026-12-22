package io.github.k1tsune12.kitsunepixel

import android.content.ComponentName
import android.content.Context
import android.graphics.Bitmap
import android.media.MediaMetadata
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.os.SystemClock
import android.service.notification.NotificationListenerService
import org.json.JSONObject
import java.io.ByteArrayOutputStream

/**
 * Android shows the media sessions of other apps only to an app with notification access, and that takes a listener
 * service. This one does nothing: no notification is ever read.
 */
class MusicAccess : NotificationListenerService()

/** What Spotify plays, from its media session. */
class Music(private val context: Context) {

    private fun session(): MediaController? = try {
        context.getSystemService(MediaSessionManager::class.java)
            .getActiveSessions(ComponentName(context, MusicAccess::class.java))
            .firstOrNull { it.packageName == SPOTIFY }
    } catch (_: SecurityException) {
        null // no notification access
    }

    fun allowed(): Boolean = try {
        context.getSystemService(MediaSessionManager::class.java)
            .getActiveSessions(ComponentName(context, MusicAccess::class.java))
        true
    } catch (_: SecurityException) {
        false
    }

    /** JSON with title, artist, album, playing, position and duration (ms), or null when Spotify has no song. */
    fun now(): String? {
        val session = session() ?: return null
        val data = session.metadata ?: return null
        val title = data.getString(MediaMetadata.METADATA_KEY_TITLE)?.trim().orEmpty()
        if (title.isEmpty()) return null
        val state = session.playbackState
        val playing = state?.state == PlaybackState.STATE_PLAYING || state?.state == PlaybackState.STATE_BUFFERING
        val duration = data.getLong(MediaMetadata.METADATA_KEY_DURATION).coerceAtLeast(0)
        var position = state?.position ?: 0
        if (state?.state == PlaybackState.STATE_PLAYING && state.lastPositionUpdateTime > 0) {
            val since = SystemClock.elapsedRealtime() - state.lastPositionUpdateTime
            position += (since * state.playbackSpeed).toLong()
        }
        position = position.coerceAtLeast(0)
        if (duration > 0) position = position.coerceAtMost(duration)
        return JSONObject()
            .put("title", title)
            .put("artist", data.getString(MediaMetadata.METADATA_KEY_ARTIST)?.trim().orEmpty())
            .put("album", data.getString(MediaMetadata.METADATA_KEY_ALBUM)?.trim().orEmpty())
            .put("playing", playing)
            .put("position", position)
            .put("duration", duration)
            .toString()
    }

    /** The cover as a PNG, already small, or null. */
    fun cover(): ByteArray? {
        val data = session()?.metadata ?: return null
        val art = data.getBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART)
            ?: data.getBitmap(MediaMetadata.METADATA_KEY_ART)
            ?: data.getBitmap(MediaMetadata.METADATA_KEY_DISPLAY_ICON) ?: return null
        val small = Bitmap.createScaledBitmap(art, COVER, COVER, true)
        return ByteArrayOutputStream().also { small.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
    }

    private companion object {
        const val SPOTIFY = "com.spotify.music"
        const val COVER = 160
    }
}
