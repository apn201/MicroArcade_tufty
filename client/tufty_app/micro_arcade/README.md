# MicroArcade for Tufty2350

Copy this `micro_arcade` directory into the Tufty2350 drive's `apps` folder.
It will appear as **Micro Arcade** in the launcher after safely ejecting the
drive. `icon.png` is the 24×24 launcher artwork; keep it beside
`__init__.py` or Badgeware will show its generic X icon.

The badge reads Wi-Fi credentials from the root `secrets.py` managed by
Badgeware. Copy `settings.example.py` to `settings.py` and set the streaming
PC's address before installing.

Controls: **UP/DOWN** move or browse; **A/C** turn left/right; **B** fires or
selects. Hold **B** to leave a running kiosk game. The physical HOME button
returns to the Tufty launcher.
