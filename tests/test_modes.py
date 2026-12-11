import base64
import inspect
import io
import time

import pytest
from PIL import Image

from idotmatrix.client import IDotMatrixClient

from app import modes
from app.api import Api
from app.library import Library
from tests.test_library_api import FakeDevice


class Recorder:
    """A stand-in client: every awaited call is recorded as (module.method, args, kwargs)."""

    def __init__(self, log, path=""):
        self._log = log
        self._path = path

    def __getattr__(self, name):
        return Recorder(self._log, f"{self._path}.{name}" if self._path else name)

    def __call__(self, *args, **kwargs):
        self._log.append((self._path, args, kwargs))

        async def done():
            return None

        return done()


class ModeDevice(FakeDevice):
    def __init__(self, emit):
        super().__init__(emit)
        self.calls = []

    async def command(self, action):
        if self.state != "connected":
            raise RuntimeError("Conecte a tela primeiro")
        return await action(Recorder(self.calls))


@pytest.fixture
def api(tmp_path):
    return Api(Library(tmp_path), device_factory=ModeDevice)


def calls(api):
    return api._device.calls


def assert_real_signature(path, args, kwargs):
    """The recorded call must bind to the real idotmatrix client method, so a renamed argument fails here."""
    client = IDotMatrixClient(mac_address="AA:BB:CC:DD:EE:FF", install_signal_handlers=False)
    target = client
    for part in path.split("."):
        target = getattr(target, part)
    inspect.signature(target).bind(*args, **kwargs)


def test_every_mode_call_matches_the_library(api):
    api.show_clock({"style": 3, "date": False, "hour24": False, "color": "#ff0000"})
    api.show_text({"text": "  oi   raposa ", "font": "Rain-DRM3.otf", "mode": 2, "speed": 50, "colorMode": 1,
                   "color": "#00ff00", "background": "#000080"})
    api.show_color("#ffffff")
    api.timer("start", 5, 30)
    api.timer("pause")
    api.stopwatch("start")
    api.scoreboard(3, 1200)
    api.microphone(9, 150)
    api.set_eco({"enabled": True, "start": "23:30", "end": "6:05", "brightness": 1})
    assert calls(api)
    for path, args, kwargs in calls(api):
        assert_real_signature(path, args, kwargs)


def test_clock_syncs_time_first_and_remembers(api):
    api.show_clock({"style": 99, "date": True, "hour24": True, "color": "#ff7a1a"})
    names = [c[0] for c in calls(api)]
    assert names == ["common.get_device_info", "clock.show"]
    kwargs = calls(api)[1][2]
    assert kwargs["style"] == modes.CLOCK_STYLES - 1
    assert api._library.settings["clock"] == {"style": 7, "date": True, "hour24": True, "color": "#ff7a1a", "fox": False}


def test_led_correction_darkens_mode_colors(api):
    api.show_color("#808080")
    corrected = calls(api)[-1][1][0]
    assert corrected[0] < 64  # 128 with gamma 2.2 is about 56
    api.set_setting("ledCorrection", False)
    api.show_color("#808080")
    assert calls(api)[-1][1][0] == (128, 128, 128)
    assert api._library.settings["lamp"] == "#808080"


def test_led_correction_turns_off_nearly_dark_channels():
    assert modes.led_color((255, 122, 26), 2.2) == (255, 50, 0)  # orange stays orange, without a blue tint
    assert modes.led_color((255, 255, 255), 2.2) == (255, 255, 255)
    assert modes.led_color((0, 0, 0), 2.2) == (0, 0, 0)
    assert modes.led_color((255, 122, 26), 1.0) == (255, 122, 26)


def test_text_is_cleaned_and_remembered(api):
    api.show_text({"text": "  oi   raposa ", "mode": 99, "speed": 1, "colorMode": -3, "color": "zzz"})
    path, args, kwargs = calls(api)[-1]
    assert path == "text.show_text" and args[0] == "oi raposa"
    assert kwargs["text_mode"] == modes.TEXT_MODES - 1 and kwargs["speed"] == 5 and kwargs["text_color_mode"] == 0
    assert kwargs["text_bg_color"] is None
    assert api._library.settings["text"]["text"] == "oi raposa"
    with pytest.raises(Exception, match="Escreva"):
        api.show_text({"text": "   "})


def effect_frames(count=4, size=32):
    frames = [base64.b64encode(bytes([i * 40, 80, 200 - i * 40]) * size * size).decode() for i in range(count)]
    return frames, [100] * count, size, size


def test_effect_is_sent_as_the_gif_the_page_draws(api):
    with pytest.raises(Exception, match="2 cores"):
        api.show_effect({"style": 0, "colors": ["#ff0000"]}, *effect_frames())
    result = api.show_effect({"style": 7, "colors": ["#ff0000"] * 9}, *effect_frames())
    slot, _, size = api._device.uploads[-1]
    assert slot is None and size == result["bytes"]  # shown now, not the device's own effect
    assert not [c for c in calls(api) if c[0].startswith("effect.")]
    assert api._library.settings["effect"] == {"style": 7, "colors": ["#ff0000"] * 7}


def test_tool_arguments_are_clamped(api):
    assert api.scoreboard(-4, 5000) == [0, 999]
    api.microphone(0, -10)
    assert calls(api)[-1][1] == (1, 0)
    with pytest.raises(Exception, match="maior que zero"):
        api.timer("start", 0, 0)
    with pytest.raises(Exception, match="desconhecida"):
        api.stopwatch("explode")


def test_eco_validates_and_saves(api):
    saved = api.set_eco({"enabled": True, "start": "7:05", "end": "23:59", "brightness": 300})
    assert saved == {"enabled": True, "start": "07:05", "end": "23:59", "brightness": 100}
    assert api._library.settings["eco"] == saved
    with pytest.raises(Exception, match="Horário"):
        api.set_eco({"enabled": True, "start": "25:00", "end": "07:00"})


def test_modes_need_a_connection(api):
    api._device.state = "disconnected"
    with pytest.raises(Exception):
        api.show_color("#ffffff")


def test_text_preview_strip():
    strip = modes.text_preview("AB", None, (32, 32))
    w, h = strip["width"], strip["height"]
    assert (w, h) in ((16, 16), (32, 32))
    bits = base64.b64decode(strip["bits"])
    assert len(bits) == w * h and 0 < sum(bits) < w * h
    assert all(f["file"] for f in modes.fonts())


def test_font_path_rejects_escapes():
    with pytest.raises(ValueError):
        modes.font_path("../../evil.otf")
    assert modes.font_path(None) is None
    assert modes.font_path("Rain-DRM3.otf").endswith("Rain-DRM3.otf")


def test_drawing_round_trip(api):
    rgb = bytes([255, 122, 26] * 4 + [0, 0, 0] * 12)
    png = modes.drawing_png(rgb, 4, 4)
    assert Image.open(io.BytesIO(png)).getpixel((0, 0)) == (255, 122, 26)
    gif = modes.drawing_gif(rgb, 4, 4, 2.2)
    frame = Image.open(io.BytesIO(gif)).convert("RGB")
    assert frame.size == (4, 4)
    r, g, b = frame.getpixel((0, 0))
    assert r == 255 and g < 122  # the LED correction pulls the mid tones down
    with pytest.raises(ValueError):
        modes.drawing_gif(rgb[:-3], 4, 4, 1.0)

    item = api.save_drawing("Teste", base64.b64encode(rgb).decode(), 4, 4)
    assert item["name"] == "Teste" and item["params"]["resample"] == "pixel"
    result = api.show_drawing(base64.b64encode(rgb).decode(), 4, 4)
    assert result["seconds"] >= 0 and api._device.uploads[-1][0] is None


class PowerDevice(FakeDevice):
    def __init__(self, emit):
        super().__init__(emit)
        self.info = {"screenOn": True}
        self.power = []

    async def set_power(self, on):
        self.power.append(on)
        self.info["screenOn"] = on


def test_display_follows_the_monitor(tmp_path):
    api = Api(Library(tmp_path), device_factory=PowerDevice)
    device = api._device
    api._monitor_changed(True)  # Windows reports the state at once: nothing to do
    assert device.power == []
    api._monitor_changed(False)
    api._monitor_changed(True)
    assert device.power == [False, True]

    api.set_power(False)  # turned off by hand: the monitor waking does not light it
    api._monitor_changed(False)
    api._monitor_changed(True)
    assert device.power == [False, True, False]

    api.set_power(True)
    api.set_setting("followMonitor", False)
    api._monitor_changed(False)
    assert device.power == [False, True, False, True]


def test_monitor_change_needs_a_connection(tmp_path):
    api = Api(Library(tmp_path), device_factory=PowerDevice)
    api._device.state = "disconnected"
    api._monitor_changed(False)
    assert api._device.power == []


def test_drawn_animation_is_shown_and_saved_as_a_gif(api):
    before = dict(api._library.settings.get("effect") or {})
    result = api.show_animation(*effect_frames(6))
    slot, _, size = api._device.uploads[-1]
    assert slot is None and size == result["bytes"]
    assert (api._library.settings.get("effect") or {}) == before  # the drawing page leaves the effect alone
    item = api.save_animation("Animação teste", *effect_frames(3))
    assert item["name"] == "Animação teste"
    with pytest.raises(Exception, match="inválid"):
        api.show_animation([], [], 32, 32)


def test_the_device_clock_keeps_the_fox_clocks_look(api):
    api._remember("clock", {"fox": True, "character": "cat", "scene": "sky", "extra": "temp", "react": False})
    api.show_clock({"style": 2, "date": True, "hour24": False, "color": "#ffffff"})
    clock = api._library.settings["clock"]
    assert clock["fox"] is False and clock["style"] == 2
    assert (clock["character"], clock["scene"], clock["extra"], clock["react"]) == ("cat", "sky", "temp", False)


def test_show_live_clock_is_the_clock_chosen_on_the_clock_page(api):
    api._remember("clock", {"fox": True})
    assert api.show_live("clock")["pinned"] == "foxclock"
    api._remember("clock", {"fox": False})
    assert api.show_live("clock")["pinned"] == "clock"


def test_display_sleeps_with_the_system_and_wakes_connected_again(tmp_path):
    library = Library(tmp_path)
    library.settings["deviceAddress"] = "AA"
    api = Api(library, device_factory=PowerDevice)
    device = api._device
    connects = []

    def connect(address, name):
        connects.append(address)
        device.state = "connected"
    api._connect = connect
    api._sleep_changed(True)  # the Deck's power button: dark, then the link is let go before it sleeps
    assert device.power == [False] and device.state == "disconnected"
    api._sleep_changed(False)
    for _ in range(40):
        if device.power == [False, True]:
            break
        time.sleep(0.1)
    assert connects == ["AA"] and device.power == [False, True]


def test_waking_without_a_link_before_stays_disconnected(tmp_path):
    api = Api(Library(tmp_path), device_factory=PowerDevice)
    api._device.state = "disconnected"  # the user let it go by hand
    api._sleep_changed(True)
    api._sleep_changed(False)
    time.sleep(0.2)
    assert api._device.power == [] and api._device.state == "disconnected"


def test_waking_leaves_a_display_turned_off_by_hand(tmp_path):
    api = Api(Library(tmp_path), device_factory=PowerDevice)
    api.set_power(False)
    api._sleep_changed(True)
    api._sleep_changed(False)
    time.sleep(0.3)
    assert api._device.power == [False]


def test_shutdown_runs_once(tmp_path):
    api = Api(Library(tmp_path), device_factory=PowerDevice)
    calls = []
    api._device.shutdown = lambda: calls.append(1)
    api._shutdown()
    api._shutdown()
    assert calls == [1]
