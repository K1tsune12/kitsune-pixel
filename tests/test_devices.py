import datetime as dt
import sys

import pytest

from app import devices, gamer, pet


def _dmi(tmp_path, name="dmi", **values):
    folder = tmp_path / name
    folder.mkdir()
    for name, value in values.items():
        (folder / name).write_text(value + "\n")
    return folder


def _battery(power, name, level, status="Discharging", scope=None):
    entry = power / name
    entry.mkdir(parents=True)
    (entry / "type").write_text("Battery\n")
    (entry / "capacity").write_text(f"{level}\n")
    (entry / "status").write_text(status + "\n")
    if scope:
        (entry / "scope").write_text(scope + "\n")


linux_only = pytest.mark.skipif(sys.platform == "win32", reason="reads the Linux /sys layout")


@linux_only
@pytest.mark.parametrize("values, expected", [
    ({"sys_vendor": "Valve", "product_name": "Jupiter", "board_name": "Jupiter"}, "deck"),
    ({"sys_vendor": "Valve", "product_name": "Galileo", "board_name": "Galileo"}, "deck"),
    ({"sys_vendor": "Sony Interactive Entertainment", "product_name": "", "board_name": ""}, "ps5"),
    ({"sys_vendor": "Acer", "product_name": "Nitro AN515-46", "chassis_type": "10"}, "laptop"),
    ({"sys_vendor": "ASUS", "product_name": "Desk", "chassis_type": "3"}, "desktop"),
])
def test_the_machine_is_told_by_its_hardware(tmp_path, values, expected):
    assert devices.detect(_dmi(tmp_path, **values), tmp_path / "none") == expected


@linux_only
def test_a_built_in_battery_makes_a_notebook(tmp_path):
    power = tmp_path / "power"
    _battery(power, "BAT1", 50)
    assert devices.detect(_dmi(tmp_path, sys_vendor="Clevo", chassis_type="2"), power) == "laptop"
    pad_only = tmp_path / "pad"
    _battery(pad_only, "ps-controller-battery-aa", 70, scope="Device")
    assert devices.detect(_dmi(tmp_path, "dmi2", chassis_type="3"), pad_only) == "desktop"  # a pad is no laptop


@linux_only
def test_battery_is_the_machines_or_on_a_ps5_the_controllers(tmp_path):
    power = tmp_path / "power"
    _battery(power, "BAT1", 64, "Charging")
    _battery(power, "ps-controller-battery-aa", 30, scope="Device")
    assert devices.battery("deck", power) == {"percent": 64, "charging": True, "source": "system"}
    assert devices.battery("ps5", power) == {"percent": 30, "charging": False, "source": "controller"}
    assert devices.battery("desktop", tmp_path / "nothing") is None


def test_a_picked_machine_wins_over_detection():
    assert devices.resolve("ps5") == "ps5"
    assert devices.resolve("auto") in devices.KINDS
    assert devices.resolve("toaster") in devices.KINDS


@pytest.mark.parametrize("kind", devices.KINDS)
def test_every_machine_has_its_art(kind):
    frames, durations = devices.intro_frames(kind)
    assert len(frames) == devices.INTRO_FRAMES and sum(durations) == 3000
    assert frames[0].tobytes() != frames[-1].tobytes()  # it wakes up
    loop, _ = devices.scene_frames(kind)
    assert all(f.size == (32, 32) for f in loop)
    assert devices.badge_width(kind) <= 16  # fits over the FPS number


def test_the_badge_takes_the_place_of_the_word_fps():
    snap = {"fps": 60, "cpu": 10}
    plain, _ = gamer.frames(snap, {"badge": True})
    with_badge, _ = gamer.frames(snap, {"badge": True}, device="deck")
    assert plain[0].tobytes() != with_badge[0].tobytes()
    off, _ = gamer.frames(snap, {"badge": False}, device="deck")
    assert off[0].tobytes() == plain[0].tobytes()
    assert gamer.key(snap, {"badge": True}, "deck") != gamer.key(snap, {"badge": True}, "ps5")


@pytest.mark.parametrize("theme", ["deck", "ps5", "laptop", "desktop"])
def test_machine_themes_and_the_battery_meter(theme):
    snap = {"fps": 90, "battery": {"percent": 12, "charging": False}}
    frames, _ = gamer.frames(snap, {"theme": theme, "rows": ["bat"]})
    assert len(frames) == 4
    assert gamer.metric(snap, "bat") == (12, 0.12)
    assert gamer.metric({}, "bat") == (None, 0.0)


def test_the_pet_plays_on_the_same_machine():
    options = pet.clean({"character": "fox", "source": "mood", "mood": "gaming"})
    state = pet.resolve(options, dt.datetime(2026, 12, 10, 15), None, "play")
    bare, _ = pet.frames(options, state)
    deck, _ = pet.frames(options, {**state, "device": "deck"})
    assert bare[0].tobytes() != deck[0].tobytes()
    assert pet.key(options, state) != pet.key(options, {**state, "device": "deck"})


def test_android_is_a_phone(monkeypatch):
    monkeypatch.setattr(sys, "getandroidapilevel", lambda: 33, raising=False)
    assert devices.detect() == "phone"


def test_the_fox_plays_on_the_phone_in_a_loop_that_moves():
    frames, durations = devices.scene_frames("phone")
    assert len(frames) == len(durations) == devices.SCENE_FRAMES
    assert len({frame.tobytes() for frame in frames}) == devices.SCENE_FRAMES
    assert devices.scene_frames("phone", music=True)[0][1].tobytes() != frames[1].tobytes()
