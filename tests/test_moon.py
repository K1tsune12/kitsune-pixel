"""The moon's real phase on every screen, and the weather the fireflies stay home in."""
from __future__ import annotations

import datetime as dt

import pytest
from PIL import Image

from app import characters, live, moon, night, pet

from test_gamer import game  # noqa: F401 - the fixture

NIGHT = dt.datetime(2026, 12, 15, 23, 30)


@pytest.mark.parametrize("when, at", [
    ("2000-01-06 18:14", 0.0), ("2024-04-08 18:21", 0.0), ("2026-08-12 17:37", 0.0),  # two of them solar eclipses
    ("2022-11-08 11:02", 0.5), ("2025-03-14 06:55", 0.5), ("2026-08-28 04:18", 0.5)])  # lunar eclipses
def test_the_phase_matches_known_moons(when, at):
    phase = moon.phase(dt.datetime.fromisoformat(when + "+00:00"))
    assert abs((phase - at + 0.5) % 1 - 0.5) < 0.002
    assert abs(moon.light(phase) - at * 2) < 0.001


def halves(look, radius=5.5):
    img = Image.new("RGB", (13, 13))
    moon.draw(img, 6, 6, radius, look)
    side = lambda xs: sum(img.getpixel((x, y))[0] for x in xs for y in range(13))  # noqa: E731
    return side(range(6)), side(range(7, 13))


@pytest.mark.parametrize("radius", [3.3, 3.5, 5.5])
def test_the_lit_side_turns_over_in_the_south(radius):
    for at in (0.12, 0.25, 0.4):  # growing
        left, right = halves((at, False), radius)
        assert right > left
        assert halves((at, True), radius)[0] > halves((at, True), radius)[1]
    left, right = halves((0.75, False), radius)
    assert left > right
    assert sum(halves((0.1, True), radius)) < sum(halves((0.25, True), radius)) < sum(halves((0.5, True), radius))
    assert sum(halves((0.0, True), radius)) > 0  # the new moon keeps an outline


def test_every_screen_shows_tonights_moon():
    clear = {"kind": "clear", "temp": 20, "isDay": False}
    full, new = (0.5, True), (0.0, True)
    for layout in ("scene", "fox"):
        a, b = (live.fox_weather_frames(clear, {"layout": layout}, tonight=t)[0][0] for t in (full, new))
        assert a.tobytes() != b.tobytes()
    options = pet.clean({"source": "mood", "mood": "sleep", "surprises": False})
    state = pet.resolve(options, NIGHT, None, None)
    assert pet.frames(options, {**state, "moon": full})[0][0].tobytes() != \
        pet.frames(options, {**state, "moon": new})[0][0].tobytes()
    assert pet.key(options, {**state, "moon": full}) != pet.key(options, {**state, "moon": new})
    for scene in ("sky", "full"):
        days = [live.fox_clock_frames(NIGHT.replace(day=d), scene=scene, weather_data=clear, south=True)[0][0]
                .crop((20, 0, 32, 10)).tobytes() for d in (9, 17, 24)]
        assert len(set(days)) == 3


@pytest.fixture
def flights(monkeypatch):
    seen = []
    monkeypatch.setattr(night, "firefly", lambda *a, **k: seen.append("night"))
    monkeypatch.setattr(pet, "_fireflies", lambda *a, **k: seen.append("calm"))
    return seen


@pytest.mark.parametrize("kind", night.WET)
def test_no_firefly_flies_in_the_rain(flights, kind):
    wet = {"kind": kind, "temp": 18, "isDay": False}
    for scene in live.CLOCK_SCENES:
        live.fox_clock_frames(NIGHT, scene=scene, weather_data=wet)
    for mood in ("sleep", "calm"):
        for look in pet.LOOKS:
            options = pet.clean({"source": "mood", "mood": mood, "look": look, "period": "night"})
            pet.frames(options, pet.resolve(options, NIGHT, wet, None))
            pet.frames(options, {**pet.resolve(options, NIGHT, None, None), "wet": True})  # not dressed for it
    assert not flights
    options = pet.clean({"source": "mood", "mood": "calm", "period": "night"})
    pet.frames(options, pet.resolve(options, NIGHT, None, None))
    live.fox_clock_frames(NIGHT)
    assert {"night", "calm"} == set(flights)


def test_the_sleeper_shakes_the_firefly_off():
    frames = live.fox_clock_frames(NIGHT)[0]
    heads = [f.crop((8, 0, 24, 6)).tobytes() for f in frames]
    still = [i for i in range(len(frames)) if i not in night.SHAKE]
    assert all(heads[i] != heads[still[0]] for i in night.SHAKE)


@pytest.mark.parametrize("kind", ["clear", "partly", "cloudy", "fog", "rain", "storm", "snow"])
@pytest.mark.parametrize("scene", ["full", "sky"])
def test_the_letter_z_stays_readable_in_any_weather(monkeypatch, kind, scene):
    spots = []
    real = night.zz
    monkeypatch.setattr(night, "zz", lambda img, frame, small, big: (
        spots.append([img.getpixel((small[0] + x, small[1] + y)) for x in range(4) for y in range(-1, 4)]),
        real(img, frame, small, big)))
    live.fox_clock_frames(NIGHT, scene=scene, weather_data={"kind": kind, "temp": 18, "isDay": False})
    cloud = {(130, 135, 155), (125, 125, 145)}
    assert spots and not any(cloud & set(under) for under in spots)  # beside the cloud, never over it


@pytest.mark.parametrize("name", list(characters.CHARACTERS))
def test_the_scarf_leaves_the_nose_in_sight(name):
    bare, dressed = live._canvas(), live._canvas()
    characters.draw(bare, name, 8, 0, 0, {})
    characters.draw(dressed, name, 8, 0, 0, {"scarf": True})
    assert bare.tobytes() != dressed.tobytes()
    art = characters.sprite(name)
    nose = [(x, y) for x in range(5, 11) for y in range(10, 16)
            if art.getpixel((x, y))[3] and sum(art.getpixel((x, y))[:3]) < 150]
    assert all(dressed.getpixel((8 + x, y)) == bare.getpixel((8 + x, y)) for x, y in nose)


def test_the_rain_soaks_whoever_has_no_umbrella():
    evening = NIGHT.replace(hour=20)
    rain, dry = ({"kind": k, "temp": 18, "isDay": False} for k in ("rain", "cloudy"))
    for scene in live.CLOCK_SCENES:
        frames, durations = live.fox_clock_frames(evening, scene=scene, weather_data=rain)
        assert len(frames) == 19 and sum(durations) == 8000  # it shakes itself at the end of the loop
        digits = live._canvas()
        live._time_digits(digits, "2030", 2 if scene == "peek" else 17, (255, 122, 26), False, None)
        lit = [(x, y) for x in range(32) for y in range(32) if digits.getpixel((x, y)) != (0, 0, 0)]
        assert all(f.getpixel(spot) == digits.getpixel(spot) for f in frames for spot in lit)
    assert len(live.fox_clock_frames(NIGHT, weather_data=rain)[0]) == 8  # asleep: wet, but it does not shake
    assert len(live.fox_clock_frames(evening, weather_data=rain, character="frog")[0]) == 8  # the frog enjoys it
    assert len(live.fox_clock_frames(evening, weather_data=dry)[0]) == 8
    soaked, plain = live._canvas(), live._canvas()
    characters.draw(soaked, "fox", 0, 0, 0, {"wet": True})
    characters.draw(plain, "fox", 0, 0, 0, {})
    assert sum(soaked.crop((0, 0, 16, 5)).tobytes()) < sum(plain.crop((0, 0, 16, 5)).tobytes()) * 0.85


@pytest.mark.parametrize("name", ["fox", "wolf"])
@pytest.mark.parametrize("mood", ["sleep", "love", "calm"])
def test_the_big_face_wears_its_beanie_on_the_head(name, mood):
    options = pet.clean({"character": name, "look": "face", "source": "mood", "mood": mood, "surprises": False})
    snow = {"kind": "snow", "temp": 0, "isDay": False}
    red = lambda c: c[0] > 150 and c[1] < 80 and c[2] < 100  # noqa: E731
    for frame in pet.frames(options, pet.resolve(options, NIGHT, snow, None))[0]:
        rows = [y for y in range(32) if sum(red(frame.getpixel((x, y))) for x in range(12, 20)) >= 5]
        assert min(rows) <= 3 and max(rows) < 13  # it stands between the ears and leaves the forehead free
        assert all(red(frame.getpixel((x, 6))) for x in range(12, 20))  # no letter or heart over it


@pytest.mark.parametrize("name", [n for n in characters.CHARACTERS if n not in ("fox", "arctic", "violet", "wolf")])
def test_no_letter_over_the_pompom(name):
    options = pet.clean({"character": name, "look": "body", "source": "mood", "mood": "sleep", "surprises": False})
    snow = {"kind": "snow", "temp": 0, "isDay": False}
    for frame in pet.frames(options, pet.resolve(options, NIGHT, snow, None))[0]:
        assert (255, 255, 255) in [frame.getpixel((x, y)) for x in (15, 16) for y in range(1, 4)]
        assert all(not (c[2] > 100 and c[2] > c[0] + 40) for c in (frame.getpixel((x, y)) for x in range(12, 20)
                                                                  for y in range(3)))


def test_an_empty_mascot_does_not_break_the_scarf():
    empty = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    img = live._canvas()
    characters.draw(img, characters.MASCOT, 8, 0, 0, {"scarf": True, "wet": True, "beanie": True}, empty)


def test_the_clock_leaves_early_enough_to_change_on_the_minute(game):  # noqa: F811
    scheduler = game[0]._live
    scheduler._today = lambda: dt.datetime(2026, 12, 15, 23, 29, 57)
    late = scheduler.key("foxclock")
    scheduler._send_seconds["foxclock"] = 4.0
    assert late.startswith("202612152329") and scheduler.key("foxclock").startswith("202612152330")
