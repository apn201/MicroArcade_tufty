"""JPEG transport probe for the Tufty-native Micro Arcade rebuild.

This is deliberately not the old MicroArcade protocol.  It measures one
Badgeware JPEG decode/present path over a bounded TCP stream before game
sources are attached.
"""

import argparse
import io
import selectors
import socket
import struct
import time

from PIL import Image, ImageDraw


HELLO = b"TVNC"
HELLO_ACK = b"TVNA"
VERSION = 1
FRAME_HEADER_FORMAT = "<BIHHI"
FRAME_HEADER_SIZE = 13
INPUT_HEADER_FORMAT = "<BIH"
INPUT_HEADER_SIZE = 7


def make_jpeg(width, height, quality, sequence):
    """A moving, detailed frame; intentionally harder than a static menu."""
    image = Image.new("RGB", (width, height))
    px = image.load()
    phase = sequence * 3
    for y in range(height):
        for x in range(width):
            px[x, y] = ((x + phase) & 255,
                        (y * 2 + phase * 3) & 255,
                        (x * 3 + y + phase * 5) & 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((12, 12, width - 12, height - 12), outline=(255, 255, 255), width=2)
    draw.text((20, 24), "TUFTY NATIVE JPEG", fill=(255, 255, 255))
    draw.text((20, 46), "frame %d" % sequence, fill=(255, 220, 64))
    radius = 18
    cx = 40 + (sequence * 5) % max(1, width - 80)
    cy = height // 2
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(20, 20, 20), outline=(0, 255, 255), width=3)
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality, optimize=True, subsampling=2)
    return out.getvalue()


def recv_hello(conn):
    data = bytearray()
    deadline = time.monotonic() + 5
    while len(data) < 9 and time.monotonic() < deadline:
        try:
            piece = conn.recv(9 - len(data))
        except BlockingIOError:
            time.sleep(0.005)
            continue
        if not piece:
            return None
        data += piece
    if len(data) != 9 or data[:4] != HELLO or data[4] != VERSION:
        return None
    return struct.unpack_from("<HH", data, 5)


def serve(conn, width, height, fps, quality):
    conn.setblocking(False)
    conn.sendall(HELLO_ACK + bytes((VERSION,)) + struct.pack("<HH", width, height))
    sequence = 0
    pending = b""
    pending_at = 0
    frame_period = 1.0 / fps
    next_frame = time.monotonic()
    sent = 0
    bytes_sent = 0
    inputs = 0
    last_report = time.monotonic()
    rx = bytearray()

    while True:
        try:
            packet = conn.recv(256)
            if not packet:
                return
            rx += packet
            while len(rx) >= INPUT_HEADER_SIZE:
                kind, _input_seq, buttons = struct.unpack_from(INPUT_HEADER_FORMAT, rx)
                if kind != ord("I"):
                    del rx[:1]
                    continue
                del rx[:INPUT_HEADER_SIZE]
                inputs += 1
                if buttons:
                    print("input %04x" % buttons)
        except BlockingIOError:
            pass

        now = time.monotonic()
        if not pending and now >= next_frame:
            sequence += 1
            jpeg = make_jpeg(width, height, quality, sequence)
            pending = struct.pack(FRAME_HEADER_FORMAT, ord("F"), sequence, width, height, len(jpeg)) + jpeg
            pending_at = now
            next_frame = now + frame_period

        if pending:
            try:
                n = conn.send(pending)
                if n:
                    pending = pending[n:]
                    bytes_sent += n
                if not pending:
                    sent += 1
            except BlockingIOError:
                pass

        if now - last_report >= 5:
            elapsed = now - last_report
            print("probe: %.1f fps, %.1f kB/s, inputs %d" %
                  (sent / elapsed, bytes_sent / 1024.0 / elapsed, inputs))
            sent = bytes_sent = inputs = 0
            last_report = now
        time.sleep(0.001)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=20003)
    ap.add_argument("--size", default="320x240")
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--quality", type=int, default=45)
    args = ap.parse_args()
    width, height = (int(n) for n in args.size.lower().split("x", 1))
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((args.host, args.port))
    listener.listen(1)
    print("Tufty JPEG probe listening on %s:%d %dx%d q%d target %dfps" %
          (args.host, args.port, width, height, args.quality, args.fps))
    while True:
        conn, addr = listener.accept()
        print("probe client %s:%d" % addr)
        try:
            requested = recv_hello(conn)
            if not requested:
                print("bad probe hello")
                continue
            if requested != (width, height):
                print("client requested %s; serving %dx%d" % (requested, width, height))
            serve(conn, width, height, args.fps, args.quality)
        except (ConnectionError, OSError) as exc:
            print("probe client disconnected: %s" % exc)
        finally:
            conn.close()


if __name__ == "__main__":
    main()
