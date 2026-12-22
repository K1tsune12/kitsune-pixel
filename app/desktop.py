"""Desktop integration: start with the system, the tray icon, bringing the running copy forward and following the
monitor. Windows uses the registry, a named event and pystray; Linux uses an XDG autostart entry, a local socket and
Qt's tray icon (the window is Qt there too)."""
from __future__ import annotations

import ctypes
import hashlib
import io
import logging
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

from .paths import APP_ID, APP_NAME, LINUX, WINDOWS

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


# ---------- start with the system ----------

def autostart_command() -> str | None:
    """What starts the app at login, or None when running from sources (there is no app to start)."""
    if not getattr(sys, "frozen", False):
        return None
    if WINDOWS:
        return f'"{Path(sys.executable)}" {TRAY_ARG}'
    target = os.environ.get("APPIMAGE") or sys.executable  # the AppImage file, not its temporary mount
    return f"{desktop_quote(target)} {TRAY_ARG}"


def autostart_enabled(winreg=None, entry: Path | None = None) -> bool:
    if winreg is not None or WINDOWS:
        winreg = winreg or _winreg()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                value, _ = winreg.QueryValueEx(key, APP_NAME)
                return bool(value)
        except OSError:
            return False
    entry = entry or autostart_entry()
    try:
        fields = desktop_fields(entry.read_text(encoding="utf-8"))
    except OSError:
        return False
    return bool(fields.get("Exec")) and fields.get("Hidden", "false").lower() != "true"


def set_autostart(enabled: bool, winreg=None, command: str | None = None, entry: Path | None = None) -> bool:
    if winreg is None and not WINDOWS and not LINUX:
        raise RuntimeError("Só funciona no Windows e no Linux")
    if enabled:
        command = command or autostart_command()
        if not command:
            raise RuntimeError("Iniciar com o Windows só funciona no app instalado" if winreg is not None or WINDOWS
                               else "Iniciar com o sistema só funciona no app instalado")
    if winreg is not None or WINDOWS:
        winreg = winreg or _winreg()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return autostart_enabled(winreg)
    entry = entry or autostart_entry()
    if enabled:
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(desktop_entry(command, autostart=True), encoding="utf-8")
    else:
        entry.unlink(missing_ok=True)
    return autostart_enabled(entry=entry)


def refresh_autostart(winreg=None, entry: Path | None = None) -> None:
    """The app may have moved since the entry was written: point it at this copy again."""
    command = autostart_command()
    if not command:
        return
    if winreg is not None or WINDOWS:
        winreg = winreg or _winreg()
        if not autostart_enabled(winreg):
            return
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            current, _ = winreg.QueryValueEx(key, APP_NAME)
        if current != command:
            set_autostart(True, winreg, command)
        return
    entry = entry or autostart_entry()
    if not autostart_enabled(entry=entry):
        return
    if desktop_fields(entry.read_text(encoding="utf-8")).get("Exec") != command:
        set_autostart(True, command=command, entry=entry)


def _winreg():
    import winreg
    return winreg


def autostart_entry(environ=os.environ, home: Path | None = None) -> Path:
    """~/.config/autostart/kitsune-pixel.desktop, where XDG desktops (KDE, GNOME...) look at login."""
    config = environ.get("XDG_CONFIG_HOME") or (home or Path.home()) / ".config"
    return Path(config) / "autostart" / f"{APP_ID}.desktop"


_DESKTOP_SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/._-+,:=@%")


def desktop_quote(arg: str) -> str:
    """One Exec argument, quoted as the Desktop Entry spec asks when it holds spaces or reserved characters."""
    if arg and set(arg) <= _DESKTOP_SAFE:
        return arg
    inner = "".join("\\" + c if c in '"`$\\' else c for c in arg)
    return '"' + inner.replace("\\", "\\\\") + '"'  # the file format escapes backslashes once more


def desktop_entry(command: str, autostart: bool = False) -> str:
    lines = ["[Desktop Entry]", "Type=Application", f"Name={APP_NAME}",
             "Comment=GIF studio for iDotMatrix LED displays", f"Exec={command}", f"Icon={APP_ID}",
             "Terminal=false", "Categories=Utility;Graphics;"]
    if autostart:
        lines += ["X-GNOME-Autostart-enabled=true", "X-KDE-autostart-after=panel"]
    return "\n".join(lines) + "\n"


def desktop_fields(text: str) -> dict[str, str]:
    """The keys of the [Desktop Entry] group."""
    out: dict[str, str] = {}
    group = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            group = line
        elif group == "[Desktop Entry]" and "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


# ---------- certificates ----------

# where Linux distributions keep the certificates they trust, in one file
CERTIFICATES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/ca-bundle.pem",
                "/etc/ssl/cert.pem")


def use_system_certificates(environ=os.environ, found=None, files=CERTIFICATES) -> str | None:
    """The bundled OpenSSL looks for certificates where the system it was built on keeps them. Elsewhere (built on
    Ubuntu, running on SteamOS) it finds none and every https request fails: the weather and the Spotify covers. So
    it is told where this system's are."""
    if not LINUX:
        return None
    found = found or ssl.get_default_verify_paths()
    if found.cafile or found.capath:
        return None
    for path in files:
        if os.path.isfile(path):
            environ["SSL_CERT_FILE"] = path
            log.info("certificates: using %s", path)
            return path
    return None


# ---------- opening folders ----------

def clean_child_env(environ=os.environ) -> dict[str, str]:
    """The environment for programs the app starts: without the library paths of the bundled app, which would make
    the file manager load our copies of Qt and friends."""
    env = dict(environ)
    for key in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QTWEBENGINEPROCESS_PATH", "SSL_CERT_FILE"):
        original = env.pop(key + "_ORIG", None)
        if original is not None:
            env[key] = original
        elif getattr(sys, "frozen", False):
            env.pop(key, None)
    return env


def open_folder(path) -> None:
    if WINDOWS:
        os.startfile(path)
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, str(path)], env=clean_child_env(), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# ---------- one running copy ----------

_instance_socket: socket.socket | None = None


def _instance_suffix() -> str:
    """One running copy per data folder: a copy started with its own KITSUNE_PIXEL_DATA (tests, development) runs
    beside the everyday one."""
    override = os.environ.get("KITSUNE_PIXEL_DATA")
    return "-" + hashlib.sha1(override.encode()).hexdigest()[:10] if override else ""


def _socket_name() -> str:
    return f"\0{APP_ID}-{os.getuid()}{_instance_suffix()}"  # abstract: it goes away with the process


YIELD = b"yield"  # the windowless core's answer to "show": it leaves the display to the window and quits
HANDOVER_SECONDS = 15


def claim_single_instance(notify: bool = True) -> bool:
    """True for the first copy. A second copy asks the first to show its window and quits; when the first is the
    windowless core of the Decky plugin, it steps aside instead and the window takes over. With notify off (the core
    itself) a running copy is left alone."""
    if WINDOWS:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW(None, False, "KitsunePixelSingleInstance" + _instance_suffix())
        if kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            return True
        if not notify:
            return False
        event = kernel32.OpenEventW(0x0002, False, SHOW_EVENT + _instance_suffix())  # EVENT_MODIFY_STATE
        if event:
            kernel32.SetEvent(event)
            kernel32.CloseHandle(event)
        return False
    if not LINUX:
        return True
    global _instance_socket
    server = _bind_instance()
    if server is None:
        if not notify:
            return False
        answer = b""
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(2)
                client.connect(_socket_name())
                client.sendall(b"show")
                answer = client.recv(16)
        except OSError as error:
            log.warning("another copy holds the instance socket but did not answer: %s", error)
        if not answer.startswith(YIELD):
            return False
        deadline = time.monotonic() + HANDOVER_SECONDS  # it lets the display go first, then the socket
        while server is None and time.monotonic() < deadline:
            time.sleep(0.2)
            server = _bind_instance()
        if server is None:
            return False
    server.listen(4)
    _instance_socket = server
    return True


def _bind_instance() -> socket.socket | None:
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind(_socket_name())
        return server
    except OSError:
        server.close()
        return None


def instance_running() -> bool:
    """Whether a copy for this data folder runs (Linux), without disturbing it."""
    if not LINUX:
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(_socket_name())
            client.sendall(b"ping")
        return True
    except OSError:
        return False


def listen_for_show(callback) -> None:
    """Calls back whenever another copy is started, so the running one comes forward instead. On Linux whatever
    bytes the callback returns go back to the new copy."""
    if WINDOWS:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateEventW.restype = ctypes.c_void_p
        event = kernel32.CreateEventW(None, False, False, SHOW_EVENT + _instance_suffix())  # auto reset
        if not event:
            return

        def wait() -> None:
            while kernel32.WaitForSingleObject(ctypes.c_void_p(event), 0xFFFFFFFF) == 0:
                _safe_call(callback)

        threading.Thread(target=wait, name="show-listener", daemon=True).start()
        return
    server = _instance_socket
    if server is None:
        return

    def accept() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(2)
                try:
                    if conn.recv(16).startswith(b"show"):
                        answer = _safe_call(callback)
                        if isinstance(answer, bytes):
                            conn.sendall(answer)
                except OSError:
                    pass

    threading.Thread(target=accept, name="show-listener", daemon=True).start()


# ---------- the monitor turning off ----------

WM_POWERBROADCAST = 0x0218
PBT_POWERSETTINGCHANGE = 0x8013
# GUID_CONSOLE_DISPLAY_STATE: 0 off, 1 on, 2 dimmed
DISPLAY_STATE_GUID = (0x6FE69556, 0x704A, 0x47A0, (0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47))
DISPLAY_POLL_SECONDS = 3


def display_state(code: int) -> bool | None:
    """True when the monitor came on, False when Windows turned it off, None for dimmed (no change)."""
    return {0: False, 1: True}.get(code)


def drm_display_on(drm: Path = Path("/sys/class/drm")) -> bool | None:
    """Whether any connected screen is lit, from the kernel's DRM connectors (card0-eDP-1, card1-HDMI-A-1...).

    The compositor turning a screen off shows there on X11, Wayland and the Deck's Game Mode alike: the connector
    is disabled or its DPMS reads Off. None when there is no connected screen to judge by."""
    seen = False
    try:
        connectors = sorted(drm.glob("card*-*"))
    except OSError:
        return None
    for conn in connectors:
        try:
            if (conn / "status").read_text().strip() != "connected":
                continue
            enabled = (conn / "enabled").read_text().strip() == "enabled"
            dpms = (conn / "dpms").read_text().strip()
        except OSError:
            continue
        seen = True
        if enabled and dpms == "On":
            return True
    return False if seen else None


def watch_display(callback) -> None:
    """Calls back with True or False whenever the system turns the monitor on or off (it also reports the state at
    once). On Windows a message-only window receives the notice; on Linux the kernel's DRM connectors are read every
    few seconds, which works under X11, Wayland and gamescope."""
    if WINDOWS:
        _watch_display_windows(callback)
    elif LINUX:
        _watch_display_drm(callback)


def _watch_display_drm(callback, drm: Path = Path("/sys/class/drm")) -> None:
    if drm_display_on(drm) is None:
        log.info("display watch: no connected screen in %s", drm)
        return

    def run() -> None:
        log.info("display watch: polling the DRM connectors")
        last = None
        while True:
            on = drm_display_on(drm)
            if on is not None and on != last:
                last = on
                _safe_call(callback, on)
            time.sleep(DISPLAY_POLL_SECONDS)

    threading.Thread(target=run, name="display-watch", daemon=True).start()


def watch_sleep(callback) -> None:
    """Calls back with True just before the system sleeps and False once it woke up. On Linux, logind is asked for a
    short delay before sleeping (a delay inhibitor), so the callback has time to put the display out; on Windows the
    monitor turning off already does that."""
    if LINUX:
        threading.Thread(target=_watch_sleep_logind, args=(callback,), name="sleep-watch", daemon=True).start()


def _watch_sleep_logind(callback) -> None:
    import asyncio

    try:
        from dbus_fast import BusType, Message, MessageType
        from dbus_fast.aio import MessageBus
    except ImportError:
        log.info("sleep watch: no dbus_fast")
        return

    login1 = dict(destination="org.freedesktop.login1", path="/org/freedesktop/login1",
                  interface="org.freedesktop.login1.Manager")

    async def inhibit(bus) -> int | None:
        reply = await bus.call(Message(**login1, member="Inhibit", signature="ssss",
                                       body=["sleep", APP_NAME, "Turns the LED display off", "delay"]))
        if reply.message_type != MessageType.METHOD_RETURN or not reply.unix_fds:
            log.info("sleep watch: no delay lock (%s)", reply.body)
            return None
        value = reply.body[0]
        return reply.unix_fds[value] if isinstance(value, int) and value < len(reply.unix_fds) else reply.unix_fds[0]

    def release(fd: int | None) -> None:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

    async def run() -> None:
        bus = await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True).connect()
        lock = {"fd": await inhibit(bus)}
        loop = asyncio.get_running_loop()

        async def changed(asleep: bool) -> None:
            await loop.run_in_executor(None, _safe_call, callback, asleep)
            if asleep:
                fd, lock["fd"] = lock["fd"], None
                release(fd)  # done: the system may sleep now
            elif lock["fd"] is None:
                lock["fd"] = await inhibit(bus)

        def handler(message) -> None:
            if message.message_type == MessageType.SIGNAL and message.member == "PrepareForSleep" and message.body:
                loop.create_task(changed(bool(message.body[0])))

        bus.add_message_handler(handler)
        await bus.call(Message(destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
                               interface="org.freedesktop.DBus", member="AddMatch", signature="s",
                               body=["type='signal',interface='org.freedesktop.login1.Manager',"
                                     "member='PrepareForSleep'"]))
        log.info("sleep watch: listening to logind (delay lock %s)", "held" if lock["fd"] is not None else "not held")
        await bus.wait_for_disconnect()

    try:
        asyncio.run(run())
    except Exception as error:
        log.info("sleep watch: off (%s)", error)


def _watch_display_windows(callback) -> None:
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


def _safe_call(callback, *args):
    try:
        return callback(*args)
    except Exception:
        log.exception("desktop callback failed")
        return None


# ---------- tray ----------

def make_tray(icon_image, on_open, on_quit, language: str = "pt-BR"):
    """pystray on Windows; Qt's own tray icon on Linux, where the window is Qt and pystray would need GTK."""
    if WINDOWS:
        return Tray(icon_image, on_open, on_quit, language)
    return QtTray(icon_image, on_open, on_quit, language)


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


def _menu_spot(x: int, y: int) -> tuple[int, int, int]:
    """Where a tray menu should open for a right click at (x, y), as (x, y, TrackPopupMenuEx alignment flags): inside
    the monitor's work area, on the side away from the taskbar wherever that sits. A menu that Windows pushed onto
    the taskbar (a taskbar at the top, as pystray always opens it above the cursor) is drawn under it, and clicks on
    those items reach the taskbar instead."""
    import ctypes.wintypes

    TOP, BOTTOM, LEFT, RIGHT = 0x0000, 0x0020, 0x0000, 0x0008

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", ctypes.wintypes.RECT),
                    ("rcWork", ctypes.wintypes.RECT), ("dwFlags", ctypes.c_ulong)]

    user32 = ctypes.windll.user32
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.MonitorFromPoint.argtypes = [ctypes.wintypes.POINT, ctypes.c_ulong]
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    monitor = user32.MonitorFromPoint(ctypes.wintypes.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return x, y, RIGHT | BOTTOM
    work = info.rcWork
    middle_x, middle_y = (work.left + work.right) // 2, (work.top + work.bottom) // 2
    flags = (LEFT if x < middle_x else RIGHT) | (TOP if y < middle_y else BOTTOM)
    return min(max(x, work.left), work.right - 1), min(max(y, work.top), work.bottom - 1), flags


def _tray_icon_class(pystray):
    """pystray's Windows icon with its menu kept off the taskbar (see _menu_spot)."""
    import ctypes.wintypes

    from pystray._util import win32

    base = pystray.Icon

    class TrayIcon(base):
        def _on_notify(self, wparam, lparam):
            if not (self._menu_handle and lparam == win32.WM_RBUTTONUP):
                return super()._on_notify(wparam, lparam)
            win32.SetForegroundWindow(self._hwnd)  # TrackPopupMenuEx needs it, as in pystray
            point = ctypes.wintypes.POINT()
            win32.GetCursorPos(ctypes.byref(point))
            x, y, flags = _menu_spot(point.x, point.y)
            hmenu, descriptors = self._menu_handle
            index = win32.TrackPopupMenuEx(hmenu, flags | win32.TPM_RETURNCMD, x, y, self._menu_hwnd, None)
            ctypes.windll.user32.PostMessageW(self._hwnd, 0, 0, 0)  # WM_NULL, so the menu closes cleanly next time
            if index > 0:
                descriptors[index - 1](self)

    return TrayIcon


class Tray:
    def __init__(self, icon_image, on_open, on_quit, language: str = "pt-BR"):
        self._image = icon_image
        self._on_open = on_open
        self._on_quit = on_quit
        self._language = language
        self._icon = None

    @property
    def running(self) -> bool:
        return self._icon is not None

    def start(self) -> None:
        try:
            import pystray
        except Exception:
            log.exception("tray is not available")
            return
        self._pystray = pystray
        dark_menus()
        self._icon = _tray_icon_class(pystray)("kitsune-pixel", self._image, APP_NAME, menu=self._menu())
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


QT_DARK_MENU = """
QMenu { background: #15121b; color: #eeeaf3; border: 1px solid #241f2e; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 4px; }
QMenu::item:selected { background: #ff7a1a; color: #0c0a10; }
QMenu::separator { height: 1px; background: #241f2e; margin: 4px 6px; }
"""


class QtTray(Tray):
    """QSystemTrayIcon (StatusNotifierItem on KDE). Built on the main thread before the window opens; later changes
    from other threads go through a queued signal so Qt only touches it on its own thread."""

    def start(self) -> None:
        try:
            from qtpy import QtCore, QtGui, QtWidgets
        except Exception:
            log.exception("tray is not available")
            return
        app = QtWidgets.QApplication.instance()
        if app is None or not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            log.info("tray: no system tray here")
            return
        app.setQuitOnLastWindowClosed(False)  # hiding the window to the tray must not end the app

        class Bridge(QtCore.QObject):
            call = QtCore.Signal(object)

            @QtCore.Slot(object)
            def run(self, fn):
                _safe_call(fn)

        self._bridge = Bridge()
        self._bridge.call.connect(self._bridge.run, QtCore.Qt.ConnectionType.QueuedConnection)
        buffer = io.BytesIO()
        self._image.save(buffer, "PNG")
        pixmap = QtGui.QPixmap()
        pixmap.loadFromData(buffer.getvalue(), "PNG")
        self._qt = QtWidgets
        self._icon = QtWidgets.QSystemTrayIcon(QtGui.QIcon(pixmap))
        self._icon.setToolTip(APP_NAME)
        self._menu_widget = QtWidgets.QMenu()
        self._menu_widget.setStyleSheet(QT_DARK_MENU)  # dark like the app, whatever the desktop theme is
        self._build_menu()
        self._icon.setContextMenu(self._menu_widget)
        self._icon.activated.connect(self._activated)
        self._icon.show()

    def _build_menu(self) -> None:
        text = TRAY_TEXT.get(self._language, TRAY_TEXT["pt-BR"])
        menu = self._menu_widget
        menu.clear()
        menu.addAction(text["open"]).triggered.connect(lambda *_: _safe_call(self._on_open))
        menu.addSeparator()
        menu.addAction(text["quit"]).triggered.connect(lambda *_: _safe_call(self._quit))

    def _activated(self, reason) -> None:
        if reason == self._qt.QSystemTrayIcon.ActivationReason.Trigger:
            _safe_call(self._on_open)

    def set_language(self, language: str) -> None:
        self._language = language
        if self._icon is not None:
            self._bridge.call.emit(self._build_menu)

    def stop(self) -> None:
        icon, self._icon = self._icon, None
        if icon is None:
            return
        from qtpy import QtCore
        if QtCore.QThread.currentThread() is self._bridge.thread():
            icon.hide()  # already on Qt's thread (the tray menu's Quit): hide now, before the app winds down
        else:
            self._bridge.call.emit(icon.hide)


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


def _restore_window(window) -> None:
    """Takes a window out of the taskbar to what it was before. pywebview's restore always asks for the normal size,
    which would undo a maximized or snapped window."""
    handle = ctypes.c_void_p(window.native.Handle.ToInt64())
    ctypes.windll.user32.ShowWindow(handle, 9)  # SW_RESTORE


def on_wayland() -> bool:
    """True when the window is a Wayland one. Wayland never tells a window it was minimized, so it cannot go to the
    tray that way there (closing to the tray works)."""
    if not LINUX or os.environ.get("QT_QPA_PLATFORM", "").startswith("xcb"):
        return False
    return os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


_qt_helper = None


def _qt_window(window):
    """The Qt helper and the window's Qt widget, or (None, None) when the window is not a Qt one. The helper lives on
    Qt's own thread, so what its signals ask for is done there whichever thread emits them."""
    global _qt_helper
    native = getattr(window, "native", None)
    try:
        from qtpy import QtCore, QtWidgets
    except ImportError:
        return None, None
    app = QtWidgets.QApplication.instance()
    if app is None or not isinstance(native, QtWidgets.QWidget):
        return None, None
    if _qt_helper is None:
        states = QtCore.Qt.WindowState

        class MinimizeWatch(QtCore.QObject):
            def __init__(self, parent, callback):
                super().__init__(parent)
                self.callback = callback

            def eventFilter(self, widget, event):
                if event.type() == QtCore.QEvent.Type.WindowStateChange:
                    state, old = widget.windowState(), event.oldState()
                    if state & states.WindowMinimized and state & states.WindowMaximized \
                            and not old & states.WindowMinimized:
                        threading.Thread(target=self.callback, daemon=True).start()  # as pywebview runs its events
                return False

        class Helper(QtCore.QObject):
            bring = QtCore.Signal(object)
            watch = QtCore.Signal(object, object)

            def __init__(self):
                super().__init__()
                self.bring.connect(self.on_bring)
                self.watch.connect(self.on_watch)

            @QtCore.Slot(object)
            def on_bring(self, widget):
                widget.setWindowState(widget.windowState() & ~states.WindowMinimized)
                widget.show()
                widget.raise_()
                widget.activateWindow()

            @QtCore.Slot(object, object)
            def on_watch(self, widget, callback):
                widget.installEventFilter(MinimizeWatch(self, callback))

        helper = Helper()
        helper.moveToThread(app.thread())  # the signals then reach it through Qt's event loop
        _qt_helper = helper
    return _qt_helper, native


def _bring_back_qt(window) -> bool:
    """Qt: takes the window out of the taskbar or the tray to the front, still maximized if it was. pywebview's
    restore asks for the normal size and a maximize after it puts it back, which KDE sometimes applied the other way
    round (the window came back at its normal size) and otherwise showed as a blink. False when there is no Qt window
    here."""
    helper, native = _qt_window(window)
    if helper is None:
        return False
    helper.bring.emit(native)
    return True


def watch_maximized_minimize(window, callback) -> None:
    """Qt: calls back when a maximized window is minimized. pywebview's minimized event only comes for a window that
    was at its normal size, so a maximized one went to the taskbar even with hiding to the tray turned on."""
    helper, native = _qt_window(window)
    if helper is not None:
        helper.watch.emit(native, callback)


class WindowKeeper:
    """Hides the window to the tray when minimized or closed, as the settings say, and brings it back.

    It also remembers the window's size and place (saved a second after it stops changing, and on closing)."""

    def __init__(self, window, settings, save=None):
        self._window = window
        self._settings = settings
        self._save = save
        self.quitting = False
        self.tray_ok = True  # without a tray icon, hiding the window would leave no way back to it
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
        """Brings the window back as it was left: maximized, snapped to a side or at its own size."""
        minimized, maximized = self.minimized, self.maximized
        self._window.show()
        if WINDOWS:
            if minimized:
                _restore_window(self._window)
            return
        if _bring_back_qt(self._window):
            return
        self._window.restore()  # on Qt this is also what raises the window
        if maximized:
            self._window.maximize()

    def on_closing(self):
        self.save()
        if self.quitting or not self.tray_ok or not self._settings.get("closeToTray", False):
            return True
        self._window.hide()
        return False

    def on_minimized(self) -> None:
        self.minimized = True
        if self._settings.get("minimizeToTray", False) and self.tray_ok and not self.quitting:
            self._window.hide()

    def quit(self) -> None:
        self.quitting = True
        self.save()
        self._window.destroy()
