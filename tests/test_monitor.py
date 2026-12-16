from app import monitor, telemetry
from tests.test_gamer import game  # noqa: F401 - the fixture


def test_options_are_cleaned():
    assert monitor.clean(None) == {"theme": "arcade", "rows": ["cpu", "cputemp", "gputemp"], "every": 3}
    clean = monitor.clean({"theme": "ghost", "rows": ["ram", "ram", "x"], "every": 7})
    assert clean == {"theme": "arcade", "rows": ["ram"], "every": 3}


def test_the_fox_sweats_when_the_cpu_is_flat_out_and_burns_when_hot():
    assert monitor.mood({"cpu": 20, "cpuTemp": 50}) == "calm"
    assert monitor.mood({"cpu": 95, "cpuTemp": 50}) == "sweat"
    assert monitor.mood({"cpu": 95, "cpuTemp": 85}) == "fire"


def test_frames_draw_with_and_without_readings():
    history = [{"cpu": 10 + i * 5, "cpuTemp": 50, "gpuTemp": None} for i in range(20)]
    for theme in monitor.THEMES:
        frames, durations = monitor.frames(history[-1], history, {"theme": theme})
        assert len(frames) == len(durations) == 4 and frames[0].size == (32, 32)
    frames, _ = monitor.frames({}, [], None)  # nothing read yet: "--" everywhere, no crash
    assert frames[0].size == (32, 32)


def test_the_graph_changes_the_key():
    snap = {"cpu": 30, "cpuTemp": 50, "gpuTemp": 40}
    assert monitor.key(snap, [snap], None) != monitor.key(snap, [{**snap, "cpu": 90}, snap], None)


def test_zone_celsius():
    assert telemetry.zone_celsius(3302) == 57.1
    assert telemetry.zone_celsius(0) is None


def test_the_monitor_is_a_live_screen_of_the_playlist(game):
    api, clock, state = game
    live = api._live
    assert api.set_monitor({"rows": ["cpu", "ram"], "theme": "cyber"})["rows"] == ["cpu", "ram"]
    info = api.monitor_info()
    assert info["options"]["theme"] == "cyber" and info["preview"]
    api.set_playlist([{"live": "monitor", "time": 20}])
    assert api._library.playlist[0]["live"] == "monitor"
    api.show_live("monitor")
    assert live.pinned == "monitor" and live.sent_key.startswith("monitor:")
    sent = len(api._device.uploads)
    clock.advance(1)
    live.tick()  # too soon for another send
    assert len(api._device.uploads) == sent


def test_the_fire_follows_the_gamer_limit():
    hot = {"cpu": 20, "cpuTemp": 85}
    assert monitor.mood(hot) == "fire" and monitor.mood(hot, 90) == monitor.mood(hot, 0) == "calm"
    assert monitor.key(hot, [hot]) != monitor.key(hot, [hot], None, 90)
    monitor.frames(hot, [hot], {"rows": ["cputemp"]}, 0)
