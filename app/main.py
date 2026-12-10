from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sys
from logging.handlers import RotatingFileHandler

import webview

from . import desktop, samples
from .api import Api
from .library import Library
from .paths import APP_NAME, VERSION, data_dir, resource_dir



def _setup_logging(folder) -> None:
    handler = RotatingFileHandler(folder / "kitsune-pixel.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger("bleak").setLevel(logging.WARNING)


def _drop_stale_ui_cache(folder) -> None:
    """WebView2 keeps the UI files in its HTTP cache and may serve old ones after an update: clear it when they change."""
    ui = resource_dir() / "ui"
    digest = hashlib.sha1()
    for path in sorted(ui.rglob("*")):
        if path.is_file():
            stat = path.stat()
            digest.update(f"{path.relative_to(ui)}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    stamp_file = folder / "ui-stamp.txt"
    stamp = digest.hexdigest()
    try:
        if stamp_file.read_text(encoding="utf-8") == stamp:
            return
    except OSError:
        pass
    profile = folder / "webview" / "EBWebView" / "Default"
    for name in ("Cache", "Code Cache"):
        shutil.rmtree(profile / name, ignore_errors=True)
    stamp_file.write_text(stamp, encoding="utf-8")
    logging.info("UI files changed, cleared the web cache")


def main() -> None:
    # two copies would fight over the Bluetooth link: a second start brings the first one forward
    if not desktop.claim_single_instance():
        return
    folder = data_dir()
    _setup_logging(folder)
    logging.info("%s %s starting, data in %s", APP_NAME, VERSION, folder)
    _drop_stale_ui_cache(folder)
    library = Library(folder)
    api = Api(library)
    settings = library.settings
    hidden = desktop.TRAY_ARG in sys.argv[1:] and settings.get("startHidden", True)
    try:
        desktop.refresh_autostart()
    except OSError:
        logging.exception("could not refresh the start with Windows entry")
    try:
        screens = [(s.x, s.y, s.width, s.height) for s in webview.screens]
    except Exception:
        screens = []
    place = desktop.window_geometry(settings.get("window"), screens)
    window = webview.create_window(
        APP_NAME,
        url=str(resource_dir() / "ui" / "index.html"),
        js_api=api,
        width=place["width"],
        height=place["height"],
        x=place.get("x"),
        y=place.get("y"),
        maximized=place["maximized"],
        min_size=desktop.WINDOW_MIN,
        background_color="#0c0a10",
        hidden=hidden,
    )
    keeper = desktop.WindowKeeper(window, settings, library.save_settings)
    keeper.bind()
    tray = desktop.Tray(samples.fox_frame(transparent=True).resize((64, 64)), keeper.show, keeper.quit,
                        settings.get("language", "pt-BR"))
    api._attach(window)
    api._desktop = (keeper, tray)
    window.events.loaded += api._on_loaded
    window.events.closing += keeper.on_closing
    window.events.minimized += keeper.on_minimized
    window.events.closed += tray.stop  # the icon goes first, so quitting looks done at once
    window.events.closed += api._shutdown
    desktop.listen_for_show(keeper.show)
    desktop.watch_display(api._monitor_changed)
    tray.start()
    webview.start(debug=bool(os.environ.get("KITSUNE_PIXEL_DEBUG")), private_mode=False,
                  storage_path=str(folder / "webview"))


if __name__ == "__main__":
    main()
