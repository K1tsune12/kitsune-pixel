"""
Decky backend of Kitsune Pixel: runs the windowless core (bin/kitsune-pixel-core, app/headless.py in the main
repository) as the Deck's user and passes the panel's calls to it over 127.0.0.1.

The core shares its data folder and its one-copy rule with the desktop app: while the app is open (Desktop Mode)
the core waits, and opening the app while the core runs makes the core step aside. A watchdog starts the core again
once the display is free, or after a crash (with a growing pause).
"""
import asyncio
import json
import os
import pwd
import secrets
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request

import decky

CORE = os.path.join(decky.DECKY_PLUGIN_DIR, "bin", "kitsune-pixel-core", "kitsune-pixel-core")
SETTINGS_FILE = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")
APP_ID = "kitsune-pixel"
DEFAULT_PORT = 47390
# Linux lends ports from 32768 up to any outgoing connection, so now and then another program sits on ours for a
# minute or more: these are below that range
SPARE_PORTS = range(27390, 27400)
EXIT_BUSY = 3
WATCH_SECONDS = 4
CALL_TIMEOUT = 40  # a scan takes up to 30 s


def _user():
    try:
        return pwd.getpwnam(decky.DECKY_USER)
    except (KeyError, TypeError):
        return pwd.getpwuid(os.getuid())


def _data_dir() -> str:
    return os.path.join(decky.DECKY_USER_HOME, ".local", "share", APP_ID)


def _port() -> int:
    try:
        with open(os.path.join(_data_dir(), "remote.json"), encoding="utf-8") as f:
            port = int(json.load(f).get("port") or DEFAULT_PORT)
        return port if 1024 <= port <= 65535 else DEFAULT_PORT
    except (OSError, ValueError, TypeError, AttributeError):
        return DEFAULT_PORT


def _free_port(wanted: int) -> int:
    """The port to start the core on: the wanted one, or a spare one for this run when it is taken."""
    for port in (wanted, *SPARE_PORTS):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the core's own server does
                probe.bind(("0.0.0.0", port))
            return port
        except OSError:
            continue
    return wanted


def app_running(uid: int) -> bool:
    """The desktop app (or a core) holds the one-copy socket: connecting does not disturb it."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(f"\0{APP_ID}-{uid}")
            client.sendall(b"ping")
        return True
    except OSError:
        return False


def load_settings() -> dict:
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(settings, f)
    os.replace(tmp, SETTINGS_FILE)


class CallError(Exception):
    pass


class Core:
    """The core process: started, watched and stopped here."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.token = ""
        self.port = DEFAULT_PORT
        self.state = "stopped"  # stopped, starting, running, busy, error, missing
        self.error = ""
        self.failures = 0
        self.retry_at = 0.0
        self.log_file = None

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _env(self, user) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LD_", "PYTHON", "_MEI"))}
        original = os.environ.get("LD_LIBRARY_PATH_ORIG")
        if original:
            env["LD_LIBRARY_PATH"] = original
        env.update({"HOME": user.pw_dir, "USER": user.pw_name, "LOGNAME": user.pw_name,
                    "XDG_RUNTIME_DIR": f"/run/user/{user.pw_uid}",
                    "KITSUNE_PIXEL_LOCAL_TOKEN": self.token, "KITSUNE_PIXEL_PORT": str(self.port)})
        env.pop("XDG_DATA_HOME", None)  # the app's own default: ~/.local/share/kitsune-pixel
        env.pop("KITSUNE_PIXEL_DATA", None)
        return env

    def start(self) -> None:
        if self.alive():
            return
        if not os.path.isfile(CORE):
            self.state, self.error = "missing", CORE
            return
        user = _user()
        if app_running(user.pw_uid):
            self.state, self.error = "busy", ""
            return
        self.token = secrets.token_urlsafe(32)
        wanted = _port()
        self.port = _free_port(wanted)
        if self.port != wanted:
            decky.logger.warning("port %s is taken, using %s this time", wanted, self.port)
        extra = {}
        if os.getuid() == 0:  # Decky may run us as root: the core belongs to the Deck's user (Bluetooth, files)
            extra = {"user": user.pw_uid, "group": user.pw_gid, "extra_groups": os.getgrouplist(user.pw_name,
                                                                                                user.pw_gid)}
        if self.log_file is None:
            self.log_file = open(os.path.join(decky.DECKY_PLUGIN_LOG_DIR, "core-output.log"), "ab")
        decky.logger.info("starting the core on port %s", self.port)
        self.proc = subprocess.Popen([CORE], env=self._env(user), cwd=user.pw_dir, stdin=subprocess.DEVNULL,
                                     stdout=self.log_file, stderr=self.log_file, start_new_session=True, **extra)
        self.state, self.error = "starting", ""

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        self.state = "stopped"
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.send_signal(signal.SIGTERM)  # the core lets the Bluetooth link go first
            proc.wait(12)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(3)
        except OSError:
            pass

    def watch(self, wanted: bool) -> None:
        """Called every few seconds: keeps the core running while the user wants it."""
        if not wanted:
            if self.alive():
                self.stop()
            self.state = "stopped"
            return
        if self.alive():
            if self.state == "starting" and self.ping():
                self.state, self.failures = "running", 0
            return
        if self.proc is not None:  # it ended on its own
            code = self.proc.returncode
            self.proc = None
            if code in (0, EXIT_BUSY):  # it stepped aside for the app, or the app was already open
                self.state = "busy"
            else:
                self.failures += 1
                self.state, self.error = "error", f"exit {code}"
                self.retry_at = time.monotonic() + min(300, 5 * 2 ** min(self.failures, 6))
                decky.logger.warning("the core ended with %s, next try in %.0f s", code,
                                     self.retry_at - time.monotonic())
        if time.monotonic() < self.retry_at:
            return
        self.start()

    def ping(self) -> bool:
        try:
            self.call("quick_state", [], timeout=3)
            return True
        except Exception:
            return False

    def call(self, name: str, args: list, timeout: float = CALL_TIMEOUT):
        if not self.alive():
            raise CallError("core not running")
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/{name}", data=json.dumps(args).encode(), method="POST",
            headers={"Content-Type": "application/json", "X-KP": "1", "X-KP-Token": self.token,
                     "X-KP-Client": "decky"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read() or b"{}").get("result")
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read() or b"{}").get("error")
            except ValueError:
                message = None
            raise CallError(message or f"HTTP {error.code}") from None
        except (urllib.error.URLError, OSError) as error:
            raise CallError(str(getattr(error, "reason", error))) from None


class Plugin:
    core: Core = None
    settings: dict = None
    watcher = None

    def _wanted(self) -> bool:
        return bool(self.settings.get("enabled", True))

    async def _watch(self):
        while True:
            try:
                await asyncio.to_thread(self.core.watch, self._wanted())
            except Exception:
                decky.logger.exception("watchdog failed")
            await asyncio.sleep(WATCH_SECONDS)

    # ---------- called by the panel ----------

    async def status(self) -> dict:
        core = self.core
        return {"enabled": self._wanted(), "state": core.state, "error": core.error, "port": core.port,
                "version": decky.DECKY_PLUGIN_VERSION}

    async def set_enabled(self, enabled: bool) -> dict:
        self.settings["enabled"] = bool(enabled)
        save_settings(self.settings)
        self.core.retry_at = 0.0
        self.core.failures = 0
        await asyncio.to_thread(self.core.watch, self._wanted())
        return await self.status()

    async def retry(self) -> dict:
        self.core.retry_at = 0.0
        await asyncio.to_thread(self.core.watch, self._wanted())
        return await self.status()

    async def call(self, name: str, args: list | None = None):
        """One call of the app's API; errors come back as {"error": text} so the panel can show them."""
        try:
            return {"result": await asyncio.to_thread(self.core.call, str(name), list(args or []))}
        except CallError as error:
            return {"error": str(error)}

    async def full_link(self) -> str | None:
        """The whole interface for Steam's browser: the sign-in code goes in the link, like the phone's QR."""
        try:
            info = await asyncio.to_thread(self.core.call, "remote_info", [])
        except CallError:
            return None
        return f"http://127.0.0.1:{self.core.port}/?code={info.get('code')}"

    # ---------- Decky ----------

    async def _main(self):
        self.settings = load_settings()
        self.core = Core()
        self.watcher = asyncio.get_event_loop().create_task(self._watch())
        decky.logger.info("Kitsune Pixel plugin %s loaded", decky.DECKY_PLUGIN_VERSION)

    async def _unload(self):
        if self.watcher:
            self.watcher.cancel()
        if self.core:
            await asyncio.to_thread(self.core.stop)
        decky.logger.info("Kitsune Pixel plugin unloaded")

    async def _uninstall(self):
        pass  # the library lives in the app's data folder, shared with the desktop app: it stays
