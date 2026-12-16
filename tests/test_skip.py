"""The screens that skip their turn in the playlist, a game and a song together, and the night of the sleepers."""
from __future__ import annotations

import datetime as dt

import pytest

from app import characters, devices, gamer, live, night, pet

from test_gamer import game  # noqa: F401 - the fixture
from test_spotify import SONG

NIGHT = dt.datetime(2026, 12, 15, 23, 30)
HADES = (42, r"D:\SteamLibrary\steamapps\common\Hades II\Hades2.exe", True)


@pytest.fixture
def playlist(game):  # noqa: F811
    """A GIF of 10 s, Spotify for 20 s and the clock for 20 s."""
    api, clock, state = game
    live_ = api._live
    state["song"] = None
    live_.nowplaying.snapshot = lambda: state["song"]
    live_.nowplaying.playing = lambda: bool(state["song"] and state["song"]["playing"])
    live_._start_stream = lambda: None
    gif = api._library.playlist[0]
    api.set_playlist([gif, {"live": "spotify", "time": 20}, {"live": "clock", "time": 20}])
    api.set_spotify({"skip": True})
    live_.resumed()
    return api, clock, state


def walk(api, clock, seconds):
    """What was up in each second."""
    seen = []
    for _ in range(seconds):
        api._live.tick()
        seen.append(api._live.showing)
        clock.advance(1)
    return seen


def test_a_closed_spotify_is_skipped_and_stays_in_the_playlist(playlist):
    api, clock, state = playlist
    assert "spotify" not in walk(api, clock, 70)
    assert api._library.playlist[1]["live"] == "spotify"
    state["song"] = {**SONG, "playing": False}  # paused is not closed
    assert "spotify" in walk(api, clock, 70)
    state["song"] = None
    api.set_spotify({"skip": False})
    assert "spotify" in walk(api, clock, 70)  # without the option, the empty screen shows


def test_closing_spotify_gives_the_rest_of_its_turn_away(playlist):
    api, clock, state = playlist
    state["song"] = dict(SONG)
    while api._live.showing != "spotify":
        walk(api, clock, 1)
    state["song"] = None
    assert walk(api, clock, 4)[-1] == "spotify"  # the gap between two songs is not the end
    assert "spotify" not in walk(api, clock, 30)[6:]


def test_gifs_run_on_until_a_skipped_screen_comes_back(playlist):
    api, clock, state = playlist
    gif = api._library.playlist[0]
    api.set_playlist([gif, {"live": "spotify", "time": 20}])
    api._live.resumed()
    walk(api, clock, 3)
    sent = len(api._device.uploads)
    assert set(walk(api, clock, 120)) == {None}
    assert len(api._device.uploads) == sent  # the display loops on its own: nothing is sent again
    state["song"] = dict(SONG)
    assert walk(api, clock, 2)[-1] == "spotify"  # its place went by long ago, so it comes at once


def test_alone_in_the_playlist_it_is_never_skipped(playlist):
    api, clock, state = playlist
    api.set_playlist([{"live": "spotify", "time": 20}])
    api._resume_memo = (0.0, None)
    api._live.resumed()
    assert set(walk(api, clock, 60)) == {"spotify"}


def test_the_sound_screen_waits_for_music(playlist):
    api, clock, state = playlist
    quiet = {"on": True}
    api._live.sound_snap = lambda: {"level": 0.0 if quiet["on"] else 0.6, "bpm": 120, "quiet": quiet["on"]}
    api.set_sound({"skip": True})
    api.set_playlist([{"live": "sound", "time": 20}, {"live": "clock", "time": 20}])
    api._live.resumed()
    assert "sound" not in walk(api, clock, 60)
    quiet["on"] = False
    walk(api, clock, 1)
    quiet["on"] = True
    assert "sound" not in walk(api, clock, 60)  # one notification is not music
    quiet["on"] = False
    assert "sound" in walk(api, clock, 45)


def test_the_gamer_screen_takes_its_turn_only_during_a_game(playlist):
    api, clock, state = playlist
    live_ = api._live
    api.set_gamer({"auto": False})
    api.set_playlist([{"live": "gamer", "time": 20}, {"live": "clock", "time": 20}])
    live_.resumed()
    assert "gamer" not in walk(api, clock, 60)
    state["front"] = HADES
    seen = walk(api, clock, 60)
    assert "gamer" in seen and "clock" in seen and live_.pinned is None  # in turns: it does not take over
    state["alive"], state["front"] = False, (0, None, False)
    assert "gamer" not in walk(api, clock, 60)[3:]
    api.set_gamer({"skip": False})
    assert "gamer" in walk(api, clock, 60)


def test_game_mode_turned_on_during_a_game_takes_the_screen(playlist):
    api, clock, state = playlist
    api.set_gamer({"auto": False, "intro": False})
    state["front"] = HADES
    walk(api, clock, 5)
    assert api._live.game and api._live.pinned is None
    api.set_gamer({"auto": True})
    walk(api, clock, 5)
    assert api._live.pinned == "gamer"


def test_a_game_keeps_the_characters_awake(playlist):
    api, clock, state = playlist
    live_ = api._live
    live_._today = lambda: NIGHT
    options = pet.clean({"source": "mood", "mood": "sleep", "surprises": False, "game": False})
    assert live_.pet_state(options)["mood"] == "sleep"
    asleep, key = live_.render("foxclock")[0], live_.key("foxclock")
    live_.game = {"pid": 1, "name": "x", "appid": None}
    assert live_.pet_state(options)["mood"] == "happy"
    assert live_.render("foxclock")[0] != asleep and live_.key("foxclock") != key


def test_a_game_and_a_song_show_together():
    def look(**flags):
        img = live._canvas()
        characters.draw(img, "fox", 8, 8, 0, flags)
        return img.tobytes()
    assert len({look(), look(music=True), look(game=True), look(music=True, game=True)}) == 4
    for shape in ("body", "face"):
        options = pet.clean({"look": shape, "source": "mood", "mood": "gaming", "surprises": False})
        state = pet.resolve(options, NIGHT, None, "play")
        assert pet.frames(options, state)[0][0].tobytes() != \
            pet.frames(options, {**state, "music": True})[0][0].tobytes()
    for kind in devices.SCENES:
        assert devices.scene_frames(kind)[0][0].tobytes() != devices.scene_frames(kind, True)[0][0].tobytes()
    snap = {"fps": 80}
    assert gamer.key(snap) != gamer.key(snap, music=True)


@pytest.mark.parametrize("name", ["fox", "wolf", "cat"])
@pytest.mark.parametrize("shape", ["body", "face"])
def test_sleepers_have_fireflies_unless_it_rains(name, shape):
    options = pet.clean({"character": name, "look": shape, "source": "mood", "mood": "sleep", "surprises": False})
    state = pet.resolve(options, NIGHT, None, None)

    def sparks(frames):
        return sum(1 for f in frames for i in range(0, 3072, 3)
                   if (c := f.tobytes()[i:i + 3])[1] > 150 and c[1] > c[0] and c[2] < c[1] * 0.6)
    assert sparks(pet.frames(options, state)[0]) > 10
    rain = {**state, "weather": {"kind": "rain", "temp": 20, "isDay": False}}
    assert sparks(pet.frames(options, rain)[0]) == 0


def test_the_fox_lies_down_to_sleep():
    options = pet.clean({"source": "mood", "mood": "sleep", "surprises": False, "character": "fox", "look": "body"})
    frame = pet.frames(options, pet.resolve(options, NIGHT, None, None))[0][0]
    assert frame.getpixel((24, 27)) != (0, 0, 0)  # its body reaches the ground on the right, where it had only legs
    assert frame.getpixel(night.CURLED_NOSE)[0] < 120  # the dark nose, on the paws


def test_the_fireflies_cross_the_whole_panel_without_a_jump():
    from PIL import Image
    for i in range(len(night.ROUTES)):
        spots = [night._route(i, k / night.FRAMES) for k in range(night.FRAMES + 1)]
        xs = [x for x, _ in spots]
        assert min(xs) < 2 and max(xs) > 29
        for (ax, ay), (bx, by) in zip(spots, spots[1:]):  # the last one closes the loop
            assert abs(ax - bx) < 3 and abs(ay - by) < 4
    noses = []
    for frame in range(night.FRAMES):
        img = Image.new("RGB", (32, 32))
        night.visitor(img, frame, night.CURLED_NOSE)
        noses.append(img.getpixel((night.CURLED_NOSE[0], night.CURLED_NOSE[1] - 1))[1] > 100)
    assert sum(noses) >= night.LEAVES - night.LANDS + 1


@pytest.mark.parametrize("scene", live.CLOCK_SCENES)
def test_the_clocks_sleeper_says_z_and_the_digits_stay_clean(scene):
    frames, durations = live.fox_clock_frames(NIGHT, scene=scene)
    assert len(frames) == night.FRAMES and set(durations) == {night.FRAME_MS}
    rows = []
    img = live._canvas()
    night.zz(img, 0, (2, 2), None)
    for y in range(6):
        rows.append("".join("#" if img.getpixel((x, y)) != (0, 0, 0) else "." for x in range(2, 6)))
    assert ["####", "..#.", ".#..", "####"] == [r for r in rows if "#" in r]
    digits = live._canvas()
    live._time_digits(digits, "2330", 2 if scene == "peek" else 17, (255, 122, 26), False, None)
    lit = [(x, y) for x in range(32) for y in range(32) if digits.getpixel((x, y)) != (0, 0, 0)]
    for frame in frames:  # no firefly in front of the time
        assert all(frame.getpixel(spot) == digits.getpixel(spot) for spot in lit)
