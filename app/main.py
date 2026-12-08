from __future__ import annotations

import ctypes
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

import webview

from .api import Api
from .library import Library
from .paths import APP_NAME, data_dir, resource_dir

VERSION = "1.0.0"


def _single_instance() -> bool:
    """Two copies would fight over the Bluetooth link, so a second start only brings a message."""
    if sys.platform != "win32":
        return True
    ctypes.windll.kernel32.CreateMutexW(None, False, "KitsunePixelSingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        ctypes.windll.user32.MessageBoxW(None, "O Kitsune Pixel já está aberto.", APP_NAME, 0x40)
        return False
    return True


def _setup_logging(folder) -> None:
    handler = RotatingFileHandler(folder / "kitsune-pixel.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger("bleak").setLevel(logging.WARNING)


def main() -> None:
    if not _single_instance():
        return
    folder = data_dir()
    _setup_logging(folder)
    logging.info("%s %s starting, data in %s", APP_NAME, VERSION, folder)
    library = Library(folder)
    api = Api(library)
    window = webview.create_window(
        APP_NAME,
        url=str(resource_dir() / "ui" / "index.html"),
        js_api=api,
        width=1400,
        height=880,
        min_size=(1120, 720),
        background_color="#0c0a10",
    )
    api._attach(window)
    window.events.loaded += api._on_loaded
    window.events.closed += api._shutdown
    webview.start(debug=bool(os.environ.get("KITSUNE_PIXEL_DEBUG")), private_mode=False,
                  storage_path=str(folder / "webview"))


if __name__ == "__main__":
    main()
