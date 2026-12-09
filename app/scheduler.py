"""
Live screens, which only work while the app runs: the display's own clock, the fox clock and the fox weather.

Two ways they reach the display:
- pinned: the user showed one on purpose; it stays and is refreshed (the fox clock every minute, the weather every
  15 minutes) until something else is shown,
- interleaved: with live items switched on in the playlist, every few minutes one of them takes the screen for a while,
  then the device's own GIF cycle is resumed by writing its first slot again (the device skips the transfer). With
  an empty playlist the live items simply take turns.

Anything else shown by hand (show now, a mode, a drawing) pauses the interleaving until the playlist is sent again.

Game mode: with it on, a game coming to the front pins the gamer screen (the fox with FPS and meters, refreshed every
few seconds). When the game's process ends, what was there before comes back: a pinned live screen, or the playlist.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time

from PIL import Image

from . import gamer, live, modes, telemetry, weather

log = logging.getLogger(__name__)

KINDS = ("clock", "foxclock", "weather", "gamer")
LABELS = {"clock": "Relógio da tela", "foxclock": "Raposa com relógio", "weather": "Raposa com clima",
          "gamer": "Raposa gamer"}
GAME_CHECK_SECONDS = 2
DEFAULT_LIVE = {"items": [], "every": 5, "duration": 20}


def clean_live(options: dict | None) -> dict:
    options = options or {}
    items = [kind for kind in KINDS if kind in (options.get("items") or [])]
    every = min(120, max(1, int(options.get("every", DEFAULT_LIVE["every"]))))
    duration = min(600, max(5, int(options.get("duration", DEFAULT_LIVE["duration"]))))
    return {"items": items, "every": every, "duration": duration}


class LiveScheduler:
    def __init__(self, api, clock=time.time, today=dt.datetime.now):
        self._api = api
        self._clock = clock
        self._today = today
        self.paused = False
        self.pinned: str | None = None
        self.showing: str | None = None
        self.showing_until = 0.0
        self.next_at: float | None = None
        self.sent_key: str | None = None
        self.rotation = 0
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
        """The playlist was sent: back to the device's cycle, live items come in after one interval."""
        self.game_pinned = False
        self.paused = False
        self.pinned = None
        self.showing = None
        self.sent_key = None
        self.next_at = self._clock() + self._settings()["every"] * 60
        self._emit()

    def settings_changed(self) -> None:
        self.next_at = None
        if self.showing and self.showing not in self._settings()["items"]:
            self.showing = None
        self._emit()

    def state(self) -> dict:
        return {"paused": self.paused, "pinned": self.pinned, "showing": self.showing,
                "label": LABELS.get(self.pinned or self.showing or "", ""),
                "game": self.game["name"] if self.game else None}

    def _emit(self) -> None:
        self._api._emit("live", self.state())

    def _settings(self) -> dict:
        return clean_live(self._api._library.settings.get("live"))

    # ---------- the loop ----------

    def tick(self) -> None:
        api = self._api
        if api._device.state != "connected":
            self.showing = None
            self.sent_key = None
            return
        now = self._clock()
        self._watch_game(now)
        if (getattr(api._device, "info", None) or {}).get("screenOn") is False:
            self.sent_key = None  # nothing is sent to a dark display; turning it on draws the live screen again
            return
        if self.pinned:
            self.ensure(self.pinned)
            return
        if self.paused:
            return
        cfg = self._settings()
        items = cfg["items"]
        if not items:
            return
        has_cycle = api._resume_target() is not None
        if self.showing:
            if now < self.showing_until:
                self.ensure(self.showing)
            elif has_cycle:
                if api._resume_cycle():
                    self.showing = None
                    self.sent_key = None
                    self.next_at = now + cfg["every"] * 60
                    self._emit()
            elif len(items) > 1:
                self._start(items, now, cfg)
            else:
                self.showing_until = now + cfg["duration"]
                self.ensure(self.showing)
            return
        if has_cycle and self.next_at is None:
            self.next_at = now + cfg["every"] * 60
        if not has_cycle or now >= (self.next_at or 0):
            self._start(items, now, cfg)

    # ---------- game mode ----------

    def gamer_options(self) -> dict:
        return gamer.clean(self._api._library.settings.get("gamer"))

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
                if api._resume_target() is not None and api._resume_cycle():
                    self.paused = False
                    self.next_at = now + self._settings()["every"] * 60
                else:
                    self.paused = bool(before.get("paused"))
        self._emit()

    def read_telemetry(self) -> dict:
        self.snap = self.telemetry.read(self.game["pid"] if self.game else None)
        return self.snap

    def _start(self, items: list[str], now: float, cfg: dict) -> None:
        kind = items[self.rotation % len(items)]
        self.rotation += 1
        self.showing = kind
        self.showing_until = now + cfg["duration"]
        self.sent_key = None
        self.ensure(kind)
        self._emit()

    # ---------- sending ----------

    def key(self, kind: str) -> str | None:
        if kind == "clock":
            return "clock"
        if kind == "foxclock":
            clock = self._api._library.settings.get("clock") or {}
            return (self._today().strftime("%Y%m%d%H%M") + str(sorted(clock.items()))
                    + str(self._api._library.settings.get("language")))
        if kind == "weather":
            data = self.current_weather()
            return f"{data['fetched']}:{data['temp']}:{data['kind']}" if data else None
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
            self.send(kind)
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

    def render(self, kind: str) -> tuple[bytes, dict]:
        api = self._api
        settings = api._library.settings
        if kind == "foxclock":
            clock = settings.get("clock") or {}
            frames, durations = live.fox_clock_frames(
                self._today(), modes.parse_hex(clock.get("color"), (255, 122, 26)),
                bool(clock.get("hour24", True)), bool(clock.get("date", True)),
                month_first=settings.get("language") == "en")
        elif kind == "weather":
            data = self.current_weather(force_error=True)
            frames, durations = live.fox_weather_frames(data)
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
