"""Windows capture and keyboard injection for Tufty Cast, with ctypes only.

Capture copies the window's client area from the screen with GDI StretchBlt
in HALFTONE mode, so Windows does the downscaling and only a small bitmap
crosses into Python.  It sees whatever is on screen, which includes DirectX
games in windowed and borderless modes, but not a covered or minimised
window.  Exclusive fullscreen games should be switched to borderless.

Keyboard input uses SendInput with hardware scan codes, which games read
(many ignore virtual-key-only events).  Input goes to the foreground
window, so the game must have focus.
"""

import ctypes
from ctypes import wintypes

import numpy as np

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

try:  # physical pixels, not DPI-scaled ones
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
except (OSError, AttributeError):
    try:
        user32.SetProcessDPIAware()
    except AttributeError:
        pass

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
HALFTONE = 4
DIB_RGB_COLORS = 0
BI_RGB = 0

user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetBrushOrgEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
gdi32.StretchBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.DWORD]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def window_title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def client_rect(hwnd):
    """(left, top, width, height) of the client area in screen pixels."""
    rc = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rc)):
        return None
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, rc.right - rc.left, rc.bottom - rc.top


def list_windows(min_size=160):
    """Visible top-level windows with a title, largest first."""
    found = []

    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            title = window_title(hwnd)
            rect = client_rect(hwnd)
            if title and rect and rect[2] >= min_size and rect[3] >= min_size // 2:
                found.append((hwnd, title, rect))
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    found.sort(key=lambda w: -w[2][2] * w[2][3])
    return found


MonitorEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                     ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)


def list_monitors():
    """[(index, (left, top, width, height))] of every monitor."""
    found = []

    def cb(_hmon, _hdc, rect, _lparam):
        r = rect.contents
        found.append((len(found) + 1, (r.left, r.top, r.right - r.left, r.bottom - r.top)))
        return True

    user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
    return found


def find_window(substring):
    sub = substring.lower()
    for hwnd, title, rect in list_windows():
        if sub in title.lower():
            return hwnd, title
    return None, None


class Grabber:
    """Copies a window's client area (hwnd) or a fixed screen rectangle
    (hwnd None, rect given), downscaled by GDI, into numpy RGB."""

    def __init__(self, hwnd, out_w, out_h, rect=None):
        self.hwnd = hwnd
        self.rect = rect
        self.out_w, self.out_h = out_w, out_h
        self.screen_dc = user32.GetDC(None)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = out_w
        bmi.biHeight = -out_h                     # top-down rows
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = BI_RGB
        self.bits = ctypes.c_void_p()
        self.dib = gdi32.CreateDIBSection(self.mem_dc, ctypes.byref(bmi), DIB_RGB_COLORS,
                                          ctypes.byref(self.bits), None, 0)
        if not self.dib:
            raise OSError("CreateDIBSection failed")
        self.old = gdi32.SelectObject(self.mem_dc, self.dib)
        gdi32.SetStretchBltMode(self.mem_dc, HALFTONE)
        gdi32.SetBrushOrgEx(self.mem_dc, 0, 0, None)
        size = out_w * out_h * 4
        self.view = np.ctypeslib.as_array(
            ctypes.cast(self.bits, ctypes.POINTER(ctypes.c_uint8)), shape=(size,))

    def alive(self):
        if self.hwnd is None:
            return True
        return bool(user32.IsWindow(self.hwnd)) and not user32.IsIconic(self.hwnd)

    def grab(self):
        rect = self.rect if self.hwnd is None else client_rect(self.hwnd)
        if rect is None or rect[2] < 2 or rect[3] < 2:
            return None
        x, y, w, h = rect
        if not gdi32.StretchBlt(self.mem_dc, 0, 0, self.out_w, self.out_h,
                                self.screen_dc, x, y, w, h, SRCCOPY):
            return None
        bgra = self.view.reshape(self.out_h, self.out_w, 4)
        return np.ascontiguousarray(bgra[:, :, 2::-1])

    def close(self):
        if self.mem_dc:
            gdi32.SelectObject(self.mem_dc, self.old)
            gdi32.DeleteObject(self.dib)
            gdi32.DeleteDC(self.mem_dc)
            user32.ReleaseDC(None, self.screen_dc)
            self.mem_dc = None


# ---------------------------------------------------------------- keyboard

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MAPVK_VK_TO_VSC = 0
EXTENDED_VK = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
               0xA3, 0xA5, 0x5B, 0x5C}            # page/home/end/arrows/ins/del/right ctrl+alt/win


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]

# names accepted in key maps
VK = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "space": 0x20,
      "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "shift": 0x10, "ctrl": 0x11,
      "alt": 0x12, "backspace": 0x08, "f": 0x46, "e": 0x45, "q": 0x51, "r": 0x52}
for _c in "abcdefghijklmnopqrstuvwxyz0123456789":
    VK.setdefault(_c, ord(_c.upper()))


def vk_code(name):
    name = name.strip().lower()
    if name in VK:
        return VK[name]
    if name.startswith("0x"):
        return int(name, 16)
    raise ValueError("unknown key %r" % name)


def send_key(vk, down):
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
    flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
    if vk in EXTENDED_VK:
        flags |= KEYEVENTF_EXTENDEDKEY
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def focus(hwnd):
    return bool(user32.SetForegroundWindow(hwnd))


def is_foreground(hwnd):
    return user32.GetForegroundWindow() == hwnd
