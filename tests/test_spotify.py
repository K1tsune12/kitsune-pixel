import datetime as dt

from PIL import Image

from app import characters, live, nowplaying, pet, scheduler, spotify
from tests.test_gamer import game  # noqa: F401 - the fixture

SONG = {"app": "spotify", "title": "DARE (feat. Shaun Ryder & Roses Gabor)", "artist": "Gorillaz",
        "album": "Demon Days", "playing": True, "position": 60.0, "duration": 245.0,
        "cover": Image.new("RGB", (300, 300), (0, 120, 220))}


def test_options_are_cleaned():
    assert spotify.clean(None) == {"scene": "duo", "react": True, "skip": False}
    assert spotify.clean({"scene": "disco", "react": 0}) == {"scene": "duo", "react": False, "skip": False}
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


def test_nothing_playing_shows_the_sign_and_open_spotify_in_every_scene():
    for scene in spotify.SCENES:
        img = spotify.live_frame(None, {"scene": scene}, 0.0)
        assert img.size == (32, 32)
        raw = img.tobytes()
        greens = sum(1 for i in range(0, len(raw), 3) if raw[i + 1] > 150 and raw[i] < 80)
        assert greens > 20  # the sign
        assert all(img.getpixel((x, 31 if scene == "cover" else 30)) == spotify.EMPTY_TRACK for x in range(32))
    a = spotify.live_frame(None, {"scene": "duo"}, 0.0, 0).crop((0, 24, 32, 29))
    b = spotify.live_frame(None, {"scene": "duo"}, 0.0, 1).crop((0, 24, 32, 29))
    assert a.tobytes() != b.tobytes()  # ABRA O SPOTIFY scrolls
    widths = {lang: len(spotify._empty_columns(lang)) for lang in ("pt-BR", "en", "es")}
    assert widths["pt-BR"] > widths["en"]  # ABRA O is longer than OPEN: the app's language picks the words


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


def test_the_playlist_shows_spotify_also_when_nothing_plays(game):
    api, clock, state = game
    live_ = api._live
    live_.nowplaying.snapshot = lambda: None
    live_._start_stream = lambda: None
    api.set_playlist([{"live": "spotify", "time": 20}, {"live": "clock", "time": 20}])
    live_.resumed()
    live_.tick()
    assert live_.showing == "spotify"  # the empty screen: Spotify's sign and OPEN SPOTIFY


def test_stream_frames_have_no_paeth_rows():
    import io
    import struct
    import zlib

    from app import live

    frame = spotify.live_frame(dict(SONG), {"scene": "cover"}, 1.0)
    png = live.stream_png(frame)
    assert Image.open(io.BytesIO(png)).convert("RGB").tobytes() == frame.convert("RGB").tobytes()
    i, idat = 8, b""
    while i < len(png):
        n, tag = struct.unpack(">I4s", png[i:i + 8])
        if tag == b"IDAT":
            idat += png[i + 8:i + 8 + n]
        i += 12 + n
    raw = zlib.decompress(idat)
    assert {raw[r * 97] for r in range(32)} == {0}  # the panel garbles filtered rows


def test_a_single_says_its_name_once():
    single = {**SONG, "title": "HEAT", "artist": "Tove Lo", "album": "HEAT"}
    both = {**SONG, "title": "HEAT", "artist": "Tove Lo", "album": "Dirt Femme"}
    assert len(spotify.columns(single, spotify.GREEN)) < len(spotify.columns(both, spotify.GREEN)) - 20
    assert spotify._same_name("Heat - Single", "HEAT")
    assert not spotify._same_name("Demon Days", "DARE")


def test_a_song_late_at_night_wakes_the_foxes():
    from app import live

    awake = live.fox_clock_frames(dt.datetime(2026, 12, 14, 23, 30), music=True)
    asleep = live.fox_clock_frames(dt.datetime(2026, 12, 14, 23, 30), music=False)
    assert awake[0][0].tobytes() != asleep[0][0].tobytes()


def test_a_picture_the_bluetooth_held_up_is_not_followed_at_once():
    period = 1 / scheduler.SPOTIFY_FPS
    assert abs(scheduler.stream_wait(period, 0.12) + 0.12 - period) < 1e-9  # the usual pace stays
    assert scheduler.stream_wait(period, 0.44) == scheduler.STREAM_REST
    assert scheduler.stream_wait(period, 0.9) == period


def test_a_song_change_is_not_a_pause():
    """Between two songs Spotify can say it is paused, or nothing at all. Taken at its word, the screen went to the
    sign and back, and the clock and the pet were sent again to take the headphones off and put them back on."""
    reader = nowplaying.NowPlaying(reader=lambda: None)

    def look(info, now):
        reader._info, reader._at = reader._steady(info, now), now
        return reader._info

    second = {**SONG, "title": "Feel Good Inc."}
    assert look(dict(SONG), 100)["playing"]
    assert look(None, 102)["title"] == SONG["title"] and reader._info["position"] == 62
    assert look({**second, "playing": False}, 104)["playing"]
    assert look(second, 106)["title"] == "Feel Good Inc."
    assert not look({**second, "playing": False}, 120)["playing"]  # a pause of the user's
    assert look(second, 122)["playing"]
    assert look(None, 124) and look(None, 130) is None  # closed


def test_the_cover_is_read_again_after_a_song_change(monkeypatch):
    old, new = SONG["cover"], Image.new("RGB", (300, 300), (200, 40, 60))
    covers = [old, new, None]

    async def cover(props):
        return covers.pop(0)

    monkeypatch.setattr(nowplaying, "_cover_windows", cover)
    reader = nowplaying.NowPlaying(reader=lambda: None)
    got = [nowplaying.asyncio.run(reader._cover_for(SONG, None)) for _ in range(4)]
    assert got == [old, new, new, new]  # a look that fails keeps the cover, and after three it is not read anymore
