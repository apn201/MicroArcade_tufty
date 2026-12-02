"""Test footage for the bench: frames that behave like game video.

pan       a moving, zooming camera over screenshots placed in
          tufty_native/bench/content/ (or --content DIR); without any, over a
          procedurally drawn game-like night city with a HUD
synth3d   a procedurally rendered textured floor and sky with a turning
          camera: full-frame motion and high-frequency detail, the worst
          case for every codec
static    one screenshot, unchanging: the best case for delta codecs
noise     random pixels: the incompressible ceiling
"""

import glob
import math
import os

import numpy as np
from PIL import Image


CONTENT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "content")


def find_screenshots(extra_dirs=()):
    # Only folders the user chose: a screenshot library can hold anything.
    paths = []
    for folder in (CONTENT_DIR,) + tuple(extra_dirs):
        for ext in ("jpg", "jpeg", "png", "bmp"):
            paths.extend(glob.glob(os.path.join(folder, "*." + ext)))
    return sorted(p for p in paths if "thumbnails" not in p)


class Content:
    def __init__(self, extra_dirs=()):
        self.paths = find_screenshots(extra_dirs)
        self._images = None
        self._cache = {}

    def images(self):
        if self._images is None:
            self._images = [] if self.paths else [city_scene()]
            for path in self.paths[:12]:
                try:
                    img = Image.open(path).convert("RGB")
                    img.thumbnail((1280, 720), Image.LANCZOS)
                    self._images.append(img)
                except OSError:
                    pass
        return self._images

    def frames(self, name, width, height, count):
        key = (name, width, height, count)
        if key not in self._cache:
            maker = getattr(self, "_" + name)
            self._cache[key] = [np.ascontiguousarray(f) for f in maker(width, height, count)]
        return self._cache[key]

    # ------------------------------------------------------------ makers

    def _pan(self, width, height, count):
        images = self.images()
        if not images:
            yield from self._synth3d(width, height, count)
            return
        per = max(1, count // len(images))
        aspect = width / height
        for i in range(count):
            img = images[(i // per) % len(images)]
            t = (i % per) / per
            iw, ih = img.size
            # crop 55..75% of the frame height, drifting sideways like a
            # camera turn at roughly 0.6 frame-widths per second at 20fps
            ch = ih * (0.75 - 0.2 * t)
            cw = min(iw, ch * aspect)
            ch = cw / aspect
            x0 = (iw - cw) * (0.5 + 0.45 * math.sin(t * math.pi * 1.2 - 0.6))
            y0 = (ih - ch) * (0.5 + 0.2 * math.sin(t * 5.0))
            box = (x0, y0, x0 + cw, y0 + ch)
            yield np.asarray(img.resize((width, height), Image.LANCZOS, box=box))

    def _static(self, width, height, count):
        images = self.images()
        if images:
            img = images[0]
            frame = np.asarray(img.resize((width, height), Image.LANCZOS))
        else:
            frame = next(iter(self._synth3d(width, height, 1)))
        for _ in range(count):
            yield frame

    def _noise(self, width, height, count):
        rng = np.random.default_rng(1)
        for _ in range(count):
            yield rng.integers(0, 256, (height, width, 3), dtype=np.uint8)

    def _synth3d(self, width, height, count):
        # Render at 2x and downsample, as a real capture would be.
        w, h = width * 2, height * 2
        horizon = h * 0.45
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        tex_rng = np.random.default_rng(7)
        tex = tex_rng.integers(0, 255, (64, 64, 3)).astype(np.float32)
        tex = (tex * 0.35 + np.array([120, 90, 60]) * 0.65)
        for i in range(count):
            angle = i * 0.035
            px, pz = math.sin(i * 0.02) * 40.0, i * 0.9
            out = np.empty((h, w, 3), np.float32)
            sky = ys < horizon
            grad = (ys / horizon)[..., None]
            out[:] = np.array([30, 60, 140]) * (1 - grad) + np.array([200, 140, 120]) * grad
            # sun
            sx = (w * 0.5 + (math.sin(angle) * w)) % (w * 1.5) - w * 0.25
            d = np.hypot(xs - sx, ys - horizon * 0.5)
            out += (np.clip(1 - d / 22.0, 0, 1) * 255)[..., None] * sky[..., None]
            # floor: perspective-correct texture with a checker overlay
            fy = np.maximum(ys - horizon, 1.0)
            depth = 120.0 / fy
            cx = (xs - w / 2) * depth / (w / 2) * 60.0
            ca, sa = math.cos(angle), math.sin(angle)
            u = cx * ca - depth * 60.0 * sa + px
            v = cx * sa + depth * 60.0 * ca + pz
            tu = (u * 0.8).astype(np.int32) & 63
            tv = (v * 0.8).astype(np.int32) & 63
            floor = tex[tv, tu]
            checker = (((u // 16).astype(np.int32) + (v // 16).astype(np.int32)) & 1)[..., None]
            floor = floor * (0.65 + 0.35 * checker)
            fog = np.clip(depth / 6.0, 0, 1)[..., None]
            floor = floor * (1 - fog) + np.array([200, 140, 120]) * fog
            out = np.where(sky[..., None], out, floor)
            img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
            yield np.asarray(img.resize((width, height), Image.BOX))


def city_scene(width=1280, height=720, seed=3):
    """A night city with a lit skyline, neon signs, a road and a HUD: edges,
    gradients, small text and saturated colours, like a game frame."""
    from PIL import ImageDraw
    rng = np.random.default_rng(seed)
    ys = np.linspace(0, 1, height)[:, None, None]
    sky = np.array([10, 12, 40]) * (1 - ys) + np.array([150, 60, 110]) * ys
    img = Image.fromarray(np.ascontiguousarray(
        np.broadcast_to(sky, (height, width, 3))).astype(np.uint8))
    d = ImageDraw.Draw(img)
    horizon = int(height * 0.62)
    for layer, (shade, top) in enumerate(((40, 0.25), (25, 0.12), (12, 0.0))):
        x = -20
        while x < width:
            bw = int(rng.integers(40, 140))
            bh = int(horizon * (0.25 + top + rng.random() * 0.3))
            y0 = horizon - bh
            base = shade + layer * 4
            d.rectangle((x, y0, x + bw, horizon), fill=(base, base, base + 18))
            for wy in range(y0 + 8, horizon - 6, 12):
                for wx in range(x + 6, x + bw - 6, 10):
                    if rng.random() < 0.35:
                        c = (255, 220, 140) if rng.random() < 0.8 else (120, 220, 255)
                        d.rectangle((wx, wy, wx + 4, wy + 6), fill=c)
            if rng.random() < 0.3:
                neon = [(255, 40, 160), (40, 255, 220), (255, 200, 40),
                        (120, 80, 255)][int(rng.integers(0, 4))]
                d.rectangle((x + 8, y0 + 20, x + bw - 8, y0 + 44), outline=neon, width=3)
                d.text((x + 14, y0 + 26), "OPEN 24", fill=neon)
            x += bw + int(rng.integers(0, 12))
    d.polygon([(0, height), (width, height), (width * 0.56, horizon),
               (width * 0.44, horizon)], fill=(30, 28, 36))
    for i in range(12):
        t0, t1 = i / 12, (i + 0.5) / 12
        y0 = horizon + (height - horizon) * t0 ** 2
        y1 = horizon + (height - horizon) * t1 ** 2
        w0, w1 = 2 + 10 * t0, 2 + 10 * t1
        d.polygon([(width / 2 - w0, y0), (width / 2 + w0, y0),
                   (width / 2 + w1, y1), (width / 2 - w1, y1)], fill=(230, 220, 120))
    for _ in range(14):
        t = rng.random()
        y = horizon + (height - horizon) * t ** 2
        x = width / 2 + (rng.random() - 0.5) * (width * 0.12 + width * 0.8 * t ** 2)
        r = 1 + 6 * t
        d.ellipse((x - r, y - r, x + r, y + r),
                  fill=(255, 60, 40) if rng.random() < 0.5 else (255, 250, 220))
    d.rectangle((24, 24, 284, 44), outline=(40, 255, 220), width=2)
    d.rectangle((26, 26, 200, 42), fill=(40, 255, 220))
    d.text((24, 52), "HP 72/100   CREDITS 12,450", fill=(255, 255, 255))
    d.ellipse((width - 180, 20, width - 20, 180), outline=(255, 200, 40), width=3)
    d.text((width - 128, 92), "MAP", fill=(255, 200, 40))
    d.text((width / 2 - 30, height - 60), "[B] TALK", fill=(255, 230, 80))
    return img
