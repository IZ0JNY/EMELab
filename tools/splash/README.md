# Schermata di avvio / startup screen

`emelab/data/splash_hero.jpg` (1920×820) is rendered with Blender through the `bpy` wheel from PyPI (Python 3.13):

```
pip install bpy
python tools/splash/moondisc.py emelab/data/moon_albedo_2k.jpg /tmp/moondisc.png 1024
CAM="-5.0,-3.0,2.0" LOOK="2.2,1.5,4.3" LENS=28 MU=0.635 MV=0.78 MR=12 MOON_DISC=/tmp/moondisc.png \
  python tools/splash/render_scene.py /tmp/raw.png 1920 820 128
python tools/splash/post.py /tmp/raw.png emelab/data/splash_hero.jpg 0.635 0.782 0.0797
```

Scene: an invented 2.4 m prime-focus EME dish (f/D 0.4, spun aluminium, 16 ribs, ring trusses, quadripod,
gold W2IMU-style horn and feed box) on an az/el slew-drive head on a 127 mm pole, seen from behind
against the Moon it points at (MU, MV = Moon position in the picture). The Moon is the near side,
north up, made by `moondisc.py`; `post.py` adds the halo, a few stars, the warm glow and the fade.
