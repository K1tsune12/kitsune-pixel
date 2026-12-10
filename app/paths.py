from __future__ import annotations

import ctypes
import os
import sys
import uuid
from pathlib import Path

APP_NAME = "Kitsune Pixel"
VERSION = "1.0.0"


PORTABLE_MARK = "portable.txt"


def portable_dir() -> Path | None:
    """The portable copy keeps everything in a data folder beside the exe: it is portable when portable.txt is
    there (the portable zip ships one)."""
    if not getattr(sys, "frozen", False):
        return None
    here = Path(sys.executable).resolve().parent
    return here / "data" if (here / PORTABLE_MARK).is_file() else None


def data_dir() -> Path:
    override = os.environ.get("KITSUNE_PIXEL_DATA")
    if override:
        base = Path(override)
    else:
        base = portable_dir() or Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def resource_dir() -> Path:
    """Where the UI files are: next to the sources, or inside the PyInstaller bundle."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "app"
    return Path(__file__).resolve().parent


def presentmon_exe() -> Path:
    """Intel's PresentMon, bundled by build.ps1 (vendor\\PresentMon when running from the sources)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "presentmon" / "PresentMon.exe"
    return Path(__file__).resolve().parent.parent / "vendor" / "PresentMon" / "PresentMon.exe"


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]


def downloads_dir() -> Path:
    """The real Downloads folder (it can be moved to another drive), falling back to ~/Downloads."""
    if sys.platform == "win32":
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
    return Path.home() / "Downloads"
