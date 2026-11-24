"""MicroArcade connection settings for Tufty2350.

Copy this file to settings.py in the same app directory and set SERVER_HOST.
Wi-Fi credentials belong in the badge-wide /secrets.py file, not here.
"""

SERVER_HOST = "192.168.1.10"  # address of the PC running service/run.py
SERVER_PORT = 20002
TOKEN = ""                     # must match service/run.py --token, if set

INPUT_PERIOD_MS = 33
DISPLAY_FPS = 30
DEBUG = False
