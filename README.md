# Micro Arcade for Pimoroni Tufty 2350

Micro Arcade is a thin arcade terminal: games, DOSBox and the kiosk menu run
on a PC; a Tufty2350 receives the current screen and returns its physical
button state over Wi-Fi.

This checkout is Tufty-native. It uses the badge's fast retained framebuffer,
a 160x120 logical arcade surface pixel-doubled to the 320x240 display, TCP and
raw dirty tiles. It does not use the former M5/Atom UDP client protocol.

## What runs where

```
Tufty2350 Badgeware app <- TCP dirty XRGB tiles -> Windows PC
  160x120 retained framebuffer                    game source / kiosk / DOSBox
  physical A/B/C/UP/DOWN buttons                  library and demo reel
```

The PC service sends a full raw keyframe at connection/reconnection, then only
the 20x20 tiles that differ from the badge's retained frame. The client
automatically retries a missing/restarted server and never applies tiles until
it has a new keyframe.

## Measured target

The Tufty benchmark reached 19.9 fps for a 160x120 animated dirty-tile scene:
about 151 kB/s, 14.5 ms tile repair and 12.8 ms display presentation. This is
the transport used by the arcade service. A whole 160x120 raw frame needs
about 75 kB, so full-motion video remains link-limited; the native service
uses a bounded two-frame window rather than allowing seconds of stale video to
accumulate.

## Controls

| Tufty button | Arcade meaning |
|---|---|
| A | left |
| C | right |
| B | fire, enter, select / OK |
| UP / DOWN | forward / backward; browse the menu |
| hold B | leave the current title and return to the menu |

The existing game-library `keys` data continues to describe per-game DOS
controls. The kiosk and demo reel remain server-side.

## Run

Start the native service on the PC:

```powershell
python .\tufty_native\service\run.py --source kiosk
```

Allow inbound **TCP port 20002** in Windows Firewall. Do not run the retired
UDP service on the same port.

Put the PC's Wi-Fi address in the badge's existing
`apps/micro_arcade/settings.py`:

```python
SERVER_HOST = "192.168.86.109"
SERVER_PORT = 20002
```

To install the app while the Tufty is in Disk Mode:

```powershell
.\tufty_native\tools\install-tufty-arcade.ps1
```

The installer updates only the application code and preserves the badge's
`settings.py` and launcher icon. Wi-Fi remains in the badge-root `secrets.py`.

The detailed native implementation and benchmark notes are in
[tufty_native/README.md](tufty_native/README.md).

## Game data

Game data is deliberately not included. Configure the existing kiosk library
to point at your own eXoDOS collection or game bundles. The service filters
unavailable entries before showing the menu.

## License

GPL-2.0. Games, WADs, videos and eXoDOS data are not included and remain the
property of their respective owners.
