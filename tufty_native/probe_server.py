"""Tufty-native UDP/20002 JPEG transport benchmark.

This intentionally follows the one proven device route: UDP port 20002.  A
frame is paced fragment-by-fragment and the next one is not started until the
badge acknowledges the completed frame, so a slow device never receives a
backlog of stale video.
"""

import argparse
import io
import socket
import struct
import time

from PIL import Image, ImageDraw


HELLO = b"TVNC"
HELLO_ACK = b"TVNA"
VERSION = 1
FRAME = 70
ACK = 65
INPUT = 73
FRAGMENT_BYTES = 1200
FRAGMENT_GAP_MS = 4
RETRY_MS = 180


def make_background(width, height, phase=0, title="TUFTY STREAM"):
    """Detailed deterministic background used by both full and tile tests."""
    image = Image.new("RGB", (width, height))
    pixels = image.load()
    for y in range(height):
        for x in range(width):
            pixels[x, y] = ((x + phase) & 255,
                            (y * 2 + phase * 3) & 255,
                            (x * 3 + y + phase * 5) & 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((12, 12, width - 12, height - 12), outline=(255, 255, 255), width=2)
    draw.text((20, 24), title, fill=(255, 255, 255))
    return image


def make_image(width, height, sequence):
    """Moving detailed content, deliberately harder than a static menu."""
    image = make_background(width, height, sequence * 3, "TUFTY TCP STREAM")
    draw = ImageDraw.Draw(image)
    draw.text((20, 46), "frame %d" % sequence, fill=(255, 220, 64))
    radius = 18
    cx = 40 + (sequence * 5) % max(1, width - 80)
    cy = height // 2
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 fill=(20, 20, 20), outline=(0, 255, 255), width=3)
    return image


def make_jpeg(width, height, quality, sequence):
    image = make_image(width, height, sequence)
    data = io.BytesIO()
    image.save(data, format="JPEG", quality=quality, optimize=True, subsampling=2)
    return data.getvalue()


class ProbeServer:
    def __init__(self, host, port, width, height, fps, quality, gap_ms, retry_ms):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.sock.setblocking(False)
        self.width, self.height = width, height
        self.period = 1.0 / fps
        self.quality = quality
        self.gap_s = gap_ms / 1000.0
        self.retry_s = retry_ms / 1000.0
        self.client = None
        self.sequence = 0
        self.active_packets = None
        self.active_index = 0
        self.active_id = None
        self.active_started = 0.0
        self.active_first_started = 0.0
        self.last_fragment = 0.0
        self.next_frame = time.monotonic()
        self.bursts = self.bytes_sent = self.inputs = 0
        self.completed = self.retries = 0
        self.ack_latency_sum = self.ack_latency_max = 0.0
        self.last_report = time.monotonic()

    def start_frame(self, now):
        self.sequence = (self.sequence + 1) & 0xffff
        jpeg = make_jpeg(self.width, self.height, self.quality, self.sequence)
        count = max(1, (len(jpeg) + FRAGMENT_BYTES - 1) // FRAGMENT_BYTES)
        self.active_packets = []
        for index in range(count):
            chunk = jpeg[index * FRAGMENT_BYTES:(index + 1) * FRAGMENT_BYTES]
            self.active_packets.append(bytes((FRAME,)) + struct.pack("<HBBH", self.sequence, index, count, len(chunk)) + chunk)
        self.active_id = self.sequence
        self.active_index = 0
        self.active_started = now
        self.active_first_started = now
        self.last_fragment = now - self.gap_s

    def on_packet(self, data, addr):
        if data.startswith(HELLO) and len(data) >= 9 and data[4] == VERSION:
            self.client = addr
            self.active_packets = None
            self.active_index = 0
            self.active_id = None
            self.sock.sendto(HELLO_ACK + bytes((VERSION,)) + struct.pack("<HH", self.width, self.height), addr)
            print("probe client %s:%d" % addr)
            return
        if addr != self.client or not data:
            return
        if data[0] == ACK and len(data) >= 3:
            frame_id = struct.unpack_from("<H", data, 1)[0]
            if frame_id == self.active_id:
                latency = time.monotonic() - self.active_first_started
                self.completed += 1
                self.ack_latency_sum += latency
                self.ack_latency_max = max(self.ack_latency_max, latency)
                self.active_packets = None
                self.active_index = 0
                self.active_id = None
                self.next_frame = time.monotonic()
        elif data[0] == INPUT and len(data) >= 7:
            _seq, buttons = struct.unpack_from("<IH", data, 1)
            self.inputs += 1
            if buttons:
                print("input %04x" % buttons)

    def run(self):
        print("Tufty UDP probe listening on %s:%d %dx%d q%d paced %dms" %
              (self.sock.getsockname()[0], self.sock.getsockname()[1], self.width,
               self.height, self.quality, round(self.gap_s * 1000)))
        while True:
            while True:
                try:
                    data, addr = self.sock.recvfrom(1500)
                except BlockingIOError:
                    break
                self.on_packet(data, addr)

            now = time.monotonic()
            if self.client and self.active_packets is None and now >= self.next_frame:
                self.start_frame(now)
                self.next_frame = now + self.period
            if self.active_packets and self.active_index < len(self.active_packets) and now - self.last_fragment >= self.gap_s:
                packet = self.active_packets[self.active_index]
                self.sock.sendto(packet, self.client)
                self.active_index += 1
                self.bytes_sent += len(packet)
                self.last_fragment = now
                if self.active_index == len(self.active_packets):
                    self.bursts += 1
            # A lost fragment does not cause a burst or a display backlog.
            # Repeat the *same* frame so the badge can finish its reassembly
            # from whichever fragments reached it, rather than abandoning it.
            if (self.active_id is not None and self.active_packets and
                    self.active_index == len(self.active_packets) and
                    now - self.active_started > self.retry_s):
                self.active_index = 0
                self.active_started = now
                self.retries += 1
            if now - self.last_report >= 5:
                elapsed = now - self.last_report
                average_ack = (self.ack_latency_sum / self.completed * 1000.0
                               if self.completed else 0.0)
                print("probe: delivered %.1f fps %.1f kB/s ack %.0f/%.0fms retries %d bursts %d inputs %d" %
                      (self.completed / elapsed, self.bytes_sent / 1024.0 / elapsed,
                       average_ack, self.ack_latency_max * 1000.0, self.retries,
                       self.bursts, self.inputs))
                self.bursts = self.bytes_sent = self.inputs = 0
                self.completed = self.retries = 0
                self.ack_latency_sum = self.ack_latency_max = 0.0
                self.last_report = now
            time.sleep(0.001)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=20002)
    ap.add_argument("--size", default="320x240")
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--quality", type=int, default=45)
    ap.add_argument("--fragment-gap", type=int, default=FRAGMENT_GAP_MS)
    ap.add_argument("--retry-ms", type=int, default=RETRY_MS,
                    help="re-send an incomplete frame after this many milliseconds")
    args = ap.parse_args()
    width, height = (int(n) for n in args.size.lower().split("x", 1))
    ProbeServer(args.host, args.port, width, height, args.fps, args.quality,
                args.fragment_gap, args.retry_ms).run()


if __name__ == "__main__":
    main()
