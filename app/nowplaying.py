"""
What Spotify is playing, read from the system's media controls (the panel Windows shows with the volume keys, MPRIS on
Linux: see mpris.py), so there is no Spotify account, key or sign-in involved: title, artist, album, cover, where in
the song it is and whether it plays. A thread asks every few seconds, only after something wanted to know; the cover is
read again only when the song changes.
"""
from __future__ import annotations

import asyncio
import io
import logging
import sys
import threading
import time

from PIL import Image

from . import mpris
from .pictures import open_picture

log = logging.getLogger(__name__)

POLL_SECONDS = 2.0
STALE_SECONDS = 10.0  # no answer for this long: as if nothing played
GAP_SECONDS = 5.0  # between two songs Spotify can say for a moment that it is paused, or nothing at all
COVER_LOOKS = 3  # the cover is read again in the first looks at a song: at the change it can still be the old one
APPS = ("spotify",)  # the players that count, by the app id the system gives them
SUPPORTED = sys.platform == "win32" or sys.platform.startswith("linux")


def _seconds(value) -> float:
    try:
        return max(0.0, value.total_seconds())
    except AttributeError:
        return 0.0


async def _read_windows(cover_of):
    """One look at the system's media sessions: a dict for the first Spotify one, or None."""
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    manager = await Manager.request_async()
    for session in manager.get_sessions():
        app = (session.source_app_user_model_id or "").lower()
        if not any(name in app for name in APPS):
            continue
        props = await session.try_get_media_properties_async()
        timeline = session.get_timeline_properties()
        playback = session.get_playback_info()
        title = (props.title or "").strip()
        if not title:
            continue
        info = {"app": "spotify", "title": title, "artist": (props.artist or "").strip(),
                "album": (props.album_title or "").strip(),
                "playing": int(playback.playback_status) == 4,  # 4: playing, 5: paused
                "position": _seconds(timeline.position), "duration": _seconds(timeline.end_time)}
        try:  # the position is the one at the last change; with the song playing, it has moved on since
            updated = timeline.last_updated_time.timestamp()
            if info["playing"] and 0 < updated <= time.time():
                info["position"] = min(info["duration"] or 1e9, info["position"] + time.time() - updated)
        except (AttributeError, OSError, OverflowError, ValueError):
            pass
        info["cover"] = await cover_of(info, props)
        return info
    return None


async def _cover_windows(props) -> Image.Image | None:
    from winrt.windows.storage.streams import DataReader

    if props.thumbnail is None:
        return None
    stream = await props.thumbnail.open_read_async()
    reader = DataReader(stream.get_input_stream_at(0))
    size = stream.size
    await reader.load_async(size)
    data = bytearray(size)
    reader.read_bytes(data)
    with open_picture(io.BytesIO(bytes(data))) as picture:
        return picture.convert("RGB")


class NowPlaying:
    def __init__(self, reader=None):
        self._reader = reader  # swapped in tests: a function returning the dict or None
        self._mpris = mpris.Reader()  # Linux
        self._info: dict | None = None
        self._at = 0.0
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._cover_key: tuple | None = None
        self._cover: Image.Image | None = None
        self._cover_looks = 0
        self._changed_at = 0.0  # when the song last changed
        self._gone_at = 0.0  # since when nothing plays (0: something does)
        self.pace = lambda: POLL_SECONDS  # seconds to the next look

    @property
    def supported(self) -> bool:
        return bool(self._reader) or SUPPORTED

    def snapshot(self) -> dict | None:
        """What plays now (the position moved on to this moment), or None. The first call starts listening."""
        self._start()
        with self._lock:
            info, at = self._info, self._at
        if not info or time.time() - at > STALE_SECONDS:
            return None
        info = dict(info)
        if info["playing"]:
            info["position"] = min(info["duration"] or 1e9, info["position"] + time.time() - at)
        return info

    def playing(self) -> bool:
        info = self.snapshot()
        return bool(info and info["playing"])

    def _start(self) -> None:
        if self._thread is None and self.supported:
            self._thread = threading.Thread(target=self._run, name="now-playing", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        loop = asyncio.new_event_loop() if not self._reader else None
        read = _read_windows if sys.platform == "win32" else self._mpris.read
        while True:
            try:
                info = self._reader() if self._reader else loop.run_until_complete(read(self._cover_for))
            except Exception as error:  # noqa: BLE001 - no media controls is just "nothing plays"
                log.debug("now playing: %s", error)
                info = None
            info = self._steady(info, time.time())
            with self._lock:
                self._info, self._at = info, time.time()
            time.sleep(self.pace())

    def _steady(self, info: dict | None, now: float) -> dict | None:
        """The same look without the hiccups of a song change: a moment of nothing keeps the last song up, and a moment
        of pause right after the change still counts as playing."""
        last = self._info
        if info is None:
            self._gone_at = self._gone_at or now
            if last and last["playing"] and now - self._gone_at < GAP_SECONDS:
                return {**last, "position": min(last["duration"] or 1e9, last["position"] + now - self._at)}
            return None
        self._gone_at = 0.0
        if last and (last["title"], last["artist"]) != (info["title"], info["artist"]):
            self._changed_at = now if last["playing"] else 0.0
        if not info["playing"] and now - self._changed_at < GAP_SECONDS:
            return {**info, "playing": True}
        return info

    async def _cover_for(self, info: dict, props) -> Image.Image | None:
        song = (info["title"], info["artist"], info["album"])
        if song != self._cover_key:
            self._cover_key, self._cover_looks = song, 0
        if self._cover_looks < COVER_LOOKS:
            self._cover_looks += 1
            try:
                cover = await (self._mpris.covers.get(props) if isinstance(props, str) else _cover_windows(props))
            except Exception as error:  # noqa: BLE001 - no cover: the screen draws a plain one
                log.debug("no cover: %s", error)
                cover = None
            if cover is None and self._cover_looks > 1:
                return self._cover  # a later look that failed does not take away the cover that is there
            if cover is None or self._cover is None or cover.tobytes() != self._cover.tobytes():
                self._cover = cover  # the same picture object otherwise: it was already made small
        return self._cover
