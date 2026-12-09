"""Near-side full Moon as an RGBA disc (orthographic) from the equirectangular albedo map, north up, east right."""
import sys
import numpy as np
from PIL import Image
src, out, N = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1024
alb = np.asarray(Image.open(src).convert("L")).astype(np.float32) / 255
ah, aw = alb.shape
g = (np.arange(N) + 0.5) / N * 2 - 1
u, v = np.meshgrid(g, -g)
r2 = u * u + v * v
z = np.sqrt(np.clip(1 - r2, 0, 1))
lat, lon = np.arcsin(np.clip(v, -1, 1)), np.arctan2(u, z)
px = ((lon / (2 * np.pi) + 0.5) * aw).astype(int) % aw
py = ((0.5 - lat / np.pi) * ah).astype(int).clip(0, ah - 1)
a = alb[py, px]
lo, hi = np.percentile(a[r2 < 1], [1, 99.5])
a = np.clip((a - lo) / (hi - lo), 0, 1)
val = (0.30 + 0.70 * a) * (0.82 + 0.18 * z)
alpha = np.clip((1 - np.sqrt(r2)) * N / 2, 0, 1)
rgb = np.stack([val, val * 0.96, val * 0.88], -1)
img = np.dstack([rgb, alpha])
Image.fromarray((img * 255).astype(np.uint8), "RGBA").save(out)
