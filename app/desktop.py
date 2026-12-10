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


# ---------- the monitor turning off ----------

WM_POWERBROADCAST = 0x0218
PBT_POWERSETTINGCHANGE = 0x8013
# GUID_CONSOLE_DISPLAY_STATE: 0 off, 1 on, 2 dimmed
DISPLAY_STATE_GUID = (0x6FE69556, 0x704A, 0x47A0, (0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47))


def display_state(code: int) -> bool | None:
    """True when the monitor came on, False when Windows turned it off, None for dimmed (no change)."""
    return {0: False, 1: True}.get(code)


def watch_display(callback) -> None:
    """Calls back with True or False whenever Windows turns the monitor on or off (it also reports the state at once).

    A message-only window receives the notice, so nothing is polled."""
    if sys.platform != "win32":
        return
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    class POWERBROADCAST_SETTING(ctypes.Structure):
        _fields_ = [("PowerSetting", GUID), ("DataLength", wintypes.DWORD), ("Data", wintypes.DWORD)]

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
    user32.RegisterPowerSettingNotification.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.DWORD]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]

    def proc(hwnd, msg, wparam, lparam):
        if msg == WM_POWERBROADCAST and wparam == PBT_POWERSETTINGCHANGE and lparam:
            setting = ctypes.cast(lparam, ctypes.POINTER(POWERBROADCAST_SETTING)).contents
            state = display_state(setting.Data)
            if state is not None:
                threading.Thread(target=_safe_call, args=(callback, state), name="display-state", daemon=True).start()
            return 1
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run() -> None:
        wndproc = WNDPROC(proc)  # kept alive by this frame for the whole loop
        cls = WNDCLASSW(lpfnWndProc=wndproc, lpszClassName="KitsunePixelDisplayWatch")
        if not user32.RegisterClassW(ctypes.byref(cls)):
            log.warning("display watch: RegisterClassW failed (%s)", ctypes.get_last_error())
            return
        hwnd = user32.CreateWindowExW(0, cls.lpszClassName, "", 0, 0, 0, 0, 0,
                                      wintypes.HWND(-3), None, None, None)  # HWND_MESSAGE
        if not hwnd:
            log.warning("display watch: CreateWindowExW failed (%s)", ctypes.get_last_error())
            return
        d1, d2, d3, d4 = DISPLAY_STATE_GUID
        guid = GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))
        if not user32.RegisterPowerSettingNotification(hwnd, ctypes.byref(guid), 0):  # DEVICE_NOTIFY_WINDOW_HANDLE
            log.warning("display watch: RegisterPowerSettingNotification failed (%s)", ctypes.get_last_error())
            return
        log.info("display watch: listening for the monitor turning on and off")
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=run, name="display-watch", daemon=True).start()


def _safe_call(callback, *args) -> None:
    try:
        callback(*args)
    except Exception:
        log.exception("display watch callback failed")


# ---------- tray ----------

def dark_menus() -> None:
    """Draws this app's Windows menus (the tray's) dark, through uxtheme's unnamed SetPreferredAppMode export."""
    if sys.platform != "win32":
        return
    try:
        uxtheme = ctypes.WinDLL("uxtheme")
        set_preferred_app_mode = uxtheme[135]
        set_preferred_app_mode.argtypes = [ctypes.c_int]
        set_preferred_app_mode(2)  # force dark
        uxtheme[136]()  # FlushMenuThemes
    except (OSError, AttributeError):
        log.info("dark menus are not available on this Windows")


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
        dark_menus()
        self._icon = pystray.Icon("kitsune-pixel", self._image, APP_NAME, menu=self._menu())
        self._icon.run_detached()

    def _menu(self):
        pystray = self._pystray
        text = TRAY_TEXT.get(self._language, TRAY_TEXT["pt-BR"])
        return pystray.Menu(
            pystray.MenuItem(text["open"], lambda: self._on_open(), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(text["quit"], lambda: self._quit()),
        )

    def _quit(self) -> None:
        self.stop()
        self._on_quit()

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


WINDOW_DEFAULT = (1400, 880)
WINDOW_MIN = (1120, 720)


def window_geometry(saved, screens) -> dict:
    """Where the window opens: as it was left, unless that place is off every screen now (a monitor was unplugged).

    screens is a list of (x, y, width, height). The result has width and height, and x and y only when kept."""
    out = {"width": WINDOW_DEFAULT[0], "height": WINDOW_DEFAULT[1], "maximized": False}
    if not isinstance(saved, dict):
        return out
    try:
        width, height = int(saved["width"]), int(saved["height"])
        x, y = int(saved["x"]), int(saved["y"])
    except (KeyError, TypeError, ValueError):
        return out
    out["maximized"] = bool(saved.get("maximized"))
    out["width"], out["height"] = max(WINDOW_MIN[0], width), max(WINDOW_MIN[1], height)
    # the title bar has to be on a screen, or the window could not be dragged back
    grab_x, grab_y = x + min(120, out["width"] // 2), y + 12
    if any(sx <= grab_x < sx + sw and sy <= grab_y < sy + sh for sx, sy, sw, sh in screens):
        out["x"], out["y"] = x, y
    return out


class WindowKeeper:
    """Hides the window to the tray when minimized or closed, as the settings say, and brings it back.

    It also remembers the window's size and place (saved a second after it stops changing, and on closing)."""

    def __init__(self, window, settings, save=None):
        self._window = window
        self._settings = settings
        self._save = save
        self.quitting = False
        saved = settings.get("window") if isinstance(settings.get("window"), dict) else {}
        self.bounds = dict(saved)
        self.maximized = bool(saved.get("maximized"))
        self.minimized = False
        self._timer: threading.Timer | None = None

    def bind(self) -> None:
        events = self._window.events
        events.resized += self.on_resized
        events.moved += self.on_moved
        events.maximized += self.on_maximized
        events.restored += self.on_restored  # minimized is bound in main, where hiding to the tray is set up

    def on_resized(self, width, height) -> None:
        if self.maximized or self.minimized or width < 200 or height < 200:
            return
        self.bounds.update(width=int(width), height=int(height))
        self._later()

    def on_moved(self, x, y) -> None:
        if self.maximized or self.minimized or x <= -10000 or y <= -10000:  # a minimized window sits at -32000
            return
        self.bounds.update(x=int(x), y=int(y))
        self._later()

    def on_maximized(self) -> None:
        self.maximized, self.minimized = True, False
        self._later()

    def on_restored(self) -> None:
        if self.minimized:
            self.minimized = False  # back from the taskbar, to whatever it was before
            return
        self.maximized = False
        self._later()

    def _later(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(1.0, self.save)
        self._timer.daemon = True
        self._timer.start()

    def save(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if not {"x", "y", "width", "height"} <= self.bounds.keys():
            return
        value = {**{k: self.bounds[k] for k in ("x", "y", "width", "height")}, "maximized": self.maximized}
        if self._settings.get("window") == value:
            return
        self._settings["window"] = value
        if self._save:
            try:
                self._save()
            except OSError:
                log.exception("could not save the window's place")

    def show(self) -> None:
        self._window.show()
        self._window.restore()

    def on_closing(self):
        self.save()
        if self.quitting or not self._settings.get("closeToTray", False):
            return True
        self._window.hide()
        return False

    def on_minimized(self) -> None:
        self.minimized = True
        if self._settings.get("minimizeToTray", False) and not self.quitting:
            self._window.hide()

    def quit(self) -> None:
        self.quitting = True
        self.save()
        self._window.destroy()
