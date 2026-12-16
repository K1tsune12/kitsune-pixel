"""
The FPS of a game on Linux, from gamescope: the compositor of the Steam Deck's Game Mode (and Bazzite's). It is asked,
over its own Wayland socket, how long the game's last picture took to reach the screen: the number Steam's own
performance overlay is made of. It only reads, needs no root and changes nothing in the game or its launch options. On
a desktop without gamescope there is no such word, and no FPS.
"""
from __future__ import annotations

import logging
import os
import socket
import struct
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

INTERFACE = "gamescope_control"
VERSION = 6  # the first one with the performance query
ASK_PERFORMANCE, PERFORMANCE_STATS = 6, 3  # the request's and the event's places in the protocol
DISPLAY_ID, REGISTRY_ID, SYNC_ID, CONTROL_ID = 1, 2, 3, 4

SAMPLE_SECONDS = 0.6  # how long the pictures are counted
REST_SECONDS = 1.2  # between two counts
STALE_SECONDS = 5.0
IDLE_SECONDS = 15.0  # nobody asked for this long: the link is closed
RETRY_SECONDS = 10.0


def sockets(folder: str | None = None) -> list[str]:
    """Where gamescope may be listening: the name in the environment first, then the usual ones (the Decky plugin's
    core starts outside the session, without that variable)."""
    folder = folder or os.environ.get("XDG_RUNTIME_DIR") or (f"/run/user/{os.getuid()}" if hasattr(os, "getuid") else "")
    if not folder:
        return []
    names = [os.environ.get("GAMESCOPE_WAYLAND_DISPLAY") or "", *(f"gamescope-{i}" for i in range(4))]
    return [str(path) for path in dict.fromkeys(Path(folder) / name for name in names if name) if path.exists()]


def steam_app_id(pid: int, proc: Path = Path("/proc")) -> int | None:
    """The Steam app a process belongs to, from its environment. A shortcut's game id has the app in its top half."""
    try:
        environ = (proc / str(pid) / "environ").read_bytes()
    except OSError:
        return None
    for item in environ.split(b"\0"):
        name, _, value = item.partition(b"=")
        if name == b"SteamGameId" and value.isdigit():
            number = int(value)
            return (number >> 32 if number >> 32 else number) or None
    return None


def rate(frame_times: list[int]) -> int | None:
    """Frames a second from how long each took, in nanoseconds."""
    total = sum(frame_times)
    return round(1e9 * len(frame_times) / total) if total > 0 else None


# ---------- the Wayland side: just enough of the protocol for one question ----------

def message(target: int, opcode: int, payload: bytes = b"") -> bytes:
    return struct.pack("=II", target, (8 + len(payload)) << 16 | opcode) + payload


def string(text: str) -> bytes:
    data = text.encode() + b"\0"
    return struct.pack("=I", len(data)) + data + b"\0" * (-len(data) % 4)


class Link:
    """One connection to gamescope, bound to its control interface."""

    def __init__(self, path: str):
        self._buffer = b""
        self._waiting: set[int] = set()  # apps already asked about: the answer comes with their next picture
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self._socket.settimeout(1.0)
            self._socket.connect(path)
            self._bind()
        except BaseException:
            self.close()
            raise

    def _bind(self) -> None:
        self._socket.sendall(message(DISPLAY_ID, 1, struct.pack("=I", REGISTRY_ID))
                             + message(DISPLAY_ID, 0, struct.pack("=I", SYNC_ID)))
        for target, opcode, data in self._events(time.monotonic() + 2.0):
            if target == REGISTRY_ID and opcode == 0:
                name, size = struct.unpack_from("=II", data)
                version = struct.unpack_from("=I", data, 8 + (size + 3) // 4 * 4)[0]
                if data[8:8 + size - 1] == INTERFACE.encode() and version >= VERSION:
                    self._socket.sendall(message(REGISTRY_ID, 0, struct.pack("=I", name) + string(INTERFACE)
                                                 + struct.pack("=II", VERSION, CONTROL_ID)))
                    return
            elif target == SYNC_ID:
                break
        raise OSError("this gamescope does not tell the frame times")

    def _events(self, until: float):
        while True:
            while len(self._buffer) >= 8:
                target, head = struct.unpack_from("=II", self._buffer)
                size = head >> 16
                if size < 8:
                    raise OSError("gamescope sent nonsense")
                if len(self._buffer) < size:
                    break
                data, self._buffer = self._buffer[8:size], self._buffer[size:]
                if target == DISPLAY_ID and head & 0xffff == 0:
                    raise OSError("gamescope refused the question")
                yield target, head & 0xffff, data
            left = until - time.monotonic()
            if left <= 0:
                return
            self._socket.settimeout(left)
            try:
                data = self._socket.recv(65536)
            except TimeoutError:
                return
            if not data:
                raise OSError("gamescope closed the link")
            self._buffer += data

    def _ask(self, app: int) -> None:
        if app not in self._waiting:
            self._waiting.add(app)
            self._socket.settimeout(1.0)
            self._socket.sendall(message(CONTROL_ID, ASK_PERFORMANCE, struct.pack("=I", app)))

    def frame_times(self, app: int, seconds: float = SAMPLE_SECONDS) -> list[int]:
        """How long each picture of the app took over the next moments; empty when it drew none."""
        times = []
        self._ask(app)
        for target, opcode, data in self._events(time.monotonic() + seconds):
            if target == CONTROL_ID and opcode == PERFORMANCE_STATS:
                which, low, high = struct.unpack("=III", data[:12])
                self._waiting.discard(which)
                if which == app:
                    times.append(high << 32 | low)
                    self._ask(app)
        return times

    def close(self) -> None:
        self._socket.close()


class FrameRate:
    """Counts a game's FPS in the background, a moment at a time, for as long as someone asks."""

    def __init__(self, connect=None):
        self._connect = connect or self._open  # swapped in tests
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()
        self._app: int | None = None
        self._asked_at = 0.0
        self._fps: int | None = None
        self._fps_at = 0.0

    @property
    def available(self) -> bool:
        return bool(sockets())

    @staticmethod
    def _open():
        for path in sockets():
            try:
                return Link(path)
            except OSError as error:
                log.debug("gamescope at %s: %s", path, error)
        return None

    def fps(self, app: int) -> int | None:
        """The app's FPS so far (None at first, and while it draws nothing)."""
        now = time.monotonic()
        with self._lock:
            if app != self._app:
                self._app, self._fps = app, None
            self._asked_at = now
            if self._thread is None:
                self._wake.clear()
                self._thread = threading.Thread(target=self._run, name="gamescope-fps", daemon=True)
                self._thread.start()
            return self._fps if now - self._fps_at < STALE_SECONDS else None

    def stop(self) -> None:
        with self._lock:
            self._app, self._fps = None, None
        self._wake.set()

    def _done(self) -> int | None:
        """The app to count, or None when this thread should end (then a later question starts another)."""
        with self._lock:
            if self._app is None or time.monotonic() - self._asked_at > IDLE_SECONDS:
                self._thread = None
                return None
            return self._app

    def _run(self) -> None:
        link = None
        while (app := self._done()) is not None:
            rest = REST_SECONDS
            try:
                link = link or self._connect()
                if link is None:
                    rest = RETRY_SECONDS
                else:
                    value = rate(link.frame_times(app))
                    with self._lock:
                        if app == self._app:
                            self._fps, self._fps_at = value, time.monotonic()
            except (OSError, struct.error) as error:
                log.debug("gamescope: %s", error)
                if link is not None:
                    link.close()
                link, rest = None, RETRY_SECONDS
            self._wake.wait(rest)
            self._wake.clear()
        if link is not None:
            link.close()
