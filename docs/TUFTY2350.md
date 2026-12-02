# Tufty2350 deployment

This is the only supported device target for this checkout.

1. Double-tap the Tufty's physical RESET button to enter Badgeware Disk Mode.
   Windows mounts the `Tufty2350` drive; do not use the `RP2350` bootloader
   drive for application installation.
2. Keep Wi-Fi credentials in the mounted drive's root `secrets.py`:

   ```python
   WIFI_SSID = "your 2.4 GHz network"
   WIFI_PASSWORD = "your password"
   REGION = "eu"
   ```

3. Set `SERVER_HOST` in `apps/micro_arcade/settings.py` to the PC's LAN
   address. The local development PC is `192.168.86.109`.
4. From the repository run:

   ```powershell
   .\tufty_native\tools\install-tufty-arcade.ps1
   ```

5. Safely eject the drive, choose **Micro Arcade** in Badgeware, and run:

   ```powershell
   python .\tufty_native\service\run.py --source kiosk
   ```

The client reconnects automatically when this TCP server is started or
restarted. Frames arrive as 256-colour PNGs; core 1 presents them while core
0 decodes the next one, and the status screen shows **core1 on**. The
installer copies `core1.py` and `core1.bin` alongside the app.

For modern games, run Tufty Cast instead of the service (same port):

```powershell
python .\tufty_native\capture\app.py
```

Controls: A left, C right, B fire/select, UP/DOWN forward/back or menu
navigation, hold B to leave a game.
