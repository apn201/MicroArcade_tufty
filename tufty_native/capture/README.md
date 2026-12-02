# Tufty Cast

Stream any game window on this PC to the Tufty 2350, and play it with the
badge's buttons.

```powershell
python .\tufty_native\capture\app.py
```

1. Pick the game window, or **Entire screen** for a fullscreen game, and
   choose **Fit** or **Fill**. With Entire screen, keys go to whatever window
   is in front.
   The two picture modes:
   - **Fit** keeps the whole picture, so a 16:9 game shows as 160×90 with
     black bars.
   - **Fill** crops the picture to 4:3, so it fills 160×120.
2. Set which keyboard key each badge button presses.
3. Press **Start**, then launch **Micro Arcade** on the badge.

The badge app is the arcade app v2 (`tufty_native/apps/tufty_arcade`). It
connects to TCP 20002, so stop `tufty_native/service/run.py` while casting.

## Game profiles

A profile saves everything for one game: what to capture, Fit or Fill, the
key mapping, the focus option and the tuning (FPS cap, capture width,
capture backend, frames in flight). Use **Save as...** to save the current
settings. Picking a window whose title matches a profile selects that
profile. Profiles are stored in `profiles.json`, which is not committed;
`profiles.example.json` has a Cyberpunk 2077 starter.

When the stream lags, set **Frames in flight** to 1. With 2, a frame can
wait behind the previous one whenever the badge falls behind. The status
line shows the measured delay from send to shown.

There is also a headless mode with no window:

```powershell
python .\tufty_native\capture\app.py --profile "Cyberpunk 2077" --headless
python .\tufty_native\capture\app.py --window screen1 --headless --keys "A=a,C=d,UP=w,DOWN=s,B=space"
```

## How it works

- `dxgrab.py` captures the screen through DXGI Desktop Duplication (the
  `dxcam` package): the composed desktop at the display's refresh rate, and
  only when something changed. Without `dxcam`, or if duplication is lost,
  `winapi.py` falls back to GDI `StretchBlt`.
- `winapi.py` lists windows and monitors and sends keys with `SendInput`
  using hardware scan codes, which games read.
- `source.py` wraps the window as a Micro Arcade frame source (the same
  contract DOOM and DOSBox use). It also maps the badge buttons to keys.
- The unchanged arcade server (`tufty_native/service/native_arcade.py`) scales
  each frame to fit 160×120 and sends it to the badge as a 256-colour PNG.
  It sends only frames that changed.
- On the badge, core 0 decodes while core 1 presents the previous frame. The
  bench (`tufty_native/bench`) measured 68 fps for 160×90 and 53 fps for
  160×120.

## Limits of this first version

- Capture reads what is on screen, so the window must be visible: not covered
  and not minimised. Run fullscreen games in **borderless** mode.
- GDI needs 40–50 ms to read a 1080p screen, about 21 fps. Install `dxcam`
  (`pip install dxcam`) for GPU capture at 60 fps. The status line shows
  which backend is in use (`dxgi` or `gdi`).
- Keys go to the foreground window only. They are not sent while the game is
  unfocused, unless you untick the focus option or pass `--keys-always`.
- Games built for a gamepad would do better with a virtual Xbox controller
  (ViGEmBus + `vgamepad`), which is not installed yet.
