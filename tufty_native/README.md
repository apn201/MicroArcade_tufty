# Native Tufty Micro Arcade

This is the active Tufty2350 implementation.  It is not an M5/Atom client
with a few board checks added.

- The badge runs `apps/tufty_arcade/__init__.py` in Badgeware **LORES** mode:
  a 160x120 XRGB retained framebuffer, pixel-doubled by the Tufty driver to
  its 320x240 panel.
- The PC runs `service/run.py`.  It uses the existing game launchers, kiosk
  menu, library and demo-reel data, but sends the separate native TCP protocol
  on port 20002.
- Each connection starts with a 160x120 raw keyframe.  Later frames contain
  only changed 20x20 XRGB tiles.  Restarting either endpoint opens a new TCP
  session and forces a new keyframe, so it cannot continue from stale tile
  state.

The measured tile path reaches 19.9fps on the target badge at about 151kB/s.
Full-frame raw animation remains link-limited; the server deliberately keeps a
bounded two-frame window rather than accumulating latency.

## Controls

| Tufty control | Arcade input |
|---|---|
| A | left |
| B | fire; select/confirm in the menu |
| UP / DOWN | forward / back; menu navigation |
| C | right |
| Hold B | return to the kiosk menu |

Games can override their ordinary key mapping through their existing `keys`
entry in the library.

## Run

On the PC:

```powershell
python .\tufty_native\service\run.py --source kiosk
```

The server uses TCP port 20002.  Allow inbound **TCP** 20002 in Windows
Firewall.  The old UDP/M5 server must not occupy that port.

On the mounted badge drive, edit (or preserve) `apps/micro_arcade/settings.py`:

```python
SERVER_HOST = "192.168.86.109"
SERVER_PORT = 20002
```

Then install from this checkout:

```powershell
.\tufty_native\tools\install-tufty-arcade.ps1
```

The installer overwrites only `__init__.py` and preserves the existing
`settings.py` unless `-ForceSettings` is explicitly passed.  Wi-Fi remains in
the Tufty drive's root `secrets.py`.
