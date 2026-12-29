"""
What Spotify is playing on Android, read from the phone's media controls (the card in the notification shade). The
Kotlin side (KpBridge.nowPlaying and cover) looks at the media session; Android allows that once the user gives the
app notification access. The answer has the same shape as the one nowplaying.py gets from Windows.
"""
from __future__ import annotations

import io
import json
import logging

from PIL import Image

from .pictures import open_picture

log = logging.getLogger(__name__)

COVER_LOOKS = 4  # at a song change Spotify can still have the old cover up, or none


class Reader:
    def __init__(self, bridge):
        self._bridge = bridge
        self._song: tuple | None = None
        self._looks = 0
        self._bytes = b""
        self._cover: Image.Image | None = None

    def __call__(self) -> dict | None:
        raw = self._bridge.nowPlaying()
        if not raw:
            return None
        info = json.loads(str(raw))
        return {"app": "spotify", "title": info["title"], "artist": info["artist"], "album": info["album"],
                "playing": bool(info["playing"]), "position": info["position"] / 1000,
                "duration": info["duration"] / 1000, "cover": self._cover_of(info)}

    def _cover_of(self, info: dict) -> Image.Image | None:
        song = (info["title"], info["artist"], info["album"])
        if song != self._song:
            self._song, self._looks = song, 0
        if self._looks < COVER_LOOKS:
            self._looks += 1
            try:
                data = bytes(self._bridge.cover() or b"")
                if data and data != self._bytes:  # the same picture stays the same object: it was already made small
                    with open_picture(io.BytesIO(data)) as picture:
                        self._cover = picture.convert("RGB")
                    self._bytes = data
                elif not data and self._looks > 1 and self._cover is not None:
                    pass  # a later look that found nothing does not take away the cover that is there
                elif not data:
                    self._cover, self._bytes = None, b""
            except Exception as error:  # noqa: BLE001 - no cover: the screen draws a plain one
                log.debug("no cover: %s", error)
        return self._cover
