"""Badgeware TCP JPEG throughput probe for Pimoroni Tufty 2350."""

import errno
import gc
import io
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
FRAME = b"TFRA"
VERSION = 1
ACK = ord("A")
INPUT = ord("I")
MAX_JPEG = 96 * 1024
HEADER_BYTES = 15
ENC_JPEG = 1
ENC_XRGB = 2
ENC_DEFLATE_XRGB = 3
ENC_XRGB_TILES = 4
INPUT_PERIOD_MS = 33

BTN_B = 1 << 0
BTN_A = 1 << 1
BTN_UP = 1 << 2
BTN_DOWN = 1 << 3
BTN_C = 1 << 4


try:
    import deflate
    def inflate(data):
        return deflate.DeflateIO(io.BytesIO(data), deflate.ZLIB).read()
except ImportError:
    inflate = None


class Probe:
    def __init__(self):
        badge.mode(HIRES)
        display.set_framerate(90)
        if (screen.width, screen.height) != (320, 240):
            raise RuntimeError("Tufty HIRES mode is unavailable")
        # The performance profile may render 160x120 source frames at 2x.
        # Nearest-neighbour scaling is intentional for arcade artwork and is
        # the lowest-cost C-backed scaling mode.
        screen.antialias = image.OFF
        self.sock = None
        self.tx = bytearray()
        self.tx_at = 0
        self.hello_at = 0
        self.connected = False
        self.header = bytearray(HEADER_BYTES)
        self.header_at = 0
        self.jpeg = bytearray(MAX_JPEG)
        self.jpeg_at = self.jpeg_length = 0
        self.frame_id = -1
        self.frame_width = self.frame_height = 0
        self.frame_encoding = 0
        self.direct = screen.raw
        self.direct_lowres = False
        self.input_seq = 0
        self.last_input = 0
        self.frames = self.rx_bytes = 0
        self.decode_us = self.blit_us = self.present_us = 0
        self.stats_at = time.ticks_ms()
        self.last_status = None
        self.retry_at = 0
        self.retry_ms = 500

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
        host = settings.SERVER_HOST
        port = getattr(settings, "SERVER_PORT", 20002)
        family, kind, proto, _canon, address = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)[0]
        self.sock = socket.socket(family, kind, proto)
        self.sock.setblocking(False)
        try:
            self.sock.connect(address)
        except OSError as exc:
            if exc.errno != errno.EINPROGRESS:
                raise
        self.status("TUFTY TCP PROBE", "%s:%d" % (host, port))
        self.queue(HELLO + struct.pack("<BHH", VERSION, 320, 240))
        self.hello_at = time.ticks_ms()
        self.retry_ms = 500

    def close_socket(self, detail):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.connected = False
        self.tx = bytearray()
        self.tx_at = 0
        self.header_at = self.jpeg_at = self.jpeg_length = 0
        self.frame_encoding = 0
        self.retry_at = time.ticks_add(time.ticks_ms(), self.retry_ms)
        self.retry_ms = min(4000, self.retry_ms * 2)
        self.status("TUFTY TCP PROBE", detail)

    def queue(self, data):
        # TCP preserves record order.  An input may precede a frame ACK, but
        # an ACK must never be discarded merely because an input is pending.
        self.tx.extend(data)

    def pump_tx(self):
        if not self.tx:
            return
        try:
            written = self.sock.write(memoryview(self.tx)[self.tx_at:])
        except OSError as exc:
            self.close_socket("write errno %s" % getattr(exc, "errno", "?"))
            return
        if written:
            self.tx_at += written
            if self.tx_at >= len(self.tx):
                self.tx = bytearray()
                self.tx_at = 0

    def buttons(self):
        result = 0
        if badge.held(BUTTON_B): result |= BTN_B
        if badge.held(BUTTON_A): result |= BTN_A
        if badge.held(BUTTON_UP): result |= BTN_UP
        if badge.held(BUTTON_DOWN): result |= BTN_DOWN
        if badge.held(BUTTON_C): result |= BTN_C
        return result

    def queue_input(self, force=False):
        now = time.ticks_ms()
        if not force and time.ticks_diff(now, self.last_input) < INPUT_PERIOD_MS:
            return
        if self.tx:
            return
        self.last_input = now
        self.input_seq += 1
        self.queue(bytes((INPUT,)) + struct.pack("<IH", self.input_seq, self.buttons()))

    def set_direct_mode(self, lowres):
        if lowres == self.direct_lowres:
            return
        badge.mode((LORES if lowres else HIRES) | VSYNC)
        display.set_framerate(90)
        self.direct = screen.raw
        self.direct_lowres = lowres

    def show_frame(self):
        t0 = time.ticks_us()
        if self.frame_encoding == ENC_JPEG:
            decoded = image.load(bytes(memoryview(self.jpeg)[:self.jpeg_length]))
            t1 = time.ticks_us()
            screen.blit(decoded, rect(0, 0, self.frame_width, self.frame_height),
                        rect(0, 0, screen.width, screen.height))
            t2 = time.ticks_us()
        elif self.frame_encoding == ENC_DEFLATE_XRGB:
            if inflate is None:
                raise RuntimeError("deflate unavailable")
            raw = inflate(bytes(memoryview(self.jpeg)[:self.jpeg_length]))
            t1 = time.ticks_us()
            needed = self.frame_width * self.frame_height * 4
            if len(raw) != needed:
                raise RuntimeError("bad inflated size")
            self.direct[:needed] = raw
            t2 = time.ticks_us()
        elif self.frame_encoding == ENC_XRGB_TILES:
            if not self.jpeg_length:
                raise RuntimeError("empty tile update")
            count = self.jpeg[0]
            offset = 1
            stride = self.frame_width * 4
            t1 = t0
            for _ in range(count):
                if offset + 6 > self.jpeg_length:
                    raise RuntimeError("bad tile header")
                x, y, width, height, length = struct.unpack_from("<BBBBH", self.jpeg, offset)
                offset += 6
                if (not width or not height or x + width > self.frame_width or
                        y + height > self.frame_height or length != width * height * 4 or
                        offset + length > self.jpeg_length):
                    raise RuntimeError("bad tile data")
                source = offset
                row_bytes = width * 4
                for row in range(height):
                    target = ((y + row) * stride) + x * 4
                    self.direct[target:target + row_bytes] = self.jpeg[source:source + row_bytes]
                    source += row_bytes
                offset += length
            if offset != self.jpeg_length:
                raise RuntimeError("trailing tile data")
            t2 = time.ticks_us()
        else:
            # Raw XRGB is received directly into screen.raw.  There is no
            # Python pixel loop, staging allocation or conversion here.
            t1 = t0
            t2 = t0
        display.update()
        t3 = time.ticks_us()
        self.decode_us += time.ticks_diff(t1, t0)
        self.blit_us += time.ticks_diff(t2, t1)
        self.present_us += time.ticks_diff(t3, t2)
        self.frames += 1
        self.rx_bytes += self.jpeg_length
        self.queue(bytes((ACK,)) + struct.pack(
            "<HIII", self.frame_id,
            time.ticks_diff(t1, t0), time.ticks_diff(t2, t1), time.ticks_diff(t3, t2)))
        self.frame_id = -1
        self.header_at = self.jpeg_at = self.jpeg_length = 0

    def handle_header(self):
        if self.header[:4] == HELLO_ACK:
            if self.header[4] != VERSION or self.header_at < 9:
                self.close_socket("invalid server hello")
                return
            width, height = struct.unpack_from("<HH", self.header, 5)
            if (width, height) != (320, 240):
                self.close_socket("server must be 320x240")
                return
            self.connected = True
            self.header_at = 0
            self.status("TUFTY TCP PROBE", "native stream suite")
            return
        if self.header[:4] != FRAME:
            self.close_socket("invalid frame header")
            return
        self.frame_encoding, self.frame_id, self.frame_width, self.frame_height, self.jpeg_length = struct.unpack_from(
            "<BHHHI", self.header, 4)
        max_payload = (self.frame_width * self.frame_height * 4
                       if self.frame_encoding == ENC_XRGB else len(self.jpeg))
        if (self.frame_encoding not in (ENC_JPEG, ENC_XRGB, ENC_DEFLATE_XRGB, ENC_XRGB_TILES) or
                not self.jpeg_length or self.jpeg_length > max_payload or
                self.frame_width < 1 or self.frame_width > 320 or
                self.frame_height < 1 or self.frame_height > 240):
            self.close_socket("invalid frame")
            return
        is_direct = self.frame_encoding in (ENC_XRGB, ENC_DEFLATE_XRGB, ENC_XRGB_TILES)
        self.set_direct_mode(is_direct and (self.frame_width, self.frame_height) == (160, 120))
        if is_direct and self.frame_encoding == ENC_XRGB:
            expected = self.frame_width * self.frame_height * 4
            if self.jpeg_length != expected or len(self.direct) < expected:
                self.close_socket("bad raw size")
                return
        self.jpeg_at = 0

    def pump_rx(self):
        while self.sock:
            try:
                if not self.connected:
                    want = 9 - self.header_at
                    destination = memoryview(self.header)[self.header_at:9]
                elif self.jpeg_length:
                    want = self.jpeg_length - self.jpeg_at
                    if self.frame_encoding == ENC_XRGB:
                        destination = memoryview(self.direct)[self.jpeg_at:self.jpeg_length]
                    else:
                        destination = memoryview(self.jpeg)[self.jpeg_at:self.jpeg_length]
                else:
                    want = HEADER_BYTES - self.header_at
                    destination = memoryview(self.header)[self.header_at:HEADER_BYTES]
                count = self.sock.readinto(destination, want)
            except OSError as exc:
                self.close_socket("read errno %s" % getattr(exc, "errno", "?"))
                return
            if count is None:
                return
            if count == 0:
                self.close_socket("server closed")
                return
            if not self.connected:
                self.header_at += count
                if self.header_at == 9:
                    self.handle_header()
            elif self.jpeg_length:
                self.jpeg_at += count
                if self.jpeg_at == self.jpeg_length:
                    try:
                        self.show_frame()
                    except Exception as exc:
                        self.close_socket("JPEG %s" % str(exc)[:22])
                        return
            else:
                self.header_at += count
                if self.header_at == HEADER_BYTES:
                    self.handle_header()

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
        self.status("TUFTY TCP PROBE", "joining Wi-Fi")
        while True:
            badge.poll()
            if self.sock is None:
                if time.ticks_diff(time.ticks_ms(), self.retry_at) >= 0:
                    try:
                        # Badgeware may return None when Wi-Fi is already
                        # associated; continue attempting TCP after a server
                        # restart regardless of that return value.
                        wifi.connect()
                        self.open_socket()
                    except OSError as exc:
                        self.close_socket("connect errno %s" % getattr(exc, "errno", "?"))
            else:
                self.pump_tx()
                self.pump_rx()
                if self.sock and self.connected:
                    self.queue_input()
            if getattr(settings, "DEBUG", True) and time.ticks_diff(time.ticks_ms(), self.stats_at) >= 5000:
                self.report()
            time.sleep_ms(1)


Probe().run()
