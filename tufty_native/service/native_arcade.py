"""Tufty-specific TCP arcade transport.

This is intentionally separate from ``service/microstream``'s UDP/M5 wire
protocol.  It reuses only the PC-side game sources and kiosk state machine.

Protocol v2 (badge app v2): every new, changed frame is one 256-colour PNG
of the picture's own size (the badge centres it on its 160x120 screen), and
an unchanged screen costs only a heartbeat.  The badge decodes on core 0
while core 1 presents the previous frame; tufty_native/bench measured this
at 53 fps for full 160x120 frames and 68 fps for 160x90.

Protocol v1 (older badge apps): a full raw XRGB keyframe followed by raw
changed tiles.  Still served to v1 badges.
"""

import io
import select
import socket
import struct
import time

import numpy as np
from PIL import Image

from microstream import protocol as P
from microstream.codec import Scaler, to_tufty_xrgb_bytes
from microstream.profiles import DoomProfile


HELLO = b"TARC"
HELLO_ACK = b"TARA"
FRAME = b"TFRM"
VERSION = 1
VERSION_PNG = 2
ACK = ord("A")
INPUT = ord("I")

ENC_XRGB = 2
ENC_XRGB_TILES = 4
ENC_HEARTBEAT = 5
ENC_PNG = 6
PNG_COLORS = 256
TILE_SIZE = 20
HEADER_BYTES = 15
HEARTBEAT_MS = 1000

NATIVE_B = 1 << 0
NATIVE_A = 1 << 1
NATIVE_UP = 1 << 2
NATIVE_DOWN = 1 << 3
NATIVE_C = 1 << 4


def now_ms():
    return int(time.monotonic() * 1000)


def map_buttons(bits):
    """Map the verified Tufty switches to Micro Arcade's game vocabulary.

    B is the primary fire/select control.  C is physical right, while its
    optional second-action behaviour is supplied by a title's existing key
    mapping rather than by silently combining actions.
    """
    out = 0
    if bits & NATIVE_A:
        out |= P.BTN_LEFT
    if bits & NATIVE_B:
        out |= P.BTN_FIRE
    if bits & NATIVE_UP:
        out |= P.BTN_UP
    if bits & NATIVE_DOWN:
        out |= P.BTN_DOWN
    if bits & NATIVE_C:
        out |= P.BTN_RIGHT
    return out


def scale_content(rgb, width, height, crop=None, pixel_aspect=1.0):
    """Scale a source frame to fit width x height without padding: the badge
    centres the picture, so letterbox bars cost neither bytes nor decode."""
    img = Image.fromarray(rgb)
    if crop:
        x, y, w, h = crop
        img = img.crop((x, y, x + w, y + h))
    src_aspect = img.width / (img.height * pixel_aspect)
    if src_aspect > width / height:
        dw, dh = width, max(1, round(width / src_aspect))
    else:
        dw, dh = max(1, round(height * src_aspect)), height
    # BOX averages every source pixel that lands in a destination one
    # (nearest-neighbour makes DOOM's wall textures strobe).
    return np.asarray(img.resize((dw, dh), Image.BOX), dtype=np.uint8)


def png8_payload(rgb, colors=PNG_COLORS):
    """Adaptive-palette PNG.  A frame with no more than `colors` colours (DOS
    titles, menus) is exact; others get the best octree palette."""
    img = Image.fromarray(rgb).quantize(colors=colors, method=Image.Quantize.FASTOCTREE,
                                        dither=Image.Dither.NONE)
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=6)
    return buf.getvalue()


def changed_tile_payload(previous, current, width, height, tile=TILE_SIZE):
    """Encode only tile pixels that differ from the retained client frame."""
    stride = width * 4
    out = bytearray(b"\x00")
    count = 0
    for y in range(0, height, tile):
        h = min(tile, height - y)
        for x in range(0, width, tile):
            w = min(tile, width - x)
            changed = False
            for row in range(y, y + h):
                start = row * stride + x * 4
                if current[start:start + w * 4] != previous[start:start + w * 4]:
                    changed = True
                    break
            if not changed:
                continue
            block = bytearray()
            for row in range(y, y + h):
                start = row * stride + x * 4
                block.extend(current[start:start + w * 4])
            out.extend(struct.pack("<BBBBH", x, y, w, h, len(block)))
            out.extend(block)
            count += 1
    out[0] = count
    return bytes(out)


class NativeArcadeServer:
    """One badge and one source, with bounded reliable frame pipelining."""

    def __init__(self, source, profile, host="0.0.0.0", port=20002,
                 fps=20, keyframe_ms=2500, window=2, tile=TILE_SIZE):
        self.source = source
        self.profile = profile
        self.host, self.port = host, port
        self.width, self.height = 160, 120
        self.period = 1.0 / fps
        self.keyframe_ms = keyframe_ms
        self.window = window
        self.tile = tile
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind((host, port))
        self.listener.listen(1)
        self.listener.setblocking(False)
        self.client = None
        self.handshaken = False
        self.client_version = VERSION
        self.last_png_key = None
        self.rx = bytearray()
        # At most one record waits in user space. Blocking sendall() on a
        # 75kB keyframe starves both source polling and button handling.
        self.tx = bytearray()
        self.tx_at = 0
        self.latest = None
        self.state = P.STATE_MENU
        self.scaler = None
        self.geometry = None
        self.reference = None
        self.pending = {}
        self.sequence = 0
        self.last_keyframe = 0
        self.held_keys = set()
        self.last_native_buttons = 0
        self.next_frame = time.monotonic()
        self.last_wire_ms = 0
        self.last_stats = time.monotonic()
        self.sent = self.acked = self.bytes_sent = self.inputs = 0
        self.src_frames = 0
        # running totals for front ends (report() resets the per-period ones)
        self.total_sent = self.total_acked = self.total_bytes = 0
        self.last_delay_ms = 0.0          # send to badge-shown, smoothed
        self.running = True

    def active_profile(self):
        return getattr(self.source, "profile", None) or self.profile

    def source_geometry(self):
        geometry = getattr(self.source, "geometry", None)
        if callable(geometry):
            return geometry()
        return (self.source.width, self.source.height,
                self.source.default_crop, self.source.pixel_aspect)

    def sync_geometry(self):
        geom = self.source_geometry()
        if geom == self.geometry:
            return
        self.geometry = geom
        width, height, crop, aspect = geom
        self.scaler = Scaler(self.width, self.height, crop=crop,
                             letterbox=True, pixel_aspect=aspect)
        self.force_keyframe()
        print("geometry: %dx%d crop=%s aspect=%.2f" % (width, height, crop, aspect))

    def force_keyframe(self):
        self.last_png_key = None
        self.reference = None
        self.pending = {}
        self.last_keyframe = 0

    def release_keys(self):
        for key in self.held_keys:
            self.source.send_key(0, key)
        self.held_keys = set()

    def close_client(self, reason):
        if self.client is None:
            return
        try:
            self.client.close()
        except OSError:
            pass
        self.client = None
        self.handshaken = False
        self.rx = bytearray()
        self.tx = bytearray()
        self.tx_at = 0
        self.force_keyframe()
        self.release_keys()
        self.last_native_buttons = 0
        self.source.set_raw_input(0, (0, 0, 0))
        print("client disconnected: %s" % reason)

    def accept_client(self):
        try:
            client, address = self.listener.accept()
        except BlockingIOError:
            return
        if self.client is not None:
            self.close_client("replaced")
        client.setblocking(False)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.client = client
        self.handshaken = False
        self.client_address = address
        self.rx = bytearray()
        self.tx = bytearray()
        self.tx_at = 0
        self.force_keyframe()
        print("client %s:%d opening" % address)

    def queue_packet(self, data):
        self.tx.extend(data)

    def pump_tx(self):
        """Drain queued TCP bytes without blocking the game loop."""
        if self.client is None or not self.tx:
            return
        try:
            count = self.client.send(memoryview(self.tx)[self.tx_at:])
        except (BlockingIOError, InterruptedError):
            return
        except OSError as exc:
            self.close_client("write %s" % getattr(exc, "errno", "?"))
            return
        if not count:
            self.close_client("write closed")
            return
        self.tx_at += count
        if self.tx_at >= len(self.tx):
            self.tx = bytearray()
            self.tx_at = 0

    def process_hello(self):
        if len(self.rx) < 9:
            return False
        hello = bytes(self.rx[:9])
        del self.rx[:9]
        if hello[:4] != HELLO or hello[4] not in (VERSION, VERSION_PNG):
            self.close_client("bad hello")
            return False
        self.client_version = hello[4]
        panel = struct.unpack_from("<HH", hello, 5)
        if panel != (320, 240):
            self.close_client("wrong panel")
            return False
        self.queue_packet(HELLO_ACK + struct.pack("<BHH", self.client_version,
                                                  self.width, self.height))
        self.handshaken = True
        self.force_keyframe()
        print("client %s:%d connected 160x120 %s" % (
            self.client_address[0], self.client_address[1],
            "png8 v2" if self.client_version == VERSION_PNG else "tiles=%d" % self.tile))
        return True

    def apply_buttons(self, native_bits):
        buttons = map_buttons(native_bits)
        # The reel is cabinet attract mode rather than active play: one B
        # press advances immediately.  Passing it through still preserves the
        # global hold-B-to-menu gesture in KioskSource.
        if (native_bits & NATIVE_B and not (self.last_native_buttons & NATIVE_B) and
                getattr(self.source, "mode", None) == "reel"):
            self.source.next_title()
        self.last_native_buttons = native_bits
        self.source.set_raw_input(buttons, (0, 0, 0))
        want = self.active_profile().held_keys(buttons, (0, 0, 0), self.state, now_ms())
        pressed = want - self.held_keys
        released = self.held_keys - want
        for key in pressed:
            self.source.send_key(1, key)
        for key in released:
            self.source.send_key(0, key)
        self.held_keys = want

    def process_records(self):
        while self.client is not None:
            if not getattr(self, "handshaken", False):
                return self.process_hello()
            if not self.rx:
                return True
            kind = self.rx[0]
            needed = 15 if kind == ACK else 7 if kind == INPUT else 1
            if len(self.rx) < needed:
                return True
            record = bytes(self.rx[:needed])
            del self.rx[:needed]
            if kind == ACK:
                frame_id, _decode_us, _blit_us, _present_us = struct.unpack_from("<HIII", record, 1)
                if frame_id in self.pending:
                    sent_at = self.pending.pop(frame_id)
                    self.acked += 1
                    self.total_acked += 1
                    if isinstance(sent_at, float):
                        delay = (time.monotonic() - sent_at) * 1000
                        self.last_delay_ms += (delay - self.last_delay_ms) * 0.2
            elif kind == INPUT:
                _input_id, buttons = struct.unpack_from("<IH", record, 1)
                self.inputs += 1
                self.apply_buttons(buttons)
            else:
                self.close_client("bad record")
                return False
        return False

    def pump_client(self):
        if self.client is None:
            return
        try:
            while True:
                chunk = self.client.recv(4096)
                if not chunk:
                    self.close_client("closed")
                    return
                self.rx.extend(chunk)
                if len(chunk) < 4096:
                    break
        except BlockingIOError:
            pass
        except OSError as exc:
            self.close_client("read %s" % getattr(exc, "errno", "?"))
            return
        self.process_records()

    def poll_source(self):
        frame = self.source.poll()
        if frame is not None:
            self.src_frames += 1
            self.latest, self.state = frame
            self.sync_geometry()

    def send_frame(self, now):
        if self.client is None or not getattr(self, "handshaken", False) or self.latest is None:
            return
        # Do not queue a second large payload in user space. TCP already
        # preserves frame order, and this keeps latency bounded on scenes that
        # change most of the screen (such as DOOM).
        if self.tx or len(self.pending) >= self.window:
            return
        if self.client_version == VERSION_PNG:
            self.send_png_frame(now)
            return
        raw = to_tufty_xrgb_bytes(self.scaler.scale(self.latest))
        keyframe = self.reference is None or now - self.last_keyframe >= self.keyframe_ms
        if keyframe:
            encoding, payload = ENC_XRGB, raw
        else:
            payload = changed_tile_payload(self.reference, raw, self.width, self.height, self.tile)
            if payload[0] == 0:
                self.send_heartbeat(now)
                return
            encoding = ENC_XRGB_TILES
        self.sequence = (self.sequence + 1) & 0xFFFF
        packet = FRAME + struct.pack("<BHHHI", encoding, self.sequence,
                                     self.width, self.height, len(payload)) + payload
        self.queue_packet(packet)
        self.pending[self.sequence] = raw
        self.reference = raw
        self.sent += 1
        self.bytes_sent += len(payload)
        self.last_wire_ms = now
        if keyframe:
            self.last_keyframe = now

    def send_png_frame(self, now):
        _width, _height, crop, aspect = self.geometry
        rgb = scale_content(self.latest, self.width, self.height, crop, aspect)
        key = (rgb.shape, rgb.tobytes())
        if key == self.last_png_key:
            self.send_heartbeat(now)
            return
        payload = png8_payload(rgb)
        self.sequence = (self.sequence + 1) & 0xFFFF
        self.queue_packet(FRAME + struct.pack("<BHHHI", ENC_PNG, self.sequence,
                                              rgb.shape[1], rgb.shape[0], len(payload)) + payload)
        self.pending[self.sequence] = time.monotonic()
        self.last_png_key = key
        self.sent += 1
        self.total_sent += 1
        self.bytes_sent += len(payload)
        self.total_bytes += len(payload)
        self.last_wire_ms = now

    def send_heartbeat(self, now):
        """Prove a quiet server is alive and give the badge a watchdog edge."""
        if now - self.last_wire_ms < HEARTBEAT_MS or self.tx or len(self.pending) >= self.window:
            return
        self.sequence = (self.sequence + 1) & 0xFFFF
        if self.client_version == VERSION_PNG:
            self.queue_packet(FRAME + struct.pack("<BHHHI", ENC_HEARTBEAT, self.sequence,
                                                  self.width, self.height, 0))
        else:
            # A zero-tile update is a no-op every v1 client understands.
            self.queue_packet(FRAME + struct.pack("<BHHHI", ENC_XRGB_TILES, self.sequence,
                                                  self.width, self.height, 1) + b"\x00")
        self.pending[self.sequence] = None
        self.last_wire_ms = now

    def report(self, now):
        elapsed = now - self.last_stats
        if elapsed < 5000:
            return
        if self.sent:
            print("stream: source %.1f fps, %.1f sent fps %.1f ack fps %.1f kB/s %.1f kB/frame in-flight %d inputs %d" % (
                self.src_frames * 1000.0 / elapsed,
                self.sent * 1000.0 / elapsed, self.acked * 1000.0 / elapsed,
                self.bytes_sent / 1024.0 * 1000.0 / elapsed,
                self.bytes_sent / 1024.0 / self.sent, len(self.pending), self.inputs))
        self.sent = self.acked = self.bytes_sent = self.inputs = 0
        self.src_frames = 0
        self.last_stats = now

    def run(self):
        print("Tufty native arcade TCP listening on %s:%d 160x120 max %dfps tile=%d window=%d" % (
            self.host, self.port, round(1.0 / self.period), self.tile, self.window))
        while self.running:
            self.accept_client()
            self.pump_tx()
            self.pump_client()
            self.poll_source()
            now = time.monotonic()
            if now >= self.next_frame:
                self.send_frame(now_ms())
                self.next_frame = now + self.period
            self.report(now_ms())
            time.sleep(0.001)

    def stop(self):
        self.running = False

    def close(self):
        self.close_client("server stopping")
        self.listener.close()
