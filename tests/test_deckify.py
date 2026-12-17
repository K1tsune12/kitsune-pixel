import asyncio
import io
import json

from app import deckify, mpris
from tests.test_mpris import NAME, Bus, names, no_cover, props  # noqa: F401 - names is a fixture

ART = "https://i.scdn.co/image/ab67"


def answer(state="playing", position=30_000, **track):
    return {"authenticated": True, "librespot_running": True, "play_state": state, "position_ms": position,
            "is_playing": state == "playing", "volume": 100,
            "track": {"track_id": "x", "name": "Song", "artist": "One, Two", "album": "Album", "duration_ms": 164_500,
                      "artwork_url": "http://127.0.0.1:39282/api/image?url=https%3A%2F%2Fi.scdn.co%2Fimage%2Fab67",
                      **track}}


class Says:
    def __init__(self, data):
        self.data, self.now = data, 100.0
        self.look = deckify.Deckify(lambda: self.data, lambda: self.now).look


def test_a_song_of_deckify():
    says = Says(answer())
    assert says.look() == ({"app": "spotify", "title": "Song", "artist": "One, Two", "album": "Album", "playing": True,
                            "position": 30.0, "duration": 164.5}, ART)
    says.data = answer("paused", 31_000)
    assert says.look()[0]["playing"] is False


def test_the_position_moves_between_its_answers():
    says = Says(answer())
    says.look()
    says.now += 2
    assert says.look()[0]["position"] == 32.0  # the same word again: two seconds went by
    says.now += 2
    says.data = answer(position=33_500)
    assert says.look()[0]["position"] == 33.5  # a new one counts
    says.now += 2
    says.data = answer(position=0)  # the volume changed: it says 0 for a moment
    assert says.look()[0]["position"] == 35.5
    says.data = answer("paused", 0)
    says.look()
    says.now += 60
    assert says.look()[0]["position"] == 35.5  # paused, it stays
    says.data = answer(position=0, name="Next")
    assert says.look()[0]["position"] == 0.0
    says.now += 999
    assert says.look()[0]["position"] == 164.5  # never past the end


def test_nothing_playing_and_odd_answers():
    for data in (None, {}, {"librespot_running": True}, answer(None), answer(name=""), answer(name=3),
                 {**answer(), "track": None}, {**answer(), "track": "x"}):
        assert Says(data).look() is None
    odd = Says({**answer(artist=None, artwork_url=None, duration_ms="long"), "position_ms": None}).look()
    assert odd[0]["artist"] == "" and odd[0]["duration"] == 0.0 and odd[1] == ""
    assert deckify.cover_address(ART) == ART and deckify.cover_address("http://[bad") == ""


def test_only_deckify_counts_on_its_port(monkeypatch):
    body = {}

    class Opener:
        def open(self, address, timeout):
            assert address.startswith("http://127.0.0.1:")
            if body["raw"] is None:
                raise ConnectionRefusedError
            return io.BytesIO(body["raw"])

    monkeypatch.setattr(deckify.urllib.request, "build_opener", lambda *handlers: Opener())
    for raw, good in ((None, False), (b"<html>", False), (b"[]", False), (b'{"a": 1}', False),
                      (json.dumps(answer()).encode(), True)):
        body["raw"] = raw
        assert bool(deckify.fetch()) is good


def test_spotify_itself_comes_before_deckify():
    bus, says = Bus({NAME: props("From the app")}), Says(answer())

    async def connect():
        return bus

    reader = mpris.Reader(connect, other=says.look)

    def title():
        return asyncio.run(reader.read(no_cover))["title"]

    assert title() == "From the app"
    bus.players[NAME] = props("From the app", "Paused")
    assert title() == "From the app"  # just paused: Deckify still says it plays
    reader._app_played_at -= mpris.APP_FIRST + 1
    assert title() == "Song"
    says.data = answer("paused")
    assert title() == "From the app"
    bus.players.clear()
    assert title() == "Song"
    says.data = None
    assert asyncio.run(reader.read(no_cover)) is None


def test_deckify_is_heard_without_a_session_bus():
    async def connect():
        return None

    got = asyncio.run(mpris.Reader(connect, other=Says(answer()).look).read(no_cover))
    assert got["title"] == "Song" and got["cover"] == ART
