"""
PC telemetry for the gamer screen, read without extra installs where Windows allows it:

- CPU and RAM use: straight from Windows (GetSystemTimes, GlobalMemoryStatusEx),
- GPU use, temperature, memory and power: the NVIDIA driver's own library (nvml.dll), when there is an NVIDIA GPU,
- FPS: RivaTuner Statistics Server's shared memory, when RTSS runs (it already measures every game); without it,
  Intel's PresentMon (bundled) watches the game's frames through Windows' event tracing while a game is played,
- CPU temperature: MSI Afterburner's shared memory, when Afterburner runs (Windows has no plain API for it).

Each source is optional: a missing one leaves its values at None. Only poll while it is needed: on a laptop, asking
the NVIDIA GPU keeps it awake.

It also tells when a game is in the foreground: an exe in a store's game folder (Steam, Epic, Xbox, GOG...), an exe
on the user's list, or a fullscreen window that RTSS is counting frames for.
"""
from __future__ import annotations

import collections
import ctypes
import logging
import os
import struct
import subprocess
import sys
import threading
import time
from ctypes import wintypes

from .paths import presentmon_exe

log = logging.getLogger(__name__)

WINDOWS = sys.platform == "win32"

RTSS_NAME = "RTSSSharedMemoryV2"
RTSS_SIGNATURE = 0x52545353  # 'RTSS'
MAHM_NAME = "MAHMSharedMemory"
MAHM_SIGNATURE = 0x4D41484D  # 'MAHM'
MAX_PATH = 260

# apps that go fullscreen without being games
NOT_GAMES = {
    "explorer.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "opera_gx.exe", "brave.exe", "vivaldi.exe",
    "vlc.exe", "mpc-hc64.exe", "mpv.exe", "potplayermini64.exe", "applicationframehost.exe", "steamwebhelper.exe",
    "steam.exe", "discord.exe", "obs64.exe", "kitsune pixel.exe", "python.exe", "pythonw.exe", "code.exe",
    "lockapp.exe", "searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe", "textinputhost.exe",
    "epicgameslauncher.exe", "galaxyclient.exe", "riotclientservices.exe", "eadesktop.exe", "upc.exe",
}
# where the stores install games
GAME_FOLDERS = ("\\steamapps\\common\\", "\\epic games\\", "\\xboxgames\\", "\\gog galaxy\\games\\",
                "\\riot games\\", "\\ea games\\", "\\ubisoft game launcher\\games\\")


# ---------- shared memory readers (parsing is separate so it can be tested with bytes) ----------

def parse_rtss(data: bytes, pid: int | None, now_ms: int) -> int | None:
    """FPS of the process from RTSS's shared memory, or of the app it drew last when pid is None."""
    if len(data) < 36:
        return None
    signature, _version, entry_size, arr_offset, arr_size = struct.unpack_from("<5I", data, 0)
    if signature != RTSS_SIGNATURE or entry_size < 284:
        return None
    best = None
    for i in range(arr_size):
        base = arr_offset + i * entry_size
        if base + 284 > len(data):
            break
        entry_pid = struct.unpack_from("<I", data, base)[0]
        if not entry_pid:
            continue
        time0, time1, frames = struct.unpack_from("<3I", data, base + 268)
        if time1 <= time0 or not frames:
            continue
        if (now_ms - time1) & 0xFFFFFFFF > 3000:  # RTSS stopped counting it
            continue
        fps = round(1000 * frames / (time1 - time0))
        if pid is not None:
            if entry_pid == pid:
                return fps
        elif best is None or time1 > best[0]:
            best = (time1, fps)
    return best[1] if best else None


def parse_mahm(data: bytes) -> dict[str, float]:
    """The values MSI Afterburner monitors, by source name (lower case)."""
    out: dict[str, float] = {}
    if len(data) < 20:
        return out
    signature, _version, header_size, count, entry_size = struct.unpack_from("<5I", data, 0)
    if signature != MAHM_SIGNATURE or entry_size < 5 * MAX_PATH + 4:
        return out
    for i in range(count):
        base = header_size + i * entry_size
        if base + 5 * MAX_PATH + 4 > len(data):
            break
        name = data[base:base + MAX_PATH].split(b"\0", 1)[0].decode("latin-1").strip().lower()
        value = struct.unpack_from("<f", data, base + 5 * MAX_PATH)[0]
        if name and value == value and abs(value) < 1e6:  # skips NaN and the "no data" marker
            out[name] = value
    return out


def cpu_temp_from(values: dict[str, float]) -> float | None:
    temps = [v for k, v in values.items() if k.startswith("cpu") and "temperature" in k and 0 < v < 130]
    return max(temps) if temps else None


# ---------- Windows ----------

if WINDOWS:
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _u32 = ctypes.WinDLL("user32", use_last_error=True)

    class _FILETIME(ctypes.Structure):
        _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    class _MEMSTAT(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    _k32.OpenFileMappingW.restype = wintypes.HANDLE
    _k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    _k32.MapViewOfFile.restype = ctypes.c_void_p
    _k32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    _k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.GetTickCount.restype = wintypes.DWORD
    _u32.GetForegroundWindow.restype = wintypes.HWND
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _u32.MonitorFromWindow.restype = wintypes.HANDLE
    _u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _u32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]

    FILE_MAP_READ = 0x0004
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259


def _read_shared(name: str, header: int, size_of) -> bytes | None:
    """Reads a named shared memory block: first its header, then as much as the header says it holds."""
    if not WINDOWS:
        return None
    handle = _k32.OpenFileMappingW(FILE_MAP_READ, False, name)
    if not handle:
        return None
    try:
        view = _k32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, 0)
        if not view:
            return None
        try:
            size = size_of(ctypes.string_at(view, header))
            return ctypes.string_at(view, min(size, 4 * 1024 * 1024)) if size else None
        finally:
            _k32.UnmapViewOfFile(view)
    finally:
        _k32.CloseHandle(handle)


def _rtss_size(head: bytes) -> int:
    signature, _v, entry_size, offset, count = struct.unpack_from("<5I", head, 0)
    return offset + entry_size * count if signature == RTSS_SIGNATURE else 0


def _mahm_size(head: bytes) -> int:
    signature, _v, header_size, count, entry_size = struct.unpack_from("<5I", head, 0)
    return header_size + entry_size * count if signature == MAHM_SIGNATURE else 0


def process_path(pid: int) -> str | None:
    if not WINDOWS or not pid:
        return None
    handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if _k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        _k32.CloseHandle(handle)


def process_alive(pid: int) -> bool:
    if not WINDOWS or not pid:
        return False
    handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        return bool(_k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == STILL_ACTIVE
    finally:
        _k32.CloseHandle(handle)


def foreground() -> tuple[int, str | None, bool]:
    """(pid, exe path, covers its whole monitor) of the window in front."""
    if not WINDOWS:
        return 0, None, False
    hwnd = _u32.GetForegroundWindow()
    if not hwnd:
        return 0, None, False
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    rect = wintypes.RECT()
    full = False
    if _u32.GetWindowRect(hwnd, ctypes.byref(rect)):
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        monitor = _u32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if monitor and _u32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            m = info.rcMonitor
            full = rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
    return pid.value, process_path(pid.value), full


# ---------- game detection ----------

def game_name(path: str) -> str:
    """A readable name: the Steam folder of the game, or the exe name."""
    parts = path.replace("/", "\\").split("\\")
    lower = [p.lower() for p in parts]
    if "steamapps" in lower:
        i = lower.index("steamapps")
        if i + 2 < len(parts) and lower[i + 1] == "common":
            return parts[i + 2]
    return os.path.splitext(parts[-1])[0]


def looks_like_game(path: str | None, fullscreen: bool, rtss_counts_it: bool, extra: list[str]) -> bool:
    if not path:
        return False
    exe = os.path.basename(path).lower()
    if exe in {e.strip().lower() for e in extra if e.strip()}:
        return True
    if exe in NOT_GAMES:
        return False
    folder = path.lower().replace("/", "\\")
    if any(mark in folder for mark in GAME_FOLDERS) and "\\launcher\\" not in folder:
        return True
    return fullscreen and rtss_counts_it


# ---------- PresentMon, when RTSS is not running ----------

class FrameWindow:
    """Frame times of the last second, per swap chain, from PresentMon's CSV lines."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._frames: dict[str, collections.deque] = {}
        self._columns: dict[str, int] | None = None
        self.last_line = 0.0

    def feed(self, line: str) -> None:
        cells = line.rstrip("\r\n").split(",")
        if self._columns is None or (cells and cells[0] == "Application"):
            if "MsBetweenPresents" in cells:
                self._columns = {name: i for i, name in enumerate(cells)}
            return
        cols = self._columns
        try:
            chain = cells[cols["SwapChainAddress"]]
            gap = float(cells[cols["MsBetweenPresents"]])
        except (KeyError, IndexError, ValueError):
            return
        if not 0 < gap < 1000:
            return
        now = self._clock()
        frames = self._frames.setdefault(chain, collections.deque())
        frames.append((now, gap))
        while frames and now - frames[0][0] > 1.0:
            frames.popleft()
        self.last_line = now

    def fps(self) -> int | None:
        now = self._clock()
        if now - self.last_line > 2.0:
            return None  # the game stopped drawing (minimized, loading) or PresentMon ended
        best = None
        for frames in self._frames.values():
            recent = [gap for t, gap in frames if now - t <= 1.5]
            if recent:
                fps = round(1000 * len(recent) / sum(recent))
                best = fps if best is None else max(best, fps)
        return best


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in ("r", "w", "o", "rb", "wb", "ob")]


class _JOB_BASIC(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _JOB_EXTENDED(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _JOB_BASIC), ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


_job = None


def _tie_to_app(proc) -> None:
    """
    Puts a child process in a job that Windows closes when this app ends in any way (quit, crash, killed from Task
    Manager), so PresentMon can never be left running on its own.
    """
    global _job
    if not WINDOWS:
        return
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        if _job is None:
            job = k32.CreateJobObjectW(None, None)
            info = _JOB_EXTENDED()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not job or not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
                raise OSError(ctypes.get_last_error(), "job object")
            _job = job  # kept open for the life of the app on purpose: closing it is what ends the children
        if not k32.AssignProcessToJobObject(_job, int(proc._handle)):
            raise OSError(ctypes.get_last_error(), "assign to job")
    except (OSError, AttributeError) as error:
        log.warning("PresentMon is not tied to the app: %s", error)


class PresentMon:
    """
    Runs Intel's PresentMon for the game's process only, with the GPU, input and display tracking off (the lightest
    capture), and reads its CSV from stdout. It ends with the game (--terminate_on_proc_exit) or when stopped.
    """

    ARGS = ["--output_stdout", "--no_console_stats", "--session_name", "KitsunePixelFPS", "--stop_existing_session",
            "--terminate_on_proc_exit", "--no_track_gpu", "--no_track_input", "--no_track_display"]

    def __init__(self, exe: str | os.PathLike | None, popen=subprocess.Popen):
        self.exe = str(exe) if exe else None
        self._popen = popen
        self._proc = None
        self._pid: int | None = None
        self._window = FrameWindow()
        self._failed_at = 0.0
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return bool(self.exe) and os.path.isfile(self.exe)

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def fps(self, pid: int) -> int | None:
        """Starts the capture for pid if needed and returns the FPS so far (None for the first second)."""
        with self._lock:
            if not self.available:
                return None
            if self._pid != pid or not self.running:
                if self._pid == pid and time.monotonic() - self._failed_at < 30:
                    return None  # it ended on its own just now: do not restart it every tick
                self._start(pid)
            return self._window.fps()

    def _start(self, pid: int) -> None:
        self._stop()
        self._pid = pid
        self._window = FrameWindow()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = self._popen([self.exe, "--process_id", str(pid), *self.ARGS], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, bufsize=1,
                                     creationflags=flags)
        except OSError as error:
            log.warning("PresentMon did not start: %s", error)
            self._proc = None
            self._failed_at = time.monotonic()
            return
        if hasattr(self._proc, "_handle"):
            _tie_to_app(self._proc)
        log.info("PresentMon capturing pid %s", pid)
        threading.Thread(target=self._pump, args=(self._proc, self._window), name="presentmon", daemon=True).start()

    def _pump(self, proc, window: FrameWindow) -> None:
        try:
            for line in proc.stdout:
                window.feed(line)
        except (OSError, ValueError):
            pass
        self._failed_at = time.monotonic()

    def _stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        self._pid = None

    def stop(self) -> None:
        with self._lock:
            self._stop()


# ---------- the reader ----------

class _Nvml:
    """The NVIDIA driver's management library, loaded on first use. Any failure turns it off for good."""

    class _Util(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    class _Mem(ctypes.Structure):
        _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]

    def __init__(self):
        self.lib = None
        self.handle = None
        self.failed = not WINDOWS

    def _load(self) -> bool:
        if self.failed:
            return False
        if self.lib is not None:
            return True
        try:
            path = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll")
            lib = ctypes.CDLL(path)
            if lib.nvmlInit_v2() != 0:
                raise OSError("nvmlInit failed")
            handle = ctypes.c_void_p()
            if lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0:
                raise OSError("no NVIDIA GPU")
            self.lib, self.handle = lib, handle
            return True
        except Exception as error:
            log.info("NVIDIA telemetry off: %s", error)
            self.failed = True
            return False

    def read(self) -> dict:
        if not self._load():
            return {}
        out = {}
        lib, h = self.lib, self.handle
        util = self._Util()
        if lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(util)) == 0:
            out["gpu"] = int(util.gpu)
        temp = ctypes.c_uint()
        if lib.nvmlDeviceGetTemperature(h, 0, ctypes.byref(temp)) == 0:
            out["gpuTemp"] = int(temp.value)
        mem = self._Mem()
        if lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(mem)) == 0 and mem.total:
            out["vram"] = round(100 * mem.used / mem.total)
        power = ctypes.c_uint()
        if lib.nvmlDeviceGetPowerUsage(h, ctypes.byref(power)) == 0:
            out["power"] = round(power.value / 1000)
        return out


class Telemetry:
    def __init__(self, presentmon: PresentMon | None = None):
        self._lock = threading.Lock()
        self.presentmon = presentmon or PresentMon(presentmon_exe())
        self._cpu_prev: tuple[int, int] | None = None
        self._nvml = _Nvml()
        self.last: dict = {}
        self._cpu()  # the first CPU reading only sets the starting point

    def _cpu(self) -> int | None:
        if not WINDOWS:
            return None
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        if not _k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        as_int = lambda ft: (ft.hi << 32) | ft.lo  # noqa: E731
        busy_total = as_int(kernel) + as_int(user)  # kernel time includes idle time
        now = (as_int(idle), busy_total)
        prev, self._cpu_prev = self._cpu_prev, now
        if prev is None or now[1] <= prev[1]:
            return self.last.get("cpu")
        d_idle, d_total = now[0] - prev[0], now[1] - prev[1]
        return max(0, min(100, round(100 * (1 - d_idle / d_total))))

    @staticmethod
    def _ram() -> int | None:
        if not WINDOWS:
            return None
        stat = _MEMSTAT()
        stat.dwLength = ctypes.sizeof(stat)
        return int(stat.dwMemoryLoad) if _k32.GlobalMemoryStatusEx(ctypes.byref(stat)) else None

    def read(self, pid: int | None = None) -> dict:
        """A snapshot: cpu, ram, gpu, vram (percent), gpuTemp, cpuTemp (C), power (W), fps; None when unknown."""
        with self._lock:
            return self._read(pid)

    def _read(self, pid: int | None) -> dict:
        snap = {"cpu": self._cpu(), "ram": self._ram(), "gpu": None, "vram": None, "gpuTemp": None, "power": None,
                "fps": None, "cpuTemp": None}
        snap.update(self._nvml.read())
        rtss = _read_shared(RTSS_NAME, 36, _rtss_size)
        snap["sources"] = {"rtss": rtss is not None, "nvidia": not self._nvml.failed and self._nvml.lib is not None}
        if rtss:
            snap["fps"] = parse_rtss(rtss, pid, _k32.GetTickCount())
        if pid and snap["fps"] is None:
            snap["fps"] = self.presentmon.fps(pid)  # RTSS is closed or does not see this game
        elif self.presentmon.running:
            self.presentmon.stop()
        snap["sources"]["presentmon"] = self.presentmon.running
        snap["sources"]["presentmonBundled"] = self.presentmon.available
        mahm = _read_shared(MAHM_NAME, 20, _mahm_size)
        snap["sources"]["afterburner"] = mahm is not None
        if mahm:
            snap["cpuTemp"] = cpu_temp_from(parse_mahm(mahm))
        snap["at"] = time.time()
        self.last = snap
        return snap

    def stop_fps(self) -> None:
        self.presentmon.stop()

    def rtss_counts(self, pid: int) -> bool:
        rtss = _read_shared(RTSS_NAME, 36, _rtss_size)
        return bool(rtss) and parse_rtss(rtss, pid, _k32.GetTickCount()) is not None
