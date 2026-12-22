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
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import SimpleNamespace

log = logging.getLogger(__name__)

CONNECT_MS = 20_000
DISCONNECT_MS = 6_000
PORTS = range(47390, 47400)  # the usual one first; another app could hold it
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


def start(files_dir: str, bridge) -> str:
    """Starts the core once per process. Returns JSON: the port and the cookie the WebView signs in with."""
    global _core
    if _core is not None:
        return json.dumps(_core["info"])
    os.environ["KITSUNE_PIXEL_DATA"] = str(Path(files_dir) / "data")

    from . import labcms
    labcms.install()  # Pillow on Android has no littleCMS; before idotmatrix imports ImageCms

    from idotmatrix.client import IDotMatrixClient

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
    api._live.nowplaying = nowplaying.NowPlaying(reader=android_media.Reader(bridge))
    settings = library.settings
    config = remote.RemoteConfig(folder)
    server = remote.RemoteServer(api, resource_dir() / "ui", config, api._events,
                                 language=lambda: settings.get("language", "pt-BR"),
                                 local_token=os.urandom(24).hex())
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
