"""
Kitsune Pixel on Android: the Kotlin app (android/) runs this core in its foreground service through Chaquopy.

Kotlin owns the Bluetooth radio. BleLink (android/.../BleLink.kt) is one GATT connection with blocking calls, and
AndroidTransport below hands it to the idotmatrix client in place of bleak, so everything above the link (uploads,
streamed frames, reconnects, the heartbeat) is the same code the PC runs. The interface is remote.py on 127.0.0.1,
and the app's WebView signs in with a cookie this module gives it.

Only imported on Android: it needs Chaquopy's `java` module.
"""
from __future__ import annotations

import asyncio
import functools
import json
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import SimpleNamespace

log = logging.getLogger(__name__)

CONNECT_MS = 20_000
DISCONNECT_MS = 6_000
PORTS = range(47390, 47400)  # the usual one first; another app could hold it
RECONNECT_AWAKE_SECONDS = 600
FAST_ABOVE = 6000  # bytes of a GIF worth the fast Bluetooth link
MOODS = {"foxclock": "De olho no relógio", "clock": "De olho no relógio", "weather": "Farejando se vem chuva",
         "pet": "Brincando com o bichinho", "scene": "Só mais uma partida…", "sound": "Dançando no ritmo", "birthday": "De olho na tela"}
UUID_READ_DATA = "0000fa03-0000-1000-8000-00805f9b34fb"
UUID_DEVICE_NAME = "00002a00-0000-1000-8000-00805f9b34fb"

_core: dict | None = None


@functools.cache
def _listener_class():
    from java import dynamic_proxy, jclass

    class Listener(dynamic_proxy(jclass("io.github.k1tsune12.kitsunepixel.BleLink$Listener"))):
        def __init__(self, transport: AndroidTransport):
            super().__init__()
            self._transport = transport

        def onNotify(self, data) -> None:
            self._transport._from_java(bytes(data))

        def onDisconnected(self) -> None:
            self._transport._from_java(None)

    return Listener


class AndroidTransport:
    """The idotmatrix Transport over a Kotlin BleLink. Every call blocks in Kotlin until Android's GATT callback
    answers, so it runs on a worker thread and the BLE event loop keeps going."""

    def __init__(self, bridge, target, on_disconnected):
        self.address = target if isinstance(target, str) else target.address
        self._bridge = bridge
        self._on_disconnected = on_disconnected
        self._link = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._notify = None

    @property
    def is_connected(self) -> bool:
        link = self._link
        return link is not None and bool(link.connected())

    def _require(self):
        if self._link is None:
            raise ConnectionError("not connected")
        return self._link

    async def connect(self) -> None:
        self._loop = asyncio.get_running_loop()
        link = self._bridge.newLink()
        await asyncio.to_thread(link.connect, self.address, CONNECT_MS, _listener_class()(self))
        self._link = link

    async def disconnect(self) -> None:
        link = self._link
        if link is not None:
            await asyncio.to_thread(link.disconnect, DISCONNECT_MS)

    async def write(self, data: bytes | bytearray, response: bool) -> None:
        await asyncio.to_thread(self._require().write, bytes(data), bool(response))

    async def hurry(self, on: bool) -> None:
        link = self._link
        if link is not None and self.is_connected:
            await asyncio.to_thread(link.hurry, on)

    async def read(self) -> bytes:
        return bytes(await asyncio.to_thread(self._require().read, UUID_READ_DATA))

    async def read_device_name(self) -> bytes:
        return bytes(await asyncio.to_thread(self._require().read, UUID_DEVICE_NAME))

    async def start_notify(self, callback) -> None:
        self._notify = callback
        await asyncio.to_thread(self._require().startNotify)

    async def max_write_without_response_size(self) -> int:
        mtu = int(self._require().mtu())
        return mtu - 3 if mtu > 23 else 20

    def _from_java(self, data: bytes | None) -> None:
        """A notification (bytes) or the link going down (None), from a Binder thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if data is None:
            loop.call_soon_threadsafe(self._on_disconnected)
        elif self._notify is not None:
            loop.call_soon_threadsafe(self._notify, data)


async def _scan(bridge, timeout: float) -> dict:
    """What DeviceService.scan expects from bleak: address -> (device, advertisement)."""
    found = {}
    for entry in json.loads(str(await asyncio.to_thread(bridge.scan, int(timeout * 1000)))):
        device = SimpleNamespace(address=entry["address"], name=entry["name"])
        adv = SimpleNamespace(local_name=entry["name"], rssi=entry["rssi"])
        found[entry["address"]] = (device, adv)
    return found


def _decode_webp(bridge, data: bytes) -> bytes | None:
    pixels = bridge.webp(data)
    return None if pixels is None else bytes(pixels)


def _setup_logging(folder: Path) -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    form = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handler = RotatingFileHandler(folder / "kitsune-pixel-android.log", maxBytes=1_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(form)
    root.addHandler(handler)
    stream = logging.StreamHandler(sys.stderr)  # Chaquopy sends stderr to logcat
    stream.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root.addHandler(stream)
    logging.getLogger("bleak").setLevel(logging.WARNING)


def needs_awake(api, now: float, lost_at: float | None) -> bool:
    """Whether the phone's processor has to stay on with its screen off. A display that plays by itself, or no display
    at all, does not need it: Android wakes the app when the display goes away."""
    from . import birthday

    device, live = api._device, api._live
    if api._busy.locked() or device.state == "connecting":
        return True
    if device.state == "reconnecting":  # a display that stays away is looked for only when the phone is awake
        return lost_at is not None and now - lost_at < RECONNECT_AWAKE_SECONDS
    if device.state != "connected" or (device.info or {}).get("screenOn") is False:
        return False
    if live.pinned or live._party_until or (not live.paused and live._live_steps()):
        return True
    options = live.birthday_options()
    return bool(options["party"] and birthday.is_today(options, live._today()))


def mood(api) -> str:
    """What the notification says the fox is up to."""
    device, live = api._device, api._live
    if device.state in ("connecting", "reconnecting"):
        return "Farejando a sua tela…"
    if device.state != "connected":
        return "Cochilando até a tela aparecer"
    if (device.info or {}).get("screenOn") is False:
        return "Shhh, a tela está dormindo"
    up = live.pinned or live.showing
    if up == "spotify":
        return "Balançando o rabo com a sua música" if live.nowplaying.playing() else "De orelha em pé, esperando a música"
    return MOODS.get(up, "Correndo atrás dos pixels")


def _save_battery(api, bridge) -> None:
    """Rides on the core's one-second tick: the wake lock and the notification follow what goes on, and the looks for
    a running game, which a phone never has, are left out."""
    live, device = api._live, api._device
    live._watch_game = lambda now: None
    tick, upload = live.tick, device.upload
    seen = {"awake": None, "text": None, "lost": None}

    def quiet_tick() -> None:
        try:
            tick()
        finally:
            now = time.monotonic()
            seen["lost"] = (seen["lost"] or now) if device.state == "reconnecting" else None
            awake, text = needs_awake(api, now, seen["lost"]), mood(api)
            if text != seen["text"]:
                seen["text"] = text
                bridge.say(text)
            if awake != seen["awake"]:
                seen["awake"] = awake
                log.info("keeping the phone awake: %s", awake)
                bridge.keepAwake(awake)

    async def quick_upload(gif, *args, **kwargs):
        manager = getattr(device._client, "_connection_manager", None) or getattr(device._client, "connection_manager", None)
        transport = getattr(manager, "_transport", None)
        fast = len(gif) > FAST_ABOVE and hasattr(transport, "hurry")
        if fast:
            await transport.hurry(True)
        try:
            return await upload(gif, *args, **kwargs)
        finally:
            if fast:
                await transport.hurry(False)

    live.tick, device.upload = quiet_tick, quick_upload


def start(files_dir: str, bridge) -> str:
    """Starts the core once per process. Returns JSON: the port and the cookie the WebView signs in with."""
    global _core
    if _core is not None:
        return json.dumps(_core["info"])
    os.environ["KITSUNE_PIXEL_DATA"] = str(Path(files_dir) / "data")

    from . import labcms
    labcms.install()  # Pillow on Android has no littleCMS; before idotmatrix imports ImageCms

    from idotmatrix.client import IDotMatrixClient

    from . import fullgif
    fullgif.install()  # Pillow 11 crops the frames of a GIF, and the display then blinks around them

    from . import webp
    webp.install(functools.partial(_decode_webp, bridge))  # Pillow on Android has no libwebp

    from . import android_media, nowplaying, remote
    from .api import Api
    from .device import DeviceService
    from .library import Library
    from .paths import VERSION, data_dir, resource_dir

    folder = data_dir()
    _setup_logging(folder)
    log.info("Kitsune Pixel %s core starting on Android, data in %s", VERSION, folder)

    client_factory = functools.partial(IDotMatrixClient,
                                       transport_factory=functools.partial(AndroidTransport, bridge))
    scanner = functools.partial(_scan, bridge)
    library = Library(folder)
    api = Api(library, device_factory=lambda emit: DeviceService(emit, client_factory=client_factory,
                                                                 scanner=scanner))
    api._headless = True
    playing = api._live.nowplaying = nowplaying.NowPlaying(reader=android_media.Reader(bridge))
    # the Spotify screen follows closely; for the headphones on the other screens a slower look is enough
    playing.pace = lambda: nowplaying.POLL_SECONDS if "spotify" in (api._live.pinned, api._live.showing) else 6.0
    _save_battery(api, bridge)
    settings = library.settings
    config = remote.RemoteConfig(folder)
    server = remote.RemoteServer(api, resource_dir() / "ui", config, api._events,
                                 language=lambda: settings.get("language", "pt-BR"),
                                 local_token=os.urandom(24).hex())
    server.poll = 3.0
    api._remote = server
    for port in PORTS:
        server.port_now = port
        if server.start(host="127.0.0.1"):
            break
    else:
        raise RuntimeError(f"no free port for the interface ({server.error})")

    # the WebView keeps its cookie; a token that is no longer known gets a new one
    token_file = folder / "webview-token"
    try:
        token = token_file.read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if not config.token_ok(token):
        token = config.issue_token()
        token_file.write_text(token, encoding="utf-8")

    api._on_loaded()
    info = {"port": server.port, "cookie": f"{remote.COOKIE}={token}"}
    _core = {"api": api, "server": server, "info": info}
    log.info("core ready on 127.0.0.1:%s", server.port)
    return json.dumps(info)


def stop() -> None:
    """Lets the display go (the service is stopping, or the app was told to quit)."""
    core = _core
    if core is None:
        return
    try:
        core["api"]._shutdown()
    except Exception:
        log.exception("shutdown failed")
