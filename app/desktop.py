"""Windows integration: start with Windows, the tray icon and bringing the running copy forward."""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from pathlib import Path

from .paths import APP_NAME

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
TRAY_ARG = "--tray"
SHOW_EVENT = "KitsunePixelShowWindow"
LANGUAGES = ("pt-BR", "en", "es")

TRAY_TEXT = {
    "pt-BR": {"open": "Abrir Kitsune Pixel", "quit": "Sair"},
    "en": {"open": "Open Kitsune Pixel", "quit": "Quit"},
    "es": {"open": "Abrir Kitsune Pixel", "quit": "Salir"},
}


# ---------- start with Windows ----------

def autostart_command() -> str | None:
    """What the Run key should start, or None when running from sources (there is no app to start)."""
    if not getattr(sys, "frozen", False):
        return None
    return f'"{Path(sys.executable)}" {TRAY_ARG}'


def autostart_enabled(winreg=None) -> bool:
    winreg = winreg or _winreg()
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(value)
    except OSError:
        return False


def set_autostart(enabled: bool, winreg=None, command: str | None = None) -> bool:
    winreg = winreg or _winreg()
    if winreg is None:
        raise RuntimeError("Só funciona no Windows")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            command = command or autostart_command()
            if not command:
                raise RuntimeError("Iniciar com o Windows só funciona no app instalado")
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
    return autostart_enabled(winreg)


def refresh_autostart(winreg=None) -> None:
    """The app may have moved since the Run value was written: point it at this copy again."""
    winreg = winreg or _winreg()
    command = autostart_command()
    if winreg is None or not command or not autostart_enabled(winreg):
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        current, _ = winreg.QueryValueEx(key, APP_NAME)
    if current != command:
        set_autostart(True, winreg, command)


def _winreg():
    if sys.platform != "win32":
        return None
    import winreg
    return winreg


# ---------- one running copy ----------

def claim_single_instance() -> bool:
    """True for the first copy. A second copy asks the first to show its window and quits."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW(None, False, "KitsunePixelSingleInstance")
    if kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return True
    event = kernel32.OpenEventW(0x0002, False, SHOW_EVENT)  # EVENT_MODIFY_STATE
    if event:
        kernel32.SetEvent(event)
        kernel32.CloseHandle(event)
    return False


def listen_for_show(callback) -> None:
    """Calls back whenever another copy is started, so the running one comes forward instead."""
    if sys.platform != "win32":
        return
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateEventW.restype = ctypes.c_void_p
    event = kernel32.CreateEventW(None, False, False, SHOW_EVENT)  # auto reset
    if not event:
        return

    def wait() -> None:
        while kernel32.WaitForSingleObject(ctypes.c_void_p(event), 0xFFFFFFFF) == 0:
            try:
                callback()
            except Exception:
                log.exception("could not show the window")

    threading.Thread(target=wait, name="show-listener", daemon=True).start()


# ---------- tray ----------

class Tray:
    def __init__(self, icon_image, on_open, on_quit, language: str = "pt-BR"):
        self._image = icon_image
        self._on_open = on_open
        self._on_quit = on_quit
        self._language = language
        self._icon = None

    def start(self) -> None:
        try:
            import pystray
        except Exception:
            log.exception("tray is not available")
            return
        self._pystray = pystray
        self._icon = pystray.Icon("kitsune-pixel", self._image, APP_NAME, menu=self._menu())
        self._icon.run_detached()

    def _menu(self):
        pystray = self._pystray
        text = TRAY_TEXT.get(self._language, TRAY_TEXT["pt-BR"])
        return pystray.Menu(
            pystray.MenuItem(text["open"], lambda: self._on_open(), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(text["quit"], lambda: self._on_quit()),
        )

    def set_language(self, language: str) -> None:
        self._language = language
        if self._icon is not None:
            self._icon.menu = self._menu()
            self._icon.update_menu()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                log.exception("could not stop the tray icon")
            self._icon = None


class WindowKeeper:
    """Hides the window to the tray when minimized or closed, as the settings say, and brings it back."""

    def __init__(self, window, settings):
        self._window = window
        self._settings = settings
        self.quitting = False

    def show(self) -> None:
        self._window.show()
        self._window.restore()

    def on_closing(self):
        if self.quitting or not self._settings.get("closeToTray", False):
            return True
        self._window.hide()
        return False

    def on_minimized(self) -> None:
        if self._settings.get("minimizeToTray", False) and not self.quitting:
            self._window.hide()

    def quit(self) -> None:
        self.quitting = True
        self._window.destroy()
