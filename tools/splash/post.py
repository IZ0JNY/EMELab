"""Finish the v2 render: warm studio vignette, sparse stars, Moon glow, bloom, fade of the pole into the page."""
import sys
import numpy as np
from PIL import Image, ImageFilter

src, out = sys.argv[1], sys.argv[2]
MU, MV, MRAD = float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])   # Moon centre (view coords) and radius (fraction of width)
im = np.asarray(Image.open(src).convert("RGB")).astype(np.float32) / 255
H, W, _ = im.shape
rng = np.random.default_rng(2400)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
lum = im.mean(2)
dark = lum < 0.035

# warm studio glow behind the subject (like the FeedLab PRO splash)
cx, cy = W * 0.42, H * 0.45
d = np.sqrt(((xx - cx) / (W * 0.42)) ** 2 + ((yy - cy) / (H * 0.62)) ** 2)
warm = np.exp(-d * d * 1.6)[..., None] * np.array([0.060, 0.042, 0.020])
im = im + warm * (1 - np.clip(lum / 0.12, 0, 1))[..., None]

# sparse, faint stars only in the empty sky
n = int(W * H / 2600)
xs, ys = rng.integers(0, W, n), rng.integers(0, int(H * 0.8), n)
mag = rng.random(n) ** 5
st = np.zeros((H, W), np.float32)
st[ys, xs] = 0.10 + 0.65 * mag
st = np.maximum(st, np.asarray(Image.fromarray((st * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.9)))
                .astype(np.float32) / 255 * 1.8)
mx, my, mr = MU * W, (1 - MV) * H, MRAD * W
far = np.clip((np.sqrt((xx - mx) ** 2 + (yy - my) ** 2) - mr * 1.3) / (mr * 1.5), 0, 1)
im = im + (st * far * dark)[..., None] * np.array([0.80, 0.85, 1.0])

# Moon glow: a soft halo around the disc (outside it)
disc = (np.sqrt((xx - mx) ** 2 + (yy - my) ** 2) < mr).astype(np.float32)
dimg = Image.fromarray((disc * 255).astype(np.uint8))
g1 = np.asarray(dimg.filter(ImageFilter.GaussianBlur(mr * 0.25))).astype(np.float32) / 255
g2 = np.asarray(dimg.filter(ImageFilter.GaussianBlur(mr * 1.2))).astype(np.float32) / 255
halo = (g1 * 0.22 + g2 * 0.30) * (1 - disc) * dark
im = im + halo[..., None] * np.array([1.0, 0.92, 0.78])

# bloom of the highlights (gold-tinted)
hi = np.clip(im - 0.75, 0, None)
bl = np.asarray(Image.fromarray((np.clip(hi, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(W * 0.012))
                ).astype(np.float32) / 255
im = im + bl * np.array([0.55, 0.45, 0.30]) * 0.15

# vignette and fade into the page colour at the bottom
bg = np.array([7, 7, 9]) / 255
v = np.clip(1 - 0.55 * (((xx - W / 2) / (W / 2)) ** 2 * 0.7 + ((yy - H * 0.45) / H) ** 2), 0, 1)
im = im * v[..., None]
t = np.clip((yy - H * 0.62) / (H * 0.36), 0, 1) ** 1.4
im = im * (1 - t[..., None]) + bg * t[..., None]

# fine grain
im = im + rng.normal(0, 0.006, im.shape).astype(np.float32)
Image.fromarray((np.clip(im, 0, 1) * 255).astype(np.uint8)).save(out, quality=90, optimize=True, progressive=True)
