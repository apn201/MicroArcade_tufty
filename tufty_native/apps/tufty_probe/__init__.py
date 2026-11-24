"""Tufty-native JPEG transport and performance probe.

Requires Badgeware 3.1.1+; its image loader decodes JPEG in native code.  No
pixel conversion loop runs in Python and no M5/Atom protocol is imported.
"""

import gc
import network
import socket
import struct
import time

try:
    import settings
except ImportError:
    raise SystemExit("copy settings.example.py to settings.py")

try:
    import secrets
except ImportError:
    raise SystemExit("edit the badge-wide secrets.py for Wi-Fi")


HELLO = b"TVNC"
HELLO_ACK = b"TVNA"
VERSION = 1
FRAME_HEADER = 13
INPUT_HEADER = struct.Struct("<cIH")
MAX_JPEG = 96 * 1024

BTN_B = 1 << 0
BTN_A = 1 << 1
BTN_UP = 1 << 2
BTN_DOWN = 1 << 3
BTN_C = 1 << 4


def ticks_ms():
    return time.ticks_ms()


def ticks_us():
    return time.ticks_us()


class Probe:
    def __init__(self):
        badge.mode(HIRES)
        display.set_framerate(90)
        if (screen.width, screen.height) != (320, 240):
            raise RuntimeError("Tufty HIRES mode is unavailable")
        self.sock = None
        self.rx = bytearray(MAX_JPEG)
        self.header = bytearray(FRAME_HEADER)
        self.input_seq = 0
        self.last_input = 0
        self.frames = 0
        self.rx_bytes = 0
        self.decode_us = 0
        self.blit_us = 0
        self.present_us = 0
        self.stats_at = ticks_ms()

    def status(self, title, detail=""):
        screen.pen = color.rgb(0, 0, 0)
        screen.clear()
        screen.pen = color.rgb(255, 180, 48)
        screen.text(title, 12, 92)
        if detail:
            screen.pen = color.rgb(190, 210, 235)
            screen.text(detail, 12, 112)
        display.update()
        print(title, detail)

    def wifi(self):
        ssid = getattr(secrets, "WIFI_SSID", "")
        password = getattr(secrets, "WIFI_PASSWORD", "")
        if not ssid:
            raise RuntimeError("Wi-Fi is not configured in /secrets.py")
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        if not wlan.isconnected():
            self.status("TUFTY PROBE", "Wi-Fi " + ssid[:24])
            wlan.connect(ssid, password)
            deadline = ticks_ms() + getattr(settings, "WIFI_TIMEOUT_MS", 20000)
            while not wlan.isconnected() and time.ticks_diff(deadline, ticks_ms()) > 0:
                time.sleep_ms(100)
        if not wlan.isconnected():
            raise RuntimeError("Wi-Fi connection failed")
        print("wifi", wlan.ifconfig())

    def recv_exact(self, target, length):
        offset = 0
        view = memoryview(target)
        while offset < length:
            try:
                n = self.sock.recv_into(view[offset:length])
            except AttributeError:
                data = self.sock.recv(length - offset)
                n = len(data)
                if n:
                    view[offset:offset + n] = data
            if not n:
                raise OSError("server closed connection")
            offset += n
        return offset

    def connect(self):
        self.status("TUFTY PROBE", "connecting")
        addr = socket.getaddrinfo(settings.SERVER_HOST, settings.SERVER_PORT)[0][-1]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect(addr)
        self.sock.send(HELLO + bytes((VERSION,)) + struct.pack("<HH", 320, 240))
        hello = bytearray(9)
        self.recv_exact(hello, 9)
        if hello[:4] != HELLO_ACK or hello[4] != VERSION:
            raise RuntimeError("server protocol mismatch")
        width, height = struct.unpack_from("<HH", hello, 5)
        if (width, height) != (320, 240):
            raise RuntimeError("server must be 320x240")
        self.status("TUFTY PROBE", "native JPEG stream")
        print("connected %dx%d, raw=%d bytes" % (width, height, len(screen.raw)))

    def buttons(self):
        badge.poll()
        result = 0
        if badge.held(BUTTON_B):
            result |= BTN_B
        if badge.held(BUTTON_A):
            result |= BTN_A
        if badge.held(BUTTON_UP):
            result |= BTN_UP
        if badge.held(BUTTON_DOWN):
            result |= BTN_DOWN
        if badge.held(BUTTON_C):
            result |= BTN_C
        return result

    def send_input(self, force=False):
        now = ticks_ms()
        if not force and time.ticks_diff(now, self.last_input) < getattr(settings, "INPUT_PERIOD_MS", 33):
            return
        self.last_input = now
        self.input_seq += 1
        self.sock.send(INPUT_HEADER.pack(b"I", self.input_seq, self.buttons()))

    def present_frame(self, jpeg_len):
        t0 = ticks_us()
        # Badgeware 3.1.1 decodes this in C; bytes() is intentionally the
        # documented memory-buffer input accepted by image.load.
        decoded = image.load(bytes(memoryview(self.rx)[:jpeg_len]))
        t1 = ticks_us()
        screen.blit(decoded, vec2(0, 0))
        t2 = ticks_us()
        display.update()
        t3 = ticks_us()
        self.decode_us += time.ticks_diff(t1, t0)
        self.blit_us += time.ticks_diff(t2, t1)
        self.present_us += time.ticks_diff(t3, t2)
        self.frames += 1
        self.rx_bytes += jpeg_len

    def report(self):
        now = ticks_ms()
        elapsed = time.ticks_diff(now, self.stats_at) / 1000.0
        if not elapsed or not self.frames:
            return
        print("probe: %.1f fps %.1f kB/frame decode %.1fms blit %.1fms present %.1fms heap %dk" % (
            self.frames / elapsed, self.rx_bytes / 1024.0 / self.frames,
            self.decode_us / 1000.0 / self.frames,
            self.blit_us / 1000.0 / self.frames,
            self.present_us / 1000.0 / self.frames,
            gc.mem_free() // 1024))
        self.frames = self.rx_bytes = self.decode_us = self.blit_us = self.present_us = 0
        self.stats_at = now
        gc.collect()

    def run(self):
        self.wifi()
        self.connect()
        while True:
            self.recv_exact(self.header, FRAME_HEADER)
            kind, _sequence, width, height, jpeg_len = struct.unpack("<cIHHI", self.header)
            if kind != b"F" or (width, height) != (320, 240) or jpeg_len > len(self.rx):
                raise RuntimeError("invalid frame")
            self.recv_exact(self.rx, jpeg_len)
            self.present_frame(jpeg_len)
            self.send_input(True)
            if getattr(settings, "DEBUG", True) and time.ticks_diff(ticks_ms(), self.stats_at) >= 5000:
                self.report()


Probe().run()
