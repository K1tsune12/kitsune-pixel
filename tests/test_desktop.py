import sys

import pytest

from app import desktop
from app.api import Api
from app.library import Library
from tests.test_modes import ModeDevice


class FakeKey:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    """Just enough of winreg for the Run key."""
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self):
        self.values = {}

    def OpenKey(self, root, path):
        return FakeKey(self.values)

    CreateKey = OpenKey

    def QueryValueEx(self, key, name):
        if name not in key.store:
            raise FileNotFoundError(name)
        return key.store[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        key.store[name] = value

    def DeleteValue(self, key, name):
        if name not in key.store:
            raise FileNotFoundError(name)
        del key.store[name]


def test_autostart_round_trip():
    reg = FakeWinreg()
    assert not desktop.autostart_enabled(reg)
    assert desktop.set_autostart(True, reg, '"C:\\app.exe" --tray')
    assert reg.values["Kitsune Pixel"].endswith("--tray")
    assert not desktop.set_autostart(False, reg)
    assert not desktop.set_autostart(False, reg)  # already off is fine


def test_autostart_needs_the_installed_app():
    # from the sources there is no exe to start
    assert desktop.autostart_command() is None
    with pytest.raises(RuntimeError, match="instalado"):
        desktop.set_autostart(True, FakeWinreg())


class FakeWindow:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a: self.calls.append(name)


def test_window_keeper_follows_the_settings(monkeypatch):
    monkeypatch.setattr(desktop, "WINDOWS", False)
    window, settings = FakeWindow(), {}
    keeper = desktop.WindowKeeper(window, settings)
    assert keeper.on_closing() is True
    keeper.on_minimized()
    assert window.calls == []

    settings.update(closeToTray=True, minimizeToTray=True)
    assert keeper.on_closing() is False
    keeper.on_minimized()
    assert window.calls == ["hide", "hide"]
    keeper.show()
    assert window.calls[-2:] == ["show", "restore"]
    keeper.quit()
    assert window.calls[-1] == "destroy" and keeper.on_closing() is True


@pytest.mark.parametrize("maximized", [True, False])
def test_window_comes_back_as_it_was_left(monkeypatch, maximized):
    """Opened again from its icon, a maximized window used to come back at its normal size."""
    window = FakeWindow()
    monkeypatch.setattr(desktop, "_restore_window", lambda w: w.calls.append("as it was"))
    keeper = desktop.WindowKeeper(window, {"window": {"maximized": maximized}})
    monkeypatch.setattr(desktop, "WINDOWS", True)
    keeper.show()
    assert window.calls == ["show"]  # visible or in the tray: nothing that could resize it
    keeper.on_minimized()
    keeper.show()
    assert window.calls == ["show", "show", "as it was"]

    window.calls.clear()
    monkeypatch.setattr(desktop, "WINDOWS", False)
    keeper.show()
    assert window.calls == ["show", "restore"] + ["maximize"] * maximized

    window.calls.clear()
    monkeypatch.setattr(desktop, "_bring_back_qt", lambda w: w.calls.append("qt") or True)
    keeper.show()
    assert window.calls == ["show", "qt"]  # a Qt window keeps its own maximized state: no restore to undo it


def test_bring_back_needs_a_qt_window():
    assert desktop._bring_back_qt(FakeWindow()) is False
    desktop.watch_maximized_minimize(FakeWindow(), lambda: None)  # nothing to watch, nothing breaks


def test_qt_window_minimized_while_maximized(monkeypatch):
    """pywebview tells only a normal-size window's minimizing, so a maximized one never went to the tray."""
    pytest.importorskip("qtpy")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    import threading
    try:
        from qtpy import QtCore, QtWidgets
    except ImportError as error:  # Qt without its system libraries (libEGL on a bare CI machine)
        pytest.skip(str(error))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    states = QtCore.Qt.WindowState
    window = FakeWindow()
    window.native = QtWidgets.QWidget()
    called = threading.Event()
    desktop.watch_maximized_minimize(window, called.set)
    app.processEvents()
    window.native.setWindowState(states.WindowMaximized)
    window.native.setWindowState(states.WindowMinimized)  # pywebview tells this one itself
    assert not called.wait(0.3)
    window.native.setWindowState(states.WindowMaximized)
    window.native.setWindowState(states.WindowMaximized | states.WindowMinimized)
    assert called.wait(2)

    assert desktop._bring_back_qt(window) is True
    app.processEvents()
    assert window.native.windowState() == states.WindowMaximized  # out of the taskbar, still maximized


def test_window_settings_and_language(tmp_path):
    api = Api(Library(tmp_path), device_factory=ModeDevice)
    state = api.get_state()
    assert state["settings"]["language"] == "pt-BR" and state["settings"]["closeToTray"] is False
    assert state["app"]["version"] and state["app"]["canAutostart"] is False
    assert api.set_setting("language", "es")["language"] == "es"
    assert api.set_setting("closeToTray", 1)["closeToTray"] is True
    with pytest.raises(Exception, match="Idioma"):
        api.set_setting("language", "xx")
    with pytest.raises(Exception, match="instalado"):
        api.set_autostart(True)


@pytest.mark.parametrize("linux", [False, True])
def test_web_cache_is_cleared_only_when_the_ui_changes(tmp_path, monkeypatch, linux):
    from app import main
    monkeypatch.setattr(main, "LINUX", linux)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    if linux:
        cache = tmp_path / "cache" / "kitsune-pixel" / "QtWebEngine"
    else:
        cache = tmp_path / "webview" / "EBWebView" / "Default" / "Cache"
    cache.mkdir(parents=True)
    main._drop_stale_ui_cache(tmp_path)
    assert not cache.exists() and (tmp_path / "ui-stamp.txt").exists()
    cache.mkdir()
    main._drop_stale_ui_cache(tmp_path)
    assert cache.exists()


SCREEN = [(0, 0, 1920, 1080)]


def test_window_opens_where_it_was_left():
    saved = {"x": 300, "y": 120, "width": 1500, "height": 900, "maximized": False}
    assert desktop.window_geometry(saved, SCREEN) == saved
    assert desktop.window_geometry(None, SCREEN) == {"width": 1400, "height": 880, "maximized": False}
    small = desktop.window_geometry({**saved, "width": 400, "height": 300}, SCREEN)
    assert (small["width"], small["height"]) == desktop.WINDOW_MIN


def test_window_off_every_screen_is_centered_again():
    gone = desktop.window_geometry({"x": 2500, "y": 100, "width": 1400, "height": 880, "maximized": True}, SCREEN)
    assert "x" not in gone and gone["maximized"] and gone["width"] == 1400
    second = [(0, 0, 1920, 1080), (1920, 0, 2560, 1440)]
    assert desktop.window_geometry({"x": 2500, "y": 100, "width": 1400, "height": 880}, second)["x"] == 2500


class FakeEvents:
    def __getattr__(self, name):
        return self

    def __iadd__(self, handler):
        return self


class EventWindow:
    events = FakeEvents()


def test_keeper_remembers_the_normal_size_and_place():
    settings, saves = {}, []
    keeper = desktop.WindowKeeper(EventWindow(), settings, lambda: saves.append(dict(settings["window"])))
    keeper.on_resized(1500, 900)
    keeper.on_moved(200, 100)
    keeper.on_maximized()
    keeper.on_resized(1920, 1040)  # maximized: the normal size is kept for later
    keeper.on_moved(-8, -8)
    keeper.on_minimized()
    keeper.on_moved(-32000, -32000)
    keeper.on_restored()  # back from the taskbar, still maximized
    keeper.save()
    assert settings["window"] == {"x": 200, "y": 100, "width": 1500, "height": 900, "maximized": True}
    keeper.on_restored()
    keeper.save()
    assert settings["window"]["maximized"] is False and len(saves) == 2


def test_on_wayland(monkeypatch):
    """The settings tell Wayland users that minimizing cannot reach the tray there."""
    monkeypatch.setattr(desktop, "LINUX", True)
    for name in ("QT_QPA_PLATFORM", "XDG_SESSION_TYPE", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    assert desktop.on_wayland() is False
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    assert desktop.on_wayland() is True
    monkeypatch.setenv("QT_QPA_PLATFORM", "xcb")  # forced through XWayland: minimizing is told there
    assert desktop.on_wayland() is False
    monkeypatch.setattr(desktop, "LINUX", False)
    monkeypatch.delenv("QT_QPA_PLATFORM")
    assert desktop.on_wayland() is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows tray menus")
def test_the_tray_menu_opens_away_from_the_taskbar():
    # a click at the very top (a taskbar up there) opens the menu downward, one at the bottom opens it upward; the
    # spot is always inside the work area, never on the taskbar, where clicks on the menu would reach the taskbar
    TOP_TO_BOTTOM = 0x0020
    x, y, flags = desktop._menu_spot(10, 0)
    assert not flags & TOP_TO_BOTTOM and y >= 0
    x, y, flags = desktop._menu_spot(10, 100_000)
    assert flags & TOP_TO_BOTTOM and y < 100_000
