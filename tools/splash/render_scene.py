"""EMELab splash hero: 2.4 m offset dish on a pole, pointing at the Moon. Run with the bpy venv."""
import math, sys
import bpy, bmesh
from mathutils import Vector, Matrix

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/hero.png"
W, H = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (960, 540)
SAMPLES = int(sys.argv[4]) if len(sys.argv) > 4 else 32
MOON_TEX = str(__import__("pathlib").Path(__file__).resolve().parents[2] / "emelab" / "data" / "moon_albedo_2k.jpg")

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
col = sc.collection


def mat(name, color, metal=0.0, rough=0.5, emit=None, estr=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = estr
    return m


M_DISH = mat("dish", (0.62, 0.62, 0.61), 0.0, 0.30, coat=0.5)
M_STEEL = mat("steel", (0.66, 0.67, 0.70), 0.75, 0.35)
M_DARK = mat("dark", (0.10, 0.10, 0.11), 0.3, 0.45)
M_ALU = mat("alu", (0.78, 0.79, 0.81), 0.55, 0.38)
M_GOLD = mat("gold", (1.0, 0.72, 0.30), 1.0, 0.18)
M_RACK = mat("rack", (0.70, 0.71, 0.72), 0.3, 0.45)
M_RED = mat("red", (0.55, 0.05, 0.04), 0.0, 0.5)
M_CABLE = mat("cable", (0.02, 0.02, 0.02), 0.0, 0.6)
M_LED = mat("led", (0.1, 1.0, 0.2), 0.0, 0.5, emit=(0.1, 1.0, 0.25), estr=8)


def obj_from_bm(name, bm, m, parent=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    col.objects.link(o)
    o.data.materials.append(m)
    if parent:
        o.parent = parent
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def cyl(name, a, b, r, m, parent=None, verts=32):
    a, b = Vector(a), Vector(b)
    d = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=d.length, location=(a + b) / 2)
    o = bpy.context.active_object
    o.name = name
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("Z", "Y")
    o.data.materials.append(m)
    bpy.ops.object.shade_smooth()
    if parent:
        mw = o.matrix_world.copy()
        o.parent = parent
        o.matrix_world = mw
    return o


def box(name, loc, size, m, parent=None, rot=None, bevel=0.01):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    if rot:
        o.rotation_euler = rot
    o.data.materials.append(m)
    if bevel:
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        mod = o.modifiers.new("bev", "BEVEL")
        mod.width = bevel
        mod.segments = 3
    if parent:
        mw = o.matrix_world.copy()
        o.parent = parent
        o.matrix_world = mw
    return o


# ---------------- dish in local frame (axis +Z, focus at origin-ish) ----------------
F = 1.45
A, B, YC = 1.20, 1.32, 1.50          # aperture semi-axes and centre offset (offset geometry)
rig = bpy.data.objects.new("rig", None)
col.objects.link(rig)

bm = bmesh.new()
NR, NT = 40, 128
grid = []
for i in range(NR + 1):
    r = i / NR
    row = []
    for j in range(NT):
        t = 2 * math.pi * j / NT
        x = A * r * math.cos(t)
        y = YC + B * r * math.sin(t)
        z = (x * x + y * y) / (4 * F)
        row.append(bm.verts.new((x, y, z)))
    grid.append(row)
for i in range(NR):
    for j in range(NT):
        a, b2 = grid[i][j], grid[i][(j + 1) % NT]
        c, d = grid[i + 1][(j + 1) % NT], grid[i + 1][j]
        if i == 0:
            continue
        bm.faces.new((a, b2, c, d))
centre = bm.verts.new((0, YC, YC * YC / (4 * F)))
for j in range(NT):
    bm.faces.new((centre, grid[1][j], grid[1][(j + 1) % NT]))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
dish = obj_from_bm("dish", bm, M_DISH, rig)
_nt = M_DISH.node_tree
_nz = _nt.nodes.new("ShaderNodeTexNoise"); _nz.inputs["Scale"].default_value = 3.0; _nz.inputs["Detail"].default_value = 6
_mx = _nt.nodes.new("ShaderNodeMix"); _mx.data_type = "RGBA"
_mx.inputs["A"].default_value = (0.66, 0.67, 0.68, 1); _mx.inputs["B"].default_value = (0.80, 0.80, 0.80, 1)
_nt.links.new(_nz.outputs["Fac"], _mx.inputs["Factor"])
_nt.links.new(_mx.outputs["Result"], _nt.nodes["Principled BSDF"].inputs["Base Color"])
sol = dish.modifiers.new("sol", "SOLIDIFY")
sol.thickness = 0.03
sol.offset = -1
dish.modifiers.new("sub", "SUBSURF").levels = 1

# rim lip
rim_pts = []
for j in range(NT + 1):
    t = 2 * math.pi * j / NT
    x, y = A * math.cos(t), YC + B * math.sin(t)
    rim_pts.append(Vector((x, y, (x * x + y * y) / (4 * F))))
cu = bpy.data.curves.new("rim", "CURVE")
cu.dimensions = "3D"
sp = cu.splines.new("POLY")
sp.points.add(len(rim_pts) - 1)
for p, v in zip(sp.points, rim_pts):
    p.co = (*v, 1)
cu.bevel_depth = 0.022
cu.bevel_resolution = 4
rim = bpy.data.objects.new("rim", cu)
col.objects.link(rim)
rim.data.materials.append(M_DISH)
rim.parent = rig


def surf(x, y):
    return Vector((x, y, (x * x + y * y) / (4 * F)))


# seam between the two moulded sections
cu2 = bpy.data.curves.new("seam", "CURVE")
cu2.dimensions = "3D"
sp2 = cu2.splines.new("POLY")
xs = [(-A + 2 * A * k / 60) * 0.999 for k in range(61)]
sp2.points.add(len(xs) - 1)
for p_, x_ in zip(sp2.points, xs):
    p_.co = (*(surf(x_, YC) + Vector((0, 0, 0.004))), 1)
cu2.bevel_depth = 0.006
seam = bpy.data.objects.new("seam", cu2)
col.objects.link(seam)
seam.data.materials.append(mat("seamm", (0.35, 0.35, 0.34), 0, 0.5))
seam.parent = rig

# rear ribs (moulded): radial ridges on the back
for k in range(6):
    t = math.pi / 6 + k * math.pi / 3
    pts = [surf(A * r * math.cos(t), YC + B * r * math.sin(t)) - Vector((0, 0, 0.06)) for r in (0.15, 0.55, 0.92)]
    for p0, p1 in zip(pts, pts[1:]):
        cyl("rib", p0, p1, 0.025, M_DISH, rig, 12)

# rear mount frame (stainless) behind the dish centre
back = surf(0, YC) - Vector((0, 0, 0.10))
box("backplate", back - Vector((0, 0, 0.06)), (0.55, 0.70, 0.04), M_STEEL, rig)
for sx in (-0.33, 0.33):
    box("bracket", back + Vector((sx, 0, -0.18)), (0.025, 0.42, 0.30), M_STEEL, rig)

# feed support arm from the lower rim to the focus + two side struts
low = surf(0, YC - B) + Vector((0, 0.02, -0.02))
focus = Vector((0, 0, F))
feed_dir = (surf(0, YC) - focus).normalized()            # horn looks at the reflector centre
plate_c = focus - feed_dir * 0.50
cyl("arm", low, plate_c + Vector((0, 0.05, 0)), 0.035, M_STEEL, rig, 24)
for sx in (-1, 1):
    side = surf(sx * A * 0.92, YC - B * 0.38) - Vector((0, 0, 0.01))
    cyl("strut", side, plate_c + Vector((sx * 0.16, 0.02, 0.02)), 0.018, M_STEEL, rig, 16)

# setup plate (5 mm aluminium) with TWT, box, waveguide and W2IMU horn
q = feed_dir.to_track_quat("Z", "Y")
R = q.to_matrix().to_4x4()


def local(v):
    return plate_c + (R @ Vector(v).to_4d()).to_3d()


fr = rig  # all parts parented to rig, oriented with R
def pbox(name, c, s, m, bevel=0.006):
    o = box(name, local(c), s, m, None, None, bevel)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = q
    o.parent = rig
    return o


pbox("plate", (0, 0, -0.075), (0.63, 0.51, 0.018), M_ALU, 0.003)
pbox("twt", (0, -0.12, -0.21), (0.54, 0.165, 0.225), M_DARK)
for k in range(9):
    pbox("fin", (-0.16 + k * 0.04, -0.08, -0.235), (0.009, 0.15, 0.075), M_ALU, 0)
pbox("trv", (0.06, 0.15, -0.18), (0.39, 0.18, 0.195), M_ALU)
pbox("label", (0.06, 0.2475, -0.18), (0.18, 0.003, 0.045), M_RED, 0)
led = pbox("led", (0.225, 0.249, -0.135), (0.012, 0.0045, 0.012), M_LED, 0)
pbox("wgsw", (-0.18, 0.135, -0.09), (0.105, 0.105, 0.09), M_GOLD)
# W2IMU horn: stepped cylinders, gold
h0 = local((0, 0, -0.06))
cyl("horn_wg", h0, local((0, 0, 0.09)), 0.033, M_GOLD, rig)
cyl("horn_a", local((0, 0, 0.09)), local((0, 0, 0.24)), 0.048, M_GOLD, rig)
bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.048, radius2=0.083, depth=0.15, location=local((0, 0, 0.315)))
cone = bpy.context.active_object
cone.rotation_mode = "QUATERNION"
cone.rotation_quaternion = q
cone.data.materials.append(M_GOLD)
cone.modifiers.new("s", "SOLIDIFY").thickness = 0.004
bpy.ops.object.shade_smooth()
cone.parent = rig
cyl("horn_b", local((0, 0, 0.39)), local((0, 0, 0.54)), 0.083, M_GOLD, rig)

# cables from the plate down the arm
cab = bpy.data.curves.new("cab", "CURVE")
cab.dimensions = "3D"
for off in (0.03, -0.03):
    s = cab.splines.new("BEZIER")
    s.bezier_points.add(2)
    pts = [plate_c + Vector((off, 0.06, -0.10)), (plate_c + low) / 2 + Vector((off, 0.08, -0.05)), low + Vector((off, 0.05, -0.05))]
    for bp, p in zip(s.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
cab.bevel_depth = 0.009
cabo = bpy.data.objects.new("cables", cab)
col.objects.link(cabo)
cabo.data.materials.append(M_CABLE)
cabo.parent = rig

# ---------------- camera params & Moon placement ----------------
import os
CAM = Vector([float(v) for v in (sys.argv[5].split(",") if len(sys.argv) > 5 else "2,-10,1".split(","))])
LOOK = Vector([float(v) for v in (sys.argv[6].split(",") if len(sys.argv) > 6 else "2,0,3.5".split(","))])
LENS = float(sys.argv[7]) if len(sys.argv) > 7 else 28
MU, MV = float(os.environ.get("MU", 0.80)), float(os.environ.get("MV", 0.80))
CQ = (LOOK - CAM).to_track_quat("-Z", "Y")
ray = CQ @ Vector(((MU - 0.5) * 36 / LENS, (MV - 0.5) * 36 * H / W / LENS, -1)).normalized()
POLE_TOP = Vector((0, 0, float(os.environ.get("PH", 3.2))))
AIM_LOC = POLE_TOP + Vector((0, 0, 0.30))
ELEV = math.radians(float(os.environ.get("ELEV", 30)))
def proj(v):
    c = CQ.inverted() @ (v - CAM)
    return Vector((c.x / -c.z, c.y / -c.z))
msc = Vector(((MU - 0.5) * 36 / LENS, (MV - 0.5) * 36 * H / W / LENS))
p0 = proj(AIM_LOC)
want = (msc - p0).normalized()
tocam = (CAM - AIM_LOC).normalized()
best = None
for k in range(720):
    az = math.radians(k / 2)
    b = Vector((math.cos(ELEV) * math.sin(az), math.cos(ELEV) * math.cos(az), math.sin(ELEV)))
    if b.dot(tocam) < float(os.environ.get("FACE", 0.25)):
        continue
    d = (proj(AIM_LOC + b * 0.5) - p0).normalized()
    err = 1 - d.dot(want)
    if best is None or err < best[0]:
        best = (err, b)
print("AIMERR", best[0])
beam = best[1]
MOON_D = 60.0
moon_pos = CAM + ray * MOON_D
EL = math.asin(beam.z)
# ---------------- aim, mount, pole ----------------
pivot_local = back + Vector((0, 0, -0.40))
_unused_AZ, _unused_EL = math.radians(float(__import__("os").environ.get("AZ", 68))), math.radians(float(__import__("os").environ.get("EL", 32)))
aim = bpy.data.objects.new("aim", None)
col.objects.link(aim)
aim.location = POLE_TOP + Vector((0, 0, 0.30))
aim.rotation_mode = "QUATERNION"
aim.rotation_quaternion = beam.to_track_quat("Z", "Y")
rig.parent = aim
rig.location = -pivot_local

# elevation side plates + slew drive on the pole
yaw = Matrix.Rotation(math.atan2(-beam.x, beam.y), 4, "Z")
def wloc(v):
    return POLE_TOP + (yaw @ Vector(v).to_4d()).to_3d()
sd = cyl("slew_az", wloc((0, 0, -0.02)), wloc((0, 0, 0.12)), 0.17, M_DARK)
el = cyl("slew_el", wloc((-0.17, 0, 0.30)), wloc((0.17, 0, 0.30)), 0.15, M_DARK)
cyl("el_cap", wloc((-0.20, 0, 0.30)), wloc((-0.17, 0, 0.30)), 0.10, M_STEEL)
box("gasket", wloc((0, 0, 0.13)), (0.30, 0.30, 0.03), M_RED, bevel=0.01)
box("baseplate", wloc((0, 0, -0.04)), (0.40, 0.40, 0.02), M_STEEL, bevel=0.004)
for sx in (-0.21, 0.21):
    o = box("sideplate", wloc((sx, 0.0, 0.30)), (0.012, 0.30, 0.10), M_STEEL, bevel=0.003)
    o.rotation_euler = (math.radians(-90) + EL, 0, math.atan2(-beam.x, beam.y))
# pole and Rittal cabinet
cyl("pole", (0, 0, -0.5), POLE_TOP + Vector((0, 0, -0.04)), 0.057, M_STEEL)
cyl("collar", (0, 0, 1.75), (0, 0, 1.80), 0.07, M_STEEL)
box("rittal", (0.0, -0.20, 0.55), (0.40, 0.21, 0.50), M_RACK, bevel=0.012)
box("rittal_door", (0.0, -0.31, 0.55), (0.36, 0.01, 0.46), M_RACK, bevel=0.005)
box("rittal_lock", (0.14, -0.318, 0.58), (0.015, 0.01, 0.05), M_DARK, bevel=0)
box("concrete", (0, 0, -0.10), (1.1, 1.1, 0.2), mat("conc", (0.18, 0.18, 0.18), 0, 0.9), bevel=0.02)

# ---------------- ground ----------------
bpy.ops.mesh.primitive_plane_add(size=600, location=(0, 0, -0.2))
g = bpy.context.active_object
gm = bpy.data.materials.new("ground")
gm.use_nodes = True
gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0, 0, 0, 1)
gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
gm.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.0
g.data.materials.append(gm)

# ---------------- Moon ----------------
bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.0, location=moon_pos)
moon = bpy.context.active_object
bpy.ops.object.shade_smooth()
mm = bpy.data.materials.new("moon")
mm.use_nodes = True
nt = mm.node_tree
nt.nodes.clear()
tex = nt.nodes.new("ShaderNodeTexImage")
tex.image = bpy.data.images.load(MOON_TEX)
em = nt.nodes.new("ShaderNodeEmission")
em.inputs["Strength"].default_value = 3.2
mixc = nt.nodes.new("ShaderNodeMix")
mixc.data_type = "RGBA"
mixc.blend_type = "MULTIPLY"
mixc.inputs["Factor"].default_value = 1.0
mixc.inputs["B"].default_value = (1.0, 0.93, 0.80, 1)
out = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(tex.outputs["Color"], mixc.inputs["A"])
nt.links.new(mixc.outputs["Result"], em.inputs["Color"])
nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
moon.data.materials.append(mm)
moon.rotation_euler = (0, 0, math.radians(200))
moon.visible_shadow = False
moon.hide_render = True

# ---------------- lights ----------------
def light(name, kind, loc, energy, color, size=1.0, target=None):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    if kind == "AREA":
        ld.size = size
    elif kind == "SUN":
        ld.angle = math.radians(size)
    o = bpy.data.objects.new(name, ld)
    col.objects.link(o)
    o.location = loc
    if target is not None:
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y")
    return o

light("moonlight", "SUN", AIM_LOC + beam * 50, float(os.environ.get("SUNE", 5)), (0.80, 0.86, 1.0), 1.0, aim.location)
light("goldrim", "AREA", (-4.0, 5.0, 4.0), float(os.environ.get("RE", 1600)), (1.0, 0.70, 0.32), 4.0, aim.location)
light("key", "AREA", (float(os.environ.get("KX", 3.5)), -3.5, 0.6), float(os.environ.get("KE", 500)), (1.0, 0.74, 0.40), 2.5, aim.location)
light("fill", "AREA", (-3.0, -7.0, 3.0), float(os.environ.get("FE", 120)), (0.45, 0.55, 0.85), 6.0, aim.location)

# ---------------- world: night sky + stars ----------------
w = bpy.data.worlds.new("sky")
sc.world = w
w.use_nodes = True
nt = w.node_tree
nt.nodes.clear()
tc = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(tc.outputs["Generated"], sep.inputs[0])
ramp = nt.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.5
ramp.color_ramp.elements.new(0.56).color = (0.004, 0.005, 0.011, 1)
ramp.color_ramp.elements[0].color = (0.012, 0.015, 0.028, 1)
ramp.color_ramp.elements[1].position = 0.85
ramp.color_ramp.elements[1].color = (0.0005, 0.0008, 0.002, 1)
nt.links.new(sep.outputs["Z"], ramp.inputs[0])
vor = nt.nodes.new("ShaderNodeTexVoronoi")
vor.feature = "DISTANCE_TO_EDGE" if False else "F1"
vor.inputs["Scale"].default_value = 420
nt.links.new(tc.outputs["Generated"], vor.inputs["Vector"])
st = nt.nodes.new("ShaderNodeMath")
st.operation = "LESS_THAN"
st.inputs[1].default_value = 0.035
nt.links.new(vor.outputs["Distance"], st.inputs[0])
stc = nt.nodes.new("ShaderNodeMath")
stc.operation = "MULTIPLY"
stc.inputs[1].default_value = 0.35
nt.links.new(st.outputs[0], stc.inputs[0])
add = nt.nodes.new("ShaderNodeMix")
add.data_type = "RGBA"
add.blend_type = "ADD"
add.inputs["Factor"].default_value = 1.0
nt.links.new(ramp.outputs["Color"], add.inputs["A"])
nt.links.new(stc.outputs[0], add.inputs["B"])
bg = nt.nodes.new("ShaderNodeBackground")
nt.links.new(add.outputs["Result"], bg.inputs["Color"])
wo = nt.nodes.new("ShaderNodeOutputWorld")
nt.links.new(bg.outputs[0], wo.inputs[0])

# ---------------- camera ----------------
cd = bpy.data.cameras.new("cam")
cd.lens = LENS
cd.sensor_fit = "HORIZONTAL"
cam = bpy.data.objects.new("cam", cd)
col.objects.link(cam)
cam.location = CAM
cam.rotation_mode = "QUATERNION"
cam.rotation_quaternion = CQ
sc.camera = cam

# ---------------- render ----------------
from bpy_extras.object_utils import world_to_camera_view
bpy.context.view_layer.update()
for nm, v in (("poletop", POLE_TOP), ("moon", moon_pos), ("focus", aim.matrix_world @ rig.matrix_basis @ focus), ("base", Vector((0,0,0)))):
    print("PROJ", nm, tuple(round(c, 2) for c in world_to_camera_view(sc, cam, v)))
if __import__("os").environ.get("OPT"):
    import itertools
    tgt = {"base": (0.36, 0.30), "poletop": (0.37, 0.60), "moon": (0.80, 0.78)}
    pts = {"base": Vector((0, 0, 0)), "poletop": POLE_TOP, "moon": moon_pos}
    best = None
    for cx, cy, cz, lx, ly, lz, lens in itertools.product((-3, -1, 1, 3, 5), (-15, -12, -9), (0.6, 1.2, 2.0),
                                                         (-2, 1, 4, 7), (-6, -2, 2), (3, 5, 7, 10), (20, 24, 28, 35)):
        c, l = Vector((cx, cy, cz)), Vector((lx, ly, lz))
        cam.location = c
        cam.rotation_quaternion = (l - c).to_track_quat("-Z", "Y")
        cd.lens = lens
        bpy.context.view_layer.update()
        e = 0
        for k, v in pts.items():
            pr = world_to_camera_view(sc, cam, v)
            e += (pr.x - tgt[k][0]) ** 2 + (pr.y - tgt[k][1]) ** 2 + (0 if pr.z > 0 else 9)
        if best is None or e < best[0]:
            best = (e, cx, cy, cz, lx, ly, lz, lens)
    print("BEST", best)
    raise SystemExit
for o in col.objects:
    if os.environ.get("DBG") and o.type=="LIGHT": print("LDBG", o.name, o.data.type, o.data.energy, tuple(round(c,2) for c in (o.matrix_world.to_3x3() @ Vector((0,0,-1)))), o.hide_render)
    if os.environ.get("DBG") and o.name.split(".")[0] in ("plate","twt","trv","horn_b","arm","wgsw","fin"): print("DBG", o.name, tuple(round(c,2) for c in o.matrix_world.translation), o.parent.name if o.parent else None)
if __import__("os").environ.get("NORENDER"):
    raise SystemExit
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = W, H
sc.render.resolution_percentage = 100
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast"
sc.render.filepath = OUT
sc.render.image_settings.file_format = "PNG"
bpy.ops.render.render(write_still=True)
print("written", OUT)
