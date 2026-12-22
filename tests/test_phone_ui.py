"""The phone interface (app/ui/m) against the core it talks to."""
import re
from pathlib import Path

from app import live, modes, pet, remote, spotify, weather
from app.api import Api
from app.library import DISPLAY_TIMES, LIVE_ENTRIES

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
