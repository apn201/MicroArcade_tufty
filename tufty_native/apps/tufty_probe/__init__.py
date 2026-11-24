"""Tufty-only UDP/20002 JPEG benchmark.

The network path is deliberately the same UDP port as the working Micro Arcade
service.  The app uses Badgeware's physical-button and image APIs only.
"""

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
PORT = 20002
FRAME = 70
ACK = 65
INPUT = 73
FRAGMENT_BYTES = 1200
MAX_JPEG = 96 * 1024
PACKET_BYTES = FRAGMENT_BYTES + 16
HELLO_RETRY_MS = 750
INPUT_PERIOD_MS = 33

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
        self.connected = False
        self.packet = bytearray(PACKET_BYTES)
        self.jpeg = bytearray(MAX_JPEG)
        self.frame_id = -1
        self.frame_count = self.frame_mask = self.frame_len = 0
        self.last_hello = self.last_input = 0
        self.input_seq = 0
        self.frames = self.rx_bytes = 0
        self.decode_us = self.blit_us = self.present_us = 0
        self.stats_at = time.ticks_ms()
        self.last_status = None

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

    def open_socket(self):
        self.server_host = settings.SERVER_HOST
        self.server_port = getattr(settings, "SERVER_PORT", PORT)
        addr = socket.getaddrinfo(self.server_host, self.server_port)[0][-1]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect(addr)
        self.sock.setblocking(False)
        self.status("TUFTY UDP PROBE", "%s:%d" % (self.server_host, self.server_port))

    def send_hello(self):
        try:
            sent = self.sock.send(HELLO + struct.pack("<BHH", VERSION, 320, 240))
            if sent != 9:
                self.status("TUFTY UDP PROBE", "hello sent %s" % sent)
        except OSError as exc:
            self.status("TUFTY UDP PROBE", "hello errno %s" % getattr(exc, "errno", "?"))
        self.last_hello = time.ticks_ms()

    def buttons(self):
        result = 0
        if badge.held(BUTTON_B): result |= BTN_B
        if badge.held(BUTTON_A): result |= BTN_A
        if badge.held(BUTTON_UP): result |= BTN_UP
        if badge.held(BUTTON_DOWN): result |= BTN_DOWN
        if badge.held(BUTTON_C): result |= BTN_C
        return result

    def send_input(self, force=False):
        now = time.ticks_ms()
        if not force and time.ticks_diff(now, self.last_input) < INPUT_PERIOD_MS:
            return
        self.last_input = now
        self.input_seq += 1
        try:
            self.sock.send(bytes((INPUT,)) + struct.pack("<IH", self.input_seq, self.buttons()))
        except OSError:
            pass

    def reset_frame(self, frame_id, count):
        self.frame_id = frame_id
        self.frame_count = count
        self.frame_mask = self.frame_len = 0

    def show_frame(self):
        t0 = time.ticks_us()
        decoded = image.load(bytes(memoryview(self.jpeg)[:self.frame_len]))
        t1 = time.ticks_us()
        screen.blit(decoded, vec2(0, 0))
        t2 = time.ticks_us()
        display.update()
        t3 = time.ticks_us()
        self.decode_us += time.ticks_diff(t1, t0)
        self.blit_us += time.ticks_diff(t2, t1)
        self.present_us += time.ticks_diff(t3, t2)
        self.frames += 1
        self.rx_bytes += self.frame_len
        try:
            self.sock.send(bytes((ACK,)) + struct.pack("<H", self.frame_id))
        except OSError:
            pass
        self.send_input(True)
        self.frame_id = -1

    def on_packet(self, size):
        if size < 1:
            return
        kind = self.packet[0]
        if self.packet[:4] == HELLO_ACK:
            if size < 9 or self.packet[4] != VERSION:
                return
            width, height = struct.unpack_from("<HH", self.packet, 5)
            if (width, height) != (320, 240):
                self.status("TUFTY UDP PROBE", "server must be 320x240")
                return
            self.connected = True
            self.status("TUFTY UDP PROBE", "native JPEG stream")
            print("connected UDP 20002 raw=%d" % len(screen.raw))
            return
        if kind != FRAME or not self.connected or size < 7:
            return
        frame_id, index, count, length = struct.unpack_from("<HBBH", self.packet, 1)
        if not count or index >= count or size < 7 + length:
            return
        if frame_id != self.frame_id:
            # Newer data always wins; incomplete old video is discarded.
            self.reset_frame(frame_id, count)
        if count != self.frame_count:
            return
        offset = index * FRAGMENT_BYTES
        if offset + length > len(self.jpeg):
            return
        self.jpeg[offset:offset + length] = self.packet[7:7 + length]
        self.frame_mask |= 1 << index
        self.frame_len = max(self.frame_len, offset + length)
        if self.frame_mask == (1 << self.frame_count) - 1:
            try:
                self.show_frame()
            except Exception as exc:
                self.status("TUFTY UDP PROBE", "JPEG %s" % str(exc)[:24])
                self.reset_frame(-1, 0)

    def pump_rx(self):
        while True:
            try:
                # Tufty's Wi-Fi UDP object is not CPython's socket.  Firmware
                # versions expose one of these three receive APIs; probe for
                # the supported method once per receive rather than assuming
                # recv_into exists.
                if hasattr(self.sock, "recv_into"):
                    size = self.sock.recv_into(self.packet)
                elif hasattr(self.sock, "readinto"):
                    size = self.sock.readinto(self.packet)
                else:
                    data = self.sock.recv(len(self.packet))
                    size = len(data)
                    if size:
                        self.packet[:size] = data
            except OSError:
                return
            if not size:
                return
            self.on_packet(size)

    def report(self):
        now = time.ticks_ms()
        elapsed = time.ticks_diff(now, self.stats_at) / 1000.0
        if elapsed and self.frames:
            print("probe: %.1f fps %.1f kB/frame decode %.1fms blit %.1fms present %.1fms heap %dk" % (
                self.frames / elapsed, self.rx_bytes / 1024.0 / self.frames,
                self.decode_us / 1000.0 / self.frames, self.blit_us / 1000.0 / self.frames,
                self.present_us / 1000.0 / self.frames, gc.mem_free() // 1024))
        self.frames = self.rx_bytes = self.decode_us = self.blit_us = self.present_us = 0
        self.stats_at = now
        gc.collect()

    def run(self):
        self.status("TUFTY UDP PROBE", "joining Wi-Fi")
        while True:
            badge.poll()
            if self.sock is None:
                if wifi.connect():
                    print("wifi", wifi.ip())
                    self.open_socket()
                    self.send_hello()
            else:
                self.pump_rx()
                now = time.ticks_ms()
                if not self.connected and time.ticks_diff(now, self.last_hello) >= HELLO_RETRY_MS:
                    self.send_hello()
                elif self.connected:
                    self.send_input()
            if getattr(settings, "DEBUG", True) and time.ticks_diff(time.ticks_ms(), self.stats_at) >= 5000:
                self.report()
            time.sleep_ms(1)


Probe().run()
