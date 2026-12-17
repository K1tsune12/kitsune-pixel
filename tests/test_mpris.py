import asyncio
import io
import sys
import threading
import types

import pytest
from PIL import Image

from app import mpris, nowplaying

try:
    import dbus_fast
except ImportError:  # Windows: the same few names, enough for a bus that is made up anyway
    dbus_fast = types.SimpleNamespace(
        Message=lambda **kw: types.SimpleNamespace(**kw),
        MessageType=types.SimpleNamespace(METHOD_RETURN=2, ERROR=3),
        Variant=lambda signature, value: types.SimpleNamespace(signature=signature, value=value))

V = dbus_fast.Variant
ART = "https://i.scdn.co/image/ab67616d0000b273"
NAME = "org.mpris.MediaPlayer2.spotify"


@pytest.fixture(autouse=True)
def names(monkeypatch):
    monkeypatch.setitem(sys.modules, "dbus_fast", dbus_fast)


def props(title="DARE", status="Playing", **more):
    meta = {"xesam:title": V("s", title), "xesam:artist": V("as", ["Gorillaz", "Roses Gabor"]),
            "xesam:album": V("s", "Demon Days"), "mpris:length": V("t", 245_000_000), "mpris:artUrl": V("s", ART)}
    meta.update(more)
    return {"Metadata": V("a{sv}", meta), "PlaybackStatus": V("s", status), "Position": V("x", 61_500_000)}


class Bus:
    def __init__(self, players):
        self.players, self.connected, self.calls = players, True, 0

    async def call(self, message):
        self.calls += 1
        if not self.connected:
            raise EOFError("the bus went away")
        if message.member == "ListNames":
            return types.SimpleNamespace(message_type=dbus_fast.MessageType.METHOD_RETURN,
                                         body=[["org.freedesktop.DBus", ":1.7", *self.players]])
        assert message.member == "GetAll" and message.body == [mpris.PLAYER]
        answer = self.players.get(message.destination)
        if answer is None:
            return types.SimpleNamespace(message_type=dbus_fast.MessageType.ERROR, body=["gone"])
        return types.SimpleNamespace(message_type=dbus_fast.MessageType.METHOD_RETURN, body=[answer])

    def disconnect(self):
        self.connected = False


def reader_of(*buses):
    buses = list(buses)

    async def connect():
        bus = buses.pop(0)
        if isinstance(bus, Exception):
            raise bus
        return bus
    return mpris.Reader(connect, other=lambda: None)


async def no_cover(info, art):
    return art  # what the real one would look up


def look(reader):
    return asyncio.run(reader.read(no_cover))


def test_a_song_playing_and_paused():
    bus = Bus({NAME: props()})
    reader = reader_of(bus)
    assert look(reader) == {"app": "spotify", "title": "DARE", "artist": "Gorillaz, Roses Gabor", "album": "Demon Days",
                            "playing": True, "position": 61.5, "duration": 245.0, "cover": ART}
    bus.players[NAME] = props(status="Paused")
    assert look(reader)["playing"] is False


def test_only_spotify_counts_and_the_one_with_a_song():
    bus = Bus({"org.mpris.MediaPlayer2.firefox": props("A video"), NAME: props(title=""),
               NAME + ".instance7": props("Real")})
    assert look(reader_of(bus))["title"] == "Real"
    assert look(reader_of(Bus({"org.mpris.MediaPlayer2.vlc": props()}))) is None
    assert look(reader_of(Bus({}))) is None
    assert look(reader_of(Bus({NAME: None}))) is None  # it closed between the two questions


def test_no_bus_is_nothing_playing(monkeypatch):
    assert look(reader_of(None)) is None
    assert look(reader_of(OSError("refused"))) is None
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/nowhere")
    assert mpris.session_bus() is None
    assert look(mpris.Reader(other=lambda: None)) is None


def test_the_bus_is_found_without_its_variable(monkeypatch, tmp_path):
    (tmp_path / "bus").touch()
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert mpris.session_bus() == f"unix:path={tmp_path}/bus"
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/elsewhere")
    assert mpris.session_bus() == "unix:path=/elsewhere"


def test_a_dropped_bus_is_connected_again():
    first, second = Bus({NAME: props()}), Bus({NAME: props("Next")})
    reader = reader_of(first, second)
    assert look(reader)["title"] == "DARE" and look(reader)["title"] == "DARE"
    first.connected = False
    assert look(reader)["title"] == "Next"


def test_a_player_that_hangs_does_not_hold_the_looks(monkeypatch):
    monkeypatch.setattr(mpris, "CALL_TIMEOUT", 0.05)

    class Stuck(Bus):
        async def call(self, message):
            await asyncio.sleep(5)

    reader = reader_of(Stuck({}), Bus({NAME: props()}))
    assert look(reader) is None
    assert look(reader)["title"] == "DARE"


def test_odd_metadata():
    odd = {"Metadata": V("a{sv}", {"xesam:title": V("s", " Solo "), "xesam:artist": V("s", "One"),
                                   "mpris:length": V("s", "long")})}
    assert mpris.parse(odd) == ({"app": "spotify", "title": "Solo", "artist": "One", "album": "", "playing": False,
                                 "position": 0.0, "duration": 0.0}, "")
    past_the_end = props(**{"mpris:length": V("x", 30_000_000)})
    assert mpris.parse(past_the_end)[0]["position"] == 30.0
    for nothing in (None, [], {}, {"Metadata": V("s", "?")}, {"Metadata": V("a{sv}", {})},
                    props(**{"xesam:title": V("i", 3)})):
        assert mpris.parse(nothing) is None


def test_covers_come_only_from_spotify_or_this_machine():
    good = "https://i.scdn.co/image/ab"
    assert mpris.cover_source(good) == good
    assert mpris.cover_source("https://open.spotify.com/image/ab") == good
    assert mpris.cover_source("https://image-cdn-ak.spotifycdn.com/image/ab")
    assert mpris.cover_source("file:///tmp/cover.png")
    for bad in ("http://i.scdn.co/image/ab", "https://example.com/a.png", "https://i.scdn.co.example.com/a",
                "https://notscdn.co/a", "https://i.scdn.co:8080/a", "https://me@i.scdn.co/a", "https://[bad/a",
                "https://open.spotify.com/track/ab", "file://server/share/a.png", "data:image/png;base64,AA", "", "x"):
        assert mpris.cover_source(bad) is None, bad


def test_a_cover_file_is_read_and_the_big_and_the_broken_are_not(tmp_path, monkeypatch):
    path = tmp_path / "a cover.png"
    Image.new("RGB", (64, 64), (200, 40, 60)).save(path)
    assert mpris.read_cover(path.as_uri()).getpixel((3, 3)) == (200, 40, 60)
    assert mpris.read_cover("https://example.com/a.png") is None
    monkeypatch.setattr(mpris, "COVER_BYTES", 20)
    assert mpris.read_cover(path.as_uri()) is None
    path.write_bytes(b"nope")
    covers = mpris.Covers()
    assert asyncio.run(covers.get(path.as_uri())) is None
    assert asyncio.run(covers.get((tmp_path / "gone.png").as_uri())) is None
    assert asyncio.run(covers.get("")) is None


def test_the_download_is_small_and_does_not_follow_redirects(monkeypatch):
    png = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(png, "PNG")
    seen = {}

    class Opener:
        def open(self, request, timeout):
            seen.update(url=request.full_url, headers=dict(request.header_items()), timeout=timeout)
            return io.BytesIO(png.getvalue())

    def build(*handlers):
        assert mpris._NoRedirect in handlers
        return Opener()

    monkeypatch.setattr(mpris.urllib.request, "build_opener", build)
    assert mpris.read_cover(ART).size == (8, 8)
    assert seen["url"] == ART and seen["timeout"] == mpris.COVER_TIMEOUT
    assert seen["headers"] == {"User-agent": "KitsunePixel/1.0", "Accept": "image/*"}
    assert mpris._NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com") is None


def test_a_cover_is_read_once_a_song_and_a_slow_one_comes_later(monkeypatch):
    monkeypatch.setattr(mpris, "COVER_WAIT", 0.1)
    picture, gate, reads = Image.new("RGB", (8, 8), (9, 9, 9)), threading.Event(), []

    def read(address):
        reads.append(address)
        if address == "slow":
            gate.wait(5)
        if address == "broken" and reads.count("broken") == 1:
            raise OSError("offline")
        return picture

    monkeypatch.setattr(mpris, "read_cover", read)
    covers = mpris.Covers()
    assert asyncio.run(covers.get("slow")) is None  # still on its way
    gate.set()
    covers._job.done.wait(5)
    assert asyncio.run(covers.get("slow")) is picture and asyncio.run(covers.get("slow")) is picture
    assert asyncio.run(covers.get("broken")) is None and asyncio.run(covers.get("broken")) is picture
    assert reads == ["slow", "broken", "broken"]


def test_a_song_change_on_linux_goes_through_the_same_reader(monkeypatch):
    covers = {ART: Image.new("RGB", (8, 8), (1, 1, 1)), ART + "2": Image.new("RGB", (8, 8), (2, 2, 2))}
    monkeypatch.setattr(mpris, "read_cover", covers.get)
    playing = nowplaying.NowPlaying()
    bus = Bus({NAME: props()})
    playing._mpris = reader_of(bus)

    def look():
        return asyncio.run(playing._mpris.read(playing._cover_for))

    playing._mpris.covers = mpris.Covers()
    assert look()["cover"] is covers[ART]
    bus.players[NAME] = props("Next")  # the new name comes before the new cover
    assert look()["cover"] is covers[ART]
    bus.players[NAME] = props("Next", **{"mpris:artUrl": V("s", ART + "2")})
    assert look()["cover"] is covers[ART + "2"]
    bus.players[NAME] = props("Third", **{"mpris:artUrl": V("s", "")})
    assert look()["cover"] is None
