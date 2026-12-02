"""Micro Arcade client for Tufty 2350, protocol v2.

The matching PC service is ``tufty_native/service/run.py``.  Every new frame
arrives as one 256-colour PNG of the picture's own size, centred on the
160x120 screen.  Core 0 receives and decodes; core 1 presents the previous
frame (see core1.py).  If core 1 cannot be reached the app decodes into the
screen and presents with display.update() instead.
"""

import errno
import gc
import socket
import struct
import time
import wifi

try:
    import settings
except ImportError:
    raise SystemExit("copy settings.example.py to settings.py")

from core1 import Core1


HELLO = b"TARC"
HELLO_ACK = b"TARA"
FRAME = b"TFRM"
VERSION = 2
ACK = ord("A")
INPUT = ord("I")
ENC_HEARTBEAT = 5
ENC_PNG = 6
HEADER_BYTES = 15
WIDTH, HEIGHT = 160, 120
MAX_PAYLOAD = 96 * 1024
INPUT_PERIOD_MS = 33
HELLO_TIMEOUT_MS = 4000
RETRY_MIN_MS = 500
RETRY_MAX_MS = 4000
SERVER_SILENCE_MS = 3000
POLL_EVERY = 4

BTN_B = 1 << 0
BTN_A = 1 << 1
BTN_UP = 1 << 2
BTN_DOWN = 1 << 3
BTN_C = 1 << 4

WOULD_BLOCK = tuple(value for value in (
    getattr(errno, "EAGAIN", None), getattr(errno, "EWOULDBLOCK", None),
    getattr(errno, "EINPROGRESS", None), getattr(errno, "EALREADY", None))
    if value is not None)


def app_dir():
    try:
        return __file__.rsplit("/", 1)[0]
    except Exception:
        return "."


class Arcade:
    def __init__(self):
        badge.mode(LORES)
        display.set_framerate(240)
        if (screen.width, screen.height) != (WIDTH, HEIGHT):
            raise RuntimeError("Tufty LORES framebuffer is unavailable")
        screen.antialias = image.OFF
        self.staging = bytearray(MAX_PAYLOAD)
        self.smv = memoryview(self.staging)
        self.header = bytearray(HEADER_BYTES)
        self.hmv = memoryview(self.header)
        self.sock = None
        self.connected = False
        self.header_at = 0
        self.payload_at = self.payload_length = 0
        self.frame_id = -1
        self.frame_encoding = 0
        self.frame_w = self.frame_h = 0
        self.shown_size = None
        self.tx = bytearray()
        self.tx_at = 0
        self.input_seq = 0
        self.last_input = 0
        self.retry_ms = RETRY_MIN_MS
        self.retry_at = time.ticks_ms()
        self.hello_at = 0
        self.last_rx = time.ticks_ms()
        self.last_status = None
        self.frames = self.rx_bytes = self.decode_us = self.present_us = 0
        self.stats_at = time.ticks_ms()
        self.c1 = Core1(screen, app_dir() + "/core1.bin")
        print("core1:", "ok" if self.c1.ok else self.c1.error)

    # ------------------------------------------------------------ screen

    def status(self, title, detail=""):
        message = (title, detail)
        if message == self.last_status:
            return
        self.last_status = message
        if self.c1.ok and self.c1.busy:
            try:
                self.c1.wait()
            except RuntimeError:
                pass
        self.shown_size = None
        screen.pen = color.rgb(5, 7, 16)
        screen.clear()
        screen.pen = color.rgb(255, 150, 48)
        screen.text(title, 6, 38)
        if detail:
            screen.pen = color.rgb(180, 205, 235)
            screen.text(detail[:25], 6, 54)
        screen.pen = color.rgb(100, 120, 150)
        screen.text("A left  C right  B fire", 6, 84)
        screen.text("UP/DOWN move  hold B menu", 6, 96)
        screen.text("core1 on" if self.c1.ok else "core1 off", 6, 108)
        display.update()
        print(title, detail)

    # ------------------------------------------------------------ network

    def buttons(self):
        bits = 0
        if badge.held(BUTTON_B): bits |= BTN_B
        if badge.held(BUTTON_A): bits |= BTN_A
        if badge.held(BUTTON_UP): bits |= BTN_UP
        if badge.held(BUTTON_DOWN): bits |= BTN_DOWN
        if badge.held(BUTTON_C): bits |= BTN_C
        return bits

    def queue(self, data):
        self.tx.extend(data)

    def reset_parser(self):
        self.header_at = self.payload_at = self.payload_length = 0
        self.frame_id = -1
        self.frame_encoding = 0

    def schedule_retry(self, detail):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.connected = False
        self.tx = bytearray()
        self.tx_at = 0
        self.reset_parser()
        now = time.ticks_ms()
        self.retry_at = time.ticks_add(now, self.retry_ms)
        self.retry_ms = min(RETRY_MAX_MS, self.retry_ms * 2)
        self.status("MICRO ARCADE", detail)

    def open_socket(self):
        host = settings.SERVER_HOST
        port = getattr(settings, "SERVER_PORT", 20002)
        family, kind, proto, _canon, address = socket.getaddrinfo(
            host, port, 0, socket.SOCK_STREAM)[0]
        sock = socket.socket(family, kind, proto)
        sock.setblocking(False)
        try:
            sock.connect(address)
        except OSError as exc:
            if getattr(exc, "errno", None) not in WOULD_BLOCK:
                sock.close()
                raise
        self.sock = sock
        self.connected = False
        self.reset_parser()
        self.queue(HELLO + struct.pack("<BHH", VERSION, 320, 240))
        self.hello_at = time.ticks_ms()
        self.last_rx = self.hello_at
        self.status("MICRO ARCADE", "opening %s:%d" % (host, port))

    def pump_tx(self):
        while self.tx and self.sock is not None:
            try:
                written = self.sock.write(memoryview(self.tx)[self.tx_at:])
            except OSError as exc:
                if getattr(exc, "errno", None) in WOULD_BLOCK:
                    return
                self.schedule_retry("server unavailable")
                return
            if not written:
                return
            self.tx_at += written
            if self.tx_at >= len(self.tx):
                self.tx = bytearray()
                self.tx_at = 0

    def queue_input(self):
        if not self.connected or self.tx:
            return
        now = time.ticks_ms()
        if time.ticks_diff(now, self.last_input) < INPUT_PERIOD_MS:
            return
        self.last_input = now
        self.input_seq += 1
        self.queue(bytes((INPUT,)) + struct.pack("<IH", self.input_seq, self.buttons()))

    # ------------------------------------------------------------ frames

    def finish_frame(self):
        t0 = time.ticks_us()
        w, h, n = self.frame_w, self.frame_h, self.payload_length
        png = self.smv[:n]
        c1 = self.c1
        if c1.ok:
            if self.shown_size != (w, h):
                # new picture size: clear both buffers so old edges vanish
                if c1.busy:
                    c1.wait()
                c1.clear()
                self.shown_size = (w, h)
            c1.window(w, h).load_into(png)
            t1 = time.ticks_us()
            c1.present()
            t2 = time.ticks_us()
        else:
            if self.shown_size != (w, h):
                screen.pen = color.rgb(0, 0, 0)
                screen.clear()
                self.shown_size = (w, h)
            screen.window((WIDTH - w) // 2, (HEIGHT - h) // 2, w, h).load_into(png)
            t1 = time.ticks_us()
            display.update()
            t2 = time.ticks_us()
        self.frames += 1
        self.rx_bytes += n
        self.decode_us += time.ticks_diff(t1, t0)
        self.present_us += time.ticks_diff(t2, t1)
        self.queue(bytes((ACK,)) + struct.pack("<HIII", self.frame_id,
                   time.ticks_diff(t1, t0), 0, time.ticks_diff(t2, t1)))
        self.reset_parser()
        self.pump_tx()

    def finish_heartbeat(self):
        self.queue(bytes((ACK,)) + struct.pack("<HIII", self.frame_id, 0, 0, 0))
        self.reset_parser()

    def handle_header(self):
        if not self.connected:
            if self.header[:4] != HELLO_ACK or self.header[4] != VERSION:
                self.schedule_retry("server needs update (v%d)" % self.header[4])
                return
            width, height = struct.unpack_from("<HH", self.header, 5)
            if (width, height) != (WIDTH, HEIGHT):
                self.schedule_retry("server is not 160x120")
                return
            self.connected = True
            self.retry_ms = RETRY_MIN_MS
            self.header_at = 0
            self.status("MICRO ARCADE", "connected")
            return
        if self.header[:4] != FRAME:
            self.schedule_retry("bad frame header")
            return
        self.frame_encoding, self.frame_id, w, h, self.payload_length = struct.unpack_from(
            "<BHHHI", self.header, 4)
        if self.frame_encoding == ENC_HEARTBEAT:
            if self.payload_length:
                self.schedule_retry("bad heartbeat")
                return
            self.finish_heartbeat()
            return
        if (self.frame_encoding != ENC_PNG or not 0 < w <= WIDTH or not 0 < h <= HEIGHT
                or not 0 < self.payload_length <= MAX_PAYLOAD):
            self.schedule_retry("invalid frame")
            return
        self.frame_w, self.frame_h = w, h
        self.payload_at = 0

    def pump_rx(self):
        while self.sock is not None:
            if not self.connected:
                want = 9 - self.header_at
                target = self.hmv[self.header_at:9]
            elif self.payload_length:
                want = self.payload_length - self.payload_at
                target = self.smv[self.payload_at:self.payload_length]
            else:
                want = HEADER_BYTES - self.header_at
                target = self.hmv[self.header_at:HEADER_BYTES]
            try:
                count = self.sock.readinto(target, want)
            except OSError as exc:
                if getattr(exc, "errno", None) in WOULD_BLOCK:
                    return
                self.schedule_retry("server lost")
                return
            if count is None:
                return
            if count == 0:
                self.schedule_retry("server restarted")
                return
            self.last_rx = time.ticks_ms()
            if not self.connected:
                self.header_at += count
                if self.header_at == 9:
                    self.handle_header()
            elif self.payload_length:
                self.payload_at += count
                if self.payload_at == self.payload_length:
                    try:
                        self.finish_frame()
                    except Exception as exc:
                        self.schedule_retry("frame %s" % str(exc)[:16])
                        return
            else:
                self.header_at += count
                if self.header_at == HEADER_BYTES:
                    self.handle_header()

    def report(self):
        now = time.ticks_ms()
        elapsed = time.ticks_diff(now, self.stats_at)
        if elapsed < 5000:
            return
        if self.frames:
            print("arcade: %.1f fps %.1f kB/frame decode %.1fms present %.1fms heap %dk" % (
                self.frames * 1000.0 / elapsed, self.rx_bytes / 1024.0 / self.frames,
                self.decode_us / 1000.0 / self.frames, self.present_us / 1000.0 / self.frames,
                gc.mem_free() // 1024))
        self.frames = self.rx_bytes = self.decode_us = self.present_us = 0
        self.stats_at = now

    def run(self):
        self.status("MICRO ARCADE", "joining Wi-Fi")
        polls = 0
        while True:
            polls += 1
            if polls >= POLL_EVERY:
                polls = 0
                badge.poll()
            if self.sock is None:
                if time.ticks_diff(time.ticks_ms(), self.retry_at) >= 0:
                    try:
                        wifi.connect()
                        self.open_socket()
                    except OSError:
                        self.schedule_retry("waiting for server")
            else:
                self.pump_tx()
                self.pump_rx()
                self.queue_input()
                if (not self.connected and
                        time.ticks_diff(time.ticks_ms(), self.hello_at) > HELLO_TIMEOUT_MS):
                    self.schedule_retry("waiting for hello")
                elif (self.connected and
                      time.ticks_diff(time.ticks_ms(), self.last_rx) > SERVER_SILENCE_MS):
                    self.schedule_retry("server timeout")
            if getattr(settings, "DEBUG", True):
                self.report()


Arcade().run()
