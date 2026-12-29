"""
What Spotify is playing on Linux, read from MPRIS: the media controls every desktop player puts on the session bus
(the same ones the keyboard's media keys use). No account, key or sign-in is involved. The answer has the same shape as
the one nowplaying.py gets from Windows. Without Spotify's app playing, the Deckify plugin is asked (deckify.py).

The cover comes as an address, usually on Spotify's own image servers: it is downloaded from there once per song, with
nothing in the request about the user.
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import stat
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

from . import deckify
from .pictures import open_picture

log = logging.getLogger(__name__)

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
APPS = ("spotify",)  # the players that count, by the name they take on the bus
CALL_TIMEOUT = 2.0
COVER_TIMEOUT = 6.0
APP_FIRST = 15.0  # after Spotify's app played, only it is heard for this long: Deckify is some seconds behind it
COVER_WAIT = 2.0  # a look waits this long for a cover on its way; the next look finds it ready
COVER_BYTES = 4 * 1024 * 1024
COVER_SIDE = 4096
COVER_HOSTS = ("scdn.co", "spotifycdn.com")  # Spotify's image servers, with their subdomains
USER_AGENT = "KitsunePixel/1.0"


def session_bus() -> str | None:
    """The session bus address. The Decky plugin's core starts outside the session, without the variable that names
    it: the socket in the user's runtime folder is the same bus."""
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    if address:
        return address
    folder = os.environ.get("XDG_RUNTIME_DIR") or (f"/run/user/{os.getuid()}" if hasattr(os, "getuid") else "")
    return f"unix:path={folder}/bus" if folder and os.path.exists(f"{folder}/bus") else None


def _plain(value):
    """A value out of its D-Bus wrapping."""
    return value.value if hasattr(value, "signature") and hasattr(value, "value") else value


def _text(value) -> str:
    value = _plain(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(part for part in (_text(item) for item in value) if part)
    return value.strip() if isinstance(value, str) else ""


def _seconds(value) -> float:
    """MPRIS counts in microseconds."""
    try:
        return max(0.0, float(_plain(value)) / 1e6)
    except (TypeError, ValueError):
        return 0.0


def parse(props) -> tuple[dict, str] | None:
    """A player's properties as (what plays, the cover's address), or None when there is no song in them."""
    if not isinstance(props, dict):
        return None
    meta = _plain(props.get("Metadata"))
    if not isinstance(meta, dict):
        return None
    title = _text(meta.get("xesam:title"))
    if not title:
        return None
    duration, position = _seconds(meta.get("mpris:length")), _seconds(props.get("Position"))
    info = {"app": "spotify", "title": title, "artist": _text(meta.get("xesam:artist")),
            "album": _text(meta.get("xesam:album")), "playing": _text(props.get("PlaybackStatus")) == "Playing",
            "position": min(duration, position) if duration else position, "duration": duration}
    return info, _text(meta.get("mpris:artUrl"))


# ---------- the cover ----------

def cover_source(address: str) -> str | None:
    """The address to read a cover from, or None when it is not one to trust: https on Spotify's image servers, or a
    file on this machine."""
    try:
        url = urllib.parse.urlsplit(address)
        host, port = (url.hostname or "").lower(), url.port
    except ValueError:
        return None
    if url.scheme == "file":
        return address if host in ("", "localhost") and url.path else None
    if url.scheme != "https" or port not in (None, 443) or url.username is not None:
        return None
    if host == "open.spotify.com" and url.path.startswith("/image/"):  # older clients name the site, not the server
        return f"https://i.scdn.co{url.path}"
    return address if any(host == name or host.endswith("." + name) for name in COVER_HOSTS) else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect could lead anywhere: it counts as an error


def read_cover(address: str) -> Image.Image | None:
    source = cover_source(address)
    if source is None:
        return None
    if source.startswith("file:"):
        path = Path(urllib.request.url2pathname(urllib.parse.urlsplit(source).path))
        if not stat.S_ISREG(path.stat().st_mode):
            return None
        with path.open("rb") as file:
            data = file.read(COVER_BYTES + 1)
    else:
        request = urllib.request.Request(source, headers={"User-Agent": USER_AGENT, "Accept": "image/*"})
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=COVER_TIMEOUT) as response:
            data = response.read(COVER_BYTES + 1)
    if len(data) > COVER_BYTES:
        return None
    with open_picture(io.BytesIO(data)) as picture:
        return picture.convert("RGB") if max(picture.size) <= COVER_SIDE else None


class Covers:
    """The cover at an address, read once on a thread of its own: a slow network never holds up the next look."""

    class _Job:
        def __init__(self, address: str):
            self.address, self.picture, self.done = address, None, threading.Event()

        def run(self) -> None:
            try:
                self.picture = read_cover(self.address)
            except Exception as error:  # noqa: BLE001 - offline, gone or not a picture: no cover
                log.debug("no cover: %s", error)
            self.done.set()

    def __init__(self):
        self._job: Covers._Job | None = None

    async def get(self, address: str) -> Image.Image | None:
        if not address:
            return None
        job = self._job
        if job is None or job.address != address or (job.done.is_set() and job.picture is None):
            job = self._job = self._Job(address)
            threading.Thread(target=job.run, name="cover", daemon=True).start()
        end = time.monotonic() + COVER_WAIT
        while not job.done.is_set() and time.monotonic() < end:
            await asyncio.sleep(0.05)
        return job.picture if job.done.is_set() else None


# ---------- the bus ----------

class Reader:
    """Looks at the players on the session bus, then at Deckify. One connection is kept, and made again when it drops;
    without a bus or a player, nothing plays."""

    def __init__(self, connect=None, other=None):
        self._connect = connect or self._connect_session  # these two are swapped in tests
        self._other = other or deckify.Deckify().look
        self._app_played_at = float("-inf")
        self._bus = None
        self.covers = Covers()

    @staticmethod
    async def _connect_session():
        address = session_bus()
        if address is None:
            return None
        from dbus_fast.aio import MessageBus
        return await MessageBus(bus_address=address).connect()

    async def read(self, cover_of) -> dict | None:
        """One look: a dict for the first Spotify with a song, or None. A song playing wins over a paused one."""
        found = await self._app()
        if found and found[0]["playing"]:
            self._app_played_at = time.monotonic()
        elif not found or time.monotonic() - self._app_played_at > APP_FIRST:
            other = self._other()
            if other and (other[0]["playing"] or not found):
                found = other
        if found is None:
            return None
        info, art = found
        info["cover"] = await cover_of(info, art)
        return info

    async def _app(self) -> tuple[dict, str] | None:
        try:
            if self._bus is None or not self._bus.connected:
                self._bus = await asyncio.wait_for(self._connect(), CALL_TIMEOUT)
            return await self._look() if self._bus is not None else None
        except Exception as error:  # noqa: BLE001 - the bus went away or does not answer: a new connection next time
            log.debug("mpris: %s", error)
            self._drop()
            return None

    async def _look(self) -> tuple[dict, str] | None:
        names = await self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames")
        for name in sorted(names or ()):
            if name.startswith(PREFIX) and any(app in name[len(PREFIX):].lower() for app in APPS):
                found = parse(await self._call(name, PATH, "org.freedesktop.DBus.Properties", "GetAll", "s", [PLAYER]))
                if found:
                    return found
        return None

    async def _call(self, destination: str, path: str, interface: str, member: str, signature: str = "", body=()):
        """The first value of the reply, or None when the other side answers with an error (it may be closing)."""
        from dbus_fast import Message, MessageType

        reply = await asyncio.wait_for(self._bus.call(Message(
            destination=destination, path=path, interface=interface, member=member, signature=signature,
            body=list(body))), CALL_TIMEOUT)
        return reply.body[0] if reply and reply.message_type == MessageType.METHOD_RETURN and reply.body else None

    def _drop(self) -> None:
        bus, self._bus = self._bus, None
        if bus is not None:
            try:
                bus.disconnect()
            except Exception:  # noqa: BLE001 - it was already gone
                pass
