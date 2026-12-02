# Native Tufty Micro Arcade

This is the active Tufty 2350 implementation. It is not an M5/Atom client
with a few board checks added.

- The badge runs `apps/tufty_arcade` in Badgeware **LORES** mode: a 160×120
  surface that the Tufty driver doubles to its 320×240 panel.
- The PC runs `service/run.py` for the arcade (DOOM, DOSBox, kiosk menu,
  demo reel), or `capture/app.py` (Tufty Cast) for any window or screen.
  Both speak the native TCP protocol on port 20002.

## Protocol v2

The badge's hello says version 2. From then on:

- Every new, changed frame is one 256-colour PNG at the picture's own size,
  at most 160×120. A 16:9 picture is 160×90. The badge centres it and clears
  the bars when the size changes.
- An unchanged screen costs only a heartbeat (encoding 5, no payload).
  Three seconds of silence make the badge reconnect.
- At most two frames are unacknowledged. Each acknowledgement carries the
  badge's decode and present times, and Tufty Cast turns them into a delay
  readout.
- Frames are capped at 60 fps (`--fps`). A frame of 256 colours or fewer, as
  in DOS games and menus, arrives exactly; others get an adaptive octree
  palette.

A version 1 badge app still gets the original stream: a raw 160×120 keyframe
followed by changed 20×20 XRGB tiles. The service can therefore be updated
before the badge.

## Core 1

The badge decodes each PNG on core 0, which takes about 10–12 ms, while core 1
presents the previous frame, which takes about 7 ms. Badgeware has no
`_thread`, but its PicoVector graphics library runs a job worker on core 1
(`PV_DUAL_CORE`). `apps/tufty_arcade/core1.py`:

1. Finds the worker's statics, `pv_go`, `pv_job` and `pv_done`. Each large
   blit is one job, so diffing SRAM around a few blits reveals them.
2. Copies `core1.bin` (722 bytes, position independent, built with zig from
   `bench/core1/core1.c`) into the unused tail of the framebuffer. The
   framebuffer is sized for HIRES, so in LORES that tail is free fast SRAM.
   The two back buffers live there too.
3. Plants the job as `pv_job.gen_fn` and wakes core 1 with SEV, emitted
   through MicroPython's inline assembler. The job converts the back buffer to
   the panel's pixel-doubled RGB565 and feeds the display PIO through the
   driver's own DMA channel, the same work `display.update()` does.

Core 1 starts a job within about 25 µs. If discovery fails, `Core1.ok` is
False and the app falls back to `display.update()`.

## Measured

On the bench in [bench/](bench/README.md), with all results committed:

| Path | fps |
|---|---|
| 160×90 PNG, core 1 presenting | 68 sustained over 600 frames |
| 160×90 PNG, one core | 51 |
| 160×120 PNG, core 1 presenting | 53 |
| raw tiles, v1 | 19.9 |

On real titles, DOOM reaches about 30 fps, limited by its own 35 fps. DOS
titles run as fast as js-dos renders them, about 12 fps.

## Controls

| Tufty control | Arcade input |
|---|---|
| A | left |
| B | fire; select/confirm in the menu |
| UP / DOWN | forward / back; menu navigation |
| C | right |
| Hold B | return to the kiosk menu |

Games can override their ordinary key mapping through their `keys` entry in
the library. Tufty Cast maps the buttons to keys per game profile.

## Run

On the PC:

```powershell
python .\tufty_native\service\run.py --source kiosk
```

Allow inbound **TCP** 20002 in Windows Firewall. The old UDP/M5 server and
Tufty Cast must not occupy that port at the same time.

On the mounted badge drive, edit (or keep) `apps/micro_arcade/settings.py`:

```python
SERVER_HOST = "192.168.86.109"
SERVER_PORT = 20002
```

Then install from this checkout:

```powershell
.\tufty_native\tools\install-tufty-arcade.ps1 -Drive G:
```

The installer copies `__init__.py`, `core1.py` and `core1.bin`. It keeps the
existing `settings.py` unless you pass `-ForceSettings`. Wi-Fi stays in the
Tufty drive's root `secrets.py`.

`tools/arcade_v2_check.py` speaks protocol v2 from the PC, so you can check
the service without a badge.

## Also here

- `capture/`: Tufty Cast, which streams a window or the whole screen, with
  game profiles ([README](capture/README.md)).
- `bench/`: the link and decode bench, its committed results and the core 1
  job source ([README](bench/README.md)).
