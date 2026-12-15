import datetime as dt

from PIL import Image

from app import characters, live, nowplaying, pet, spotify
from tests.test_gamer import game  # noqa: F401 - the fixture

SONG = {"app": "spotify", "title": "DARE (feat. Shaun Ryder & Roses Gabor)", "artist": "Gorillaz",
        "album": "Demon Days", "playing": True, "position": 60.0, "duration": 245.0,
        "cover": Image.new("RGB", (300, 300), (0, 120, 220))}


def test_options_are_cleaned():
    assert spotify.clean(None) == {"scene": "duo", "react": True}
    assert spotify.clean({"scene": "disco", "react": 0}) == {"scene": "duo", "react": False}
    assert spotify.clean({"scene": "vinyl"})["scene"] == "vinyl"


def test_titles_lose_the_guests_and_the_accents():
    assert spotify.short_title("DARE (feat. Shaun Ryder & Roses Gabor)") == "DARE"
    assert spotify.short_title("Song - 2011 Remaster") == "Song"
    assert spotify.plain("Coração  é ✨ mar") == "CORACAO E MAR"


def test_every_scene_draws_playing_paused_and_without_a_cover():
    for scene in spotify.SCENES:
        for song in (SONG, {**SONG, "playing": False}, {**SONG, "cover": None, "duration": 0}):
            frames, durations = spotify.frames(song, {"scene": scene})
            assert frames and len(frames) == len(durations) and frames[0].size == (32, 32)


def test_nothing_playing_shows_the_fox_napping():
    assert spotify.live_frame(None, None, 0.0).size == (32, 32)


def test_the_line_scrolls_by_frame_and_a_short_one_stays_still():
    a = spotify.live_frame(SONG, {"scene": "vinyl"}, 0.0, 0).crop((0, 24, 32, 29))
    b = spotify.live_frame(SONG, {"scene": "vinyl"}, 0.0, 1).crop((0, 24, 32, 29))
    assert a.tobytes() != b.tobytes()
    short = {**SONG, "title": "A", "artist": "", "album": ""}
    a = spotify.live_frame(short, {"scene": "vinyl"}, 0.0, 0).crop((0, 24, 32, 29))
    b = spotify.live_frame(short, {"scene": "vinyl"}, 1.0, 5).crop((0, 24, 32, 29))
    assert a.tobytes() == b.tobytes()


def test_the_key_changes_only_with_the_scene():
    assert spotify.key({"scene": "cover"}) != spotify.key({"scene": "duo"})
    assert spotify.key(None) == spotify.key({"scene": "duo"})


def test_a_gray_cover_falls_back_to_green():
    assert spotify.accent(Image.new("RGB", (40, 40), (128, 128, 128))) == spotify.GREEN
    assert spotify.accent(None) == spotify.GREEN


def test_headphones_go_on_while_a_song_plays():
    plain, music = live._canvas(), live._canvas()
    characters.draw(plain, "fox", 0, 0, 0, {})
    characters.draw(music, "fox", 0, 0, 0, {"music": True})
    assert plain.tobytes() != music.tobytes()
    asleep = live._canvas()
    characters.draw(asleep, "fox", 0, 0, 0, {"music": True, "sleep": True})
    calm = live._canvas()
    characters.draw(calm, "fox", 0, 0, 0, {"sleep": True})
    assert asleep.tobytes() == calm.tobytes()  # asleep, it does not listen

    now = dt.datetime(2026, 12, 14, 15, 30)
    a = live.fox_clock_frames(now)[0][0]
    b = live.fox_clock_frames(now, music=True)[0][0]
    assert a.tobytes() != b.tobytes()

    for look in ("body", "face"):
        options = pet.clean({"look": look, "source": "mood", "mood": "calm", "surprises": False})
        state = pet.resolve(options, now, None, None)
        quiet = pet.frames(options, state)[0][0]
        loud = pet.frames(options, {**state, "music": True})[0][0]
        assert quiet.tobytes() != loud.tobytes()
        assert pet.key(options, state) != pet.key(options, {**state, "music": True})


def test_now_playing_moves_the_position_on():
    reader = nowplaying.NowPlaying(reader=lambda: {**SONG, "position": 10.0})
    assert reader.supported
    reader._info, reader._at = {**SONG, "position": 10.0}, nowplaying.time.time() - 3
    reader._thread = object()  # no thread in the test
    assert 12.5 < reader.snapshot()["position"] < 14
    reader._at -= nowplaying.STALE_SECONDS
    assert reader.snapshot() is None  # no word for too long: nothing plays


def test_spotify_is_a_live_screen_of_the_playlist(game):
    api, clock, state = game
    live_ = api._live
    playing = {"info": dict(SONG)}
    live_.nowplaying.snapshot = lambda: playing["info"]
    live_.nowplaying.playing = lambda: bool(playing["info"] and playing["info"]["playing"])
    live_._start_stream = live_._stream_halt.clear  # what starting it does, without the thread
    assert api.set_spotify({"scene": "cover"})["scene"] == "cover"
    info = api.spotify_info()
    assert info["song"]["artist"] == "Gorillaz" and "cover" not in info["song"] and info["preview"]
    api.set_playlist([{"live": "spotify", "time": 20}])
    assert api._library.playlist[0]["live"] == "spotify"
    api.show_live("spotify")
    assert live_.pinned == "spotify" and live_.sent_key == "spotify-live:cover"
    assert live_._streaming() == "spotify"
    assert live_.music_on() is True
    playing["info"] = {**SONG, "playing": False}
    assert live_.music_on() is False
    playing["info"] = dict(SONG)
    api.set_spotify({"react": False})
    assert live_.music_on() is False


def test_the_playlist_skips_spotify_when_nothing_plays(game):
    api, clock, state = game
    live_ = api._live
    live_.nowplaying.snapshot = lambda: None
    live_._start_stream = lambda: None
    api.set_playlist([{"live": "spotify", "time": 20}, {"live": "clock", "time": 20}])
    live_.resumed()
    live_.tick()
    assert live_.showing != "spotify"


def test_a_single_says_its_name_once():
    single = {**SONG, "title": "HEAT", "artist": "Tove Lo", "album": "HEAT"}
    both = {**SONG, "title": "HEAT", "artist": "Tove Lo", "album": "Dirt Femme"}
    assert len(spotify.columns(single, spotify.GREEN)) < len(spotify.columns(both, spotify.GREEN)) - 20
    assert spotify._same_name("Heat - Single", "HEAT")
    assert not spotify._same_name("Demon Days", "DARE")


def test_a_replaced_stream_stops_sending(game):
    import threading
    import time as _time

    api, clock, state = game
    live_ = api._live
    live_.nowplaying.snapshot = lambda: dict(SONG)
    frames = []

    async def stream_frame(png):
        frames.append(threading.current_thread())

    api._device.stream_frame = stream_frame
    live_.pinned = "spotify"
    live_._stream_halt.clear()
    first = threading.Thread(target=live_._run_stream, daemon=True)
    live_._stream = first
    first.start()
    deadline = _time.time() + 3
    while not frames and _time.time() < deadline:
        _time.sleep(0.05)
    assert frames, "the stream sent nothing"
    live_._stream = threading.Thread(target=lambda: None)  # another stream took over
    first.join(2)
    assert not first.is_alive()  # the old one ended instead of sending beside the new one
