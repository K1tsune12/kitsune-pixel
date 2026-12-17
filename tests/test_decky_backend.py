"""The Decky backend (decky/main.py) with a stand-in for Decky's own module: how it keeps the core running."""
import importlib.util
import logging
import os
import sys
import types
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the plugin runs on Linux (pwd, abstract sockets)")


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    fake = types.SimpleNamespace(
        DECKY_PLUGIN_DIR=str(tmp_path / "plugin"), DECKY_PLUGIN_SETTINGS_DIR=str(tmp_path / "settings"),
        DECKY_PLUGIN_LOG_DIR=str(tmp_path), DECKY_USER=os.environ.get("USER", ""), DECKY_USER_HOME=str(tmp_path),
        DECKY_PLUGIN_VERSION="test", logger=logging.getLogger("decky-test"))
    monkeypatch.setitem(sys.modules, "decky", fake)
    spec = importlib.util.spec_from_file_location("kp_decky_main", Path(__file__).parent.parent / "decky" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Ended:
    def __init__(self, code):
        self.returncode = code

    def poll(self):
        return self.returncode


def test_missing_core_is_reported(plugin):
    core = plugin.Core()
    core.watch(True)
    assert core.state == "missing"


def test_core_that_steps_aside_waits_as_busy(plugin, monkeypatch):
    core = plugin.Core()
    starts = []
    monkeypatch.setattr(core, "start", lambda: starts.append(1))
    for code in (0, plugin.EXIT_BUSY):
        core.proc = Ended(code)
        core.watch(True)
        assert core.state == "busy" and core.proc is None
    assert len(starts) == 2  # it tries again, and start() itself waits while the app holds the display


def test_crashes_back_off(plugin, monkeypatch):
    core = plugin.Core()
    starts = []
    monkeypatch.setattr(core, "start", lambda: starts.append(1))
    core.proc = Ended(1)
    core.watch(True)
    assert core.state == "error" and core.error == "exit 1" and not starts  # waits before the next try
    core.retry_at = 0
    core.watch(True)
    assert starts == [1]


def test_turned_off_stops_the_core(plugin, monkeypatch):
    core = plugin.Core()
    stopped = []
    monkeypatch.setattr(core, "alive", lambda: True)
    monkeypatch.setattr(core, "stop", lambda: stopped.append(1))
    core.watch(False)
    assert stopped == [1] and core.state == "stopped"


def test_app_running_finds_the_one_copy_socket(plugin):
    import socket
    uid = os.getuid()
    assert not plugin.app_running(uid + 12345)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(f"\0kitsune-pixel-{uid + 12345}")
    server.listen(1)
    try:
        assert plugin.app_running(uid + 12345)
    finally:
        server.close()


def test_settings_round_trip(plugin):
    plugin.save_settings({"enabled": False})
    assert plugin.load_settings() == {"enabled": False}


def test_port_from_remote_json(plugin, tmp_path):
    folder = tmp_path / ".local" / "share" / "kitsune-pixel"
    folder.mkdir(parents=True)
    assert plugin._port() == plugin.DEFAULT_PORT
    (folder / "remote.json").write_text('{"port": 48000}', encoding="utf-8")
    assert plugin._port() == 48000
    (folder / "remote.json").write_text('{"port": 80}', encoding="utf-8")
    assert plugin._port() == plugin.DEFAULT_PORT


def test_a_taken_port_is_swapped_for_a_spare_one(plugin, monkeypatch):
    """An outgoing connection of any program can be given our port by the system, and hold it for a minute after."""
    import socket
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        taken = other.getsockname()[1]
        spare = plugin._free_port(taken)
        assert spare in plugin.SPARE_PORTS
        monkeypatch.setattr(plugin, "SPARE_PORTS", ())
        assert plugin._free_port(taken) == taken  # nothing free: the core says so itself
    assert plugin._free_port(taken) == taken

    core = plugin.Core()
    core.token, core.port = "t" * 32, spare
    assert core._env(plugin._user())["KITSUNE_PIXEL_PORT"] == str(spare)
