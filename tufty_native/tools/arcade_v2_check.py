"""Check the arcade service's protocol v2 from the PC, without a badge.

    python tufty_native/tools/arcade_v2_check.py [--seconds 8] [--out frame.png]

Connects like a v2 badge, acknowledges every frame immediately, decodes the
PNGs with Pillow and reports frame rate, frame sizes and picture sizes.  The
badge adds its own ~10-12 ms decode, so this shows what the PC sends, not
what the badge reaches.
"""

import argparse
import io
import socket
import struct
import time

from PIL import Image

HELLO, HELLO_ACK, FRAME = b"TARC", b"TARA", b"TFRM"
ENC_HEARTBEAT, ENC_PNG = 5, 6


def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("server closed")
        buf.extend(chunk)
    return bytes(buf)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=20002)
    ap.add_argument("--seconds", type=float, default=8)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    sock = socket.create_connection((args.host, args.port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.sendall(HELLO + struct.pack("<BHH", 2, 320, 240))
    ack = recv_exact(sock, 9)
    assert ack[:4] == HELLO_ACK and ack[4] == 2, ack
    frames = beats = total = 0
    sizes = set()
    last = None
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < args.seconds:
        hdr = recv_exact(sock, 15)
        assert hdr[:4] == FRAME, hdr
        enc, seq, w, h, n = struct.unpack_from("<BHHHI", hdr, 4)
        payload = recv_exact(sock, n)
        if enc == ENC_PNG:
            img = Image.open(io.BytesIO(payload))
            assert img.size == (w, h), (img.size, w, h)
            assert img.mode == "P"
            frames += 1
            total += n
            sizes.add((w, h))
            last = img
        elif enc == ENC_HEARTBEAT:
            beats += 1
        else:
            raise AssertionError("unexpected encoding %d" % enc)
        sock.sendall(bytes((ord("A"),)) + struct.pack("<HIII", seq, 0, 0, 0))
    dt = time.perf_counter() - t0
    print("frames %d (%.1f fps)  heartbeats %d  avg %.1f kB  sizes %s" % (
        frames, frames / dt, beats, total / max(1, frames) / 1024, sorted(sizes)))
    if args.out and last is not None:
        last.convert("RGB").resize((last.width * 3, last.height * 3), Image.NEAREST).save(args.out)
        print("saved", args.out)


if __name__ == "__main__":
    main()
