"""Tufty link and decode benchmark receiver.

Connects to ``tufty_native/bench/server.py`` and runs whatever test package
the PC sends: decoder source code, per-test setup, frames and local decode
loops.  Every frame is acknowledged with its badge-side timings and every
test ends with a JSON summary, so the badge can be left running unattended.
When a package finishes the server closes the connection and the badge keeps
retrying, ready for the next package.

Hold A while the app starts to run the standalone suite instead (no PC):
display presentation and decoder speed on synthetic data, shown on screen and
saved to ``bench_local.json`` in the app folder.

The PC sends Python source that this app executes.  Run it only against your
own bench server on your own network.
"""

import errno
import gc
import json
import socket
import struct
import time
import wifi
import micropython

try:
    import machine
except ImportError:
    machine = None
try:
    import network
except ImportError:
    network = None
try:
    import binascii
except ImportError:
    binascii = None
try:
    import settings
except ImportError:
    raise SystemExit("copy settings.example.py to settings.py")


APP_VERSION = 2
HDR_FMT = "<BBHI"           # type, flags, seq, payload length
HDR = 8
MAX_PAYLOAD = 320 * 240 * 4 + 8192
SILENCE_MS = 15000
RETRY_MIN_MS = 500
RETRY_MAX_MS = 3000

T_HELLO = ord("H")
T_CODE = ord("C")
T_SETUP = ord("S")
T_BLOB = ord("K")
T_FRAME = ord("F")
T_LOCAL = ord("L")
T_END = ord("E")
T_DONE = ord("D")
T_ACK = ord("A")
T_RESULT = ord("R")
T_ERROR = ord("X")

WOULD_BLOCK = tuple(v for v in (
    getattr(errno, "EAGAIN", None), getattr(errno, "EWOULDBLOCK", None),
    getattr(errno, "EINPROGRESS", None), getattr(errno, "EALREADY", None))
    if v is not None)


class Ctx:
    pass


def app_dir():
    try:
        return __file__.rsplit("/", 1)[0]
    except Exception:
        return "."


def wlan():
    if network is None:
        return None
    try:
        return network.WLAN(network.STA_IF)
    except Exception:
        return None


def wlan_info():
    info = {}
    w = wlan()
    if w is None:
        return info
    for key in ("pm", "channel", "txpower"):
        try:
            info[key] = w.config(key)
        except Exception:
            pass
    try:
        info["rssi"] = w.status("rssi")
    except Exception:
        pass
    try:
        info["ip"] = w.ifconfig()[0]
    except Exception:
        pass
    return info


def pm_value(name, boot_value):
    if name == "restore":
        return boot_value
    if isinstance(name, int):
        return name
    known = {"none": 0xA11140, "performance": 0xA11142, "powersave": 0xA11C82}
    attr = getattr(network.WLAN, "PM_" + name.upper(), None) if network else None
    return attr if attr is not None else known.get(name)


class Bench:
    def __init__(self):
        self.mode_flags = None
        self.raw = None
        self.set_mode(LORES | VSYNC)
        display.set_framerate(90)
        screen.antialias = image.OFF
        self.staging = bytearray(MAX_PAYLOAD)
        self.smv = memoryview(self.staging)
        self.hdr = bytearray(HDR)
        self.hmv = memoryview(self.hdr)
        self.sock = None
        self.tx = bytearray()
        self.tx_at = 0
        self.retry_at = time.ticks_ms()
        self.retry_ms = RETRY_MIN_MS
        self.last_rx = time.ticks_ms()
        self.blob = None
        self.codecs = {}
        self.setups = {}
        self.codec_version = None
        self.codec = None
        self.codec_name = "sink"
        self.ctx = Ctx()
        self.present = True
        self.direct = False
        self.poll_sleep = 1
        self.poll_every = 1
        self.loops = 0
        self.last_status = None
        self.base_freq = machine.freq() if machine else 0
        w = wlan()
        try:
            self.boot_pm = w.config("pm") if w else None
        except Exception:
            self.boot_pm = None
        self.reset_parser()
        self.reset_stats()
        try:
            with open(app_dir() + "/device_codecs.py") as f:
                self.load_codecs(f.read())
        except Exception as exc:
            print("builtin codecs unavailable:", exc)

    # ------------------------------------------------------------ display

    def set_mode(self, flags):
        if flags != self.mode_flags:
            badge.mode(flags)
            self.mode_flags = flags
        self.raw = screen.raw
        self.rmv = memoryview(self.raw)
        try:
            self.pitch = screen.stride // 4
        except AttributeError:
            self.pitch = screen.width

    def status(self, title, *lines):
        message = (title,) + lines
        if message == self.last_status:
            return
        self.last_status = message
        self.set_mode(LORES | VSYNC)
        screen.pen = color.rgb(4, 6, 14)
        screen.clear()
        screen.pen = color.rgb(255, 160, 40)
        screen.text(title, 4, 4)
        screen.pen = color.rgb(185, 205, 235)
        y = 20
        for line in lines:
            screen.text(str(line)[:26], 4, y)
            y += 11
        display.update()
        print(title, *lines)

    # ------------------------------------------------------------ codecs

    def load_codecs(self, source):
        ns = {"micropython": micropython, "image": image, "screen": screen,
              "display": display, "color": color, "rect": rect, "vec2": vec2,
              "Ctx": Ctx}
        exec(source, ns)
        self.codecs = ns["CODECS"]
        self.setups = ns.get("SETUP", {})
        self.codec_version = ns.get("CODEC_VERSION")
        gc.collect()

    # ------------------------------------------------------------ network

    def reset_parser(self):
        self.hdr_at = 0
        self.pay_len = self.pay_at = 0
        self.pay_direct = False
        self.mtype = self.mflags = self.mseq = 0
        self.t_hdr = time.ticks_us()

    def reset_stats(self):
        self.frames = 0
        self.sum_recv = self.sum_decode = self.sum_present = self.sum_wait = 0
        self.max_recv = self.max_decode = self.max_present = 0
        self.errors = 0
        self.last_error = None
        self.t_last_ack = time.ticks_us()
        self.t_start = time.ticks_ms()

    def open_socket(self):
        host = settings.SERVER_HOST
        port = getattr(settings, "BENCH_PORT", 20003)
        family, kind, proto, _c, address = socket.getaddrinfo(
            host, port, 0, socket.SOCK_STREAM)[0]
        sock = socket.socket(family, kind, proto)
        sock.setblocking(False)
        try:
            sock.connect(address)
        except OSError as exc:
            if getattr(exc, "errno", None) not in WOULD_BLOCK:
                sock.close()
                raise
        self.sock = sock
        self.tx = bytearray()
        self.tx_at = 0
        self.reset_parser()
        self.last_rx = time.ticks_ms()
        self.send_json(T_HELLO, 0, self.hello())
        self.status("TUFTY BENCH", "connecting", "%s:%d" % (host, port))

    def hello(self):
        info = {"app": APP_VERSION, "codec_version": self.codec_version,
                "freq": machine.freq() if machine else None,
                "mem_free": gc.mem_free(), "pitch": self.pitch,
                "raw_len": len(self.raw), "width": screen.width,
                "height": screen.height, "wlan": wlan_info(),
                "boot_pm": self.boot_pm}
        try:
            import os
            info["uname"] = tuple(os.uname())
        except Exception:
            pass
        try:
            import sys
            info["impl"] = sys.implementation.name
            info["version"] = sys.version
        except Exception:
            pass
        return info

    def drop(self, why):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.reset_parser()
        self.tx = bytearray()
        self.tx_at = 0
        now = time.ticks_ms()
        self.retry_at = time.ticks_add(now, self.retry_ms)
        self.retry_ms = min(RETRY_MAX_MS, self.retry_ms * 2)
        self.status("TUFTY BENCH", why, "waiting for server")

    def send(self, mtype, seq, payload=b""):
        self.tx.extend(struct.pack(HDR_FMT, mtype, 0, seq & 0xFFFF, len(payload)))
        self.tx.extend(payload)
        self.pump_tx()

    def send_json(self, mtype, seq, obj):
        self.send(mtype, seq, json.dumps(obj).encode())

    def pump_tx(self):
        while self.tx and self.sock is not None:
            try:
                written = self.sock.write(memoryview(self.tx)[self.tx_at:])
            except OSError as exc:
                if getattr(exc, "errno", None) in WOULD_BLOCK:
                    return
                self.drop("write failed")
                return
            if not written:
                return
            self.tx_at += written
            if self.tx_at >= len(self.tx):
                self.tx = bytearray()
                self.tx_at = 0

    def pump_rx(self):
        while self.sock is not None:
            if self.pay_len:
                want = self.pay_len - self.pay_at
                if self.pay_direct:
                    target = self.rmv[self.pay_at:self.pay_len]
                else:
                    target = self.smv[self.pay_at:self.pay_len]
            else:
                want = HDR - self.hdr_at
                target = self.hmv[self.hdr_at:HDR]
            try:
                count = self.sock.readinto(target, want)
            except OSError as exc:
                if getattr(exc, "errno", None) in WOULD_BLOCK:
                    return
                self.drop("read failed")
                return
            if count is None:
                return
            if count == 0:
                self.drop("server closed")
                return
            self.last_rx = time.ticks_ms()
            if self.pay_len:
                self.pay_at += count
                if self.pay_at == self.pay_len:
                    n = self.pay_len
                    self.pay_len = self.pay_at = 0
                    self.dispatch(n)
            else:
                self.hdr_at += count
                if self.hdr_at == HDR:
                    self.hdr_at = 0
                    self.mtype, self.mflags, self.mseq, n = struct.unpack(HDR_FMT, self.hdr)
                    self.t_hdr = time.ticks_us()
                    if n > MAX_PAYLOAD:
                        self.drop("oversized message")
                        return
                    if n == 0:
                        self.dispatch(0)
                    else:
                        self.pay_len = n
                        self.pay_at = 0
                        self.pay_direct = (self.mtype == T_FRAME and self.direct
                                           and n <= len(self.raw))

    # ------------------------------------------------------------ messages

    def dispatch(self, n):
        mtype = self.mtype
        try:
            if mtype == T_FRAME:
                self.on_frame(n)
            elif mtype == T_CODE:
                self.load_codecs(bytes(self.smv[:n]).decode())
                self.send_json(T_RESULT, self.mseq, {
                    "codecs": sorted(self.codecs), "codec_version": self.codec_version,
                    "mem_free": gc.mem_free()})
            elif mtype == T_BLOB:
                self.blob = bytes(self.smv[:n])
                self.send_json(T_RESULT, self.mseq, {"blob": n})
            elif mtype == T_SETUP:
                self.on_setup(json.loads(bytes(self.smv[:n])))
            elif mtype == T_LOCAL:
                self.on_local(n)
            elif mtype == T_END:
                self.on_end()
            elif mtype == T_DONE:
                text = bytes(self.smv[:n]).decode()
                self.last_status = None
                self.status("BENCH DONE", *text.split("\n"))
                self.send_json(T_RESULT, self.mseq, {"done": True})
            else:
                self.send_json(T_ERROR, self.mseq, {"error": "unknown type %d" % mtype})
        except Exception as exc:
            self.errors += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            self.send_json(T_ERROR, self.mseq, {"error": self.last_error,
                                                "type": mtype})

    def on_setup(self, cfg):
        mode = HIRES if cfg.get("mode") == "HIRES" else LORES
        if cfg.get("vsync", True):
            mode |= VSYNC
        self.set_mode(mode)
        rate = cfg.get("framerate", 90)
        if rate:
            display.set_framerate(rate)
        freq = cfg.get("freq")
        if freq is not None and machine:
            machine.freq(int(freq) or self.base_freq)
        pm = cfg.get("pm")
        pm_error = None
        if pm is not None:
            # Best effort: a firmware without network.WLAN still runs the test.
            try:
                value = pm_value(pm, self.boot_pm)
                if value is not None:
                    wlan().config(pm=value)
            except Exception as exc:
                pm_error = "%s: %s" % (type(exc).__name__, exc)
        self.present = cfg.get("present", True)
        self.direct = cfg.get("direct", False)
        self.poll_sleep = cfg.get("poll_sleep", 1)
        self.poll_every = max(1, cfg.get("poll_every", 1))
        name = cfg.get("codec", "sink")
        self.codec_name = name
        self.codec = self.codecs[name]
        ctx = Ctx()
        ctx.screen = screen
        ctx.raw = self.raw
        ctx.pitch = self.pitch
        ctx.width = screen.width
        ctx.height = screen.height
        ctx.blob = self.blob if cfg.get("use_blob") else None
        ctx.cfg = cfg
        self.ctx = ctx
        setup = self.setups.get(name)
        if setup:
            setup(ctx)
        screen.pen = color.rgb(0, 0, 0)
        screen.clear()
        self.last_status = None
        gc.collect()
        self.reset_stats()
        self.send_json(T_RESULT, self.mseq, {
            "ready": name, "freq": machine.freq() if machine else None,
            "wlan": wlan_info(), "mem_free": gc.mem_free(), "pitch": self.pitch,
            "raw_len": len(self.raw), "width": screen.width, "height": screen.height,
            "pm_error": pm_error})

    def on_frame(self, n):
        t0 = time.ticks_us()
        recv_us = time.ticks_diff(t0, self.t_hdr)
        wait_us = time.ticks_diff(self.t_hdr, self.t_last_ack)
        if not self.pay_direct:
            self.codec(self.smv[:n], n, self.raw, self.ctx)
        t1 = time.ticks_us()
        if self.present:
            display.update()
        t2 = time.ticks_us()
        decode_us = time.ticks_diff(t1, t0)
        present_us = time.ticks_diff(t2, t1)
        self.send(T_ACK, self.mseq, struct.pack("<IIII", recv_us, decode_us,
                                                present_us, max(0, wait_us)))
        self.t_last_ack = time.ticks_us()
        self.frames += 1
        self.sum_recv += recv_us
        self.sum_decode += decode_us
        self.sum_present += present_us
        self.sum_wait += max(0, wait_us)
        if recv_us > self.max_recv: self.max_recv = recv_us
        if decode_us > self.max_decode: self.max_decode = decode_us
        if present_us > self.max_present: self.max_present = present_us

    def on_local(self, n):
        # [u16 reps, u8 flags (1 decode, 2 present), u8 pad][payload]
        reps, flags = struct.unpack_from("<HB", self.staging, 0)
        src = self.smv[4:n]
        size = n - 4
        out = {"reps": reps, "codec": self.codec_name}
        gc.collect()
        if flags & 1:
            times = []
            for _ in range(reps):
                t0 = time.ticks_us()
                self.codec(src, size, self.raw, self.ctx)
                times.append(time.ticks_diff(time.ticks_us(), t0))
            out["decode_us"] = self.spread(times)
        if flags & 2:
            times = []
            for _ in range(reps):
                t0 = time.ticks_us()
                display.update()
                times.append(time.ticks_diff(time.ticks_us(), t0))
            out["present_us"] = self.spread(times)
        out["crc"] = self.crc()
        out["mem_free"] = gc.mem_free()
        self.send_json(T_RESULT, self.mseq, out)

    @staticmethod
    def spread(times):
        times = sorted(times)
        return {"avg": sum(times) // len(times), "min": times[0],
                "p50": times[len(times) // 2], "max": times[-1]}

    def crc(self):
        if binascii is None:
            return None
        w = self.ctx.width if hasattr(self.ctx, "width") else screen.width
        h = self.ctx.height if hasattr(self.ctx, "height") else screen.height
        if self.pitch == w:
            return binascii.crc32(self.rmv[:w * h * 4])
        value = 0
        for y in range(h):
            value = binascii.crc32(self.rmv[y * self.pitch * 4:(y * self.pitch + w) * 4], value)
        return value

    def on_end(self):
        frames = max(1, self.frames)
        out = {"frames": self.frames, "codec": self.codec_name,
               "elapsed_ms": time.ticks_diff(time.ticks_ms(), self.t_start),
               "recv_us": self.sum_recv // frames, "decode_us": self.sum_decode // frames,
               "present_us": self.sum_present // frames, "wait_us": self.sum_wait // frames,
               "max_recv_us": self.max_recv, "max_decode_us": self.max_decode,
               "max_present_us": self.max_present, "loops": self.loops,
               "errors": self.errors, "last_error": self.last_error,
               "crc": self.crc(), "mem_free": gc.mem_free(), "wlan": wlan_info()}
        self.loops = 0
        self.send_json(T_RESULT, self.mseq, out)

    # ------------------------------------------------------------ loop

    def run(self):
        badge.poll()
        if badge.held(BUTTON_A):
            Standalone(self).run()
        self.status("TUFTY BENCH", "joining Wi-Fi")
        polls = 0
        while True:
            self.loops += 1
            polls += 1
            if polls >= self.poll_every:
                polls = 0
                badge.poll()
            if self.sock is None:
                if time.ticks_diff(time.ticks_ms(), self.retry_at) >= 0:
                    try:
                        wifi.connect()
                        self.open_socket()
                    except OSError as exc:
                        self.drop("connect errno %s" % getattr(exc, "errno", "?"))
            else:
                self.pump_tx()
                self.pump_rx()
                if (self.sock is not None and
                        time.ticks_diff(time.ticks_ms(), self.last_rx) > SILENCE_MS):
                    self.drop("server silent")
                if self.sock is None:
                    self.retry_ms = RETRY_MIN_MS
            if self.poll_sleep:
                time.sleep_ms(self.poll_sleep)


class Standalone:
    """Local-only suite: no PC needed.  Results go to the screen and to
    bench_local.json in the app folder."""

    def __init__(self, bench):
        self.b = bench

    def time_us(self, fn, reps):
        times = []
        for _ in range(reps):
            t0 = time.ticks_us()
            fn()
            times.append(time.ticks_diff(time.ticks_us(), t0))
        return Bench.spread(times)["avg"]

    def run(self):
        import os
        b = self.b
        results = {"app": APP_VERSION, "codec_version": b.codec_version,
                   "freq": machine.freq() if machine else None}
        lines = []

        def note(key, us):
            results[key] = us
            lines.append("%-14s %6.2fms" % (key[:14], us / 1000))
            print(key, us)

        b.status("STANDALONE", "measuring...")
        for name, flags in (("lo_vsync", LORES | VSYNC), ("lo_novsync", LORES),
                            ("hi_vsync", HIRES | VSYNC), ("hi_novsync", HIRES)):
            b.set_mode(flags)
            note("present_" + name, self.time_us(display.update, 20))
        b.set_mode(LORES | VSYNC)
        frame = b.smv[:160 * 120 * 4]
        def copy():
            b.raw[0:76800] = frame
        note("memcpy_76k", self.time_us(copy, 20))
        noise = os.urandom(4096)
        for i in range(0, 160 * 120 * 4, 4096):
            b.staging[i:i + 4096] = noise
        ctx = Ctx()
        ctx.screen = screen
        ctx.raw = b.raw
        ctx.pitch = b.pitch
        ctx.width, ctx.height = 160, 120
        ctx.blob = bytes(b.staging[:1024])
        ctx.cfg = {}
        sizes = {"rgba": 76800, "rgb565": 38400, "rgb565w": 38400, "pal8": 20224,
                 "pal8w": 20224, "pal4": 9664, "pal8f": 19200, "pal8il": 10628}
        for name, size in sizes.items():
            if name not in b.codecs:
                continue
            setup = b.setups.get(name)
            if setup:
                setup(ctx)
            fn = b.codecs[name]
            src = b.smv[:size]
            if name == "pal8il":
                b.staging[0] = 0
            try:
                note("dec_" + name, self.time_us(lambda: fn(src, size, b.raw, ctx), 10))
            except Exception as exc:
                lines.append("%s ERR %s" % (name, str(exc)[:10]))
        try:
            with open(app_dir() + "/bench160.jpg", "rb") as f:
                jpg = f.read()
            note("jpeg_load_into", self.time_us(lambda: screen.load_into(jpg), 10))
        except Exception as exc:
            lines.append("jpeg: %s" % str(exc)[:16])
        try:
            with open(app_dir() + "/bench_local.json", "w") as f:
                f.write(json.dumps(results))
        except Exception as exc:
            lines.append("save: %s" % str(exc)[:18])
        b.last_status = None
        b.status("STANDALONE (A=net)", *lines[:9])
        while True:
            badge.poll()
            if badge.pressed(BUTTON_A):
                return
            time.sleep_ms(20)


Bench().run()
