"""Build the B-94, a cutaway patrol ship, and write b94.blend, b94.glb and its renders.

    blender --background --factory-startup --python-exit-code 1 --python assets/build_b94.py
    (add `-- --draft <folder>` for quick renders of more views and no .blend or .glb)

Blender space: nose +X, up +Z, mirrored about y = 0. 1 unit = 100 px of the reference.
The side profile is traced from the drawing. A() and B() turn pixels of two 3x crops
of it (rear half and front half) into world (x, z); depth is invented.
"""
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
DRAFT = "--draft" in sys.argv
random.seed(94)
rng = np.random.default_rng(94)

scene = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
ship = bpy.data.collections.new("B-94")
rig = bpy.data.collections.new("Camera and lights")
scene.collection.children.link(ship)
scene.collection.children.link(rig)


def A(px, py):
    return ((190 + px / 3 - 823) / 100, (890 - 680 - py / 3) / 100)


def B(px, py):
    return A(px + 1830, py)


def polyA(*pts):
    return [A(*p) for p in pts]


def polyB(*pts):
    return [B(*p) for p in pts]


# ---------------------------------------------------------------- textures
TEX, PERIOD = 2048, 4.0  # one tile covers PERIOD units


def noise(sx, sy, n=TEX):
    """tileable gaussian noise, blurred by sx, sy pixels, scaled to unit variance"""
    fy, fx = np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n), indexing="ij")
    f = np.fft.fft2(rng.standard_normal((n, n)))
    f *= np.exp(-2 * np.pi**2 * ((fx * sx) ** 2 + (fy * sy) ** 2))
    a = np.fft.ifft2(f).real
    return (a - a.mean()) / a.std()


def image(name, arr, data=False):
    im = bpy.data.images.new(name, TEX, TEX, alpha=False)
    if data:
        im.colorspace_settings.name = "Non-Color"
    px = np.ones((TEX, TEX, 4), np.float32)
    px[..., :3] = np.clip(arr, 0, 1)
    im.pixels.foreach_set(px.ravel())
    im.pack()
    return im


def panel_textures():
    line = np.zeros((TEX, TEX), np.float32)
    tone = np.zeros((TEX, TEX), np.float32)
    warm = np.zeros((TEX, TEX), np.float32)

    def cuts(sizes):
        c = [0]
        while TEX - c[-1] > 2 * max(sizes):
            c.append(c[-1] + random.choice(sizes))
        return c + [(c[-1] + TEX) // 2, TEX]

    rows, cols = cuts((58, 70, 84, 100)), cuts((66, 80, 96, 120, 150))
    for i, (y0, y1) in enumerate(zip(rows, rows[1:])):  # sheet metal: seams line up across rows
        for k, (x0, x1) in enumerate(zip(cols, cols[1:])):
            s = np.s_[y0:y1, x0:x1]
            tone[s] = random.gauss(0, 1)
            warm[s] = random.random() ** 9
            if random.random() < 0.88:
                line[y0:y1, x0 : x0 + (5 if k % 4 == 0 else 2)] = 1
            if random.random() < 0.92:
                line[y0 : y0 + (5 if i % 4 == 0 else 2), x0:x1] = 1
            if random.random() < 0.06:  # small hatch
                a, b = (x1 - x0) // 4, (y1 - y0) // 4
                line[y0 + b : y1 - b, x0 + a : x1 - a] = 0.8
                line[y0 + b + 2 : y1 - b - 2, x0 + a + 2 : x1 - a - 2] = 0
    soft = line.copy()
    for d in (1, 2, 4, 7):  # grime that has collected along the seams
        soft = np.maximum(soft, 0.60 * (soft + np.roll(soft, d, 0) + np.roll(soft, -d, 0)
                                        + np.roll(soft, d, 1) + np.roll(soft, -d, 1)) / 3)
    soft = np.clip(soft, 0, 1)
    blotch, fine = noise(38, 38), noise(3, 3)
    streak = noise(3, 60)
    v = 0.80 + 0.035 * tone + 0.06 * blotch + 0.03 * fine + 0.03 * streak
    v -= 0.22 * np.clip(noise(14, 14) - 1.3, 0, 1)  # stains
    v += 0.16 * np.clip(noise(1.5, 1.5) * 0.5 + noise(22, 22) - 1.9, 0, 1)  # chipped paint
    v *= 1 - 0.32 * soft
    v = v * (1 - line) + 0.07 * line
    rust = np.clip(warm * 0.5 + 0.25 * np.clip(noise(26, 40) - 0.9, 0, 1), 0, 1)
    rgb = np.stack([v * (1.0 - 0.02 * rust), v * (0.965 - 0.10 * rust), v * (0.915 - 0.27 * rust)], -1)
    height = -1.6 * line + 0.12 * tone + 0.05 * fine
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 0.5
    gy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 0.5
    n = np.stack([-gx, -gy, np.ones_like(gx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return image("b94_plating", rgb), image("b94_plating_normal", n * 0.5 + 0.5, True)


COLOR, NORMAL = panel_textures()


def material(name, color, rough=0.5, metal=0.0, plated=False, emit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*color, 1)
        b.inputs["Emission Strength"].default_value = emit
    if plated:  # texture x tint, which glTF stores as baseColorFactor
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = COLOR
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs[0].default_value = 1
        nt.links.new(tex.outputs["Color"], mix.inputs[6])
        mix.inputs[7].default_value = (*color, 1)
        nt.links.new(mix.outputs[2], b.inputs["Base Color"])
        nrm = nt.nodes.new("ShaderNodeTexImage")
        nrm.image = NORMAL
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(nrm.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m


LIGHT = material("plating_light", (0.88, 0.85, 0.81), 0.36, 0.35, True)
HULL = material("plating", (0.30, 0.283, 0.265), 0.36, 0.5, True)
DARK = material("plating_dark", (0.135, 0.125, 0.117), 0.42, 0.45, True)
TAN = material("plating_tan", (0.80, 0.62, 0.40), 0.6, 0.0, True)
STEEL = material("steel", (0.55, 0.53, 0.51), 0.3, 0.65)
GUN = material("gunmetal", (0.13, 0.13, 0.135), 0.38, 0.7)
PIT = material("pit", (0.010, 0.010, 0.011), 0.8)
CHAR = material("charcoal", (0.045, 0.047, 0.05), 0.55, 0.2)
SLATE = material("slate", (0.13, 0.135, 0.14), 0.5, 0.2)
ORANGE = material("orange", (0.40, 0.095, 0.012), 0.45, 0.1)
BRASS = material("brass", (0.62, 0.38, 0.13), 0.32, 0.7)
RED = material("marking_red", (0.50, 0.055, 0.02), 0.6)
INK = material("marking_ink", (0.022, 0.02, 0.02), 0.6)
GLASS = material("glass", (0.012, 0.015, 0.018), 0.14)
next(n for n in GLASS.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Specular IOR Level"].default_value = 0.12
GLOW = material("exhaust", (0.35, 0.75, 1.0), 0.5, 0.0, False, 6.0)


# ---------------------------------------------------------------- mesh helpers
def finish(me, sharp=32, smooth=True):
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        f.smooth = smooth
    for e in bm.edges:
        e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(sharp))
    bm.to_mesh(me)
    bm.free()


def box_uv(me):
    """planar UVs per face, in world units, so the plating keeps one scale everywhere"""
    uv = me.uv_layers.get("UVMap") or me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        n = [abs(c) for c in p.normal]
        a, b = ((0, 2), (0, 1), (1, 2))[0 if n[1] >= max(n) else 1 if n[2] >= max(n) else 2]
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uv.data[li].uv = (co[a] / PERIOD, co[b] / PERIOD)


def add(name, verts, faces, mats, uvs=None, midx=None, smooth=True, link=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    for m in mats if isinstance(mats, list) else [mats]:
        me.materials.append(m)
    if midx:
        me.polygons.foreach_set("material_index", midx)
    if uvs:
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", [c for f in uvs for p in f for c in p])
    finish(me, smooth=smooth)
    if not uvs:
        box_uv(me)
    o = bpy.data.objects.new(name, me)
    if link:
        ship.objects.link(o)
    return o


def mirror(*objs):
    for o in objs:
        me = o.data.copy()
        me.transform(Matrix.Diagonal((1, -1, 1, 1)))
        me.flip_normals()
        ship.objects.link(bpy.data.objects.new(o.name + " R", me))


def lathe_rings(name, rs, mat, caps=True):
    n = len(rs[0])
    V = [v for r in rs for v in r]
    F, U = [], []
    run = [0.0]
    for a, b in zip(rs, rs[1:]):
        run.append(run[-1] + (sum(b, Vector()) / n - sum(a, Vector()) / n).length)
    arc = []
    for r in rs:
        s = [0.0]
        for j in range(n):
            s.append(s[-1] + (r[(j + 1) % n] - r[j]).length)
        arc.append(s)
    ref = max(arc, key=lambda s: s[-1])  # so plating rows run along the hull
    for i in range(len(rs) - 1):
        for j in range(n):
            k = (j + 1) % n
            F.append((i * n + j, i * n + k, (i + 1) * n + k, (i + 1) * n + j))
            u0, u1, v0, v1 = run[i] / PERIOD, run[i + 1] / PERIOD, ref[j] / PERIOD, ref[j + 1] / PERIOD
            U.append(((u0, v0), (u0, v1), (u1, v1), (u1, v0)))
    if caps:
        for i in (0, len(rs) - 1):
            F.append(tuple(range(i * n, i * n + n)))
            U.append(tuple((v.y / PERIOD, v.z / PERIOD) for v in rs[i]))
    return add(name, V, F, mat, U)


def tube(name, pts, r, mat, n=14):
    pts = [Vector(p) for p in pts]
    rad = r if isinstance(r, (list, tuple)) else [r] * len(pts)
    rs, N = [], None
    for i, p in enumerate(pts):
        T = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        N = T.orthogonal().normalized() if N is None else (N - T * N.dot(T)).normalized()
        K = T.cross(N)
        rs.append([p + (N * math.cos(t) + K * math.sin(t)) * rad[i] for t in (2 * math.pi * j / n for j in range(n))])
    return lathe_rings(name, rs, mat)


def lathe(name, c, axis, prof, mat, n=40):
    """prof: (distance along axis, radius)"""
    c, axis = Vector(c), Vector(axis).normalized()
    N = axis.orthogonal().normalized()
    K = axis.cross(N)
    return lathe_rings(name, [[c + axis * d + (N * math.cos(t) + K * math.sin(t)) * r
                               for t in (2 * math.pi * j / n for j in range(n))] for d, r in prof], mat)


def torus(name, c, axis, R, r, mat, n=56, m=14):
    c, axis = Vector(c), Vector(axis).normalized()
    N = axis.orthogonal().normalized()
    K = axis.cross(N)
    V, F = [], []
    for i in range(n):
        d = N * math.cos(2 * math.pi * i / n) + K * math.sin(2 * math.pi * i / n)
        for j in range(m):
            t = 2 * math.pi * j / m
            V.append(c + d * (R + r * math.cos(t)) + axis * r * math.sin(t))
            F.append((i * m + j, (i + 1) % n * m + j, (i + 1) % n * m + (j + 1) % m, i * m + (j + 1) % m))
    return add(name, V, F, mat)


class Boxes:
    """Collects boxes of several materials into one mesh"""

    def __init__(self):
        self.v, self.f, self.i, self.mats = [], [], [], []

    def box(self, lo, hi, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        b = len(self.v)
        self.v += [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        self.f += [tuple(b + i for i in f) for f in
                   ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
        self.i += [self.mats.index(mat)] * 6

    def build(self, name):
        return add(name, self.v, self.f, self.mats, midx=self.i, smooth=False)


def prism(name, poly, y0, y1, mat, link=True, bevel=0.0):
    """poly in (x, z), extruded from y0 to y1; each y may be a function of (x, z)"""
    f0 = y0 if callable(y0) else lambda x, z: y0
    f1 = y1 if callable(y1) else lambda x, z: y1
    n = len(poly)
    V = [(x, f0(x, z), z) for x, z in poly] + [(x, f1(x, z), z) for x, z in poly]
    F = [tuple(range(n)), tuple(range(n, 2 * n))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    o = add(name, V, F, mat, smooth=False, link=link)
    if bevel:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
        bm.to_mesh(o.data)
        bm.free()
        finish(o.data, 20)
        box_uv(o.data)
    return o


def boolean(obj, tool, op):
    """Applies tool to obj in place; cut faces take the tool's material"""
    for o in (obj, tool):
        if o.name not in scene.collection.all_objects:
            scene.collection.objects.link(o)
    mod = obj.modifiers.new("b", "BOOLEAN")
    mod.object, mod.operation, mod.solver = tool, op, "EXACT"
    mod.material_mode = "TRANSFER"
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    obj.modifiers.clear()
    old, obj.data = obj.data, me
    me.name = obj.name
    bpy.data.meshes.remove(old)
    bpy.data.objects.remove(tool, do_unlink=True)
    assert len(me.polygons), f"boolean emptied {obj.name}"
    finish(me)


# ---------------------------------------------------------------- hull bodies
class Body:
    """Superellipse loft. keys: (x, z top, z bottom, half width), q = squareness"""

    def __init__(self, keys, q=2.8, step=0.12):
        self.k = np.array(keys, float)
        self.q = q
        xs = []
        for a, b in zip(self.k[:-1, 0], self.k[1:, 0]):
            xs += list(np.linspace(a, b, max(1, round((b - a) / step)), endpoint=False))
        self.xs = xs + [self.k[-1, 0]]

    def at(self, x):
        t, b, w = (np.interp(x, self.k[:, 0], self.k[:, i]) for i in (1, 2, 3))
        return (t + b) / 2, (t - b) / 2, w

    def y(self, x, z):
        """half width of the hull at a side-view point"""
        c, h, w = self.at(x)
        return w * max(0.0, 1 - min(1, abs((z - c) / h)) ** self.q) ** (1 / self.q)

    def loft(self, name, mat, grow=0.0, n=72):
        rs, e = [], 2 / self.q
        p = lambda v: math.copysign(abs(v) ** e, v)
        for x in self.xs:
            c, h, w = self.at(x)
            rs.append([Vector((x, (w + grow) * p(math.cos(t)), c + (h + grow) * p(math.sin(t))))
                       for t in (2 * math.pi * (i + 0.5) / n - math.pi / 2 for i in range(n))])
        return lathe_rings(name, rs, mat)


def keysA(*rows):
    return [(A(x, 0)[0], A(0, t)[1], A(0, b)[1], w) for x, t, b, w in rows]


def keysB(*rows):
    return keysA(*[(x + 1830, t, b, w) for x, t, b, w in rows])


FUS = Body(keysA((1110, 612, 880, .50), (1200, 588, 905, .62), (1310, 565, 930, .72), (1420, 497, 955, .80),
                 (1560, 455, 975, .85), (1860, 418, 992, .88), (1875, 392, 992, .90), (2130, 372, 992, .90),
                 (2210, 365, 965, .89), (2240, 363, 925, .88), (2580, 344, 915, .82), (2670, 344, 760, .74),
                 (2690, 352, 740, .68)), 3.2)
BOOM = Body(keysA((206, 782, 838, .16), (222, 768, 850, .22), (330, 732, 860, .30), (560, 690, 862, .40),
                  (890, 636, 865, .50), (960, 600, 868, .56), (1160, 578, 880, .62)), 3.0)
NOSE = Body(keysB((830, 340, 705, .665), (1005, 333, 714, .62), (1008, 502, 714, .62), (1360, 512, 706, .53),
                  (1500, 492, 697, .42), (1590, 486, 688, .345)), 2.6)

fus = FUS.loft("Fuselage", HULL)
boom = BOOM.loft("Tail boom", HULL)
nose = NOSE.loft("Forward fuselage", LIGHT)


def plate(body, poly, grow, mat, name="Plate"):
    """a plate that follows the hull, cut to a side-view outline, on both sides"""
    y = min(body.y(x, z) for x, z in poly)
    o = body.loft(name, mat, grow)
    boolean(o, prism("cut", poly, -2, -max(0.02, y - 0.1), mat, link=False), "INTERSECT")
    mirror(o)
    return o


def recess(obj, poly, floor):
    for s in (-1, 1):
        boolean(obj, prism("cut", poly, s * floor, s * 2, PIT, link=False), "DIFFERENCE")


def inside(poly, x, z):
    hit = False
    for (x0, z0), (x1, z1) in zip(poly, poly[1:] + poly[:1]):
        if (z0 > z) != (z1 > z) and x < (x1 - x0) * (z - z0) / (z1 - z0) + x0:
            hit = not hit
    return hit


def machinery(name, body, poly, floor, cell=0.3, pipes=6, fill=0.94):
    """packs a recess with racks of boxes, small fittings and pipework"""
    bx = Boxes()
    xs, zs = zip(*poly)
    ok = lambda *p: all(inside(poly, x, z) for x, z in p)
    room = lambda x, z: max(0.02, body.y(x, z) - floor)

    def fit(x0, z0, x1, z1, d):
        if d and (max(x1 - x0, z1 - z0) > cell or random.random() < 0.45 or not ok((x0, z0), (x1, z0), (x0, z1), (x1, z1))):
            f = random.uniform(0.35, 0.65)
            if (x1 - x0) > (z1 - z0) * random.uniform(0.8, 1.7):
                m = x0 + (x1 - x0) * f
                fit(x0, z0, m, z1, d - 1), fit(m, z0, x1, z1, d - 1)
            else:
                m = z0 + (z1 - z0) * f
                fit(x0, z0, x1, m, d - 1), fit(x0, m, x1, z1, d - 1)
            return
        g = random.uniform(0.006, 0.016)
        x0, z0, x1, z1 = x0 + g, z0 + g, x1 - g, z1 - g
        corners = ((x0, z0), (x1, z0), (x0, z1), (x1, z1))
        if x1 - x0 < 0.015 or z1 - z0 < 0.015 or not ok(*corners) or random.random() > fill:
            return
        r = min(room(*c) for c in corners)
        top = floor + r * random.choice((0.25, 0.4, 0.55, 0.7, 0.8))
        mat = random.choices((CHAR, SLATE, GUN, DARK, ORANGE, TAN), (46, 26, 10, 10, 5, 2))[0]
        if mat in (ORANGE, TAN) and (x1 - x0) * (z1 - z0) > 0.02:
            mat = SLATE
        bx.box((x0, -top, z0), (x1, -floor + 0.02, z1), mat)
        w, h = x1 - x0, z1 - z0
        for _ in range(random.choice((0, 1, 2, 3))):  # fittings on the face of the rack
            a, b = random.uniform(.12, .4) * w, random.uniform(.12, .4) * h
            u, v = random.uniform(x0, x1 - a), random.uniform(z0, z1 - b)
            bx.box((u, -top - random.uniform(.01, .035), v), (u + a, -top + .005, v + b),
                   random.choices((SLATE, CHAR, STEEL, ORANGE, TAN), (40, 30, 12, 11, 5))[0])

    fit(min(xs), min(zs), max(xs), max(zs), 11)
    mirror(bx.build(name))
    made = tries = 0
    while made < pipes and tries < 400:
        tries += 1
        x, z = random.uniform(min(xs), max(xs)), random.uniform(min(zs), max(zs))
        L = random.uniform(0.2, 1.0) * random.choice((-1, 1))
        L2 = random.uniform(0.08, 0.35) * random.choice((-1, 1))
        path = [(x, z), (x + L, z), (x + L, z + L2)]
        if not ok(*path, (x + L / 2, z)):
            continue
        y = -(floor + min(room(*p) for p in path) * random.uniform(0.75, 0.95))
        mirror(tube(name + " pipe", [(a, y, b) for a, b in path], random.choice((.006, .008, .012)),
                    random.choices((ORANGE, STEEL, GUN, BRASS), (4, 2, 4, 2))[0], 8))
        made += 1


# --- openings
RING = A(1270, 710)
ring_poly = [(RING[0] + 0.44 * math.cos(t), RING[1] + 0.44 * math.sin(t))
             for t in (2 * math.pi * i / 40 for i in range(40))]
BAY_AFT = polyA((1482, 690), (1850, 684), (1850, 826), (1642, 826), (1642, 884), (1482, 884))
BAY_MID = polyA((1862, 508), (2208, 492), (2208, 572), (2190, 640), (2190, 868), (2178, 962), (2004, 962),
                (1998, 828), (1862, 826))
BAY_FWD = polyB((372, 582), (690, 578), (690, 562), (826, 562), (826, 690), (668, 694), (660, 636), (372, 636))
NICHE = polyB((512, 742), (602, 708), (602, 832), (512, 832))
BAY_TAIL = polyA((318, 796), (400, 768), (560, 742), (886, 712), (892, 662), (952, 655), (952, 846),
                 (480, 846), (380, 832))
for poly, floor, cell, pipes in ((ring_poly, .30, .16, 7), (BAY_AFT, .40, .24, 9), (BAY_MID, .40, .24, 12),
                                 (BAY_FWD, .42, .2, 5), (NICHE, .5, .2, 1)):
    recess(fus, poly, floor)
    machinery("Machinery", FUS, poly, floor, cell, pipes)
recess(boom, BAY_TAIL, .12)
machinery("Tail machinery", BOOM, BAY_TAIL, .12, .16, 5, .7)

# --- long orange struts seen in the tail and bays
for body, pts, r, m in (
        (BOOM, polyA((390, 788), (948, 786)), .026, ORANGE), (BOOM, polyA((460, 836), (830, 836)), .018, ORANGE),
        (BOOM, polyA((853, 722), (853, 822)), .018, ORANGE), (BOOM, polyA((462, 832), (520, 792)), .015, BRASS),
        (FUS, polyA((1496, 712), (1790, 712)), .02, ORANGE), (FUS, polyB((380, 596), (680, 594)), .028, STEEL)):
    y = -min(body.y(x, z) for x, z in pts) * .9
    mirror(tube("Strut", [(x, y, z) for x, z in pts], r, m, 10))

# --- plates layered over the fuselage
for poly, g, m in (
        (polyA((1420, 575), (1690, 566), (1700, 540), (1845, 540), (1842, 672), (1425, 670)), .035, LIGHT),
        (polyA((1312, 566), (1420, 498), (1424, 640), (1340, 625)), .03, LIGHT),
        (polyA((1428, 500), (1560, 462), (1750, 450), (1750, 545), (1690, 560), (1428, 568)), .018, HULL),
        (polyA((1756, 500), (1850, 498), (1850, 534), (1756, 534)), .025, LIGHT),
        (polyA((1636, 486), (1702, 484), (1702, 510), (1636, 512)), .035, TAN),
        (polyB((36, 410), (400, 385), (382, 482), (30, 500)), .02, HULL),
        (polyB((384, 462), (560, 452), (560, 570), (384, 570)), .035, LIGHT),
        (polyB((566, 405), (812, 400), (806, 552), (566, 566)), .045, LIGHT),
        (polyB((484, 364), (520, 362), (520, 396), (484, 398)), .04, TAN),
        (polyB((486, 502), (558, 502), (558, 532), (486, 532)), .05, TAN),
        (polyB((372, 645), (655, 640), (690, 702), (560, 712), (490, 790), (380, 798)), .035, HULL),
        (polyB((610, 706), (800, 698), (850, 720), (770, 860), (740, 908), (616, 912)), .07, HULL),
        (polyB((372, 806), (505, 800), (505, 905), (372, 912)), .015, DARK),
        (polyB((705, 754), (769, 750), (769, 776), (705, 780)), .085, TAN),
        (polyB((705, 798), (772, 794), (772, 822), (705, 826)), .085, TAN),
        (polyA((1650, 832), (1998, 834), (1998, 890), (1650, 890)), .04, HULL),
        (polyA((1470, 896), (1560, 896), (1560, 944), (1470, 944)), .05, LIGHT),
        (polyA((1640, 896), (1998, 896), (1998, 940), (1640, 940)), .03, LIGHT),
        (polyA((1316, 876), (1432, 876), (1432, 936), (1316, 920)), .02, DARK),
        (polyA((1318, 906), (1350, 906), (1350, 930), (1318, 930)), .03, ORANGE),
        (polyA((1436, 690), (1478, 690), (1478, 860), (1436, 860)), .02, HULL)):
    plate(FUS, poly, g, m)
for poly, g, m in (
        (polyA((1002, 706), (1096, 700), (1096, 776), (1002, 776)), .03, TAN),
        (polyA((964, 625), (1110, 605), (1110, 690), (964, 700)), .02, HULL),
        (polyA((1002, 784), (1108, 784), (1108, 856), (1002, 846)), .02, HULL)):
    plate(BOOM, poly, g, m)

# --- square ports
for body, x, z in ((FUS, 730, 492), (NOSE, 935, 638)):
    cx, cz = B(x, z)
    y = body.y(cx, cz)
    b = Boxes()
    b.box((cx - .10, -y - .07, cz - .09), (cx + .10, -y + .1, cz + .09), LIGHT)
    b.box((cx - .06, -y - .075, cz - .055), (cx + .06, -y + .1, cz + .055), INK)
    mirror(b.build("Port"))

# --- side ring and round fittings
yr = FUS.y(RING[0] + .42, RING[1])
mirror(torus("Intake ring", (RING[0], -yr - .02, RING[1]), (0, 1, 0), .475, .062, STEEL))
for i in range(8):
    t = 2 * math.pi * (i + .3) / 8
    c = Vector((RING[0] + .475 * math.cos(t), -yr - .02, RING[1] + .475 * math.sin(t)))
    tan = Vector((-math.sin(t), 0, math.cos(t)))
    mirror(lathe("Ring clamp", c, tan, ((-.03, .068), (-.03, .074), (.03, .074), (.03, .068)), GUN, 18))
x0, z0 = A(1382, 697)
mirror(lathe("Ring pin", (x0, -yr - .09, z0), (1, 0, 0), ((0, .012), (.04, .028), (.14, .028), (.2, .01)), BRASS, 14))


def wheel(c, body, r, mats, out=.05):
    x, z = c
    y = -body.y(x, z)
    parts = [lathe("Wheel", (x, y + .06, z), (0, -1, 0),
                   ((0, r), (.05 + out, r), (.07 + out, r * .93), (.07 + out, r * .74), (.03 + out, r * .68)), mats[0]),
             lathe("Wheel seat", (x, y + .06, z), (0, -1, 0), ((0, r * .7), (.045 + out, r * .7)), mats[1]),
             lathe("Wheel hub", (x, y + .06, z), (0, -1, 0),
                   ((0, r * .5), (.06 + out, r * .5), (.075 + out, r * .4), (.05 + out, r * .3)), mats[2]),
             lathe("Wheel cap", (x, y + .06, z), (0, -1, 0), ((0, r * .28), (.06 + out, r * .26)), INK)]
    mirror(*parts)


wheel(B(905, 438), NOSE, .19, (STEEL, INK, BRASS))
wheel(B(345, 875), FUS, .13, (GUN, INK, STEEL), .09)
wheel(B(565, 877), FUS, .13, (GUN, INK, STEEL), .09)
x0, z0 = B(775, 602)
mirror(lathe("Pressure tank", (x0, -.5, z0), (0, -1, 0), ((0, .115), (.22, .115), (.28, .09), (.31, .03)), BRASS, 28))
x0, z0 = B(740, 678)
mirror(tube("Actuator", [(x0 - .22, -.74, z0), (x0 + .22, -.74, z0)], .042, STEEL))

# ---------------------------------------------------------------- nose
for i, (a, b, ta, tb, ba, bb, wa, wb, m) in enumerate((
        (1572, 1600, 484, 488, 690, 688, .345, .335, INK), (1598, 1640, 482, 502, 698, 684, .365, .32, STEEL),
        (1638, 1656, 508, 511, 678, 674, .30, .29, INK), (1652, 1740, 498, 526, 686, 662, .33, .255, STEEL),
        (1738, 1756, 532, 536, 656, 652, .24, .23, INK), (1752, 1830, 517, 545, 670, 640, .27, .185, STEEL),
        (1828, 1840, 550, 553, 634, 632, .17, .165, INK), (1838, 1890, 540, 562, 645, 622, .20, .12, LIGHT))):
    Body(keysB((a, ta, ba, wa), (b, tb, bb, wb)), 2.2).loft(f"Nose section {i}", m, n=48)
Body(keysB((1885, 562, 622, .12), (1908, 574, 612, .07), (1918, 588, 600, .02)), 2.0, .03).loft("Nose tip", LIGHT, n=48)
for x_a, x_b, ta, tb, ba, bb, wa, wb in ((1660, 1735, 500, 524, 684, 664, .323, .26),
                                         (1760, 1826, 520, 543, 667, 642, .262, .19)):
    for i in range(20):  # flutes along the steel sections
        t = 2 * math.pi * (i + .5) / 20
        ends = [(B(x, (u + v) / 2), (v - u) / 600, w) for x, u, v, w in ((x_a, ta, ba, wa), (x_b, tb, bb, wb))]
        e = 2 / 2.2
        p = lambda v: math.copysign(abs(v) ** e, v)
        tube("Flute", [(x, p(math.cos(t)) * w, z + p(math.sin(t)) * h) for (x, z), h, w in ends], .009, GUN, 6)
mirror(tube("Chin rail", [(*B(1010, 0)[:1], -.40, B(0, 728)[1]), (*B(1400, 0)[:1], -.33, B(0, 726)[1]),
                          (*B(1660, 0)[:1], -.17, B(0, 706)[1])], [.03, .035, .03], GUN))

# --- canopy: faceted glass in a brass frame
sill = [(*B(1000, 508), .57), (*B(1190, 510), .535), (*B(1362, 512), .47), (*B(1578, 488), .22)]
roof = [(*B(1006, 340), .34), (*B(1190, 327), .30), (*B(1266, 325), .27), (*B(1562, 462), .13)]
V = [(x, s * w, z) for s in (-1, 1) for x, z, w in sill + roof]
F = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6)]
F += [tuple(i + 8 for i in f) for f in F] + [(4, 5, 13, 12), (5, 6, 14, 13), (6, 7, 15, 14), (3, 7, 15, 11),
                                             (0, 4, 12, 8), (0, 1, 2, 3, 11, 10, 9, 8)]
add("Canopy", V, F, GLASS, smooth=False)
P = lambda i: Vector(V[i])
rails = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 4], [1, 5], [2, 6], [3, 7]]
mirror(*[tube("Canopy frame", [P(i) for i in r], .016, BRASS, 8) for r in rails])
mirror(tube("Canopy brace", [P(5), P(2)], .012, BRASS, 8))
mirror(tube("Canopy rail", [P(0).lerp(P(4), .28) + Vector((0, -.01, 0)), P(1).lerp(P(5), .27) + Vector((0, -.01, 0)),
                            P(2) + Vector((0, -.01, .02))], .013, BRASS, 8))
for i in (4, 5, 6, 7):
    tube("Canopy hoop", [P(i), P(i + 8)], .016, BRASS, 8)

# --- nose markings
for poly, m, g in (
        (polyB((1022, 610), (1104, 606), (1104, 642), (1022, 644)), RED, .012),
        (polyB((1046, 614), (1086, 612), (1070, 638)), LIGHT, .020),
        (polyB((1226, 552), (1250, 556), (1272, 586), (1224, 586)), RED, .012),
        (polyB((1290, 584), (1312, 562), (1332, 584)), RED, .012),
        (polyB((1360, 582), (1376, 564), (1388, 582)), RED, .012),
        (polyB((1352, 636), (1360, 610), (1384, 600), (1412, 606), (1422, 636)), RED, .012),
        (polyB((868, 530), (1000, 524), (1000, 590), (868, 590)), HULL, .015)):
    plate(NOSE, poly, g, m, "Marking")
plate(FUS, polyB((686, 442), (694, 416), (706, 418), (714, 442)), .057, RED, "Marking")

# ---------------------------------------------------------------- fin and antenna pod
zlo, zhi = A(0, 680)[1], A(0, 165)[1]


def fin_y(extra):
    return lambda x, z: .115 - .055 * (z - zlo) / (zhi - zlo) + extra


def fin_part(name, poly, extra, mat, bevel=.008):
    f = fin_y(extra)
    return prism(name, poly, lambda x, z: -f(x, z), f, mat, bevel=bevel)


fin_part("Fin core", polyA((330, 170), (500, 170), (870, 640), (580, 690), (520, 690)), -.03, PIT)
fin_part("Rudder", polyA((218, 196), (330, 188), (552, 700), (412, 700)), -.012, DARK)
fin_part("Fin panel", polyA((352, 190), (440, 166), (788, 590), (592, 622)), .012, LIGHT)
fin_part("Fin root", polyA((594, 632), (792, 600), (838, 640), (838, 690), (606, 690)), .0, HULL)
fin_part("Fin spar", polyA((456, 172), (474, 172), (846, 632), (810, 640)), -.005, GUN)
fin_part("Fin leading edge", polyA((486, 176), (520, 164), (880, 606), (880, 640), (850, 640)), .0, DARK)
f = fin_y(-.01)
for i in range(16):  # orange hinge line between rudder and panel
    a, b = Vector(A(338, 200)), Vector(A(576, 660))
    p, q = a.lerp(b, i / 16), a.lerp(b, (i + .6) / 16)
    for s in (-1, 1):
        tube("Hinge", [(p.x, s * f(*p), p.y), (q.x, s * f(*q), q.y)], .018, BRASS if i % 3 else ORANGE, 8)


def letters(text, x, z, size, lean, font):
    """marking that reads correctly on each side of the fin"""
    for s in (-1, 1):
        cu = bpy.data.curves.new("text", "FONT")
        cu.body, cu.size, cu.align_x, cu.align_y = text, size, "CENTER", "CENTER"
        if font:
            cu.font = font
        cu.resolution_u = 4
        cu.offset = .014
        t = bpy.data.objects.new("text", cu)
        scene.collection.objects.link(t)
        me = bpy.data.meshes.new_from_object(t.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        bpy.data.objects.remove(t, do_unlink=True)
        y = fin_y(.0145)
        for v in me.vertices:
            u, w = v.co.x, v.co.y
            px, pz = x - s * u - lean * w, z + w
            v.co = (px, s * y(px, pz), pz)
        me.materials.clear()
        me.materials.append(INK)
        me.name = "Marking " + text
        me.update()
        for p in list(me.polygons):
            if p.normal.y * s < 0:
                me.flip_normals()
                break
        box_uv(me)
        ship.objects.link(bpy.data.objects.new("Marking " + text, me))


letters("B", *A(518, 368), .52, .42, None)
letters("94", *A(626, 492), .46, .30, None)
fin_part("Fin badge", polyA((716, 572), (732, 570), (734, 588), (726, 596)), .016, RED, 0)

POD = Body(keysA((128, 138, 170, .06), (150, 132, 184, .12), (225, 128, 190, .17), (330, 122, 192, .19),
                 (420, 112, 180, .17), (520, 101, 150, .11), (572, 98, 137, .07), (708, 97, 124, .05)), 2.6)
POD.loft("Antenna pod", HULL, n=40)
Body(keysA((222, 122, 135, .05), (250, 100, 140, .11), (310, 82, 145, .15), (400, 80, 145, .15),
           (460, 91, 140, .12), (524, 100, 130, .06)), 2.3).loft("Pod fairing", LIGHT, n=40)
pt = lambda p, y=0: (p[0], y, p[1])
tube("Lance", [pt(A(700, 111)), pt(A(1510, 75))], [.042, .024], STEEL)
lathe("Lance collar", pt(A(1508, 75)), (1, 0, .02), ((0, .032), (.07, .032)), GUN, 16)
tube("Lance tip", [pt(A(1528, 74)), pt(A(1580, 73)), pt(A(1640, 72)), pt(A(1668, 71)), pt(A(1678, 71))],
     [.028, .036, .022, .008, .008], LIGHT)
tube("Pod stinger", [pt(A(66, 153)), pt(A(140, 153))], .036, STEEL)
tube("Pod stinger tip", [pt(A(46, 153)), pt(A(70, 153))], .042, BRASS)
tube("Pod mast", [pt(A(188, 135)), pt(A(188, 112))], .022, STEEL, 8)

# ---------------------------------------------------------------- tail surfaces, canards, keel


def wing(name, root, tip, thick, mat):
    """root/tip: (leading x, trailing x, y, z), a flat diamond aerofoil"""
    V, F = [], []
    for (l, t, y, z), h in ((root, thick), (tip, thick * .4)):
        c = l - t
        V += [(t, y, z), (t + c * .3, y, z + h), (t + c * .8, y, z + h * .8), (l, y, z),
              (t + c * .8, y, z - h * .8), (t + c * .3, y, z - h)]
    F = [(i, (i + 1) % 6, 6 + (i + 1) % 6, 6 + i) for i in range(6)] + [tuple(range(6)), tuple(range(6, 12))]
    o = add(name, V, F, mat, smooth=False)
    mirror(o)


zt = A(0, 716)[1]
wing("Stabiliser", (A(860, 0)[0], A(270, 0)[0], -.08, zt + .02), (A(270, 0)[0], A(60, 0)[0], -2.0, zt - .02), .07, DARK)
tipx = A(165, 0)[0]
mirror(tube("Stabiliser tip", [(tipx - .42, -2.0, zt - .02), (tipx - .3, -2.0, zt - .02), (tipx + .32, -2.0, zt - .02),
                               (tipx + .5, -2.0, zt - .02)], [.03, .06, .06, .015], LIGHT))
wing("Canard", (B(1405, 0)[0], B(990, 0)[0], -.40, B(0, 728)[1]), (B(1165, 0)[0], B(1045, 0)[0], -1.35, B(0, 832)[1]), .05, HULL)
prism("Keel fin", polyB((1062, 720), (1452, 720), (1452, 858), (1200, 852)), -.02, .02, DARK, bevel=.006)
tube("Keel post", [pt(B(1452, 712)), pt(B(1449, 874))], .014, BRASS, 8)

# ---------------------------------------------------------------- belly, spine and fittings
b = Boxes()


def slab(p0, p1, y, mat, y_in=0.0):
    """box from two side-view corners, on both sides if y_in > 0"""
    (x0_, z0_), (x1_, z1_) = p0, p1
    for s in ((-1, 1) if y_in else (1,)):
        ys = sorted((s * y_in, s * y)) if y_in else (-y, y)
        b.box((min(x0_, x1_), ys[0], min(z0_, z1_)), (max(x0_, x1_), ys[1], max(z0_, z1_)), mat)


slab(B(40, 372), B(555, 388), .20, LIGHT)          # spine strips
slab(B(1016, 318), B(1158, 340), .07, HULL)
slab(A(1660, 392), A(1845, 440), .30, HULL)
slab(A(1806, 388), A(1846, 430), .31, LIGHT)
slab(A(870, 558), A(1040, 640), .16, HULL)         # box behind the fin
slab(A(1470, 965), A(1975, 1004), .42, DARK)       # belly packs
slab(B(-10, 975), B(148, 1002), .5, TAN)
slab(B(170, 955), B(350, 986), .55, DARK)
slab(B(515, 905), B(668, 955), .5, DARK)
slab(B(620, 930), B(655, 948), .51, TAN)
slab(B(414, 905), B(446, 922), .72, TAN, .5)
slab(B(740, 700), B(1050, 800), .34, CHAR)         # undercarriage well
slab(B(770, 760), B(910, 890), .30, CHAR)         # carries the packs below it
slab(B(905, 780), B(1020, 890), .30, DARK)
slab(B(832, 862), B(896, 888), .40, TAN)
slab(B(960, 860), B(1021, 892), .33, BRASS)
slab(B(780, 885), B(822, 910), .42, TAN)
slab(A(600, 850), A(960, 900), .30, DARK)          # under the tail boom
slab(A(700, 890), A(890, 940), .24, HULL)
slab(A(840, 862), A(866, 882), .315, TAN, .2)
slab(A(880, 862), A(896, 882), .315, ORANGE, .2)
slab(A(1222, 940), A(1490, 968), .40, TAN)
slab(A(960, 860), A(1160, 915), .26, CHAR)
slab(B(945, 288), B(970, 335), .03, LIGHT)         # mast
slab(B(946, 270), B(966, 292), .04, BRASS)
slab(A(792, 470), A(814, 498), .03, STEEL)
slab(A(798, 495), A(810, 560), .015, STEEL)
b.build("Fittings")
for z in (411, 440):
    for s in (-1, 1):
        tube("Spine barrel", [pt(A(1480 if z == 440 else 1505, z), s * .12), pt(A(1670, z - 4), s * .12)], .02, GUN, 10)

hook = polyA((1140, 915), (1224, 910), (1222, 985), (1200, 1006), (1175, 1000), (1152, 970))
mirror(prism("Tail hook", hook, -.36, -.28, HULL, bevel=.01))
x0, z0 = A(1182, 950)
mirror(lathe("Hook bolt", (x0, -.34, z0), (0, -1, 0), ((0, .06), (.05, .06), (.07, .035)), STEEL, 18))

# scattered raised hatches, handles and conduits along the hull
b = Boxes()
bays = (ring_poly, BAY_AFT, BAY_MID, BAY_FWD, NICHE, BAY_TAIL)
for body, count in ((FUS, 120), (BOOM, 36), (NOSE, 14)):
    for _ in range(count):
        x = random.uniform(body.xs[0] + .1, body.xs[-1] - .1)
        c, h, w = body.at(x)
        if body is NOSE and x > B(1000, 0)[0]:
            continue
        z = c + h * random.uniform(-.86, .9)
        l, t = random.uniform(.02, .10), random.uniform(.012, .04)
        if any(inside(p, x + i * (l + .05), z + j * (t + .05)) for p in bays for i in (-1, 0, 1) for j in (-1, 0, 1)):
            continue
        if math.dist((x, z), RING) < .62:
            continue
        y = min(body.y(x + i * l, z + j * t) for i in (-1, 1) for j in (-1, 1))
        if y < .2:
            continue
        for s in (-1, 1):
            ys = sorted((s * (y - .06), s * (y + random.uniform(.02, .06))))
            b.box((x - l, ys[0], z - t), (x + l, ys[1], z + t),
                  random.choices((HULL, DARK, LIGHT, TAN, GUN, ORANGE), (34, 24, 16, 8, 12, 3))[0])
b.build("Hatches")
for _ in range(9):  # top details, seen from the chase camera
    x = random.uniform(A(1500, 0)[0], B(780, 0)[0])
    c, h, w = FUS.at(x)
    y = random.uniform(.25, .5)
    L = random.uniform(.2, .6)
    b2 = Boxes()
    z = c + h * (1 - (y / w) ** FUS.q) ** (1 / FUS.q)
    b2.box((x, -y - .05, z - .1), (x + L * .5, -y + .05, z + .03), random.choice((DARK, HULL, LIGHT)))
    mirror(b2.build("Top detail"))

# ---------------------------------------------------------------- engines: pods under the tail
for z, x_aft, x_fwd, y, r in ((902, 330, 620, .30, .115),):
    (xa, zc), (xf, _) = A(x_aft, z), A(x_fwd, z)
    mirror(lathe("Engine pod", (xa, -y, zc), (1, 0, 0),
                 ((0, r * .80), (0, r), (.10, r * 1.05), (.16, r * .92), (.22, r * .92), (.24, r * 1.12),
                  (xf - xa - .1, r * 1.12), (xf - xa, r * .7)), HULL, 32),
           lathe("Nozzle lip", (xa - .06, -y, zc), (1, 0, 0),
                 ((.08, r * .72), (0, r * .86), (0, r * 1.0), (.09, r * 1.06)), GUN, 32),
           lathe("Nozzle glow", (xa - .02, -y, zc), (1, 0, 0), ((0, r * .72), (.01, r * .72)), GLOW, 32))
    print("NOZZLE", (round(xa - .06, 3), y, round(zc, 3)), "r", r)
x0, z0 = A(206, 810)
lathe("Main nozzle", (x0 - .12, 0, z0), (1, 0, 0), ((.1, .10), (0, .125), (0, .145), (.2, .16)), GUN, 32)
lathe("Main nozzle glow", (x0 - .06, 0, z0), (1, 0, 0), ((0, .105), (.01, .105)), GLOW, 32)

# ---------------------------------------------------------------- lights, cameras, renders
world = bpy.data.worlds.new("B-94 studio")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.75, 0.82, 1.0, 1)
path = world.node_tree.nodes.new("ShaderNodeLightPath")  # lights the metal, but looks black
dim = world.node_tree.nodes.new("ShaderNodeMath")
dim.operation = "MULTIPLY_ADD"
dim.inputs[1].default_value, dim.inputs[2].default_value = -0.10, 0.10
world.node_tree.links.new(path.outputs["Is Camera Ray"], dim.inputs[0])
world.node_tree.links.new(dim.outputs[0], bg.inputs[1])
scene.world = world


def area(name, loc, at, size, power, color):
    l = bpy.data.lights.new(name, "AREA")
    l.shape, l.size, l.size_y = "RECTANGLE", size[0], size[1]
    l.energy, l.color = power, color
    o = bpy.data.objects.new(name, l)
    o.location = loc
    o.rotation_euler = (Vector(at) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    rig.objects.link(o)
    return o


area("Key", (2, -7, 7.5), (0, 0, 0), (11, 3), 1500, (1, .95, .87))
area("Fill", (3, -11, -1.5), (0, 0, 0), (13, 4), 330, (.95, .96, 1)).visible_glossy = False  # keeps the canopy dark
area("Rim", (-5, 7, 5), (0, 0, .5), (10, 3), 1100, (.75, .85, 1))


def camera(name, loc, at, lens=None, ortho=None):
    c = bpy.data.cameras.new(name)
    if ortho:
        c.type, c.ortho_scale = "ORTHO", ortho
    else:
        c.lens = lens
    o = bpy.data.objects.new(name, c)
    o.location = loc
    o.rotation_euler = (Vector(at) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    rig.objects.link(o)
    return o


mid = (0, 0, .3)
views = {
    "render": (camera("Hero", (8.6, -15.5, 4.2), (.25, 0, .15), 48), (1920, 1080)),
    "profile": (camera("Profile", (0, -20, .3), mid, ortho=13.2), (1920, 640)),
}
if DRAFT:
    views["rear"] = (camera("Rear", (-11, -11, 5), (-.8, 0, .1), 42), (1920, 1080))
    views["top"] = (camera("Top", (0, 0, 20), (0, 0, 0), ortho=13.2), (1920, 640))
scene.render.engine = "CYCLES"
scene.cycles.samples = 16 if DRAFT else 64
scene.cycles.use_denoising = True
try:  # use the GPU when there is one
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = True
    scene.cycles.device = "GPU"
except (KeyError, TypeError):
    pass
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = 0.35
scene.render.image_settings.file_format = "PNG"
scene.camera = views["render"][0]

out = sys.argv[sys.argv.index("--draft") + 1] if DRAFT else HERE
for name, (cam, res) in views.items():
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 60 if DRAFT else 100
    scene.render.filepath = os.path.join(out, f"b94_{name}.png")
    bpy.ops.render.render(write_still=True)
scene.camera = views["render"][0]
scene.render.resolution_x, scene.render.resolution_y = views["render"][1]

meshes = [o for o in ship.objects if o.type == "MESH"]
tris = 0
for o in meshes:
    o.data.calc_loop_triangles()
    tris += len(o.data.loop_triangles)
print("BUILT", len(meshes), "objects", tris, "tris")
if DRAFT:
    sys.exit()

# ---------------------------------------------------------------- save, then export one joined mesh
scene.render.filepath = "//b94_render.png"
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "b94.blend"), compress=True)
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.join()
one = meshes[0]
one.name = one.data.name = "B94"
lo = Vector(map(min, zip(*[v.co for v in one.data.vertices])))
hi = Vector(map(max, zip(*[v.co for v in one.data.vertices])))
centre = Vector(((lo.x + hi.x) / 2, 0, (lo.z + hi.z) / 2))
# nose +X -> -Y, which the exporter turns into glTF +Z, like spaceship.glb
one.data.transform(Matrix.Rotation(-math.pi / 2, 4, "Z") @ Matrix.Translation(-centre))
glb = os.path.join(HERE, "b94.glb")
bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_yup=True,
                          export_image_format="WEBP", export_image_quality=88, export_animations=False,
                          export_cameras=False, export_lights=False)
print("EXPORTED", glb, f"{os.path.getsize(glb) / 1e6:.1f} MB, centre {tuple(round(c, 3) for c in centre)}",
      "size", tuple(round(d, 2) for d in hi - lo))
