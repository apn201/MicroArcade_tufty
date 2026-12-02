"""Second-core presentation for the Tufty 2350 (Badgeware 3.x).

Badgeware builds PicoVector with PV_DUAL_CORE: core 1 runs a worker that
sleeps on WFE until a static counter (pv_go) changes, then calls
pv_job.gen_fn() when pv_job.kind is 3, and sets pv_done.  This module finds
those statics by diffing SRAM around large blits (each blit is exactly one
dispatch), then plants core1.bin as gen_fn: a 700-byte, position-independent
job built with zig from tufty_native/bench/core1/core1.c.  The job converts a
160x120 RGBA back buffer to the panel's pixel-doubled RGB565 and lets the
display driver's own DMA channel feed the PIO, which is what the firmware's
display.update() does, but on core 1.

Core 0 decodes frame N+1 into one back buffer while core 1 presents frame N
from the other.  Code, parameters and both back buffers live in the unused
tail of the HIRES-sized framebuffer (fast SRAM) while the badge is in LORES.

Measured in tufty_native/bench: dispatch 25 us, present 7 ms, 68 fps end to
end for 160x90 PNG frames.  Two rules learned there: never import inside a
hot path (each import costs ~8 ms on Badgeware), and keep everything core 1
reads in SRAM (PSRAM column reads made a present take 43 ms).

If anything is not as expected, Core1.ok is False and the app falls back to
ordinary display.update().
"""

import time
import micropython
import machine
import uctypes

M = machine.mem32

SRAM0 = 0x20000000
SRAM1 = 0x20082000
FB_BYTES = 320 * 240 * 4
TIMER0_RAWL = 0x400B0028
MAGIC = 0x314A3143

ARENA_CODE = 76800
ARENA_PARAMS = ARENA_CODE + 1024
ARENA_BACK0 = ARENA_CODE + 2048
ARENA_BACK1 = ARENA_BACK0 + 76800
ARENA_LINES = ARENA_BACK1 + 76800      # 2 x 960 B, ends at 234368 of 307200

JOB_PING = 0
JOB_PRESENT = 2                        # DMA-fed present

# parameter block offsets (core1.c params_t)
P_BUF, P_STARTED, P_FINISHED = 4, 8, 12
P_W, P_H, P_SM, P_JOB, P_US, P_PITCH, P_DMA, P_LINES = 16, 20, 24, 28, 36, 40, 44, 48


@micropython.viper
def _copy32(dst: ptr32, src_addr: int, words: int):
    s = ptr32(src_addr)
    i = 0
    while i < words:
        dst[i] = s[i]
        i += 1


@micropython.viper
def _diff(a: ptr32, b: ptr32, words: int, out: ptr32, maxout: int) -> int:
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


_ns = {"micropython": micropython}
exec("@micropython.asm_thumb\n"
     "def dmb_sev():\n"
     "    data(2, 0xf3bf)\n"
     "    data(2, 0x8f5f)\n"
     "    data(2, 0xbf40)\n"
     "@micropython.asm_thumb\n"
     "def dmb():\n"
     "    data(2, 0xf3bf)\n"
     "    data(2, 0x8f5f)\n", _ns)
_dmb_sev = _ns["dmb_sev"]
_dmb = _ns["dmb"]


def _u32(addr):
    return M[addr] & 0xFFFFFFFF


def find_worker(scr, width, height):
    """Locate pv_go, pv_done and pv_job.  Returns a dict or raises."""
    fb = uctypes.addressof(scr.raw)
    ranges = [(SRAM0, (fb - SRAM0) // 4),
              (fb + FB_BYTES, (SRAM1 - fb - FB_BYTES) // 4)]
    img = image(width, height)

    def snapshot():
        out = []
        for start, words in ranges:
            buf = bytearray(words * 4)
            _copy32(buf, start, words)
            out.append(buf)
        return out

    for _ in range(3):
        scr.blit(img, 0, 0)            # make sure the worker has launched
    a = snapshot()
    for _ in range(5):
        scr.blit(img, 0, 0)
    b = snapshot()
    cands = []
    out = bytearray(8 * 512)
    mv = memoryview(out)
    for (start, words), sa, sb in zip(ranges, a, b):
        n = _diff(sa, sb, words, out, 512)
        for k in range(min(n, 512)):
            idx = int.from_bytes(mv[8 * k:8 * k + 4], "little")
            d = int.from_bytes(mv[8 * k + 4:8 * k + 8], "little")
            if d % 5 == 0:
                cands.append((start + 4 * idx, d // 5))
    del a, b
    before = [(addr, per, _u32(addr)) for addr, per in cands]
    for _ in range(3):
        scr.blit(img, 0, 0)
    good = [addr for addr, per, v in before if _u32(addr) - v == 3 * per]
    vals = {addr: _u32(addr) for addr in good}
    pair = None
    for a1 in good:
        for a2 in good:
            if a1 < a2 <= a1 + 64 and vals[a1] == vals[a2]:
                pair = (a1, a2)
                break
        if pair:
            break
    if pair is None:
        raise RuntimeError("core1: no pv_go/pv_done pair")
    for j in range(pair[0] - 64, pair[1] + 64, 4):
        if j in pair:
            continue
        fn = _u32(j + 4)
        if _u32(j) == 2 and (fn & 1) and 0x10000000 <= fn < 0x11000000:
            return {"pair": pair, "job": j, "go": None}
    raise RuntimeError("core1: no pv_job near the counters")


class Core1:
    def __init__(self, scr, blob_path, pio_sm=0, dma_ch=0):
        self.ok = False
        self.error = None
        self.scr = scr
        self.busy = False
        self.bi = 0
        try:
            self._setup(blob_path, pio_sm, dma_ch)
            self.ok = True
        except Exception as exc:
            self.error = "%s: %s" % (type(exc).__name__, exc)

    def _setup(self, blob_path, pio_sm, dma_ch):
        scr = self.scr
        if (scr.width, scr.height) != (160, 120):
            raise RuntimeError("core1 needs LORES")
        with open(blob_path, "rb") as f:
            blob = f.read()
        if len(blob) > 1024:
            raise RuntimeError("core1 blob too big")
        self.w = find_worker(scr, 160, 120)
        arena = uctypes.addressof(scr.raw)
        self.entry = arena + ARENA_CODE
        self.pa = arena + ARENA_PARAMS
        code = uctypes.bytearray_at(self.entry, 1024)
        code[0:len(blob)] = blob
        slot = blob.find(b"\x77\x5e\xa5\xc1")
        if slot < 0:
            raise RuntimeError("core1 blob has no parameter slot")
        code[slot:slot + 4] = self.pa.to_bytes(4, "little")
        uctypes.bytearray_at(self.pa, 64)[:] = bytes(64)
        pa = self.pa
        M[pa] = MAGIC
        M[pa + P_W] = 160
        M[pa + P_H] = 120
        M[pa + P_SM] = pio_sm
        M[pa + P_DMA] = dma_ch
        M[pa + P_LINES] = arena + ARENA_LINES
        self.back = [image(160, 120, uctypes.bytearray_at(arena + off, 76800))
                     for off in (ARENA_BACK0, ARENA_BACK1)]
        self.back_addr = [arena + ARENA_BACK0, arena + ARENA_BACK1]
        self.clear()
        display.update()               # apply the PIO clock divider once
        self._go(JOB_PING, 0)
        self.wait()

    def clear(self):
        for b in self.back:
            b.pen = color.rgb(0, 0, 0)
            b.clear()

    def window(self, w, h):
        """The current back buffer, as a window centred for a w x h frame."""
        return self.back[self.bi].window((160 - w) // 2, (120 - h) // 2, w, h)

    def _go(self, job, buf):
        pa = self.pa
        w = self.w
        started = _u32(pa + P_STARTED)
        M[pa + P_BUF] = buf
        M[pa + P_JOB] = job
        M[pa + P_PITCH] = 160
        M[w["job"] + 20] = self.entry | 1      # gen_fn
        M[w["job"]] = 3                         # KIND_GENERIC_FN
        _dmb()
        order = [w["go"]] if w["go"] else list(w["pair"])
        for go in order:
            old = _u32(go)
            M[go] = (old + 1) & 0xFFFFFFFF
            _dmb_sev()
            t0 = time.ticks_us()
            while _u32(pa + P_STARTED) == started:
                _dmb_sev()
                if time.ticks_diff(time.ticks_us(), t0) > 50000:
                    break
            if _u32(pa + P_STARTED) != started:
                w["go"] = go
                return
            M[go] = old                         # wrong counter: undo
        raise RuntimeError("core1 job did not start")

    def wait(self, timeout_us=200000):
        pa = self.pa
        t0 = time.ticks_us()
        while _u32(pa + P_FINISHED) != _u32(pa + P_STARTED):
            if time.ticks_diff(time.ticks_us(), t0) > timeout_us:
                raise RuntimeError("core1 job did not finish")
        self.busy = False

    def present(self):
        """Hand the current back buffer to core 1 and flip to the other."""
        if self.busy:
            self.wait()
        self._go(JOB_PRESENT, self.back_addr[self.bi])
        self.busy = True
        self.bi ^= 1

    def present_us(self):
        return _u32(self.pa + P_US)
