"""Tufty-native JPEG transport and performance probe.

This follows Badgeware's documented networking contract: non-blocking
connect/write/readinto steps, plus wifi.connect and badge.poll on every turn.
It deliberately has no Atom/M5 compatibility code.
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


HELLO = b"TVNC"
HELLO_ACK = b"TVNA"
VERSION = 1
FRAME_HEADER_SIZE = 13
HELLO_ACK_SIZE = 9
MAX_JPEG = 96 * 1024
RETRY_MS = 1500

BTN_B = 1 << 0
BTN_A = 1 << 1
BTN_UP = 1 << 2
BTN_DOWN = 1 << 3
BTN_C = 1 << 4


class Probe:
    def __init__(self):
        badge.mode(HIRES)
        display.set_framerate(90)
        if (screen.width, screen.height) != (320, 240):
            raise RuntimeError("Tufty HIRES mode is unavailable")
        self.sock = None
        self.phase = "wifi"
        self.retry_at = 0
        self.tx = None
        self.tx_pos = 0
        self.header = bytearray(FRAME_HEADER_SIZE)
        self.header_pos = 0
        self.payload = bytearray(MAX_JPEG)
        self.payload_pos = self.payload_len = 0
        self.input_seq = self.last_input = 0
        self.frames = self.rx_bytes = 0
        self.decode_us = self.blit_us = self.present_us = 0
        self.stats_at = time.ticks_ms()
        self.last_status = None

    @staticmethod
    def now():
        return time.ticks_ms()

    def status(self, title, detail=""):
        message = (title, detail)
        if message == self.last_status:
            return
        self.last_status = message
        screen.pen = color.rgb(0, 0, 0)
        screen.clear()
        screen.pen = color.rgb(255, 180, 48)
        screen.text(title, 12, 92)
        if detail:
            screen.pen = color.rgb(190, 210, 235)
            screen.text(detail[:34], 12, 112)
        display.update()
        print(title, detail)

    def close(self, why):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.tx = None
        self.header_pos = self.payload_pos = self.payload_len = 0
        self.phase = "retry"
        self.retry_at = time.ticks_add(self.now(), RETRY_MS)
        self.status("TUFTY PROBE", why)
        print("link:", why)

    def start_socket(self):
        try:
            info = socket.getaddrinfo(settings.SERVER_HOST, settings.SERVER_PORT,
                                      0, socket.SOCK_STREAM)[0]
            family, sock_type, protocol, _name, address = info
            sock = socket.socket(family, sock_type, protocol)
            sock.setblocking(False)
            try:
                sock.connect(address)
            except OSError as exc:
                # This is the normal result for Badgeware non-blocking TCP.
                if exc.errno != errno.EINPROGRESS:
                    sock.close()
                    raise
            self.sock = sock
            self.phase = "hello_write"
            self.tx = HELLO + bytes((VERSION,)) + struct.pack("<HH", 320, 240)
            self.tx_pos = 0
            self.status("TUFTY PROBE", "opening stream")
        except OSError as exc:
            self.close("connect errno %s" % getattr(exc, "errno", "?"))

    def write_step(self):
        if self.tx is None:
            return True
        try:
            count = self.sock.write(memoryview(self.tx)[self.tx_pos:])
        except OSError as exc:
            self.close("write errno %s" % getattr(exc, "errno", "?"))
            return False
        if count:
            self.tx_pos += count
            if self.tx_pos >= len(self.tx):
                self.tx = None
                self.tx_pos = 0
                return True
        return False

    def read_step(self, target, used, wanted):
        try:
            count = self.sock.readinto(memoryview(target)[used:wanted], wanted - used)
        except OSError as exc:
            self.close("read errno %s" % getattr(exc, "errno", "?"))
            return None
        if count is None:
            return used
        if count == 0:
            self.close("server closed")
            return None
        return used + count

    def buttons(self):
        result = 0
        if badge.held(BUTTON_B): result |= BTN_B
        if badge.held(BUTTON_A): result |= BTN_A
        if badge.held(BUTTON_UP): result |= BTN_UP
        if badge.held(BUTTON_DOWN): result |= BTN_DOWN
        if badge.held(BUTTON_C): result |= BTN_C
        return result

    def queue_input(self):
        if self.sock is None or self.tx is not None:
            return
        now = self.now()
        if time.ticks_diff(now, self.last_input) < getattr(settings, "INPUT_PERIOD_MS", 33):
            return
        self.last_input = now
        self.input_seq += 1
        # MicroPython ustruct supports integer byte fields (B), not CPython's
        # one-character ``c`` field.
        self.tx = struct.pack("<BIH", ord("I"), self.input_seq, self.buttons())
        self.tx_pos = 0

    def show_frame(self):
        t0 = time.ticks_us()
        decoded = image.load(bytes(memoryview(self.payload)[:self.payload_len]))
        t1 = time.ticks_us()
        screen.blit(decoded, vec2(0, 0))
        t2 = time.ticks_us()
        display.update()
        t3 = time.ticks_us()
        self.decode_us += time.ticks_diff(t1, t0)
        self.blit_us += time.ticks_diff(t2, t1)
        self.present_us += time.ticks_diff(t3, t2)
        self.frames += 1
        self.rx_bytes += self.payload_len
        self.payload_pos = self.payload_len = 0
        self.phase = "frame_header"
        self.queue_input()

    def stream_step(self):
        if self.phase == "hello_write":
            if self.write_step():
                self.phase = "hello_read"
        elif self.phase == "hello_read":
            self.header_pos = self.read_step(self.header, self.header_pos, HELLO_ACK_SIZE)
            if self.header_pos == HELLO_ACK_SIZE:
                if self.header[:4] != HELLO_ACK or self.header[4] != VERSION:
                    self.close("server protocol mismatch")
                    return
                width, height = struct.unpack_from("<HH", self.header, 5)
                if (width, height) != (320, 240):
                    self.close("server is not 320x240")
                    return
                self.header_pos = 0
                self.phase = "frame_header"
                self.status("TUFTY PROBE", "native JPEG stream")
                print("connected 320x240 raw=%d" % len(screen.raw))
        elif self.phase == "frame_header":
            self.header_pos = self.read_step(self.header, self.header_pos, FRAME_HEADER_SIZE)
            if self.header_pos == FRAME_HEADER_SIZE:
                kind, _seq, width, height, length = struct.unpack("<BIHHI", self.header)
                if kind != ord("F") or (width, height) != (320, 240) or not length or length > len(self.payload):
                    self.close("invalid frame header")
                    return
                self.header_pos = self.payload_pos = 0
                self.payload_len = length
                self.phase = "frame_payload"
        elif self.phase == "frame_payload":
            self.payload_pos = self.read_step(self.payload, self.payload_pos, self.payload_len)
            if self.payload_pos == self.payload_len:
                try:
                    self.show_frame()
                except Exception as exc:
                    self.close("JPEG/blit %s" % str(exc)[:18])

    def report(self):
        now = self.now()
        elapsed = time.ticks_diff(now, self.stats_at) / 1000.0
        if elapsed and self.frames:
            print("probe: %.1f fps %.1f kB/frame decode %.1fms blit %.1fms present %.1fms heap %dk" % (
                self.frames / elapsed, self.rx_bytes / 1024.0 / self.frames,
                self.decode_us / 1000.0 / self.frames,
                self.blit_us / 1000.0 / self.frames,
                self.present_us / 1000.0 / self.frames, gc.mem_free() // 1024))
        self.frames = self.rx_bytes = self.decode_us = self.blit_us = self.present_us = 0
        self.stats_at = now
        gc.collect()

    def run(self):
        self.status("TUFTY PROBE", "starting")
        print("firmware", __import__("os").uname())
        while True:
            badge.poll()
            if self.phase == "wifi":
                if wifi.connect():
                    print("wifi", wifi.ip())
                    self.phase = "connect"
                    self.status("TUFTY PROBE", "Wi-Fi connected")
            elif self.phase == "connect":
                self.start_socket()
            elif self.phase == "retry":
                if time.ticks_diff(self.now(), self.retry_at) >= 0:
                    self.phase = "connect"
            else:
                self.stream_step()
                # stream_step may have detected a closed socket and moved us
                # to retry.  Never enqueue or write after that transition.
                if self.sock is not None and self.phase not in ("retry", "wifi", "connect"):
                    self.queue_input()
                if self.sock is not None and self.tx is not None:
                    self.write_step()
            if getattr(settings, "DEBUG", True) and time.ticks_diff(self.now(), self.stats_at) >= 5000:
                self.report()
            time.sleep_ms(1)


Probe().run()
