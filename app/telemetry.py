"""
PC telemetry for the gamer screen, read without extra installs where the system allows it.

On Windows:
- CPU and RAM use: straight from Windows (GetSystemTimes, GlobalMemoryStatusEx),
- GPU use, temperature, memory and power: the NVIDIA driver's own library (nvml.dll), when there is an NVIDIA GPU,
- FPS: RivaTuner Statistics Server's shared memory, when RTSS runs (it already measures every game); without it,
  Intel's PresentMon (bundled) watches the game's frames through Windows' event tracing while a game is played,
- CPU temperature: MSI Afterburner's shared memory, when Afterburner runs; without it, the ACPI thermal zone that
  Windows publishes as a performance counter (on laptops it sits by the processor; desktops may not have one).

On Linux:
- CPU and RAM use: /proc/stat and /proc/meminfo,
- GPU: NVIDIA through libnvidia-ml.so, AMD through the amdgpu driver's files in /sys (use, VRAM, temperature, power),
- CPU temperature: the kernel's hwmon sensors (k10temp, zenpower, coretemp),
- FPS: none (no RTSS or PresentMon there).

Each source is optional: a missing one leaves its values at None. Only poll while it is needed. On a laptop, asking
the NVIDIA driver anything powers the GPU up, so on Windows its power state is looked at first (that does not wake it)
and a sleeping GPU is left alone.

It also tells when a game is in the foreground: an exe in a store's game folder (Steam, Epic, Xbox, GOG...), an exe
on the user's list, or a fullscreen window that RTSS is counting frames for. On Linux the window in front comes from
X11 when there is one; without it (Wayland, the Deck's Game Mode) a running Steam game counts.
"""
from __future__ import annotations

import collections
import ctypes
import ctypes.util
import logging
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import gamescope
from .paths import presentmon_exe

log = logging.getLogger(__name__)

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
if WINDOWS:
    from ctypes import wintypes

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
                "\\riot games\\", "\\ea games\\", "\\ubisoft game launcher\\games\\", "\\heroic\\",
                "\\lutris\\")
# Steam's own tools that live in steamapps/common on Linux
NOT_GAME_FOLDERS = ("\\proton ", "\\proton-", "\\steamlinuxruntime", "\\steamworks shared\\",
                    "\\steam controller configs\\")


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
    if LINUX and pid:
        return linux_process_path(pid)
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
    if LINUX and pid:
        return linux_process_alive(pid)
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
    if LINUX:
        return linux_foreground()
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
    exe = path.replace("\\", "/").rsplit("/", 1)[-1].lower()  # Windows paths too: Proton games on Linux
    if exe in {e.strip().lower() for e in extra if e.strip()}:
        return True
    if exe in NOT_GAMES:
        return False
    folder = path.lower().replace("/", "\\")
    if any(mark in folder for mark in NOT_GAME_FOLDERS):
        return False
    if any(mark in folder for mark in GAME_FOLDERS) and "\\launcher\\" not in folder:
        return True
    return fullscreen and rtss_counts_it


def in_list(path: str | None, names: list[str]) -> bool:
    """The program is one the user named (with or without .exe)."""
    if not path:
        return False
    exe = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    wanted = {n.strip().lower() for n in names if n.strip()}
    return exe in wanted or exe.removesuffix(".exe") in {n.removesuffix(".exe") for n in wanted}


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


if WINDOWS:
    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in ("r", "w", "o", "rb", "wb", "ob")]

    class _JOB_BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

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

class GpuPower:
    """Whether the NVIDIA GPU sleeps (D3), from what Windows' device manager knows, which does not wake it."""
    DISPLAY = "{4d36e968-e325-11ce-bfc1-08002be10318}"  # the display adapters' class
    LIST = 0x100 | 0x200  # present devices, of one class
    ASLEEP = 4  # D3, in DEVICE_POWER_STATE

    def __init__(self):
        self._cm = None
        self._devices: list[str] | None = None
        self._key = None
        if WINDOWS:
            try:
                self._cm = ctypes.WinDLL("cfgmgr32")
                # DEVPKEY_Device_PowerData: {a45c254e-df1c-4efd-8020-67d146a850e0}, 32
                self._key = ctypes.create_string_buffer(struct.pack(
                    "<IHH8sI", 0xA45C254E, 0xDF1C, 0x4EFD, bytes.fromhex("802067d146a850e0"), 32), 20)
            except OSError:
                self._cm = None

    def _nvidia(self) -> list[str]:
        if self._devices is None:
            size = wintypes.ULONG()
            if self._cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), self.DISPLAY, self.LIST) != 0:
                return []
            ids = ctypes.create_unicode_buffer(size.value)
            if self._cm.CM_Get_Device_ID_ListW(self.DISPLAY, ids, size, self.LIST) != 0:
                return []
            self._devices = [i for i in ids[:].split("\0") if i.upper().startswith("PCI\\VEN_10DE")]
        return self._devices

    def _state(self, device: str) -> int | None:
        node, kind, size = wintypes.DWORD(), wintypes.ULONG(), wintypes.ULONG(128)
        data = ctypes.create_string_buffer(128)  # CM_POWER_DATA: its size, then the latest power state
        if self._cm.CM_Locate_DevNodeW(ctypes.byref(node), device, 0) != 0 or self._cm.CM_Get_DevNode_PropertyW(
                node, self._key, ctypes.byref(kind), data, ctypes.byref(size), 0) != 0 or size.value < 8:
            return None
        return struct.unpack_from("<I", data.raw, 4)[0]

    def asleep(self) -> bool:
        """False also when it cannot be told: the readings then go on as ever."""
        if self._cm is None:
            return False
        try:
            return any(self._state(device) == self.ASLEEP for device in self._nvidia())
        except (OSError, ValueError, struct.error, ctypes.ArgumentError):
            return False


class _Nvml:
    """The NVIDIA driver's management library, loaded on first use. Any failure turns it off for good."""

    class _Util(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    class _Mem(ctypes.Structure):
        _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]

    def __init__(self):
        self.lib = None
        self.handle = None
        self.failed = not (WINDOWS or LINUX)

    def _load(self) -> bool:
        if self.failed:
            return False
        if self.lib is not None:
            return True
        try:
            if WINDOWS:
                path = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll")
            else:
                path = "libnvidia-ml.so.1"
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
        self._gpu_power = GpuPower()
        self._amd = AmdGpu() if LINUX else None
        self._sensors = CpuSensor() if LINUX else None
        self._zones = ThermalZones() if WINDOWS else None
        self._gamescope = gamescope.FrameRate() if LINUX else None
        self.last: dict = {}
        self._cpu()  # the first CPU reading only sets the starting point

    def _cpu(self) -> int | None:
        if LINUX:
            try:
                now = proc_stat_times(Path("/proc/stat").read_text())
            except OSError:
                return None
            return self._cpu_from(now)
        if not WINDOWS:
            return None
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        if not _k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        as_int = lambda ft: (ft.hi << 32) | ft.lo  # noqa: E731
        busy_total = as_int(kernel) + as_int(user)  # kernel time includes idle time
        return self._cpu_from((as_int(idle), busy_total))

    def _cpu_from(self, now: tuple[int, int]) -> int | None:
        """CPU use since the last reading, from (idle time, total time) counters."""
        prev, self._cpu_prev = self._cpu_prev, now
        if prev is None or now[1] <= prev[1]:
            return self.last.get("cpu")
        d_idle, d_total = now[0] - prev[0], now[1] - prev[1]
        return max(0, min(100, round(100 * (1 - d_idle / d_total))))

    @staticmethod
    def _ram() -> int | None:
        if LINUX:
            try:
                return meminfo_used(Path("/proc/meminfo").read_text())
            except OSError:
                return None
        if not WINDOWS:
            return None
        stat = _MEMSTAT()
        stat.dwLength = ctypes.sizeof(stat)
        return int(stat.dwMemoryLoad) if _k32.GlobalMemoryStatusEx(ctypes.byref(stat)) else None

    def read(self, pid: int | None = None, appid: int | None = None) -> dict:
        """A snapshot: cpu, ram, gpu, vram (percent), gpuTemp, cpuTemp (C), power (W), fps; None when unknown. The
        game is known by its process or, when the Decky plugin told it, by its Steam app."""
        with self._lock:
            return self._read(pid, appid)

    def _read(self, pid: int | None, appid: int | None = None) -> dict:
        snap = {"cpu": self._cpu(), "ram": self._ram(), "gpu": None, "vram": None, "gpuTemp": None, "power": None,
                "fps": None, "cpuTemp": None}
        asleep = not self._nvml.failed and self._gpu_power.asleep()
        if asleep:  # nothing runs on it; its temperature is only known by waking it up
            snap.update(gpu=0, vram=0, power=0)
        else:
            snap.update(self._nvml.read())
        nvidia = asleep or (not self._nvml.failed and self._nvml.lib is not None)
        if self._amd is not None and not nvidia:
            snap.update(self._amd.read())
        rtss = _read_shared(RTSS_NAME, 36, _rtss_size)
        snap["sources"] = {"rtss": rtss is not None, "nvidia": nvidia, "platform": "windows" if WINDOWS else
                           "linux" if LINUX else sys.platform,
                           "amd": bool(self._amd and self._amd.found), "sensors": False}
        if rtss:
            snap["fps"] = parse_rtss(rtss, pid, _k32.GetTickCount())
        if pid and snap["fps"] is None:
            snap["fps"] = self.presentmon.fps(pid)  # RTSS is closed or does not see this game
        elif self.presentmon.running:
            self.presentmon.stop()
        if self._gamescope is not None:
            snap["sources"]["gamescope"] = self._gamescope.available
            app = appid or (gamescope.steam_app_id(pid) if pid else None)
            if app:
                snap["fps"] = self._gamescope.fps(app)
        snap["sources"]["presentmon"] = self.presentmon.running
        snap["sources"]["presentmonBundled"] = self.presentmon.available
        mahm = _read_shared(MAHM_NAME, 20, _mahm_size)
        snap["sources"]["afterburner"] = mahm is not None
        if mahm:
            snap["cpuTemp"] = cpu_temp_from(parse_mahm(mahm))
        if snap["cpuTemp"] is None and self._zones is not None:
            snap["cpuTemp"] = self._zones.read()
            snap["sources"]["thermalZone"] = snap["cpuTemp"] is not None
        if self._sensors is not None:
            snap["cpuTemp"] = self._sensors.read()
            snap["sources"]["sensors"] = snap["cpuTemp"] is not None
        snap["at"] = time.time()
        self.last = snap
        return snap

    def stop_fps(self) -> None:
        self.presentmon.stop()
        if self._gamescope is not None:
            self._gamescope.stop()

    def rtss_counts(self, pid: int) -> bool:
        if not WINDOWS:
            return False
        rtss = _read_shared(RTSS_NAME, 36, _rtss_size)
        return bool(rtss) and parse_rtss(rtss, pid, _k32.GetTickCount()) is not None


# ---------- Linux ----------

def proc_stat_times(text: str) -> tuple[int, int]:
    """(idle, total) jiffies from the first line of /proc/stat; iowait counts as idle, guest time is already in user."""
    fields = [int(v) for v in text.split("\n", 1)[0].split()[1:9]]
    fields += [0] * (8 - len(fields))
    user, nice, system, idle, iowait, irq, softirq, steal = fields
    return idle + iowait, user + nice + system + idle + iowait + irq + softirq + steal


def meminfo_used(text: str) -> int | None:
    """Percent of RAM in use, as the system monitor shows it (MemAvailable counts caches as free)."""
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts:
            values[key] = int(parts[0])
    total, available = values.get("MemTotal"), values.get("MemAvailable", values.get("MemFree"))
    if not total or available is None:
        return None
    return max(0, min(100, round(100 * (1 - available / total))))


def _read_int(path: Path) -> int | None:
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def zone_celsius(tenths_kelvin: float) -> float | None:
    """A thermal zone's "High Precision Temperature" (tenths of a kelvin) in degrees C; None when not believable."""
    celsius = tenths_kelvin / 10 - 273.15
    return round(celsius, 1) if 0 < celsius < 130 else None


class ThermalZones:
    """Windows' ACPI thermal zones, read through the performance counters (no admin, no extra program)."""
    COUNTER = r"\Thermal Zone Information(*)\High Precision Temperature"

    def __init__(self):
        self._pdh = None
        self._query = None
        self._counter = None
        self.failed = False

    def _open(self) -> bool:
        if self._query is not None:
            return True
        if self.failed:
            return False
        try:
            pdh = ctypes.WinDLL("pdh")
            query, counter = ctypes.c_void_p(), ctypes.c_void_p()
            if pdh.PdhOpenQueryW(None, None, ctypes.byref(query)) != 0:
                raise OSError("PdhOpenQuery")
            if pdh.PdhAddEnglishCounterW(query, self.COUNTER, None, ctypes.byref(counter)) != 0:
                pdh.PdhCloseQuery(query)
                raise OSError("no thermal zone counter")
            self._pdh, self._query, self._counter = pdh, query, counter
            return True
        except (OSError, AttributeError) as error:
            log.info("thermal zones: %s", error)
            self.failed = True
            return False

    def read(self) -> float | None:
        """The hottest zone, in degrees C."""
        if not self._open():
            return None

        class Item(ctypes.Structure):  # PDH_FMT_COUNTERVALUE_ITEM_W with a double value
            _fields_ = [("name", ctypes.c_wchar_p), ("status", ctypes.c_uint32), ("value", ctypes.c_double)]

        pdh = self._pdh
        if pdh.PdhCollectQueryData(self._query) != 0:
            return None
        size, count = ctypes.c_uint32(0), ctypes.c_uint32(0)
        pdh.PdhGetFormattedCounterArrayW(self._counter, 0x200, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if pdh.PdhGetFormattedCounterArrayW(self._counter, 0x200, ctypes.byref(size), ctypes.byref(count),
                                            buffer) != 0:
            return None
        items = ctypes.cast(buffer, ctypes.POINTER(Item))
        temps = [zone_celsius(items[i].value) for i in range(count.value) if items[i].status in (0, 1)]
        temps = [t for t in temps if t is not None]
        return max(temps) if temps else None


class AmdGpu:
    """The amdgpu driver's files: gpu_busy_percent, mem_info_vram_*, and its hwmon temperature and power.

    The card with the most VRAM wins, so a laptop's discrete GPU is read rather than its integrated one."""

    def __init__(self, drm: Path = Path("/sys/class/drm")):
        self.device: Path | None = None
        self.hwmon: Path | None = None
        best = -1
        try:
            cards = sorted(drm.glob("card[0-9]*"))
        except OSError:
            cards = []
        for card in cards:
            device = card / "device"
            if "-" in card.name or not (device / "gpu_busy_percent").exists():
                continue
            try:
                if (device / "vendor").read_text().strip().lower() != "0x1002":
                    continue
            except OSError:
                continue
            vram = _read_int(device / "mem_info_vram_total") or 0
            if vram > best:
                best, self.device = vram, device
        if self.device is not None:
            mons = sorted((self.device / "hwmon").glob("hwmon*"))
            self.hwmon = mons[0] if mons else None
            log.info("AMD GPU telemetry from %s", self.device)

    @property
    def found(self) -> bool:
        return self.device is not None

    def read(self) -> dict:
        if self.device is None:
            return {}
        out = {}
        busy = _read_int(self.device / "gpu_busy_percent")
        if busy is not None:
            out["gpu"] = max(0, min(100, busy))
        total, used = _read_int(self.device / "mem_info_vram_total"), _read_int(self.device / "mem_info_vram_used")
        if total and used is not None:
            out["vram"] = round(100 * used / total)
        if self.hwmon is not None:
            temp = _read_int(self.hwmon / "temp1_input")
            if temp is not None:
                out["gpuTemp"] = round(temp / 1000)
            power = _read_int(self.hwmon / "power1_average")
            if power is None:
                power = _read_int(self.hwmon / "power1_input")
            if power is not None:
                out["power"] = round(power / 1_000_000)
        return out


CPU_SENSORS = ("k10temp", "zenpower", "coretemp", "cpu_thermal", "cpu-thermal")
CPU_LABELS = ("tctl", "tdie", "package id 0", "cpu")


def find_cpu_sensor(hwmon: Path = Path("/sys/class/hwmon")) -> Path | None:
    """The temperature file of the CPU's sensor: the package or control temperature when it is labelled."""
    found: dict[str, Path] = {}
    try:
        mons = sorted(hwmon.glob("hwmon*"))
    except OSError:
        return None
    for mon in mons:
        try:
            name = (mon / "name").read_text().strip().lower()
        except OSError:
            continue
        if name not in CPU_SENSORS or name in found:
            continue
        inputs = sorted(mon.glob("temp*_input"))
        if not inputs:
            continue
        chosen = inputs[0]
        for item in inputs:
            try:
                label = (mon / item.name.replace("_input", "_label")).read_text().strip().lower()
            except OSError:
                continue
            if label in CPU_LABELS:
                chosen = item
                break
        found[name] = chosen
    for name in CPU_SENSORS:
        if name in found:
            return found[name]
    return None


class CpuSensor:
    def __init__(self, hwmon: Path = Path("/sys/class/hwmon")):
        self.path = find_cpu_sensor(hwmon)
        if self.path is not None:
            log.info("CPU temperature from %s", self.path)

    def read(self) -> float | None:
        if self.path is None:
            return None
        value = _read_int(self.path)
        return round(value / 1000) if value is not None and 0 < value < 130_000 else None


def linux_process_path(pid: int, proc: Path = Path("/proc")) -> str | None:
    """The program a process runs. For Wine and Proton games that is the Windows exe in its command line (the real
    binary is Wine's loader), which keeps the store folder in the path."""
    base = proc / str(pid)
    try:
        exe = os.readlink(base / "exe")
    except OSError:
        exe = None
    try:
        argv = (base / "cmdline").read_bytes().split(b"\0")
        first = argv[0].decode("utf-8", "replace") if argv else ""
    except OSError:
        first = ""
    if first.lower().endswith(".exe") and (exe is None or "wine" in os.path.basename(exe).lower()
                                           or "proton" in exe.lower()):
        return first
    return exe


def linux_process_alive(pid: int, proc: Path = Path("/proc")) -> bool:
    try:
        state = (proc / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return False
    return state not in ("Z", "X")  # a zombie has ended


def steam_game_process(proc: Path = Path("/proc"), uid: int | None = None) -> tuple[int, str] | None:
    """A running Steam game: a process Steam started (SteamGameId in its environment) whose program sits in a
    game folder. The newest one wins, which is the game rather than its launcher."""
    uid = os.getuid() if uid is None and hasattr(os, "getuid") else uid
    best: tuple[int, str] | None = None
    try:
        entries = [e for e in os.scandir(proc) if e.name.isdigit()]
    except OSError:
        return None
    for entry in entries:
        pid = int(entry.name)
        try:
            if uid is not None and entry.stat().st_uid != uid:
                continue
            environ = (Path(entry.path) / "environ").read_bytes()
        except OSError:
            continue
        marker = environ.find(b"SteamGameId=")
        if marker < 0 or environ[marker + 12:marker + 14] in (b"0\0", b"\0"):
            continue
        path = linux_process_path(pid, proc)
        if path and looks_like_game(path, False, False, []) and (best is None or pid > best[0]):
            best = (pid, path)
    return best


def listed_process(names: list[str], proc: Path = Path("/proc"), uid: int | None = None) -> tuple[int, str] | None:
    """The newest of this user's processes whose program the user named (Linux: there may be no window to ask)."""
    uid = os.getuid() if uid is None and hasattr(os, "getuid") else uid
    best: tuple[int, str] | None = None
    try:
        entries = [e for e in os.scandir(proc) if e.name.isdigit()]
    except OSError:
        return None
    for entry in entries:
        try:
            if uid is not None and entry.stat().st_uid != uid:
                continue
        except OSError:
            continue
        path = linux_process_path(int(entry.name), proc)
        if in_list(path, names) and (best is None or int(entry.name) > best[0]):
            best = (int(entry.name), path)
    return best


class _X11:
    """The X11 window in front: _NET_ACTIVE_WINDOW, its _NET_WM_PID and whether it is fullscreen."""

    def __init__(self):
        self.display = None
        self.failed = False
        self._lock = threading.Lock()

    def _open(self) -> bool:
        if self.failed:
            return False
        if self.display:
            return True
        if not os.environ.get("DISPLAY"):
            self.failed = True
            return False
        try:
            x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        except OSError:
            self.failed = True
            return False
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XInternAtom.restype = ctypes.c_ulong
        x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x11.XGetWindowProperty.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long, ctypes.c_long, ctypes.c_int,
            ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_void_p)]
        x11.XFree.argtypes = [ctypes.c_void_p]
        # a window can close between two calls: the default handler would end the app on BadWindow
        self._handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda d, e: 0)
        x11.XSetErrorHandler(self._handler)
        display = x11.XOpenDisplay(None)
        if not display:
            self.failed = True
            return False
        self.x11, self.display = x11, display
        self.root = x11.XDefaultRootWindow(display)
        atom = lambda name: x11.XInternAtom(display, name, 0)  # noqa: E731
        self.active, self.wm_pid = atom(b"_NET_ACTIVE_WINDOW"), atom(b"_NET_WM_PID")
        self.state, self.fullscreen = atom(b"_NET_WM_STATE"), atom(b"_NET_WM_STATE_FULLSCREEN")
        return True

    def _longs(self, window: int, prop: int) -> list[int]:
        kind, fmt = ctypes.c_ulong(), ctypes.c_int()
        count, after, data = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
        status = self.x11.XGetWindowProperty(self.display, window, prop, 0, 64, 0, 0, ctypes.byref(kind),
                                             ctypes.byref(fmt), ctypes.byref(count), ctypes.byref(after),
                                             ctypes.byref(data))
        if status != 0 or not data.value:
            return []
        try:
            if fmt.value != 32:
                return []
            return list((ctypes.c_ulong * count.value).from_address(data.value))  # format 32 is C longs
        finally:
            self.x11.XFree(data)

    def foreground(self) -> tuple[int, bool] | None:
        with self._lock:
            if not self._open():
                return None
            windows = self._longs(self.root, self.active)
            if not windows or not windows[0]:
                return 0, False
            pids = self._longs(windows[0], self.wm_pid)
            return (pids[0] if pids else 0), self.fullscreen in self._longs(windows[0], self.state)


_x11 = _X11()


def linux_foreground() -> tuple[int, str | None, bool]:
    front = _x11.foreground()
    if front and front[0]:
        pid, full = front
        path = linux_process_path(pid)
        if path and looks_like_game(path, full, False, []):
            return pid, path, full
    game = steam_game_process()
    if game:
        return game[0], game[1], False
    if front and front[0]:
        return front[0], linux_process_path(front[0]), front[1]  # still useful for the user's own exe list
    return 0, None, False
