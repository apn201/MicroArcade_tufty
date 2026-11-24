# Tufty JPEG probe

This app is a hardware benchmark, not Micro Arcade.  It needs Badgeware 3.1.1
or newer because the test uses JPEG loading from a memory buffer.

Set `SERVER_HOST` in `settings.py`.  Wi-Fi credentials remain in the
badge-wide `/secrets.py` file.

Serial output reports receive, JPEG decode, C blit and display-present timing
every five seconds.  Do not tune quality or FPS before collecting that report.
