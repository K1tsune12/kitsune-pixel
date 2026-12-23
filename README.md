# Kitsune Pixel

<p align="center">
  <img src="docs/hero.gif" alt="Four screens on the LED panel: the fox with its coffee, the fox clock in a storm, the gamer fox with the FPS and the fox's face in love" width="100%">
</p>

A desktop studio for iDotMatrix LED pixel displays, for Windows and Linux (Steam Deck included). It turns GIFs and images into crisp animations for the
panel, manages the 12-slot playlist the display keeps on its own, and drives the built-in modes (clock, scrolling
text, effects and more) over Bluetooth LE, without the phone app.

Made for a 32x32 panel and tested on one (firmware 4.15). The panel size is read from the display, so 16x16 and 64x64
models should work too, but they have not been tried.

<p align="center">
  <img src="docs/app-gifs.png" alt="The GIF studio: the library, the LED preview, the crop window and the 12-slot playlist" width="100%">
</p>

## Highlights

### A pet that lives on the display

A big, calm animal that barely moves and tells its mood with its face and what it holds. It follows the time of
day, the real weather, your games and a weekly routine you paint on a 7x24 grid: coffee in the morning, work on
weekdays, games at the weekend, asleep at night.

<p align="center">
  <img src="docs/pet.gif" alt="The pet in the rain with an umbrella, the fox's face with a gaming headset, the fox asleep and a cat with a beanie in the snow" width="100%">
</p>

<p align="center">
  <img src="docs/app-pet.png" alt="The pet page with the weekly routine" width="100%">
</p>

### Gamer fox

A game coming to the front puts the FPS and your PC's meters on the display, and closing it brings back what was
there. The fox sweats at low FPS, burns when the PC runs hot and can take turns with the pet.

<p align="center">
  <img src="docs/app-gamer.png" alt="The gamer page during a game, with the FPS and the PC's meters" width="100%">
</p>

### Animals dancing to your music

The Sound page listens to what plays on the PC or the Deck (headphones too) or to the microphone, and puts a fox and
friends with gamer headsets on the display, dancing to it: alone, as a duo over a big equalizer, or at the DJ decks,
with RGB, neon, fire or ice lights. The display plays a two-beat loop at the song's tempo and gets a new one when the
tempo or the volume changes, and the animals nap a moment after the music stops. Nothing is recorded: the sound is only
measured, and only while that screen is up or its page is open. It can go in the playlist too, where it can skip its turn
in silence (to know, the app then measures the sound all the time the playlist runs).

### What plays on Spotify

The Spotify page shows the song playing now on the display, read from the system's media controls, on Windows and Linux (no account, no login), or from the
[Deckify](https://github.com/adv-inn/Deckify) plugin on a Steam Deck:
the title, the artist and the album scroll at the bottom over a green bar of how far into the song it is. Three
scenes: the cover and the fox in headphones side by side over an equalizer in the cover's color, the cover on the
whole panel, or the fox beside a spinning record. Paused, a pause sign shows; with Spotify closed or playing nothing,
Spotify's sign takes the cover's place, "ABRA O SPOTIFY" (in the app's language) scrolls over an empty green bar and the fox naps. While a song plays, the characters of the other screens can put headphones on too. In the playlist, it can skip its
turn while Spotify is closed (paused still shows).
The screen is streamed a few pictures a second: the panel garbles a picture that comes before it has drawn the last.

<p align="center">
  <img src="docs/app-spotify.png" alt="The Spotify page: the cover and the fox in headphones side by side" width="100%">
</p>

### Ready-made models

One click puts an animation in the library: the fox's face as emoji for every mood, the gray wolf standing, Kitsune
& Fodyum (the fox and the wolf in love) and little looping scenes.

### Your birthday

Set the day and a name in the settings, and on that day the display throws a surprise party on its own, then goes
back to what it was showing.

<p align="center">
  <img src="docs/models.gif" alt="Models on the panel: a campfire, an aquarium, a sunset at sea and a lava lamp" width="100%">
</p>

<p align="center">
  <img src="docs/app-models.png" alt="The Models gallery" width="100%">
</p>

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
- **Weather**: type a Brazilian CEP or a city name. The page shows feels like, high and low, chance of rain,
  humidity, wind, UV index, sunrise and sunset and the next three days. The display gets one of three looks,
  refreshed every 10 minutes (or 5, 15 or 30, your pick) and whenever the app opens: a little landscape where the character peeks out of the grass (or the snow) with the
  rain, snow, fog or lightning falling around it, the character beside the sky icon and the temperature, or a panel
  that also pages through the day's range, feels like, rain chance, humidity, wind and UV. Celsius or Fahrenheit.
- **Characters**: the fox, an arctic fox, a purple fox, a fennec, a cat, a bunny, a frog, a penguin, or your own
  mascot from the gamer page, for the fox clock, the weather and the timer. They react: sunglasses in the sun, a
  beanie and a scarf in the cold, sweat in the heat, an umbrella in the rain, shivers in a storm. Where there is no
  room for the umbrella the rain soaks them, and now and then they shake themselves dry.
- **The real moon**: at night every screen shows tonight's phase, worked out from the date, with the lit side as seen
  from your half of the world.
- **Fox clock**: three scenes (the character over the time, the character beside a window of sky where the sun and
  the moon cross for the hour with the weather in it, or the character peeking up under the time), with the date,
  the temperature or nothing under the time. With reactions on, it sleeps late at night, throws a little party on
  the full hour and dresses for the weather. A song or a game keeps it up, with headphones on.
- **Gamer fox**: a fox shows the FPS and three meters (CPU, GPU, RAM, VRAM or temperature) in a
  neon arcade, RPG, green retro, cyber, purple fox, purple ghost, Steam Deck, PS5, notebook or RGB desktop look, and reacts: it sweats below 60 FPS, bursts into flames above 80 °C (GPU or CPU) and sparkles above 100
  FPS. On a Steam Deck, where many games are held at 40, it sweats below 30 and
  sparkles above 60. The three numbers are yours to pick, or to turn off. With game mode on, a game coming to the front (Steam, Epic, Xbox, GOG, EA, Ubisoft, Riot, your own list, or
  any fullscreen game RivaTuner counts) puts it on the display, and closing the game brings back what was there.
  It can also sit in the playlist, where its turn is skipped while no game runs: with game mode off, that is the only
  place it shows.
  It knows the machine it runs on (Steam Deck, PS5 running Linux, notebook or desktop, found by the hardware, or
  picked by hand), and can open each game with that machine powering up for 3 seconds, show a little badge of it in
  place of the word FPS, take turns with the fox playing on it, and add a battery meter (on a PS5, the
  controller's). The pet plays along on the same machine. The look never changes by itself: the machine themes are
  only there to pick.
  On Windows, CPU and RAM come from Windows and the GPU from the NVIDIA driver. The FPS comes from RivaTuner
  Statistics Server when it is open, and otherwise from Intel's PresentMon (bundled), which only runs while a game is
  detected and only watches that game. The CPU temperature needs MSI Afterburner open. On Linux, CPU, RAM and the CPU
  temperature come from the kernel and the GPU from the NVIDIA driver or the amdgpu driver (the Steam Deck's too);
  the FPS comes from gamescope, so it shows in Game Mode (Steam Deck, Bazzite) and not on a desktop. A running Steam
  game (native or Proton) counts as the game. The display gets a new picture every few seconds.
- **Virtual pet**: just the animal on the display, big and calm, with no text. It barely moves (a slow breath, a
  blink, a tail that sways once a loop), so it does not pull your eye; its face and what it holds tell the mood. The
  whole body (the fox stands, the other animals sit) or only the face. The mood follows the time of day, a weekly routine you build (moments with
  days, hours and a mood, such as coffee from 8 to 10 and work from 10 to 22 on weekdays, games at the weekend,
  with a 7x24 view of the week), the weather, a mood you pick (happy, playing, calm, sleepy, asleep, in love, angry,
  sad, surprised, party, gamer, working, coffee, studying, chilling, workout) or all of them together. On top of
  any of them it can dress for the real weather (an umbrella in the rain, a beanie and a scarf in the cold,
  sunglasses in the sun, rain and snow falling around it), play along whenever a game runs (a headset and a
  controller, sweating at low FPS, flames when the PC runs hot) and have surprises (a party on your birthday and on
  Friday nights). No background, a patch of ground or a little landscape. The gamer screen can take turns with it
  during a game (the FPS for some seconds, then the pet). It can be pinned or placed in the playlist.
  At night it sleeps under the moon with fireflies crossing the sky (the fox and the wolf curl up), and one of them
  comes to sit on its nose until a shake of the head scares it off. No fireflies in the rain or the snow. A song or a
  game wakes it up.
- **Generated pets**: one click draws a real animal at random: one of 26 species (fox, fennec, cat, dog, shiba,
  husky, bunny, bear, panda, red panda, raccoon, hamster, mouse, koala, pig, cow, lion, tiger, monkey, squirrel,
  deer, sheep, owl, penguin, frog and more) in one of their coats, with a name. The same animal shows up small on
  the fox clock and the weather, and can be deleted again.
- **Models**: a gallery of ready-made animations, added to the library with one click: the fox's face as emoji
  (happy, in love, asleep, angry, sad, surprised, party, gamer, coffee, chilling, cold, rain), the gray wolf
  standing in nine moods, its little head, dancing with the fox and at the DJ decks, Kitsune & Fodyum (the fox and
  the wolf cuddling, a little kiss, their names scrolling) and little looping scenes (campfire, rain, starry sky,
  fireworks, sunset at sea, aquarium, equalizer, lava lamp, rainbow, code rain, snow, plasma, heart, the little fox).
- **Birthday**: a day and a name in the settings; on that day the display shows a surprise party for a minute when
  the app first sees the day and every half hour after, then gives the screen back. The pet's birthday mood uses
  the same day.
- **Fox timer**: a countdown drawn into a single GIF, so it runs on the display even with the PC off.
- **Show now**: puts any item on the display right away, pausing the playlist until it is sent again.
- **Built-in modes**: 8 clock styles (date, 12/24 h, any color), scrolling text with 16 pixel fonts, 9 animations
  and rainbow color modes, 8 gradient effects with your own colors (sent as GIFs, so the display shows the preview),
  a lamp, timer, stopwatch, scoreboard and music rhythm through the display's microphone.
- **Pixel drawing and animation** at the panel's size, with pencil, eraser, fill, color picker, mirror and undo. A
  timeline holds up to 64 frames: add, duplicate, copy and paste, reorder by dragging, a time per frame, onion skin
  (the frames before and after, faint, under the one being drawn), nudge the whole frame with Shift and the arrows,
  play in the editor and a ping-pong loop. A drawing is shown at once or saved to the library, as a PNG or a GIF.
- **Device controls**: brightness and a power button in the top bar, 180 degree flip, clock sync and a night mode
  that dims the display on a schedule. The display also goes dark when the system turns the monitor off and comes back
  when it wakes (unless you turned it off yourself); live screens stop sending while it is dark.
- **Export** any item as a GIF at 1x, 10x or 20x for sharing.
- **Languages**: Portuguese, English and Spanish, switched from the settings panel.
- **Tray and start at login**: start with Windows (or with your Linux desktop) straight to the tray, minimize or
  close to the tray so the live screens keep running, and quit from the tray menu. Starting the app again brings the
  running window forward.
- **Control from a phone**: turn on "Use from a phone" in the settings and open the app from any browser on the same
  network (scan the QR code, or type the address and the 6-digit code). The phone gets the whole interface in a
  layout made for small screens, and changes show up on both sides as they happen. See
  [Browser remote](#browser-remote).

## Browser remote

The app can serve its own interface to other devices on the local network, so a phone, a tablet or another computer
can drive the display while the app runs (in the tray is fine). It works the same on Windows and Linux.

1. Open **Settings** in the app and turn on **Use from a phone**. A QR code, the address and a 6-digit code appear.
2. On the phone, scan the QR code (it carries the code, so it signs in at once), or open the address and type the
   code. The browser stays signed in after that.
3. **New code** signs every browser out at once. Turning the option off closes every open connection.

What to know:

- It listens on port 47390 on every network interface, and only while the option is on. The first time, Windows asks
  whether to let Kitsune Pixel through the firewall: allow it on private networks. On Linux, a firewall (if there is
  one) needs that port open.
- Plain HTTP, meant for a home network: anyone who sees the code on the screen can sign in, and the traffic is not
  encrypted. Do not forward the port to the internet.
- Wrong codes are limited to a few per minute, and the sign-in cookie only goes to the app's own page. Calls need a
  header other web pages cannot send, so a site open on the phone cannot drive the app.
- On the phone, importing, exporting and the gamer mascot use the phone's own files instead of a dialog on the
  computer. Settings that only matter on the computer (start at login, the tray, the data folder, quitting, the
  remote itself) stay in the app.
- The code and the signed-in browsers (hashed) are kept in `remote.json` in the data folder.

## Android

`KitsunePixel-<version>-Android.apk` runs the same core on a phone (Android 8 or newer, 64-bit ARM): it connects to the
panel by itself, with no PC, and has an interface made for the phone, in Brazilian Portuguese only for now. Open the
file on the phone, allow installing from that source, then allow Bluetooth and notifications. The panel talks to one
device at a time.

## Steam Deck plugin (Decky)

In Game Mode there is no desktop for the app's window, so a [Decky Loader](https://decky.xyz) plugin runs the app's
core without a window and puts its controls in Steam's quick access menu (the `...` button). The same zip works on a
Steam Deck and on other SteamOS-like systems with Decky, such as Bazzite.

- **Keep the display going**: the playlist, live screens and the gamer fox run while Steam runs, also in Game Mode.
- Connect or search for the display, turn it on or off, set the brightness.
- Show the clock, the weather, the gamer fox, the pet, what plays on Spotify and the other live screens right away, or go back to the playlist.
- **Gamer fox in games** pins the gamer screen while a Steam game runs and brings back what was there after. The
  plugin asks Steam which game is open, so only a game you really opened counts.
- Show the fox playing on the machine, or test the game opening.
- **Phone remote**: the same browser remote as the app, with its QR code and code in the menu. **Open the full app**
  shows the whole interface in Steam's browser.

Install `KitsunePixel-decky-<version>.zip` with Decky's developer option "Install plugin from ZIP file".

The plugin and the desktop AppImage share one library (`~/.local/share/kitsune-pixel`) and one Bluetooth link. While
the AppImage is open in Desktop Mode the plugin waits; opening the AppImage while the plugin runs makes the plugin
step aside, and it takes the display back once the AppImage is closed. The plugin runs as the Deck's user (not root);
its core logs to `kitsune-pixel-core.log` in the data folder.

## Install

Get it from the [latest release](https://github.com/K1tsune12/kitsune-pixel/releases/latest).

### Windows

For Windows 10 or 11 (64-bit) with Bluetooth LE:

- **Installer** (`KitsunePixel-<version>-Setup.exe`): installs for your user only, no admin needed, with a Start menu
  shortcut and an uninstaller. Your library and settings are kept in `%APPDATA%\Kitsune Pixel`.
- **Portable** (`KitsunePixel-<version>-Portable.zip`): unzip it anywhere, a USB stick included, and run
  `Kitsune Pixel.exe`. Everything stays in a `data` folder next to it, as long as `portable.txt` is there.

Windows SmartScreen may warn on the first run, since the app is not signed: click "More info", then "Run anyway".

### Linux

`KitsunePixel-<version>-x86_64.AppImage` is one file with everything inside, Qt's web engine included, for x86_64
desktops with BlueZ (any current distribution, SteamOS and Bazzite included). Make it executable and run it:

```bash
chmod +x KitsunePixel-*-x86_64.AppImage
./KitsunePixel-*-x86_64.AppImage
```

On a Steam Deck, use Desktop Mode and keep the file in `~/Applications`. The library, settings and log live in
`~/.local/share/kitsune-pixel` (`$XDG_DATA_HOME`). A `portable.txt` file next to the AppImage keeps them in a `data`
folder there instead. Start at login writes `~/.config/autostart/kitsune-pixel.desktop`. The tray icon needs a
desktop with a system tray (KDE Plasma has one; GNOME needs the AppIndicator extension); without one, closing the
window quits the app instead of hiding it. The display follows the monitor on X11, Wayland and the Deck alike, read
from the kernel's display connectors.

Turn the display on, close the iDotMatrix phone app (the display accepts one connection at a time) and click the
device chip in the top right corner to search for it. No pairing in the system settings is needed: the display shows up as `IDM-`
followed by six characters.

The weather goes online, and so does the Spotify screen's cover on Linux. A CEP is looked up on [ViaCEP](https://viacep.com.br), the city on
[Open-Meteo](https://open-meteo.com) geocoding, and the forecast on the Open-Meteo forecast API. The sky right now
comes from the nearest airport's weather report ([aviationweather.gov](https://aviationweather.gov/data/api/)) when
one is within 30 km, since a forecast model can show a storm while the sun is out. All of them are free and need no
account. On Linux, Spotify gives the cover as an address on its own image servers, and it is downloaded from there
once per song (Windows hands over the picture itself). Nothing else leaves the PC.

## Build from source

Requires Python 3.13 on Windows 10 or 11 with Bluetooth LE (Linux: see below).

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

`-Release` also writes the release files to `dist\release`: the portable zip and the installer, which needs
[Inno Setup 6](https://jrsoftware.org/isinfo.php) (`installer\kitsune-pixel.iss`).

### Linux

Requires Python 3.12 or newer with `venv`, `curl` and an x86_64 machine. From sources, the window runs on Qt
WebEngine (`PyQt6-WebEngine`, installed by `requirements.txt`):

```bash
python3 -m venv .venv-linux
.venv-linux/bin/pip install -r requirements-dev.txt
.venv-linux/bin/python run.py
.venv-linux/bin/python -m pytest
```

`./build_linux.sh` builds `dist/KitsunePixel-<version>-x86_64.AppImage` (PyInstaller, then
[appimagetool](https://github.com/AppImage/appimagetool), downloaded once and checked against its hash). Add
`--install` to copy it to `~/Applications` with a menu entry. The AppImage runs on systems with the same or a newer
glibc than the one it was built on, so the `Linux AppImage` GitHub Actions workflow builds release copies on Ubuntu
22.04.

`./build_decky.sh` builds the Decky plugin, `dist/KitsunePixel-decky-<version>.zip`: the core (`core.py`, without Qt)
as a PyInstaller folder, the backend `decky/main.py` and the quick access panel in `decky/src`. The panel needs
Node.js and pnpm (`cd decky && pnpm install && pnpm run build`); the script builds it when pnpm is there and
otherwise uses an existing `decky/dist/index.js`.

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
| `app/characters.py` | The characters of those screens, the generator of new ones, and what they wear for the weather and the hour |
| `app/scheduler.py` | Pins live screens and plays them in their playlist places |
| `app/weather.py` | CEP and city lookup, current conditions and the next days |
| `app/telemetry.py` | CPU, RAM, NVIDIA and AMD GPU, RivaTuner FPS, CPU temperature, game detection (Windows and Linux) |
| `app/gamescope.py` | The FPS on Linux, asked from gamescope (Steam's Game Mode) |
| `app/pet.py` | The virtual pet screen: moods, routine, time of day, weather and gaming reactions |
| `app/standfox.py` | The fox standing (whole body) and its diamond face |
| `app/standwolf.py` | The gray wolf standing (whole body) and its face |
| `app/couple.py` | Kitsune & Fodyum, the fox and the wolf in love |
| `app/birthday.py` | The birthday settings and its surprise party |
| `app/models.py` | The Models gallery's ready-made animations |
| `app/bigpet.py` | The big pet drawing (whole body or face) and the real animals the generator draws from |
| `app/gamer.py` | The gamer fox drawings |
| `app/devices.py` | Which machine the games run on, its battery, and the fox playing on it |
| `app/audio.py` | Listening to the machine's sound or the microphone: level, bands, beats and tempo |
| `app/dance.py` | The sound screen: animals with gamer headsets dancing to the music |
| `app/nowplaying.py` | What plays now on Spotify, from the system's media controls |
| `app/mpris.py` | The same on Linux: MPRIS on the session bus, and the cover |
| `app/deckify.py` | The same from the Deckify plugin, which plays Spotify without its app |
| `app/moon.py` | The phase of the moon for a date, and its drawing |
| `app/night.py` | The night around a sleeping character: moon, stars, fireflies and the curled-up fox |
| `app/spotify.py` | The Spotify screen: the song, its cover and the fox listening along |
| `app/desktop.py` | Start at login, tray icon, single running copy, following the monitor (Windows and Linux) |
| `app/ui/i18n.js` | Swaps the interface text for the chosen language, using `i18n-data.js` |
| `app/api.py` | The bridge the web UI calls |
| `app/remote.py` | The browser remote: HTTP server, code sign-in, calls and pushed events |
| `app/headless.py`, `core.py` | The app without a window, for the Decky plugin |
| `decky/` | The Decky plugin: backend (`main.py`) and the quick access panel (`src/`) |
| `app/ui/` | The interface (HTML, CSS, plain JavaScript) |
| `tests/` | pytest suite, with fake devices |
| `build_linux.sh`, `packaging/linux/` | The Linux AppImage |
| `build_decky.sh` | The Decky plugin zip |
| `tools/readme_art.py` | Draws the panel animations in `docs/` for this README |

## License

GPL-3.0-or-later, the same as idotmatrix-api-client, which the app is built on. See [LICENSE](LICENSE).

Kitsune Pixel is an independent project and is not affiliated with iDotMatrix.

The release build bundles [PresentMon](https://github.com/GameTechDev/PresentMon) 2.6.1 by Intel, under the MIT
license (Copyright (C) 2017-2024 Intel Corporation). `build.ps1` downloads it and checks its SHA-256.
