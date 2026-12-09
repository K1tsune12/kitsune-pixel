"""
Live screens, which only work while the app runs: the display's own clock, the fox clock and the fox weather.

Two ways they reach the display:
- pinned: the user showed one on purpose; it stays and is refreshed (the fox clock every minute, the weather every
  15 minutes) until something else is shown,
- in the playlist: a position can hold a live screen with its own time. Its device slot stays empty, so with the app
  closed the device plays only the GIFs. With the app open, the GIFs between two live screens play on the device by
  themselves; when their time is up the app shows the live screen, then writes the next GIF's slot again (the device
  skips the transfer), which plays it and resumes the cycle from there.

Anything else shown by hand (show now, a mode, a drawing) pauses the playlist until it is sent again.

Game mode: with it on, a game coming to the front pins the gamer screen (the fox with FPS and meters, refreshed every
few seconds). When the game's process ends, what was there before comes back: a pinned live screen, or the playlist.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time

from PIL import Image

from . import characters, gamer, live, modes, pet, telemetry, weather

log = logging.getLogger(__name__)

KINDS = ("clock", "foxclock", "weather", "gamer", "pet")
LABELS = {"clock": "Relógio", "foxclock": "Raposa com relógio", "weather": "Raposa com clima",
          "gamer": "Raposa gamer", "pet": "Bichinho"}
GAME_CHECK_SECONDS = 2
SEND_LEAD = 1.0  # seconds a live screen is sent ahead, so the device does not flash the next GIF first


class LiveScheduler:
    def __init__(self, api, clock=time.time, today=dt.datetime.now):
        self._api = api
        self._clock = clock
        self._today = today
        self.paused = False
        self.pinned: str | None = None
        self.showing: str | None = None
        self.showing_until = 0.0  # when the current playlist step (a GIF run or a live screen) ends
        self.cursor = 0  # the playlist position the next step starts at
        self.sent_key: str | None = None
        self._send_seconds: dict[str, float] = {}
        self.weather: dict | None = None
        self._weather_error_at = 0.0
        self.telemetry = telemetry.Telemetry()
        self._foreground = telemetry.foreground  # swapped in tests
        self._alive = telemetry.process_alive
        self.snap: dict = {}
        self.game: dict | None = None  # {"pid", "name"} of the game being played
        self.game_pinned = False  # the gamer screen is up because of the game, so its end restores the screen
        self._before: dict | None = None
        self._game_checked = 0.0
        self._gamer_sent_at = 0.0
        self._pin_kind: str | None = None  # gamer or pet, while the gamer screen takes turns with the pet
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # ---------- life cycle ----------

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="live", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.telemetry.stop_fps()

    def _loop(self) -> None:
        while not self._stop.wait(1.0):
            try:
                self.tick()
            except Exception:
                log.exception("live tick failed")

    # ---------- what the API tells it ----------

    def took_over(self, pinned: str | None = None) -> None:
        """Something was put on the screen: a pinned live screen, or anything else (which pauses the interleaving)."""
        self.paused = True
        self.pinned = pinned
        self.showing = None
        self.sent_key = None
        self.game_pinned = False
        self._emit()

    def resumed(self) -> None:
        """The playlist was sent: it plays from its first position."""
        self.game_pinned = False
        self.paused = False
        self.pinned = None
        self._restart()
        self._emit()

    def playlist_changed(self) -> None:
        """A live screen that left the playlist gives the display back at once; the rest waits for its turn."""
        if self.showing and not self._live_steps():
            self.showing_until = 0.0

    def _restart(self) -> None:
        self.showing = None
        self.sent_key = None
        self.cursor = 0
        self.showing_until = 0.0

    def state(self) -> dict:
        return {"paused": self.paused, "pinned": self.pinned, "showing": self.showing,
                "label": LABELS.get(self.pinned or self.showing or "", ""),
                "game": self.game["name"] if self.game else None}

    def _emit(self) -> None:
        self._api._emit("live", self.state())

    def _live_steps(self) -> list[int]:
        """Playlist positions holding a live screen that can be shown (the weather needs a place)."""
        settings = self._api._library.settings
        return [index for index, entry in enumerate(self._api._library.playlist)
                if entry and entry.get("live") and (entry["live"] != "weather" or settings.get("weatherPlace"))]

    def live_kind(self, entry_kind: str) -> str:
        """The clock in the playlist is the one chosen on the clock page: the fox clock or the device's own."""
        if entry_kind == "clock":
            return "foxclock" if (self._api._library.settings.get("clock") or {}).get("fox") else "clock"
        return entry_kind

    # ---------- the loop ----------

    def tick(self) -> None:
        api = self._api
        if api._device.state != "connected":
            self._restart()
            return
        now = self._clock()
        self._watch_game(now)
        if (getattr(api._device, "info", None) or {}).get("screenOn") is False:
            self.sent_key = None  # nothing is sent to a dark display; turning it on draws the live screen again
            return
        if self.pinned:
            self.ensure(self._pinned_kind(now))
            return
        if self.paused:
            return
        self._play(now)

    def _pinned_kind(self, now: float) -> str:
        """The pinned screen, except that the gamer screen can take turns with the pet (in its gaming mood)."""
        if self.pinned != "gamer":
            return self.pinned
        options = self.gamer_options()
        kind = "gamer"
        if options.get("pet"):
            cycle = options["gamerSeconds"] + options["petSeconds"]
            kind = "gamer" if now % cycle < options["gamerSeconds"] else "pet"
        if kind != self._pin_kind:
            self._pin_kind = kind
            self.sent_key = None
        return kind

    # ---------- the playlist with live screens ----------

    def _play(self, now: float) -> None:
        """Runs the playlist when it holds live screens; without them the device cycles on its own."""
        live_steps = self._live_steps()
        if not live_steps:
            if self.showing:  # the last live screen left the playlist: back to the GIFs
                if self._api._resume_cycle() or self._api._resume_target() is None:
                    self._restart()
                    self._emit()
            return
        if self.showing and now < self.showing_until:
            self.ensure(self.showing)
            return
        if not self.showing and now < self.showing_until:
            return
        self._next_step(now, set(live_steps))

    def _next_step(self, now: float, live_steps: set[int]) -> None:
        """Starts the step at the cursor: a live screen, or the run of GIFs up to the next live screen."""
        api = self._api
        playlist = api._library.playlist
        synced = api._synced_slots()
        count = len(playlist)
        for offset in range(count):
            index = (self.cursor + offset) % count
            entry = playlist[index]
            if index in live_steps:
                kind = self.live_kind(entry["live"])
                key = self.key(kind)
                if key is None:
                    continue  # nothing to show yet (the weather could not be fetched): skip it this time
                if kind != self.showing:
                    self.sent_key = None
                if key != self.sent_key and not self.ensure(kind):
                    return  # busy: try again on the next tick
                self.showing = kind
                self.showing_until = now + entry["time"]
                self.cursor = (index + 1) % count
                self._emit()
                return
            if entry and entry.get("item") and index in synced:
                run, end = 0, index
                for step in range(count):
                    position = (index + step) % count
                    if position in live_steps:
                        end = position
                        break
                    if position in synced:
                        run += playlist[position]["time"]
                if not api._resume_cycle(index):
                    return  # busy: try again on the next tick
                lead = min(3.0, self._send_seconds.get(self.live_kind(playlist[end]["live"]), SEND_LEAD))
                self.showing = None
                self.sent_key = None
                self.showing_until = now + max(1.0, run - lead)
                self.cursor = end
                self._emit()
                return
        self.cursor = 0
        self.showing = None
        self.showing_until = now + 30  # nothing could be shown: look again in a while

    # ---------- game mode ----------

    def gamer_options(self) -> dict:
        return gamer.clean(self._api._library.settings.get("gamer"))

    def pet_options(self) -> dict:
        return pet.clean(self._api._library.settings.get("pet"))

    def pet_state(self, options: dict | None = None) -> dict:
        """What the pet does now: the hour, the real weather if there is a place, and the game if one runs."""
        options = options or self.pet_options()
        real = None
        if self._api._library.settings.get("weatherPlace"):
            try:
                real = self.current_weather()
            except Exception:  # offline: it just does not dress for the weather
                real = None
        game_mood = None
        if self.game or self.pinned == "gamer":
            if self.game and (not self.snap or time.time() - self.snap.get("at", 0) > 3):
                self.read_telemetry()
            game_mood = gamer.mood(self.snap) if self.game and self.snap else "play"
        if self.pinned == "gamer":  # taking turns with the gamer screen: always in its gaming look
            options = {**options, "game": True}
        return pet.resolve(options, self._today(), real, game_mood)

    def gamer_mascot(self):
        """The user's own sprite (mascot.png in the data folder), re-read only when the file changes."""
        path = self._api._library.root / "mascot.png"
        try:
            stamp = path.stat().st_mtime
        except OSError:
            return None
        if getattr(self, "_mascot_stamp", None) != stamp:
            try:
                with Image.open(path) as picture:
                    self._mascot = picture.convert("RGBA")
                self._mascot_stamp = stamp
            except OSError:
                return None
        return self._mascot

    def _watch_game(self, now: float) -> None:
        if now - self._game_checked < GAME_CHECK_SECONDS:
            return
        self._game_checked = now
        if self.game:
            if not self._alive(self.game["pid"]):
                self._game_ended(now)
            return
        options = self.gamer_options()
        if not options["auto"]:
            return
        pid, path, full = self._foreground()
        counted = full and self.telemetry.rtss_counts(pid)
        if telemetry.looks_like_game(path, full, counted, options["games"]):
            self._game_started(pid, telemetry.game_name(path))

    def _game_started(self, pid: int, name: str) -> None:
        log.info("game started: %s (pid %s)", name, pid)
        self.game = {"pid": pid, "name": name}
        self._before = {"paused": self.paused, "pinned": self.pinned}
        self.pinned = "gamer"
        self.paused = True
        self.showing = None
        self.sent_key = None
        self.game_pinned = True
        self._gamer_sent_at = 0.0
        self._emit()

    def _game_ended(self, now: float) -> None:
        log.info("game ended: %s", self.game["name"] if self.game else "?")
        self.game = None
        self.telemetry.stop_fps()
        before, self._before = self._before or {}, None
        if self.game_pinned and self.pinned == "gamer":
            self.game_pinned = False
            self.sent_key = None
            if before.get("pinned") and before["pinned"] != "gamer":
                self.pinned = before["pinned"]
            else:
                self.pinned = None
                api = self._api
                self._restart()
                if self._live_steps() or (api._resume_target() is not None and api._resume_cycle()):
                    self.paused = False
                else:
                    self.paused = bool(before.get("paused"))
        self._emit()

    def read_telemetry(self) -> dict:
        self.snap = self.telemetry.read(self.game["pid"] if self.game else None)
        return self.snap

    # ---------- sending ----------

    def key(self, kind: str) -> str | None:
        if kind == "clock":
            return "clock"
        if kind == "foxclock":
            clock = self._api._library.settings.get("clock") or {}
            data = self.clock_weather(clock)
            return (self._today().strftime("%Y%m%d%H%M") + str(sorted(clock.items()))
                    + str(self._api._library.settings.get("language"))
                    + (f":{data['fetched']}" if data else "") + str(self._weather_look()))
        if kind == "weather":
            data = self.current_weather()
            return f"{data['fetched']}:{data['temp']}:{data['kind']}:{self._weather_look()}" if data else None
        if kind == "pet":
            return pet.key(self.pet_options(), self.pet_state())
        if kind == "gamer":
            options = self.gamer_options()
            if self.sent_key and self._clock() - self._gamer_sent_at < options["every"]:
                return self.sent_key  # too soon for another send
            return gamer.key(self.read_telemetry(), options)
        return None

    def ensure(self, kind: str) -> bool:
        """Sends the live screen if what the display shows is out of date. Skips the tick when another send runs."""
        key = self.key(kind)
        if key is None or key == self.sent_key:
            return False
        api = self._api
        if not api._busy.acquire(blocking=False):
            return False
        try:
            started = time.monotonic()
            self.send(kind)
            self._send_seconds[kind] = time.monotonic() - started
            self.sent_key = key
            if kind == "gamer":
                self._gamer_sent_at = self._clock()
            return True
        finally:
            api._busy.release()

    def send(self, kind: str) -> None:
        """Puts one live screen on the display now (the caller holds the API's busy lock)."""
        api = self._api
        device = api._device
        settings = api._library.settings
        clock = settings.get("clock") or {}
        if kind == "clock":
            style = min(modes.CLOCK_STYLES - 1, max(0, int(clock.get("style", 0))))
            color = modes.led_color(modes.parse_hex(clock.get("color"), (255, 122, 26)), api._gamma())

            async def action(client):
                await client.common.get_device_info()
                await client.clock.show(style=style, show_date=bool(clock.get("date", True)),
                                        hour24=bool(clock.get("hour24", True)), color=color)

            device.run(device.command(action), timeout=20)
            return
        gif, _ = self.render(kind)
        device.run(device.upload(gif, None), timeout=120)

    def render(self, kind: str, clock: dict | None = None) -> tuple[bytes, dict]:
        """clock: fox clock options to draw instead of the saved ones (the clock page's preview)."""
        api = self._api
        settings = api._library.settings
        if kind == "pet":
            options = self.pet_options()
            frames, durations = pet.frames(options, self.pet_state(options),
                                           self.gamer_mascot() if options["character"] == "mascot" else None)
            return live.encode(frames, durations, tuple(api._library.panel), api._gamma())
        if kind == "foxclock":
            clock = clock or settings.get("clock") or {}
            name = characters.clean(clock.get("character"))
            frames, durations = live.fox_clock_frames(
                self._today(), modes.parse_hex(clock.get("color"), (255, 122, 26)),
                bool(clock.get("hour24", True)), bool(clock.get("date", True)),
                month_first=settings.get("language") == "en", character=name,
                lang=settings.get("language") if settings.get("language") in ("en", "es") else "pt",
                scene=clock.get("scene", "classic"), extra=clock.get("extra"), react=bool(clock.get("react", True)),
                weather_data=self.clock_weather(clock), unit=self._weather_look()["unit"],
                mascot=self.gamer_mascot() if name == "mascot" else None)
        elif kind == "weather":
            data = self.current_weather(force_error=True)
            look = self._weather_look()
            frames, durations = live.fox_weather_frames(
                data, look, self.gamer_mascot() if look["character"] == "mascot" else None)
        elif kind == "gamer":
            snap = self.snap if self.snap and time.time() - self.snap.get("at", 0) < 2 else self.read_telemetry()
            options, mascot = self.gamer_options(), self.gamer_mascot()
            same = (gamer.key(snap, options), getattr(self, "_mascot_stamp", None), api._gamma(),
                    tuple(api._library.panel))
            cached = getattr(self, "_gamer_render", None)
            if cached and cached[0] == same:
                return cached[1]  # the page asks every 2 s; most of the time nothing on screen changed
            frames, durations = gamer.frames(snap, options, mascot)
            result = live.encode(frames, durations, tuple(api._library.panel), api._gamma())
            self._gamer_render = (same, result)
            return result
        else:
            raise ValueError(f"Tela ao vivo desconhecida: {kind}")
        return live.encode(frames, durations, tuple(api._library.panel), api._gamma())

    # ---------- weather ----------

    def _weather_look(self) -> dict:
        return {**weather.DEFAULT_LOOK, **(self._api._library.settings.get("weatherLook") or {})}

    def clock_weather(self, clock: dict) -> dict | None:
        """The weather the fox clock uses (to dress up, for the sky or for the temperature line), if it needs any."""
        wants = clock.get("react", True) or clock.get("scene") == "sky" or clock.get("extra") == "temp"
        if not wants:
            return None
        try:
            return self.current_weather()
        except Exception:  # offline: the clock goes on without it
            return None

    def current_weather(self, force_error: bool = False) -> dict | None:
        place = self._api._library.settings.get("weatherPlace")
        if not place:
            if force_error:
                raise ValueError("Escolha o lugar do clima primeiro")
            return None
        now = self._clock()
        fresh = self.weather and self.weather.get("place") == place.get("name") \
            and now - self.weather["fetched"] < weather.REFRESH_SECONDS
        if fresh:
            return self.weather
        if not force_error and now - self._weather_error_at < 120:
            return self.weather
        try:
            data = weather.current(place["lat"], place["lon"], self._api._fetch)
        except ValueError:
            self._weather_error_at = now
            if force_error or not self.weather:
                if force_error:
                    raise
                return None
            return self.weather
        data["fetched"] = now
        data["place"] = place["name"]
        self.weather = data
        return data
