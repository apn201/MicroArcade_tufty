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

from probe_server import VERSION, make_jpeg


HELLO = b"TVNC"
HELLO_ACK = b"TVNA"
FRAME = b"TFRA"
ACK = ord("A")
INPUT = ord("I")


def recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise ConnectionError("client disconnected")
        data.extend(part)
    return bytes(data)


class ProbeServer:
    def __init__(self, host, port, width, height, fps, qualities, profile_seconds):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind((host, port))
        self.listener.listen(1)
        self.width, self.height = width, height
        self.period = 1.0 / fps
        self.qualities = qualities
        self.profile_seconds = profile_seconds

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
        profile_started = time.monotonic()
        print("profile q%d for %ds" % (self.qualities[profile_index], self.profile_seconds))
        while True:
            started = time.monotonic()
            sequence = (sequence + 1) & 0xffff
            quality = self.qualities[profile_index]
            jpeg = make_jpeg(self.width, self.height, quality, sequence)
            client.sendall(FRAME + struct.pack("<HI", sequence, len(jpeg)) + jpeg)
            bytes_sent += len(jpeg)

            # The stream contains compact ACK and input records.  Inputs can
            # precede an ACK; only the matching ACK advances video.
            while True:
                kind = recv_exact(client, 1)[0]
                if kind == ACK:
                    frame_id, decode_us, blit_us, present_us = struct.unpack(
                        "<HIII", recv_exact(client, 14))
                    if frame_id == sequence:
                        decode_sum += decode_us
                        blit_sum += blit_us
                        present_sum += present_us
                        break
                elif kind == INPUT:
                    _seq, buttons = struct.unpack("<IH", recv_exact(client, 6))
                    inputs += 1
                    if buttons:
                        print("input %04x" % buttons)
                else:
                    raise ValueError("unknown client record %d" % kind)

            completed += 1
            now = time.monotonic()
            if now - profile_started >= self.profile_seconds:
                elapsed = now - profile_started
                print("profile q%d: delivered %.1f fps %.1f kB/s frame %.1f kB client decode/blit/present %.1f/%.1f/%.1fms inputs %d" %
                      (quality, completed / elapsed, bytes_sent / 1024.0 / elapsed,
                       bytes_sent / 1024.0 / completed,
                       decode_sum / 1000.0 / completed,
                       blit_sum / 1000.0 / completed,
                       present_sum / 1000.0 / completed, inputs))
                completed = bytes_sent = inputs = 0
                decode_sum = blit_sum = present_sum = 0
                profile_index = (profile_index + 1) % len(self.qualities)
                profile_started = now
                print("profile q%d for %ds" %
                      (self.qualities[profile_index], self.profile_seconds))
            remaining = self.period - (time.monotonic() - started)
            if remaining > 0:
                time.sleep(remaining)

    def run(self):
        host, port = self.listener.getsockname()
        print("Tufty TCP probe listening on %s:%d %dx%d q%s target %.0ffps" %
              (host, port, self.width, self.height,
               ",".join(str(q) for q in self.qualities), 1.0 / self.period))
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
    ap.add_argument("--profile-seconds", type=int, default=12,
                    help="seconds to measure each quality profile")
    args = ap.parse_args()
    width, height = (int(n) for n in args.size.lower().split("x", 1))
    qualities = [int(value) for value in args.qualities.split(",") if value.strip()]
    if not qualities:
        qualities = [args.quality]
    if any(value < 1 or value > 95 for value in qualities):
        ap.error("JPEG qualities must be in range 1..95")
    ProbeServer(args.host, args.port, width, height, args.fps, qualities,
                args.profile_seconds).run()


if __name__ == "__main__":
    main()
