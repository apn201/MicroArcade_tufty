"""MicroArcade connection settings for Tufty2350.

Copy this file to settings.py in the same app directory and set SERVER_HOST.
Wi-Fi credentials belong in the badge-wide /secrets.py file, not here.
"""

SERVER_HOST = "192.168.1.10"  # address of the PC running service/run.py
SERVER_PORT = 20002
TOKEN = ""                     # must match service/run.py --token, if set

INPUT_PERIOD_MS = 33
DISPLAY_FPS = 30
# False is the default performance profile: 160x120 hardware-scaled to the
# physical 320x240 panel. Set True only when prioritising full resolution over
# frame rate, and start the server with --size 320x240 too.
FULL_RES = False
DEBUG = False
