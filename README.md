# Micro Arcade for Pimoroni Tufty 2350

Micro Arcade is a thin arcade terminal. The games run on a PC: DOOM, DOS
titles through DOSBox, the kiosk menu, and with **Tufty Cast** any modern
game window. A Tufty 2350 shows the picture and sends its button presses
back over Wi-Fi.

This checkout is Tufty-native. The badge draws on a 160×120 surface that its
display driver doubles to the 320×240 panel. One core receives and decodes
each frame while the other core puts the previous one on screen. It does not
use the former M5/Atom UDP client protocol.

<p>
  <img src="docs/images/tufty-retro-game.jpg" alt="Tufty 2350 in the C64-style front cover, showing a DOS game streamed from the PC" width="49%">
  <img src="docs/images/tufty-cyberpunk.jpg" alt="Cyberpunk 2077 streamed to the Tufty 2350 with Tufty Cast" width="49%">
</p>

- Front cover, 3D printable: [Tufty Micro Arcade, C64 inspired front cover](https://www.printables.com/model/1928753-tufty-micro-arcade-c64-inspired-front-cover-for-pi) on Printables
- Video: [Tufty 2350 Micro Arcade: C64-Style Faceplate](https://www.youtube.com/watch?v=N-Dd11FqQ7A)
- Video: [Tufty 2350 Micro Arcade: C64-Style Faceplate + Retro PC Games](https://www.youtube.com/watch?v=DVUg87K632A)

## What runs where

```
Tufty 2350 (Badgeware app)        <- TCP 20002: 256-colour PNG frames ->   Windows PC
  core 0: Wi-Fi receive + decode    -> button state (30/s)             ->   arcade service (DOOM, DOSBox,
  core 1: present previous frame                                              kiosk, demo reel)
  A / B / C / UP / DOWN                                                       or Tufty Cast (a window
                                                                              or the whole screen)
```

The PC scales every new frame to fit 160×120 and sends it as one 256-colour
PNG, at the picture's own size; the badge centres it. When nothing changes,
only a heartbeat is sent. At most two frames are in flight, so the picture
never falls seconds behind.

On the badge, core 0 decodes each PNG into a back buffer while core 1 sends
the previous one to the display. Badgeware gives MicroPython no threads, so
core 1 is reached through PicoVector's own core 1 worker: the app plants a
small machine-code job there, built with zig. If that fails, the app draws
the ordinary way. [NOTES.md](NOTES.md) and
[tufty_native/README.md](tufty_native/README.md) explain how.

## Measured

| | frames per second on the badge |
|---|---|
| Bench peak, 160×90 PNG, core 1 presenting | 68 sustained (77 on a 3D scene) |
| Bench, full 160×120 PNG | 53 |
| DOOM through the arcade service | about 30 (DOOM itself renders 35) |
| DOS titles through DOSBox | 11–14, as fast as the emulator renders |
| Cyberpunk 2077 through Tufty Cast | 16–25, limited by PC capture while the game runs |

Without core 1 the same 160×90 stream reached 51 fps. The old raw-tile
transport managed 19.9 fps. Every number comes from the bench in
[tufty_native/bench](tufty_native/bench/README.md), whose results are
committed.

## Controls

| Tufty button | Arcade meaning |
|---|---|
| A | left |
| C | right |
| B | fire, enter, select / OK |
| UP / DOWN | forward / backward; browse the menu |
| hold B | leave the current title and return to the menu |

The game library's `keys` data describes per-game DOS controls. The kiosk and
demo reel run on the PC. In Tufty Cast, each button presses a keyboard key
you choose, and game profiles save the mapping.

## Run the arcade

Start the service on the PC:

```powershell
python .\tufty_native\service\run.py --source kiosk
```

Allow inbound **TCP port 20002** in Windows Firewall. Do not run the retired
UDP service, or Tufty Cast, on the same port at the same time.

Put the PC's Wi-Fi address in the badge's `apps/micro_arcade/settings.py`:

```python
SERVER_HOST = "192.168.86.109"
SERVER_PORT = 20002
```

Double-tap RESET for Disk Mode, then install the app:

```powershell
.\tufty_native\tools\install-tufty-arcade.ps1 -Drive G:
```

The installer copies the app, `core1.py` and the core 1 job `core1.bin`. It
keeps the badge's `settings.py` and launcher icon. Wi-Fi settings stay in the
badge-root `secrets.py`. The status screen shows **core1 on** when the second
core is in use.

The service still sends the old raw tiles to an older badge app, so the PC
can be updated first.

## Stream a modern game: Tufty Cast

```powershell
pip install dxcam            # optional: GPU capture at 60 fps instead of ~21
python .\tufty_native\capture\app.py
```

Pick a game profile, a window, or **Entire screen**. Choose Fit (16:9 shows as
160×90) or Fill (crop to 4:3), map the buttons to keys, and press **Start**.
Then open Micro Arcade on the badge. Run fullscreen games in borderless mode.
The status line shows the delay from sending a frame to the badge showing it;
set **Frames in flight** to 1 if it lags. More is in
[tufty_native/capture/README.md](tufty_native/capture/README.md).

## Repository map

| Path | What it is |
|---|---|
| `tufty_native/service` | the arcade server: protocol v2 PNG frames, v1 tiles for old apps |
| `tufty_native/apps/tufty_arcade` | the badge app, with `core1.py` |
| `tufty_native/capture` | Tufty Cast, the PC screen capture client |
| `tufty_native/bench` | the link and decode bench, its results and the core 1 job source |
| `service/microstream` | shared game sources (DOOM, DOSBox, video), kiosk and input profiles |
| `server` | DOOM (doomgeneric) and js-dos builds |
| `docs/TUFTY2350.md` | deploying to the badge |

## Game data

Game data is deliberately not included. Point the kiosk library at your own
eXoDOS collection or game bundles; the service leaves out entries it cannot
find. Tufty Cast streams games you already have installed.

## License

GPL-2.0. Games, WADs, videos and eXoDOS data are not included and remain the
property of their respective owners.
