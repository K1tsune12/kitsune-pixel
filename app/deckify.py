"""
What plays through Deckify, a Decky plugin that plays Spotify on a Steam Deck without Spotify's own app. It does not
show up among the system's media controls, but it answers on this machine (127.0.0.1 only) with the song and its state.
This only reads that answer: nothing of the account is asked for, and the plugin is not touched.

Deckify follows the account, so a song playing on another device of the user's shows up here too.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

STATUS = "http://127.0.0.1:39282/api/status"
TIMEOUT = 1.0
MAX_BYTES = 256 * 1024


def fetch() -> dict | None:
    """Deckify's word, or None when it is not there (or something else answers on its port)."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(STATUS, timeout=TIMEOUT) as response:
            data = json.loads(response.read(MAX_BYTES))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and "librespot_running" in data else None


def cover_address(address) -> str:
    """The cover on Spotify's server: Deckify gives it wrapped in an address of its own."""
    if not isinstance(address, str):
        return ""
    try:
        inner = urllib.parse.parse_qs(urllib.parse.urlsplit(address).query).get("url")
    except ValueError:
        return ""
    return inner[0] if inner else address


class Deckify:
    def __init__(self, ask=fetch, clock=time.monotonic):
        self._ask, self._clock = ask, clock  # swapped in tests
        self._song: tuple | None = None
        self._told = 0.0  # the last position it gave; it only gives a new one every few seconds
        self._position, self._at = 0.0, 0.0  # where the song was, and when
        self._was_playing = False

    def look(self) -> tuple[dict, str] | None:
        """(what plays, the cover's address), or None: the same as mpris.parse."""
        data = self._ask()
        track = data.get("track") if data else None
        state = data.get("play_state") if data else None
        if state not in ("playing", "paused") or not isinstance(track, dict):
            return None

        def text(name):
            value = track.get(name)
            return value.strip() if isinstance(value, str) else ""

        def seconds(value):
            return max(0.0, value / 1000) if isinstance(value, (int, float)) else 0.0

        title = text("name")
        if not title:
            return None
        info = {"app": "spotify", "title": title, "artist": text("artist"), "album": text("album"),
                "playing": state == "playing", "duration": seconds(track.get("duration_ms"))}
        info["position"] = self._follow((title, info["artist"]), seconds(data.get("position_ms")), info["playing"])
        if info["duration"]:
            info["position"] = min(info["duration"], info["position"])
        return info, cover_address(track.get("artwork_url"))

    def _follow(self, song: tuple, told: float, playing: bool) -> float:
        """Where the song is now. Between two answers of Spotify's the plugin repeats the same position, and it says 0
        for a moment when the volume changes."""
        now = self._clock()
        if self._was_playing:
            self._position += now - self._at
        if song != self._song or (told and told != self._told):
            self._position = told
        self._song, self._at, self._was_playing = song, now, playing
        self._told = told or self._told
        return self._position
