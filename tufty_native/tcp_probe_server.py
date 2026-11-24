"""Reliable full-frame JPEG benchmark for the Tufty-native client.

UDP was useful to prove the badge's Wi-Fi route, but its small receive queue
loses fragments faster than a full 320x240 JPEG can be reassembled.  This
probe uses the same numeric port (20002) over TCP: the transport guarantees a
complete JPEG arrives in order, and the badge acknowledges each displayed
frame before the next one is created.
"""

import argparse
import socket
import struct
import time
import zlib

from probe_server import VERSION, make_image, make_jpeg


HELLO = b"TVNC"
HELLO_ACK = b"TVNA"
FRAME = b"TFRA"
ACK = ord("A")
INPUT = ord("I")
ENC_JPEG = 1
ENC_XRGB = 2
ENC_DEFLATE_XRGB = 3
ENC_XRGB_TILES = 4
TILE_SIZE = 20
_TILE_BACKGROUNDS = {}


def profile_label(profile):
    encoding, width, height, quality = profile
    name = ("jpeg", "raw", "zlib", "tiles")[encoding - 1]
    return "%s:%dx%d%s" % (name, width, height,
                              ("@%d" % quality) if encoding == ENC_JPEG else "")


def recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise ConnectionError("client disconnected")
        data.extend(part)
    return bytes(data)


def make_tile_image(width, height, sequence):
    """Static detailed scene plus one moving object for dirty-tile testing."""
    from PIL import ImageDraw
    key = (width, height)
    base = _TILE_BACKGROUNDS.get(key)
    if base is None:
        base = make_image(width, height, 0)
        # `make_image` adds a circle. Paint a fixed background over it once;
        # copying this finished backdrop is C-level and avoids regenerating
        # 19,200 pixels for every tiny tile update.
        draw = ImageDraw.Draw(base)
        draw.rectangle((0, height // 2 - 24, width - 1, height // 2 + 24),
                       fill=(60, 80, 115))
        _TILE_BACKGROUNDS[key] = base
    image = base.copy()
    draw = ImageDraw.Draw(image)
    radius = 12
    cx = 16 + (sequence * 3) % max(1, width - 32)
    cy = height // 2
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 fill=(15, 15, 15), outline=(0, 255, 255), width=2)
    return image


def changed_tile_payload(previous, current, width, height, tile=TILE_SIZE):
    """Raw XRGB dirty tiles. Rectangle copies on the badge stay C-level."""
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
                stop = start + w * 4
                if current[start:stop] != previous[start:stop]:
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


class ProbeServer:
    def __init__(self, host, port, width, height, fps, profiles, profile_seconds, window):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind((host, port))
        self.listener.listen(1)
        self.width, self.height = width, height
        self.period = 1.0 / fps
        self.profiles = profiles
        self.profile_seconds = profile_seconds
        self.window = window

    def serve_client(self, client, address):
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client.settimeout(10)
        hello = recv_exact(client, 9)
        if hello[:4] != HELLO or hello[4] != VERSION:
            raise ValueError("invalid client hello")
        client.sendall(HELLO_ACK + struct.pack("<BHH", VERSION, self.width, self.height))
        print("probe client %s:%d" % address)

        sequence = profile_index = 0
        completed = bytes_sent = inputs = 0
        decode_sum = blit_sum = present_sum = 0
        reference = None
        profile_started = time.monotonic()
        next_frame = profile_started
        pending = {}
        print("profile %s for %ds" % (profile_label(self.profiles[profile_index]), self.profile_seconds))
        while True:
            now = time.monotonic()
            # Do not mix references from two profiles.  TCP guarantees that
            # every sent tile arrives in order, but a profile boundary still
            # waits for its small in-flight window to retire.
            if now - profile_started >= self.profile_seconds and not pending:
                elapsed = now - profile_started
                print("profile %s: delivered %.1f fps %.1f kB/s frame %.1f kB client decode/blit/present %.1f/%.1f/%.1fms inputs %d" %
                      (profile_label(self.profiles[profile_index]),
                       completed / elapsed, bytes_sent / 1024.0 / elapsed,
                       bytes_sent / 1024.0 / completed,
                       decode_sum / 1000.0 / completed,
                       blit_sum / 1000.0 / completed,
                       present_sum / 1000.0 / completed, inputs))
                completed = bytes_sent = inputs = 0
                decode_sum = blit_sum = present_sum = 0
                profile_index = (profile_index + 1) % len(self.profiles)
                reference = None
                profile_started = now
                next_frame = now
                print("profile %s for %ds" %
                      (profile_label(self.profiles[profile_index]), self.profile_seconds))

            # A two-frame window hides the TCP round trip behind the badge's
            # 12ms presentation.  It is deliberately bounded: an occasional
            # slow badge can never accumulate seconds of obsolete video.
            if len(pending) < self.window and now >= next_frame:
                sequence = (sequence + 1) & 0xffff
                encoding, frame_width, frame_height, quality = self.profiles[profile_index]
                source_raw = None
                if encoding == ENC_JPEG:
                    payload = make_jpeg(frame_width, frame_height, quality, sequence)
                else:
                    image = (make_tile_image(frame_width, frame_height, sequence)
                             if encoding == ENC_XRGB_TILES else
                             make_image(frame_width, frame_height, sequence))
                    source_raw = image.tobytes("raw", "RGBX")
                    if encoding == ENC_DEFLATE_XRGB:
                        payload = zlib.compress(source_raw, 1)
                    elif encoding == ENC_XRGB_TILES and reference is not None:
                        payload = changed_tile_payload(reference, source_raw, frame_width, frame_height)
                    else:
                        encoding = ENC_XRGB       # first tile keyframe
                        payload = source_raw
                    # TCP is ordered, so the next tile update may reference
                    # this one even before its ACK reaches the PC.
                    reference = source_raw
                client.sendall(FRAME + struct.pack("<BHHHI", encoding, sequence, frame_width,
                                                   frame_height, len(payload)) + payload)
                pending[sequence] = True
                bytes_sent += len(payload)
                next_frame += self.period
                if next_frame < now:
                    next_frame = now + self.period
                continue

            # The client sends compact input records as well as frame ACKs.
            # The timeout is only the next scheduled send; it never blocks a
            # ready acknowledgement behind a fixed sleep.
            timeout = 0.05 if len(pending) >= self.window else max(0.001, next_frame - now)
            client.settimeout(timeout)
            try:
                kind = recv_exact(client, 1)[0]
            except socket.timeout:
                continue
            if kind == ACK:
                frame_id, decode_us, blit_us, present_us = struct.unpack("<HIII", recv_exact(client, 14))
                if frame_id in pending:
                    del pending[frame_id]
                    completed += 1
                    decode_sum += decode_us
                    blit_sum += blit_us
                    present_sum += present_us
            elif kind == INPUT:
                _seq, buttons = struct.unpack("<IH", recv_exact(client, 6))
                inputs += 1
                if buttons:
                    print("input %04x" % buttons)
            else:
                raise ValueError("unknown client record %d" % kind)

    def run(self):
        host, port = self.listener.getsockname()
        print("Tufty TCP probe listening on %s:%d canvas %dx%d profiles %s target %.0ffps" %
              (host, port, self.width, self.height,
               ",".join(profile_label(profile) for profile in self.profiles),
               1.0 / self.period))
        while True:
            client, address = self.listener.accept()
            try:
                self.serve_client(client, address)
            except (ConnectionError, OSError, ValueError) as exc:
                print("probe client ended: %s" % exc)
            finally:
                client.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=20002)
    ap.add_argument("--size", default="320x240")
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--quality", type=int, default=45)
    ap.add_argument("--qualities", default="",
                    help="comma-separated JPEG quality test suite; overrides --quality")
    ap.add_argument("--profiles", default="",
                    help="comma-separated jpeg:size@quality, raw:size, zlib:size or tiles:size tests")
    ap.add_argument("--profile-seconds", type=int, default=12,
                    help="seconds to measure each quality profile")
    ap.add_argument("--window", type=int, default=2,
                    help="maximum reliable frames in flight (default: 2)")
    args = ap.parse_args()
    width, height = (int(n) for n in args.size.lower().split("x", 1))
    qualities = [int(value) for value in args.qualities.split(",") if value.strip()]
    if args.profiles:
        profiles = []
        for value in args.profiles.split(","):
            kind, dimensions = value.strip().split(":", 1)
            kind = kind.lower()
            if kind not in ("jpeg", "raw", "zlib", "tiles"):
                ap.error("profile type must be jpeg, raw, zlib or tiles")
            if "@" in dimensions:
                dimensions, quality = dimensions.rsplit("@", 1)
            else:
                quality = "0"
            if kind == "jpeg" and not int(quality):
                ap.error("jpeg profile needs @quality")
            frame_width, frame_height = (int(n) for n in dimensions.lower().split("x", 1))
            profiles.append(((ENC_JPEG, ENC_XRGB, ENC_DEFLATE_XRGB, ENC_XRGB_TILES)[("jpeg", "raw", "zlib", "tiles").index(kind)],
                             frame_width, frame_height, int(quality)))
    else:
        profiles = [(ENC_JPEG, width, height, quality) for quality in (qualities or [args.quality])]
    if any(frame_width < 1 or frame_width > width or frame_height < 1 or frame_height > height
           or (encoding == ENC_JPEG and (quality < 1 or quality > 95))
           for encoding, frame_width, frame_height, quality in profiles):
        ap.error("profiles must fit the canvas and use JPEG quality 1..95")
    if args.window < 1 or args.window > 4:
        ap.error("window must be in range 1..4")
    ProbeServer(args.host, args.port, width, height, args.fps, profiles,
                args.profile_seconds, args.window).run()


if __name__ == "__main__":
    main()
