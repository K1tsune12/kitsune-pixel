"""
The user's collection: imported files with their edit settings, the 12-slot playlist and app settings.

Everything lives in one data folder (see `paths.data_dir`). Writes go through a temp file and a rename, so a crash
never leaves a half-written JSON behind, and every JSON write keeps the previous version as `.bak`.
"""
from __future__ import annotations

import json
import logging
import math
import os
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import convert
from .pictures import open_picture

log = logging.getLogger(__name__)

SLOT_COUNT = 12
# live screens a playlist position can hold: the app shows them there while it runs (the device slot stays empty)
LIVE_ENTRIES = ("clock", "weather", "pet", "sound", "monitor", "spotify", "gamer", "scene")
DISPLAY_TIMES = (5, 10, 15, 30, 60, 300)
DEFAULT_DISPLAY_TIME = 10
SUPPORTED_EXTENSIONS = (".gif", ".webp", ".png", ".apng", ".jpg", ".jpeg", ".bmp")
MAX_IMPORT_BYTES = 50 * 1024 * 1024

DEFAULT_SETTINGS = {
    "deviceAddress": None,
    "deviceName": None,
    "autoConnect": True,
    "panel": [32, 32],
    # None until the user moves the slider: the app never changes the brightness on its own
    "brightness": None,
    "ledStyle": "round",
    "ledCorrection": True,
    # color settings of the display, applied to every GIF (not stored per item)
    "screenContrast": 1.0,
    "ledGamma": 2.2,  # strength of the LED correction when it is on
    "screenSaturation": 1.0,
    "language": "pt-BR",
    "startHidden": True,
    "minimizeToTray": False,
    "closeToTray": False,
    "flipped": False,
    "followMonitor": True,  # the display goes dark when the system turns the monitor off, and comes back with it
    "eco": {"enabled": False, "start": "22:00", "end": "07:00", "brightness": 10},
    "clock": {"style": 0, "date": True, "hour24": True, "color": "#ff7a1a"},
    "text": {"text": "Kitsune Pixel", "font": "Rain-DRM3.otf", "mode": 1, "speed": 80, "colorMode": 1,
             "color": "#ff7a1a", "background": None},
    "effect": {"style": 0, "colors": ["#ff7a1a", "#9d7bff", "#3ddc97"]},
    "lamp": "#ffb35c",
}


_write_lock = threading.Lock()  # calls come from many threads: two saves at once shared the temporary file


def _write_json(path: Path, data) -> None:
    with _write_lock:
        text = json.dumps(data, ensure_ascii=False, indent=1)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        if path.exists():
            shutil.copyfile(path, path.with_suffix(path.suffix + ".bak"))
        os.replace(tmp, path)


def _read_json(path: Path, default):
    for candidate in (path, path.with_suffix(path.suffix + ".bak")):
        try:
            with open(candidate, encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            continue
    return default


def display_name(filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    return (stem[:40] or "Sem nome")


class Library:
    def __init__(self, root: Path, cache: convert.SourceCache | None = None):
        self.root = Path(root)
        self.items_dir = self.root / "items"
        self.items_dir.mkdir(parents=True, exist_ok=True)
        self.cache = cache or convert.SourceCache()
        self._lock = threading.RLock()
        self._items: dict[str, dict] = {}
        self._preview_cache: dict[str, tuple[str, convert.Rendered]] = {}
        self.settings = {**DEFAULT_SETTINGS, **_read_json(self.root / "settings.json", {})}
        self.playlist = self._load_playlist()
        self._migrate_live()
        # what the app knows is stored on each device: address -> {slot: fingerprint}
        self.device_slots: dict[str, dict[str, str]] = _read_json(self.root / "device_slots.json", {})
        self._load_items()

    # ---------- persistence ----------

    def _load_items(self) -> None:
        for folder in sorted(self.items_dir.iterdir()) if self.items_dir.exists() else []:
            meta = _read_json(folder / "item.json", None)
            if not meta or not (folder / meta.get("file", "")).exists():
                continue
            meta["params"] = convert.normalize_params(meta.get("params"))
            self._items[meta["id"]] = meta

    def _load_playlist(self) -> list:
        raw = _read_json(self.root / "playlist.json", [])
        slots = []
        for index in range(SLOT_COUNT):
            entry = raw[index] if isinstance(raw, list) and index < len(raw) else None
            slots.append(_playlist_entry(entry, lambda item: True))
        return slots

    def _migrate_live(self) -> None:
        """Live screens used to come in every few minutes ("live" setting); now they are playlist entries."""
        old = self.settings.pop("live", None)
        if not isinstance(old, dict):
            return
        kinds = []
        for kind in old.get("items") or []:
            kind = "clock" if kind in ("clock", "foxclock") else kind
            if kind in LIVE_ENTRIES and kind not in kinds:
                kinds.append(kind)
        seconds = _display_time(old.get("duration", 20))
        for kind in kinds:
            if any(entry and entry.get("live") == kind for entry in self.playlist):
                continue
            free = next((i for i, entry in enumerate(self.playlist) if entry is None), None)
            if free is None:
                break
            self.playlist[free] = {"live": kind, "time": seconds}
        if kinds:
            self.save_playlist()
        self.save_settings()

    def _save_item(self, meta: dict) -> None:
        _write_json(self.items_dir / meta["id"] / "item.json", meta)

    def save_settings(self) -> None:
        _write_json(self.root / "settings.json", self.settings)

    def save_playlist(self) -> None:
        _write_json(self.root / "playlist.json", self.playlist)

    def save_device_slots(self) -> None:
        _write_json(self.root / "device_slots.json", self.device_slots)

    # ---------- items ----------

    @property
    def panel(self) -> tuple[int, int]:
        width, height = self.settings.get("panel") or (32, 32)
        return int(width), int(height)

    def item_path(self, item_id: str) -> str:
        meta = self.get(item_id)
        return str(self.items_dir / item_id / meta["file"])

    def get(self, item_id: str) -> dict:
        with self._lock:
            if item_id not in self._items:
                raise KeyError(f"unknown item {item_id}")
            return self._items[item_id]

    def items(self) -> list[dict]:
        with self._lock:
            return sorted(self._items.values(), key=lambda meta: meta.get("created", 0), reverse=True)

    def import_bytes(self, filename: str, data: bytes) -> dict:
        ext = Path(filename).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(f"Formato não suportado: {ext or 'sem extensão'}")
        if len(data) > MAX_IMPORT_BYTES:
            raise ValueError("Arquivo grande demais (máximo 50 MB)")
        item_id = uuid.uuid4().hex[:12]
        folder = self.items_dir / item_id
        folder.mkdir(parents=True)
        target = folder / ("source" + ext)
        target.write_bytes(data)
        try:
            with open_picture(target) as img:
                img.verify()
            source = self.cache.get(str(target))
        except Exception as error:
            shutil.rmtree(folder, ignore_errors=True)
            log.warning("import of %s failed: %s", filename, error)
            raise ValueError(f"Não consegui ler {filename}") from None
        meta = {
            "id": item_id,
            "name": display_name(filename),
            "file": target.name,
            "original": filename,
            "created": time.time(),
            "sourceSize": [source.width, source.height],
            "sourceFrames": len(source.frames),
            "params": convert.normalize_params(_auto_params(source)),
        }
        with self._lock:
            self._items[item_id] = meta
            self._save_item(meta)
        return meta

    def import_file(self, path: str) -> dict:
        size = os.path.getsize(path)
        if size > MAX_IMPORT_BYTES:
            raise ValueError("Arquivo grande demais (máximo 50 MB)")
        with open(path, "rb") as handle:
            return self.import_bytes(os.path.basename(path), handle.read())

    def rename(self, item_id: str, name: str) -> dict:
        name = " ".join(str(name).split())[:40]
        if not name:
            raise ValueError("O nome não pode ficar vazio")
        with self._lock:
            meta = self.get(item_id)
            meta["name"] = name
            self._save_item(meta)
            return meta

    def set_params(self, item_id: str, params: dict) -> dict:
        with self._lock:
            meta = self.get(item_id)
            meta["params"] = convert.normalize_params(params)
            meta.pop("preview", None)
            self._save_item(meta)
            self._preview_cache.pop(item_id, None)
            return meta

    def duplicate(self, item_id: str) -> dict:
        with self._lock:
            meta = self.get(item_id)
            new_id = uuid.uuid4().hex[:12]
            folder = self.items_dir / new_id
            folder.mkdir(parents=True)
            shutil.copyfile(self.items_dir / item_id / meta["file"], folder / meta["file"])
            copy = {**meta, "id": new_id, "name": (meta["name"] + " (cópia)")[:40], "created": time.time()}
            copy["params"] = dict(meta["params"])
            self._items[new_id] = copy
            self._save_item(copy)
            return copy

    def delete(self, item_id: str) -> None:
        with self._lock:
            path = self.item_path(item_id)
            self.cache.drop(path)
            self._items.pop(item_id, None)
            self._preview_cache.pop(item_id, None)
            # the folder goes to a trash folder instead of being deleted, so a mistake can be undone by hand
            trash = self.root / "trash"
            trash.mkdir(exist_ok=True)
            shutil.move(str(self.items_dir / item_id), str(trash / f"{item_id}-{int(time.time())}"))
            changed = False
            for index, entry in enumerate(self.playlist):
                if entry and entry.get("item") == item_id:
                    self.playlist[index] = None
                    changed = True
            if changed:
                self.save_playlist()

    # ---------- rendering ----------

    def led_gamma(self) -> float:
        s = self.settings
        if not s.get("ledCorrection", True):
            return 1.0
        try:
            return min(3.0, max(1.0, float(s.get("ledGamma", 2.2))))
        except (TypeError, ValueError):
            return 2.2

    def effective(self, params: dict | None) -> dict:
        """Brightness, contrast, saturation and LED correction belong to the display, not to each GIF."""
        p = convert.normalize_params(params)
        s = self.settings
        p.update(brightness=1.0, contrast=s.get("screenContrast", 1.0), saturation=s.get("screenSaturation", 1.0),
                 gamma=self.led_gamma())
        return convert.normalize_params(p)

    def render(self, item_id: str, params: dict | None = None) -> convert.Rendered:
        meta = self.get(item_id)
        use = self.effective(params if params is not None else meta["params"])
        key = convert.params_key(use) + repr(self.panel)
        cached = self._preview_cache.get(item_id)
        if cached and cached[0] == key:
            return cached[1]
        rendered = convert.render(self.cache.get(self.item_path(item_id)), self.panel, use)
        if params is None or convert.params_key(params) == convert.params_key(meta["params"]):
            self._preview_cache[item_id] = (key, rendered)
        return rendered

    def loop_time(self, entry: dict) -> int:
        """Seconds for a playlist entry counted in plays of its animation (the device only takes whole seconds)."""
        if not entry.get("loops"):
            return entry["time"]
        preview, _ = self.output(entry["item"])
        loop = sum(preview.get("durations") or [1000]) / 1000
        return _display_time(math.ceil(entry["loops"] * loop - 0.05))  # 0.05: rounding in the frame delays

    def output(self, item_id: str) -> tuple[dict, bytes]:
        """The preview and GIF for the saved settings, cached on disk so the library opens fast."""
        meta = self.get(item_id)
        key = convert.params_key(self.effective(meta["params"])) + repr(self.panel) + convert.RENDER_MARK
        folder = self.items_dir / item_id
        preview_path, gif_path = folder / "preview.json", folder / "render.gif"
        cached = _read_json(preview_path, None)
        if isinstance(cached, dict) and cached.get("key") == key and gif_path.exists():
            return cached["preview"], gif_path.read_bytes()
        rendered = self.render(item_id)
        preview = rendered.to_preview()
        gif_path.write_bytes(rendered.gif)
        _write_json(preview_path, {"key": key, "preview": preview})
        return preview, rendered.gif

    def subject_frame(self, item_id: str) -> dict | None:
        return convert.subject_frame(self.cache.get(self.item_path(item_id)))

    def source_info(self, item_id: str) -> dict:
        return convert.source_thumbnail(self.cache.get(self.item_path(item_id)))

    # ---------- playlist ----------

    def set_playlist(self, slots: list) -> list:
        clean = []
        for index in range(SLOT_COUNT):
            entry = slots[index] if index < len(slots) else None
            clean.append(_playlist_entry(entry, lambda item: item in self._items))
        for entry in clean:
            if entry and entry.get("loops"):
                entry["time"] = self.loop_time(entry)
        with self._lock:
            self.playlist = clean
            self.save_playlist()
        return clean


def _playlist_entry(entry, known) -> dict | None:
    """A GIF ({"item", "time"}) or a live screen ({"live", "time"}); anything else is an empty position."""
    if not isinstance(entry, dict):
        return None
    if entry.get("item") and known(str(entry["item"])):
        clean = {"item": str(entry["item"]), "time": _display_time(entry.get("time"))}
        loops = _loops(entry.get("loops"))
        if loops:
            clean["loops"] = loops  # the time then follows the animation: this many whole plays
        return clean
    if entry.get("live") in LIVE_ENTRIES:
        return {"live": entry["live"], "time": _display_time(entry.get("time"))}
    return None


MAX_LOOPS = 50


def _loops(value) -> int | None:
    try:
        loops = int(value)
    except (TypeError, ValueError):
        return None
    return min(MAX_LOOPS, loops) if loops >= 1 else None


def _display_time(value) -> int:
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return DEFAULT_DISPLAY_TIME
    return min(3600, max(1, seconds))


def _auto_params(source: convert.Source) -> dict:
    """Pixel art keeps hard edges, everything else is averaged, which looks far better on a tiny panel."""
    counts = source.frames[0].convert("RGB").getcolors(4096)
    pixel_art = counts is not None and len(counts) <= 48
    params = {"resample": "pixel" if pixel_art else "smooth", "fit": "fill"}
    if not pixel_art:  # a drawing small in the middle of a plain background: zoom in on it
        params.update(convert.subject_frame(source) or {})
    return params
