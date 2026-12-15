"""
The Bluetooth side: one asyncio loop on its own thread that owns the iDotMatrix client.

Verified on a 32x32 display (firmware 4.15), 2026-12-08:
- no OS pairing, a plain BLE connect by address works on Windows (1 to 3 s) and with BlueZ on Linux
- slots 0 to 11 cycle by themselves and survive a power cycle
- index 13 ("show now") replaces the cycle until a slot is written again; re-sending an item the device already has
  is acknowledged as finished at once (0.2 s) and brings the cycle back
"""
from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

from bleak import BleakScanner

from idotmatrix.client import IDotMatrixClient
from idotmatrix.connection_manager import ConnectionListener
from idotmatrix.util.device_material import INDEX_SHOW_NOW, SLOTS

STREAM_SHOW_NOW = INDEX_SHOW_NOW  # a streamed picture is shown now, not stored in a slot

log = logging.getLogger(__name__)

NAME_PREFIX = "IDM-"
CONNECT_TIMEOUT = 25
QUIT_PATIENCE = 6  # seconds the app waits, on quitting, for the display to let the link go
COMMAND_TIMEOUT = 10
STREAM_SETTLE_SECONDS = 1.5
HEARTBEAT_SECONDS = 20

Emit = Callable[[str, dict], None]


class DeviceError(Exception):
    """A failure the UI can show as it is (in Portuguese)."""


class DeviceService:
    def __init__(self, emit: Emit, client_factory: Callable[..., Any] = IDotMatrixClient,
                 scanner: Callable[..., Any] | None = None):
        self._emit = emit
        self._client_factory = client_factory
        self._scanner = scanner or (lambda timeout: BleakScanner.discover(timeout=timeout, return_adv=True))
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="ble", daemon=True)
        self._thread.start()
        self._client = None
        self._lock: asyncio.Lock | None = None
        self.address: str | None = None
        self.name: str | None = None
        self.info: dict | None = None
        self.state = "disconnected"  # disconnected | connecting | connected | reconnecting
        self._settle_until = 0.0  # after streamed frames: their late acknowledgements must not meet the next send

    # ---------- plumbing ----------

    def run(self, coro, timeout: float | None = None):
        """Runs a coroutine on the BLE loop and waits for it (called from pywebview's worker threads)."""
        future: Future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout)
        except TimeoutError:
            future.cancel()
            raise DeviceError("A tela demorou demais para responder") from None

    def _guard(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    def _set_state(self, state: str) -> None:
        self.state = state
        self._emit("device", self.snapshot())

    def snapshot(self) -> dict:
        return {"state": self.state, "address": self.address, "name": self.name, "info": self.info}

    def _require_client(self):
        if self._client is None or self.state != "connected":
            raise DeviceError("Conecte a tela primeiro")
        return self._client

    # ---------- scanning and connecting ----------

    async def scan(self, timeout: float = 6.0) -> list[dict]:
        self._emit("scan", {"running": True})
        try:
            found = await self._scanner(timeout)
        except Exception as error:  # adapter off, radio missing...
            raise DeviceError(_bluetooth_hint(error)) from None
        finally:
            self._emit("scan", {"running": False})
        devices = []
        for address, (device, adv) in found.items():
            name = adv.local_name or device.name or ""
            if name.startswith(NAME_PREFIX):
                devices.append({"address": device.address, "name": name, "rssi": adv.rssi})
        devices.sort(key=lambda entry: entry["rssi"], reverse=True)
        return devices

    async def connect(self, address: str, name: str | None = None) -> dict:
        async with self._guard():
            if self._client is not None:
                await self._drop_client()
            self.address, self.name, self.info = address, name or self.name, None
            self._set_state("connecting")
            client = self._client_factory(mac_address=address, install_signal_handlers=False)
            client.add_connection_listener(ConnectionListener(self._on_connected, self._on_disconnected))
            self._client = client
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    await client.connect()
                    info = await client.common.get_device_info()
            except Exception as error:
                await self._drop_client()
                self._set_state("disconnected")
                raise DeviceError(_connect_hint(error)) from None
            size = client.screen_size.value
            self.info = {
                "firmware": info.firmware_version if info else None,
                "width": size[0],
                "height": size[1],
                "locked": bool(info.password_protected) if info else False,
                "screenOn": bool(info.switch_status) if info else True,
            }
            client.set_auto_reconnect(True)
            client.set_heartbeat(HEARTBEAT_SECONDS)
            self._set_state("connected")
            return self.snapshot()

    async def disconnect(self, patience: float = 8) -> dict:
        async with self._guard():
            await self._drop_client(patience=patience)
            self._set_state("disconnected")
            return self.snapshot()

    async def _drop_client(self, patience: float = 8) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        try:
            client.set_auto_reconnect(False)
            client.set_heartbeat(None)
            async with asyncio.timeout(patience):
                await client.disconnect()
        except Exception as error:
            log.warning("disconnect failed: %s", error or type(error).__name__)

    async def _on_connected(self) -> None:
        if self._client is not None and self.state == "reconnecting":
            self._set_state("connected")

    async def _on_disconnected(self) -> None:
        if self._client is not None:
            self._set_state("reconnecting")

    # ---------- commands ----------

    async def _settle(self) -> None:
        delay = self._settle_until - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)

    async def _command(self, action: Callable[[Any], Any]):
        async with self._guard():
            await self._settle()
            client = self._require_client()
            try:
                async with asyncio.timeout(COMMAND_TIMEOUT):
                    return await action(client)
            except DeviceError:
                raise
            except Exception as error:
                raise DeviceError(f"A tela não aceitou o comando ({error})") from None

    async def stream_frame(self, png: bytes) -> None:
        """Puts a picture on the display without waiting for the device to acknowledge it: about three times the
        frames a second of an acknowledged send. The device answers anyway, a little later, so the next ordinary
        send waits a moment for those answers to arrive first."""
        async with self._guard():
            client = self._require_client()
            image = client.image
            packets = image._create_static_image_data_packets(bytearray(png), index=STREAM_SHOW_NOW)
            link = image._connection_manager
            try:
                async with asyncio.timeout(COMMAND_TIMEOUT), link._io_lock:
                    # Every BLE write is answered by the Bluetooth stack, so none of a frame is lost. A frame of more
                    # than one packet sent in a burst came out garbled (the top of the Spotify screen as noise): the
                    # device drops data that arrives too early. It still does not wait for the device's own answer.
                    packets = link._split_oversized_ble_packets(packets, await link.get_max_bytes_per_chunk(True))
                    for i, packet in enumerate(packets):
                        await link._write_chunk(packet, True, all_with_response=True, paced=False,
                                                label=f"stream {i + 1}")
            finally:
                self._settle_until = time.monotonic() + STREAM_SETTLE_SECONDS

    async def command(self, action: Callable[[Any], Any]):
        """Runs one call on the connected client, like the built-in modes need."""
        return await self._command(action)

    async def set_brightness(self, percent: int) -> None:
        percent = min(100, max(5, int(percent)))
        await self._command(lambda client: client.common.set_brightness(percent))

    async def set_power(self, on: bool) -> None:
        await self._command(lambda client: client.common.set_screen_state(bool(on)))
        if self.info is not None:
            self.info["screenOn"] = bool(on)
            self._emit("device", self.snapshot())

    async def set_flip(self, flipped: bool) -> None:
        await self._command(lambda client: client.common.set_screen_flipped(bool(flipped)))

    async def sync_time(self) -> None:
        await self._command(lambda client: client.common.get_device_info())

    async def clear_slots(self, slots: list[int]) -> None:
        slots = sorted({int(slot) for slot in slots if int(slot) in SLOTS})
        if slots:
            await self._command(lambda client: client.materials.clear(slots))

    async def upload(self, gif: bytes, slot: int | None, display_time: int = 10,
                     progress: Callable[[int, int], None] | None = None) -> float:
        """Sends a finished GIF, to a slot (0 to 11) or to be shown now. Returns the seconds it took."""
        if slot is not None and slot not in SLOTS:
            raise DeviceError(f"Slot inválido: {slot}")
        async with self._guard():
            await self._settle()
            client = self._require_client()
            packets = client.gif.create_gif_data_packets(
                gif_data=gif,
                gif_type=INDEX_SHOW_NOW if slot is None else slot,
                time_sign=0,
                display_time=None if slot is None else min(0xFFFF, max(1, int(display_time))),
            )
            started = time.monotonic()
            try:
                # 5 s per 4 KB chunk is the device's own limit, so this only catches a stuck link
                async with asyncio.timeout(30 + 6 * len(packets)):
                    await client.gif._send_packets(packets=packets, response=True, wait_for_ack=True,
                                                   progress=progress)
            except Exception as error:
                raise DeviceError(f"O envio falhou ({error}). Tente de novo.") from None
            return time.monotonic() - started

    def shutdown(self) -> None:
        # quitting: the link is let go and waited for, or the display stays taken after the app is gone (BlueZ keeps
        # an LE link after the process ends, and Windows can too), and the phone or the Deck cannot connect to it
        started = time.monotonic()
        try:
            self.run(self._drop_client(patience=QUIT_PATIENCE), timeout=QUIT_PATIENCE + 1)
            log.info("quit: Bluetooth link let go in %.1f s", time.monotonic() - started)
        except Exception as error:
            log.warning("quit: could not let the Bluetooth link go (%s)", error or type(error).__name__)
        self._loop.call_soon_threadsafe(self._loop.stop)


def _bluetooth_hint(error: Exception) -> str:
    text = str(error)
    lower = text.lower()
    if any(word in lower for word in ("radio", "adapter", "turned off", "not ready", "notready", "powered")):
        if sys.platform == "win32":
            return "O Bluetooth do PC parece desligado. Ligue-o nas configurações do Windows."
        return "O Bluetooth do PC parece desligado. Ligue-o nas configurações do sistema."
    return f"Não consegui procurar telas ({text})"


def _connect_hint(error: Exception) -> str:
    text = str(error) or type(error).__name__
    if isinstance(error, TimeoutError) or "not found" in text.lower() or "was not found" in text.lower():
        return ("A tela não respondeu. Confira se ela está ligada e feche o app iDotMatrix do celular, "
                "porque ele bloqueia outras conexões.")
    return f"Não consegui conectar ({text})"
