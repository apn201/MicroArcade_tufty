"""A window on this PC as a Micro Arcade frame source.

WindowSource implements the same contract as the DOOM and DOSBox sources
(service/microstream/sources/base.py), so the unchanged arcade server and
badge app stream it: the server scales each capture to fit the Tufty's
160x120 screen (a 16:9 game becomes 160x90) and sends it as a 256-colour PNG.

ButtonKeyProfile turns the badge's five buttons into keyboard keys for the
game window.
"""

import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "service"))

from microstream import protocol as P  # noqa: E402

import winapi  # noqa: E402

try:  # GPU capture (DXGI Desktop Duplication): ~60 fps instead of GDI's ~21
    from dxgrab import DxGrabber  # noqa: E402
except ImportError:
    DxGrabber = None

# badge button (as the arcade server maps it) -> default key
DEFAULT_KEYS = {
    "A": "left",      # P.BTN_LEFT
    "C": "right",     # P.BTN_RIGHT
    "UP": "up",       # P.BTN_UP
    "DOWN": "down",   # P.BTN_DOWN
    "B": "space",     # P.BTN_FIRE
}
BUTTON_BITS = {"A": P.BTN_LEFT, "C": P.BTN_RIGHT, "UP": P.BTN_UP,
               "DOWN": P.BTN_DOWN, "B": P.BTN_FIRE}


class ButtonKeyProfile:
    def __init__(self, keys=None):
        self.set_keys(keys or DEFAULT_KEYS)

    def set_keys(self, keys):
        self.map = {BUTTON_BITS[b]: winapi.vk_code(k) for b, k in keys.items() if k}

    def held_keys(self, buttons, accel, state, now_ms):
        return {vk for bit, vk in self.map.items() if buttons & bit}


class WindowSource:
    name = "window"
    pixel_aspect = 1.0
    key_width = 2

    def __init__(self, target, mode="fit", fps=60, grab_width=320, only_when_focused=True,
                 backend="auto"):
        # target: a window handle, or ("monitor", (left, top, width, height))
        if isinstance(target, tuple):
            self.hwnd, self.screen_rect = None, target[1]
            only_when_focused = False     # keys go to whatever is in front
        else:
            self.hwnd, self.screen_rect = target, None
        self.mode = mode                  # "fit" letterboxes, "fill" crops to 4:3
        self.period = 1.0 / fps
        self.grab_width = grab_width      # GDI downscales to this, the server to 160
        self.only_when_focused = only_when_focused
        self.backend = "dxgi" if backend in ("auto", "dxgi") and DxGrabber else "gdi"
        self.grabber = None
        self.width = self.height = 0
        self.default_crop = None
        self.next_at = 0.0
        self.frames = 0
        self.keys_sent = 0
        self.held = set()
        self.capture_ms = 0.0
        self._latest = None
        self._lock = threading.Lock()
        self._running = False
        self._thread = None

    # geometry ------------------------------------------------------

    def _rebuild(self):
        rect = self.screen_rect or winapi.client_rect(self.hwnd)
        if rect is None or rect[2] < 16 or rect[3] < 16:
            return False
        w = self.grab_width
        h = max(2, round(w * rect[3] / rect[2]))
        if self.grabber and (self.grabber.out_w, self.grabber.out_h) == (w, h):
            return True
        if self.grabber:
            self.grabber.close()
        grabber_class = DxGrabber if self.backend == "dxgi" else winapi.Grabber
        self.grabber = grabber_class(self.hwnd, w, h, rect=self.screen_rect)
        self.width, self.height = w, h
        if self.mode == "fill" and w * 3 > h * 4:            # wider than 4:3: crop sides
            cw = round(h * 4 / 3)
            self.default_crop = ((w - cw) // 2, 0, cw, h)
        else:
            self.default_crop = None
        return True

    def geometry(self):
        return self.width, self.height, self.default_crop, 1.0

    # source contract ------------------------------------------------

    def start(self):
        # Capture on its own thread: a GDI screen read takes 40-50 ms at
        # 1080p, which would otherwise stall sending and button handling.
        # The grabber's GDI objects are created and used on that thread only.
        rect = self.screen_rect or winapi.client_rect(self.hwnd)
        if rect:
            self.width = self.grab_width
            self.height = max(2, round(self.grab_width * rect[3] / rect[2]))
        self._running = True
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def _capture_loop(self):
        try:
            while self._running:
                now = time.perf_counter()
                if now < self.next_at:
                    time.sleep(min(0.002, self.next_at - now))
                    continue
                self.next_at = now + self.period
                if not self._rebuild():
                    time.sleep(0.05)
                    continue
                t0 = time.perf_counter()
                try:
                    rgb = self.grabber.grab()
                except Exception:
                    if self.backend != "dxgi":
                        raise
                    # Desktop Duplication can be lost (mode change, secure
                    # desktop, exclusive fullscreen): fall back to GDI
                    self.grabber.close()
                    self.grabber = None
                    self.backend = "gdi"
                    continue
                self.capture_ms = (time.perf_counter() - t0) * 1000
                if rgb is not None:
                    with self._lock:
                        self._latest = rgb
        finally:
            if self.grabber:
                self.grabber.close()
                self.grabber = None

    def poll(self):
        with self._lock:
            rgb, self._latest = self._latest, None
        if rgb is None:
            return None
        self.frames += 1
        return rgb, P.STATE_LEVEL

    def send_key(self, pressed, key):
        if pressed:
            if self.only_when_focused and not winapi.is_foreground(self.hwnd):
                return
            self.held.add(key)
        else:
            if key not in self.held:
                return
            self.held.discard(key)
        winapi.send_key(key, bool(pressed))
        self.keys_sent += 1

    def set_raw_input(self, buttons, accel):
        pass

    def fileno(self):
        return None

    def alive(self):
        g = self.grabber
        return g is None or g.alive()

    def stop(self):
        for key in list(self.held):
            winapi.send_key(key, False)
        self.held.clear()
        self._running = False
        if self._thread:
            self._thread.join(timeout=1)
