import datetime as dt

import pytest

from app import birthday, pet, samples, scheduler
from app.api import Api
from app.library import Library
from tests.test_live import Clock
from tests.test_modes import ModeDevice
from tests.test_sound import FakeListener


@pytest.fixture
def party(tmp_path):
    library = Library(tmp_path)
    api = Api(library, device_factory=ModeDevice)
    clock = Clock()
    clock.today = dt.datetime(2026, 12, 12, 10, 14, 0)
    live = api._live = scheduler.LiveScheduler(api, clock=clock, today=lambda: clock.today)
    live.listener = FakeListener()
    live._watch_game = lambda now: None  # a game open on this machine must not take the display
    item = library.import_bytes("fox.gif", samples.fox_gif())
    api.set_playlist([{"item": item["id"], "time": 10}])
    api.sync_playlist()
    return api, clock, live


def test_clean_keeps_a_real_date_and_a_short_name():
    assert birthday.clean({"date": "1/2", "name": "  Kit   su  "}) == {"date": "01/02", "name": "Kit su", "party": True}
    assert birthday.clean({"date": "31/02"})["date"] == ""
    assert birthday.clean({"date": "29/02"})["date"] == "29/02"
    assert len(birthday.clean({"name": "x" * 40})["name"]) == birthday.NAME_MAX
    assert birthday.clean(None) == birthday.DEFAULT


def test_set_birthday_merges_and_refuses_a_bad_date(party):
    api, _, _ = party
    api.set_birthday({"date": "12/12"})
    assert api.set_birthday({"name": "Kitsune"}) == {"date": "12/12", "name": "Kitsune", "party": True}
    with pytest.raises(Exception, match="25/04"):
        api.set_birthday({"date": "40/13"})
    assert api.birthday_options()["date"] == "12/12"


@pytest.mark.parametrize("lang", ["pt", "en", "es"])
def test_the_party_draws_the_greeting_and_any_name(lang):
    frames, durations = birthday.frames("Ana Júlia", lang)
    assert len(frames) == len(durations) > 24 and all(f.size == (32, 32) for f in frames)
    assert frames[0].getbbox() and frames[-1].getbbox()


def test_the_party_comes_on_its_day_and_gives_the_screen_back(party):
    api, clock, live = party
    api.set_sound({"mode": "rhythm"})
    api.show_live("sound")
    live.tick()
    api.set_birthday({"date": "12/12", "name": "Kitsune"})
    sent = len(api._device.uploads)
    clock.advance(1)
    live.tick()  # 10:14, the first sight of the day: the party now
    assert live._party_until and len(api._device.uploads) == sent + 1
    assert live.state()["label"] == "Aniversário"
    clock.advance(30)
    live.tick()
    assert len(api._device.uploads) == sent + 1  # sent once, it keeps playing
    clock.advance(birthday.PARTY_SECONDS)
    live.tick()  # over: the pinned sound screen comes back
    assert not live._party_until and live.pinned == "sound" and len(api._device.uploads) == sent + 2
    clock.advance(5 * 60)
    live.tick()  # 10:20: not again in the same half hour
    assert not live._party_until
    clock.today = clock.today.replace(minute=30)
    live.tick()  # 10:30: again
    assert live._party_until


def test_no_party_on_another_day_or_when_it_is_off(party):
    api, clock, live = party
    api.set_birthday({"date": "13/12"})
    live.tick()
    assert not live._party_until
    api.set_birthday({"date": "12/12", "party": False})
    live.tick()
    assert not live._party_until


def test_the_pet_uses_the_settings_birthday_when_its_own_is_empty(party):
    api, _, live = party
    api.set_birthday({"date": "12/12"})
    assert live.pet_options()["birthday"] == "12/12"
    api.set_pet({"birthday": "01/05"}) if hasattr(api, "set_pet") else None
    if hasattr(api, "set_pet"):
        assert live.pet_options()["birthday"] == "01/05"
    state = pet.resolve({**live.pet_options(), "birthday": "12/12", "surprises": True, "source": "mood",
                         "mood": "happy"}, dt.datetime(2026, 12, 12, 15), None, None)
    assert state["mood"] == "party"


def test_leap_day_birthdays_party_on_the_28th_in_other_years():
    options = birthday.clean({"date": "29/02"})
    assert birthday.is_today(options, dt.datetime(2027, 2, 28, 12))
    assert not birthday.is_today(options, dt.datetime(2028, 2, 28, 12))
    assert birthday.is_today(options, dt.datetime(2028, 2, 29, 12))


def test_no_party_over_something_shown_by_hand(party):
    api, clock, live = party
    api.set_birthday({"date": "12/12"})
    live.took_over()  # a GIF, a drawing or a timer the user put up
    live.tick()
    assert not live._party_until


def _hats(img, leaning=False) -> int:
    """How many whole party hats, pompom to brim, are in the picture."""
    from app import characters

    pixels = img.convert("RGB").load()
    dots = [(x, y, characters.PARTY_HAT_COLORS[ch]) for y, row in enumerate(characters.PARTY_HAT)
            for x, ch in enumerate(row) if ch != "."]
    tilts = (0, 1, -1) if leaning else (0,)
    return sum(any(all(pixels[left + x + (tilt if y < 4 else 0), top + y] == color for x, y, color in dots)
                   for tilt in tilts) for left in range(25) for top in range(24))


def test_the_party_hat_points_up():
    from app import characters

    widths = [sum(ch != "." for ch in row) for row in characters.PARTY_HAT]
    assert widths == sorted(widths) and widths[0] == 2 and widths[-1] == 8


def _party_state(kind=None):
    from app import pet

    return {"mood": "party", "period": "afternoon", "game": None,
            "weather": {**pet.FAKE_WEATHER[kind], "isDay": True} if kind else None}


def test_every_animal_wears_the_whole_party_hat():
    """Never cut by the edge, hidden by an umbrella or left behind by the breathing, for every species and look."""
    from app import bigpet, pet

    seeds, seed = {}, 0
    while len(seeds) < len(bigpet.SPECIES):
        seeds.setdefault(bigpet.animal(seed)["species"], f"g{seed}")
        seed += 1
    for name in [*bigpet.BUILTIN, *seeds.values()]:
        for look in pet.LOOKS:
            for kind in (None, "rain", "cold", "hot"):
                frames = pet.frames({"character": name, "look": look}, _party_state(kind))[0]
                assert all(_hats(frame) == 1 for frame in frames), (name, look, kind)


def test_the_users_own_mascot_wears_it_too():
    from PIL import Image

    from app import characters, pet

    mascot = Image.new("RGBA", (16, 16), (20, 90, 60, 255))
    for look in pet.LOOKS:
        frames = pet.frames({"character": characters.MASCOT, "look": look}, _party_state(), mascot)[0]
        assert all(_hats(frame) == 1 for frame in frames), look


def test_both_wear_it_on_the_birthday():
    frames = birthday.frames("Suki")[0]
    assert all(_hats(frame, leaning=True) == 2 for frame in frames)
