"""
Listening for the sound screen: what the machine is playing (loopback) or its microphone.

Windows reads WASAPI through PyAudioWPatch (a loopback of the default speakers or headset, or the default microphone).
Linux reads PipeWire or PulseAudio through parec (the default output's monitor, or the default input). Both feed
Analyzer, which turns the samples into a level, 8 bands, beats and a tempo in plain Python (no numpy in the app).

Nothing is recorded or kept: the samples are measured and dropped, and the listener only runs while the sound
screen is on the display or its page is open.
"""
from __future__ import annotations

import array
import cmath
import collections
import logging
import math
import shutil
import subprocess
import sys
import threading
import time

log = logging.getLogger(__name__)

SOURCES = ("system", "mic")
RATE = 16000
HOP = 256  # samples per analysis frame: 62.5 frames a second at 16 kHz
BANDS = 8
MIN_BPM, MAX_BPM = 70, 180
IDLE_SECONDS = 12  # the listener stops when nobody asked for it for this long
RETRY_SECONDS = 8  # a capture that failed (no microphone, no output) is tried again after this


def _fft(values: list[complex]) -> list[complex]:
    """Iterative radix-2 FFT (len must be a power of two)."""
    n = len(values)
    out = list(values)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            out[i], out[j] = out[j], out[i]
    size = 2
    while size <= n:
        step = cmath.exp(-2j * math.pi / size)
        half = size // 2
        for start in range(0, n, size):
            w = 1 + 0j
            for k in range(start, start + half):
                t = w * out[k + half]
                out[k + half] = out[k] - t
                out[k] = out[k] + t
                w *= step
        size *= 2
    return out


def band_edges(size: int = HOP, bands: int = BANDS) -> list[int]:
    """FFT bins where each band starts, roughly a log scale from the bass up (the last edge is the end)."""
    top = size // 2
    edges = [1]
    for i in range(1, bands + 1):
        edge = int(round(top ** (i / bands)))
        edges.append(max(edges[-1] + 1, edge))
    edges[-1] = top
    return edges


class Analyzer:
    """Level, bands, beats and tempo from 16-bit mono samples."""

    def __init__(self, rate: int = RATE, hop: int = HOP, sensitivity: int = 60):
        self.rate, self.hop = rate, hop
        self.fps = rate / hop
        self.sensitivity = sensitivity
        self._pending = array.array("h")
        self._edges = band_edges(hop)
        self._window = [0.5 - 0.5 * math.cos(2 * math.pi * i / (hop - 1)) for i in range(hop)]
        self._previous: list[float] | None = None
        self.flux: collections.deque[float] = collections.deque(maxlen=int(self.fps * 8))
        self._loud: collections.deque[float] = collections.deque(maxlen=int(self.fps * 1.5))
        self.frame = 0
        self.level = 0.0
        self.bands = [0.0] * BANDS
        self._band_peak = [1.0] * BANDS
        self._peak = 1.0
        self.last_beat = -10_000
        self.beats = 0
        self.bpm = 0.0
        self._estimates: collections.deque[float] = collections.deque(maxlen=7)

    # the quietest sound that counts, in 16-bit units: higher sensitivity hears softer music
    def floor(self) -> float:
        return 20 + 900 * (1 - max(0, min(100, self.sensitivity)) / 100) ** 2

    def feed(self, samples) -> None:
        self._pending.extend(samples)
        while len(self._pending) >= self.hop:
            chunk = self._pending[:self.hop]
            del self._pending[:self.hop]
            self._analyze(chunk)

    def _analyze(self, chunk) -> None:
        self.frame += 1
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        floor = self.floor()
        self._loud.append(rms)
        self._peak = max(rms, self._peak * 0.997, floor * 2)
        target = 0.0 if rms < floor else min(1.0, (rms - floor) / (self._peak - floor + 1e-9))
        self.level = target if target > self.level else self.level * 0.85 + target * 0.15
        spectrum = _fft([s * w for s, w in zip(chunk, self._window)])
        energies = []
        for i in range(BANDS):
            lo, hi = self._edges[i], self._edges[i + 1]
            energies.append(sum(abs(spectrum[k]) ** 2 for k in range(lo, hi)) / (hi - lo))
        logs = [math.log1p(e / 1e6) for e in energies]
        for i, value in enumerate(logs):
            self._band_peak[i] = max(value, self._band_peak[i] * 0.995, 0.5)
            shown = 0.0 if rms < floor else min(1.0, value / self._band_peak[i])
            self.bands[i] = shown if shown > self.bands[i] else self.bands[i] * 0.8 + shown * 0.2
        if self._previous is None:
            self._previous = logs
        # onset strength: the rise of each band, the bass counting double (that is where the beat lives)
        rise = sum(max(0.0, now - before) * (2.0 if i < 3 else 1.0)
                   for i, (now, before) in enumerate(zip(logs, self._previous)))
        self._previous = logs
        if rms < floor:
            rise = 0.0
        self.flux.append(rise)
        recent = list(self.flux)[-int(self.fps * 0.5):]
        average = sum(recent) / len(recent)
        if rise > 0.3 and rise > average * 1.6 and self.frame - self.last_beat > self.fps * 0.28:
            self.last_beat = self.frame
            self.beats += 1
        if self.frame % 31 == 0:
            self._estimate_tempo()

    def _estimate_tempo(self) -> None:
        values = list(self.flux)
        if len(values) < self.fps * 3 or sum(values) <= 0:
            return
        mean = sum(values) / len(values)
        centered = [v - mean for v in values]
        lo = int(self.fps * 60 / MAX_BPM)
        hi = int(self.fps * 60 / MIN_BPM) + 1
        scores = {}
        for lag in range(max(1, lo - 1), hi + 2):
            scores[lag] = sum(centered[i] * centered[i - lag] for i in range(lag, len(centered)))
        best = max(range(lo, hi + 1), key=lambda lag: scores[lag])
        if scores[best] <= 0:
            return
        a, b, c = scores[best - 1], scores[best], scores[best + 1]
        bend = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        bpm = self.fps * 60 / (best + max(-0.5, min(0.5, bend)))
        while bpm < 85:
            bpm *= 2
        while bpm > 180:
            bpm /= 2
        self._estimates.append(bpm)
        ordered = sorted(self._estimates)
        self.bpm = ordered[len(ordered) // 2]

    def quiet(self) -> bool:
        """Nothing above the floor for the last 1.5 seconds."""
        return not self._loud or max(self._loud) < self.floor()

    def snapshot(self) -> dict:
        return {"level": round(self.level, 3), "bands": [round(b, 3) for b in self.bands],
                "bpm": round(self.bpm, 1), "beatAge": round((self.frame - self.last_beat) / self.fps, 3),
                "beats": self.beats, "quiet": self.quiet()}


class Listener:
    """Captures one source in the background and keeps an Analyzer fed. start() is cheap to call again."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._control = threading.RLock()  # start and stop come from several threads
        self._failed: tuple[str, float] | None = None  # (source, when) of the last capture that failed
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.source: str | None = None
        self.analyzer = Analyzer()
        self.error: str | None = None
        self._wanted_at = 0.0
        self._fed_at = 0.0

    def start(self, source: str, sensitivity: int = 60) -> None:
        """Listens to source (or keeps listening); call it while the sound screen needs it."""
        source = source if source in SOURCES else "system"
        now = self._clock()
        self._wanted_at = now
        self.analyzer.sensitivity = sensitivity
        with self._control:
            if self._thread and self._thread.is_alive() and self.source == source:
                return
            if self._failed and self._failed[0] == source and now - self._failed[1] < RETRY_SECONDS:
                return  # it just failed: try again in a while, and the page keeps showing why
            self._stop_capture()
            if source != self.source:
                self.error = None
            self.source = source
            self.analyzer = Analyzer(sensitivity=sensitivity)
            stop = threading.Event()
            self._stop = stop
            self._thread = threading.Thread(target=self._run, args=(source, stop), name="audio", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._control:
            self._stop_capture()

    def _stop_capture(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread and thread is not threading.current_thread():
            thread.join(timeout=2)

    def idle_check(self) -> None:
        """Stops listening once nobody asked for it in a while."""
        if self._thread and self._clock() - self._wanted_at > IDLE_SECONDS:
            self.stop()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def snapshot(self) -> dict:
        with self._lock:
            snap = self.analyzer.snapshot()
        if self._clock() - self._fed_at > 1.0:  # a loopback sends nothing while nothing plays
            snap.update(level=0.0, bands=[0.0] * BANDS, quiet=True)
        snap.update(source=self.source, running=self.running, error=self.error)
        return snap

    def _feed(self, samples) -> None:
        with self._lock:
            self.analyzer.feed(samples)
        self._fed_at = self._clock()
        if self.error or self._failed:
            self.error, self._failed = None, None  # it hears again

    def _run(self, source: str, stop: threading.Event) -> None:
        try:
            if sys.platform == "win32":
                self._run_windows(source, stop)
            else:
                self._run_linux(source, stop)
        except Exception as error:  # no device, no permission, no tool: the page says why
            log.warning("audio capture failed: %s", error)
            self.error = str(error) or error.__class__.__name__
            self._failed = (source, self._clock())

    def _run_windows(self, source: str, stop: threading.Event) -> None:
        import pyaudiowpatch as pa

        audio = pa.PyAudio()
        try:
            if source == "system":
                device = audio.get_default_wasapi_loopback()
            else:
                wasapi = audio.get_host_api_info_by_type(pa.paWASAPI)
                device = audio.get_device_info_by_index(wasapi["defaultInputDevice"])
            rate = int(device["defaultSampleRate"])
            channels = max(1, int(device["maxInputChannels"]))
            step = max(1, round(rate / RATE))
            with self._lock:
                self.analyzer = Analyzer(rate // step, sensitivity=self.analyzer.sensitivity)

            def callback(data, frames, info, status):
                samples = array.array("h")
                samples.frombytes(data)
                self._feed(samples[0::channels * step])  # the first channel, down to about 16 kHz
                return None, pa.paContinue

            stream = audio.open(format=pa.paInt16, channels=channels, rate=rate, input=True,
                                input_device_index=device["index"], frames_per_buffer=rate // 50,
                                stream_callback=callback)
            try:
                stream.start_stream()
                stop.wait()
            finally:
                stream.stop_stream()
                stream.close()
        finally:
            audio.terminate()

    def _run_linux(self, source: str, stop: threading.Event) -> None:
        tool = shutil.which("parec")
        if not tool:
            raise RuntimeError("parec não encontrado (pacote pulseaudio-utils)")
        device = "@DEFAULT_MONITOR@" if source == "system" else "@DEFAULT_SOURCE@"
        from .desktop import clean_child_env  # not the bundle's own libraries (AppImage, Decky core)
        process = subprocess.Popen([tool, f"--device={device}", f"--rate={RATE}", "--channels=1",
                                    "--format=s16le", "--raw", "--latency-msec=30"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=clean_child_env())
        try:
            while not stop.is_set():
                data = process.stdout.read(HOP * 2)
                if not data:
                    error = process.stderr.read().decode(errors="replace").strip()
                    raise RuntimeError(error or "parec parou")
                samples = array.array("h")
                samples.frombytes(data[: len(data) // 2 * 2])
                self._feed(samples)
        finally:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
