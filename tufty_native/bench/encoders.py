"""PC-side encoders for the bench.

Every encoder turns a source RGB frame into the payload the badge's codec of
the same name decodes, and also returns the frame the badge will show.  That
simulated frame gives the quality score (PSNR against the source) and, for
lossless decoders, the exact RGBA bytes whose CRC32 the badge reports back,
so a decoder that is fast but wrong cannot pass.
"""

import io
import zlib

import numpy as np
from PIL import Image


def rgba_bytes(rgb):
    h, w, _ = rgb.shape
    out = np.empty((h, w, 4), np.uint8)
    out[..., :3] = rgb
    out[..., 3] = 255
    return out.tobytes()


def palette_words(pal_rgb, count):
    # palette rows as little-endian uint32 R | G<<8 | B<<16 | 255<<24
    words = np.zeros((count, 4), np.uint8)
    n = min(count, len(pal_rgb))
    words[:n, :3] = pal_rgb[:n]
    words[:, 3] = 255
    return words.tobytes()


def psnr(a, b):
    mse = np.mean((a.astype(np.float32) - b.astype(np.float32)) ** 2)
    return 99.0 if mse == 0 else float(10 * np.log10(255.0 ** 2 / mse))


DITHER = {"fs": Image.Dither.FLOYDSTEINBERG, "none": Image.Dither.NONE}
METHOD = {"median": Image.Quantize.MEDIANCUT, "octree": Image.Quantize.FASTOCTREE,
          "maxcov": Image.Quantize.MAXCOVERAGE}


def quantize(rgb, colors, dither="none", method="octree", palette_img=None):
    img = Image.fromarray(rgb)
    if palette_img is not None:
        q = img.quantize(palette=palette_img, dither=DITHER[dither])
    else:
        q = img.quantize(colors=colors, method=METHOD[method], dither=DITHER[dither])
        if dither != "none":
            # Pillow only dithers when mapping onto a given palette.
            q = img.quantize(palette=q, dither=DITHER[dither])
    idx = np.asarray(q, dtype=np.uint8)
    pal = np.array(q.getpalette()[:768], np.uint8).reshape(-1, 3)
    if len(pal) < 256:
        pal = np.vstack([pal, np.zeros((256 - len(pal), 3), np.uint8)])
    return idx, pal


def fixed_palette():
    """A 256-colour palette for delta codecs, where the palette must not
    change between frames: 8x8x4 RGB cube (R and G finer than B)."""
    r = np.repeat(np.linspace(0, 255, 8), 32)
    g = np.tile(np.repeat(np.linspace(0, 255, 8), 4), 8)
    b = np.tile(np.linspace(0, 255, 4), 64)
    pal = np.stack([r, g, b], 1).round().astype(np.uint8)
    img = Image.new("P", (1, 1))
    img.putpalette(pal.flatten().tolist())
    return pal, img


class Encoder:
    codec = "sink"
    direct = False
    lossless = True     # badge output is bit-exact with `decoded`

    def __init__(self, width, height, **params):
        self.width, self.height = width, height
        self.params = params

    def blob(self):
        return None

    def reset(self):
        pass

    def encode(self, rgb):
        """Return (payload bytes, decoded RGB frame shown on the badge)."""
        raise NotImplementedError


class Sink(Encoder):
    """Opaque bytes of a fixed size: link tests."""
    codec = "sink"
    lossless = False

    def encode(self, rgb):
        size = self.params.get("size", 19200)
        return bytes(size), None


class RGBA(Encoder):
    codec = "rgba"

    def __init__(self, width, height, direct=True, **params):
        super().__init__(width, height, **params)
        self.direct = direct

    def encode(self, rgb):
        return rgba_bytes(rgb), rgb


class RGB565(Encoder):
    codec = "rgb565w"

    def __init__(self, width, height, codec="rgb565w", **params):
        super().__init__(width, height, **params)
        self.codec = codec

    def encode(self, rgb):
        r = rgb[..., 0].astype(np.uint16) >> 3
        g = rgb[..., 1].astype(np.uint16) >> 2
        b = rgb[..., 2].astype(np.uint16) >> 3
        v = (r << 11) | (g << 5) | b
        dec = np.empty_like(rgb)
        dec[..., 0] = (r << 3) | (r >> 2)
        dec[..., 1] = (g << 2) | (g >> 4)
        dec[..., 2] = (b << 3) | (b >> 2)
        return v.astype("<u2").tobytes(), dec


class Pal8(Encoder):
    codec = "pal8w"

    def __init__(self, width, height, codec="pal8w", dither="none", method="octree", **params):
        super().__init__(width, height, **params)
        self.codec, self.dither, self.method = codec, dither, method

    def encode(self, rgb):
        idx, pal = quantize(rgb, 256, self.dither, self.method)
        return palette_words(pal, 256) + idx.tobytes(), pal[idx]


class ZPal8(Pal8):
    """Pal8 payload compressed with raw deflate; inflated in C on the badge."""
    codec = "zpal8"

    def __init__(self, width, height, codec="zpal8", level=6, **params):
        super().__init__(width, height, codec=codec, **params)
        self.level = level

    def encode(self, rgb):
        raw, shown = super().encode(rgb)
        z = zlib.compressobj(self.level, zlib.DEFLATED, -15)
        return z.compress(raw) + z.flush(), shown


class Pal4(Encoder):
    codec = "pal4"

    def __init__(self, width, height, dither="none", method="median", **params):
        super().__init__(width, height, **params)
        self.dither, self.method = dither, method

    def encode(self, rgb):
        idx, pal = quantize(rgb, 16, self.dither, self.method)
        flat = idx.flatten()
        packed = (flat[0::2] & 15) | ((flat[1::2] & 15) << 4)
        return palette_words(pal, 16) + packed.astype(np.uint8).tobytes(), pal[idx]


class Pal8Fixed(Encoder):
    codec = "pal8f"

    def __init__(self, width, height, dither="none", **params):
        super().__init__(width, height, **params)
        self.dither = dither
        self.pal, self.pal_img = fixed_palette()

    def blob(self):
        return palette_words(self.pal, 256)

    def encode(self, rgb):
        idx, _ = quantize(rgb, 256, self.dither, palette_img=self.pal_img)
        return idx.tobytes(), self.pal[idx]


class Tiles8(Pal8Fixed):
    """Fixed palette, only the 8x8 tiles whose indices changed."""
    codec = "tiles8"

    def __init__(self, width, height, **params):
        super().__init__(width, height, **params)
        self.tw, self.th = width // 8, height // 8
        self.mask_bytes = ((self.tw * self.th + 31) // 32) * 4
        self.reset()

    def reset(self):
        self.prev = None

    def encode(self, rgb):
        idx, _ = quantize(rgb, 256, self.dither, palette_img=self.pal_img)
        tiles = idx.reshape(self.th, 8, self.tw, 8).transpose(0, 2, 1, 3)
        if self.prev is None:
            dirty = np.ones((self.th, self.tw), bool)
        else:
            dirty = np.any(tiles != self.prev, axis=(2, 3))
        self.prev = tiles.copy()
        bits = np.packbits(dirty.flatten(), bitorder="little")
        mask = bits.tobytes().ljust(self.mask_bytes, b"\0")
        data = tiles[dirty].tobytes()
        return mask + data, self.pal[idx]


class Pal8Interlaced(Encoder):
    """Adaptive 256-colour palette, alternate rows per frame."""
    codec = "pal8il"

    def __init__(self, width, height, dither="none", method="octree", **params):
        super().__init__(width, height, **params)
        self.dither, self.method = dither, method
        self.reset()

    def reset(self):
        self.field = 0
        self.shown = np.zeros((self.height, self.width, 3), np.uint8)

    def encode(self, rgb):
        field = self.field
        rows = rgb[field::2]
        idx, pal = quantize(np.ascontiguousarray(rows), 256, self.dither, self.method)
        self.shown[field::2] = pal[idx]
        self.field ^= 1
        payload = bytes((field, 0, 0, 0)) + palette_words(pal, 256) + idx.tobytes()
        return payload, self.shown.copy()


class JPEG(Encoder):
    codec = "jpeg_into"
    lossless = False

    def __init__(self, width, height, quality=50, subsampling=2, codec="jpeg_into", **params):
        super().__init__(width, height, **params)
        self.quality, self.subsampling, self.codec = quality, subsampling, codec

    def encode(self, rgb):
        buf = io.BytesIO()
        Image.fromarray(rgb).save(buf, "JPEG", quality=self.quality,
                                  subsampling=self.subsampling, optimize=True)
        data = buf.getvalue()
        return data, np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))


class PNG8(Encoder):
    codec = "png_into"
    lossless = False    # the badge may expand the palette differently

    def __init__(self, width, height, colors=256, level=6, dither="none",
                 codec="png_into", **params):
        super().__init__(width, height, **params)
        self.colors, self.level, self.dither, self.codec = colors, level, dither, codec

    def encode(self, rgb):
        idx, pal = quantize(rgb, self.colors, self.dither, "octree")
        img = Image.fromarray(idx, "P")
        img.putpalette(pal[:self.colors].flatten().tolist())
        buf = io.BytesIO()
        img.save(buf, "PNG", compress_level=self.level)
        return buf.getvalue(), pal[idx]


ENCODERS = {
    "sink": Sink, "rgba": RGBA, "rgb565": RGB565, "pal8": Pal8, "zpal8": ZPal8, "pal4": Pal4,
    "pal8f": Pal8Fixed, "tiles8": Tiles8, "pal8il": Pal8Interlaced,
    "jpeg": JPEG, "png8": PNG8,
}


def make(name, width, height, **params):
    return ENCODERS[name](width, height, **params)


def crc_of(rgb):
    return zlib.crc32(rgba_bytes(rgb))
