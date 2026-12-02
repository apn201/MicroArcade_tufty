"""GPU screen capture for Tufty Cast through DXGI Desktop Duplication (dxcam).

GDI needs 40-50 ms to read a 1080p screen back from the GPU, so it tops
out near 21 fps.  Desktop Duplication hands over the composed desktop as a
GPU texture at the display's refresh rate, and only when something changed:
an unchanged screen costs nothing, and grab() returns None.

Like GDI it captures what is on screen, so a window must be visible.  Create
and use a DxGrabber on one thread only (it owns a D3D11 device).
"""

import numpy as np
from PIL import Image

import dxcam

import winapi


class DxGrabber:
    def __init__(self, hwnd, out_w, out_h, rect=None):
        self.hwnd = hwnd                  # None: fixed screen rect
        self.rect = rect
        self.out_w, self.out_h = out_w, out_h
        self.monitors = winapi.list_monitors()
        self.cam = None
        self.cam_index = None

    def _camera_for(self, rect):
        # the monitor holding the rectangle's centre
        cx, cy = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
        for i, (_n, (mx, my, mw, mh)) in enumerate(self.monitors):
            if mx <= cx < mx + mw and my <= cy < my + mh:
                break
        else:
            i = 0
        if self.cam_index != i:
            if self.cam is not None:
                self.cam.release()
            self.cam = dxcam.create(output_idx=i, output_color="RGB")
            self.cam_index = i
        return self.monitors[i][1]

    def alive(self):
        if self.hwnd is None:
            return True
        return bool(winapi.user32.IsWindow(self.hwnd)) and not winapi.user32.IsIconic(self.hwnd)

    def grab(self):
        rect = self.rect if self.hwnd is None else winapi.client_rect(self.hwnd)
        if rect is None or rect[2] < 2 or rect[3] < 2:
            return None
        mx, my, mw, mh = self._camera_for(rect)
        left = max(0, rect[0] - mx)
        top = max(0, rect[1] - my)
        right = min(mw, rect[0] - mx + rect[2])
        bottom = min(mh, rect[1] - my + rect[3])
        if right - left < 2 or bottom - top < 2:
            return None
        frame = self.cam.grab(region=(left, top, right, bottom))
        if frame is None:
            return None                   # nothing on screen changed
        img = Image.fromarray(frame)
        k = max(1, min(img.width // self.out_w, img.height // self.out_h))
        if k > 1:
            img = img.reduce(k)           # integer box filter, fast
        if img.size != (self.out_w, self.out_h):
            img = img.resize((self.out_w, self.out_h), Image.BOX)
        return np.asarray(img)

    def close(self):
        if self.cam is not None:
            self.cam.release()
            self.cam = None
