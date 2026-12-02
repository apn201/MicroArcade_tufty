"""Run the real Tufty bench app on the PC, against a local bench server.

    python tufty_native/bench/fake_badge.py [--host 127.0.0.1] [--port 20003]

The badge app file is executed unmodified under CPython with small shims for
Badgeware's globals (badge, screen, display, image ...), MicroPython's
time/socket/gc extensions and the viper emitter.  Viper functions run as plain
Python: slow, but bit-exact, so the server's CRC check proves the decoders
and the protocol before anything is installed on the badge.  Timings from a
fake run are meaningless.
"""

import argparse
import binascii
import builtins
import errno
import io
import os
import socket as _socket
import sys
import time as _time
import types

import numpy as np
from PIL import Image, JpegImagePlugin, PngImagePlugin  # noqa: F401

# Load every Pillow plugin now: the shims below replace `time` and `socket`
# in sys.modules, and a plugin imported lazily afterwards can fail silently.
Image.init()

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "apps", "tufty_bench", "__init__.py")


# ---------------------------------------------------------------- viper shim

def _as_ptr(value, kind):
    mv = memoryview(value)
    if mv.format != "B":
        mv = mv.cast("B")
    if kind == "ptr32":
        return mv[:len(mv) // 4 * 4].cast("I")
    if kind == "ptr16":
        return mv[:len(mv) // 2 * 2].cast("H")
    return mv


def viper(fn):
    kinds = [fn.__annotations__.get(name) for name in
             fn.__code__.co_varnames[:fn.__code__.co_argcount]]

    def wrapper(*args):
        conv = [(_as_ptr(a, k) if k in ("ptr8", "ptr16", "ptr32") else a)
                for a, k in zip(args, kinds)]
        return fn(*conv)
    return wrapper


micropython = types.ModuleType("micropython")
micropython.viper = viper
micropython.native = lambda f: f
micropython.const = lambda v: v


# ---------------------------------------------------------------- badgeware shim

LORES, HIRES, VSYNC = 1, 2, 4
BUTTON_A, BUTTON_B, BUTTON_C, BUTTON_UP, BUTTON_DOWN, BUTTON_HOME = range(6)


class FakeImage:
    OFF, X2, X4 = 0, 1, 2
    NEAREST, BILINEAR, BICUBIC = 0, 1, 2

    def __init__(self, w, h, buffer=None):
        self.width, self.height = w, h
        self.raw = buffer if buffer is not None else bytearray(w * h * 4)
        self.stride = w * 4
        self.pen = None
        self.antialias = 0

    def _rgba(self):
        return np.frombuffer(self.raw, np.uint8, self.width * self.height * 4).reshape(
            self.height, self.width, 4)

    def clear(self):
        # Badgeware clears with the pen colour; the app clears to opaque black.
        self.raw[:] = bytes((0, 0, 0, 255)) * (len(self.raw) // 4)

    def text(self, *a, **k):
        pass

    def window(self, x, y, w, h):
        return _Window(self, x, y, w, h)

    def load_into(self, data):
        img = Image.open(io.BytesIO(bytes(data))).convert("RGB")
        if img.size != (self.width, self.height):
            raise ValueError("size mismatch")
        arr = np.asarray(img)
        out = np.empty((self.height, self.width, 4), np.uint8)
        out[..., :3] = arr
        out[..., 3] = 255
        self.raw[:self.width * self.height * 4] = out.tobytes()

    def blit(self, src, x, y=None):
        h = min(src.height, self.height)
        w = min(src.width, self.width)
        dst = np.frombuffer(self.raw, np.uint8).reshape(self.height, self.width, 4).copy()
        dst[:h, :w] = src._rgba()[:h, :w]
        self.raw[:] = dst.tobytes()


class _Window:
    def __init__(self, parent, x, y, w, h):
        self.p, self.x, self.y, self.width, self.height = parent, x, y, w, h

    def load_into(self, data):
        img = Image.open(io.BytesIO(bytes(data))).convert("RGB")
        if img.size != (self.width, self.height):
            raise ValueError("size mismatch")
        arr = np.asarray(img)
        pw = self.p.width
        for row in range(self.height):
            line = np.empty((self.width, 4), np.uint8)
            line[:, :3] = arr[row]
            line[:, 3] = 255
            at = ((self.y + row) * pw + self.x) * 4
            self.p.raw[at:at + self.width * 4] = line.tobytes()


class ImageModule:
    OFF, X2, X4 = 0, 1, 2

    def __call__(self, w, h, buffer=None):
        return FakeImage(w, h, buffer)

    @staticmethod
    def load(data):
        img = Image.open(io.BytesIO(bytes(data))).convert("RGB")
        fake = FakeImage(img.width, img.height)
        fake.load_into(data)
        return fake


class Screen(FakeImage):
    def __init__(self):
        super().__init__(160, 120)

    def set_mode(self, flags):
        w, h = (320, 240) if flags & HIRES else (160, 120)
        if (w, h) != (self.width, self.height):
            self.width, self.height = w, h
            self.raw = bytearray(w * h * 4)
            self.stride = w * 4


screen = Screen()


class Badge:
    def mode(self, flags=None):
        if flags is not None:
            screen.set_mode(flags)

    def poll(self):
        pass

    def held(self, b):
        return False

    def pressed(self, b):
        return False


class Display:
    def update(self):
        pass

    def set_framerate(self, rate):
        pass

    def set_max_pio_clock(self, hz):
        pass


class Color:
    @staticmethod
    def rgb(r, g, b):
        return (r, g, b)


# ---------------------------------------------------------------- micropython modules

time_mod = types.ModuleType("time")
_t0 = _time.perf_counter()
time_mod.ticks_ms = lambda: int((_time.perf_counter() - _t0) * 1000)
time_mod.ticks_us = lambda: int((_time.perf_counter() - _t0) * 1_000_000)
time_mod.ticks_diff = lambda a, b: a - b
time_mod.ticks_add = lambda a, b: a + b
time_mod.sleep_ms = lambda ms: _time.sleep(ms / 1000)
time_mod.sleep_us = lambda us: _time.sleep(us / 1_000_000)


class Sock:
    def __init__(self, family, kind, proto):
        self.s = _socket.socket(family, kind, proto)

    def setblocking(self, flag):
        self.s.setblocking(flag)

    def connect(self, address):
        try:
            self.s.connect(address)
        except (BlockingIOError, InterruptedError):
            raise OSError(errno.EINPROGRESS, "in progress")

    def readinto(self, buf, n):
        try:
            return self.s.recv_into(buf, n)
        except (BlockingIOError, InterruptedError):
            return None
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10057:   # not yet connected
                return None
            raise

    def write(self, data):
        try:
            return self.s.send(data)
        except (BlockingIOError, InterruptedError):
            return None
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10057:
                return None
            raise

    def close(self):
        self.s.close()


socket_mod = types.ModuleType("socket")
socket_mod.socket = Sock
socket_mod.getaddrinfo = _socket.getaddrinfo
socket_mod.SOCK_STREAM = _socket.SOCK_STREAM

deflate_mod = types.ModuleType("deflate")
deflate_mod.RAW, deflate_mod.ZLIB, deflate_mod.GZIP, deflate_mod.AUTO = 1, 2, 3, 0


class _DeflateIO:
    def __init__(self, stream, fmt=0, wbits=0):
        import zlib
        bits = {1: -15, 2: 15, 3: 31}.get(fmt, 47)
        self.data = memoryview(zlib.decompress(stream.read(), bits))
        self.at = 0

    def readinto(self, buf):
        n = min(len(buf), len(self.data) - self.at)
        buf[:n] = self.data[self.at:self.at + n]
        self.at += n
        return n


deflate_mod.DeflateIO = _DeflateIO

gc_mod = types.ModuleType("gc")
gc_mod.collect = lambda: None
gc_mod.mem_free = lambda: 8_000_000

wifi_mod = types.ModuleType("wifi")
wifi_mod.connect = lambda: True

machine_mod = types.ModuleType("machine")
_freq = [150_000_000]
def _machine_freq(value=None):
    if value is None:
        return _freq[0]
    _freq[0] = value
machine_mod.freq = _machine_freq


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=20003)
    args = parser.parse_args()

    settings = types.ModuleType("settings")
    settings.SERVER_HOST = args.host
    settings.BENCH_PORT = args.port
    sys.modules.update({"micropython": micropython, "time": time_mod, "socket": socket_mod,
                        "gc": gc_mod, "wifi": wifi_mod, "machine": machine_mod,
                        "settings": settings, "binascii": binascii,
                        "deflate": deflate_mod})
    sys.modules.pop("network", None)
    for name, value in {
            "badge": Badge(), "screen": screen, "display": Display(), "image": ImageModule(),
            "color": Color(), "rect": lambda *a: a, "vec2": lambda *a: a,
            "LORES": LORES, "HIRES": HIRES, "VSYNC": VSYNC,
            "BUTTON_A": BUTTON_A, "BUTTON_B": BUTTON_B, "BUTTON_C": BUTTON_C,
            "BUTTON_UP": BUTTON_UP, "BUTTON_DOWN": BUTTON_DOWN,
            "ptr8": "ptr8", "ptr16": "ptr16", "ptr32": "ptr32"}.items():
        setattr(builtins, name, value)
    path = os.path.abspath(APP)
    with open(path, encoding="utf-8") as f:
        code = compile(f.read(), path, "exec")
    exec(code, {"__name__": "__main__", "__file__": path.replace("\\", "/")})


if __name__ == "__main__":
    main()
