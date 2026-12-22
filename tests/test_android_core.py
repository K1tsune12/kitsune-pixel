"""When the phone may sleep, and what its notification says."""
import datetime as dt
import threading
from types import SimpleNamespace as NS

import pytest

from app.android_core import RECONNECT_AWAKE_SECONDS, mood, needs_awake


@pytest.fixture
def api():
    live = NS(pinned=None, showing=None, paused=False, _party_until=0.0, _live_steps=lambda: [],
              birthday_options=lambda: {"date": "", "name": "", "party": True}, _today=lambda: dt.datetime(2026, 5, 4),
              nowplaying=NS(playing=lambda: True))
    return NS(_device=NS(state="connected", info={"screenOn": True}), _live=live, _busy=threading.Lock())


def test_a_display_that_plays_by_itself_lets_the_phone_sleep(api):
    assert not needs_awake(api, 0, None)


def test_a_live_screen_keeps_it_awake_unless_the_display_is_off(api):
    api._live.pinned = "foxclock"
    assert needs_awake(api, 0, None)
    api._device.info["screenOn"] = False
    assert not needs_awake(api, 0, None)


def test_live_screens_in_the_playlist_count_only_while_it_plays(api):
    api._live._live_steps = lambda: [0]
    assert needs_awake(api, 0, None)
    api._live.paused = True
    assert not needs_awake(api, 0, None)


def test_a_send_is_never_cut_by_sleep(api):
    with api._busy:
        assert needs_awake(api, 0, None)


def test_a_lost_display_is_looked_for_only_so_long(api):
    api._device.state = "reconnecting"
    assert needs_awake(api, 100, 90)
    assert not needs_awake(api, 100 + RECONNECT_AWAKE_SECONDS, 90)
    api._device.state = "disconnected"
    assert not needs_awake(api, 100, None)


def test_the_notification_follows_the_screen(api):
    api._live.pinned = "spotify"
    playing = mood(api)
    api._live.nowplaying.playing = lambda: False
    assert mood(api) != playing
    api._device.state = "reconnecting"
    assert "Farejando" in mood(api)
