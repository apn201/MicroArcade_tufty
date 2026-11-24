# Tufty-native Micro Arcade

This directory is a separate Tufty2350 implementation.  It is deliberately
not compatible with the Atom/M5 terminal client or its protocol.

`apps/tufty_probe/` is the original UDP Wi-Fi/button control.  It proved the
route, framebuffer and input mapping, but its six-datagram full-frame JPEGs
lose fragments on this badge.  It is not the video transport.

`apps/tufty_tcp_probe/` is the full-screen gate.  It uses the same numeric
port, 20002, over reliable TCP and uses the Badgeware non-blocking socket
pattern (`connect`, `write`, `readinto`).  The server sends the next JPEG only
after the badge has decoded, displayed and acknowledged the current frame.

Run the matching server first:

```powershell
python tufty_native/tcp_probe_server.py --host 0.0.0.0 --port 20002 --fps 20 --quality 45
```

Set the PC's Wi-Fi address in `apps/tufty_tcp_probe/settings.py`, then install
the app through Disk Mode with `tools/install-tufty-tcp-probe.ps1`.  Stop the
UDP server before running the TCP server.

The probe does not launch games.  It is the required measured acceptance gate
for the subsequent Tufty game client.
