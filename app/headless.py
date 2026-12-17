"""
Kitsune Pixel without a window: the core the Decky plugin runs on a Steam Deck or another SteamOS-like machine, where
Game Mode has no desktop for the app's window.

It keeps the display going exactly like the app does (playlist, live screens, the gamer screen during games) and
serves the interface over HTTP (remote.py). The plugin starts it with a token in KITSUNE_PIXEL_LOCAL_TOKEN and calls
it through 127.0.0.1 with that token; phones and other computers get in with the usual code once the remote is on.

It shares the data folder and the one-copy rule with the app: if the app is already open the core does not start
(exit code 3), and if the app is opened while the core runs, the core lets the display go and quits so the window
takes over (exit code 0 after a "yield"). It also quits when the plugin that started it is gone.
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import threading
from logging.handlers import RotatingFileHandler

from . import desktop, remote
from .api import Api
from .library import Library
from .paths import APP_NAME, VERSION, data_dir, resource_dir

TOKEN_ENV = "KITSUNE_PIXEL_LOCAL_TOKEN"
PORT_ENV = "KITSUNE_PIXEL_PORT"  # the port for this run, when the plugin found the usual one taken
EXIT_BUSY = 3  # the app (or another core) already has the display
EXIT_NO_PORT = 4  # the HTTP port is taken
EXIT_NO_TOKEN = 2


def _setup_logging(folder) -> None:
    handler = RotatingFileHandler(folder / "kitsune-pixel-core.log", maxBytes=1_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger("bleak").setLevel(logging.WARNING)


def main(environ=os.environ) -> int:
    token = environ.get(TOKEN_ENV, "").strip()
    if len(token) < 16:
        print(f"{TOKEN_ENV} must hold the token the plugin calls with", file=sys.stderr)
        return EXIT_NO_TOKEN
    if not desktop.claim_single_instance(notify=False):
        print("Kitsune Pixel is already running", file=sys.stderr)
        return EXIT_BUSY
    folder = data_dir()
    _setup_logging(folder)
    logging.info("%s %s core starting, data in %s", APP_NAME, VERSION, folder)
    desktop.use_system_certificates()

    library = Library(folder)
    api = Api(library)
    api._headless = True
    settings = library.settings
    server = remote.RemoteServer(api, resource_dir() / "ui", remote.RemoteConfig(folder), api._events,
                                 language=lambda: settings.get("language", "pt-BR"), local_token=token)
    port = environ.get(PORT_ENV, "")
    if port.isdigit() and 1024 <= int(port) <= 65535:
        server.port_now = int(port)
    api._remote = server
    if not server.start():
        logging.error("core: no port, quitting")
        return EXIT_NO_PORT

    done = threading.Event()

    def step_aside() -> bytes:
        logging.info("the app was opened: leaving the display to it")
        done.set()
        return desktop.YIELD

    def stop(signum, _frame) -> None:
        logging.info("core: signal %s, stopping", signum)
        done.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    desktop.listen_for_show(step_aside)
    desktop.watch_display(api._monitor_changed)
    desktop.watch_sleep(api._sleep_changed)
    api._on_loaded()
    print(f"ready {server.port}", flush=True)
    parent = os.getppid()
    while not done.wait(1):
        if os.getppid() != parent:  # the plugin went away without stopping us (a Decky reinstall can do that)
            logging.info("core: the plugin is gone, stopping")
            break
    try:
        api._shutdown()  # lets the Bluetooth link go before the instance socket closes with the process
    except Exception:
        logging.exception("core: shutdown failed")
    logging.info("core: stopped")
    return 0
