"""The Linux side, tested with plain files so it runs on any system."""
import os
import sys
from pathlib import Path

import pytest

from app import desktop, paths, telemetry


def test_data_dir_follows_xdg():
    home = Path("/home/fox")
    assert paths.default_data_dir({}, home, windows=False) == home / ".local" / "share" / "kitsune-pixel"
    assert paths.default_data_dir({"XDG_DATA_HOME": "/data"}, home, windows=False) == Path("/data/kitsune-pixel")
    assert paths.default_data_dir({"APPDATA": "C:/AppData"}, home, windows=True) == Path("C:/AppData/Kitsune Pixel")


def test_downloads_from_user_dirs():
    home = Path("/home/fox")
    text = '# comment\nXDG_DESKTOP_DIR="$HOME/Desktop"\nXDG_DOWNLOAD_DIR="$HOME/Baixados"\n'
    assert paths.xdg_user_dir("DOWNLOAD", text, home) == Path("/home/fox/Baixados")
    assert paths.xdg_user_dir("DOWNLOAD", 'XDG_DOWNLOAD_DIR="/mnt/data/dl"', home) == Path("/mnt/data/dl")
    assert paths.xdg_user_dir("DOWNLOAD", 'XDG_DOWNLOAD_DIR="$HOME/"', home) is None  # disabled: points at home
    assert paths.xdg_user_dir("MUSIC", text, home) is None


def test_desktop_quote():
    assert desktop.desktop_quote("/home/deck/Applications/KitsunePixel.AppImage") == \
        "/home/deck/Applications/KitsunePixel.AppImage"
    assert desktop.desktop_quote("/home/deck/My Apps/kp") == '"/home/deck/My Apps/kp"'
    assert desktop.desktop_quote('/a$b') == '"/a\\\\$b"'  # \$ in the spec, its backslash doubled by the file format


@pytest.fixture
def on_linux(monkeypatch):
    monkeypatch.setattr(desktop, "WINDOWS", False)
    monkeypatch.setattr(desktop, "LINUX", True)


def test_linux_autostart_entry(tmp_path, on_linux, monkeypatch):
    entry = desktop.autostart_entry({"XDG_CONFIG_HOME": str(tmp_path)})
    assert entry == tmp_path / "autostart" / "kitsune-pixel.desktop"
    assert not desktop.autostart_enabled(entry=entry)
    command = "/home/deck/KitsunePixel.AppImage --tray"
    assert desktop.set_autostart(True, command=command, entry=entry)
    assert desktop.desktop_fields(entry.read_text())["Exec"] == command
    entry.write_text(entry.read_text().replace("Exec=", "Exec=/old/place "))
    monkeypatch.setattr(desktop, "autostart_command", lambda: command)
    desktop.refresh_autostart(entry=entry)  # the app moved: the entry follows it
    assert desktop.desktop_fields(entry.read_text())["Exec"] == command
    assert not desktop.set_autostart(False, entry=entry)
    assert not entry.exists()
    assert not desktop.set_autostart(False, entry=entry)  # already off is fine
    monkeypatch.setattr(desktop, "autostart_command", lambda: None)
    with pytest.raises(RuntimeError, match="sistema"):
        desktop.set_autostart(True, entry=entry)  # from the sources there is nothing to start


def test_desktop_fields_only_reads_the_main_group():
    text = "[Desktop Entry]\nExec=a --tray\nHidden=true\n[Desktop Action x]\nExec=b\n"
    assert desktop.desktop_fields(text) == {"Exec": "a --tray", "Hidden": "true"}


def test_child_env_drops_bundled_library_paths(monkeypatch):
    env = desktop.clean_child_env({"LD_LIBRARY_PATH": "/tmp/_MEI/lib", "LD_LIBRARY_PATH_ORIG": "/usr/local/lib",
                                   "HOME": "/home/fox"})
    assert env == {"LD_LIBRARY_PATH": "/usr/local/lib", "HOME": "/home/fox"}
    monkeypatch.setattr("sys.frozen", True, raising=False)
    assert "LD_LIBRARY_PATH" not in desktop.clean_child_env({"LD_LIBRARY_PATH": "/tmp/_MEI/lib"})


def test_certificates_of_the_system_it_runs_on(tmp_path, monkeypatch):
    """Built on Ubuntu, OpenSSL looks in /usr/lib/ssl, which SteamOS and Fedora do not have."""
    from types import SimpleNamespace
    monkeypatch.setattr(desktop, "LINUX", True)
    bundle = tmp_path / "ca-certificates.crt"
    files = (str(tmp_path / "missing.crt"), str(bundle))
    nothing = SimpleNamespace(cafile=None, capath=None)
    env = {}
    assert desktop.use_system_certificates(env, nothing, files) is None and env == {}
    bundle.write_text("certificates")
    for there in (SimpleNamespace(cafile="/x", capath=None), SimpleNamespace(cafile=None, capath="/x")):
        assert desktop.use_system_certificates(env, there, files) is None and env == {}
    assert desktop.use_system_certificates(env, nothing, files) == str(bundle)
    assert env == {"SSL_CERT_FILE": str(bundle)}
    monkeypatch.setattr(desktop, "LINUX", False)
    assert desktop.use_system_certificates({}, nothing, files) is None


def test_display_state_from_drm(tmp_path):
    def connector(name, status, enabled, dpms):
        for key, value in (("status", status), ("enabled", enabled), ("dpms", dpms)):
            _write(tmp_path / name / key, value + "\n")

    assert desktop.drm_display_on(tmp_path) is None
    connector("card0-DP-1", "disconnected", "disabled", "Off")
    connector("card0-Writeback-1", "unknown", "disabled", "On")
    assert desktop.drm_display_on(tmp_path) is None  # nothing connected to judge by
    connector("card0-eDP-1", "connected", "disabled", "Off")  # the Deck's screen, turned off when idle
    assert desktop.drm_display_on(tmp_path) is False
    connector("card0-eDP-1", "connected", "enabled", "On")
    assert desktop.drm_display_on(tmp_path) is True
    connector("card0-eDP-1", "connected", "enabled", "Off")  # legacy DPMS off
    connector("card1-HDMI-A-1", "connected", "enabled", "On")  # but another screen is lit
    assert desktop.drm_display_on(tmp_path) is True


def test_keeper_does_not_hide_without_a_tray():
    class Window:
        hidden = False

        def hide(self):
            self.hidden = True

    window = Window()
    keeper = desktop.WindowKeeper(window, {"closeToTray": True, "minimizeToTray": True})
    keeper.tray_ok = False
    assert keeper.on_closing() is True
    keeper.on_minimized()
    assert not window.hidden


def test_cpu_and_ram_from_proc():
    idle, total = telemetry.proc_stat_times("cpu  100 0 50 800 50 0 0 0 0 0\ncpu0 1 2 3\n")
    assert (idle, total) == (850, 1000)
    meminfo = "MemTotal:       16000000 kB\nMemFree:  1000000 kB\nMemAvailable:   12000000 kB\n"
    assert telemetry.meminfo_used(meminfo) == 25
    assert telemetry.meminfo_used("MemFree: 1 kB\n") is None


def test_cpu_use_between_readings():
    t = telemetry.Telemetry.__new__(telemetry.Telemetry)
    t._cpu_prev, t.last = None, {}
    assert t._cpu_from((850, 1000)) is None
    assert t._cpu_from((900, 1200)) == 75  # 50 idle of 200


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_amd_gpu_from_sysfs(tmp_path):
    for card, vram, busy in (("card0", 512 * 2**20, "7"), ("card1", 8 * 2**30, "42")):
        device = tmp_path / card / "device"
        _write(device / "vendor", "0x1002\n")
        _write(device / "gpu_busy_percent", busy)
        _write(device / "mem_info_vram_total", str(vram))
        _write(device / "mem_info_vram_used", str(vram // 4))
    _write(tmp_path / "card1-eDP-1" / "device" / "gpu_busy_percent", "0")  # a connector, not a card
    mon = tmp_path / "card1" / "device" / "hwmon" / "hwmon7"
    _write(mon / "temp1_input", "61000")
    _write(mon / "power1_input", "15000000")
    gpu = telemetry.AmdGpu(tmp_path)
    assert gpu.found
    assert gpu.read() == {"gpu": 42, "vram": 25, "gpuTemp": 61, "power": 15}  # the card with more VRAM
    assert not telemetry.AmdGpu(tmp_path / "none").found


def test_cpu_temperature_sensor(tmp_path):
    _write(tmp_path / "hwmon1" / "name", "acpitz")
    _write(tmp_path / "hwmon1" / "temp1_input", "40000")
    _write(tmp_path / "hwmon5" / "name", "k10temp")
    _write(tmp_path / "hwmon5" / "temp1_input", "55000")
    _write(tmp_path / "hwmon5" / "temp1_label", "Tctl")
    sensor = telemetry.CpuSensor(tmp_path)
    assert sensor.read() == 55
    assert telemetry.CpuSensor(tmp_path / "none").read() is None


@pytest.mark.skipif(os.name == "nt", reason="needs symlinks and Linux /proc semantics")
def test_proton_game_found_by_its_windows_exe(tmp_path):
    proc = tmp_path
    game = proc / "4242"
    game.mkdir()
    os.symlink("/home/deck/.steam/steamapps/common/Proton 9.0/files/bin/wine64-preloader", game / "exe")
    exe = "Z:\\home\\deck\\.local\\share\\Steam\\steamapps\\common\\Fox Game\\FoxGame.exe"
    (game / "cmdline").write_bytes(exe.encode() + b"\0--fullscreen\0")
    (game / "environ").write_bytes(b"HOME=/home/deck\0SteamGameId=480\0")
    tool = proc / "4100"
    tool.mkdir()
    os.symlink("/home/deck/.local/share/Steam/steamapps/common/SteamLinuxRuntime_sniper/pressure-vessel/bin/pv",
               tool / "exe")
    (tool / "cmdline").write_bytes(b"pv\0")
    (tool / "environ").write_bytes(b"SteamGameId=480\0")
    assert telemetry.linux_process_path(4242, proc) == exe
    assert telemetry.steam_game_process(proc, uid=os.getuid()) == (4242, exe)
    assert telemetry.game_name(exe) == "Fox Game"


def test_linux_game_folders():
    assert telemetry.looks_like_game("/home/deck/.local/share/Steam/steamapps/common/Celeste/Celeste", False,
                                     False, [])
    assert not telemetry.looks_like_game(
        "/home/deck/.local/share/Steam/steamapps/common/Proton 9.0/files/bin/wine64-preloader", False, False, [])
    assert not telemetry.looks_like_game(
        "/home/deck/.local/share/Steam/steamapps/common/SteamLinuxRuntime_sniper/run", False, False, [])


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="abstract unix sockets")
def test_core_steps_aside_when_the_app_opens(monkeypatch, tmp_path):
    import socket
    import threading

    from app import desktop
    monkeypatch.setenv("KITSUNE_PIXEL_DATA", str(tmp_path))
    monkeypatch.setattr(desktop, "_instance_socket", None)
    assert desktop.claim_single_instance(notify=False)  # the core
    core = desktop._instance_socket
    assert desktop.instance_running()
    assert not desktop.claim_single_instance(notify=False)  # a second core leaves it alone

    def step_aside():
        def let_go():
            core.shutdown(socket.SHUT_RDWR)
            core.close()
        threading.Timer(0.3, let_go).start()
        return desktop.YIELD

    desktop.listen_for_show(step_aside)
    assert desktop.claim_single_instance()  # the app takes over once the core has let go
    desktop._instance_socket.close()
