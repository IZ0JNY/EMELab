# Schermata di avvio / startup screen

`emelab/data/splash_hero.jpg` (1920×820) is rendered with Blender through the `bpy` wheel from PyPI (Python 3.13):

```
pip install bpy
python tools/splash/moondisc.py emelab/data/moon_albedo_2k.jpg /tmp/moondisc.png 1024
CAM="2.5,-6.5,2.4" LOOK="-0.4,0.5,3.7" LENS=34 MU=0.24 MV=0.80 MD=6.2 MR=0.27 \
SUNE=1.6 TE=0 KE=60 RE=700 RT=100 FE=0 FLE=40 MOON_DISC=/tmp/moondisc.png \
  python tools/splash/render_scene.py /tmp/raw.png 1920 820 256
python tools/splash/post.py /tmp/raw.png emelab/data/splash_hero.jpg 0.2396 0.801 0.0427
```

Scene: an invented 2.4 m prime-focus EME dish (f/D 0.4, solid spun aluminium, quadripod, gold
W2IMU-style horn and feed box) on an az/el slew-drive head on a 127 mm pole, seen three-quarters so the
feed shows, pointing at the Moon (MU, MV = Moon position in the picture). The Moon is the near side,
north up, made by `moondisc.py`; `post.py` adds the halo, a few stars, the warm glow and the fade. The Moon's centre and radius given to post.py are
measured on the raw render (the bright disc), not taken from the scene.
