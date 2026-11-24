# Tufty-native rebuild

This is a Tufty-only implementation.  It does not share a client, protocol,
or rendering path with the M5/Atom project.

## Verified platform contract

* Badgeware's Tufty framebuffer is 320 x 240 **RGBA8888** in internal SRAM
  (307,200 bytes).  `screen.raw` is its byte interface: `R, G, B, A`.
* The ST7789 panel receives RGB565 only inside the firmware's PIO/DMA display
  driver.  Application code must not write RGB565 directly into `display`.
* `display.update()` is a full-frame DMA presentation.  On current firmware,
  VSYNC takes about 7.7 ms, leaving a practical 50 fps presentation ceiling
  before decoding and network work.
* The five controls are `BUTTON_A`, `BUTTON_B`, `BUTTON_C`, `BUTTON_UP`, and
  `BUTTON_DOWN`, polled with `badge.poll()` and read via `badge.held()`.
* Stable Badgeware 3.1.1 retains USB Disk Mode.  The 4.x IDE preview does not,
  so it is not a deployment target for this project.

## Architecture

The badge stays a Badgeware application, but all application code is written
for Tufty only.  The PC service gets a separate `tufty_service` entry point;
the Atom/M5 service and protocol are not compatibility constraints.

```
PC game source -> changed native XRGB rectangles -> TCP/20002 latest frame
                                                   |
Tufty buttons <----------- compact input records --+
                                                   |
Badgeware socket -> direct C-level `screen.raw` copy -> display.update
```

TCP/20002 is deliberate: UDP/20002 proved the route but lost multi-datagram
frames. The server holds one latest frame and waits for its acknowledgement
before producing another, so a slow badge drops stale source frames rather
than accumulating latency.

## Measured milestones

1. Install a safe Tufty diagnostic app, not a game client.  It confirms the
   exact firmware version, `screen.raw` length/format, button masks, Wi-Fi
   throughput, JPEG decode time, blit time and display presentation time.
2. Benchmark JPEG, direct XRGB and deflated XRGB at both 320x240 and Tufty's
   pixel-doubled 160x120. Record mean, p95 and worst frame time plus
   input-to-server delay. Use JPEG only where its measured cost wins.
3. Connect the direct-rectangle viewer to the game menu only. Verify Up/Down navigation,
   B-select and hold-B return-to-menu with a server input trace.
4. Connect the game sources and select raw, deflate or static JPEG rectangles
   from the actual p95 measurement. 20 fps is accepted only when 50 ms p95
   end-to-end is demonstrated on the badge; otherwise the measured sustainable
   rate is the configured rate.

## Delivery safeguards

* Do not install a streaming client until milestone 1 has produced a hardware
  report.
* Keep the previous Badgeware app recoverable through Disk Mode and HOME.
* Firmware updates are separate from app installation.  Back up the badge
  filesystem before considering the stable 3.1.1 `with-filesystem` UF2.
* A native C++/UF2 client is a fallback only if the benchmark shows Badgeware's
  C-backed JPEG path cannot meet the target.  It would change the deployment
  model, so it is not assumed.
