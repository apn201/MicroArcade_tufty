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

CODEC_VERSION = 3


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


# ---------------------------------------------------------------- setup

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
}

SETUP = {
    "rgb565": s_rgb565,
    "rgb565w": s_rgb565,
    "pal8f": s_fixed_palette,
    "tiles8": s_tiles8,
}
