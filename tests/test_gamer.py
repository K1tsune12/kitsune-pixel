import struct

import pytest

from app import gamer, samples, scheduler, telemetry
from app.api import Api
from app.library import Library
from tests.test_live import Clock
from tests.test_modes import ModeDevice


# ---------- shared memory parsing ----------

def rtss_block(entries, now_ms):
    """A fake RTSS shared memory: header, then app entries of 284 bytes (pid, name, flags, time0, time1, frames)."""
    entry_size, offset = 284, 36
    data = bytearray(struct.pack("<9I", telemetry.RTSS_SIGNATURE, 0x20000, entry_size, offset, len(entries),
                                 0, 0, 0, 0))
    for pid, age_ms, fps in entries:
        entry = bytearray(entry_size)
        struct.pack_into("<I", entry, 0, pid)
        time1 = now_ms - age_ms
        struct.pack_into("<3I", entry, 268, time1 - 1000, time1, fps)
        data += entry
    return bytes(data)


def test_rtss_fps_for_the_game_and_the_latest():
    now = 5_000_000
    data = rtss_block([(10, 100, 144), (20, 50, 60), (30, 9000, 30)], now)
    assert telemetry.parse_rtss(data, 10, now) == 144
    assert telemetry.parse_rtss(data, 30, now) is None  # RTSS stopped counting it
    assert telemetry.parse_rtss(data, None, now) == 60  # the one drawn last
    assert telemetry.parse_rtss(b"junk" * 20, None, now) is None


def test_afterburner_cpu_temperature():
    header = struct.pack("<8I", telemetry.MAHM_SIGNATURE, 0x20000, 32, 3, 1324, 0, 0, 0)

    def entry(name, value):
        e = bytearray(1324)
        e[:len(name)] = name.encode()
        struct.pack_into("<f", e, 1300, value)
        return bytes(e)

    data = header + entry("GPU temperature", 70) + entry("CPU1 temperature", 61) + entry("CPU temperature", 64.5)
    values = telemetry.parse_mahm(data)
    assert values["gpu temperature"] == 70
    assert telemetry.cpu_temp_from(values) == 64.5
    assert telemetry.cpu_temp_from({}) is None


def test_what_counts_as_a_game():
    steam = r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe"
    assert telemetry.looks_like_game(steam, False, False, [])
    assert telemetry.game_name(steam) == "Hades II"
    assert telemetry.looks_like_game(r"C:\Program Files\Epic Games\Fortnite\FortniteClient.exe", True, False, [])
    assert not telemetry.looks_like_game(r"C:\Program Files (x86)\Epic Games\Launcher\EpicGamesLauncher.exe",
                                         True, True, [])
    assert not telemetry.looks_like_game(r"C:\Windows\explorer.exe", True, True, [])
    assert not telemetry.looks_like_game(r"C:\Chrome\chrome.exe", True, False, [])
    assert telemetry.looks_like_game(r"C:\Games\Emu\retroarch.exe", True, True, [])  # fullscreen and RTSS counts it
    assert not telemetry.looks_like_game(r"C:\Games\Emu\retroarch.exe", False, False, [])
    assert telemetry.looks_like_game(r"C:\Games\Emu\retroarch.exe", False, False, [" RetroArch.exe "])
    assert not telemetry.looks_like_game(None, True, True, [])


# ---------- drawing ----------

SNAP = {"cpu": 34, "gpu": 97, "ram": 62, "vram": 40, "gpuTemp": 71, "cpuTemp": None, "power": 90, "fps": 87}


def test_frames_moods_and_options():
    frames, durations = gamer.frames(SNAP, {"theme": "rpg", "rows": ["ram", "vram", "cputemp"]})
    assert len(frames) == len(durations) == 4 and frames[0].size == (32, 32)
    assert gamer.mood(SNAP) == "play"
    assert gamer.mood({**SNAP, "fps": 20}) == "sweat"
    assert gamer.mood({**SNAP, "fps": 200}) == "party"
    assert gamer.mood({**SNAP, "fps": 20, "gpuTemp": 90}) == "fire"
    assert gamer.mood({**SNAP, "gpuTemp": 81, "cpuTemp": None}) == "fire"
    assert gamer.mood({**SNAP, "gpuTemp": 80, "cpuTemp": None, "fps": 100}) == "play"
    assert gamer.mood({**SNAP, "gpuTemp": 70, "fps": 101}) == "party"
    assert gamer.mood({**SNAP, "fps": 59}) == "sweat"
    assert gamer.mood({**SNAP, "fps": 60}) == "play"
    assert gamer.metric({"gpuTemp": None, "cpuTemp": None}, "cputemp") == (None, 0.0)
    assert gamer.metric(SNAP, "gputemp")[0] == 71
    gamer.frames({}, None)  # nothing known still draws
    assert gamer.key(SNAP) != gamer.key({**SNAP, "fps": 88})


def test_options_are_cleaned():
    assert gamer.clean_rows(["temp", "cputemp"]) == ["gputemp", "cputemp"]
    clean = gamer.clean({"theme": "neon", "rows": ["cpu", "cpu", "x", "ram", "gpu", "temp"], "every": 7,
                         "auto": 1, "games": [" a.exe ", "", 3]})
    assert clean == {"theme": "arcade", "rows": ["cpu", "ram", "gpu"], "auto": True, "every": 3,
                     "games": ["a.exe", "3"], "mascot": False, "pet": False,
                     "petSeconds": 10, "gamerSeconds": 20, "device": "auto", "badge": False, "intro": True,
                     "scene": False, "extras": [], "alert": True, "skip": True,
                     "sweatBelow": None, "fireAbove": None, "partyAbove": None}
    assert gamer.clean({"device": "ps5", "badge": 1, "intro": 0, "scene": 1, "theme": "desktop"})["device"] == "ps5"
    assert gamer.clean({"device": "toaster"})["device"] == "auto"
    assert gamer.clean({"theme": "deck", "rows": ["bat"]})["rows"] == ["bat"]


# ---------- game mode ----------

class FakeTelemetry:
    def __init__(self):
        self.snap = dict(SNAP)

    def read(self, pid=None, appid=None):
        return {**self.snap, "at": 0}

    def rtss_counts(self, pid):
        return False

    def stop_fps(self):
        self.stopped = True


@pytest.fixture
def game(tmp_path):
    library = Library(tmp_path)
    api = Api(library, device_factory=ModeDevice)
    clock = Clock()
    live = api._live = scheduler.LiveScheduler(api, clock=clock, today=lambda: clock.today)
    live.telemetry = FakeTelemetry()
    state = {"front": (0, None, False), "alive": True}
    live._foreground = lambda: state["front"]
    live._alive = lambda pid: state["alive"]
    item = library.import_bytes("fox.gif", samples.fox_gif())
    api.set_playlist([{"item": item["id"], "time": 10}])
    api.sync_playlist()
    return api, clock, state


def test_a_game_pins_the_gamer_screen_and_its_end_resumes_the_playlist(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True, "every": 3, "intro": False})
    sent = len(api._device.uploads)
    live.tick()
    assert live.pinned is None
    state["front"] = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)
    clock.advance(2)
    live.tick()
    assert live.pinned == "gamer" and live.game == {"pid": 42, "name": "Hades II", "appid": None}
    assert len(api._device.uploads) == sent + 1 and api._device.uploads[-1][0] is None
    live.telemetry.snap["fps"] = 50
    clock.advance(1)
    live.tick()
    assert len(api._device.uploads) == sent + 1  # waits the 3 s between sends
    clock.advance(2)
    live.tick()
    assert len(api._device.uploads) == sent + 2
    clock.advance(3)
    live.tick()
    assert len(api._device.uploads) == sent + 2  # nothing changed, nothing sent
    state["alive"] = False
    clock.advance(2)
    api._resume_memo = (0.0, None)
    live.tick()
    assert live.game is None and live.pinned is None and not live.paused
    assert api._device.uploads[-1][0] == 0  # the playlist's first slot again


def test_showing_something_by_hand_during_a_game_stays(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True})
    state["front"] = (7, r"C:\XboxGames\Forza\Content\forza.exe", True)
    clock.advance(2)
    live.tick()
    assert live.pinned == "gamer"
    api.show_color("#ff0000")
    state["alive"] = False
    clock.advance(2)
    live.tick()
    assert live.game is None and live.pinned is None and live.paused  # the lamp stays


def test_game_mode_off_leaves_the_screen_alone(game):
    api, clock, state = game
    api.set_gamer({"auto": False})
    state["front"] = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)
    clock.advance(2)
    api._live.tick()
    assert api._live.pinned is None and api._live.game  # known, for the characters and the playlist


def test_gamer_info_for_the_page(game):
    api, _, _ = game
    info = api.gamer_info()
    assert info["snap"]["fps"] == 87 and info["preview"]["width"] == 32 and info["game"] is None
    assert info["options"]["theme"] == "arcade"


def test_mascot_keeps_dark_parts_inside_and_drops_the_background():
    from PIL import Image, ImageDraw
    picture = Image.new("RGB", (200, 160), (20, 22, 45))  # a dark plain background
    draw = ImageDraw.Draw(picture)
    draw.ellipse((40, 20, 160, 140), fill=(160, 90, 200))  # purple blob
    draw.ellipse((75, 50, 125, 100), fill=(5, 5, 5))  # black ball inside it, darker than the background
    sprite = gamer.make_mascot(picture)
    assert sprite.size == (16, 16)
    px = sprite.load()
    assert px[0, 0][3] == 0  # background gone
    center = px[8, 8]
    assert center[3] == 255 and max(center[:3]) < 40  # the black ball stays, lifted off pure black
    frames, _ = gamer.frames(SNAP, {"theme": "purple", "mascot": True}, sprite)
    assert len(frames) == 4
    assert gamer.clean({"mascot": 1})["mascot"] is True
    assert gamer.key(SNAP, {"mascot": True}) != gamer.key(SNAP, {"mascot": False})


def test_the_gamer_screen_takes_turns_with_the_pet_in_its_gaming_look(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True, "pet": True, "gamerSeconds": 20, "petSeconds": 10, "intro": False})
    api.set_pet({"character": "cat", "source": "mood", "mood": "sad"})
    clock.now = 1_000_000.0
    state["front"] = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)
    live.tick()  # the game starts: the FPS has the first 20 s
    clock.advance(2)
    live.tick()
    assert live.pinned == "gamer" and live._pin_kind == "gamer"
    sent = len(api._device.uploads)
    clock.advance(18)  # 20 s in: the pet's turn
    live.tick()
    assert live._pin_kind == "pet" and len(api._device.uploads) == sent + 1
    assert live.pet_state()["mood"] == "gaming"  # it plays along, whatever its own page says
    clock.advance(10)
    live.tick()
    assert live._pin_kind == "gamer"


def test_a_game_opens_with_the_machine_waking_up(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True, "device": "deck"})
    state["front"] = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)
    clock.advance(2)
    live.tick()
    assert live._pin_kind == "intro" and live.sent_key == "intro:deck"
    sent = len(api._device.uploads)
    clock.advance(2)
    live.tick()
    assert len(api._device.uploads) == sent  # the opening plays once, about 3 s
    clock.advance(2)
    live.tick()
    assert live._pin_kind == "gamer" and len(api._device.uploads) == sent + 1


def test_the_gamer_screen_takes_turns_with_the_fox_on_the_machine_and_the_pet(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True, "scene": True, "pet": True, "gamerSeconds": 20, "petSeconds": 10, "intro": False,
                   "device": "ps5"})
    clock.now = 1_000_000.0  # 1_000_000 % 40 = 0: the start of a cycle
    state["front"] = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)
    live.tick()
    assert live._pin_kind == "gamer"
    clock.advance(20)  # 20 s in: the fox on the machine
    live.tick()
    assert live._pin_kind == "scene" and live.sent_key.startswith("scene:ps5")
    clock.advance(10)  # 30 s in: the pet, holding the same machine
    live.tick()
    assert live._pin_kind == "pet" and live.pet_state()["device"] == "ps5"
    clock.advance(10)
    live.tick()
    assert live._pin_kind == "gamer"


def test_on_a_deck_only_the_game_steam_runs_counts(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True, "intro": False})
    api.set_steam_game(None)  # the plugin speaks: from now on processes are not scanned
    state["front"] = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)
    clock.advance(2)
    live.tick()
    assert live.game is None and live.pinned is None
    api.set_steam_game({"appid": 1145350, "name": "Hades II"})
    live.tick()
    assert live.game == {"pid": None, "name": "Hades II", "appid": 1145350} and live.pinned == "gamer"
    api.set_steam_game(None)
    api._resume_memo = (0.0, None)
    live.tick()
    assert live.game is None and live.pinned is None


def test_a_quiet_plugin_ends_its_game(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True, "intro": False})
    api.set_steam_game({"appid": 10, "name": "Game"})
    live.tick()
    assert live.game
    state["alive"] = False
    clock.advance(scheduler.STEAM_STALE_SECONDS + 1)
    api._resume_memo = (0.0, None)
    live.tick()
    assert live.game is None and live._steam_heard == 0.0


def test_a_steam_game_does_not_take_the_screen_while_auto_is_off(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": False})
    api.set_steam_game({"appid": 10, "name": "Game"})
    live.tick()
    assert live.game["appid"] == 10 and live.pinned is None


def test_a_change_merges_so_an_old_page_cannot_undo_another(game):
    api, clock, state = game
    api.set_gamer({"auto": True, "theme": "rpg"})
    api.set_gamer({"auto": False})  # the Decky panel
    assert api.set_gamer({"badge": True}) ["auto"] is False  # a page that only sends its own change
    assert api._library.settings["gamer"]["theme"] == "rpg"


def test_the_users_own_programs_count_while_steam_runs_nothing(game):
    api, clock, state = game
    live = api._live
    found = {"hit": None}
    live._listed = lambda names: found["hit"]
    api.set_gamer({"auto": True, "intro": False, "games": ["retroarch"]})
    api.set_steam_game(None)
    live.tick()
    assert live.game is None
    found["hit"] = (77, "/usr/bin/retroarch")
    clock.advance(2)
    live.tick()
    assert live.game and live.game["pid"] == 77 and live.pinned == "gamer"
    api.set_steam_game(None)  # the plugin keeps talking: the program still ends only with its process
    clock.advance(2)
    live.tick()
    assert live.game
    state["alive"] = False
    api._resume_memo = (0.0, None)
    clock.advance(2)
    live.tick()
    assert live.game is None


def test_in_list_matches_with_or_without_exe():
    assert telemetry.in_list("/usr/bin/retroarch", ["RetroArch.exe"])
    assert telemetry.in_list(r"C:\Games\x\retroarch.exe", ["retroarch"])
    assert not telemetry.in_list("/usr/bin/steam", ["retroarch"])


def test_old_switches_become_extras_and_the_list_wins():
    assert gamer.clean({"scene": True, "pet": True})["extras"] == ["scene", "pet"]
    clean = gamer.clean({"extras": ["monitor", "clock", "toaster", "clock"], "pet": True})
    assert clean["extras"] == ["monitor", "clock"] and clean["pet"] is False


def test_an_alert_brings_the_fps_back_during_the_extras(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True, "extras": ["monitor", "clock"], "gamerSeconds": 20, "petSeconds": 10,
                   "intro": False, "alert": True})
    clock.now = 1_000_000.0
    state["front"] = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)
    live.tick()
    assert live._pin_kind == "gamer"
    clock.advance(21)
    live.tick()
    assert live._pin_kind == "monitor"
    live._alerting = lambda: True  # the GPU went over 80 C
    clock.advance(1)
    live.tick()
    assert live._pin_kind == "gamer"
    clock.advance(19)  # a whole FPS turn, then the extras again even if it stays hot
    live.tick()
    assert live._pin_kind == "gamer"
    clock.advance(2)
    live.tick()
    assert live._pin_kind == "monitor"


class FakeNvml:
    def __init__(self):
        self.failed, self.lib, self.reads = False, None, 0

    def read(self):
        self.lib, self.reads = object(), self.reads + 1
        return {"gpu": 40, "vram": 30, "gpuTemp": 60, "power": 80}


def test_a_sleeping_gpu_is_left_alone():
    reader = telemetry.Telemetry()
    nvml = reader._nvml = FakeNvml()
    sleeping = {"now": True}
    reader._gpu_power.asleep = lambda: sleeping["now"]
    snap = reader.read()
    assert nvml.reads == 0 and nvml.lib is None  # not even the driver's library is loaded
    assert (snap["gpu"], snap["vram"], snap["gpuTemp"]) == (0, 0, None)
    assert snap["sources"]["nvidia"] is True  # it is there, just asleep
    sleeping["now"] = False
    snap = reader.read()
    assert nvml.reads == 1 and (snap["gpu"], snap["gpuTemp"], snap["power"]) == (40, 60, 80)


def test_an_unknown_power_state_reads_as_awake():
    power = telemetry.GpuPower()
    assert isinstance(power.asleep(), bool)  # whatever this machine has, it answers
    power._cm = None
    assert power.asleep() is False
    power = telemetry.GpuPower()
    if power._cm is not None:
        power._devices = ["PCI\\VEN_10DE&DEV_0000\\nothing"]  # a device that is not there
        assert power.asleep() is False


def test_spotify_opened_from_steam_is_not_a_game(game):
    api, clock, state = game
    live = api._live
    api.set_gamer({"auto": True})
    api.set_steam_game({"appid": 2277640539, "name": "Spotify"})
    live.tick()
    assert live.game is None and live.pinned is None
    api.set_steam_game({"appid": 10, "name": "Game"})
    live.tick()
    assert live.game["appid"] == 10


def test_the_user_picks_when_the_fox_reacts():
    capped = {**SNAP, "fps": 40, "gpuTemp": 86}
    assert gamer.mood(capped) == "fire"
    assert gamer.mood(capped, {"fireAbove": 90}) == "sweat"
    assert gamer.mood(capped, {"fireAbove": 0, "sweatBelow": 35}) == "play"
    assert gamer.mood({**capped, "fps": 5}, {"fireAbove": 0, "sweatBelow": 0}) == "play"  # 0: never
    assert gamer.mood({**SNAP, "fps": 61}, {"partyAbove": 60}) == "party"
    assert gamer.mood({**SNAP, "fps": 500}, {"partyAbove": 0}) == "play"
    assert gamer.mood({**SNAP, "fps": 59}, {"sweatBelow": "x", "partyAbove": 61}) == "sweat"  # nonsense: the usual
    assert gamer.fps_color(40) == gamer.fps_color(59) != gamer.fps_color(40, 35)
    assert gamer.key(capped, {"sweatBelow": 50}) != gamer.key(capped, {"sweatBelow": 60})


def test_each_machine_has_its_usual_limits():
    assert gamer.clean({})["sweatBelow"] is None  # not picked: it follows the machine
    assert gamer.limits({}, "laptop") == gamer.limits(None, None) == gamer.USUAL
    assert gamer.limits(gamer.clean({}), "deck") == {"sweatBelow": 30, "fireAbove": 80, "partyAbove": 60}
    assert gamer.limits({"sweatBelow": 0, "partyAbove": 90}, "deck") == {"sweatBelow": 0, "fireAbove": 80,
                                                                         "partyAbove": 90}
    for name, usual in [*gamer.USUAL.items(), *gamer.ON_DEVICE["deck"].items()]:
        assert usual in gamer.LIMITS[name]  # or no button would be lit on the page


def test_the_limits_reach_every_screen(game):
    api, clock, state = game
    live = api._live
    assert api.set_gamer({"device": "deck"})["sweatBelow"] is None
    assert api.gamer_info()["limits"]["sweatBelow"] == 30
    live.snap = {**SNAP, "fps": 40, "at": gamer_time()}
    assert not live._alerting()
    api.set_gamer({"sweatBelow": 50})
    live.snap = {**SNAP, "fps": 40, "at": gamer_time()}
    assert live._alerting() and api.gamer_info()["limits"]["partyAbove"] == 60
    api.set_gamer({"theme": "rpg"})
    assert live.gamer_limits()["sweatBelow"] == 50  # another change keeps it


def gamer_time():
    return scheduler.time.time()


def test_the_corner_fox_burns_beside_the_number_and_never_over_it():
    options = {"theme": "arcade", "rows": ["cpu"]}
    cool = {"fps": 97, "cpu": 50, "gpuTemp": 60}
    for fps in (7, 97, 188, None):
        burning = gamer.frames({**cool, "fps": fps, "gpuTemp": 90}, options)[0]
        calm = gamer.frames({**cool, "fps": fps}, options)[0]
        first = {7: 22, 97: 20, 188: 17, None: 20}[fps]  # the number's first column
        for hot, cold in zip(burning, calm):
            assert hot.crop((0, 0, 16, 14)).tobytes() != cold.crop((0, 0, 16, 14)).tobytes()
            assert hot.crop((first, 5, 32, 14)).tobytes() == cold.crop((first, 5, 32, 14)).tobytes()
        assert len({img.tobytes() for img in burning}) == 4  # the flames move


def test_the_corner_fox_burns_inside_a_framed_theme_and_in_purple():
    snap = {"fps": 60, "cpu": 50, "gpuTemp": 90}
    for img in gamer.frames(snap, {"theme": "rpg"})[0]:
        assert all(img.getpixel((16, y)) == gamer.PALETTES["rpg"]["frame"] for y in range(14))
    orange = gamer.frames(snap, {"theme": "deck"})[0][0].getpixel((8, 7))
    assert gamer.frames(snap, {"theme": "purple"})[0][0].getpixel((9, 8)) == gamer.PURPLE_COAT["O"] != orange
