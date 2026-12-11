from __future__ import annotations

import ctypes
import os
import sys
import uuid
from pathlib import Path

APP_NAME = "Kitsune Pixel"
APP_ID = "kitsune-pixel"  # folder and file names on Linux
VERSION = "1.1.0"

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")

PORTABLE_MARK = "portable.txt"


def app_location() -> Path | None:
    """The folder of the app the user starts: beside the exe, or beside the AppImage on Linux. None from sources."""
    if not getattr(sys, "frozen", False):
        return None
    appimage = os.environ.get("APPIMAGE")
    if LINUX and appimage:
        return Path(appimage).resolve().parent
    return Path(sys.executable).resolve().parent


def portable_dir() -> Path | None:
    """The portable copy keeps everything in a data folder beside the app: it is portable when portable.txt is
    there (the portable zip ships one)."""
    here = app_location()
    if here is None:
        return None
    return here / "data" if (here / PORTABLE_MARK).is_file() else None


def default_data_dir(environ=os.environ, home: Path | None = None, windows: bool | None = None) -> Path:
    """%APPDATA%\\Kitsune Pixel on Windows, $XDG_DATA_HOME/kitsune-pixel (~/.local/share) elsewhere."""
    home = home or Path.home()
    if WINDOWS if windows is None else windows:
        return Path(environ.get("APPDATA", home)) / APP_NAME
    return Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share") / APP_ID


def data_dir() -> Path:
    override = os.environ.get("KITSUNE_PIXEL_DATA")
    if override:
        base = Path(override)
    else:
        base = portable_dir() or default_data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base


def resource_dir() -> Path:
    """Where the UI files are: next to the sources, or inside the PyInstaller bundle."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "app"
    return Path(__file__).resolve().parent


def presentmon_exe() -> Path | None:
    """Intel's PresentMon, bundled by build.ps1 (vendor\\PresentMon when running from the sources). Windows only."""
    if not WINDOWS:
        return None
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "presentmon" / "PresentMon.exe"
    return Path(__file__).resolve().parent.parent / "vendor" / "PresentMon" / "PresentMon.exe"


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]


def xdg_user_dir(name: str, text: str, home: Path) -> Path | None:
    """A folder from user-dirs.dirs (name like DOWNLOAD), as xdg-user-dir reads it; None when it is not set."""
    key = f"XDG_{name}_DIR="
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(key):
            continue
        value = line[len(key):].strip().strip('"')
        if value.startswith("$HOME"):
            value = home.as_posix() + value[len("$HOME"):]
        if value.startswith("/") and value.rstrip("/") != home.as_posix().rstrip("/"):
            return Path(value)
    return None


def downloads_dir() -> Path:
    """The real Downloads folder (it can be moved to another drive), falling back to ~/Downloads."""
    if WINDOWS:
        try:
            raw = uuid.UUID("{374DE290-123F-4565-9164-39C4925E467B}").bytes_le
            guid = _GUID.from_buffer_copy(raw)
            path_ptr = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path_ptr)) == 0:
                path = Path(path_ptr.value)
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
                return path
        except Exception:
            pass
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
        try:
            found = xdg_user_dir("DOWNLOAD", config.read_text(encoding="utf-8"), Path.home())
            if found:
                return found
        except OSError:
            pass
    return Path.home() / "Downloads"
