# Tufty bench decoders.  This file runs ON THE BADGE.
#
# The PC bench server pushes this source to the badge at the start of every
# session, and the installer also copies it into the app folder so that the
# badge can run its standalone suite without a PC.  Iterating on a decoder
# therefore needs only a server restart, not a reinstall.
#
# Contract
#   CODECS[name] = fn(src, n, dst, ctx)
#       src  memoryview of the received payload (exactly n bytes)
#       dst  the screen's raw RGBA8888 bytearray (premultiplied, A=255)
#       ctx  per-test attribute bag: screen, raw, pitch (pixels per row),
#            width, height, blob (bytes from a 'K' message or None), cfg
#   SETUP[name]  = fn(ctx), optional, called once when a test starts.
#
# Pixel words are little-endian uint32 R | G<<8 | B<<16 | A<<24, so every
# lookup table entry is built in plain Python and the viper loops do lookups
# and stores only.  Large constants never appear inside viper code because a
# literal above the small-int range becomes a heap object there.

CODEC_VERSION = 13

import time
try:
    import io
    import deflate
except ImportError:
    deflate = None
# Every import inside a function costs ~8 ms on Badgeware (its import hook
# runs even for loaded modules): p010 traced 17 ms per core 1 handshake to
# two such imports.  Hot paths use only these module-level names.
try:
    import machine
    _M32 = machine.mem32
except (ImportError, AttributeError):
    machine = None
    _M32 = None
try:
    import uctypes
except ImportError:
    uctypes = None


# ---------------------------------------------------------------- helpers

def _words(blob, count):
    # A bytearray of `count` uint32 pixel words from an RGBA-word blob.
    table = bytearray(count * 4)
    if blob:
        table[0:min(len(blob), count * 4)] = blob[0:count * 4]
    return table


# ---------------------------------------------------------------- viper loops

@micropython.viper
def _v_pal8(src: ptr8, n: int, dst: ptr32, pal: ptr32):
    i = 0
    while i < n:
        dst[i] = pal[src[i]]
        i += 1


@micropython.viper
def _v_pal8w(src: ptr32, words: int, dst: ptr32, pal: ptr32):
    # Four indices per 32-bit load.
    i = 0
    o = 0
    while i < words:
        w = src[i]
        dst[o] = pal[w & 0xFF]
        dst[o + 1] = pal[(w >> 8) & 0xFF]
        dst[o + 2] = pal[(w >> 16) & 0xFF]
        dst[o + 3] = pal[(w >> 24) & 0xFF]
        i += 1
        o += 4


@micropython.viper
def _v_pal4(src: ptr8, nbytes: int, dst: ptr32, pal: ptr32):
    i = 0
    o = 0
    while i < nbytes:
        b = src[i]
        dst[o] = pal[b & 0x0F]
        dst[o + 1] = pal[(b >> 4) & 0x0F]
        i += 1
        o += 2


@micropython.viper
def _v_rgb565(src: ptr8, npx: int, dst: ptr32, lo: ptr32, hi: ptr32):
    i = 0
    j = 0
    while i < npx:
        dst[i] = lo[src[j]] | hi[src[j + 1]]
        i += 1
        j += 2


@micropython.viper
def _v_rgb565w(src: ptr32, words: int, dst: ptr32, lo: ptr32, hi: ptr32):
    # Two pixels per 32-bit load.
    i = 0
    o = 0
    while i < words:
        w = src[i]
        dst[o] = lo[w & 0xFF] | hi[(w >> 8) & 0xFF]
        dst[o + 1] = lo[(w >> 16) & 0xFF] | hi[(w >> 24) & 0xFF]
        i += 1
        o += 2


@micropython.viper
def _v_pal8_rows(src: ptr8, dst: ptr32, pal: ptr32, width: int, rows: int,
                 first: int, step: int, pitch: int):
    r = 0
    s = 0
    while r < rows:
        o = (first + r * step) * pitch
        e = o + width
        while o < e:
            dst[o] = pal[src[s]]
            o += 1
            s += 1
        r += 1


@micropython.viper
def _v_tiles8(src: ptr8, dst: ptr32, pal: ptr32, tw: int, th: int,
              pitch: int, data: int):
    # src[0:mask] is a bitmask of dirty 8x8 tiles in row-major order; the
    # palette indices of every dirty tile follow from offset `data`.
    s = data
    t = 0
    ty = 0
    while ty < th:
        tx = 0
        while tx < tw:
            if (src[t >> 3] >> (t & 7)) & 1:
                o = (ty * 8) * pitch + tx * 8
                r = 0
                while r < 8:
                    dst[o] = pal[src[s]]
                    dst[o + 1] = pal[src[s + 1]]
                    dst[o + 2] = pal[src[s + 2]]
                    dst[o + 3] = pal[src[s + 3]]
                    dst[o + 4] = pal[src[s + 4]]
                    dst[o + 5] = pal[src[s + 5]]
                    dst[o + 6] = pal[src[s + 6]]
                    dst[o + 7] = pal[src[s + 7]]
                    s += 8
                    o += pitch
                    r += 1
            t += 1
            tx += 1
        ty += 1


# ---------------------------------------------------------------- codecs

def c_sink(src, n, dst, ctx):
    pass


def c_rgba(src, n, dst, ctx):
    # Used only when the frame was not received straight into the screen.
    dst[0:n] = src


def c_pal8(src, n, dst, ctx):
    _v_pal8(src[1024:], n - 1024, dst, src)


def c_pal8w(src, n, dst, ctx):
    _v_pal8w(src[1024:], (n - 1024) >> 2, dst, src)


def c_pal4(src, n, dst, ctx):
    _v_pal4(src[64:], n - 64, dst, src)


def c_pal8f(src, n, dst, ctx):
    _v_pal8w(src, n >> 2, dst, ctx.pal)


def c_rgb565(src, n, dst, ctx):
    _v_rgb565(src, n >> 1, dst, ctx.lo, ctx.hi)


def c_rgb565w(src, n, dst, ctx):
    _v_rgb565w(src, n >> 2, dst, ctx.lo, ctx.hi)


def c_pal8il(src, n, dst, ctx):
    # [field u8, 3 pad][palette 1024][indices for every second row]
    field = src[0]
    rows = (ctx.height - field + 1) >> 1
    _v_pal8_rows(src[1028:], dst, src[4:], ctx.width, rows, field, 2, ctx.pitch)


def c_tiles8(src, n, dst, ctx):
    _v_tiles8(src, dst, ctx.pal, ctx.width >> 3, ctx.height >> 3, ctx.pitch,
              ctx.mask_bytes)


def c_img_win(src, n, dst, ctx):
    # letterboxed frame (e.g. 160x90 for 16:9) decoded into a screen window
    ctx.win.load_into(src)


def c_pal8w_win(src, n, dst, ctx):
    _v_pal8w(src[1024:], (n - 1024) >> 2, ctx.win_raw, src)


def s_win(ctx):
    fw = ctx.cfg.get("frame_w", ctx.width)
    fh = ctx.cfg.get("frame_h", ctx.height)
    x0 = (ctx.width - fw) // 2
    y0 = (ctx.height - fh) // 2
    ctx.win = ctx.screen.window(x0, y0, fw, fh)
    off = (y0 * ctx.pitch + x0) * 4
    ctx.win_raw = memoryview(ctx.raw)[off:]


def c_jpeg_into(src, n, dst, ctx):
    ctx.screen.load_into(src)


def c_jpeg_into_b(src, n, dst, ctx):
    ctx.screen.load_into(bytes(src))


def c_jpeg_load(src, n, dst, ctx):
    ctx.screen.blit(image.load(bytes(src)), 0, 0)


def c_png_into(src, n, dst, ctx):
    ctx.screen.load_into(src)


def c_png_load(src, n, dst, ctx):
    ctx.screen.blit(image.load(bytes(src)), 0, 0)


def c_zpal8(src, n, dst, ctx):
    # raw deflate of [palette 1024][indices]; inflate in C, then the LUT
    m = _inflate(src, ctx.zbuf)
    _v_pal8w(ctx.zmv[1024:m], (m - 1024) >> 2, dst, ctx.zbuf)


def _inflate(src, buf):
    d = deflate.DeflateIO(io.BytesIO(bytes(src)), deflate.RAW, 15)
    mv = memoryview(buf)
    got = 0
    while got < len(buf):
        k = d.readinto(mv[got:])
        if not k:
            break
        got += k
    return got


def c_probe(src, n, dst, ctx):
    # Reports capabilities through the error channel (app v2 has no other).
    import json
    caps = {}
    for name in ("_thread", "select", "deflate", "zlib", "io", "array",
                 "uctypes", "rp2", "network", "framebuf", "asyncio"):
        try:
            __import__(name)
            caps[name] = True
        except Exception:
            caps[name] = False
    try:
        import machine
        caps["freq"] = machine.freq()
    except Exception:
        pass
    try:
        import micropython as m
        caps["stack"] = m.stack_use()
    except Exception:
        pass
    try:
        import gc
        caps["mem_free"] = gc.mem_free()
        caps["mem_alloc"] = gc.mem_alloc()
    except Exception:
        pass
    caps["display"] = [a for a in dir(display) if not a.startswith("_")]
    caps["generic_errors"] = _GENERIC_ERRORS
    for hz in (44_000_000, 83_333_333):
        try:
            display.set_max_pio_clock(hz)
            caps["pio_%d" % hz] = "ok"
        except Exception as exc:
            caps["pio_%d" % hz] = repr(exc)
    caps["screen"] = [a for a in dir(ctx.screen) if not a.startswith("_")][:60]
    raise RuntimeError("PROBE " + json.dumps(caps))


# ------------------------------------------------- second-core presentation
#
# Core 1 owns blit + display.update; core 0 keeps receiving and decodes into
# a back buffer.  The handoff is one flag: core 0 waits only until core 1 has
# copied the back buffer (about 2 ms), never for the display transfer.

class _Worker:
    def __init__(self):
        self.go = False
        self.ctx = None
        self.presented = 0
        self.error = None
        self.alive = True


def _worker_loop(w):
    while True:
        if w.go:
            try:
                c = w.ctx
                c.screen.blit(c.back, 0, 0)
                w.go = False
                display.update()
                w.presented += 1
            except Exception as exc:
                w.error = repr(exc)
                w.go = False
        else:
            time.sleep_us(30)


def _worker():
    import builtins
    w = getattr(builtins, "_tufty_bench_worker", None)
    if w is None:
        import _thread
        w = _Worker()
        builtins._tufty_bench_worker = w
        _thread.start_new_thread(_worker_loop, (w,))
    return w


def _wait_free(w):
    t0 = time.ticks_ms()
    while w.go:
        if time.ticks_diff(time.ticks_ms(), t0) > 500:
            raise RuntimeError("core1 stuck %s" % w.error)
    if w.error:
        e = w.error
        w.error = None
        raise RuntimeError("core1: " + e)


def s_thread(ctx):
    w = _worker()
    _wait_free(w)
    ctx.back = image(ctx.width, ctx.height)
    ctx.back_raw = ctx.back.raw
    ctx.worker = w
    w.ctx = ctx
    if ctx.cfg.get("codec") == "thr_zpal8":
        s_zpal8(ctx)


def c_thr_pal8w(src, n, dst, ctx):
    w = ctx.worker
    _wait_free(w)
    _v_pal8w(src[1024:], (n - 1024) >> 2, ctx.back_raw, src)
    w.go = True


def c_thr_zpal8(src, n, dst, ctx):
    w = ctx.worker
    m = _inflate(src, ctx.zbuf)      # inflate before waiting: overlaps core 1
    _wait_free(w)
    _v_pal8w(ctx.zmv[1024:m], (m - 1024) >> 2, ctx.back_raw, ctx.zbuf)
    w.go = True


def c_thr_image(src, n, dst, ctx):
    w = ctx.worker
    _wait_free(w)
    ctx.back.load_into(src)
    w.go = True


# ---------------------------------------------------------------- setup

def s_zpal8(ctx):
    ctx.zbuf = bytearray(1024 + ctx.width * ctx.height)
    ctx.zmv = memoryview(ctx.zbuf)


def s_rgb565(ctx):
    # Written byte by byte so no value ever needs a big integer.
    # G6 = gh*8 + gl expands to G8 = gh*32 + (gh >> 1) + gl*4, and those
    # three terms occupy disjoint bits, so the two tables OR together.
    lo = bytearray(1024)
    hi = bytearray(1024)
    for v in range(256):
        # hi byte: RRRRRGGG   lo byte: GGGBBBBB  (little-endian RGB565)
        r5 = v >> 3
        gh = v & 7
        k = v * 4
        hi[k] = (r5 << 3) | (r5 >> 2)
        hi[k + 1] = (gh << 5) | (gh >> 1)
        hi[k + 3] = 255
        b5 = v & 31
        lo[k + 1] = (v >> 5) << 2
        lo[k + 2] = (b5 << 3) | (b5 >> 2)
    ctx.lo = lo
    ctx.hi = hi


def s_fixed_palette(ctx):
    ctx.pal = _words(ctx.blob, 256)


def s_tiles8(ctx):
    s_fixed_palette(ctx)
    tiles = (ctx.width >> 3) * (ctx.height >> 3)
    ctx.mask_bytes = ((tiles + 31) >> 5) << 2   # padded to whole words


CODECS = {
    "sink": c_sink,
    "rgba": c_rgba,
    "rgb565": c_rgb565,
    "rgb565w": c_rgb565w,
    "pal8": c_pal8,
    "pal8w": c_pal8w,
    "pal4": c_pal4,
    "pal8f": c_pal8f,
    "pal8il": c_pal8il,
    "tiles8": c_tiles8,
    "jpeg_into": c_jpeg_into,
    "jpeg_into_b": c_jpeg_into_b,
    "jpeg_load": c_jpeg_load,
    "png_into": c_png_into,
    "png_load": c_png_load,
    "zpal8": c_zpal8,
    "probe": c_probe,
    "jpeg_win": c_img_win,
    "png_win": c_img_win,
    "pal8w_win": c_pal8w_win,
    "thr_pal8w": c_thr_pal8w,
    "thr_zpal8": c_thr_zpal8,
    "thr_jpeg": c_thr_image,
    "thr_png": c_thr_image,
}

_SETUP = {
    "jpeg_win": s_win,
    "png_win": s_win,
    "pal8w_win": s_win,
    "rgb565": s_rgb565,
    "rgb565w": s_rgb565,
    "pal8f": s_fixed_palette,
    "tiles8": s_tiles8,
    "zpal8": s_zpal8,
    "thr_pal8w": s_thread,
    "thr_zpal8": s_thread,
    "thr_jpeg": s_thread,
    "thr_png": s_thread,
}



# ------------------------------------------------- hardware probing (p005)

def _badge_api():
    # builtins.badge goes into MicroPython's builtins override dict: a bare
    # name lookup finds it, hasattr(builtins, ...) does not.
    try:
        return badge
    except NameError:
        return None


def c_probe2(src, n, dst, ctx):
    import json
    import sys
    import machine
    out = {}
    m = machine.mem32
    out["mpy"] = getattr(sys.implementation, "_mpy", None)
    out["asm_thumb"] = hasattr(micropython, "asm_thumb")
    sev = None
    try:
        ns = {"micropython": micropython}
        exec("@micropython.asm_thumb\ndef f(r0, r1):\n    add(r0, r0, r1)\n", ns)
        out["asm_add"] = ns["f"](2, 3)
        exec("@micropython.asm_thumb\ndef sev():\n    data(2, 0xbf40)\n", ns)
        sev = ns["sev"]
        sev()
        out["sev"] = "ok"
    except Exception as exc:
        out["asm_err"] = repr(exc)
    out["cpuid"] = m[0xD0000000]
    out["vtor"] = hex(m[0xE000ED08] & 0xFFFFFFFF)
    out["fifo_st"] = m[0xD0000050] & 0xF
    drained = []
    while (m[0xD0000050] & 1) and len(drained) < 16:
        drained.append(m[0xD0000058] & 0xFFFFFFFF)
    out["drained"] = drained
    if m[0xD0000050] & 2:
        m[0xD0000054] = 0
        if sev:
            sev()
        t0 = time.ticks_us()
        echo = None
        while time.ticks_diff(time.ticks_us(), t0) < 20000:
            if m[0xD0000050] & 1:
                echo = m[0xD0000058] & 0xFFFFFFFF
                break
        out["echo"] = echo
        out["echo_us"] = time.ticks_diff(time.ticks_us(), t0)
    base = 0x50300000
    out["pio1_ctrl"] = m[base] & 0xF
    sms = {}
    for sm in range(4):
        o = base + 0xC8 + sm * 0x18
        sms[sm] = [hex(m[o + k * 4] & 0xFFFFFFFF) for k in range(6)]
    out["pio1_sm"] = sms
    dmas = []
    for ch in range(16):
        b = 0x50000000 + ch * 0x40
        wa = m[b + 4] & 0xFFFFFFFF
        if 0x50300010 <= wa < 0x50300020:
            dmas.append([ch, hex(wa), hex(m[b + 0xC] & 0xFFFFFFFF)])
    out["dma_to_pio1"] = dmas
    out["raw_addr"] = hex(_addr(ctx.raw))
    out["staging_like"] = hex(_addr(bytearray(16)))
    api = _badge_api()
    out["badge_api"] = api is not None
    raise RuntimeError("PROBE2 " + json.dumps(out))


def _addr(buf):
    import uctypes
    return uctypes.addressof(buf)


def c_pio_check(src, n, dst, ctx):
    # Interactive, run only in its own package when the person is ready:
    # waits for B to start, then A = clean / C = junk for each clock.
    import json
    b = _badge_api()
    if b is None:
        raise RuntimeError("PIOCHECK no badge api")
    scr = ctx.screen
    res = {}
    # Start only when the person is there: no timeout on this prompt.
    display.set_max_pio_clock(44_000_000)
    while True:
        scr.pen = color.rgb(0, 0, 40)
        scr.clear()
        scr.pen = color.rgb(255, 255, 255)
        scr.text("DISPLAY CLOCK TEST", 20, 30)
        scr.text("press B to start", 30, 60)
        scr.text("then A=clean C=junk", 16, 80)
        display.update()
        b.poll()
        if b.pressed(BUTTON_B):
            break
        time.sleep_ms(30)
    for hz in ctx.cfg.get("clocks", [44_000_000]):
        display.set_max_pio_clock(int(hz))
        answer = None
        t0 = time.ticks_ms()
        k = 0
        # wait until every button is released, so a late press of the
        # previous clock cannot answer this one
        while True:
            b.poll()
            if not b.held():
                break
        t0 = time.ticks_ms()
        while True:
            scr.pen = color.rgb(0, 0, 0)
            scr.clear()
            for i in range(8):
                scr.pen = color.rgb(255 * (i & 1), 255 * ((i >> 1) & 1), 255 * ((i >> 2) & 1))
                scr.rectangle(i * 20, 0, 20, 40)
            for y in range(40, 80, 2):
                scr.pen = color.rgb(255, 255, 255) if (y >> 1) & 1 else color.rgb(255, 0, 0)
                scr.rectangle(0, y, 160, 1)
            scr.pen = color.rgb(255, 255, 0)
            scr.rectangle((k * 3) % 160, 80, 8, 40)
            scr.pen = color.rgb(255, 255, 255)
            scr.text("%.1f MHz" % (hz / 1e6), 40, 84)
            scr.text("A = clean  C = junk", 18, 100)
            display.update()
            b.poll()
            if b.pressed(BUTTON_A):
                answer = "clean"
                break
            if b.pressed(BUTTON_C):
                answer = "junk"
                break
            k += 1
        res["%.1f" % (hz / 1e6)] = answer or "no answer"
        t1 = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t1) < 400:
            b.poll()
    display.set_max_pio_clock(44_000_000)
    raise RuntimeError("PIOCHECK " + json.dumps(res))

CODECS["probe2"] = c_probe2
CODECS["pio_check"] = c_pio_check


# ------------------------------------------------- core 1 via PicoVector (p006)
#
# Badgeware builds PicoVector with PV_DUAL_CORE: core 1 runs a worker that
# sleeps on WFE until the static counter pv_go changes, then calls
# pv_job.gen_fn() when pv_job.kind == 3 and sets pv_done.  We find those
# statics by diffing SRAM around blits (each large blit is one dispatch),
# then plant our own machine code (core1/core1.c, built with zig) as gen_fn.

SRAM0 = 0x20000000
SRAM1 = 0x20082000
FB_BYTES = 320 * 240 * 4


@micropython.viper
def _v_copy32(dst: ptr32, src_addr: int, words: int):
    s = ptr32(src_addr)
    i = 0
    while i < words:
        dst[i] = s[i]
        i += 1


@micropython.viper
def _v_diff(a: ptr32, b: ptr32, words: int, out: ptr32, maxout: int) -> int:
    n = 0
    i = 0
    while i < words:
        d = b[i] - a[i]
        if d > 0 and d < 100000:
            if n < maxout:
                out[2 * n] = i
                out[2 * n + 1] = d
            n += 1
        i += 1
    return n


_ASM = {}


def _asm():
    if not _ASM:
        ns = {"micropython": micropython}
        exec("@micropython.asm_thumb\n"
             "def dmb_sev():\n"
             "    data(2, 0xf3bf)\n"
             "    data(2, 0x8f5f)\n"
             "    data(2, 0xbf40)\n", ns)
        exec("@micropython.asm_thumb\n"
             "def dmb():\n"
             "    data(2, 0xf3bf)\n"
             "    data(2, 0x8f5f)\n", ns)
        _ASM.update(ns)
    return _ASM


def _ranges(fb):
    return [(SRAM0, (fb - SRAM0) // 4), (fb + FB_BYTES, (SRAM1 - fb - FB_BYTES) // 4)]


def _snapshot(ranges):
    snaps = []
    for start, words in ranges:
        buf = bytearray(words * 4)
        _v_copy32(buf, start, words)
        snaps.append(buf)
    return snaps


def _c1_find(ctx):
    import builtins
    import machine
    found = getattr(builtins, "_tufty_c1", None)
    if found:
        return found
    m = _M32
    fb = uctypes.addressof(ctx.screen.raw)
    ranges = _ranges(fb)
    img = image(ctx.width, ctx.height)
    for _ in range(3):
        ctx.screen.blit(img, 0, 0)          # make sure the worker is launched
    a = _snapshot(ranges)
    for _ in range(5):
        ctx.screen.blit(img, 0, 0)
    b = _snapshot(ranges)
    cands = []
    out = bytearray(8 * 512)
    for (start, words), sa, sb in zip(ranges, a, b):
        n = _v_diff(sa, sb, words, out, 512)
        mv = memoryview(out)
        for k in range(min(n, 512)):
            idx = int.from_bytes(mv[8 * k:8 * k + 4], "little")
            d = int.from_bytes(mv[8 * k + 4:8 * k + 8], "little")
            if d % 5 == 0:
                cands.append((start + 4 * idx, d // 5))
    del a, b
    before = [(addr, per, m[addr] & 0xFFFFFFFF) for addr, per in cands]
    for _ in range(3):
        ctx.screen.blit(img, 0, 0)
    good = [addr for addr, per, v in before if ((m[addr] & 0xFFFFFFFF) - v) == 3 * per]
    info = {"cands": len(cands), "confirmed": [hex(a) for a in good[:12]]}
    # pv_go and pv_done need not be adjacent: in this firmware they sit either
    # side of the 24-byte pv_job.  Take two confirmed counters with equal
    # values close together, and the job struct near them.
    vals = {a: m[a] & 0xFFFFFFFF for a in good}
    pair = None
    for a1 in good:
        for a2 in good:
            if a1 < a2 <= a1 + 64 and vals[a1] == vals[a2]:
                pair = (a1, a2)
                break
        if pair:
            break
    if pair is None:
        info["error"] = "no go/done pair"
        return info
    job = None
    for j in range(pair[0] - 64, pair[1] + 64, 4):
        if j in pair:
            continue
        kind = m[j] & 0xFFFFFFFF
        fn = m[j + 4] & 0xFFFFFFFF
        if kind == 2 and (fn & 1) and 0x10000000 <= fn < 0x11000000:
            job = j
            break
    # which of the two is pv_go is settled by the first dispatch
    info.update({"pair": list(pair), "go": pair[0], "done": pair[1], "job": job,
                 "go_known": False})
    if job is None:
        info["error"] = "no pv_job near the counters"
        return info
    builtins._tufty_c1 = info
    return info


# While in LORES the framebuffer (fast SRAM, sized for HIRES) uses only its
# first 76800 bytes.  The rest is our arena: core 1's code, its parameter
# block and two back buffers, all in SRAM.  p006's first run kept them in
# PSRAM, and core 1's column-order reads missed the XIP cache every pixel
# (43 ms per present instead of ~7).
ARENA_CODE = 76800
ARENA_PARAMS = 76800 + 1024
ARENA_BACK0 = 76800 + 2048
ARENA_BACK1 = ARENA_BACK0 + 76800
ARENA_LINES = ARENA_BACK1 + 76800   # 2 x 960 B line buffers, ends at 234368


def _arena(ctx):
    if getattr(ctx, "arena", None) is None:
        if ctx.width != 160:
            raise RuntimeError("core1 arena needs LORES")
        ctx.arena = uctypes.addressof(ctx.screen.raw)
    return ctx.arena


def _c1_params(ctx):
    return _arena(ctx) + ARENA_PARAMS


def _c1_load(ctx):
    # copy the zig-built blob (sent as the test's blob) into a bytearray and
    # patch the parameter block address into its literal slot
    import builtins
    import uctypes
    blob = ctx.blob
    if not blob or len(blob) > 1024:
        raise RuntimeError("core1 blob missing or too big")
    entry = _arena(ctx) + ARENA_CODE
    code = uctypes.bytearray_at(entry, 1024)
    off = 0
    code[0:len(blob)] = blob
    pa = _c1_params(ctx)
    # a previous test's last present may still be running from this arena
    m = _M32
    t0 = time.ticks_ms()
    while (m[pa] == 0x314A3143 and (m[pa + 8] & 0xFFFFFFFF) != (m[pa + 12] & 0xFFFFFFFF)
           and time.ticks_diff(time.ticks_ms(), t0) < 300):
        pass
    uctypes.bytearray_at(pa, 64)[:] = bytes(64)
    slot = blob.find(b"\x77\x5e\xa5\xc1")
    if slot < 0:
        raise RuntimeError("core1 params slot missing")
    code[off + slot:off + slot + 4] = pa.to_bytes(4, "little")
    ctx.c1_entry = entry
    return entry


def _c1_go(ctx, job, buf_addr=0, pitch=0):
    m = _M32
    c1 = ctx.c1
    pa = _c1_params(ctx)
    asm = _asm()
    started = m[pa + 8] & 0xFFFFFFFF
    m[pa + 4] = buf_addr
    m[pa + 28] = job
    m[pa + 40] = pitch
    m[c1["job"] + 20] = ctx.c1_entry | 1    # gen_fn
    m[c1["job"]] = 3                         # KIND_GENERIC_FN
    asm["dmb"]()
    order = [c1["go"]] if c1.get("go_known") else list(c1["pair"])
    resev = ctx.cfg.get("c1_resev", True)
    for go in order:
        old = m[go] & 0xFFFFFFFF
        m[go] = (old + 1) & 0xFFFFFFFF
        ctx.c1_t_go = m[0x400B0028] & 0xFFFFFFFF
        asm["dmb_sev"]()
        t0 = time.ticks_us()
        while (m[pa + 8] & 0xFFFFFFFF) == started:
            if resev:
                asm["dmb_sev"]()          # p008: a single SEV seemed to be lost
            if time.ticks_diff(time.ticks_us(), t0) > 50000:
                break
        if (m[pa + 8] & 0xFFFFFFFF) != started:
            if not c1.get("go_known"):
                c1["go"] = go
                c1["done"] = [a for a in c1["pair"] if a != go][0]
                c1["go_known"] = True
            return
        m[go] = old                       # wrong guess: undo and try the other
    raise RuntimeError("core1 job did not start")


def _c1_wait(ctx, timeout_us=200000):
    m = _M32
    pa = _c1_params(ctx)
    t0 = time.ticks_us()
    while (m[pa + 12] & 0xFFFFFFFF) != (m[pa + 8] & 0xFFFFFFFF):
        if time.ticks_diff(time.ticks_us(), t0) > timeout_us:
            raise RuntimeError("core1 job did not finish")
    m = _M32
    return m[pa + 36] & 0xFFFFFFFF


def s_c1(ctx):
    ctx.c1 = _c1_find(ctx)
    if "error" in ctx.c1:
        raise RuntimeError("C1FIND " + repr(ctx.c1))
    _c1_load(ctx)
    m = _M32
    pa = _c1_params(ctx)
    m[pa] = 0x314A3143
    m[pa + 16] = ctx.width
    m[pa + 20] = ctx.height
    m[pa + 24] = ctx.cfg.get("pio_sm", 0)
    m[pa + 44] = ctx.cfg.get("dma_ch", 0)
    m[pa + 48] = _arena(ctx) + ARENA_LINES
    ctx.c1_job = ctx.cfg.get("c1_job", 2)
    # apply the display clock to the PIO state machine once
    display.update()
    _c1_go(ctx, 0)                          # ping
    _c1_wait(ctx)
    ar = _arena(ctx)
    ctx.back = [image(ctx.width, ctx.height, uctypes.bytearray_at(ar + o, 76800))
                for o in (ARENA_BACK0, ARENA_BACK1)]
    for bk in ctx.back:
        bk.pen = color.rgb(0, 0, 0)
        bk.clear()
    fw = ctx.cfg.get("frame_w", ctx.width)
    fh = ctx.cfg.get("frame_h", ctx.height)
    x0, y0 = (ctx.width - fw) // 2, (ctx.height - fh) // 2
    ctx.back_win = [b.window(x0, y0, fw, fh) for b in ctx.back]
    off = (y0 * ctx.width + x0) * 4
    ctx.back_raw = [memoryview(b.raw)[off:] for b in ctx.back]
    ctx.back_addr = [uctypes.addressof(b.raw) for b in ctx.back]
    ctx.back_pitch = [b.stride // 4 for b in ctx.back]
    ctx.bi = 0
    ctx.c1_busy = False


def _c1_present(ctx):
    i = ctx.bi
    if ctx.c1_busy:
        _c1_wait(ctx)
    _c1_go(ctx, ctx.c1_job, ctx.back_addr[i], ctx.back_pitch[i])
    ctx.c1_busy = True
    ctx.bi = i ^ 1


def c_c1_img(src, n, dst, ctx):
    ctx.back_win[ctx.bi].load_into(src)
    _c1_present(ctx)


def c_c1_pal8w(src, n, dst, ctx):
    _v_pal8w(src[1024:], (n - 1024) >> 2, ctx.back_raw[ctx.bi], src)
    _c1_present(ctx)


def c_c1_info(src, n, dst, ctx):
    import json
    m = _M32
    pa = _c1_params(ctx)
    out = dict(ctx.c1)
    for k in ("go", "done", "job"):
        if isinstance(out.get(k), int):
            out[k] = hex(out[k])
    out["ping_counter"] = m[pa + 32]
    out["ping_us"] = m[pa + 36]
    out["entry"] = hex(ctx.c1_entry)
    for label, resev in (("single_sev", False), ("repeat_sev", True)):
        ctx.cfg["c1_resev"] = resev
        trips, wakes = [], []
        for _ in range(8):
            t0 = time.ticks_us()
            _c1_go(ctx, 0)
            wakes.append(((m[pa + 52] & 0xFFFFFFFF) - ctx.c1_t_go) & 0xFFFFFFFF)
            _c1_wait(ctx)
            trips.append(time.ticks_diff(time.ticks_us(), t0))
        out[label + "_trip_us"] = trips
        out[label + "_wake_us"] = wakes
    ctx.cfg["c1_resev"] = True
    # where do the 17 ms go?  every stage on TIMER0 (1 us, shared by cores)
    T = 0x400B0028
    trace = []
    for _ in range(4):
        a = m[T] & 0xFFFFFFFF
        _c1_go(ctx, 0)
        b = m[T] & 0xFFFFFFFF
        while (m[pa + 12] & 0xFFFFFFFF) != (m[pa + 8] & 0xFFFFFFFF):
            pass
        c = m[T] & 0xFFFFFFFF
        trace.append({"go_call": b - a, "c1_start": (m[pa + 52] - ctx.c1_t_go) & 0xFFFFFFFF,
                      "c1_end_after_go": (m[pa + 56] - ctx.c1_t_go) & 0xFFFFFFFF,
                      "seen_finished": c - b, "t_go_after_call_start": (ctx.c1_t_go - a) & 0xFFFFFFFF})
    out["trace"] = trace
    for job in (1, 2):
        _c1_go(ctx, job, ctx.back_addr[0], ctx.back_pitch[0])
        _c1_wait(ctx)
        out["present_job%d_core1_us" % job] = m[pa + 36] & 0xFFFFFFFF
    out["ping_counter2"] = m[pa + 32]
    raise RuntimeError("C1INFO " + json.dumps(out))


def c_c1_present_local(src, n, dst, ctx):
    # one synchronous present of back buffer 0 per call (for timing); a JPEG
    # payload is decoded into it first so there is something to look at
    if not ctx.c1_busy and bytes(src[0:2]) == b"\xff\xd8":
        ctx.back[0].load_into(src)
        ctx.c1_busy = True
    _c1_go(ctx, ctx.c1_job, ctx.back_addr[0], ctx.back_pitch[0])
    _c1_wait(ctx)


CODECS["c1_info"] = c_c1_info
CODECS["c1_present_local"] = c_c1_present_local
CODECS["c1_jpeg"] = c_c1_img
CODECS["c1_png"] = c_c1_img
CODECS["c1_pal8w"] = c_c1_pal8w
for _n in ("c1_info", "c1_present_local", "c1_jpeg", "c1_png", "c1_pal8w"):
    _SETUP[_n] = s_c1

_GENERIC_ERRORS = []


def _generic_setup(ctx):
    # Settings the v2 app does not know about, applied for every test.
    # Never fatal: a failure is kept for the probe codec to report.
    hz = int(ctx.cfg.get("pio_clock", 44_000_000))
    try:
        display.set_max_pio_clock(hz)
    except Exception as exc:
        _GENERIC_ERRORS.append("pio %d: %r" % (hz, exc))
        del _GENERIC_ERRORS[:-4]


def _wrap(base):
    def run(ctx):
        _generic_setup(ctx)
        if base:
            base(ctx)
    return run


# A plain dict (MicroPython's native dict methods reject subclasses): every
# codec gets a setup that applies the generic settings first.
SETUP = {}
for _name in CODECS:
    SETUP[_name] = _wrap(_SETUP.get(_name))
