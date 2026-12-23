"""The phone interface (app/ui/m) against the core it talks to."""
import re
from pathlib import Path

from app import convert, devices, live, modes, pet, remote, spotify, weather
from app.api import Api
from app.library import DISPLAY_TIMES, LIVE_ENTRIES, Library

UI = Path(__file__).parent.parent / "app" / "ui" / "m"
JS = (UI / "m.js").read_text(encoding="utf-8")


def _choices(name):
    """The ids of a [["id", "Label"], ...] table in m.js."""
    body = re.search(rf"const {name} = (\[\[.*?\]\]);", JS, re.S).group(1)
    return tuple(re.findall(r'\["(\w+)",', body))


def test_every_call_exists_and_is_open_to_the_page():
    calls = set(re.findall(r'\b(?:api|tryApi)\("(\w+)"', JS))
    assert len(calls) > 20
    for name in calls:
        assert callable(getattr(Api, name, None)), name
        assert name not in remote.BLOCKED, name


def test_the_choices_are_the_ones_the_core_knows():
    assert set(_choices("CLOCK_SCENES")) == set(live.CLOCK_SCENES)
    assert set(_choices("CLOCK_EXTRAS")) == set(live.CLOCK_EXTRAS)
    assert set(_choices("WEATHER_LAYOUTS")) == set(weather.LAYOUTS)
    assert set(_choices("PET_SOURCES")) == set(pet.SOURCES)
    assert set(_choices("PET_LOOKS")) == set(pet.LOOKS)
    assert set(_choices("PET_PERIODS")) == set(pet.PERIODS)
    assert set(_choices("PET_WEATHERS")) == set(pet.WEATHERS)
    assert set(_choices("PET_MOODS")) == set(pet.MOODS)
    assert set(_choices("PET_BACKGROUNDS")) == set(pet.BACKGROUNDS)
    assert set(_choices("SPOTIFY_SCENES")) == set(spotify.SCENES)
    times = re.search(r"const TIMES = \[([\d, ]+)\]", JS).group(1)
    assert tuple(int(t) for t in times.split(",")) == DISPLAY_TIMES
    assert set(re.findall(r'entry: "(\w+)"', JS)) <= set(LIVE_ENTRIES)
    assert len(re.search(r"const TEXT_MODES = \[(.*?)\]", JS).group(1).split(",")) == modes.TEXT_MODES


def test_the_page_loads_files_that_exist():
    page = (UI / "index.html").read_text(encoding="utf-8")
    for src in re.findall(r'(?:src|href)="([^"]+)"', page):
        assert (UI / src).resolve().is_file(), src


def test_every_adjusted_screen_is_saved_by_a_call_that_exists():
    kept = re.search(r"const KEPT = \{(.*?)\};", JS, re.S).group(1)
    calls = re.findall(r'"(set_\w+)"', kept)
    assert len(calls) == 5
    for name in calls:
        assert callable(getattr(Api, name)) and name not in remote.BLOCKED


def test_the_framing_editor_knows_the_cores_ways_to_fit():
    assert set(_choices("FITS")) == set(convert.FIT_MODES)


def test_trying_options_changes_neither_the_settings_nor_the_display(tmp_path):
    api = Api(Library(tmp_path))
    api._live.sent_key = "up"
    for kind, options in (("pet", {"source": "mood", "mood": "party"}), ("spotify", {"scene": "vinyl"})):
        before = dict(api._library.settings)
        plain = api.live_preview(kind)["frames"]
        assert api.live_preview(kind, options)["frames"] != plain
        assert dict(api._library.settings) == before
    assert api._live.sent_key == "up"
    assert api._live.spotify_options()["scene"] != "vinyl"


def test_turning_the_display_off_stops_the_live_stream_first(tmp_path):
    api = Api(Library(tmp_path))
    seen = []

    async def set_power(on):
        seen.append((on, api._live._stream_halt.is_set(), api._busy.locked()))

    api._device.set_power = set_power
    api._live._stream_halt.clear()
    assert api.set_power(False) is False
    assert seen == [(False, True, True)]  # no frame of the song can light it again
    assert not api._busy.locked()


def test_the_routine_the_page_starts_with_is_the_cores():
    body = re.search(r"const ROUTINE = \[.*?\n(.*?)\];\n  const petOpts", JS, re.S).group(1)
    rules = re.findall(r'days: \[([\d, ]+)\], from: "([\d:]+)", to: "([\d:]+)", mood: "(\w+)"', body)
    assert [{"days": [int(d) for d in days.split(",")], "from": a, "to": b, "mood": mood}
            for days, a, b, mood in rules] == pet.DEFAULT_ROUTINE


def test_every_machine_can_be_picked_on_the_phone_and_on_the_pc():
    phone = re.search(r"const MACHINES = (\[.*?\]);", JS).group(1)
    modes = (Path(__file__).parent.parent / "app" / "ui" / "modes.js").read_text(encoding="utf-8")
    pc = re.search(r"const GAMER_DEVICES = (\[.*?\]);", modes).group(1)
    for listed in (phone, pc):
        assert {v for v, _ in re.findall(r'\["(\w+)", "([^"]+)"\]', listed)} == set(devices.CHOICES)
