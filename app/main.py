from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler

import webview

from . import desktop, remote, samples
from .api import Api
from .library import Library
from .paths import APP_ID, APP_NAME, LINUX, VERSION, data_dir, resource_dir


def _setup_logging(folder) -> None:
    handler = RotatingFileHandler(folder / "kitsune-pixel.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger("bleak").setLevel(logging.WARNING)


def _web_caches(folder) -> list:
    """The web engine's HTTP caches: WebView2's in the data folder, Qt WebEngine's under ~/.cache on Linux."""
    if LINUX:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        return [cache / APP_ID / "QtWebEngine"]
    profile = folder / "webview" / "EBWebView" / "Default"
    return [profile / "Cache", profile / "Code Cache"]


def _drop_stale_ui_cache(folder) -> None:
    """The web engine keeps the UI files in its HTTP cache and may serve old ones after an update: clear it when they
    change."""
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
    for cache in _web_caches(folder):
        shutil.rmtree(cache, ignore_errors=True)
    stamp_file.write_text(stamp, encoding="utf-8")
    logging.info("UI files changed, cleared the web cache")


def _prepare_linux_gui(folder) -> None:
    """pywebview on Linux runs on Qt WebEngine (bundled with the app, so nothing else has to be installed). The Qt
    backend reads its storage folder when it is imported, so that is set first; the application name decides where
    Qt keeps its cache, and the desktop file name lets Wayland desktops find the window's icon."""
    os.environ.setdefault("PYWEBVIEW_GUI", "qt")
    webview._state["storage_path"] = str(folder / "webview")
    try:
        from qtpy import QtWidgets
        QtWidgets.QApplication.setApplicationName(APP_ID)
        QtWidgets.QApplication.setDesktopFileName(APP_ID)
    except Exception:
        logging.exception("Qt is not available")


def _window_icon(folder) -> str | None:
    """A PNG of the fox for the window and taskbar on Linux (Windows takes it from the exe)."""
    if not LINUX:
        return None
    path = folder / "icon.png"
    try:
        # written on every start: a copy kept from an older version would still show that version's fox
        samples.fox_frame(transparent=True).resize((256, 256), 0).save(path)  # 0: nearest, hard pixel edges
        return str(path)
    except OSError:
        return None


def _http_port() -> int | None:
    """pywebview serves the UI on a fixed port (42001) so the page keeps its storage. A copy with its own data folder
    (tests, development) gets a port of its own, or its window could load the other copy's UI."""
    override = os.environ.get("KITSUNE_PIXEL_DATA")
    return 42100 + int(hashlib.sha1(override.encode()).hexdigest(), 16) % 800 if override else None


def main() -> None:
    # two copies would fight over the Bluetooth link: a second start brings the first one forward
    if not desktop.claim_single_instance():
        return
    folder = data_dir()
    _setup_logging(folder)
    logging.info("%s %s starting, data in %s", APP_NAME, VERSION, folder)
    desktop.use_system_certificates()
    if LINUX:
        _prepare_linux_gui(folder)
    _drop_stale_ui_cache(folder)
    library = Library(folder)
    api = Api(library)
    settings = library.settings
    hidden = desktop.TRAY_ARG in sys.argv[1:] and settings.get("startHidden", True)
    try:
        desktop.refresh_autostart()
    except OSError:
        logging.exception("could not refresh the start with the system entry")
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

    def show_window() -> None:
        keeper.show()
        api._live.refresh_weather()  # opening it shows today's weather, not the last fetch's

    tray = desktop.make_tray(samples.fox_frame(transparent=True).resize((64, 64)), show_window, keeper.quit,
                        settings.get("language", "pt-BR"))
    api._attach(window)
    api._desktop = (keeper, tray)
    server = remote.RemoteServer(api, resource_dir() / "ui", remote.RemoteConfig(folder), api._events,
                                 language=lambda: settings.get("language", "pt-BR"))
    api._remote = server
    if server.config.enabled:
        server.start()
    window.events.loaded += api._on_loaded
    window.events.closing += keeper.on_closing
    window.events.minimized += keeper.on_minimized
    window.events.restored += lambda: api._live.refresh_weather()  # back from the taskbar
    if LINUX:  # Qt there
        window.events.shown += lambda: desktop.watch_maximized_minimize(window, keeper.on_minimized)
    window.events.closed += tray.stop  # the icon goes first, so quitting looks done at once
    window.events.closed += api._shutdown
    desktop.listen_for_show(show_window)
    desktop.watch_display(api._monitor_changed)
    desktop.watch_sleep(api._sleep_changed)
    tray.start()
    keeper.tray_ok = tray.running
    webview.start(debug=bool(os.environ.get("KITSUNE_PIXEL_DEBUG")), private_mode=False, http_port=_http_port(),
                  storage_path=str(folder / "webview"), icon=_window_icon(folder))
    # the window is gone: the Bluetooth link is let go (or the closed event's call to this finishes), then the process
    # ends for good, so no leftover thread keeps the display taken
    api._shutdown()
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
