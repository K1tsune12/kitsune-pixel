import json
import math
import asyncio

import pytest

from app import samples
from app.api import Api
from app.library import Library


class FakeDevice:
    """Stands in for DeviceService: records uploads and clears, like the real one runs coroutines."""

    def __init__(self, emit):
        self.emit = emit
        self.state = "connected"
        self.address = "AA:BB"
        self.uploads = []
        self.clears = []

    def run(self, coro, timeout=None):
        return asyncio.run(coro)

    def snapshot(self):
        return {"state": self.state, "address": self.address, "name": "IDM-TEST", "info": {"width": 32, "height": 32}}

    async def upload(self, gif, slot, display_time=10, progress=None):
        self.uploads.append((slot, display_time, len(gif)))
        if progress:
            progress(1, 1)
        return 0.1

    async def clear_slots(self, slots):
        self.clears.append(sorted(slots))

    async def connect(self, address, name=None):
        return self.snapshot()

    async def disconnect(self, patience=8):
        self.state = "disconnected"
        return self.snapshot()

    def shutdown(self):
        pass


@pytest.fixture
def api(tmp_path):
    library = Library(tmp_path)
    instance = Api(library, device_factory=FakeDevice)
    for name, build in samples.STARTERS:
        library.import_bytes(name, build())
    return instance


def ids(api):
    return [item["id"] for item in api.list_items()]


def test_import_rejects_bad_files(api):
    with pytest.raises(Exception, match="Formato"):
        api.import_data("x.txt", "aGVsbG8=")
    with pytest.raises(Exception, match="Não consegui ler"):
        api.import_data("x.gif", "aGVsbG8=")
    assert len(api.list_items()) == 3


def test_params_persist_and_reload(api, tmp_path):
    first = ids(api)[0]
    api.save_params(first, {"zoom": 2.5, "colors": 32, "speed": 1.5})
    reopened = Library(tmp_path)
    params = reopened.get(first)["params"]
    assert params["zoom"] == 2.5 and params["colors"] == 32 and params["speed"] == 1.5


def test_preview_cache_matches_render(api):
    first = ids(api)[0]
    cached = api.preview(first)
    again = api.preview(first)
    assert cached["fingerprint"] == again["fingerprint"]
    assert api.render(first, api.list_items()[0]["params"])["fingerprint"] == cached["fingerprint"]


def test_sync_sends_only_changes_and_resumes(api):
    a, b, c = ids(api)
    device = api._device
    api.set_playlist([{"item": a, "time": 5}, None, {"item": b, "time": 30}] + [None] * 9)

    first = api.sync_playlist(False)
    assert first["sent"] == 2
    assert [u[0] for u in device.uploads] == [0, 2]
    assert device.uploads[1][1] == 30
    assert device.clears == [[1] + list(range(3, 12))]  # unknown empty slots are cleared once

    device.uploads.clear()
    device.clears.clear()
    second = api.sync_playlist(False)
    assert second["sent"] == 0
    assert device.clears == []
    assert [u[0] for u in device.uploads] == [0]  # re-sending the first slot ends a "show now" pause

    device.uploads.clear()
    api.set_playlist([{"item": a, "time": 5}, None, {"item": b, "time": 60}, {"item": c, "time": 10}] + [None] * 8)
    third = api.sync_playlist(False)
    assert third["sent"] == 2
    assert [u[0] for u in device.uploads] == [2, 3]

    device.uploads.clear()
    device.clears.clear()
    forced = api.sync_playlist(True)
    assert forced["sent"] == 3
    assert device.clears == [[1] + list(range(4, 12))]


def test_edit_marks_slot_for_resend(api):
    a = ids(api)[0]
    device = api._device
    api.set_playlist([{"item": a, "time": 10}] + [None] * 11)
    api.sync_playlist(False)
    device.uploads.clear()
    api.save_params(a, {"brightness": 0.5})
    result = api.sync_playlist(False)
    assert result["sent"] == 1


def test_delete_removes_from_playlist(api):
    a = ids(api)[0]
    api.set_playlist([{"item": a, "time": 10}] + [None] * 11)
    result = api.delete_item(a)
    assert result["playlist"][0] is None
    assert a not in ids(api)


def test_playlist_drops_unknown_items(api):
    clean = api.set_playlist([{"item": "nope", "time": 10}, {"item": ids(api)[0], "time": 99999}])
    assert clean[0] is None
    assert clean[1]["time"] == 3600
    assert len(clean) == 12


def test_many_saves_at_once_lose_nothing(api):
    """The interface saves from several threads: they shared a temporary file, and one of them failed."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        for done in [pool.submit(api.set_setting, "ledStyle", ("round", "square")[i % 2]) for i in range(80)]:
            done.result()
    saved = json.loads((api._library.root / "settings.json").read_text(encoding="utf-8"))
    assert saved["ledStyle"] == api._library.settings["ledStyle"]


def test_a_broken_picture_is_named_without_the_apps_own_paths(api):
    with pytest.raises(Exception) as error:
        api.import_data("quebrada.png", "AAAA")
    assert str(error.value) == "Não consegui ler quebrada.png"


def test_show_now_uses_index_none(api):
    a = ids(api)[0]
    api.show_now(a)
    assert api._device.uploads[0][0] is None


def test_empty_playlist_needs_an_explicit_wipe(api):
    device = api._device
    with pytest.raises(Exception, match="não tem GIFs"):
        api.sync_playlist(False)
    assert device.clears == [] and device.uploads == []
    result = api.sync_playlist(False, True)
    assert result["cleared"] == 12 and device.clears == [list(range(12))]


def test_sync_requires_connection(api):
    api.set_playlist([{"item": ids(api)[0], "time": 10}])
    api._device.state = "disconnected"
    with pytest.raises(Exception, match="Conecte"):
        api.sync_playlist(False)


def test_color_settings_belong_to_the_display(api):
    a = ids(api)[0]
    api.save_params(a, {"brightness": 0.3, "contrast": 1.8, "saturation": 0.1, "gamma": 3.0})
    used = api._library.effective(api._library.get(a)["params"])
    assert (used["brightness"], used["contrast"], used["saturation"], used["gamma"]) == (1.0, 1.0, 1.0, 2.2)

    _, before = api._library.output(a)
    api.set_setting("screenSaturation", 5)
    assert api._library.settings["screenSaturation"] == 2.0
    api.set_setting("ledCorrection", False)
    used = api._library.effective({})
    assert used["saturation"] == 2.0 and used["gamma"] == 1.0
    _, after = api._library.output(a)
    assert after != before  # the GIF is drawn again, so the next sync sends it again


def test_led_correction_strength(api):
    assert api._gamma() == 2.2
    assert api.set_setting("ledGamma", 9)["ledGamma"] == 3.0
    assert api._gamma() == 3.0 and api._library.effective({})["gamma"] == 3.0
    api.set_setting("ledCorrection", False)
    assert api._gamma() == 1.0


def test_slot_time_can_count_plays_of_the_animation(api):
    heart = next(i for i in ids(api) if api._library.get(i)["name"] == "Coração")
    loop = sum(api._library.output(heart)[0]["durations"]) / 1000  # 1.2 s
    playlist = api.set_playlist([{"item": heart, "time": 10, "loops": 3}, {"item": heart, "time": 7, "loops": 0}])
    assert playlist[0] == {"item": heart, "time": math.ceil(3 * loop), "loops": 3}
    assert playlist[1] == {"item": heart, "time": 7}  # no plays: plain seconds
    api.sync_playlist()
    assert api._device.uploads[0][1] == math.ceil(3 * loop)
    # the animation gets twice as slow: the plays keep their count, the seconds follow at the next send
    api._library.set_params(heart, {**api._library.get(heart)["params"], "speed": 0.5})
    assert api._wanted()[0][2] == math.ceil(3 * loop * 2)


def test_weather_look_and_clock_character_are_cleaned(api):
    look = api.set_weather_look({"layout": "info", "character": "penguin", "unit": "F"})
    assert look == {"character": "penguin", "layout": "info", "unit": "F", "react": True, "refresh": 10}
    assert api.set_weather_look({"refresh": 5})["refresh"] == 5
    assert api.set_weather_look({"refresh": 7})["refresh"] == 10  # only the offered choices
    assert api.set_weather_look({"unit": "C"})["refresh"] == 10
    assert api.set_weather_look({"layout": "nope", "character": "someone"})["layout"] == "scene"
    assert api._library.settings["weatherLook"]["character"] == "fox"
    clock = api.set_clock({"style": 8, "fox": True, "character": "bunny", "scene": "sky", "extra": "temp", "react": False})
    assert (clock["character"], clock["scene"], clock["extra"], clock["react"]) == ("bunny", "sky", "temp", False)
    assert api.set_clock({"style": 8, "fox": True, "scene": "x", "date": False})["extra"] == "temp"  # kept
    assert [c["id"] for c in api.characters()][:2] == ["fox", "arctic"]
    preview = api.live_preview("foxclock", {"style": 8, "character": "cat", "scene": "peek"})
    assert preview["width"] >= 32
    assert api._library.settings["clock"]["character"] == "bunny"  # a preview saves nothing
