"""EMELab splash hero v2: an invented 2.4 m prime-focus EME dish on an az/el pole mount, aimed at a large Moon.
Studio-like, cinematic lighting. Run with the bpy venv:  python scene2.py out.png W H SAMPLES"""
import math, os, sys
import bpy, bmesh
from mathutils import Vector, Matrix, Quaternion

OUT = sys.argv[1]
W, H, SAMPLES = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
E = lambda k, d: float(os.environ.get(k, d))
MOON_TEX = os.environ.get("MOON_TEX", "")

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
col = sc.collection


def mat(name, color, metal=0.0, rough=0.5, coat=0.0, aniso=0.0, emit=None, estr=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    if coat:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = 0.08
    if aniso:
        b.inputs["Anisotropic"].default_value = aniso
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = estr
    return m


M_REFL = mat("reflector", (0.86, 0.87, 0.89), 1.0, 0.24, aniso=0.6)   # spun aluminium
M_TUBE = mat("tube", (0.80, 0.81, 0.83), 1.0, 0.30)
M_GALV = mat("galv", (0.58, 0.60, 0.62), 1.0, 0.42)
M_ANOD = mat("anod", (0.035, 0.036, 0.042), 0.6, 0.32, coat=0.6)      # black anodised housings
M_GOLD = mat("gold", (1.0, 0.74, 0.34), 1.0, 0.16)
M_BRASS = mat("brass", (0.92, 0.64, 0.30), 1.0, 0.26)
M_FEEDBOX = mat("feedbox", (0.82, 0.83, 0.85), 1.0, 0.20)
M_CABLE = mat("cable", (0.015, 0.015, 0.017), 0.0, 0.45, coat=0.3)
M_LED = mat("led", (0.2, 1, 0.3), 0, 0.5, emit=(0.15, 1.0, 0.3), estr=12)


def link(o, parent=None):
    if parent is not None:
        mw = o.matrix_world.copy()
        o.parent = parent
        o.matrix_world = mw
    return o


def smooth(o):
    for p in o.data.polygons:
        p.use_smooth = True


def cyl(a, b, r, m, parent=None, verts=48, cap=True):
    a, b = Vector(a), Vector(b)
    d = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=d.length, location=(a + b) / 2,
                                        end_fill_type="NGON" if cap else "NOTHING")
    o = bpy.context.active_object
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("Z", "Y")
    o.data.materials.append(m)
    bpy.ops.object.shade_smooth()
    bev = o.modifiers.new("b", "BEVEL")
    bev.width, bev.segments, bev.limit_method = min(r * 0.25, 0.006), 2, "ANGLE"
    return link(o, parent)


def box(c, size, m, parent=None, q=None, bevel=0.008):
    bpy.ops.mesh.primitive_cube_add(size=1, location=c)
    o = bpy.context.active_object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if q is not None:
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = q
    o.data.materials.append(m)
    if bevel:
        bv = o.modifiers.new("b", "BEVEL")
        bv.width, bv.segments = bevel, 3
    return link(o, parent)


def tube_curve(points, r, m, parent=None, closed=False, kind="POLY"):
    cu = bpy.data.curves.new("c", "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new(kind)
    if kind == "POLY":
        sp.points.add(len(points) - 1)
        for p, v in zip(sp.points, points):
            p.co = (*v, 1)
    else:
        sp.bezier_points.add(len(points) - 1)
        for p, v in zip(sp.bezier_points, points):
            p.co = v
            p.handle_left_type = p.handle_right_type = "AUTO"
    sp.use_cyclic_u = closed
    cu.bevel_depth = r
    cu.bevel_resolution = 6
    o = bpy.data.objects.new("c", cu)
    col.objects.link(o)
    o.data.materials.append(m)
    if parent is not None:
        o.parent = parent
    return o


# ======================= dish (local frame: axis +Z, vertex at origin) =======================
D, FD = 2.40, 0.40
R, F = D / 2, D * FD
zf = lambda r: r * r / (4 * F)
dish = bpy.data.objects.new("dish", None)
col.objects.link(dish)

# reflector: paraboloid with a rolled rim, solidified
bm = bmesh.new()
NR, NT = 48, 192
rings = []
for i in range(1, NR + 1):
    r = R * (i / NR)
    rings.append([bm.verts.new((r * math.cos(2 * math.pi * j / NT), r * math.sin(2 * math.pi * j / NT), zf(r)))
                  for j in range(NT)])
c0 = bm.verts.new((0, 0, 0))
for j in range(NT):
    bm.faces.new((c0, rings[0][j], rings[0][(j + 1) % NT]))
for i in range(NR - 1):
    for j in range(NT):
        bm.faces.new((rings[i][j], rings[i][(j + 1) % NT], rings[i + 1][(j + 1) % NT], rings[i + 1][j]))
me = bpy.data.meshes.new("refl")
bm.to_mesh(me)
bm.free()
refl = bpy.data.objects.new("reflector", me)
col.objects.link(refl)
refl.data.materials.append(M_REFL)
smooth(refl)
s = refl.modifiers.new("s", "SOLIDIFY")
s.thickness, s.offset = 0.004, -1
refl.parent = dish
# UV-free radial anisotropy: tangent around the axis
nt = M_REFL.node_tree
tg = nt.nodes.new("ShaderNodeTangent")
tg.direction_type = "RADIAL"
tg.axis = "Z"
nt.links.new(tg.outputs["Tangent"], nt.nodes["Principled BSDF"].inputs["Tangent"])
# subtle spinning rings in roughness
tc = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(tc.outputs["Object"], sep.inputs[0])
ln = nt.nodes.new("ShaderNodeVectorMath")
ln.operation = "LENGTH"
cmb = nt.nodes.new("ShaderNodeCombineXYZ")
nt.links.new(sep.outputs["X"], cmb.inputs["X"])
nt.links.new(sep.outputs["Y"], cmb.inputs["Y"])
nt.links.new(cmb.outputs[0], ln.inputs[0])
wave = nt.nodes.new("ShaderNodeTexWave")
wave.wave_type = "RINGS"
wave.inputs["Scale"].default_value = 0.0
mr = nt.nodes.new("ShaderNodeMath")
mr.operation = "SINE"
mm = nt.nodes.new("ShaderNodeMath")
mm.operation = "MULTIPLY"
mm.inputs[1].default_value = 420.0
nt.links.new(ln.outputs["Value"], mm.inputs[0])
nt.links.new(mm.outputs[0], mr.inputs[0])
mr2 = nt.nodes.new("ShaderNodeMapRange")
mr2.inputs["From Min"].default_value = -1
mr2.inputs["To Min"].default_value = 0.22
mr2.inputs["To Max"].default_value = 0.27
nt.links.new(mr.outputs[0], mr2.inputs["Value"])
nt.links.new(mr2.outputs["Result"], nt.nodes["Principled BSDF"].inputs["Roughness"])

# rolled rim
rim_pts = [Vector((R * math.cos(2 * math.pi * j / 256), R * math.sin(2 * math.pi * j / 256), zf(R))) for j in range(256)]
tube_curve(rim_pts, 0.014, M_REFL, dish, closed=True)

# rear structure: hub, 16 radial ribs (box section) and two ring trusses
hub_z = -0.05
cyl((0, 0, hub_z - 0.16), (0, 0, 0.0), 0.16, M_TUBE, dish)
cyl((0, 0, hub_z - 0.20), (0, 0, hub_z - 0.16), 0.20, M_ANOD, dish)
for k in range(16):
    t = 2 * math.pi * k / 16 + math.pi / 16
    u = Vector((math.cos(t), math.sin(t), 0))
    pts = []
    for i in range(13):
        r = 0.14 + (R - 0.16) * i / 12
        depth = 0.075 * (1 - 0.55 * i / 12)
        pts.append(u * r + Vector((0, 0, zf(r) - 0.004 - depth / 2)))
    rib = tube_curve(pts, 1.0, M_TUBE, dish)
    rib.data.bevel_mode = "PROFILE"
    rib.data.bevel_depth = 0.0
    rib.data.extrude = 0.0
    rib.data.bevel_mode = "ROUND"
    rib.data.bevel_depth = 0.016
for rr in (0.55, 1.0):
    pts = [Vector((rr * math.cos(2 * math.pi * j / 128), rr * math.sin(2 * math.pi * j / 128), zf(rr) - 0.06))
           for j in range(128)]
    tube_curve(pts, 0.012, M_TUBE, dish, closed=True)
# diagonal braces between the rings
for k in range(16):
    t0 = 2 * math.pi * k / 16 + math.pi / 16
    t1 = t0 + 2 * math.pi / 16
    a = Vector((0.55 * math.cos(t0), 0.55 * math.sin(t0), zf(0.55) - 0.06))
    b = Vector((1.0 * math.cos(t1), 1.0 * math.sin(t1), zf(1.0) - 0.06))
    cyl(a, b, 0.008, M_TUBE, dish, 16)

# quadripod to the focus and the feed
feed_ring_z = F - 0.02
for k in range(4):
    t = math.pi / 4 + k * math.pi / 2
    a = Vector((0.985 * R * math.cos(t), 0.985 * R * math.sin(t), zf(0.985 * R) + 0.01))
    b = Vector((0.075 * math.cos(t), 0.075 * math.sin(t), feed_ring_z + 0.20))
    cyl(a, b, 0.017, M_TUBE, dish, 24)
    box(a + Vector((0, 0, 0.012)), (0.05, 0.05, 0.03), M_ANOD, dish, Vector(a.xy.to_3d()).to_track_quat("Z", "Y"), 0.006)
# feed box (transverter/LNA) behind the horn, horn looking down at the reflector (−Z)
box((0, 0, F + 0.33), (0.20, 0.20, 0.22), M_FEEDBOX, dish, bevel=0.012)
box((0, 0, F + 0.452), (0.21, 0.21, 0.02), M_ANOD, dish, bevel=0.006)
for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
    cyl((sx * 0.085, sy * 0.085, F + 0.46), (sx * 0.085, sy * 0.085, F + 0.468), 0.006, M_BRASS, dish, 12)
box((0.101, 0.0, F + 0.36), (0.004, 0.08, 0.025), mat("lbl", (0.6, 0.05, 0.03), 0, 0.4), dish, bevel=0)
box((0.102, 0.05, F + 0.40), (0.004, 0.008, 0.008), M_LED, dish, bevel=0)
cyl((0, 0, F + 0.215), (0, 0, F + 0.22), 0.10, M_ANOD, dish)          # clamp ring
cyl((0, 0, F + 0.10), (0, 0, F + 0.22), 0.030, M_GOLD, dish)          # waveguide section
# W2IMU-style dual-mode horn: small throat, step, wide aperture; open towards the dish
cyl((0, 0, F + 0.03), (0, 0, F + 0.10), 0.040, M_GOLD, dish, 64)
bpy.ops.mesh.primitive_cone_add(vertices=64, radius1=0.072, radius2=0.040, depth=0.04, location=(0, 0, F + 0.01),
                                end_fill_type="NOTHING")
cone = bpy.context.active_object
cone.data.materials.append(M_GOLD)
cone.modifiers.new("s", "SOLIDIFY").thickness = 0.003
bpy.ops.object.shade_smooth()
link(cone, dish)
cyl((0, 0, F - 0.09), (0, 0, F - 0.01), 0.072, M_GOLD, dish, 64, cap=False).modifiers.new("s", "SOLIDIFY").thickness = 0.004
tube_curve([Vector((0, 0, F - 0.09)) + Vector((0.072 * math.cos(a), 0.072 * math.sin(a), 0))
            for a in [2 * math.pi * j / 96 for j in range(96)]], 0.004, M_GOLD, dish, closed=True)
# hard-line cable along one strut
t = math.pi / 4
p0 = Vector((0.0, 0.11, F + 0.30))
p1 = Vector((0.6 * math.cos(t) * 0.5, 0.6 * math.sin(t), (F + zf(R)) / 2 + 0.05))
p2 = Vector((0.98 * R * math.cos(t), 0.98 * R * math.sin(t), zf(R) - 0.05))
p3 = Vector((0.5 * math.cos(t), 0.5 * math.sin(t), -0.12))
tube_curve([p0, p1, p2, p3], 0.008, M_CABLE, dish, kind="BEZIER")

# ======================= mount and pole (world) =======================
POLE_TOP = Vector((0, 0, E("PH", 3.0)))
HEAD = POLE_TOP + Vector((0, 0, 0.42))                          # elevation axis
os_back = 0.42                                                 # distance from elevation axis to dish vertex
CAM = Vector([float(v) for v in os.environ.get("CAM", "-3.6,-4.6,2.4").split(",")])
LOOK = Vector([float(v) for v in os.environ.get("LOOK", "0.6,1.0,4.3").split(",")])
LENS = E("LENS", 30)
CQ = (LOOK - CAM).to_track_quat("-Z", "Y")
MU, MV = E("MU", 0.74), E("MV", 0.74)
ray = (CQ @ Vector(((MU - 0.5) * 36 / LENS, (MV - 0.5) * 36 * H / W / LENS, -1))).normalized()
MOON_DIST = E("MD", 120)
moon_pos = CAM + ray * MOON_DIST
beam = (moon_pos - HEAD).normalized()
ELEV, AZ = math.asin(beam.z), math.atan2(beam.x, beam.y)
yawq = Quaternion((0, 0, 1), -AZ)
side = yawq @ Vector((1, 0, 0))

cyl((0, 0, -2.0), POLE_TOP - Vector((0, 0, 0.02)), 0.0635, M_GALV)                 # 127 mm pole
cyl(POLE_TOP - Vector((0, 0, 0.30)), POLE_TOP - Vector((0, 0, 0.24)), 0.085, M_GALV)  # clamp collar
for k in range(4):
    a = 2 * math.pi * k / 4 + 0.3
    cyl(POLE_TOP - Vector((0, 0, 0.27)) + Vector((0.09 * math.cos(a), 0.09 * math.sin(a), 0)),
        POLE_TOP - Vector((0, 0, 0.27)) + Vector((0.115 * math.cos(a), 0.115 * math.sin(a), 0)), 0.012, M_BRASS, None, 12)
# azimuth slew drive
cyl(POLE_TOP - Vector((0, 0, 0.02)), POLE_TOP + Vector((0, 0, 0.13)), 0.20, M_ANOD)
cyl(POLE_TOP + Vector((0, 0, 0.13)), POLE_TOP + Vector((0, 0, 0.145)), 0.205, M_GOLD)
mot = box(POLE_TOP + yawq @ Vector((0.0, -0.26, 0.06)), (0.13, 0.16, 0.13), M_ANOD, None, yawq, 0.012)
cyl(POLE_TOP + yawq @ Vector((0.0, -0.34, 0.06)), POLE_TOP + yawq @ Vector((0.0, -0.46, 0.06)), 0.05, M_ANOD)
# yoke
for sx in (-1, 1):
    base = POLE_TOP + Vector((0, 0, 0.145)) + side * (sx * 0.17)
    box(base + Vector((0, 0, 0.14)), (0.03, 0.26, 0.30), M_ANOD, None, yawq, 0.01)
# elevation slew drive on the side
cyl(HEAD - side * 0.23, HEAD + side * 0.23, 0.13, M_ANOD)
cyl(HEAD + side * 0.23, HEAD + side * 0.25, 0.135, M_GOLD)
cyl(HEAD - side * 0.25, HEAD - side * 0.23, 0.135, M_GOLD)
box(HEAD + side * 0.36 + Vector((0, 0, -0.03)), (0.12, 0.14, 0.12), M_ANOD, None, yawq, 0.012)   # el motor

# dish frame: aim
aim = bpy.data.objects.new("aim", None)
col.objects.link(aim)
aim.location = HEAD
aim.rotation_mode = "QUATERNION"
aim.rotation_quaternion = beam.to_track_quat("Z", "Y")
dish.parent = aim
dish.location = (0, 0, os_back - 0.20 + 0.20)
# elevation arms from the axis to the dish hub (in the aim frame)
for sx in (-1, 1):
    a_ = box((0, 0, 0), (0.03, 0.30, 0.45), M_ANOD, None, None, 0.01)
    a_.parent = aim
    a_.location = (sx * 0.17, 0, 0.12)
# counterweight arm below
cw = cyl((0, 0, 0), (0, 0, 0.01), 0.01, M_ANOD)
cw.parent = aim
cw.location = (0, 0, 0)
arm = box((0, 0, 0), (0.06, 0.06, 0.70), M_GALV, None, None, 0.006)
arm.parent = aim
arm.location = (0, -0.0, -0.40)
cwt = box((0, 0, 0), (0.26, 0.18, 0.16), M_ANOD, None, None, 0.02)
cwt.parent = aim
cwt.location = (0, 0, -0.78)
# rear housing on the hub
hb = box((0, 0, 0), (0.40, 0.40, 0.08), M_ANOD, None, None, 0.012)
hb.parent = aim
hb.location = (0, 0, os_back - 0.30)

# ======================= Moon =======================
MOON_R = E("MR", 15)
bpy.ops.mesh.primitive_plane_add(size=2 * MOON_R, location=moon_pos)
moon = bpy.context.active_object
mm_ = bpy.data.materials.new("moon")
mm_.use_nodes = True
mm_.blend_method = "BLEND" if hasattr(mm_, "blend_method") else None
n = mm_.node_tree
n.nodes.clear()
tx = n.nodes.new("ShaderNodeTexImage")
tx.image = bpy.data.images.load(os.environ.get("MOON_DISC", "/tmp/moondisc.png"))
tx.extension = "CLIP"
em = n.nodes.new("ShaderNodeEmission")
em.inputs["Strength"].default_value = E("MOONE", 2.2)
n.links.new(tx.outputs["Color"], em.inputs["Color"])
tr = n.nodes.new("ShaderNodeBsdfTransparent")
mix = n.nodes.new("ShaderNodeMixShader")
n.links.new(tx.outputs["Alpha"], mix.inputs[0])
n.links.new(tr.outputs[0], mix.inputs[1])
n.links.new(em.outputs[0], mix.inputs[2])
o_ = n.nodes.new("ShaderNodeOutputMaterial")
n.links.new(mix.outputs[0], o_.inputs[0])
moon.data.materials.append(mm_)
moon.visible_shadow = False
moon.visible_diffuse = False
moon.visible_glossy = False
# face the near side to the camera (set after camera)

# ======================= world: deep night gradient =======================
w = bpy.data.worlds.new("w")
sc.world = w
w.use_nodes = True
n = w.node_tree
n.nodes.clear()
tc = n.nodes.new("ShaderNodeTexCoord")
sp_ = n.nodes.new("ShaderNodeSeparateXYZ")
n.links.new(tc.outputs["Generated"], sp_.inputs[0])
ramp = n.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.45
ramp.color_ramp.elements[0].color = (0.010, 0.010, 0.014, 1)
ramp.color_ramp.elements[1].position = 0.9
ramp.color_ramp.elements[1].color = (0.002, 0.0025, 0.005, 1)
n.links.new(sp_.outputs["Z"], ramp.inputs[0])
bg = n.nodes.new("ShaderNodeBackground")
n.links.new(ramp.outputs[0], bg.inputs[0])
bg.inputs[1].default_value = 1.0
wo = n.nodes.new("ShaderNodeOutputWorld")
n.links.new(bg.outputs[0], wo.inputs[0])


# ======================= lights =======================
def light(name, kind, loc, energy, color, size, target):
    ld = bpy.data.lights.new(name, kind)
    ld.energy, ld.color = energy, color
    if kind == "AREA":
        ld.shape, ld.size, ld.size_y = "RECTANGLE", size[0], size[1]
    elif kind == "SUN":
        ld.angle = math.radians(size[0])
    o = bpy.data.objects.new(name, ld)
    col.objects.link(o)
    o.location = loc
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y")
    return o


dc = HEAD + beam * 0.8
light("moon_back", "SUN", moon_pos, E("SUNE", 3.5), (1.0, 0.93, 0.82), (2.0,), HEAD)              # backlight from the Moon
light("key_gold", "AREA", HEAD + Vector((-3.2, -2.4, 0.4)), E("KE", 420), (1.0, 0.72, 0.38), (3.0, 1.2), dc)
light("rim_gold", "AREA", HEAD + Vector((3.0, 1.5, -1.0)), E("RE", 600), (1.0, 0.66, 0.30), (1.0, 3.0), dc)
light("top_soft", "AREA", HEAD + Vector((0.5, -1.0, 4.0)), E("TE", 300), (0.85, 0.90, 1.0), (4.0, 4.0), dc)
light("fill_blue", "AREA", HEAD + Vector((-1.0, -6.0, 1.5)), E("FE", 90), (0.55, 0.65, 1.0), (5.0, 3.0), dc)

# ======================= camera =======================
cd = bpy.data.cameras.new("cam")
cd.lens = LENS
cd.sensor_fit = "HORIZONTAL"
cd.dof.use_dof = True
cd.dof.focus_distance = (HEAD + beam * 0.6 - CAM).length
cd.dof.aperture_fstop = E("FSTOP", 5.6)
cam = bpy.data.objects.new("cam", cd)
col.objects.link(cam)
cam.location = CAM
cam.rotation_mode = "QUATERNION"
cam.rotation_quaternion = (LOOK - CAM).to_track_quat("-Z", "Y")
sc.camera = cam
# near side of the Moon towards the camera: texture longitude 0 (map centre) faces the camera
moon.rotation_mode = "QUATERNION"
moon.rotation_quaternion = CQ                       # billboard parallel to the image plane, north up

from bpy_extras.object_utils import world_to_camera_view
bpy.context.view_layer.update()
for nm, v in (("head", HEAD), ("moon", moon_pos), ("poletop", POLE_TOP), ("focus", aim.matrix_world @ (dish.matrix_basis @ Vector((0, 0, F))))):
    print("PROJ", nm, tuple(round(c, 3) for c in world_to_camera_view(sc, cam, v)))
edge = world_to_camera_view(sc, cam, moon_pos + cam.matrix_world.to_3x3() @ Vector((MOON_R, 0, 0)))
print("MOONRAD", round(edge.x - world_to_camera_view(sc, cam, moon_pos).x, 3))
if os.environ.get("NORENDER"):
    raise SystemExit

sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = True
sc.cycles.max_bounces = 8
sc.render.resolution_x, sc.render.resolution_y = W, H
sc.render.film_transparent = False
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = os.environ.get("LOOKFX", "AgX - High Contrast")
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_depth = "16"
sc.render.filepath = OUT
bpy.ops.render.render(write_still=True)
print("written", OUT)
