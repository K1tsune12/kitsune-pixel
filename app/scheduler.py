"""
Live screens, which only work while the app runs: the display's own clock, the fox clock and the fox weather.

Two ways they reach the display:
- pinned: the user showed one on purpose; it stays and is refreshed (the fox clock every minute, the weather at the
  interval the user picked, 10 minutes by default) until something else is shown,
- in the playlist: a position can hold a live screen with its own time. Its device slot stays empty, so with the app
  closed the device plays only the GIFs. With the app open, the GIFs between two live screens play on the device by
  themselves; when their time is up the app shows the live screen, then writes the next GIF's slot again (the device
  skips the transfer), which plays it and resumes the cycle from there.

Spotify, the sound screen and the gamer screen can skip their turn while there is nothing to show (Spotify closed,
silence, no game): the GIFs run through as if the position were empty, and it comes back once there is something.

Anything else shown by hand (show now, a mode, a drawing) pauses the playlist until it is sent again.

Game mode: with it on, a game coming to the front pins the gamer screen (the fox with FPS and meters, refreshed every
few seconds). When the game's process ends, what was there before comes back: a pinned live screen, or the playlist.
A short opening (the machine waking up) can play first, and the gamer screen can take turns with the fox playing on
the machine and with the pet. On a Steam Deck or a PS5 the Decky plugin tells which game Steam is running, so only a
real game counts there (no process scanning).
"""
from __future__ import annotations

import collections
import datetime as dt
import io
import logging
import threading
import time

from PIL import Image

from . import (audio, birthday, characters, dance, devices, gamer, live, modes, monitor, moon, night, nowplaying,
               pet, spotify, telemetry, weather)

log = logging.getLogger(__name__)

KINDS = ("clock", "foxclock", "weather", "gamer", "pet", "scene", "sound", "monitor", "spotify")
LABELS = {"clock": "Relógio", "foxclock": "Raposa com relógio", "weather": "Raposa com clima",
          "gamer": "Raposa gamer", "pet": "Bichinho", "scene": "Raposa no aparelho", "intro": "Abertura do jogo",
          "birthday": "Aniversário",
          "sound": "Som", "monitor": "Monitor", "spotify": "Spotify"}
SOUND_RESEND_SECONDS = 8  # the dance loop is sent again at most this often (a send takes a few seconds)
GAME_CHECK_SECONDS = 2
INTRO_SECONDS = devices.INTRO_FRAMES * devices.INTRO_MS / 1000 + 0.3
STEAM_STALE_SECONDS = 45  # the plugin says what Steam runs every 15 s; silence means it is gone
SPOTIFY_FPS = 2.2  # Spotify pictures a second: at 6 a second the panel showed noise over the cover and the fox, as
# if a picture came while it still put the last one together; 2 a second was clean, 2.5 still had a rare one, 3 many
SPOTIFY_QUIET_FPS = 0.5
STREAM_REST = 0.15  # seconds between the end of a picture and the next: the panel garbles one right behind another
STREAM_START = 1.2  # seconds from the send of another screen to the first picture
CHANGE_REST = (0.5, 1.0)  # seconds of rest before and after a picture that is all new (another song, Spotify opening)


def stream_wait(period: float, took: float) -> float:
    """How long the stream rests after a picture that took that long to send."""
    if took > period:  # the Bluetooth held it up: it gets a whole turn to be drawn, not the next one at its heels
        return period
    return max(STREAM_REST, period - took)


# what can skip its turn in the playlist: seconds without anything to show before it is skipped (the gap between two
# songs is not the end of the music), and seconds with something before it is back (a notification is not music)
SKIP_AFTER = {"spotify": 6, "sound": 6, "gamer": 0}
BACK_AFTER = {"spotify": 0, "sound": 2, "gamer": 0}
MINUTE_WAIT = 10  # seconds another live screen stays longer, so the fox clock comes up on a new minute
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
        self._gifs: tuple | None = None  # (since, first position, live turns) of the GIFs playing now
        self._has_something: dict[str, list] = {}  # of the screens that can skip: [it has, since when it changed]
        self.sent_key: str | None = None
        self._send_seconds: dict[str, float] = {}
        self.weather: dict | None = None
        self._weather_error_at = 0.0
        self.telemetry = telemetry.Telemetry()
        self._foreground = telemetry.foreground  # swapped in tests
        self._alive = telemetry.process_alive
        self._listed = telemetry.listed_process if telemetry.LINUX else self._front_listed
        self.snap: dict = {}
        self.game: dict | None = None  # {"pid", "name"} of the game being played
        self._game_waits = False  # a game runs, but game mode is off: it takes the screen if that is turned on
        self.game_pinned = False  # the gamer screen is up because of the game, so its end restores the screen
        self._before: dict | None = None
        self._game_checked = 0.0
        self._gamer_sent_at = 0.0
        self._cycle_start = 0.0  # when the FPS's turn began (the game started, or an alert brought it back)
        self._alert_on = False  # the FPS needs to be seen (too hot, too slow): it was brought back for it
        self._monitor_sent_at = 0.0
        self._monitor_sampled_at = 0.0
        self.monitor_history: collections.deque = collections.deque(maxlen=monitor.GRAPH_WIDTH)
        self._pin_kind: str | None = None  # gamer, scene or pet, while the gamer screen takes turns
        self._intro: float | None = None  # 0: the opening waits to be sent; later: when it is over
        self.steam_game: dict | None = None  # {"appid", "name"} that Steam runs, told by the Decky plugin
        self._steam_heard = 0.0  # when the plugin last said it; 0 = it never did, so processes are scanned
        self.listener = audio.Listener()
        self._sound_level = 0.0
        self._sound_sent_at = 0.0
        self._stream: threading.Thread | None = None
        self._stream_halt = threading.Event()  # set: the stream stops and stays stopped until the next live send
        self._draft = threading.local()  # options being tried on a page, seen only by the thread that draws the preview
        self.stream_fps = 0.0
        self.nowplaying = nowplaying.NowPlaying()
        self._party_until = 0.0  # the birthday party is on the display until then
        self._party_day: dt.date | None = None  # the day the party was first shown
        self._party_slot: tuple | None = None  # the half hour it was last shown in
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
        self.listener.stop()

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
        self._party_until = 0.0  # what the user put up ends the party early
        self.showing = None
        self.sent_key = None
        self.game_pinned = False
        self._intro = None
        self._emit()

    def resumed(self) -> None:
        """The playlist was sent: it plays from its first position."""
        self._party_until = 0.0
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
        self._gifs = None
        self._has_something = {}

    def state(self) -> dict:
        return {"paused": self.paused, "pinned": self.pinned, "showing": self.showing,
                "label": LABELS.get("birthday" if self._party_until else self.pinned or self.showing or "", ""),
                "game": self.game["name"] if self.game else None}

    def _emit(self) -> None:
        self._api._emit("live", self.state())

    def _live_steps(self) -> list[int]:
        """Playlist positions holding a live screen that can be shown (the weather needs a place)."""
        settings = self._api._library.settings
        return [index for index, entry in enumerate(self._api._library.playlist)
                if entry and entry.get("live") and (entry["live"] != "weather" or settings.get("weatherPlace"))]

    def _skips(self, kind: str, now: float) -> bool:
        """This live screen has nothing to show and its option says to skip its turn then."""
        if kind not in SKIP_AFTER:
            return False
        options = {"spotify": self.spotify_options, "sound": self.sound_options, "gamer": self.gamer_options}[kind]()
        if not options["skip"]:
            self._has_something.pop(kind, None)
            return False
        if kind == "spotify":
            has = self.nowplaying.snapshot() is not None  # paused counts: only a closed Spotify is skipped
        elif kind == "sound":
            has = not self.sound_snap()["quiet"]
        else:
            has = self.game is not None
        seen = self._has_something.setdefault(kind, [has, None])
        if has == seen[0]:
            seen[1] = None
        else:
            if seen[1] is None:
                seen[1] = now
            if now - seen[1] >= (BACK_AFTER if has else SKIP_AFTER)[kind]:
                seen[:] = [has, None]
        return not seen[0]

    def _turns(self, now: float) -> set[int]:
        """The live positions that get their turn now. With nothing else to put up, none is skipped."""
        steps, playlist = self._live_steps(), self._api._library.playlist
        turns = {index for index in steps if not self._skips(playlist[index]["live"], now)}
        return turns if turns or self._api._resume_target() is not None else set(steps)

    def live_kind(self, entry_kind: str) -> str:
        """The clock in the playlist is the one chosen on the clock page: the fox clock or the device's own."""
        if entry_kind == "clock":
            return "foxclock" if (self._api._library.settings.get("clock") or {}).get("fox") else "clock"
        return entry_kind

    # ---------- the loop ----------

    def tick(self) -> None:
        api = self._api
        self.listener.idle_check()
        if api._device.state != "connected":
            self._restart()
            return
        now = self._clock()
        self._watch_game(now)
        if (getattr(api._device, "info", None) or {}).get("screenOn") is False:
            self.sent_key = None  # nothing is sent to a dark display; turning it on draws the live screen again
            return
        if "sound" in (self.pinned, self.showing):
            self.sound_snap()  # keeps the listener going while the sound screen is up
        if self.sent_key and self.sent_key.startswith("spotify-live") and \
                not (self._stream and self._stream.is_alive()):
            self.sent_key = None  # the stream stopped (a failed send, a short reconnect): start it again
        if self._party(now):
            return
        if self.pinned:
            self.ensure(self._pinned_kind(now))
            return
        if self.paused:
            return
        self._play(now)

    def _pinned_kind(self, now: float) -> str:
        """The pinned screen, except that the gamer screen opens with the machine waking up and can take turns with
        the fox on the machine and with the pet (in its gaming mood)."""
        if self.pinned != "gamer":
            return self.pinned
        options = self.gamer_options()
        kind = "gamer"
        if self._intro is not None and (self._intro == 0 or now < self._intro):
            kind = "intro"
        else:
            self._intro = None
            places = self._api._library.settings.get("weatherPlace")
            extras = [self.live_kind(k) for k in options["extras"] if k != "weather" or places]
            if extras:
                if options["alert"] and self._alerting():
                    if not self._alert_on:  # it just got hot or slow: the FPS comes back now, for a whole turn
                        self._alert_on = True
                        self._cycle_start = now
                else:
                    self._alert_on = False
                cycle = options["gamerSeconds"] + options["petSeconds"] * len(extras)
                at = (now - self._cycle_start) % cycle - options["gamerSeconds"]
                kind = "gamer" if at < 0 else extras[min(len(extras) - 1, int(at // options["petSeconds"]))]
        if kind != self._pin_kind:
            self._pin_kind = kind
            self.sent_key = None
        return kind

    def _alerting(self) -> bool:
        """The game runs too hot or too slow (the fox burns or sweats on the gamer screen)."""
        snap = self.snap if self.snap and time.time() - self.snap.get("at", 0) < 3 else self.read_telemetry()
        return gamer.mood(snap, self.gamer_limits()) in ("fire", "sweat")

    # ---------- the monitor ----------

    def monitor_options(self) -> dict:
        return monitor.clean(self._api._library.settings.get("monitor"))

    def monitor_snap(self) -> dict:
        """A fresh reading for the monitor, and a graph column every few seconds."""
        options = self.monitor_options()
        snap = self.snap if self.snap and time.time() - self.snap.get("at", 0) < 1.5 else \
            self.read_telemetry(options["rows"])
        if "bat" in options["rows"] and "battery" not in snap:
            snap = self.read_telemetry(options["rows"])
        now = self._clock()
        if now - self._monitor_sampled_at >= monitor.SAMPLE_SECONDS or not self.monitor_history:
            self._monitor_sampled_at = now
            self.monitor_history.append(monitor.sample(snap))
        return snap

    # ---------- options being tried ----------

    def _chosen(self, name: str) -> dict | None:
        """A screen's options: the saved ones, or with preview_with the ones being tried."""
        saved = self._api._library.settings.get(name)
        draft = getattr(self._draft, "options", None)
        return {**(saved or {}), **draft[1]} if draft and draft[0] == name else saved

    def preview_with(self, kind: str, options: dict) -> dict:
        """The preview of a screen with options that are not saved: neither the settings nor the display change."""
        self._draft.options = ({"pet": "pet", "weather": "weatherLook", "spotify": "spotify"}[kind], options)
        try:
            return self.render(kind)[1]
        finally:
            self._draft.options = None

    # ---------- Spotify ----------

    def spotify_options(self) -> dict:
        return spotify.clean(self._chosen("spotify"))

    def music_on(self) -> bool:
        """A song plays and the user wants the characters to listen along (headphones on the other screens)."""
        return self.spotify_options()["react"] and self.nowplaying.playing()

    # ---------- the birthday ----------

    def birthday_options(self) -> dict:
        return birthday.clean(self._api._library.settings.get("birthday"))

    def _party(self, now: float) -> bool:
        """On the user's birthday the party takes the display for a minute: when the app first sees the day, then
        every half hour. Whatever was up before comes back after it. True while the party is on."""
        if self._party_until:
            if now < self._party_until:
                self.ensure("birthday")
                return True
            self._party_until = 0.0
            self.sent_key = None  # a pinned screen is drawn again on this tick
            if not self.pinned:
                self.resumed()
                if not self._live_steps():
                    self._api._resume_cycle()  # the device plays its GIFs on its own again
            self._emit()
            return False
        options = self.birthday_options()
        today = self._today()
        if not options["party"] or not birthday.is_today(options, today):
            return False
        if not self.pinned and (self.paused or not (self._live_steps() or self._api._resume_target())):
            return False  # what is up now could not be given back after the party (a GIF shown by hand, a timer)
        minute = today.hour * 60 + today.minute
        slot = (today.date(), minute // birthday.EVERY_MINUTES)
        if self._party_day == today.date() and (slot == self._party_slot or minute % birthday.EVERY_MINUTES >= 2):
            return False
        self._party_day, self._party_slot = today.date(), slot
        self._party_until = now + birthday.PARTY_SECONDS
        self.sent_key = None
        self.ensure("birthday")
        self._emit()
        return True

    # ---------- the playlist with live screens ----------

    def _play(self, now: float) -> None:
        """Runs the playlist when it holds live screens; without them the device cycles on its own."""
        if not self._live_steps():
            self._gifs = None
            if self.showing:  # the last live screen left the playlist: back to the GIFs
                if self._api._resume_cycle() or self._api._resume_target() is None:
                    self._restart()
                    self._emit()
            return
        turns = self._turns(now)
        if self.showing:
            playlist = self._api._library.playlist
            over = self.showing in SKIP_AFTER and all(playlist[i]["live"] != self.showing for i in turns)
            if now < self.showing_until and not over:
                self.ensure(self.showing)
                return
        else:
            if self._gifs and turns != self._gifs[2]:  # a screen woke up or went quiet: the GIFs end elsewhere now
                self._gifs_until(*self._gifs[:2], turns, self._api._synced_slots())
            if now < self.showing_until:
                return
        self._next_step(now, turns)

    def _gifs_until(self, since: float, index: int, live_steps: set[int], synced: set[int]) -> None:
        """The GIFs that started at this position play until the next live screen (forever when none has a turn). If
        its place in the loop already went by, its turn is now."""
        playlist = self._api._library.playlist
        count, run = len(playlist), 0
        self._gifs = (since, index, live_steps)
        for step in range(count):
            position = (index + step) % count
            if position in live_steps:
                lead = min(6.0, self._send_seconds.get(self.live_kind(playlist[position]["live"]), SEND_LEAD))
                self.showing_until = since + max(1.0, run - lead)
                self.cursor = position
                return
            if position in synced:
                run += playlist[position]["time"]
        self.showing_until = float("inf")
        self.cursor = index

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
                if kind == "foxclock" and self.showing not in (None, kind) and \
                        self._clock_time().second >= 60 - MINUTE_WAIT:
                    return  # the minute is about to change: what is up stays until then, not two sends in a row
                if kind != self.showing:
                    self.sent_key = None
                if key != self.sent_key and not self.ensure(kind):
                    return  # busy: try again on the next tick
                self.showing = kind
                self._gifs = None
                self.showing_until = now + entry["time"]
                self.cursor = (index + 1) % count
                self._emit()
                return
            if entry and entry.get("item") and index in synced:
                if not api._resume_cycle(index):
                    return  # busy: try again on the next tick
                self.showing = None
                self.sent_key = None
                self._gifs_until(now, index, live_steps, synced)
                self._emit()
                return
        self.cursor = 0
        self.showing = None
        self._gifs = None
        self.showing_until = now + 30  # nothing could be shown: look again in a while

    # ---------- game mode ----------

    def gamer_options(self) -> dict:
        return gamer.clean(self._api._library.settings.get("gamer"))

    def device(self) -> str:
        """The machine: the user's pick on the Gamer page, or what this one is."""
        return devices.resolve(self.gamer_options()["device"])

    def gamer_limits(self) -> dict:
        """When the fox sweats, burns and celebrates: the user's picks, or what is usual on this machine."""
        return gamer.limits(self.gamer_options(), self.device())

    def play_intro(self) -> None:
        """The gamer screen comes up with the opening first (also the Gamer page's test button)."""
        self.took_over(pinned="gamer")
        self._intro = 0
        self._pin_kind = None
        self._alert_on = False

    def _clock_time(self) -> dt.datetime:
        """The time the fox clock draws: a night full of fireflies takes seconds to get to the display, so it leaves
        that much earlier and the minute still changes on the minute."""
        return self._today() + dt.timedelta(seconds=min(6.0, self._send_seconds.get("foxclock", 0.0)))

    def tonight(self) -> moon.Look:
        """The moon's phase now, and whether it is seen from south of the equator (without a place, by the language)."""
        settings = self._api._library.settings
        place = settings.get("weatherPlace") or {}
        south = place["lat"] < 0 if isinstance(place.get("lat"), (int, float)) \
            else settings.get("language") not in ("en", "es")
        return moon.phase(self._today()), south

    def pet_options(self) -> dict:
        options = pet.clean(self._chosen("pet"))
        if not options["birthday"]:
            options["birthday"] = self.birthday_options()["date"]  # the one in the settings
        return options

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
            game_mood = gamer.mood(self.snap, self.gamer_limits()) if self.game and self.snap else "play"
        if self.pinned == "gamer":  # taking turns with the gamer screen: always in its gaming look
            options = {**options, "game": True}
        state = pet.resolve(options, self._today(), real, game_mood)
        state["music"] = self.music_on()
        state["moon"] = self.tonight()
        state["wet"] = bool(real) and real.get("kind") in night.WET and options["weather"] == "now"
        if (state["music"] or self.game) and state["mood"] in ("sleep", "sleepy"):
            state["mood"] = "happy"  # the music or the game woke it up
        if state["mood"] == "gaming":
            state["device"] = self.device()  # it plays on the same machine as the user
        return state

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

    def _front_listed(self, names: list[str]) -> tuple[int, str] | None:
        pid, path, _ = self._foreground()
        return (pid, path) if pid and telemetry.in_list(path, names) else None

    def steam_says(self, game: dict | None) -> None:
        """The Decky plugin's word on what Steam runs (None: nothing). From then on only this counts as a game."""
        self._steam_heard = self._clock()
        if game and str(game.get("name") or "").strip().lower() in nowplaying.APPS:
            game = None  # Spotify opened from Steam (a shortcut, on the Deck) is no game: its own screen shows it
        self.steam_game = {"appid": int(game.get("appid") or 0), "name": str(game.get("name") or "")[:80]} \
            if game else None
        self._game_checked = 0.0  # look at it on the next tick

    def _watch_steam(self, now: float) -> None:
        if now - self._steam_heard > STEAM_STALE_SECONDS:  # the plugin went quiet: back to scanning processes
            self._steam_heard = 0.0
            self.steam_game = None
        running = self.steam_game
        if self.game:
            if self.game.get("appid") is None:  # one of the user's own programs: it ends with its process
                if not self._alive(self.game["pid"]):
                    self._game_ended(now)
            elif not running or running["appid"] != self.game.get("appid"):
                self._game_ended(now)
            return
        options = self.gamer_options()
        if running:
            self._game_started(None, running["name"] or f"App {running['appid']}", appid=running["appid"])
        elif options["games"]:  # Steam runs nothing: the user's own list still counts, by program name
            found = self._listed(options["games"])
            if found:
                self._game_started(found[0], telemetry.game_name(found[1]))

    def _watch_game(self, now: float) -> None:
        if now - self._game_checked < GAME_CHECK_SECONDS:
            return
        self._game_checked = now
        if self.game and self._game_waits and self.gamer_options()["auto"]:
            self._game_takes_over()
        if self._steam_heard or (self.game and self.game.get("appid") is not None):
            self._watch_steam(now)
            return
        if self.game:
            if not self._alive(self.game["pid"]):
                self._game_ended(now)
            return
        options = self.gamer_options()
        pid, path, full = self._foreground()
        counted = full and self.telemetry.rtss_counts(pid)
        if telemetry.looks_like_game(path, full, counted, options["games"]):
            self._game_started(pid, telemetry.game_name(path))

    def _game_started(self, pid: int | None, name: str, appid: int | None = None) -> None:
        log.info("game started: %s (pid %s, appid %s)", name, pid, appid)
        self.game = {"pid": pid, "name": name, "appid": appid}
        self._game_waits = not self.gamer_options()["auto"]
        if self._game_waits:  # the characters play along and the playlist knows, nothing else changes
            self._emit()
        else:
            self._game_takes_over()

    def _game_takes_over(self) -> None:
        self._game_waits = False
        self._before = {"paused": self.paused, "pinned": self.pinned}
        self.pinned = "gamer"
        self.paused = True
        self.showing = None
        self.sent_key = None
        self.game_pinned = True
        self._gamer_sent_at = 0.0
        self._intro = 0 if self.gamer_options()["intro"] else None
        self._cycle_start = self._clock()
        self._alert_on = False
        self._pin_kind = None
        self._emit()

    def _game_ended(self, now: float) -> None:
        log.info("game ended: %s", self.game["name"] if self.game else "?")
        self.game = None
        self._game_waits = False
        self._intro = None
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

    def read_telemetry(self, rows: list[str] | None = None) -> dict:
        snap = self.telemetry.read(*((self.game["pid"], self.game.get("appid")) if self.game else ()))
        if "bat" in (rows if rows is not None else self.gamer_options()["rows"]):
            try:
                snap["battery"] = devices.battery(self.device())
            except Exception:  # noqa: BLE001 - no battery reading is just "--"
                snap["battery"] = None
        self.snap = snap
        return snap

    # ---------- sending ----------

    def key(self, kind: str) -> str | None:
        if kind == "clock":
            return "clock"
        if kind == "foxclock":
            clock = self._api._library.settings.get("clock") or {}
            data = self.clock_weather(clock)
            return (self._clock_time().strftime("%Y%m%d%H%M") + str(sorted(clock.items()))
                    + str(self._api._library.settings.get("language"))
                    + (f":{data['fetched']}" if data else "") + str(self._weather_look())
                    + f":{self.music_on()}:{bool(self.game)}")
        if kind == "weather":
            data = self.current_weather()
            return f"{data['fetched']}:{data['temp']}:{data['kind']}:{self._weather_look()}:{self.music_on()}:" \
                   f"{bool(self.game)}:{moon.key(self.tonight())}" \
                if data else None
        if kind == "pet":
            return pet.key(self.pet_options(), self.pet_state())
        if kind == "gamer":
            options = self.gamer_options()
            if self.sent_key and self._clock() - self._gamer_sent_at < options["every"]:
                return self.sent_key  # too soon for another send
            return gamer.key(self.read_telemetry(), {**options, **self.gamer_limits()}, self.device(), self.music_on())
        if kind == "monitor":
            options = self.monitor_options()
            snap = self.monitor_snap()
            if self.sent_key and self.sent_key.startswith("monitor:") and \
                    self._clock() - self._monitor_sent_at < options["every"]:
                return self.sent_key  # too soon for another send
            return monitor.key(snap, list(self.monitor_history), options, self.gamer_limits()["fireAbove"])
        if kind == "spotify":
            return spotify.key(self.spotify_options())  # sent once: the stream does the rest
        if kind == "scene":
            return f"scene:{self.device()}:{self.music_on()}"
        if kind == "intro":
            return f"intro:{self.device()}"
        if kind == "birthday":
            options = self.birthday_options()
            return f"birthday:{options['name']}:{self._api._library.settings.get('language')}"
        if kind == "sound":
            options = self.sound_options()
            bpm, level = self.sound_groove()
            if self.sent_key and self.sent_key.startswith("sound:") and \
                    self._clock() - self._sound_sent_at < SOUND_RESEND_SECONDS and \
                    (level == 0) == (self.sent_key.split(":")[2] == "0"):
                return self.sent_key  # a new tempo or loudness waits; the music stopping or starting does not
            return f"sound:{round(bpm / 4) * 4 if level else 0}:{level}:{sorted(options.items())}"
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
            elif kind == "monitor":
                self._monitor_sent_at = self._clock()
            elif kind == "intro" and self._intro == 0:
                self._intro = self._clock() + INTRO_SECONDS  # it plays once, then the gamer screen takes over
                self._cycle_start = self._intro  # the FPS's first turn starts after it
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
        if kind == "spotify":
            self._start_stream()
            return
        if kind == "sound":
            self._sound_sent_at = self._clock()  # also when the page's Show button sends it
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
            when = self._today() if clock else self._clock_time()
            clock = clock or settings.get("clock") or {}
            name = characters.clean(clock.get("character"))
            frames, durations = live.fox_clock_frames(
                when, modes.parse_hex(clock.get("color"), (255, 122, 26)),
                bool(clock.get("hour24", True)), bool(clock.get("date", True)),
                month_first=settings.get("language") == "en", character=name,
                lang=settings.get("language") if settings.get("language") in ("en", "es") else "pt",
                scene=clock.get("scene", "classic"), extra=clock.get("extra"), react=bool(clock.get("react", True)),
                weather_data=self.clock_weather(clock), unit=self._weather_look()["unit"],
                mascot=self.gamer_mascot() if name == "mascot" else None, music=self.music_on(),
                game=bool(self.game), south=self.tonight()[1])
        elif kind == "weather":
            data = self.current_weather(force_error=True)
            look = self._weather_look()
            frames, durations = live.fox_weather_frames(
                data, look, self.gamer_mascot() if look["character"] == "mascot" else None, music=self.music_on(),
                game=bool(self.game), tonight=self.tonight())
        elif kind == "gamer":
            snap = self.snap if self.snap and time.time() - self.snap.get("at", 0) < 2 else self.read_telemetry()
            options, mascot = {**self.gamer_options(), **self.gamer_limits()}, self.gamer_mascot()
            device, music = self.device(), self.music_on()
            same = (gamer.key(snap, options, device, music), getattr(self, "_mascot_stamp", None), api._gamma(),
                    tuple(api._library.panel))
            cached = getattr(self, "_gamer_render", None)
            if cached and cached[0] == same:
                return cached[1]  # the page asks every 2 s; most of the time nothing on screen changed
            frames, durations = gamer.frames(snap, options, mascot, device, music)
            result = live.encode(frames, durations, tuple(api._library.panel), api._gamma())
            self._gamer_render = (same, result)
            return result
        elif kind == "sound":
            options = self.sound_options()
            mascot = self.gamer_mascot() if characters.MASCOT in (options["character"], options["friend"]) else None
            bpm, level = self.sound_groove()
            frames, durations = dance.rhythm_frames(options, bpm, level, mascot)
        elif kind == "monitor":
            snap = self.monitor_snap()
            frames, durations = monitor.frames(snap, list(self.monitor_history), self.monitor_options(),
                                               self.gamer_limits()["fireAbove"])
        elif kind == "spotify":
            frames, durations = spotify.frames(self.nowplaying.snapshot(), self.spotify_options(), self._clock(),
                                               settings.get("language"))
        elif kind == "scene":
            frames, durations = devices.scene_frames(self.device(), self.music_on())
        elif kind == "intro":
            frames, durations = devices.intro_frames(self.device())
        elif kind == "birthday":
            lang = settings.get("language")
            frames, durations = birthday.frames(self.birthday_options()["name"],
                                                lang if lang in ("en", "es") else "pt")
        else:
            raise ValueError(f"Tela ao vivo desconhecida: {kind}")
        return live.encode(frames, durations, tuple(api._library.panel), api._gamma())

    # ---------- sound ----------

    def sound_options(self) -> dict:
        return dance.clean(self._api._library.settings.get("sound"))

    def sound_snap(self) -> dict:
        """What the listener hears now (it starts listening, or keeps at it, with the saved source)."""
        options = self.sound_options()
        self.listener.start(options["source"], options["sensitivity"])
        return self.listener.snapshot()

    def sound_groove(self) -> tuple[float, int]:
        """The tempo and how loud it has been lately (0 quiet to 3 loud), for the dance loop."""
        snap = self.sound_snap()
        level = snap["level"]
        # quick to rise, slow to fall: one loud second is enough, a short break is not silence
        self._sound_level = level if level > self._sound_level else self._sound_level * 0.7 + level * 0.3
        return dance.tempo(snap["bpm"]), dance.energy(self._sound_level, snap["quiet"])

    def _streaming(self) -> str | None:
        """What the stream draws now: the Spotify screen, or nothing (it stops)."""
        device = self._api._device
        if device.state != "connected" or (getattr(device, "info", None) or {}).get("screenOn") is False \
                or self._stop.is_set() or self._party_until or self._stream_halt.is_set():
            return None
        up = (self.pinned, self.showing)
        if "spotify" in up:
            return "spotify"
        return None

    def _start_stream(self) -> None:
        if self._stream and self._stream.is_alive():
            if not self._stream_halt.is_set():
                return
            self._stream.join(timeout=2)
        self._stream_halt.clear()
        # the new thread takes over: an old one still waiting sees it is no longer the stream and ends, so two never
        # send at once
        self._stream = threading.Thread(target=self._run_stream, name="live-stream", daemon=True)
        self._stream.start()

    def stop_stream(self) -> None:
        """Stops the live stream and waits for the frame on its way, so a send of the user's goes next."""
        self._stream_halt.set()
        stream = self._stream
        if stream and stream.is_alive() and stream is not threading.current_thread():
            stream.join(timeout=2)

    def _run_stream(self) -> None:
        """The Spotify screen: draws a frame for right now and puts it on the display, a few a second, while it is
        up. Other sends wait for a frame to finish."""
        api = self._api
        device = api._device
        count, since = 0, time.monotonic()
        lut = [round(255 * (i / 255) ** api._gamma()) for i in range(256)]
        self._stream_halt.wait(STREAM_START)
        fps = SPOTIFY_FPS
        sent = 0  # frames sent in this stream
        look = None  # the song on the display
        logged = time.monotonic()
        me = threading.current_thread()
        while self._stream is me and (kind := self._streaming()):
            started, size, calm = time.monotonic(), 0, 0.0
            if not api._busy.acquire(blocking=False):
                time.sleep(0.05)
                continue
            try:
                if self._stream is not me or self._streaming() != kind:  # replaced, or the screen changed
                    continue
                song = self.nowplaying.snapshot()
                fps = SPOTIFY_FPS if song and song["playing"] else SPOTIFY_QUIET_FPS
                new = (song["title"], song["artist"], id(song.get("cover")), song["playing"]) if song else ()
                if new != look:
                    if look is not None and self._stream_halt.wait(CHANGE_REST[0]):
                        continue
                    look, calm = new, CHANGE_REST[1]
                frame = spotify.live_frame(song, self.spotify_options(), time.monotonic(), sent,
                                           api._library.settings.get("language"))
                frame = live.scale_frames([frame], tuple(api._library.panel))[0].point(lut * 3)
                buffer = io.BytesIO(live.stream_png(frame))  # no Paeth rows: the panel garbles them
                size = len(buffer.getvalue())
                started = time.monotonic()
                device.run(device.stream_frame(buffer.getvalue()), timeout=10)
                count += 1
                sent += 1
            except Exception:
                log.exception("live stream frame failed")
                time.sleep(1)
            finally:
                api._busy.release()
            elapsed = time.monotonic() - since
            if elapsed >= 2:
                self.stream_fps = round(count / elapsed, 1)
                count, since = 0, time.monotonic()
                if since - logged >= 30:
                    logged = since
                    log.info("live stream: %s at %s frames a second", kind, self.stream_fps)
            # waits on the halt, so a send of the user's does not wait out the 2 s between Spotify pictures
            took = time.monotonic() - started
            if took > 0.5:
                log.info("live stream: a picture of %s bytes took %.1f s", size, took)
            self._stream_halt.wait(max(calm, stream_wait(1 / fps, took)))
        if self._stream is me:
            self.stream_fps = 0.0

    # ---------- weather ----------

    def _weather_look(self) -> dict:
        return {**weather.DEFAULT_LOOK, **(self._chosen("weatherLook") or {})}

    def clock_weather(self, clock: dict) -> dict | None:
        """The weather the fox clock uses (to dress up, for the sky or for the temperature line), if it needs any."""
        wants = clock.get("react", True) or clock.get("scene") == "sky" or clock.get("extra") == "temp"
        if not wants:
            return None
        try:
            return self.current_weather()
        except Exception:  # offline: the clock goes on without it
            return None

    def refresh_weather(self, older_than: float = weather.FRESH_ON_OPEN_SECONDS) -> None:
        """Fetches the weather again in the background unless it is newer than older_than seconds: when the app
        opens or its window comes back, so what it shows is today's and not the last fetch's."""
        if not self._api._library.settings.get("weatherPlace"):
            return
        if self.weather and self._clock() - self.weather.get("fetched", 0) < older_than:
            return

        def fetch() -> None:
            self._weather_error_at = 0.0
            if self.weather:
                self.weather = {**self.weather, "fetched": 0}  # stale: the next call fetches
            try:
                self.current_weather()
            except Exception:
                log.exception("weather: could not fetch it again")
            self.sent_key = None  # a weather screen up is drawn again with it

        threading.Thread(target=fetch, daemon=True).start()

    def current_weather(self, force_error: bool = False) -> dict | None:
        place = self._api._library.settings.get("weatherPlace")
        if not place:
            if force_error:
                raise ValueError("Escolha o lugar do clima primeiro")
            return None
        now = self._clock()
        fresh = self.weather and self.weather.get("place") == place.get("name") \
            and now - self.weather["fetched"] < weather.max_age(self.weather, self._weather_look())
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
