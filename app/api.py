"""
The methods the web UI calls (window.pywebview.api.*). pywebview runs each call on its own thread and turns the
return value into a resolved promise, or an exception into a rejected one, so every method returns plain JSON.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import logging
import os
import sys
import io
import threading
import time
from pathlib import Path

from PIL import Image

from . import birthday, characters, convert, dance, desktop, devices, fullgif, gamer, live, models, modes, pet, remote, samples, scheduler, weather
from .device import DeviceError, DeviceService
from .library import SLOT_COUNT, SUPPORTED_EXTENSIONS, Library
from .paths import VERSION, downloads_dir
from .pictures import open_picture

log = logging.getLogger(__name__)


def _frames_source(frames_base64: list, durations: list, width, height) -> convert.Source:
    """Frames the UI drew (raw RGB, base64) as a Source the converter takes."""
    width, height = int(width), int(height)
    count = len(frames_base64 or [])
    if not count or count != len(durations or []) or count > convert.MAX_SOURCE_FRAMES:
        raise UserError("Animação inválida")
    frames = []
    for data in frames_base64:
        raw = base64.b64decode(data)
        if len(raw) != width * height * 3:
            raise UserError("Animação com tamanho inválido")
        frames.append(Image.frombytes("RGB", (width, height), raw).convert("RGBA"))
    return convert.Source(frames=frames, durations=[max(20, int(ms)) for ms in durations], width=width, height=height)


class UserError(Exception):
    """Shown to the user as is."""


def _friendly(func):
    """Turns known errors into a message the UI shows in a toast, and logs the rest."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (UserError, DeviceError, ValueError, KeyError) as error:
            message = error.args[0] if error.args else str(error)
            raise Exception(str(message)) from None
        except Exception:
            log.exception("%s failed", func.__name__)
            raise Exception("Algo deu errado. Os detalhes estão no log do app.") from None
    return wrapper


def _shares(func):
    """Marks a call that changes the library or the playlist: the other windows (the app and remote browsers) are
    told, so they show the change without a reload."""
    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        result = func(self, *args, **kwargs)
        self._share_changes()
        return result
    return wrapper


SHARE_DELAY = 0.4  # seconds; a slider drag saves many times, the others hear once


class Api:
    def __init__(self, library: Library, device_factory=DeviceService):
        self._library = library
        self._window = None
        self._busy = threading.Lock()
        self._device = device_factory(self._emit)
        self._fetch = weather.http_json
        self._live = scheduler.LiveScheduler(self)
        self._resume_memo: tuple[float, object] = (0.0, None)
        self._desktop = None  # (WindowKeeper, Tray) when running as the real app
        self._headless = False  # the windowless core of the Decky plugin
        self._dark_by_monitor = False  # the app turned the display off because the system turned the monitor off
        self._monitor_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._wake_link: tuple[str | None, str | None] | None = None  # the display to connect again after sleeping
        self._shut = False
        self._events = remote.EventHub()  # browsers of the remote listen here
        self._remote: remote.RemoteServer | None = None  # set by main when running as the real app
        self._share_lock = threading.Lock()
        self._share_timer: threading.Timer | None = None
        self._share_origins: set[str] = set()

    # ---------- infrastructure (not exposed: underscore) ----------

    def _attach(self, window) -> None:
        self._window = window

    def _share_changes(self) -> None:
        origin = remote.caller() or "app"
        with self._share_lock:
            self._share_origins.add(origin)
            if self._share_timer is None:
                self._share_timer = threading.Timer(SHARE_DELAY, self._send_shared)
                self._share_timer.daemon = True
                self._share_timer.start()

    def _send_shared(self) -> None:
        with self._share_lock:
            origins, self._share_origins, self._share_timer = self._share_origins, set(), None
        try:
            # one origin: that window already shows the change and skips it; several: everyone refreshes
            origin = next(iter(origins)) if len(origins) == 1 else None
            self._emit("shared", {"origin": origin, "items": self.list_items(), "playlist": self._library.playlist})
        except Exception:
            log.exception("could not share the library change")

    def _emit(self, kind: str, payload: dict) -> None:
        self._events.publish(kind, payload)
        window = self._window
        if window is None:
            return
        try:
            window.evaluate_js(f"window.kp && window.kp.onEvent({json.dumps(kind)}, {json.dumps(payload)})")
        except Exception as error:
            log.debug("emit failed: %s", error)

    def _on_loaded(self) -> None:
        if not self._library.items():
            for filename, build in samples.STARTERS:
                try:
                    self._library.import_bytes(filename, build())
                except Exception:
                    log.exception("could not add the starter %s", filename)
            self._emit("library", {"items": self.list_items()})
        settings = self._library.settings
        if settings.get("autoConnect") and settings.get("deviceAddress"):
            threading.Thread(target=self._auto_connect, daemon=True).start()
        self._live.start()
        self._live.refresh_weather(0)  # fetched as the app opens, before any screen asks for it

    def _auto_connect(self) -> None:
        settings = self._library.settings
        try:
            self._connect(settings["deviceAddress"], settings.get("deviceName"))
        except Exception as error:
            self._emit("toast", {"kind": "info", "text": f"{settings.get('deviceName') or 'A tela'} não respondeu "
                                                          f"ao abrir o app. Ligue a tela e clique em Conectar."})
            log.info("auto connect failed: %s", error)

    def _shutdown(self) -> None:
        """Lets everything go before the process ends. Called from the window's closed event and again by main once
        the window loop returns: the second call waits for the first one to finish."""
        with self._shutdown_lock:
            if self._shut:
                return
            self._shut = True
            if self._remote is not None:
                self._remote.stop()
            self._live.stop()
            self._device.shutdown()

    def _sleep_changed(self, asleep: bool) -> None:
        """The system is about to sleep (the Deck's power button) or woke up. Before sleeping the display goes dark, as
        with the monitor, and the Bluetooth link is let go, so a phone or a PC can take the display meanwhile; after
        waking the app connects again and lights the display it darkened."""
        device = self._device
        if asleep:
            linked = device.state in ("connected", "reconnecting")
            self._monitor_changed(False)
            if linked:
                settings = self._library.settings
                self._wake_link = (settings.get("deviceAddress"), settings.get("deviceName"))
                try:
                    device.run(device.disconnect(patience=2), timeout=3)
                except Exception as error:
                    log.warning("sleep: could not let the link go (%s)", error or type(error).__name__)
                log.info("sleep: display dark, Bluetooth link let go")
            return
        self._live.refresh_weather()  # hours may have gone by
        link, self._wake_link = self._wake_link, None
        if not link or not link[0]:
            return

        def wake() -> None:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and device.state != "connected":
                if self._shut:
                    return
                try:
                    self._connect(*link)
                except Exception as error:  # the radio is still waking, or another device took the display
                    log.info("woke up: connecting again failed (%s)", error)
                    time.sleep(3)
            if device.state != "connected":
                log.info("woke up: the display did not come back")
                return
            self._monitor_changed(True)

        threading.Thread(target=wake, name="wake", daemon=True).start()

    def _connect(self, address: str, name: str | None) -> dict:
        snapshot = self._device.run(self._device.connect(address, name), timeout=40)
        settings = self._library.settings
        settings["deviceAddress"], settings["deviceName"] = address, name or settings.get("deviceName")
        info = snapshot.get("info") or {}
        panel = [info.get("width") or 32, info.get("height") or 32]
        panel_changed = panel != list(self._library.panel)
        settings["panel"] = panel
        self._library.save_settings()
        if panel_changed:
            self._emit("panel", {"panel": panel})
        return snapshot

    def _item_summary(self, meta: dict) -> dict:
        return {
            "id": meta["id"],
            "name": meta["name"],
            "original": meta.get("original"),
            "created": meta.get("created"),
            "sourceSize": meta.get("sourceSize"),
            "sourceFrames": meta.get("sourceFrames"),
            "params": meta["params"],
        }

    def _known_slots(self) -> dict:
        address = self._device.address or ""
        return self._library.device_slots.setdefault(address, {})

    # ---------- state ----------

    @_friendly
    def get_state(self) -> dict:
        library = self._library
        return {
            "items": self.list_items(),
            "playlist": library.playlist,
            "settings": library.settings,
            "panel": list(library.panel),
            "device": self._device.snapshot(),
            "slotCount": SLOT_COUNT,
            "deviceSlots": self._known_slots() if self._device.address else {},
            "defaults": convert.DEFAULT_PARAMS,
            "live": self._live.state(),
            "app": self._app_info(),
        }

    _DIALOG_WORDS = {
        "pt-BR": {"images": "GIFs e imagens", "all": "Todos os arquivos"},
        "en": {"images": "GIFs and images", "all": "All files"},
        "es": {"images": "GIFs e imágenes", "all": "Todos los archivos"},
    }

    def _words(self, key: str) -> str:
        words = self._DIALOG_WORDS.get(self._library.settings.get("language"), self._DIALOG_WORDS["pt-BR"])
        return words[key]

    def _app_info(self) -> dict:
        return {
            "version": VERSION,
            "autostart": desktop.autostart_enabled(),
            "canAutostart": desktop.autostart_command() is not None,
            "platform": "windows" if sys.platform == "win32" else "linux" if sys.platform.startswith("linux")
            else sys.platform,
            "dataFolder": str(self._library.root),
            "headless": self._headless,
            "wayland": desktop.on_wayland(),
        }

    @_friendly
    def quick_state(self) -> dict:
        """The little the Decky panel shows, small enough to ask for every few seconds."""
        settings = self._library.settings
        server = self._remote
        return {
            "device": self._device.snapshot(),
            "saved": {"address": settings.get("deviceAddress"), "name": settings.get("deviceName")},
            "brightness": settings.get("brightness"),  # the last one chosen: the display does not tell
            "weatherPlace": (settings.get("weatherPlace") or {}).get("name"),
            "language": settings.get("language", "pt-BR"),
            "gamer": self._live.gamer_options(),
            "machine": self._live.device(),
            "live": self._live.state(),
            "playlist": sum(1 for entry in self._library.playlist if entry and entry.get("item")),
            "playlistLive": sum(1 for entry in self._library.playlist if entry and entry.get("live")),  # it plays too
            "remote": server.info(qr=False) if server is not None else None,
            "version": VERSION,
        }

    @_friendly
    def list_items(self) -> list[dict]:
        return [self._item_summary(meta) for meta in self._library.items()]

    @_friendly
    def set_setting(self, key: str, value):
        allowed = {"autoConnect": bool, "ledStyle": str, "ledCorrection": bool, "language": str,
                   "startHidden": bool, "minimizeToTray": bool, "closeToTray": bool, "followMonitor": bool,
                   "screenContrast": float, "screenSaturation": float, "ledGamma": float}
        if key not in allowed:
            raise UserError(f"Configuração desconhecida: {key}")
        value = allowed[key](value)
        if key in ("screenContrast", "screenSaturation"):
            value = round(min(2.0, max(0.0, value)), 2)
        if key == "ledGamma":
            value = round(min(3.0, max(1.2, value)), 2)
        if key == "language":
            if value not in desktop.LANGUAGES:
                raise UserError(f"Idioma desconhecido: {value}")
            if self._desktop:
                self._desktop[1].set_language(value)
        self._library.settings[key] = value
        self._library.save_settings()
        return self._library.settings

    @_friendly
    def set_autostart(self, enabled: bool) -> dict:
        try:
            desktop.set_autostart(bool(enabled))
        except (RuntimeError, OSError) as error:
            raise UserError(str(error)) from error
        return self._app_info()

    @_friendly
    def open_data_folder(self) -> None:
        desktop.open_folder(self._library.root)

    # ---------- browser remote (managed from the app window only) ----------

    def _remote_server(self) -> remote.RemoteServer:
        if self._remote is None:
            raise UserError("O controle pelo navegador só funciona no app")
        return self._remote

    @_friendly
    def remote_info(self) -> dict:
        return self._remote_server().info()

    @_friendly
    def set_remote(self, enabled: bool) -> dict:
        server = self._remote_server()
        server.config.enabled = bool(enabled)
        server.config.save()
        if not server.apply():
            server.config.enabled = False
            server.config.save()
            raise UserError(f"Não consegui abrir a porta {server.config.port} ({server.error})")
        return server.info()

    @_friendly
    def new_remote_code(self) -> dict:
        server = self._remote_server()
        server.config.renew_code()
        server.drop_clients()
        return server.info()

    def quit_app(self) -> None:
        if self._desktop:
            self._desktop[0].quit()
        elif self._window is not None:
            self._window.destroy()

    # ---------- library ----------

    @_shares
    @_friendly
    def import_files(self) -> list[dict]:
        import webview
        patterns = ";".join(f"*{ext}" for ext in SUPPORTED_EXTENSIONS)
        paths = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=True,
            file_types=(f"{self._words('images')} ({patterns})", f"{self._words('all')} (*.*)"))
        return self._import_paths(paths or [])

    def _import_paths(self, paths) -> list[dict]:
        imported, errors = [], []
        for path in paths:
            try:
                imported.append(self._item_summary(self._library.import_file(path)))
            except Exception as error:
                errors.append(f"{os.path.basename(path)}: {error}")
        if errors:
            self._emit("toast", {"kind": "error", "text": " · ".join(errors)})
        return imported

    @_friendly
    def models(self) -> list[dict]:
        """The Models gallery: every ready-made animation with a little preview."""
        return [{**m, "preview": models.preview(m["id"])} for m in models.catalog()]

    @_shares
    @_friendly
    def add_model(self, model_id: str) -> dict:
        """Puts a ready-made animation in the library, as a GIF named after it."""
        try:
            data = models.gif(model_id)
        except KeyError:
            raise UserError("Modelo desconhecido") from None
        return self._item_summary(self._library.import_bytes(f"{models.name_of(model_id)}.gif", data))

    @_shares
    @_friendly
    def import_data(self, filename: str, data_base64: str) -> dict:
        data = base64.b64decode(data_base64.split(",", 1)[-1])
        return self._item_summary(self._library.import_bytes(filename, data))

    @_friendly
    def preview(self, item_id: str) -> dict:
        preview, _ = self._library.output(item_id)
        return preview

    @_friendly
    def render(self, item_id: str, params: dict) -> dict:
        return self._library.render(item_id, params).to_preview()

    @_friendly
    def source_info(self, item_id: str) -> dict:
        return self._library.source_info(item_id)

    @_friendly
    def subject_frame(self, item_id: str) -> dict | None:
        """Zoom and pan that frame the drawing, or None when there is nothing to frame."""
        return self._library.subject_frame(item_id)

    @_shares
    @_friendly
    def save_params(self, item_id: str, params: dict) -> dict:
        meta = self._library.set_params(item_id, params)
        return self._item_summary(meta)

    @_shares
    @_friendly
    def rename_item(self, item_id: str, name: str) -> dict:
        return self._item_summary(self._library.rename(item_id, name))

    @_shares
    @_friendly
    def duplicate_item(self, item_id: str) -> dict:
        return self._item_summary(self._library.duplicate(item_id))

    @_shares
    @_friendly
    def delete_item(self, item_id: str) -> dict:
        self._library.delete(item_id)
        return {"playlist": self._library.playlist}

    def _export_gif(self, item_id: str, scale) -> tuple[str, bytes]:
        scale = 1 if int(scale) < 2 else min(32, int(scale))
        meta = self._library.get(item_id)
        rendered = self._library.render(item_id)
        # exports are for monitors, so they get the colors of the preview, without the LED correction
        data = convert.upscale_gif(rendered, scale)
        suffix = "" if scale == 1 else f" x{scale}"
        name = f"{meta['name']} {rendered.width}x{rendered.height}{suffix}.gif"
        return "".join(ch for ch in name if ch not in '<>:"/\\|?*'), data

    @_friendly
    def export_data(self, item_id: str, scale: int = 1) -> dict:
        """The exported GIF itself, for the browser remote to download."""
        name, data = self._export_gif(item_id, scale)
        return {"name": name, "data": base64.b64encode(data).decode()}

    @_friendly
    def export_item(self, item_id: str, scale: int = 1) -> str | None:
        import webview
        name, data = self._export_gif(item_id, scale)
        target = self._window.create_file_dialog(
            webview.FileDialog.SAVE, directory=str(downloads_dir()), save_filename=name,
            file_types=("GIF (*.gif)",))
        if not target:
            return None
        path = target if isinstance(target, str) else target[0]
        if not path.lower().endswith(".gif"):
            path += ".gif"
        Path(path).write_bytes(data)
        return path

    # ---------- playlist ----------

    @_shares
    @_friendly
    def set_playlist(self, slots: list) -> list:
        clean = self._library.set_playlist(slots)
        self._live.playlist_changed()
        return clean

    # ---------- device ----------

    @_friendly
    def scan(self) -> list[dict]:
        return self._device.run(self._device.scan(), timeout=30)

    @_friendly
    def connect(self, address: str, name: str | None = None) -> dict:
        return self._connect(address, name)

    @_friendly
    def disconnect(self) -> dict:
        return self._device.run(self._device.disconnect(), timeout=20)

    @_friendly
    def forget_device(self) -> dict:
        snapshot = self._device.run(self._device.disconnect(), timeout=20)
        settings = self._library.settings
        settings["deviceAddress"] = settings["deviceName"] = None
        self._library.save_settings()
        return snapshot

    @_friendly
    def set_brightness(self, percent: int) -> int:
        percent = min(100, max(5, int(percent)))
        self._device.run(self._device.set_brightness(percent), timeout=15)
        self._library.settings["brightness"] = percent
        self._library.save_settings()
        return percent

    @_friendly
    def set_power(self, on: bool) -> bool:
        # the live stream stops first and other sends wait: a frame on its way would light the display again
        busy = self._take_busy()
        try:
            self._device.run(self._device.set_power(bool(on)), timeout=15)
        finally:
            if busy:
                self._busy.release()
        self._live.sent_key = None  # back on, what was up is drawn again
        self._dark_by_monitor = False  # the user decided: the monitor no longer turns it back on
        return bool(on)

    def _monitor_changed(self, on: bool) -> None:
        """The system turned the monitor off or on: the display follows, if the user wants it.

        Only a display the app darkened is lit again, so one the user turned off stays off."""
        with self._monitor_lock:
            device = self._device
            if not self._library.settings.get("followMonitor", True) or device.state != "connected":
                return
            screen_on = (getattr(device, "info", None) or {}).get("screenOn") is not False
            try:
                if not on and screen_on:
                    # the live sound stream stops first and other sends wait: a frame on its way would light it again
                    busy = self._take_busy()
                    try:
                        device.run(device.set_power(False), timeout=15)
                    finally:
                        if busy:
                            self._busy.release()
                    self._dark_by_monitor = True
                    log.info("monitor off: display turned off")
                elif on and self._dark_by_monitor:
                    device.run(device.set_power(True), timeout=15)
                    self._dark_by_monitor = False
                    log.info("monitor on: display turned on")
            except Exception as error:
                log.warning("could not follow the monitor: %s", error)

    @_friendly
    def set_flip(self, flipped: bool) -> bool:
        self._device.run(self._device.set_flip(bool(flipped)), timeout=15)
        self._library.settings["flipped"] = bool(flipped)
        self._library.save_settings()
        return bool(flipped)

    @_friendly
    def sync_time(self) -> bool:
        self._device.run(self._device.sync_time(), timeout=15)
        return True

    @_friendly
    def show_now(self, item_id: str) -> dict:
        if not self._take_busy():
            raise UserError("Já tem um envio em andamento")
        try:
            _, gif = self._library.output(item_id)
            name = self._library.get(item_id)["name"]

            def progress(done: int, total: int) -> None:
                self._emit("progress", {"label": f"Enviando {name}", "done": done, "total": total})

            seconds = self._device.run(self._device.upload(gif, None, progress=progress), timeout=600)
            self._emit("progress", {"label": "", "done": 1, "total": 1, "finished": True})
            self._live.took_over()
            return {"seconds": round(seconds, 1), "bytes": len(gif), "paused": True}
        finally:
            self._busy.release()

    @_friendly
    def sync_playlist(self, force: bool = False, wipe_empty: bool = False) -> dict:
        """Writes the playlist into the device's slots, skipping what is known to be there already.

        An empty playlist would erase every slot, so it is refused unless the caller confirmed it (wipe_empty). One
        with only live screens has nothing to write: it just plays again, and the GIFs on the device stay there.
        """
        if not wipe_empty and not any(entry and entry.get("item") for entry in self._library.playlist):
            if not any(entry and entry.get("live") for entry in self._library.playlist):
                raise UserError("A playlist não tem GIFs. Enviar apagaria os GIFs guardados na tela.")
            return self._play_live_only()
        if not self._take_busy():
            raise UserError("Já tem um envio em andamento")
        try:
            result = self._sync_playlist(bool(force))
        finally:
            self._busy.release()
        self._resume_memo = (0.0, None)
        self._live.resumed()
        return result

    def _play_live_only(self) -> dict:
        if self._device.state != "connected":
            raise UserError("Conecte a tela primeiro")
        live = self._live._live_steps()
        if not live:
            raise UserError("Escolha o lugar do clima primeiro")
        if not self._take_busy():
            raise UserError("Já tem um envio em andamento")
        self._busy.release()
        self._live.resumed()
        return {"sent": 0, "cleared": 0, "bytes": 0, "items": 0, "live": len(live),
                "deviceSlots": self._known_slots()}

    def _sync_playlist(self, force: bool) -> dict:
        if self._device.state != "connected":
            raise UserError("Conecte a tela primeiro")
        library, known = self._library, self._known_slots()
        wanted = self._wanted()

        to_clear = [slot for slot in range(SLOT_COUNT)
                    if slot not in wanted and (force or known.get(str(slot), "unknown") is not None)]
        to_send = [slot for slot in sorted(wanted) if force or known.get(str(slot)) != wanted[slot][3]]

        if to_clear:
            self._emit("progress", {"label": "Limpando slots vazios", "done": 0, "total": 1})
            self._device.run(self._device.clear_slots(to_clear), timeout=30)
            for slot in to_clear:
                known[str(slot)] = None
            library.save_device_slots()

        sent_bytes = 0
        for position, slot in enumerate(to_send, start=1):
            item_id, gif, seconds, fingerprint = wanted[slot]
            name = library.get(item_id)["name"]
            label = f"Slot {slot + 1}: {name} ({position} de {len(to_send)})"

            def progress(done: int, total: int, label=label) -> None:
                self._emit("progress", {"label": label, "done": done, "total": total, "slot": slot})

            known.pop(str(slot), None)  # unknown while it is written, in case the upload fails
            self._device.run(self._device.upload(gif, slot, seconds, progress=progress), timeout=600)
            known[str(slot)] = fingerprint
            library.save_device_slots()
            sent_bytes += len(gif)
            self._emit("slots", {"deviceSlots": known})

        if wanted and not to_send:
            # nothing new: writing the first item again (the device skips the transfer) ends a "show now" pause
            first = min(wanted)
            self._device.run(self._device.upload(wanted[first][1], first, wanted[first][2]), timeout=120)

        self._emit("progress", {"label": "", "done": 1, "total": 1, "finished": True})
        self._emit("slots", {"deviceSlots": known})
        live = sum(1 for entry in library.playlist if entry and entry.get("live"))
        return {"sent": len(to_send), "cleared": len(to_clear), "bytes": sent_bytes, "items": len(wanted),
                "live": live, "deviceSlots": known}

    def _wanted(self) -> dict[int, tuple[str, bytes, int, str]]:
        wanted = {}
        for slot, entry in enumerate(self._library.playlist):
            if entry and entry.get("item"):
                _, gif = self._library.output(entry["item"])
                seconds = self._library.loop_time(entry)  # plays follow the animation if it was edited since
                fingerprint = f"{hashlib.sha1(gif).hexdigest()}:{seconds}"
                wanted[slot] = (entry["item"], gif, seconds, fingerprint)
        return wanted

    def _resume_target(self):
        """The first slot the device holds as the playlist says (writing it again resumes the cycle), or None."""
        stamp, cached = self._resume_memo
        if time.monotonic() - stamp < 5:
            return cached
        known = self._known_slots()
        target = None
        for slot, (_, gif, seconds, fingerprint) in sorted(self._wanted().items()):
            if known.get(str(slot)) == fingerprint:
                target = (slot, gif, seconds)
                break
        self._resume_memo = (time.monotonic(), target)
        return target

    def _resume_cycle(self, slot: int | None = None) -> bool:
        """Writes a slot the device already holds (it skips the transfer), which plays it and resumes the cycle.

        Without a slot it is the first one the device holds as the playlist says."""
        if slot is None:
            target = self._resume_target()
        else:
            wanted = self._wanted().get(slot)
            synced = wanted and self._known_slots().get(str(slot)) == wanted[3]
            target = (slot, wanted[1], wanted[2]) if synced else None
        if target is None or not self._busy.acquire(blocking=False):
            return False
        try:
            slot, gif, seconds = target
            self._device.run(self._device.upload(gif, slot, seconds), timeout=120)
            return True
        finally:
            self._busy.release()

    def _synced_slots(self) -> set[int]:
        """Playlist positions whose GIF the device holds as the playlist says."""
        known = self._known_slots()
        return {slot for slot, wanted in self._wanted().items() if known.get(str(slot)) == wanted[3]}

    # ---------- built-in modes ----------

    def _gamma(self) -> float:
        return self._library.led_gamma()

    def _remember(self, key: str, value) -> None:
        self._library.settings[key] = value
        self._library.save_settings()

    def _take_busy(self) -> bool:
        """A send of the user's: the live sound stream stops first, then it waits a little for any send under way."""
        self._live.stop_stream()
        return self._busy.acquire(timeout=3)

    def _run(self, action, timeout: float = 20, takeover: bool = True):
        if not self._take_busy():
            raise UserError("Espere o envio terminar")
        try:
            result = self._device.run(self._device.command(action), timeout=timeout)
            if takeover:
                self._live.took_over()
        finally:
            self._busy.release()
        return result

    @staticmethod
    def _hex(rgb) -> str:
        return "#%02x%02x%02x" % tuple(rgb)

    @_friendly
    def mode_info(self) -> dict:
        return {"fonts": modes.fonts(), "maxText": modes.MAX_TEXT}

    @_friendly
    def show_clock(self, options: dict) -> bool:
        style = min(modes.CLOCK_STYLES - 1, max(0, int(options.get("style", 0))))
        color = modes.parse_hex(options.get("color"), (255, 255, 255))
        clean = {"style": style, "date": bool(options.get("date", True)), "hour24": bool(options.get("hour24", True)),
                 "color": self._hex(color), "fox": False}
        gamma = self._gamma()

        async def action(client):
            await client.common.get_device_info()  # sets the device clock to the PC's time
            await client.clock.show(style=style, show_date=clean["date"], hour24=clean["hour24"],
                                    color=modes.led_color(color, gamma))

        self._run(action)
        self._remember("clock", {**(self._library.settings.get("clock") or {}), **clean})  # keeps the fox clock's look
        return True

    @_friendly
    def text_preview(self, options: dict) -> dict:
        return modes.text_preview(options.get("text"), options.get("font"), self._library.panel)

    @_friendly
    def show_text(self, options: dict) -> bool:
        text = modes.clean_text(options.get("text"))
        font = options.get("font") or None
        path = modes.font_path(font)
        mode = min(modes.TEXT_MODES - 1, max(0, int(options.get("mode", 1))))
        speed = min(100, max(5, int(options.get("speed", 80))))
        color_mode = min(modes.TEXT_COLOR_MODES - 1, max(0, int(options.get("colorMode", 1))))
        color = modes.parse_hex(options.get("color"), (255, 255, 255))
        background = options.get("background")
        bg = modes.parse_hex(background, None) if background else None
        gamma = self._gamma()

        async def action(client):
            await client.text.show_text(
                text, font_size=modes.font_size(font) if font else 16, font_path=path, text_mode=mode, speed=speed,
                text_color_mode=color_mode, text_color=modes.led_color(color, gamma),
                text_bg_color=modes.led_color(bg, gamma) if bg else None)

        self._run(action, timeout=30)
        self._remember("text", {"text": text, "font": font, "mode": mode, "speed": speed, "colorMode": color_mode,
                                "color": self._hex(color), "background": self._hex(bg) if bg else None})
        return True

    @_friendly
    def show_effect(self, options: dict, frames_base64: list, durations: list, width: int, height: int) -> dict:
        """Shows the effect the page draws, as a GIF: the device's own effects look nothing like the preview."""
        style = min(modes.EFFECT_STYLES - 1, max(0, int(options.get("style", 0))))
        colors = [modes.parse_hex(c) for c in (options.get("colors") or [])][:7]
        if len(colors) < 2:
            raise UserError("Escolha pelo menos 2 cores")
        result = self._show_frames(frames_base64, durations, width, height)
        self._remember("effect", {"style": style, "colors": [self._hex(c) for c in colors]})
        return result

    @_friendly
    def show_animation(self, frames_base64: list, durations: list, width: int, height: int) -> dict:
        """Shows the animation drawn on the drawing page."""
        return self._show_frames(frames_base64, durations, width, height)

    def _show_frames(self, frames_base64: list, durations: list, width: int, height: int) -> dict:
        source = _frames_source(frames_base64, durations, width, height)
        rendered = convert.render(source, self._library.panel,
                                  self._library.effective({"resample": "pixel", "colors": "auto"}))
        if self._device.state != "connected":
            raise UserError("Conecte a tela primeiro")
        if not self._take_busy():
            raise UserError("Já tem um envio em andamento")
        try:
            seconds = self._device.run(self._device.upload(rendered.gif, None), timeout=180)
            self._live.took_over()
        finally:
            self._busy.release()
        return {"seconds": round(seconds, 1), "bytes": len(rendered.gif)}

    @_friendly
    def show_color(self, color: str) -> bool:
        rgb = modes.parse_hex(color)
        gamma = self._gamma()
        self._run(lambda client: client.color.show_color(modes.led_color(rgb, gamma)))
        self._remember("lamp", self._hex(rgb))
        return True

    @_friendly
    def timer(self, action: str, minutes: int = 0, seconds: int = 0) -> bool:
        minutes = min(99, max(0, int(minutes)))
        seconds = min(59, max(0, int(seconds)))
        if action == "start":
            if not minutes and not seconds:
                raise UserError("Escolha um tempo maior que zero")
            self._run(lambda client: client.countdown.start(minutes, seconds))
        elif action in ("pause", "restart", "stop"):
            self._run(lambda client: getattr(client.countdown, action)())
        else:
            raise UserError("Ação desconhecida")
        return True

    @_friendly
    def stopwatch(self, action: str) -> bool:
        calls = {"start": "start_from_zero", "pause": "pause", "resume": "resume", "reset": "reset"}
        if action not in calls:
            raise UserError("Ação desconhecida")
        self._run(lambda client: getattr(client.chronograph, calls[action])())
        return True

    @_friendly
    def scoreboard(self, left: int, right: int) -> list:
        left, right = min(999, max(0, int(left))), min(999, max(0, int(right)))
        self._run(lambda client: client.scoreboard.show(left, right))
        return [left, right]

    @_friendly
    def microphone(self, scene: int, sensitivity: int = 50) -> bool:
        scene = min(modes.MIC_SCENES, max(1, int(scene)))
        sensitivity = min(100, max(0, int(sensitivity)))
        self._run(lambda client: client.music_sync.set_mic_type(scene, sensitivity))
        return True

    @_friendly
    def set_eco(self, options: dict) -> dict:
        start = modes.parse_time(options.get("start", "22:00"))
        end = modes.parse_time(options.get("end", "07:00"))
        brightness = min(100, max(5, int(options.get("brightness", 10))))
        enabled = bool(options.get("enabled"))
        self._run(lambda client: client.eco.set_mode(enabled=enabled, start_hour=start[0], start_minute=start[1],
                                                     end_hour=end[0], end_minute=end[1], eco_brightness=brightness),
                  takeover=False)
        clean = {"enabled": enabled, "start": "%02d:%02d" % start, "end": "%02d:%02d" % end, "brightness": brightness}
        self._remember("eco", clean)
        return clean

    @_friendly
    def show_drawing(self, rgb_base64: str, width: int, height: int) -> dict:
        if not self._take_busy():
            raise UserError("Já tem um envio em andamento")
        try:
            gif = modes.drawing_gif(base64.b64decode(rgb_base64), int(width), int(height), self._gamma())
            seconds = self._device.run(self._device.upload(gif, None), timeout=120)
            self._live.took_over()
            return {"seconds": round(seconds, 1)}
        finally:
            self._busy.release()

    @_shares
    @_friendly
    def save_drawing(self, name: str, rgb_base64: str, width: int, height: int) -> dict:
        png = modes.drawing_png(base64.b64decode(rgb_base64), int(width), int(height))
        name = " ".join(str(name or "").split())[:40] or "Desenho"
        meta = self._library.import_bytes(f"{name}.png", png)
        meta = self._library.set_params(meta["id"], {**meta["params"], "resample": "pixel"})
        return self._item_summary(meta)

    @_shares
    @_friendly
    def save_animation(self, name: str, frames_base64: list, durations: list, width: int, height: int) -> dict:
        """Stores frames drawn by the UI (text, effect, lamp) as a GIF item, so it can go into the playlist."""
        source = _frames_source(frames_base64, durations, width, height)
        data = fullgif.animation([frame.convert("RGB") for frame in source.frames], source.durations)
        name = " ".join(str(name or "").split())[:40] or "Animação"
        meta = self._library.import_bytes(f"{name}.gif", data)
        self._library.rename(meta["id"], name)  # the file name loses dashes and colons on the way in
        meta = self._library.set_params(meta["id"], {**meta["params"], "resample": "pixel", "colors": "auto"})
        return self._item_summary(meta)

    # ---------- live screens ----------

    @_friendly
    def set_clock(self, options: dict) -> dict:
        """Saves the clock page's choice, which the clock in the playlist shows."""
        clean = self._clean_clock(options, fox=bool(options.get("fox")))
        self._remember("clock", clean)
        self._live.sent_key = None
        return clean

    def _clean_clock(self, options: dict, fox: bool) -> dict:
        previous = self._library.settings.get("clock") or {}
        style = int(options.get("style", 0))
        if not 0 <= style < modes.CLOCK_STYLES:
            style = int(previous.get("style", 0))
        date = bool(options.get("date", True))
        extra = options.get("extra", previous.get("extra"))
        if extra not in live.CLOCK_EXTRAS:
            extra = "date" if date else "none"
        scene = options.get("scene", previous.get("scene"))
        return {"style": style, "date": date, "hour24": bool(options.get("hour24", True)),
                "color": self._hex(modes.parse_hex(options.get("color"), (255, 122, 26))), "fox": fox,
                "character": characters.clean(options.get("character", previous.get("character"))),
                "scene": scene if scene in live.CLOCK_SCENES else "classic", "extra": extra,
                "react": bool(options.get("react", previous.get("react", True)))}

    @_friendly
    def characters(self) -> list[dict]:
        """The characters the fox screens can use, with thumbnails; the user's mascot last when there is one."""
        return characters.catalog(self._live.gamer_mascot(), self._library.settings.get("pets"))

    @_friendly
    def pet_options(self) -> dict:
        """The pet page's choices as they are (with the default routine when none was saved)."""
        return pet.clean(self._library.settings.get("pet"))

    @_friendly
    def set_pet(self, options: dict) -> dict:
        """The pet page's choices: character, look, what drives the mood (automatic, routine, hour, weather or a
        mood), the routine's rules, background, and whether it dresses for the weather, plays along with games and
        has surprises."""
        clean = pet.clean({**pet.clean(self._library.settings.get("pet")), **(options or {})})
        self._remember("pet", clean)
        self._live.sent_key = None
        return clean

    @_friendly
    def generate_pet(self) -> dict:
        """A brand new original pet. It joins the list (the newest first, 16 at most) and every page can use it."""
        name = f"g{characters.new_seed()}"
        pets = [p for p in (self._library.settings.get("pets") or []) if characters.GENERATED.match(str(p))]
        self._remember("pets", [name] + pets[:15])
        return next(c for c in characters.catalog(None, [name]) if c["id"] == name)

    @_friendly
    def forget_pet(self, name: str) -> dict:
        """Takes a generated pet off the list; the screens that used it go back to the fox."""
        pets = [p for p in (self._library.settings.get("pets") or []) if p != name]
        self._remember("pets", pets)
        settings = self._library.settings
        for key in ("pet", "clock", "weatherLook"):
            if (settings.get(key) or {}).get("character") == name:
                settings[key] = {**settings[key], "character": "fox"}
        self._library.save_settings()
        self._live.sent_key = None
        return {"pets": pets, "pet": settings.get("pet"), "clock": settings.get("clock"),
                "weatherLook": settings.get("weatherLook")}

    @_friendly
    def set_weather_look(self, options: dict) -> dict:
        """How the weather screen looks: character, layout, unit and whether the character reacts, and how often the
        weather is fetched again (minutes)."""
        clean = self._clean_look(options)
        self._remember("weatherLook", clean)
        self._live.sent_key = None  # the weather screen, if up, is drawn again with the new look
        return clean

    def _clean_look(self, options: dict | None) -> dict:
        previous = {**weather.DEFAULT_LOOK, **(self._library.settings.get("weatherLook") or {})}
        merged = {**previous, **(options or {})}
        return {"character": characters.clean(merged.get("character")),
                "layout": merged.get("layout") if merged.get("layout") in weather.LAYOUTS else "scene",
                "unit": "F" if merged.get("unit") == "F" else "C", "react": bool(merged.get("react", True)),
                "refresh": weather.refresh_minutes(merged.get("refresh"))}

    @_friendly
    def live_preview(self, kind: str, options: dict | None = None) -> dict:
        if kind not in ("foxclock", "weather", "gamer", "pet", "scene", "intro", "sound", "monitor", "spotify"):
            raise UserError(f"Tela ao vivo desconhecida: {kind}")
        if options and kind in ("pet", "weather", "spotify", "scene"):
            return self._live.preview_with(kind, self._clean_look(options) if kind == "weather" else options)
        clock = self._clean_clock(options, fox=True) if kind == "foxclock" and options else None
        _, preview = self._live.render(kind, clock) if clock else self._live.render(kind)
        return preview

    @_friendly
    def show_live(self, kind: str, options: dict | None = None) -> dict:
        if kind == "clock" and not options:
            kind = self._live.live_kind("clock")  # the fox clock when that is the one chosen on the clock page
        if kind not in scheduler.KINDS:
            raise UserError(f"Tela ao vivo desconhecida: {kind}")
        if self._device.state != "connected":
            raise UserError("Conecte a tela primeiro")
        if options and kind in ("clock", "foxclock"):
            self._remember("clock", self._clean_clock(options, fox=kind == "foxclock"))
        if not self._take_busy():
            raise UserError("Já tem um envio em andamento")
        try:
            key = self._live.key(kind)
            self._live.send(kind)
        finally:
            self._busy.release()
        self._live.took_over(pinned=kind)
        self._live.sent_key = key
        return self._live.state()

    @_friendly
    def play_intro(self) -> dict:
        """The gamer screen with the opening first, as when a game starts."""
        if self._device.state != "connected":
            raise UserError("Conecte a tela primeiro")
        self._live.play_intro()
        return self._live.state()

    @_friendly
    def set_steam_game(self, game: dict | None = None) -> dict:
        """The Decky plugin tells which game Steam runs ({appid, name}, or None when none does)."""
        self._live.steam_says(game if isinstance(game, dict) and game.get("appid") else None)
        return {"game": self._live.game["name"] if self._live.game else None}

    @_friendly
    def set_gamer(self, options: dict) -> dict:
        """Merges a change into the saved options, so a page with an old copy cannot undo another's change."""
        previous = gamer.clean(self._library.settings.get("gamer"))
        options = dict(options or {})
        if "extras" not in options and ("pet" in options or "scene" in options):
            # the two old switches (an older page, the Decky panel): they add or take one extra off the list
            extras = list(previous["extras"])
            for name in ("scene", "pet"):
                if name in options and bool(options[name]) != (name in extras):
                    extras = extras + [name] if options[name] else [k for k in extras if k != name]
            options["extras"] = extras
        clean = gamer.clean({**previous, **options})
        self._remember("gamer", clean)
        self._live.sent_key = None  # the gamer screen, if up, is drawn again with the new options
        return clean

    @_friendly
    def pick_mascot(self) -> dict | None:
        """Opens a picture of the user's, turns it into a 16x16 sprite and puts it in place of the fox."""
        import webview
        patterns = ";".join(f"*{ext}" for ext in SUPPORTED_EXTENSIONS)
        paths = self._window.create_file_dialog(
            webview.FileDialog.OPEN, file_types=(f"{self._words('images')} ({patterns})", f"{self._words('all')} (*.*)"))
        if not paths:
            return None
        with open_picture(paths[0]) as picture:
            return self._set_mascot(picture)

    @_friendly
    def set_mascot_data(self, data_base64: str) -> dict:
        """The mascot from a picture the browser remote uploaded."""
        data = base64.b64decode(data_base64.split(",", 1)[-1])
        try:
            with open_picture(io.BytesIO(data)) as picture:
                return self._set_mascot(picture)
        except OSError:
            raise UserError("Não consegui abrir essa imagem") from None

    def _set_mascot(self, picture) -> dict:
        picture.seek(0)
        sprite = gamer.make_mascot(picture)
        sprite.save(self._library.root / "mascot.png")
        return self.set_gamer({**self._live.gamer_options(), "mascot": True})

    def _mascot_url(self) -> str | None:
        path = self._library.root / "mascot.png"
        if not path.exists():
            return None
        return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()

    @_friendly
    def gamer_info(self) -> dict:
        """Fresh readings, where they come from, the game being played and the picture, for the Gamer page."""
        live_ = self._live
        _, preview = live_.render("gamer")
        return {"options": live_.gamer_options(), "limits": live_.gamer_limits(), "snap": dict(live_.snap),
                "game": live_.game["name"] if live_.game else None, "preview": preview, "mascot": self._mascot_url(),
                "machine": live_.device(), "detected": devices.resolve("auto"), "steam": bool(live_._steam_heard)}

    @_friendly
    def sound_options(self) -> dict:
        return self._live.sound_options()

    def birthday_options(self) -> dict:
        return self._live.birthday_options()

    @_friendly
    def set_birthday(self, options: dict) -> dict:
        """The user's birthday (dd/mm), the name the party shows, and whether the panel throws it."""
        options = options or {}
        if options.get("date") and not birthday.clean({"date": options["date"]})["date"]:
            raise UserError("Use dia/mês, como 25/04")
        clean = birthday.clean({**self._live.birthday_options(), **options})
        self._remember("birthday", clean)
        return clean

    @_friendly
    def set_sound(self, options: dict) -> dict:
        """The sound page's choices (source, how it follows the music, scene, animals, colors, sensitivity),
        merged into the saved ones; the playlist and the Decky panel use them as they are."""
        clean = dance.clean({**self._live.sound_options(), **(options or {})})
        self._remember("sound", clean)
        self._live.sent_key = None
        return clean

    @_friendly
    def monitor_info(self) -> dict:
        """Fresh readings, where they come from, and the picture as it would go to the display, for the Monitor page."""
        live_ = self._live
        _, preview = live_.render("monitor")
        return {"options": live_.monitor_options(), "snap": dict(live_.snap), "preview": preview,
                "showing": "monitor" in (live_.pinned, live_.showing, live_._pin_kind if live_.pinned == "gamer" else None)}

    @_friendly
    def set_monitor(self, options: dict) -> dict:
        """The Monitor page's choices (meters, look, how often it changes), merged into the saved ones."""
        from . import monitor
        clean = monitor.clean({**self._live.monitor_options(), **(options or {})})
        self._remember("monitor", clean)
        self._live.sent_key = None  # the monitor, if up, is drawn again with the new options
        return clean

    @_friendly
    def spotify_info(self) -> dict:
        """What plays now (no cover: the picture shows it) and the screen as it would go to the display."""
        live_ = self._live
        info = live_.nowplaying.snapshot()
        _, preview = live_.render("spotify")
        song = {k: v for k, v in info.items() if k != "cover"} if info else None
        return {"options": live_.spotify_options(), "song": song, "preview": preview,
                "supported": live_.nowplaying.supported, "streamFps": live_.stream_fps,
                "showing": "spotify" in (live_.pinned, live_.showing)}

    @_friendly
    def set_spotify(self, options: dict) -> dict:
        """The Spotify page's choices (scene, whether the characters listen along), merged into the saved ones."""
        from . import spotify
        clean = spotify.clean({**self._live.spotify_options(), **(options or {})})
        self._remember("spotify", clean)
        self._live.sent_key = None  # whatever is up is drawn again: the headphones may come or go
        return clean

    @_friendly
    def sound_info(self, preview: bool = False) -> dict:
        """What the listener hears (level, bands, tempo) and, when asked, the picture as it would go to the
        display. The page asks a few times a second; listening stops a while after it stops asking."""
        live_ = self._live
        snap = live_.sound_snap()
        out = {"options": live_.sound_options(), "snap": snap,
               "showing": "sound" in (live_.pinned, live_.showing)}
        if preview:
            _, out["preview"] = live_.render("sound")
        return out

    @_friendly
    def weather_info(self, refresh: bool = False) -> dict:
        place = self._library.settings.get("weatherPlace")
        data = None
        if place:
            if refresh:
                self._live.weather = None
            data = self._live.current_weather(force_error=True)
        return {"place": place, "weather": data}

    @_friendly
    def set_weather_place(self, query: str) -> dict:
        place = weather.resolve(query, self._fetch)
        place["query"] = " ".join(str(query).split())
        data = weather.current(place["lat"], place["lon"], self._fetch)
        self._remember("weatherPlace", place)
        data["place"] = place["name"]
        data["fetched"] = self._live._clock()
        self._live.weather = data
        return {"place": place, "weather": data}

    @_friendly
    def show_fox_timer(self, minutes: int, seconds: int = 0) -> dict:
        total = min(99, max(0, int(minutes))) * 60 + min(59, max(0, int(seconds)))
        if total <= 0:
            raise UserError("Escolha um tempo maior que zero")
        if self._device.state != "connected":
            raise UserError("Conecte a tela primeiro")
        if not self._take_busy():
            raise UserError("Já tem um envio em andamento")
        try:
            clock = self._library.settings.get("clock") or {}
            name = characters.clean(clock.get("character"))
            frames, durations = live.fox_timer_frames(total, modes.parse_hex(clock.get("color"), (255, 122, 26)),
                                                      name, self._live.gamer_mascot() if name == "mascot" else None)
            gif, _ = live.encode(frames, durations, tuple(self._library.panel), self._gamma())

            def progress(done: int, total_: int) -> None:
                self._emit("progress", {"label": "Enviando o timer", "done": done, "total": total_})

            sent = self._device.run(self._device.upload(gif, None, progress=progress), timeout=600)
            self._emit("progress", {"label": "", "done": 1, "total": 1, "finished": True})
        finally:
            self._busy.release()
        self._live.took_over()
        return {"seconds": round(sent, 1), "bytes": len(gif)}
