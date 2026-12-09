# Kitsune Pixel

A Windows desktop studio for iDotMatrix LED pixel displays. It turns GIFs and images into crisp animations for the
panel, manages the 12-slot playlist the display keeps on its own, and drives the built-in modes (clock, scrolling
text, effects and more) over Bluetooth LE, without the phone app.

Made for a 32x32 panel and tested on one (firmware 4.15). The panel size is read from the display, so 16x16 and 64x64
models should work too, but they have not been tried.

## Features

- **GIF studio**: import GIF, WebP, APNG, PNG, JPG or BMP, then frame it with a draggable, resizable crop window,
  pick fill, fit or stretch, rotate, flip, tune brightness, contrast, saturation and palette size, trim, speed up,
  reverse or play it back and forth. The preview is drawn as real LEDs.
- **LED color correction**: the display shows raw palette values, which look washed out. Kitsune Pixel applies a 2.2
  gamma to what it sends, so oranges stay orange. The preview and exports keep the original colors.
- **Playlist**: 12 slots with their own display time (or one time for all). GIFs live on the display and survive a
  power cycle. Only the slots that changed are sent again. Sending a playlist without GIFs erases the display, so it
  always asks first.
- **Modes as playlist items**: scrolling text, effects and the lamp can be saved as GIFs and placed in the playlist
  like any other item.
- **Live screens**: the clock (the fox clock or one of the display's own styles, whichever the clock page has) and a
  fox that shows the weather. Pin one, or give it a place in the playlist with its own time: the GIFs before it play
  on the display by themselves, the app shows the live screen on its turn and then resumes the cycle at the next GIF.
  They need the app open; with it closed the display skips their places and plays only the GIFs.
- **Weather**: type a Brazilian CEP or a city name. The fox shows the temperature and the sky, refreshed every 15
  minutes.
- **Gamer fox**: a fox with a headset shows the FPS and three meters (CPU, GPU, RAM, VRAM or temperature) in a
  neon arcade, RPG, green retro, cyber, purple fox or purple ghost look, and reacts: it sweats below 60 FPS, burns above 80 °C (GPU or CPU) and sparkles above 100
  FPS. With game mode on, a game coming to the front (Steam, Epic, Xbox, GOG, EA, Ubisoft, Riot, your own list, or
  any fullscreen game RivaTuner counts) puts it on the display, and closing the game brings back what was there.
  CPU and RAM come from Windows and the GPU from the NVIDIA driver. The FPS comes from RivaTuner Statistics Server
  when it is open, and otherwise from Intel's PresentMon (bundled), which only runs while a game is detected and only
  watches that game. The CPU temperature needs MSI Afterburner open. The display gets a new picture every few seconds.
- **Fox timer**: a countdown drawn into a single GIF, so it runs on the display even with the PC off.
- **Show now**: puts any item on the display right away, pausing the playlist until it is sent again.
- **Built-in modes**: 8 clock styles (date, 12/24 h, any color), scrolling text with 16 pixel fonts, 9 animations
  and rainbow color modes, 8 gradient effects with your own colors (sent as GIFs, so the display shows the preview),
  a lamp, timer, stopwatch, scoreboard and music rhythm through the display's microphone.
- **Pixel drawing** at the panel's size, with pencil, eraser, fill, color picker, mirror and undo. Drawings can be
  shown at once or saved to the library.
- **Device controls**: brightness and a power button in the top bar, 180 degree flip, clock sync and a night mode
  that dims the display on a schedule. The display also goes dark when Windows turns the monitor off and comes back
  when it wakes (unless you turned it off yourself); live screens stop sending while it is dark.
- **Export** any item as a GIF at 1x, 10x or 20x for sharing.
- **Languages**: Portuguese, English and Spanish, switched from the settings panel.
- **Tray and start with Windows**: start with Windows straight to the tray, minimize or close to the tray so the live
  screens keep running, and quit from the tray menu. Starting the app again brings the running window forward.

## Install

Download the latest release, unzip it anywhere and run `Kitsune Pixel.exe`. Turn the display on, close the iDotMatrix
phone app (the display accepts one connection at a time) and click the device chip in the top right corner to search
for it. No Windows pairing is needed: the display shows up as `IDM-` followed by six characters.

Your library and settings are kept in `%APPDATA%\Kitsune Pixel`.

The weather is the only feature that goes online. A CEP is looked up on [ViaCEP](https://viacep.com.br), the city on
[Open-Meteo](https://open-meteo.com) geocoding, and the current conditions on the Open-Meteo forecast API. Both are
free and need no account. Nothing else leaves the PC.

## Build from source

Requires Python 3.13 on Windows 10 or 11 with Bluetooth LE.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe run.py
```

Run the tests:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Build the app (one folder, no console) into `dist\Kitsune Pixel`. Add `-Install` to copy it to
`D:\Programas\Kitsune Pixel` (change it with `-InstallDir`) and create Start menu and desktop shortcuts:

```powershell
.\build.ps1
```

## How it talks to the display

The protocol work comes from [idotmatrix-api-client](https://github.com/markusressel/idotmatrix-api-client). Some
behavior Kitsune Pixel relies on was checked on a real 32x32 display:

- Slots 0 to 11 cycle by themselves, each for its own display time, and are kept after a power cycle.
- An upload to index 13 is shown at once and pauses the cycle. Sending an item the display already holds is
  acknowledged within a fraction of a second and brings the cycle back.
- The display crops instead of scaling, so everything is rendered at the panel's exact size.
- Every frame of a GIF needs a color table of the same size, or the display drops frames.
- Scrolling text waits a fixed time per pixel that grows in a straight line as the speed goes down: one lap of a
  240 pixel marquee takes about 4 s at 100%, 15 s at 80% and 60 s at 5%.

## Project layout

| Path | What it does |
| --- | --- |
| `app/convert.py` | Decoding, framing, color work and GIF encoding |
| `app/library.py` | The library on disk, render cache and playlist |
| `app/device.py` | The Bluetooth LE side, on its own asyncio loop |
| `app/modes.py` | Helpers for the built-in modes and drawings |
| `app/live.py` | Fox clock, weather and timer drawings |
| `app/scheduler.py` | Pins live screens and plays them in their playlist places |
| `app/weather.py` | CEP and city lookup, current conditions |
| `app/telemetry.py` | CPU, RAM, NVIDIA GPU, RivaTuner FPS, Afterburner CPU temperature, game detection |
| `app/gamer.py` | The gamer fox drawings |
| `app/desktop.py` | Start with Windows, tray icon, single running copy |
| `app/ui/i18n.js` | Swaps the interface text for the chosen language, using `i18n-data.js` |
| `app/api.py` | The bridge the web UI calls |
| `app/ui/` | The interface (HTML, CSS, plain JavaScript) |
| `tests/` | pytest suite, with fake devices |

## License

GPL-3.0-or-later, the same as idotmatrix-api-client, which the app is built on. See [LICENSE](LICENSE).

Kitsune Pixel is an independent project and is not affiliated with iDotMatrix.

The release build bundles [PresentMon](https://github.com/GameTechDev/PresentMon) 2.6.1 by Intel, under the MIT
license (Copyright (C) 2017-2024 Intel Corporation). `build.ps1` downloads it and checks its SHA-256.
