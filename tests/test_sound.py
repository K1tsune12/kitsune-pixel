import array
import math
import random

import pytest

from app import audio, dance, samples, scheduler
from app.api import Api
from app.library import Library
from tests.test_live import Clock
from tests.test_modes import ModeDevice


def beats(bpm, seconds, rate=audio.RATE, seed=1):
    rnd = random.Random(seed)
    out = array.array("h")
    beat = 60 / bpm
    for i in range(int(seconds * rate)):
        t = i / rate
        kick = math.sin(2 * math.pi * 60 * t) * math.exp(-(t % beat) * 25) * 14000
        hat = (rnd.random() - .5) * 3000 * math.exp(-((t + beat / 2) % beat) * 60)
        out.append(int(max(-32767, min(32767, kick + hat + math.sin(2 * math.pi * 440 * t) * 1500))))
    return out


@pytest.mark.parametrize("bpm", [96, 120, 140])
def test_the_tempo_of_a_beat(bpm):
    a = audio.Analyzer()
    a.feed(beats(bpm, 9))
    assert abs(a.bpm - bpm) < bpm * 0.04
    assert not a.quiet() and a.beats > 9


def test_silence_is_quiet():
    a = audio.Analyzer()
    a.feed(array.array("h", [3] * audio.RATE * 4))
    snap = a.snapshot()
    assert snap["quiet"] and snap["level"] == 0 and snap["bpm"] == 0


def test_options_are_cleaned():
    o = dance.clean({"source": "radio", "mode": "live", "scene": "dj", "theme": "x", "sensitivity": 400,
                     "character": "nope"})
    assert o["source"] == "system" and o["mode"] == "rhythm" and o["scene"] == "dj" and o["theme"] == "rgb"  # live is gone
    assert o["sensitivity"] == 100 and o["character"] == "fox"


@pytest.mark.parametrize("scene", dance.SCENES)
@pytest.mark.parametrize("level", [0, 1, 3])
def test_every_scene_draws(scene, level):
    frames, durations = dance.rhythm_frames({"scene": scene, "theme": "neon"}, 128, level)
    assert len(frames) == dance.FRAMES and frames[0].size == (32, 32) and frames[0].getbbox()
    if level:
        assert durations == [120] * dance.FRAMES  # 128 BPM: four frames a beat, 10 ms steps
    live_frame = dance.live_frame({"scene": scene}, {"level": 0.6, "quiet": False, "bands": [0.5] * 8,
                                                     "bpm": 128, "beatAge": 0.01}, 3.0)
    assert live_frame.size == (32, 32)


def test_the_loop_dances_to_the_beat():
    frames, _ = dance.rhythm_frames({"scene": "band"}, 120, 3)
    assert frames[0].tobytes() != frames[2].tobytes()  # down on the beat, up between


class FakeListener:
    def __init__(self):
        self.snap = {"level": 0.0, "bands": [0.0] * 8, "bpm": 0.0, "beatAge": 9.0, "beats": 0, "quiet": True,
                     "source": "system", "running": True, "error": None}
        self.started = []

    def start(self, source, sensitivity=60):
        self.started.append(source)

    def snapshot(self):
        return dict(self.snap)

    def idle_check(self):
        pass

    def stop(self):
        pass


@pytest.fixture
def sound(tmp_path):
    library = Library(tmp_path)
    api = Api(library, device_factory=ModeDevice)
    clock = Clock()
    clock.now = 1_000_000.0
    live = api._live = scheduler.LiveScheduler(api, clock=clock, today=lambda: clock.today)
    live.listener = FakeListener()
    live._watch_game = lambda now: None  # a game open on this machine must not take the display
    item = library.import_bytes("fox.gif", samples.fox_gif())
    api.set_playlist([{"item": item["id"], "time": 10}])
    api.sync_playlist()
    return api, clock, live


def test_set_sound_merges_and_the_playlist_takes_it(sound):
    api, clock, live = sound
    api.set_sound({"scene": "dj"})
    assert api.set_sound({"source": "mic"})["scene"] == "dj"
    api.set_playlist([{"live": "sound", "time": 30}])
    assert api._library.playlist[0] == {"live": "sound", "time": 30}


def test_showing_sound_listens_to_the_chosen_source(sound):
    api, clock, live = sound
    api.set_sound({"source": "mic", "mode": "rhythm"})
    api.show_live("sound")
    assert live.pinned == "sound" and live.listener.started[-1] == "mic"
    sent = len(api._device.uploads)
    live.listener.snap.update(level=0.8, quiet=False, bpm=128.0)
    clock.advance(2)
    live.tick()
    assert len(api._device.uploads) == sent + 1  # the music started: a loop at its tempo at once
    live.listener.snap.update(bpm=100.0)
    clock.advance(2)
    live.tick()
    assert len(api._device.uploads) == sent + 1  # a new tempo waits a little after the last loop
    live.listener.snap.update(level=0.0, quiet=True)
    clock.advance(2)
    live.tick()
    assert len(api._device.uploads) == sent + 2  # the music stopped: the nap goes up at once
    clock.advance(scheduler.SOUND_RESEND_SECONDS)
    live.tick()
    assert len(api._device.uploads) == sent + 2  # still quiet: nothing new


def test_sound_info_reports_what_it_hears(sound):
    api, clock, live = sound
    live.listener.snap.update(level=0.5, quiet=False, bpm=100.0)
    info = api.sound_info(True)
    assert info["snap"]["bpm"] == 100.0 and info["preview"]["width"] == 32 and not info["showing"]


def test_the_wolf_stands_with_the_foxs_head_box():
    from PIL import Image
    from app import bigpet, characters, pet
    assert bigpet.standing("wolf", "body") and not bigpet.standing("wolf", "face")
    img = Image.new("RGB", (32, 32))
    assert bigpet.draw(img, "wolf", "body", "open", 0, 0) == (0, 0) and img.getbbox()
    frames, _ = pet.frames({"character": "wolf", "look": "body", "source": "mood", "mood": "gaming"},
                           {"mood": "gaming", "period": "night", "weather": None, "game": "fire"})
    assert frames[0].size == (32, 32)
    assert "wolf" in characters.ORDER and characters.sprite("wolf").getbbox()


def test_a_failed_capture_waits_before_trying_again_and_keeps_its_error():
    now = [100.0]
    tries = []

    class Failing(audio.Listener):
        def _run_windows(self, source, stop):
            tries.append(source)
            raise RuntimeError("no microphone")

        _run_linux = _run_windows

    listener = Failing(clock=lambda: now[0])
    listener.start("mic")
    listener._thread.join(2)
    for _ in range(20):
        listener.start("mic")
    assert tries == ["mic"] and listener.snapshot()["error"] == "no microphone"
    now[0] += audio.RETRY_SECONDS + 1
    listener.start("mic")
    listener._thread.join(2)
    assert tries == ["mic", "mic"]


def test_a_send_of_the_users_stops_the_live_stream_first(sound):
    api, clock, live = sound
    live.pinned = "spotify"
    live._stream_halt.clear()  # as when the Spotify screen was just sent (the fixture's playlist sync halted it)
    assert live._streaming() == "spotify"
    api._take_busy()
    try:
        assert live._streaming() is None  # halted: no Spotify frame goes over what the user sends
    finally:
        api._busy.release()


def test_the_sound_screen_never_streams(sound):
    api, clock, live = sound
    api.set_sound({"mode": "live"})  # an old setting
    live.pinned = "sound"
    live._stream_halt.clear()
    assert api.sound_options()["mode"] == "rhythm" and live._streaming() is None


def test_quick_state_counts_only_the_gifs_of_the_playlist(sound):
    api, clock, live = sound
    api.set_playlist([{"live": "sound", "time": 30}])
    state = api.quick_state()
    assert state["playlist"] == 0 and state["playlistLive"] == 1  # the Decky panel offers to play it again
