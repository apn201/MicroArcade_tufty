"""MicroArcade terminal for Pimoroni Tufty2350 Badgeware MicroPython.

The original AtomS3R terminal drew through M5GFX and used its IMU.  Tufty has
a 320x240 RGB framebuffer, Wi-Fi and five front buttons, but no onboard IMU.
This app accepts Tufty's native compressed framebuffer format so updates are
fast row copies rather than per-pixel MicroPython conversions.

Buttons: UP/DOWN move, A turns left, B turns right and fires/selects. Hold B
for about a second to return to the kiosk menu.  A second quick B press is
USE, exactly as it was on the one-button cabinet.
"""

import gc
import socket
import struct
import time
from array import array

import network

try:
    import settings
except ImportError:
    raise SystemExit("copy settings.example.py to settings.py and set SERVER_HOST")

try:
    import secrets
except ImportError:
    raise SystemExit("edit secrets.py in Tufty disk mode with WIFI_SSID and WIFI_PASSWORD")


MAGIC = 0x4D
PROTO_VER = 2

PKT_HELLO = 0x01
PKT_INPUT = 0x02
PKT_PING = 0x03
PKT_HELLO_ACK = 0x81
PKT_FRAME = 0x82
PKT_PONG = 0x83
PKT_KICK = 0x85

ENC_SOLID = 0
ENC_RAW565 = 1
ENC_DEFLATE565 = 2
ENC_DEFLATE_XRGB8888 = 4

CAP_DEFLATE = 1 << 1
CAP_TUFTY_XRGB8888 = 1 << 2

BTN_FIRE = 1 << 0
BTN_UP = 1 << 2
BTN_DOWN = 1 << 3
BTN_LEFT = 1 << 4
BTN_RIGHT = 1 << 5

FRAME_HDR_LEN = 11
UPDATE_HDR_LEN = 4
RECT_HDR_LEN = 11
HELLO_RETRY_MS = 750
PING_PERIOD_MS = 500
STALE_MS = 1500
LINK_TIMEOUT_MS = 6000


def _find_inflate():
    """Return a zlib-compatible decompressor if this firmware provides one."""
    try:
        import deflate
        import io

        def inflate(data):
            return deflate.DeflateIO(io.BytesIO(data), deflate.ZLIB).read()

        return inflate, "deflate"
    except ImportError:
        pass
    try:
        import zlib
        return zlib.decompress, "zlib"
    except ImportError:
        return None, None


inflate, inflate_name = _find_inflate()


class Inputs:
    """Tufty's five front buttons, read as active-low Pin objects.

    HOME deliberately is not consumed: Badgeware owns it and returns the app
    to the launcher.  That leaves an always-available escape hatch even if a
    server or Wi-Fi configuration is wrong.
    """

    def __init__(self):
        from machine import Pin
        self.a = Pin.board.BUTTON_A
        self.b = Pin.board.BUTTON_B
        self.up = Pin.board.BUTTON_UP
        self.down = Pin.board.BUTTON_DOWN
        self.ids = ((self.a, BUTTON_A, BTN_LEFT),
                    (self.b, BUTTON_B, BTN_RIGHT | BTN_FIRE),
                    (self.up, BUTTON_UP, BTN_UP),
                    (self.down, BUTTON_DOWN, BTN_DOWN))

    @staticmethod
    def pressed(pin):
        return not pin.value()

    def read(self):
        # Badgeware's input poller handles the badge's debouncing and shared
        # interrupt line. The direct Pin fallback keeps this app compatible
        # with firmware builds that expose only raw pin state.
        try:
            badge.poll()
        except Exception:
            pass
        buttons = 0
        for pin, button_id, bit in self.ids:
            try:
                down = badge.held(button_id)
            except Exception:
                down = self.pressed(pin)
            if down:
                buttons |= bit
        # The protocol keeps the three accelerometer fields for compatibility.
        # They are intentionally zero: controls are all physical buttons.
        return buttons, 0, 0, 0


class Terminal:
    def __init__(self):
        # Badgeware initialises these globals before launching an app.
        # LORES is a hardware-scaled 160x120 framebuffer. It fills the same
        # 320x240 panel as HIRES but cuts streaming work by four, enabling the
        # 20fps arcade profile over the badge's MicroPython Wi-Fi stack.
        self.full_res = getattr(settings, "FULL_RES", False)
        badge.mode((HIRES if self.full_res else LORES) | VSYNC)
        display.set_framerate(getattr(settings, "DISPLAY_FPS", 30))
        self.width = display.WIDTH
        self.height = display.HEIGHT
        expected = (320, 240) if self.full_res else (160, 120)
        if (self.width, self.height) != expected:
            raise RuntimeError("Tufty display mode is unavailable")

        # Tufty's framebuffer stores 0x00BBGGRR words.  The driver converts
        # those words to panel-native RGB565 in C while flushing the display.
        # Tufty's MicroPython exposes this as a writable byte memoryview.
        # Unlike CPython's memoryview it does not implement .cast(), so RGB
        # words are written with struct.pack_into below.
        self.framebuffer = memoryview(display)
        self.rgb565 = self._make_rgb565_lookup()

        self.caps = (CAP_DEFLATE | CAP_TUFTY_XRGB8888) if inflate else 0
        self.inputs = Inputs()
        self.sock = None
        self.recv_packet = None
        self.session = 0
        self.connected = False
        self.seq = 0
        self.last_frame_id = 0
        self.state = 0

        # A full 320x240 raw update plus headers fits here.  Reuse it for
        # every reassembly so the garbage collector stays out of the frame
        # path.  PSRAM makes this affordable on Tufty2350.
        self.buf = bytearray(self.width * self.height * 4 + 2048)
        self.mv = memoryview(self.buf)
        self.rx = bytearray(1500)
        self.rx_mv = memoryview(self.rx)
        self.frag_size = 1400
        self.asm_id = -1
        self.asm_mask = 0
        self.asm_count = 0
        self.asm_len = 0

        self.last_hello = 0
        self.last_input = 0
        self.last_ping = 0
        self.last_frame_ms = 0
        self.last_rx_ms = 0
        self.stale = False
        self.frames = self.bytes = self.rects = 0
        self.draw_us = self.abandoned = self.frags = 0
        self.stats_at = 0

    @staticmethod
    def _make_rgb565_lookup():
        """Pre-expand RGB565 once; rectangle copies then do table lookups."""
        # MicroPython's array type is deliberately smaller than CPython's and
        # does not guarantee sequence multiplication, so grow it explicitly.
        table = array("I")
        append = table.append
        for value in range(65536):
            red = (value >> 8) & 0xF8
            green = (value >> 3) & 0xFC
            blue = (value << 3) & 0xF8
            append(red | (green << 8) | (blue << 16))
        return table

    def status(self, line1, line2=""):
        screen.pen = color.rgb(0, 0, 0)
        screen.clear()
        screen.pen = color.rgb(255, 150, 55)
        screen.text(line1, 8, self.height // 2 - 12)
        if line2:
            screen.pen = color.rgb(160, 170, 190)
            screen.text(line2, 8, self.height // 2 + 4)
        display.update()
        print(line1, line2)

    # --- network ---------------------------------------------------------

    def wifi(self):
        ssid = getattr(secrets, "WIFI_SSID", "")
        password = getattr(secrets, "WIFI_PASSWORD", "")
        if not ssid:
            self.status("WIFI NOT CONFIGURED", "edit secrets.py in disk mode")
            return None

        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        if wlan.isconnected():
            return wlan

        self.status("WIFI", ssid[:30])
        wlan.connect(ssid, password)
        for _ in range(80):
            if wlan.isconnected():
                print("wifi:", wlan.ifconfig())
                return wlan
            time.sleep_ms(250)
        self.status("NO WIFI", "retrying")
        return None

    def open_socket(self):
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
        addr = socket.getaddrinfo(settings.SERVER_HOST, settings.SERVER_PORT)[0][-1]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect(addr)
        self.sock.setblocking(False)
        try:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65535)
        except Exception:
            pass
        self.recv_packet = self._pick_recv()

    def _pick_recv(self):
        if hasattr(self.sock, "recv_into"):
            return lambda: self.sock.recv_into(self.rx) or 0
        if hasattr(self.sock, "readinto"):
            return lambda: self.sock.readinto(self.rx) or 0
        if hasattr(self.sock, "recv"):
            def recv():
                data = self.sock.recv(len(self.rx))
                n = len(data)
                if n:
                    self.rx_mv[:n] = data
                return n
            return recv
        raise RuntimeError("socket has no usable receive method")

    def send_hello(self):
        token = getattr(settings, "TOKEN", "").encode()[:32]
        packet = (struct.pack("<BBH", MAGIC, PKT_HELLO, 0) +
                  struct.pack("<BBHHB", PROTO_VER, self.caps, self.width,
                              self.height, len(token)) + token)
        try:
            self.sock.send(packet)
        except OSError:
            pass
        self.last_hello = time.ticks_ms()

    def on_hello_ack(self, n):
        if n < 13:
            return
        session = struct.unpack_from("<H", self.rx, 2)[0]
        _ver, state, width, height, payload, tile = struct.unpack_from(
            "<BBHHHB", self.rx, 4)
        if state:
            self.connected = False
            self.status("SERVER REJECTED", "status %d" % state)
            return
        if (width, height) != (self.width, self.height):
            self.status("WRONG SERVER SIZE", "%dx%d, need %dx%d" %
                        (width, height, self.width, self.height))
            self.connected = False
            return
        self.session = session
        self.frag_size = payload or self.frag_size
        self.connected = True
        self.asm_id = -1
        self.last_frame_ms = self.last_rx_ms = time.ticks_ms()
        self.stale = False
        self.status("CONNECTED", "%dx%d  tile %d" % (width, height, tile))
        print("decoder: RGB565%s" % (" + deflate" if inflate else ""))

    # --- protocol and rendering -----------------------------------------

    def on_fragment(self, n):
        if n < FRAME_HDR_LEN:
            return
        frame_id, index, count, _flags, length = struct.unpack_from("<HBBBH", self.rx, 4)
        if not count or index >= count or n < FRAME_HDR_LEN + length:
            return
        self.frags += 1
        if frame_id != self.asm_id:
            if self.asm_id >= 0 and ((frame_id - self.asm_id) & 0xFFFF) >= 0x8000:
                return
            if self.asm_id >= 0:
                self.abandoned += 1
            self.asm_id = frame_id
            self.asm_mask = self.asm_len = 0
            self.asm_count = count

        offset = index * self.frag_size
        if offset + length > len(self.buf):
            return
        self.mv[offset:offset + length] = self.rx_mv[FRAME_HDR_LEN:FRAME_HDR_LEN + length]
        self.asm_mask |= 1 << index
        self.asm_len = max(self.asm_len, offset + length)
        if self.asm_mask != (1 << self.asm_count) - 1:
            return

        self.last_frame_id = frame_id
        self.asm_id = -1
        self.last_frame_ms = time.ticks_ms()
        self.bytes += self.asm_len
        self.apply_update(self.asm_len)
        self.last_input = time.ticks_ms()
        self.send_input()

    def apply_update(self, length):
        if length < UPDATE_HDR_LEN:
            return
        count, self.state = self.buf[0], self.buf[1]
        offset = UPDATE_HDR_LEN
        t0 = time.ticks_us()
        for _ in range(count):
            if offset + RECT_HDR_LEN > length:
                break
            x, y, width, height, encoding, n = struct.unpack_from(
                "<HHHHBH", self.buf, offset)
            offset += RECT_HDR_LEN
            if offset + n > length:
                break
            self.draw_rect(x, y, width, height, encoding, offset, n)
            offset += n
            self.rects += 1
        display.update()
        self.frames += 1
        self.draw_us += time.ticks_diff(time.ticks_us(), t0)

    def draw_rect(self, x, y, width, height, encoding, offset, n):
        if x + width > self.width or y + height > self.height or not width or not height:
            return
        if encoding == ENC_DEFLATE_XRGB8888:
            if inflate is None:
                return
            raw = inflate(bytes(self.mv[offset:offset + n]))
            needed = width * height * 4
            if len(raw) < needed:
                return
            framebuffer = self.framebuffer
            source = 0
            if x == 0 and y == 0 and width == self.width and height == self.height:
                framebuffer[:needed] = raw[:needed]
                return
            for row in range(y, y + height):
                target = (row * self.width + x) * 4
                row_bytes = width * 4
                framebuffer[target:target + row_bytes] = raw[source:source + row_bytes]
                source += row_bytes
            return

        if encoding == ENC_DEFLATE565:
            if inflate is None:
                return
            raw = inflate(bytes(self.mv[offset:offset + n]))
        elif encoding == ENC_RAW565:
            raw = self.mv[offset:offset + n]
        elif encoding == ENC_SOLID:
            if n < 2:
                return
            pixel = self.rgb565[(self.buf[offset] << 8) | self.buf[offset + 1]]
            framebuffer = self.framebuffer
            for row in range(y, y + height):
                first = (row * self.width + x) * 4
                for col in range(width):
                    struct.pack_into("<I", framebuffer, first + col * 4, pixel)
            return
        else:
            # JPEG is intentionally not advertised: Badgeware's stock image
            # stack has no JPEG-to-framebuffer path that can decode streamed
            # rectangles without allocating another full image.
            return

        needed = width * height * 2
        if len(raw) < needed:
            return
        table = self.rgb565
        framebuffer = self.framebuffer
        source = 0
        for row in range(y, y + height):
            target = (row * self.width + x) * 4
            stop = source + width * 2
            while source < stop:
                struct.pack_into("<I", framebuffer, target,
                                 table[(raw[source] << 8) | raw[source + 1]])
                source += 2
                target += 4

    # --- input and main loop --------------------------------------------

    def send_input(self):
        buttons, ax, ay, az = self.inputs.read()
        self.seq += 1
        packet = (struct.pack("<BBH", MAGIC, PKT_INPUT, self.session) +
                  struct.pack("<IHhhhH", self.seq, buttons, ax, ay, az,
                              self.last_frame_id))
        try:
            self.sock.send(packet)
        except OSError:
            pass

    def pump_rx(self):
        while True:
            try:
                n = self.recv_packet()
            except OSError:
                return
            if not n:
                return
            if n < 4 or self.rx[0] != MAGIC:
                continue
            self.last_rx_ms = time.ticks_ms()
            packet_type = self.rx[1]
            if packet_type == PKT_HELLO_ACK:
                self.on_hello_ack(n)
            elif packet_type == PKT_FRAME and self.connected:
                if struct.unpack_from("<H", self.rx, 2)[0] == self.session:
                    self.on_fragment(n)
            elif packet_type == PKT_KICK:
                self.connected = False
                self.status("DISCONNECTED", "server replaced this client")
            elif packet_type == PKT_PONG:
                pass

    def report(self, now):
        elapsed = time.ticks_diff(now, self.stats_at) / 1000.0
        if elapsed and self.frames:
            print("rx %.1f fps | draw %.1f ms | %.1f kB/frame | rects %d | lost %d | heap %dk" % (
                self.frames / elapsed, self.draw_us / 1000.0 / self.frames,
                self.bytes / 1024.0 / self.frames, self.rects, self.abandoned,
                gc.mem_free() // 1024))
        self.frames = self.bytes = self.rects = self.draw_us = 0
        self.abandoned = self.frags = 0
        self.stats_at = now
        gc.collect()

    def run(self):
        self.status("MICRO ARCADE", "connecting to Wi-Fi")
        while not self.wifi():
            time.sleep_ms(2000)
        self.open_socket()
        self.status("SERVER", "%s:%d" % (settings.SERVER_HOST, settings.SERVER_PORT))
        self.send_hello()
        self.stats_at = time.ticks_ms()
        while True:
            now = time.ticks_ms()
            self.pump_rx()
            if not self.connected:
                if time.ticks_diff(now, self.last_hello) >= HELLO_RETRY_MS:
                    self.send_hello()
            else:
                if time.ticks_diff(now, self.last_rx_ms) > LINK_TIMEOUT_MS:
                    self.connected = False
                    self.status("SIGNAL LOST", "reconnecting")
                    self.send_hello()
                elif time.ticks_diff(now, self.last_input) >= settings.INPUT_PERIOD_MS:
                    self.last_input = now
                    self.send_input()
                if time.ticks_diff(now, self.last_ping) >= PING_PERIOD_MS:
                    self.last_ping = now
                    try:
                        self.sock.send(struct.pack("<BBHI", MAGIC, PKT_PING,
                                                    self.session, now & 0xFFFFFFFF))
                    except OSError:
                        pass
            if getattr(settings, "DEBUG", False) and time.ticks_diff(now, self.stats_at) >= 5000:
                self.report(now)
            time.sleep_ms(1)


def main():
    # Do not swallow startup exceptions.  Badgeware's launcher catches an app
    # exception and renders its traceback on the badge, which is actionable;
    # retrying here used to look like a frozen application with no clue why.
    Terminal().run()


main()
