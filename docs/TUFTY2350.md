# Tufty2350 port

This repository targets the Pimoroni Tufty2350 Badgeware firmware, not the
original M5Stack AtomS3R firmware.

| | Original AtomS3R client | Tufty2350 port |
| --- | --- | --- |
| CPU and memory | ESP32-S3, 8 MB heap | RP2350B, 16 MB flash, 8 MB PSRAM |
| Display | 128×128 M5GFX; JPEG hardware path | 320×240 4:3 ST7789 framebuffer |
| Input | screen-button plus IMU tilt | five buttons: A/B/C/UP/DOWN; no onboard IMU |
| Rendering | JPEG, raw RGB565 and deflate | raw RGB565 and deflate expanded into Tufty's 32-bit framebuffer |
| App install | UIFlow/serial file upload | Tufty Disk Mode; copy an app folder into `apps` |

The protocol still sends three acceleration fields, set to zero by the Tufty
client for compatibility. The default performance profile is **160×120**,
which Tufty's driver doubles onto its physical 320×240 panel. This reduces the
stream workload by four and targets 20fps; set `FULL_RES = True` and use
`--size 320x240` only when full resolution matters more than motion. It uses
40-pixel tiles, 4:3 letterboxing, the visible DOOM status bar and button-only
controls. It prefers deflate payloads because the stock Tufty firmware does
not expose a streamed JPEG decoder.

## Controls

| Tufty button | Arcade action |
| --- | --- |
| UP / DOWN | forward/back or browse menu |
| A / B | turn left/right |
| B | also fire; select/confirm in menus |
| B twice | USE/open door |
| Hold B | leave a kiosk game and return to the library |
| HOME | Badgeware returns to Tufty's launcher |

## Install and Wi-Fi

1. Double-tap the badge's physical **RESET** button. Windows mounts its Disk
   Mode volume (normally labelled `TUFTY`). Do not use the `RP2350` bootloader
   volume: that is only for `.uf2` firmware updates.
2. Wi-Fi is badge-wide. Edit `secrets.py` at the root of that drive, preserving
   the existing `REGION`, and set:

   ```python
   WIFI_SSID = "your 2.4 GHz SSID"
   WIFI_PASSWORD = "your password"
   REGION = "eu"
   ```

3. In `apps/micro_arcade/settings.py`, set `SERVER_HOST` to the LAN address of
   the PC which runs `service/run.py`. This checkout is configured for
   `192.168.86.109`; change it if the PC joins a different network.
4. From this checkout run:

   ```powershell
   .\tools\install-tufty.ps1
   ```

   The script preserves an existing installed `settings.py`. Add
   `-ForceSettings` only when intentionally replacing that server address.
5. Safely eject the drive. Tufty restarts; choose **Micro Arcade** in its app
   launcher. Run `python service/run.py --source kiosk` on the server PC and
   allow inbound UDP port 20002 through its firewall.

Use `python service/run.py --source test` first when checking the network and
the five button mappings. It renders the raw button state without needing a
game binary.
