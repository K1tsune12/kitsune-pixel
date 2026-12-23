import base64
import datetime as dt
import io
import time

import pytest
from PIL import Image

from app import live, night, samples, scheduler, weather
from app.api import Api
from app.library import Library
from tests.test_modes import ModeDevice


# ---------- weather ----------

GEO = {"results": [
    {"name": "Curitiba", "latitude": -25.43, "longitude": -49.27, "country_code": "BR", "admin1": "Paraná"},
]}
GEO_TWO = {"results": [
    {"name": "Bom Jesus", "latitude": -9.07, "longitude": -44.36, "country_code": "BR", "admin1": "Piauí"},
    {"name": "Bom Jesus", "latitude": -28.67, "longitude": -50.43, "country_code": "BR", "admin1": "Rio Grande do Sul"},
]}
CURRENT = {"current": {"temperature_2m": 21.6, "weather_code": 61, "is_day": 1}}


def fake_fetch(routes):
    calls = []

    def fetch(url):
        calls.append(url)
        for prefix, data in routes.items():
            if url.startswith(prefix):
                if isinstance(data, Exception):
                    raise data
                return data
        raise AssertionError(url)

    fetch.calls = calls
    return fetch


def test_resolve_cep_picks_the_right_state():
    fetch = fake_fetch({"https://viacep.com.br/ws/95180000/": {"localidade": "Bom Jesus", "uf": "RS"},
                        "https://geocoding-api": GEO_TWO})
    place = weather.resolve("95180-000", fetch)
    assert place == {"name": "Bom Jesus, RS", "lat": -28.67, "lon": -50.43}


def test_resolve_city_and_errors():
    fetch = fake_fetch({"https://geocoding-api": GEO})
    assert weather.resolve("  curitiba ", fetch)["name"] == "Curitiba, Paraná"
    with pytest.raises(ValueError, match="CEP não encontrado"):
        weather.resolve("00000-000", fake_fetch({"https://viacep": {"erro": True}}))
    with pytest.raises(ValueError, match="Não achei"):
        weather.resolve("Xyzzy", fake_fetch({"https://geocoding-api": {}}))
    with pytest.raises(ValueError, match="Digite"):
        weather.resolve("  ", fetch)


def test_current_weather_maps_codes():
    data = weather.current(-25.4, -49.3, fake_fetch({"https://api.open-meteo.com": CURRENT}))
    assert data["temp"] == 22 and data["kind"] == "rain" and data["isDay"] is True
    assert [weather.kind_of(c) for c in (0, 2, 3, 45, 73, 81, 95)] == \
        ["clear", "partly", "cloudy", "fog", "snow", "rain", "storm"]
    with pytest.raises(ValueError, match="clima"):
        weather.current(0, 0, fake_fetch({"https://api.open-meteo.com": OSError("offline")}))


def metar(icao, lat, lon, age=600, wx=None, clouds=(("FEW", 3000),), temp=27, now=1_000_000):
    report = {"icaoId": icao, "lat": lat, "lon": lon, "obsTime": now - age, "temp": temp,
              "clouds": [{"cover": c, "base": b} for c, b in clouds]}
    if wx:
        report["wxString"] = wx
    return report


def test_the_nearest_airport_says_what_the_sky_is_now():
    # the forecast model says rain for this hour, the airport 3 km away sees a few clouds and 27 degrees
    now = time.time()
    near = metar("SBBI", -25.40, -49.23, now=now)
    far = metar("SBCT", -25.53, -49.18, wx="RA", clouds=(("OVC", 800),), now=now)
    fetch = fake_fetch({"https://api.open-meteo.com": CURRENT, "https://aviationweather.gov": [far, near]})
    data = weather.current(-25.4278, -49.2731, fetch)
    assert data["kind"] == "partly" and data["label"] == "Poucas nuvens" and data["temp"] == 27
    assert data["observed"] == "SBBI" and data["code"] == CURRENT["current"]["weather_code"]
    assert any(url.startswith("https://aviationweather.gov/api/data/metar?bbox=-25.778,-49.623,") for url in fetch.calls)


def test_airport_reports_that_are_old_far_or_silent_leave_the_forecast_alone():
    now = 1_000_000
    for report in (metar("OLD", -25.43, -49.27, age=3 * 3600), metar("FAR", -26.0, -49.27),
                   metar("MUTE", -25.43, -49.27, clouds=())):
        assert weather.observed(-25.4278, -49.2731, lambda url: [report], now=now) is None
    assert weather.observed(0, 0, lambda url: {"not": "a list"}) is None
    data = weather.current(-25.4, -49.3, fake_fetch({"https://api.open-meteo.com": CURRENT,
                                                    "https://aviationweather.gov": OSError("offline")}))
    assert data["kind"] == "rain" and "observed" not in data or data.get("observed") is None


def test_metar_weather_groups_map_to_the_screen_icons():
    kind = lambda wx="", clouds=(): weather.metar_kind({"wxString": wx, "clouds": [{"cover": c} for c in clouds]})
    assert kind("-RA") == "rain" and kind("+TSRA") == "storm" and kind("SHSN") == "snow" and kind("FG") == "fog"
    assert kind("VCSH", ["SCT"]) == "partly"  # showers nearby are not here
    assert kind("BR", ["OVC"]) == "cloudy" and kind("", ["BKN"]) == "cloudy"
    assert kind("", ["CAVOK"]) == "clear" and kind("", ["NSC"]) == "clear" and kind() is None


# ---------- drawing ----------

def test_fox_screens_render_at_the_panel_size():
    frames, durations = live.fox_clock_frames(dt.datetime(2026, 12, 8, 9, 5), hour24=False)
    assert len(frames) == len(durations) and sum(durations) == 4000
    assert frames[0].size == (32, 32)
    for kind in weather.LABELS:
        frames, _ = live.fox_weather_frames({"temp": -12, "kind": kind, "isDay": False})
        assert frames[0].getbbox() is not None
    gif, preview = live.encode(frames, [300] * len(frames), (64, 64), 2.2)
    assert Image.open(io.BytesIO(gif)).size == (64, 64)
    assert preview["width"] == 64 and len(base64.b64decode(preview["frames"][0])) == 64 * 64 * 3


def test_countdown_reads_down_and_adds_up():
    for total in (1, 59, 61, 125, 601, 25 * 60, 99 * 60 + 59):
        steps = live._countdown_steps(total)
        assert sum(ms for _, ms in steps) == total
        lefts = [left for left, _ in steps]
        assert lefts[0] == total and lefts[-1] == 1 and lefts == sorted(lefts, reverse=True)
        assert all(left % 5 == 0 for left, ms in steps if 60 < left <= 600 and ms == 5)
    frames, durations = live.fox_timer_frames(25 * 60)
    assert len(frames) < 250 and max(durations) <= 655_350


# ---------- scheduler ----------

class Clock:
    def __init__(self):
        self.now = 1_000_000.0
        self.today = dt.datetime(2026, 12, 8, 10, 0, 0)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds
        self.today += dt.timedelta(seconds=seconds)


@pytest.fixture
def setup(tmp_path):
    library = Library(tmp_path)
    api = Api(library, device_factory=ModeDevice)
    clock = Clock()
    api._live = scheduler.LiveScheduler(api, clock=clock, today=lambda: clock.today)
    api._live._foreground = lambda: (0, None, False)  # never the real window in front
    api._fetch = fake_fetch({"https://api.open-meteo.com": CURRENT, "https://geocoding-api": GEO})
    item = library.import_bytes("fox.gif", samples.fox_gif())
    return api, clock, item["id"]


def uploads(api):
    return api._device.uploads


def test_fox_clock_refreshes_every_minute_while_pinned(setup):
    api, clock, _ = setup
    api.show_live("foxclock")
    assert api._live.pinned == "foxclock"
    count = len(uploads(api))
    clock.advance(30)
    api._live.tick()
    assert len(uploads(api)) == count
    clock.advance(31)
    api._live.tick()
    assert len(uploads(api)) == count + 1


def test_dark_display_gets_nothing_until_it_is_turned_on(setup):
    api, clock, _ = setup
    api.show_live("foxclock")
    count = len(uploads(api))
    api._device.info = {"screenOn": False}
    clock.advance(61)
    api._live.tick()
    assert len(uploads(api)) == count  # no Bluetooth spent on a dark display
    api._device.info["screenOn"] = True
    api._live.tick()
    assert len(uploads(api)) == count + 1  # turned on: the live screen is drawn again


def test_showing_something_else_pauses_until_the_playlist_is_sent(setup):
    api, clock, item = setup
    api.set_playlist([{"item": item, "time": 10}, {"live": "clock", "time": 10}])
    api.sync_playlist()
    api.show_color("#ffffff")
    clock.advance(3600)
    count = len(api._device.calls)
    api._live.tick()
    assert len(api._device.calls) == count and api._live.paused
    api.sync_playlist()
    assert not api._live.paused
    api._live.tick()  # the GIF first
    clock.advance(10)
    api._live.tick()
    assert api._device.calls[-1][0] == "clock.show"


def test_sending_a_playlist_of_only_live_screens_plays_it_and_erases_nothing(setup):
    api, clock, item = setup
    api.set_playlist([{"item": item, "time": 10}])
    api.sync_playlist()
    known = dict(api._known_slots())
    api.set_playlist([{"live": "clock", "time": 10}])
    api.show_color("#ffffff")
    api._live.tick()
    assert api._live.paused and api._live.showing is None
    clears = len(api._device.clears)
    result = api.sync_playlist()
    assert result["live"] == 1 and result["items"] == 0
    assert len(api._device.clears) == clears and api._known_slots() == known
    api._live.tick()
    assert not api._live.paused and api._live.showing == "clock"
    api._device.state = "disconnected"
    with pytest.raises(Exception, match="Conecte"):
        api.sync_playlist()


def test_live_screens_take_their_place_in_the_playlist(setup):
    api, clock, item = setup
    api.set_playlist([{"item": item, "time": 10}, {"item": item, "time": 5}, {"live": "clock", "time": 20}])
    result = api.sync_playlist()
    assert result["items"] == 2 and result["live"] == 1
    assert "2" not in {k for k, v in api._known_slots().items() if v}  # the live position stays empty
    sent = len(uploads(api))
    live = api._live

    live.tick()  # the first GIF is written again: the device plays both GIFs by itself
    assert uploads(api)[-1][0] == 0 and len(uploads(api)) == sent + 1 and live.showing is None
    clock.advance(13)
    live.tick()
    assert live.showing is None  # 15 s of GIFs, the clock goes up a second early
    clock.advance(1)
    live.tick()
    assert live.showing == "clock" and api._device.calls[-1][0] == "clock.show"
    clock.advance(19)
    live.tick()
    assert live.showing == "clock" and len(uploads(api)) == sent + 1
    clock.advance(1)
    live.tick()
    assert live.showing is None and uploads(api)[-1][0] == 0 and len(uploads(api)) == sent + 2


def test_the_playlist_clock_follows_the_clock_page(setup):
    api, clock, item = setup
    api.set_clock({"style": 2, "color": "#00ff00", "fox": True})
    api.set_playlist([{"live": "clock", "time": 30}])
    api._live.tick()
    assert api._live.showing == "foxclock" and uploads(api)[-1][0] is None
    assert api._live.state()["label"] == "Raposa com relógio"


def test_only_live_screens_take_turns(setup):
    api, clock, _ = setup
    api.set_weather_place("Curitiba")
    api.set_playlist([{"live": "clock", "time": 10}, None, {"live": "weather", "time": 10}])
    api._live.tick()
    assert api._live.showing == "clock"
    clock.advance(11)
    api._live.tick()
    assert api._live.showing == "weather" and uploads(api)[-1][0] is None


def test_removing_the_live_screen_gives_the_gifs_back(setup):
    api, clock, item = setup
    api.set_playlist([{"item": item, "time": 10}, {"live": "clock", "time": 60}])
    api.sync_playlist()
    api._live.tick()
    clock.advance(10)
    api._live.tick()
    assert api._live.showing == "clock"
    sent = len(uploads(api))
    api.set_playlist([{"item": item, "time": 10}])
    api._live.tick()
    assert api._live.showing is None and uploads(api)[-1][0] == 0 and len(uploads(api)) == sent + 1


def test_old_interleave_setting_becomes_playlist_entries(tmp_path):
    import json
    (tmp_path / "settings.json").write_text(json.dumps(
        {"live": {"items": ["foxclock", "clock", "weather"], "every": 1, "duration": 300}}), encoding="utf-8")
    (tmp_path / "playlist.json").write_text(json.dumps([{"item": "gone", "time": 10}]), encoding="utf-8")
    library = Library(tmp_path)
    assert library.playlist[:3] == [{"item": "gone", "time": 10}, {"live": "clock", "time": 300},
                                    {"live": "weather", "time": 300}]
    assert "live" not in library.settings
    assert "live" not in json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))


def test_weather_needs_a_place(setup):
    api, clock, item = setup
    api.set_playlist([{"item": item, "time": 10}, {"live": "weather", "time": 10}])
    api.sync_playlist()
    api._live.tick()
    clock.advance(30)
    api._live.tick()
    assert api._live.showing is None  # skipped without a place
    with pytest.raises(Exception, match="lugar do clima"):
        api.live_preview("weather")
    info = api.set_weather_place("Curitiba")
    assert info["place"]["name"] == "Curitiba, Paraná" and info["weather"]["temp"] == 22
    assert api.live_preview("weather")["width"] == 32


def test_the_weather_is_fetched_as_often_as_chosen_and_soon_again_without_the_airport(setup):
    api, clock, _ = setup
    report = metar("SBBI", -25.40, -49.23, now=time.time())  # the report's age is checked against the real time
    api._fetch = fake_fetch({"https://api.open-meteo.com": CURRENT, "https://geocoding-api": GEO,
                             "https://aviationweather.gov": [report]})
    api.set_weather_place("Curitiba")
    api._live.weather = None
    first = api._live.current_weather()
    assert not first.get("partial") and first["observed"] == "SBBI"
    calls = len(api._fetch.calls)
    clock.advance(9 * 60)
    api._live.current_weather()
    assert len(api._fetch.calls) == calls  # the default is every 10 minutes
    clock.advance(2 * 60)
    api._live.current_weather()
    assert len(api._fetch.calls) > calls
    api.set_weather_look({"refresh": 30})
    calls = len(api._fetch.calls)
    clock.advance(20 * 60)
    api._live.current_weather()
    assert len(api._fetch.calls) == calls
    # the airport's service fails: the forecast's guess shows, and it is fetched again in a few minutes
    api._fetch = fake_fetch({"https://api.open-meteo.com": CURRENT, "https://aviationweather.gov": OSError("down")})
    api._live.weather = None
    guess = api._live.current_weather()
    assert guess["partial"] and guess["kind"] == "rain"
    clock.advance(weather.RETRY_PARTIAL_SECONDS + 1)
    api._fetch.calls.clear()
    api._live.current_weather()
    assert api._fetch.calls


def test_opening_the_app_fetches_the_weather_again(setup, monkeypatch):
    api, clock, _ = setup
    api.set_weather_place("Curitiba")
    started = []
    monkeypatch.setattr(scheduler.threading, "Thread", lambda target, daemon: type("T", (), {
        "start": lambda self: (started.append(1), target())})())
    api._fetch.calls.clear()
    api._live.refresh_weather()
    assert not api._fetch.calls  # it was fetched just now
    clock.advance(weather.FRESH_ON_OPEN_SECONDS + 1)
    api._live.refresh_weather()
    assert any(url.startswith("https://api.open-meteo.com") for url in api._fetch.calls)
    assert api._live.weather["fetched"] == clock()


def test_disconnected_does_nothing(setup):
    api, clock, _ = setup
    api.set_playlist([{"live": "clock", "time": 10}])
    api._device.state = "disconnected"
    api._live.tick()
    assert not uploads(api)
    with pytest.raises(Exception, match="Conecte"):
        api.show_live("foxclock")


def test_fox_timer_and_saved_animation(setup):
    api, _, _ = setup
    result = api.show_fox_timer(1, 30)
    assert result["bytes"] > 0 and uploads(api)[-1][0] is None and api._live.paused
    frames = [base64.b64encode(bytes([i * 40, 0, 0] * 32 * 32)).decode() for i in range(4)]
    item = api.save_animation("Efeito: Arco-íris", frames, [100, 100, 100, 100], 32, 32)
    assert api._library.get(item["id"])["name"] == "Efeito: Arco-íris" and item["params"]["resample"] == "pixel"
    with pytest.raises(Exception, match="inválid"):
        api.save_animation("x", frames, [100], 32, 32)


def test_fox_clock_date_order_follows_the_language():
    when = dt.datetime(2026, 12, 8, 9, 5)
    day_first, _ = live.fox_clock_frames(when, date=True)
    month_first, _ = live.fox_clock_frames(when, date=True, month_first=True)
    assert day_first[0].tobytes() != month_first[0].tobytes()


# ---------- characters, weather details and the fox screens' options ----------

FULL = {
    "current": {"temperature_2m": 30.4, "apparent_temperature": 33.2, "relative_humidity_2m": 58, "weather_code": 0,
                "is_day": 1, "wind_speed_10m": 11.6},
    "daily": {"time": ["2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"], "weather_code": [0, 61, 3, 95],
              "temperature_2m_max": [32.1, 27, 25, 24], "temperature_2m_min": [21.4, 19, 18, 17],
              "precipitation_probability_max": [10, 80, 30, 90], "sunrise": ["2026-12-09T05:21"] * 4,
              "sunset": ["2026-12-09T18:49"] * 4, "uv_index_max": [9.3, 4, 5, 2]},
}


def test_weather_brings_the_day_and_the_next_three():
    data = weather.current(0, 0, fake_fetch({"https://api.open-meteo.com": FULL}))
    assert (data["temp"], data["feels"], data["humidity"], data["wind"]) == (30, 33, 58, 12)
    assert (data["high"], data["low"], data["rain"], data["uv"]) == (32, 21, 10, 9.3)
    assert (data["sunrise"], data["sunset"]) == ("05:21", "18:49")
    assert [d["kind"] for d in data["days"]] == ["rain", "cloudy", "storm"]
    bare = weather.current(0, 0, fake_fetch({"https://api.open-meteo.com": CURRENT}))
    assert "days" not in bare and bare["feels"] == bare["temp"]


def test_every_character_draws_and_reacts():
    from app import characters
    for name in characters.ORDER:
        open_eyes = characters.sprite(name).tobytes()
        assert characters.sprite(name, blink=True).tobytes() != open_eyes
        assert len(characters.CHARACTERS[name]["art"]) == 16
        assert all(len(row) == 16 for row in characters.CHARACTERS[name]["art"])
    assert characters.clean("gengar") == "fox"
    hot = characters.reaction({"temp": 33, "feels": 35, "kind": "clear"}, 14)
    assert hot["glasses"] and hot["sweat"] and not hot["beanie"]
    cold = characters.reaction({"temp": 3, "kind": "snow"}, 14)
    assert cold["beanie"] and cold["scarf"]
    assert characters.reaction({"temp": 20, "kind": "rain"}, 2)["sleep"]
    assert len(characters.catalog()) == len(characters.ORDER)


def test_fox_screens_options_all_render():
    data = weather.current(0, 0, fake_fetch({"https://api.open-meteo.com": FULL}))
    when = dt.datetime(2026, 12, 9, 12, 0)
    for scene in live.CLOCK_SCENES:
        for extra in live.CLOCK_EXTRAS:
            frames, durations = live.fox_clock_frames(when, scene=scene, extra=extra, character="frog",
                                                      weather_data=data)
            assert sum(durations) == 4000 and frames[0].getbbox()
    for layout in weather.LAYOUTS:
        for unit in ("C", "F"):
            frames, durations = live.fox_weather_frames(data, {"layout": layout, "unit": unit, "character": "cat"})
            assert len(frames) == len(durations) and frames[0].getbbox()
    info, _ = live.fox_weather_frames(data, {"layout": "info"})
    plain, _ = live.fox_weather_frames(data, {"layout": "fox"})
    assert len(info) > len(plain)  # the info layout adds pages


# ---------- the pet ----------

def test_pet_moods_sources_and_generated_pets_all_draw():
    from app import characters, pet
    when = dt.datetime(2026, 12, 9, 15, 0)
    for mood in pet.MOODS:
        state = pet.resolve({"source": "mood", "mood": mood}, when, None, None)
        frames, durations = pet.frames({"source": "mood", "mood": mood}, state)
        assert len(frames) == len(durations) and len(frames) in (pet.FRAMES, night.FRAMES) and frames[0].size == (32, 32)
    assert pet.resolve({"source": "time", "period": "night"}, when, None, None)["mood"] == "sleep"
    assert pet.resolve({"source": "auto"}, dt.datetime(2026, 12, 9, 3, 0), None, None)["mood"] == "sleep"
    assert pet.resolve({"source": "auto"}, when, None, None)["mood"] == "play"
    rainy = pet.resolve({"source": "weather", "weather": "rain"}, when, None, None)
    assert rainy["weather"]["kind"] == "rain"
    assert pet.resolve({"source": "auto"}, when, None, "fire") == {**pet.resolve({"source": "auto"}, when, None, "fire"),
                                                                   "mood": "gaming", "game": "fire"}
    assert pet.resolve({"source": "auto", "game": False}, when, None, "fire")["mood"] == "play"
    for background in pet.BACKGROUNDS:
        frames, _ = pet.frames({"background": background}, rainy)
        assert frames[0].getbbox()
    assert pet.clean({"source": "x", "mood": "y", "character": "g123"})["character"] == "g123"
    first, again = characters.generate(77), characters.generate(77)
    assert first == again and len(first["art"]) == 16 and all(len(r) == 16 for r in first["art"])
    for seed in range(1, 60):
        art = characters.sprite(f"g{seed}")
        assert art.getbbox() and characters.sprite(f"g{seed}", blink=True).tobytes() != art.tobytes()


def test_pet_api_generates_lists_and_forgets(setup):
    api = setup[0] if isinstance(setup, tuple) else setup
    made = api.generate_pet()
    assert made["generated"] and made["id"].startswith("g")
    assert api.characters()[-1]["id"] == made["id"]
    api.set_pet({"character": made["id"], "source": "mood", "mood": "love"})
    api.set_clock({"style": 8, "fox": True, "character": made["id"]})
    preview = api.live_preview("pet")
    assert preview["width"] >= 32
    after = api.forget_pet(made["id"])
    assert made["id"] not in after["pets"] and after["pet"]["character"] == "fox" and after["clock"]["character"] == "fox"


def test_pet_routine_picks_the_mood_by_weekday_and_hour():
    from app import pet
    rules = pet.clean_routine([
        {"days": [1, 1, 1, 1, 1, 0, 0], "from": "10:00", "to": "22:00", "mood": "work"},
        {"days": [0, 0, 0, 0, 0, 1, 1], "from": "10:00", "to": "24:00", "mood": "gaming"},
        {"days": [0, 0, 0, 0, 1, 0, 0], "from": "23:00", "to": "02:00", "mood": "party"},  # Friday, past midnight
        {"days": [0, 0, 0, 0, 0, 0, 0], "from": "00:00", "to": "24:00", "mood": "sad"},  # no day: dropped
        {"days": [1, 1, 1, 1, 1, 1, 1], "from": "99:00", "to": "x", "mood": "nope"},  # cleaned to all day, happy
    ])
    assert len(rules) == 4 and rules[-1] == {"days": [1] * 7, "from": "00:00", "to": "00:00", "mood": "happy"}
    assert rules[1]["to"] == "00:00"  # 24:00 is written as a clock does
    assert pet.routine_mood(rules[-1:], dt.datetime(2026, 12, 9, 13, 0)) == "happy"  # 00:00 to 00:00: all day
    rules = rules[:3]
    wednesday = dt.datetime(2026, 12, 9, 15, 30)
    assert pet.routine_mood(rules, wednesday) == "work"
    assert pet.routine_mood(rules, wednesday.replace(hour=9)) is None
    assert pet.routine_mood(rules, dt.datetime(2026, 12, 12, 23, 0)) == "gaming"  # Saturday
    assert pet.routine_mood(rules, dt.datetime(2026, 12, 11, 23, 30)) == "party"  # Friday night
    assert pet.routine_mood(rules, dt.datetime(2026, 12, 12, 1, 0)) == "party"  # still Friday's party
    o = {"source": "routine", "routine": rules}
    assert pet.resolve(o, wednesday, None, None)["mood"] == "work"
    assert pet.resolve(o, wednesday.replace(hour=3), None, None)["mood"] == "sleep"  # outside it: automatic
    assert pet.resolve(o, wednesday, None, "fire")["mood"] == "gaming"  # a game wins
    bday = {"source": "routine", "routine": rules, "surprises": True, "birthday": "9/12"}
    assert pet.clean(bday)["birthday"] == "09/12" and pet.resolve(bday, wednesday, None, None)["mood"] == "party"
    assert pet.clean({"birthday": "31/02"})["birthday"] == ""
    for look in pet.LOOKS:
        for mood in pet.MOODS:
            state = pet.resolve({"source": "mood", "mood": mood}, wednesday, {"kind": "rain", "temp": 5}, None)
            frames, durations = pet.frames({"look": look, "character": "g42"}, state)
            assert len(frames) in (pet.FRAMES, night.FRAMES) and frames[0].getbbox()


def test_the_pet_stays_up_until_23_and_is_sleepy_only_when_asked():
    """By the hour it is calm, with fireflies, until 23:00; sleepy is only for a routine or a mood picked by hand."""
    from app import pet
    for hour, mood in ((18, "calm"), (21, "calm"), (22, "calm"), (23, "sleep"), (3, "sleep"), (9, "happy")):
        assert pet.resolve({}, dt.datetime(2026, 12, 9, hour, 30), None, None)["mood"] == mood
    rules = [{"days": [1] * 7, "from": "21:00", "to": "23:00", "mood": "sleepy"}]
    assert pet.resolve({"source": "routine", "routine": rules}, dt.datetime(2026, 12, 9, 21, 30), None, None)[
        "mood"] == "sleepy"


def test_generated_pets_are_real_animals():
    from app import bigpet, characters
    seen = set()
    for seed in range(1, 400):
        a = bigpet.animal(seed)
        assert a["species"] in bigpet.SPECIES and a["palette"] in bigpet.SPECIES[a["species"]]["coats"]
        assert characters.spec_of(f"g{seed}")["species"] == a["label"] and a["name"] in bigpet.NAMES
        seen.add(a["species"])
    assert len(seen) == len(bigpet.SPECIES)
    assert bigpet.animal(5) == bigpet.animal(5)


def test_the_fox_stands_and_the_others_sit():
    from app import bigpet, pet
    assert bigpet.standing("fox", "body") and bigpet.standing("arctic", "body") and bigpet.standing("violet", "body")
    assert not bigpet.standing("fox", "face") and not bigpet.standing("cat", "body")
    now = dt.datetime(2026, 12, 9, 14, 0)
    for weather_kind in ("rain", "snow", "hot", "storm"):
        for mood in pet.MOODS:
            state = pet.resolve({"source": "mood", "mood": mood}, now, {**pet.FAKE_WEATHER[weather_kind], "isDay": True},
                                "fire" if mood == "gaming" else None)
            frames, _ = pet.frames({"character": "fox", "look": "body"}, state)
            assert len(frames) in (pet.FRAMES, night.FRAMES) and frames[0].getbbox()
    # the eyes are mirrored in every mood
    from app import standfox
    for mode in ("open", "blink", "happy", "sleep", "half", "angry", "sad", "heart", "wide"):
        g = {}
        standfox.eyes_(g, 0, mode)
        assert {(17 - x, y) for (x, y) in g} == set(g), mode


def test_the_fox_face_takes_every_mood_and_weather():
    from app import pet
    now = dt.datetime(2026, 12, 9, 14, 0)
    for weather_kind in ("rain", "snow", "hot", "storm"):
        for mood in pet.MOODS:
            state = pet.resolve({"source": "mood", "mood": mood}, now, {**pet.FAKE_WEATHER[weather_kind], "isDay": True},
                                "fire" if mood == "gaming" else None)
            for name in ("fox", "arctic", "violet"):
                frames, _ = pet.frames({"character": name, "look": "face"}, state)
                assert len(frames) in (pet.FRAMES, night.FRAMES) and frames[0].getbbox()


def test_models_gallery_builds_every_model():
    import io
    from PIL import Image
    from app import models
    catalog = models.catalog()
    assert len({m["id"] for m in catalog}) == len(catalog) >= 20
    for m in catalog:
        preview = models.preview(m["id"])
        assert preview["width"] == 32 and 1 <= len(preview["frames"]) <= 32
        assert len(preview["frames"]) == len(preview["durations"])
        gif = Image.open(io.BytesIO(models.gif(m["id"])))
        assert gif.n_frames >= 1


def test_routine_rules_from_a_hand_edited_file_are_not_trusted():
    from app import pet
    rules = pet.clean_routine([{"days": 5}, {"days": "0000011"}, "x",
                               {"days": [0, 0, 0, 0, 0, 1, 1], "from": "22:00", "to": "06:00", "mood": "sleep"}])
    assert rules == [{"days": [0, 0, 0, 0, 0, 1, 1], "from": "22:00", "to": "06:00", "mood": "sleep"}]


def test_the_portable_copy_keeps_its_data_beside_the_exe(tmp_path, monkeypatch):
    import sys
    from app import paths
    exe = tmp_path / "Kitsune Pixel.exe"
    exe.write_bytes(b"")
    monkeypatch.delenv("KITSUNE_PIXEL_DATA", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(paths, "WINDOWS", True)
    monkeypatch.setattr(paths, "LINUX", False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert paths.data_dir() == tmp_path / "appdata" / "Kitsune Pixel"
    (tmp_path / "portable.txt").write_text("portable")
    assert paths.data_dir() == tmp_path / "data"


def test_a_12_hour_fox_clock_says_am_or_pm():
    morning, _ = live.fox_clock_frames(dt.datetime(2026, 12, 8, 9, 5), hour24=False, react=False)
    evening, _ = live.fox_clock_frames(dt.datetime(2026, 12, 8, 21, 5), hour24=False, react=False)
    assert morning[0].tobytes() != evening[0].tobytes()  # 09:05 and 09:05 with the PM dot
    day, _ = live.fox_clock_frames(dt.datetime(2026, 12, 8, 9, 5), hour24=True)
    night, _ = live.fox_clock_frames(dt.datetime(2026, 12, 8, 21, 5), hour24=True)
    assert day[0].tobytes() != night[0].tobytes()


@pytest.mark.parametrize("scene", live.CLOCK_SCENES)
def test_the_temperature_line_stays_the_temperature(scene):
    when = dt.datetime(2026, 12, 8, 9, 5)
    weather_data = {"temp": 23, "kind": "clear", "isDay": True}
    with_temp, _ = live.fox_clock_frames(when, scene=scene, extra="temp", weather_data=weather_data)
    with_date, _ = live.fox_clock_frames(when, scene=scene, extra="date", weather_data=weather_data)
    assert with_temp[0].tobytes() != with_date[0].tobytes()
    no_place, _ = live.fox_clock_frames(when, scene=scene, extra="temp")  # "--": not the date in its place
    date_no_place, _ = live.fox_clock_frames(when, scene=scene, extra="date")
    assert no_place[0].tobytes() != date_no_place[0].tobytes()


def test_the_clock_comes_up_on_a_new_minute_and_is_sent_once(setup):
    """Coming up seconds before the minute changed, it was sent twice in a row: the display stood still twice."""
    api, clock, _ = setup
    api.set_clock({"fox": True}) if hasattr(api, "set_clock") else \
        api._library.settings.__setitem__("clock", {"fox": True})
    api.set_playlist([{"live": "pet", "time": 30}, {"live": "clock", "time": 30}])
    clock.today = clock.today.replace(second=24)
    api._live.resumed()
    came = []
    for _ in range(50):
        before = len(uploads(api))
        api._live.tick()
        if api._live.showing == "foxclock" and len(uploads(api)) > before:
            came.append(clock.today.second)
        clock.advance(1)
    assert came == [0]


def test_the_clouds_drift():
    for rows in live.CLOUDS.values():
        assert len({len(row) for row in rows}) == 1
    for kind in ("cloudy", "partly", "rain", "storm", "snow"):
        for is_day in (True, False):
            frames, _ = live.fox_weather_frames({"kind": kind, "temp": 14, "isDay": is_day}, {"layout": "fox"})
            assert len({frame.crop((16, 0, 32, 18)).tobytes() for frame in frames}) > 1
