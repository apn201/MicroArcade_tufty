# Tufty link and decode bench

A test rig for finding the fastest good-looking way to put PC game video on
the Tufty 2350. A PC server drives test packages; the badge app runs them and
reports every measurement back. Once installed, the badge can be left
running: each new package needs only a server restart, because the server
pushes the current decoders (`device_codecs.py`) to the badge on every
connection.

```
PC  server.py --plan pNNN ──TCP 20003──>  Tufty  apps/tufty_bench
    encoders.py (payloads + simulated       device_codecs.py (viper decoders,
    badge output, PSNR, CRC)                 pushed fresh each session)
    results/<run>/summary.md  <── acks with timings, JSON results, CRC
```

## Install once

1. Double-tap RESET for Badgeware Disk Mode.
2. Run the installer. It keeps an existing badge `settings.py`.

```powershell
.\tufty_native\tools\install-tufty-bench.ps1 -Drive G:
```

3. Check `apps/tufty_bench/settings.py` on the badge has the PC's address,
   with `BENCH_PORT = 20003`. Eject the drive and start **tufty_bench**.

Windows Firewall must allow inbound TCP 20003 for Python. This PC already has
allow rules for python.exe.

## Run a package

```powershell
python .\tufty_native\bench\server.py --plan p001_baseline
```

The badge connects by itself and retries every few seconds, so you can start
the server and the badge in either order. A run writes:

- `results/<stamp>-<plan>/results.jsonl`: one JSON line per test, written as
  each test finishes
- `results/<stamp>-<plan>/summary.md`: the table
- `results/<stamp>-<plan>/device.json`: firmware, clock, Wi-Fi details
- `results/<stamp>-<plan>/samples/*.png`: source frame next to the simulated
  badge output, at 2x (not committed)

Useful options: `--only REGEX` runs a subset, and `--dry` encodes everything
locally and prints sizes and PSNR without a badge.

## Columns

| column | meaning |
|---|---|
| fps, kBps | end to end: PC sends a frame, badge acknowledges after showing it |
| rtt_ms | median time from send to acknowledgement |
| recv_ms | badge: first header byte to last payload byte |
| dec_ms | badge: decoder time |
| pres_ms | badge: `display.update()` |
| wait_ms | badge idle between its ack and the next frame header (starved for data) |
| psnr | simulated badge output against the source frame, dB |
| crc_ok | for lossless decoders, the badge's final framebuffer CRC32 matched the PC simulation exactly |

## Standalone

Hold **A** while starting the app to measure display presentation and
decoder speed on synthetic data with no PC. The results appear on screen and
in `bench_local.json` in the app folder.

## Test on the PC first

`fake_badge.py` runs the real badge app under CPython, with shims for
Badgeware and the viper emitter. Its timings mean nothing, but it proves the
protocol and decoders bit-exactly, through the CRC check, before a package
goes to the badge.

```powershell
python .\tufty_native\bench\server.py --port 20093 --out $env:TEMP\benchfake
python .\tufty_native\bench\fake_badge.py --port 20093
```

## Content

Test footage comes from `content.py`:

- `pan`: a moving, zooming camera over images in `bench/content/`, which is
  git-ignored. With no images there, it pans over a generated night-city
  scene.
- `synth3d`: a textured floor and sky with a turning camera.
- `static`: a still frame.
- `noise`: random pixels.

## Writing a new package

Copy a file in `plans/`. Each test is a dict, filled from `DEFAULTS`:

- `kind`: `local` (decode loop on the badge, no network inside the timing)
  or `stream`
- `enc` and `p`: the encoder and its parameters, from `encoders.ENCODERS`.
  The parameters can select a codec variant.
- display: `mode` (`LORES`/`HIRES`), `vsync`, `framerate`, `present`
- link: `window` (frames in flight), `frames`, `pm` (`none`/`performance`/
  `powersave`/`restore`, the Wi-Fi power save setting)
- badge: `freq` (CPU Hz; 0 restores the boot clock), `poll_sleep` (ms the
  badge loop sleeps), `poll_every` (button poll interval in loops)

A new decoder goes in `device_codecs.py`, with a matching encoder in
`encoders.py`. Prove it with the fake badge first.
