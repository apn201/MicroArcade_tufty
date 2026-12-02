"""Tufty bench server: drives a test package on the badge and logs results.

    python tufty_native/bench/server.py --plan p001_baseline

The badge app (tufty_native/apps/tufty_bench) connects to TCP 20003.  For
every connection the server pushes the current device_codecs.py, then runs
the plan's tests in order.  Each finished test is appended to
results/<run>/results.jsonl immediately, so an interrupted run loses at most
the test in flight; a dropped badge is waited for and the test retried once.
At the end the server writes summary.md, tells the badge it is done and
exits.  The badge keeps retrying, ready for the next package.
"""

import argparse
import datetime
import importlib.util
import json
import os
import re
import socket
import statistics
import struct
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import encoders  # noqa: E402
from content import Content  # noqa: E402

HDR_FMT = "<BBHI"
HDR = 8
T_HELLO, T_CODE, T_SETUP, T_BLOB = b"H"[0], b"C"[0], b"S"[0], b"K"[0]
T_FRAME, T_LOCAL, T_END, T_DONE = b"F"[0], b"L"[0], b"E"[0], b"D"[0]
T_ACK, T_RESULT, T_ERROR = b"A"[0], b"R"[0], b"X"[0]

SETUP_KEYS = ("mode", "vsync", "framerate", "freq", "pm", "present", "direct",
              "poll_sleep", "poll_every", "codec", "pio_clock", "clocks", "pio_sm", "dma_ch")


class Disconnected(Exception):
    pass


class Link:
    def __init__(self, sock):
        self.sock = sock
        self.buf = bytearray()
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)

    def send(self, mtype, payload=b"", seq=0):
        try:
            self.sock.sendall(struct.pack(HDR_FMT, mtype, 0, seq & 0xFFFF, len(payload)) + payload)
        except OSError as exc:
            raise Disconnected(str(exc))

    def recv(self, timeout):
        deadline = time.perf_counter() + timeout
        while True:
            if len(self.buf) >= HDR:
                mtype, _f, seq, n = struct.unpack_from(HDR_FMT, self.buf)
                if len(self.buf) >= HDR + n:
                    payload = bytes(self.buf[HDR:HDR + n])
                    del self.buf[:HDR + n]
                    return mtype, seq, payload, time.perf_counter()
            left = deadline - time.perf_counter()
            if left <= 0:
                raise Disconnected("timeout after %.0fs" % timeout)
            self.sock.settimeout(left)
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                continue
            except OSError as exc:
                raise Disconnected(str(exc))
            if not chunk:
                raise Disconnected("badge closed")
            self.buf.extend(chunk)

    def expect_result(self, timeout=20):
        while True:
            mtype, seq, payload, _t = self.recv(timeout)
            if mtype == T_RESULT:
                return json.loads(payload)
            if mtype == T_ERROR:
                return {"error": json.loads(payload)}
            # stray acks from an aborted stream are ignored


def load_plan(name):
    path = name if name.endswith(".py") else os.path.join(HERE, "plans", name + ".py")
    spec = importlib.util.spec_from_file_location("plan", path)
    plan = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plan)
    defaults = getattr(plan, "DEFAULTS", {})
    tests = []
    for t in plan.TESTS:
        merged = dict(defaults)
        merged.update(t)
        tests.append(merged)
    return os.path.splitext(os.path.basename(path))[0], tests


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * q))]


class Runner:
    def __init__(self, args):
        self.args = args
        self.plan_name, self.tests = load_plan(args.plan)
        if args.only:
            rx = re.compile(args.only)
            self.tests = [t for t in self.tests if rx.search(t["name"])]
        self.content = Content(args.content or ())
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.out = os.path.join(args.out, "%s-%s" % (stamp, self.plan_name))
        os.makedirs(os.path.join(self.out, "samples"), exist_ok=True)
        self.results = []
        self.device = None
        with open(os.path.join(HERE, "device_codecs.py"), encoding="utf-8") as f:
            self.codec_source = f.read()
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind((args.bind, args.port))
        self.listener.listen(1)
        self.link = None

    def log(self, *parts):
        print(time.strftime("%H:%M:%S"), *parts, flush=True)

    # ------------------------------------------------------------ session

    def connect(self):
        while True:
            self.log("waiting for badge on port %d ..." % self.args.port)
            self.listener.settimeout(None)
            sock, addr = self.listener.accept()
            link = Link(sock)
            try:
                mtype, _s, payload, _t = link.recv(10)
                if mtype != T_HELLO:
                    raise Disconnected("no hello")
                hello = json.loads(payload)
                link.send(T_CODE, self.codec_source.encode())
                reply = link.expect_result()
                if "error" in reply:
                    raise Disconnected("codec load failed: %s" % reply["error"])
            except Disconnected as exc:
                self.log("handshake failed:", exc)
                sock.close()
                continue
            self.log("badge %s connected: %s" % (addr[0], json.dumps(hello)))
            self.log("codecs:", reply.get("codecs"))
            if self.device is None:
                self.device = {"hello": hello, "codecs": reply}
                with open(os.path.join(self.out, "device.json"), "w") as f:
                    json.dump(self.device, f, indent=2)
            self.link = link
            return

    def run(self):
        self.log("plan %s: %d tests -> %s" % (self.plan_name, len(self.tests), self.out))
        self.log("content: %d screenshots" % len(self.content.paths))
        self.connect()
        for index, test in enumerate(self.tests):
            for attempt in (1, 2):
                try:
                    result = self.run_test(index, test)
                    break
                except Disconnected as exc:
                    self.log("  %s: disconnected (%s)" % (test["name"], exc))
                    result = {"name": test["name"], "error": "disconnected: %s" % exc}
                    try:
                        self.link.sock.close()
                    except OSError:
                        pass
                    self.connect()
            self.record(result)
        self.finish()

    def finish(self):
        self.write_summary()
        ok = [r for r in self.results if r.get("fps")]
        best = sorted(ok, key=lambda r: -r["fps"])[:3]
        text = "%d tests\n" % len(self.results) + "\n".join(
            "%s %.1ffps" % (r["name"][:16], r["fps"]) for r in best)
        try:
            self.link.send(T_DONE, text.encode())
            self.link.expect_result(5)
        except Disconnected:
            pass
        self.link.sock.close()
        self.log("done: %s" % os.path.join(self.out, "summary.md"))

    # ------------------------------------------------------------ tests

    def run_test(self, index, t):
        kind = t.get("kind", "stream")
        mode = t.get("mode", "LORES")
        width, height = (320, 240) if mode == "HIRES" else (160, 120)
        width, height = t.get("width", width), t.get("height", height)
        enc = encoders.make(t.get("enc", "sink"), width, height, **t.get("p", {}))
        frames_total = t.get("frames", 120) if kind == "stream" else 1
        unique = min(frames_total, t.get("unique", 90))
        source = (self.content.frames(t.get("content", "pan"), width, height, unique)
                  if t.get("enc", "sink") != "sink" else [None] * unique)

        enc.reset()
        payloads, shown, scores = [], [], []
        for i in range(frames_total):
            src = source[i % unique]
            payload, dec = enc.encode(src)
            payloads.append(payload)
            if dec is not None:
                shown.append(dec)
                scores.append(encoders.psnr(src, dec))
            else:
                shown.append(None)

        setup = {k: t[k] for k in SETUP_KEYS if k in t}
        setup["frame_w"], setup["frame_h"] = width, height
        setup.setdefault("codec", enc.codec)
        setup.setdefault("direct", enc.direct)
        blob = enc.blob()
        if t.get("core1"):
            with open(os.path.join(HERE, "core1", "core1.bin"), "rb") as f:
                blob = f.read()
        if blob:
            self.link.send(T_BLOB, blob)
            self.link.expect_result()
            setup["use_blob"] = True
        self.link.send(T_SETUP, json.dumps(setup).encode())
        ready = self.link.expect_result()
        result = {"name": t["name"], "kind": kind, "enc": t.get("enc", "sink"),
                  "p": t.get("p", {}), "content": t.get("content"), "setup": setup,
                  "bytes": int(statistics.mean(len(p) for p in payloads)),
                  "psnr": round(statistics.mean(scores), 2) if scores else None,
                  "ready": ready}
        if "error" in ready:
            result["error"] = ready["error"]
            return result

        if kind == "local":
            reps = t.get("reps", 20)
            flags = 1 | (2 if t.get("present_local") else 0)
            self.link.send(T_LOCAL, struct.pack("<HBB", reps, flags, 0) + payloads[0])
            reply = self.link.expect_result(timeout=30 + reps * 2)
            result.update(reply)
            if isinstance(reply.get("decode_us"), dict):
                result["dec_ms"] = reply["decode_us"]["avg"] / 1000
            if isinstance(reply.get("present_us"), dict):
                result["pres_ms"] = reply["present_us"]["avg"] / 1000
            final = shown[0]
        else:
            result.update(self.stream(t, payloads))
            final = shown[-1]

        if (enc.lossless and final is not None and not t.get("core1")
                and setup.get("present", True) is not None):
            sw, sh = (320, 240) if mode == "HIRES" else (160, 120)
            if final.shape[:2] != (sh, sw):
                # letterboxed: the rest of the screen stays opaque black
                full = np.zeros((sh, sw, 3), np.uint8)
                y0, x0 = (sh - final.shape[0]) // 2, (sw - final.shape[1]) // 2
                full[y0:y0 + final.shape[0], x0:x0 + final.shape[1]] = final
                final = full
            want = encoders.crc_of(final)
            got = result.get("crc") if kind == "local" else result.get("summary", {}).get("crc")
            if got is not None:
                result["crc_ok"] = (got & 0xFFFFFFFF) == want
        self.save_sample(index, t["name"], source[(frames_total - 1) % unique],
                         final if final is not None else None)
        return result

    def stream(self, t, payloads):
        window = t.get("window", 2)
        total = len(payloads)
        link = self.link
        sent_at = {}
        acks = []
        errors = []
        nxt = 0
        t0 = time.perf_counter()
        while len(acks) + len(errors) < total:
            while nxt < total and nxt - (len(acks) + len(errors)) < window:
                sent_at[nxt] = time.perf_counter()
                link.send(T_FRAME, payloads[nxt], seq=nxt)
                nxt += 1
            mtype, seq, payload, when = link.recv(t.get("ack_timeout", 20))
            if mtype == T_ACK:
                recv_us, dec_us, pres_us, wait_us = struct.unpack("<IIII", payload)
                acks.append((seq, when - sent_at.get(seq, when), recv_us, dec_us,
                             pres_us, wait_us, when))
            elif mtype == T_ERROR:
                errors.append(json.loads(payload))
                if len(errors) >= 5 and not acks:
                    break
        t_end = acks[-1][6] if acks else time.perf_counter()
        link.send(T_END)
        summary = link.expect_result()
        dt = max(1e-6, t_end - t0)
        n = len(acks)
        rtt = [a[1] * 1000 for a in acks]
        sent_bytes = sum(len(payloads[a[0]]) for a in acks)
        out = {"frames": n, "fps": round(n / dt, 2), "kBps": round(sent_bytes / dt / 1000, 1),
               "rtt_ms": round(pct(rtt, 0.5), 1) if rtt else None,
               "rtt95_ms": round(pct(rtt, 0.95), 1) if rtt else None,
               "recv_ms": round(statistics.mean(a[2] for a in acks) / 1000, 2) if acks else None,
               "dec_ms": round(statistics.mean(a[3] for a in acks) / 1000, 2) if acks else None,
               "dec95_ms": round(pct([a[3] for a in acks], 0.95) / 1000, 2) if acks else None,
               "pres_ms": round(statistics.mean(a[4] for a in acks) / 1000, 2) if acks else None,
               "wait_ms": round(statistics.mean(a[5] for a in acks) / 1000, 2) if acks else None,
               "summary": summary, "errors": errors[:3], "error_count": len(errors)}
        gaps = [(acks[i][6] - acks[i - 1][6]) * 1000 for i in range(1, n)]
        if gaps:
            out["gap95_ms"] = round(pct(gaps, 0.95), 1)
            out["gapmax_ms"] = round(max(gaps), 1)
        return out

    def save_sample(self, index, name, src, shown):
        if src is None:
            return
        tiles = [src] + ([shown] if shown is not None else [])
        h = max(t.shape[0] for t in tiles)
        tiles = [t if t.shape[0] == h else np.pad(
            t, (((h - t.shape[0]) // 2, h - t.shape[0] - (h - t.shape[0]) // 2), (0, 0), (0, 0)))
            for t in tiles]
        strip = np.concatenate(tiles, axis=1)
        img = Image.fromarray(strip)
        img = img.resize((img.width * 2, img.height * 2), Image.NEAREST)
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
        img.save(os.path.join(self.out, "samples", "%03d_%s.png" % (index, safe)))

    # ------------------------------------------------------------ output

    def record(self, result):
        self.results.append(result)
        with open(os.path.join(self.out, "results.jsonl"), "a") as f:
            f.write(json.dumps(result) + "\n")
        self.log("  " + self.row(result))

    COLS = ("name", "bytes", "fps", "kBps", "rtt_ms", "recv_ms", "dec_ms",
            "pres_ms", "wait_ms", "gap95_ms", "gapmax_ms", "psnr", "crc_ok", "note")

    def row(self, r):
        def fmt(v):
            if v is None:
                return "-"
            if isinstance(v, float):
                return "%.2f" % v
            return str(v)
        note = r.get("error") or ""
        if not note and r.get("error_count"):
            note = "%d errors: %s" % (r["error_count"], r["errors"][0].get("error"))
        if isinstance(note, dict):
            note = note.get("error", str(note))
        vals = [r.get(c) for c in self.COLS[:-1]] + [str(note)[:60]]
        return " | ".join(fmt(v) for v in vals)

    def write_summary(self):
        lines = ["# Bench %s" % os.path.basename(self.out), ""]
        if self.device:
            lines += ["Device: `%s`" % json.dumps(self.device["hello"]), ""]
        lines += ["| " + " | ".join(self.COLS) + " |",
                  "|" + "---|" * len(self.COLS)]
        for r in self.results:
            lines.append("| " + self.row(r) + " |")
        lines.append("")
        lines.append("fps/kBps: end to end, PC send to badge ack. recv: header to last "
                     "payload byte on the badge. dec/pres: badge decode and "
                     "display.update(). wait: badge idle between its ack and the next "
                     "frame header. psnr: simulated badge output vs source frame (dB).")
        with open(os.path.join(self.out, "summary.md"), "w") as f:
            f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", default="p001_baseline")
    parser.add_argument("--port", type=int, default=20003)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--only", help="regex: run only matching test names")
    parser.add_argument("--content", action="append", help="extra screenshot folder")
    parser.add_argument("--out", default=os.path.join(HERE, "results"))
    parser.add_argument("--dry", action="store_true",
                        help="encode every test locally and print sizes/PSNR; no badge")
    args = parser.parse_args()
    if args.dry:
        dry_run(args)
        return
    Runner(args).run()


def dry_run(args):
    name, tests = load_plan(args.plan)
    content = Content(args.content or ())
    print("plan %s, %d tests, %d screenshots" % (name, len(tests), len(content.paths)))
    for t in tests:
        if args.only and not re.search(args.only, t["name"]):
            continue
        mode = t.get("mode", "LORES")
        w, h = (320, 240) if mode == "HIRES" else (160, 120)
        enc = encoders.make(t.get("enc", "sink"), w, h, **t.get("p", {}))
        n = min(t.get("frames", 120) if t.get("kind", "stream") == "stream" else 1, 30)
        frames = content.frames(t.get("content", "pan"), w, h, n) if t.get("enc", "sink") != "sink" else [None] * n
        enc.reset()
        t0 = time.perf_counter()
        sizes, scores = [], []
        for f in frames:
            p, d = enc.encode(f)
            sizes.append(len(p))
            if d is not None:
                scores.append(encoders.psnr(f, d))
        ms = (time.perf_counter() - t0) * 1000 / len(frames)
        print("%-28s %-8s %7d B  psnr %5s  enc %.1f ms" % (
            t["name"], t.get("kind", "stream"), statistics.mean(sizes),
            "%.1f" % statistics.mean(scores) if scores else "-", ms))


if __name__ == "__main__":
    main()
