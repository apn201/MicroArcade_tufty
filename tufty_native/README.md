# Tufty-native Micro Arcade

This directory is a separate Tufty2350 implementation.  It is deliberately
not compatible with the Atom/M5 terminal client or its protocol.

`apps/tufty_probe/` is the first hardware gate.  It receives one acknowledged,
paced JPEG frame at a time over the known working UDP/20002 route, decodes it
through Badgeware's C-backed image loader, blits it
onto Tufty's RGBA framebuffer and presents it.  It reports actual decode,
blit, present and end-to-end frame timings through serial output.

Run the matching server first:

```powershell
python tufty_native/probe_server.py --host 0.0.0.0 --port 20002 --fps 20 --quality 45
```

Set the PC's Wi-Fi address in `apps/tufty_probe/settings.py`, then install the
app through Disk Mode with `tools/install-tufty-probe.ps1`.

The probe does not launch games.  It is the required measured acceptance gate
for the subsequent Tufty game client.
