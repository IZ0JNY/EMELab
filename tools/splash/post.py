"""Post-process the Blender render: stars, near-side Moon with glow, horizon haze, vignette."""
import sys
import numpy as np
from PIL import Image, ImageFilter

src, out = sys.argv[1], sys.argv[2]
MU, MV = float(sys.argv[3]), float(sys.argv[4])          # Moon centre in camera view coords (0..1, y up)
MOON_R = float(sys.argv[5]) if len(sys.argv) > 5 else 0.045   # radius as fraction of width
ALB = str(__import__("pathlib").Path(__file__).resolve().parents[2] / "emelab" / "data" / "moon_albedo_2k.jpg")

im = np.asarray(Image.open(src).convert("RGB")).astype(np.float32) / 255
H, W, _ = im.shape
rng = np.random.default_rng(243)

# horizon row: first row (from the top) where the left column turns black
col = im[:, 40].mean(axis=1)
hz = int(np.argmax(col < 0.012))
sky = np.zeros((H, W), bool)
sky[:hz] = True
lum = im.mean(axis=2)
skymask = sky & (lum < 0.09)

# horizon haze: a soft cold glow just above the horizon, plus a faint gold line
yy = np.arange(H)[:, None].astype(np.float32)
haze = np.exp(-np.clip(hz - yy, 0, None) / (H * 0.10)) * (yy < hz)
im += haze[..., None] * np.array([0.020, 0.030, 0.060]) * skymask[..., None]
gold_line = np.exp(-((yy - hz) ** 2) / 6.0) * np.exp(-((np.arange(W)[None, :] - W * 0.45) / (W * 0.33)) ** 2)
im += gold_line[..., None] * np.array([0.35, 0.24, 0.10])

# stars
star = np.zeros((H, W), np.float32)
n = int(W * H / 1400)
xs, ys = rng.integers(0, W, n), rng.integers(0, max(hz - 4, 1), n)
mag = rng.random(n) ** 6
star[ys, xs] = 0.15 + 0.85 * mag
big = mag > 0.55
st = Image.fromarray((star * 255).astype(np.uint8))
glow = np.asarray(st.filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32) / 255
star = np.maximum(star * 0.9, glow * 2.2)
for x, y in zip(xs[big], ys[big]):                      # a few brighter stars with a soft cross
    for d in range(1, 6):
        a = 0.35 * (1 - d / 6)
        for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d)):
            if 0 <= y + dy < H and 0 <= x + dx < W:
                star[y + dy, x + dx] = max(star[y + dy, x + dx], a)
fade = np.clip((hz - yy) / (H * 0.18), 0, 1)[:, 0]
star *= fade[:, None]
tint = np.array([0.85, 0.90, 1.0])
im = np.where(skymask[..., None], im + star[..., None] * tint * 0.9, im)

# Moon: orthographic near side from the albedo map
alb = np.asarray(Image.open(ALB).convert("L")).astype(np.float32) / 255
ah, aw = alb.shape
R = MOON_R * W
cx, cy = MU * W, (1 - MV) * H
x0, x1, y0, y1 = int(cx - R - 2), int(cx + R + 3), int(cy - R - 2), int(cy + R + 3)
gx, gy = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1))
u, v = (gx - cx) / R, -(gy - cy) / R
r2 = u * u + v * v
inside = r2 <= 1
z = np.sqrt(np.clip(1 - r2, 0, 1))
lat = np.arcsin(np.clip(v, -1, 1))
lon = np.arctan2(u, z)
px = ((lon / (2 * np.pi) + 0.5) * aw).astype(int) % aw
py = ((0.5 - lat / np.pi) * ah).astype(int).clip(0, ah - 1)
a = alb[py, px]
a = ((a - a.min()) / (a.max() - a.min() + 1e-6)) ** 1.25
shade = 0.70 + 0.42 * a
limb = 0.80 + 0.20 * z
edge = np.clip((1 - np.sqrt(r2)) * R, 0, 1)            # 1-px anti-aliasing
moon = shade * limb
col_m = np.stack([moon * 1.00, moon * 0.97, moon * 0.90], -1)
patch = im[y0:y1, x0:x1]
im[y0:y1, x0:x1] = patch * (1 - edge[..., None]) + col_m * edge[..., None]

# Moon glow (two scales)
disc = np.zeros((H, W), np.float32)
disc[y0:y1, x0:x1] = edge
d_img = Image.fromarray((disc * 255).astype(np.uint8))
g1 = np.asarray(d_img.filter(ImageFilter.GaussianBlur(R * 0.35))).astype(np.float32) / 255
g2 = np.asarray(d_img.filter(ImageFilter.GaussianBlur(R * 2.2))).astype(np.float32) / 255
glow = g1 * 0.45 + g2 * 1.4
im += (glow * (1 - disc))[..., None] * np.array([0.55, 0.58, 0.66]) * sky[..., None]

# vignette and a fade of the ground into the page background
vx = (np.arange(W) - W / 2) / (W / 2)
vy = (np.arange(H) - H * 0.45) / (H / 2)
vig = 1 - 0.38 * np.clip(vx[None, :] ** 2 * 0.8 + vy[:, None] ** 2 * 0.6, 0, 1)
im *= vig[..., None]
bg = np.array([7, 9, 15]) / 255
t = np.clip((yy - (hz + H * 0.10)) / (H * 0.25), 0, 1)
im = im * (1 - t[..., None]) + bg * t[..., None]

Image.fromarray((np.clip(im, 0, 1) * 255).astype(np.uint8)).save(out, quality=92)
print("horizon", hz, "moon", int(cx), int(cy), int(R))
