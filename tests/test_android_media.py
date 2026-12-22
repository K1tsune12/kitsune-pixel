import io
import json

from PIL import Image

from app.android_media import Reader


def png(color):
    out = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(out, "PNG")
    return out.getvalue()


class Bridge:
    song = None
    art = None

    def nowPlaying(self):
        return self.song and json.dumps(self.song)

    def cover(self):
        return self.art


def song(title):
    return {"title": title, "artist": "Kitsune", "album": "Pixels", "playing": True, "position": 61500,
            "duration": 180000}


def test_nothing_plays():
    assert Reader(Bridge())() is None


def test_a_song_in_seconds_with_its_cover():
    bridge = Bridge()
    bridge.song, bridge.art = song("One"), png((255, 0, 0))
    read = Reader(bridge)
    info = read()
    assert (info["title"], info["playing"], info["position"], info["duration"]) == ("One", True, 61.5, 180)
    assert info["cover"].getpixel((0, 0)) == (255, 0, 0)
    assert read()["cover"] is info["cover"]


def test_the_late_cover_of_the_next_song_is_taken():
    bridge = Bridge()
    bridge.song, bridge.art = song("One"), png((255, 0, 0))
    read = Reader(bridge)
    read()
    bridge.song = song("Two")
    read()
    bridge.art = png((0, 0, 255))
    assert read()["cover"].getpixel((0, 0)) == (0, 0, 255)


def test_a_song_without_cover_drops_the_old_one():
    bridge = Bridge()
    bridge.song, bridge.art = song("One"), png((255, 0, 0))
    read = Reader(bridge)
    read()
    bridge.song, bridge.art = song("Two"), None
    assert read()["cover"] is None
