# Schermata di avvio / startup screen

`emelab/data/splash_hero.jpg` is rendered with Blender (the `bpy` wheel from PyPI, Python 3.13):

```
pip install bpy
MV=0.80 MU=0.74 FACE=0.55 SUNE=4 KE=0 RE=3000 FE=60 \
  python tools/splash/render_scene.py raw.png 1920 1080 96 "1.0,-9.6,1.2" "0.8,0,1.6" 18
python tools/splash/post.py raw.png emelab/data/splash_hero.jpg 0.74 0.80 0.038
```

Scene: Channel Master 2.4 m offset dish (f/D 0.6) on a pole with the Rittal box at its base, slew drive,
5 mm aluminium plate at the focus with TWT, transverter, WR-42 switch and W2IMU horn; the dish aims at
the Moon (MU, MV = Moon position in the picture). `post.py` adds the near-side Moon from
`emelab/data/moon_albedo_2k.jpg`, stars, glow and the fade into the page.
