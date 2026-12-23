"""Build the space station from scratch and save assets/spacestation.blend.

    /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \
        --python-exit-code 1 --python assets/build_station.py

Pass `-- --render` to also write assets/spacestation_render.png.
Station axis is +Z, the reference painting looks along +Y. About 98 units tall.
"""
import math
import os
import random
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
random.seed(11)
rng = np.random.default_rng(11)
TAU = math.tau
TILE = 12.0  # units covered by one repeat of the plating textures

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "Space station"


# ---------------------------------------------------------------- textures
def image(name, arr, data=False):
    h, w = arr.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=False)
    if data:
        im.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.clip(arr, 0, 1)
    im.pixels.foreach_set(px.ravel())
    im.update()
    im.pack()
    return im


def plating(name, lo, hi, window_rate, n=2048):
    """Tileable riveted plating: colour, emission, roughness and normal maps (sRGB values in)."""
    tone = np.zeros((n, n), np.float32)
    height = np.zeros((n, n), np.float32)
    glow = np.zeros((n, n), np.float32)
    y = 0
    while y < n:
        rh = random.choice((72, 96, 128, 170, 220))
        if n - y - rh < 56:
            rh = n - y
        x = 0
        while x < n:
            w = random.choice((64, 90, 130, 190, 260, 340))
            if n - x - w < 40:
                w = n - x
            t, r = random.gauss(.55, .055), random.random()
            if r < .025:
                t = -.55  # missing / black plate
            elif r < .10:
                t = random.choice((.32, .80))
            tone[y:y + rh, x:x + w] = t
            height[y:y + rh, x:x + w] = random.uniform(.8, 1) if t > 0 else .2
            if random.random() < .07:  # louvres
                for yy in range(y + 10, y + rh - 10, 12):
                    tone[yy:yy + 5, x + 10:x + w - 10] -= .4
                    height[yy:yy + 5, x + 10:x + w - 10] -= .3
            if random.random() < window_rate:
                rows = random.choice((1, 1, 2, 3))
                for k in range(rows):
                    yy = y + 14 + k * 18
                    if yy + 9 > y + rh:
                        break
                    for xx in range(x + 10, x + w - 16, random.choice((16, 22, 30))):
                        if random.random() < .6:
                            glow[yy:yy + 8, xx:xx + random.choice((6, 9, 14))] = random.uniform(.45, 1)
            tone[y:y + 3, x:x + w] -= .38
            tone[y:y + rh, x:x + 3] -= .38
            height[y:y + 4, x:x + w] = 0
            height[y:y + rh, x:x + 4] = 0
            x += w
        y += rh
    # wrapping grime
    grime = np.zeros((n, n), np.float32)
    for f, a in ((4, .5), (8, .35), (16, .25), (64, .22), (256, .16)):
        g = rng.random((f, f)).astype(np.float32)
        p = np.arange(n) / n * f
        i = p.astype(int)
        s = p - i
        s = s * s * (3 - 2 * s)
        j = (i + 1) % f
        rows = g[i] * (1 - s)[:, None] + g[j] * s[:, None]
        grime += a * (rows[:, i] * (1 - s) + rows[:, j] * s - .5)
    streak = np.repeat(rng.random((1, n)), n, 0).astype(np.float32) - .5
    t = np.clip(tone + grime * .55 + streak * .07, -.6, 1.3)
    lo, hi = np.array(lo, np.float32), np.array(hi, np.float32)
    col = np.clip(lo + (hi - lo) * t[..., None], .015, 1)
    g = glow[..., None]
    orange = np.array((1, .47, .12), np.float32)
    col = col * (1 - g) + orange * g
    rough = np.clip(.56 - grime * .35 + (tone < 0) * .2, 0, 1)
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 1.6
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 1.6
    ln = np.sqrt(dx * dx + dy * dy + 1)
    nrm = np.stack((-dx / ln, -dy / ln, 1 / ln), -1) * .5 + .5
    return (image(name + " colour", col), image(name + " glow", orange * g),
            image(name + " roughness", np.repeat(rough[..., None], 3, 2), True), image(name + " normal", nrm, True))


def plain(name, colour, rough=.5, metal=.0, emit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*colour, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*colour, 1)
        b.inputs["Emission Strength"].default_value = emit
    m.diffuse_color = (*colour, 1)
    return m


def textured(name, maps, metal, emit):
    m = plain(name, (.3, .3, .3), metal=metal)
    t = m.node_tree
    b = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")

    def tex(im, y):
        n = t.nodes.new("ShaderNodeTexImage")
        n.image = im
        n.location = (-700, y)
        return n.outputs["Color"]
    col, glow, rough, nrm = maps
    t.links.new(tex(col, 500), b.inputs["Base Color"])
    t.links.new(tex(rough, 200), b.inputs["Roughness"])
    t.links.new(tex(glow, -100), b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = emit
    nm = t.nodes.new("ShaderNodeNormalMap")
    nm.location = (-300, -400)
    t.links.new(tex(nrm, -400), nm.inputs["Color"])
    t.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m


MATS = {
    "hull": textured("Hull plating", plating("Hull", (.22, .217, .213), (.66, .65, .635), .045), .25, 1.6),
    "dark": textured("Dark plating", plating("Dark", (.05, .052, .058), (.25, .25, .265), .07), .4, 2.2),
    "metal": plain("Structural metal", (.17, .168, .165), .45, .5),
    "gun": plain("Gunmetal", (.045, .047, .054), .42, .6),
    "black": plain("Recess black", (.008, .008, .010), .7),
    "pale": plain("Pale ceramic", (.40, .39, .37), .5),
    "orange": plain("Orange paint", (.62, .17, .035), .5),
    "glow": plain("Orange lights", (1, .22, .025), .5, emit=2.2),
    "lens": plain("Lens glass", (.004, .005, .008), .08),
}
MAT_KEYS = list(MATS)


# ---------------------------------------------------------------- mesh building
def frame(origin, z=(0, 0, 1), up=(0, 0, 1)):
    """Matrix whose local +Z points along `z` and local +Y is as close as possible to `up`."""
    z = Vector(z).normalized()
    up = Vector(up)
    if abs(z.dot(up.normalized())) > .99:
        up = Vector((0, 1, 0))
    x = up.cross(z).normalized()
    y = z.cross(x)
    return Matrix.Translation(origin) @ Matrix((x, y, z)).transposed().to_4x4()


def polar(r, a, z=0.0):
    return Vector((r * math.cos(a), r * math.sin(a), z))


class Part:
    """Collects primitives in local space, then becomes one object."""

    def __init__(self, name, collection, matrix=None):
        self.name, self.collection, self.matrix = name, collection, matrix or Matrix()
        self.v, self.f, self.m, self.uv = [], [], [], []

    def _add(self, verts, faces, uvs, mat, M=None):
        b = len(self.v)
        self.v += [tuple(M @ Vector(p)) for p in verts] if M else [tuple(p) for p in verts]
        k = MAT_KEYS.index(mat)
        for f, u in zip(faces, uvs):
            self.f.append([b + i for i in f])
            self.m.append(k)
            self.uv += u

    def revolve(self, profile, mat, seg=64, a0=0.0, a1=TAU, closed=False, M=None):
        """Profile is (radius, z), travelling up on the outside so that normals face out."""
        full = abs(a1 - a0 - TAU) < 1e-6
        cols = seg if full else seg + 1
        n = len(profile)
        rmax = max(r for r, _ in profile)
        ulen = rmax * (a1 - a0) / TILE
        if full:
            ulen = max(1, round(ulen))
        u0, v0 = random.randrange(8) / 8, random.random()
        length = [v0]
        ring = profile + [profile[0]] if closed else profile
        for p, q in zip(ring, ring[1:]):
            length.append(length[-1] + math.dist(p, q) / TILE)
        verts = [polar(r, a0 + (a1 - a0) * j / seg, z) for j in range(cols) for r, z in profile]
        faces, uvs = [], []
        for j in range(seg):
            j2 = (j + 1) % cols
            ua, ub = u0 + ulen * j / seg, u0 + ulen * (j + 1) / seg
            for i in range(n if closed else n - 1):
                i2 = (i + 1) % n
                c = [(j * n + i, (ua, length[i])), (j2 * n + i, (ub, length[i])),
                     (j2 * n + i2, (ub, length[i + 1])), (j * n + i2, (ua, length[i + 1]))]
                if profile[i][0] < 1e-6:
                    c.pop(1)
                elif profile[i2][0] < 1e-6:
                    c.pop(2)
                faces.append([k for k, _ in c])
                uvs.append([u for _, u in c])
        if closed and not full:
            cap = [(r / TILE, z / TILE) for r, z in profile]
            faces += [list(range(n)), [seg * n + i for i in reversed(range(n))]]
            uvs += [cap, cap[::-1]]
        self._add(verts, faces, uvs, mat, M)

    def ring(self, r0, r1, z0, z1, mat, seg=64, a0=0.0, a1=TAU, M=None, c=None):
        c = min(r1 - r0, z1 - z0) * .18 if c is None else c
        self.revolve([(r1, z0 + c), (r1, z1 - c), (r1 - c, z1), (r0 + c, z1), (r0, z1 - c), (r0, z0 + c),
                      (r0 + c, z0), (r1 - c, z0)], mat, seg, a0, a1, True, M)

    def disc(self, r, z0, z1, mat, seg=48, M=None):
        c = min(r, z1 - z0) * .12
        self.revolve([(0, z0), (r - c, z0), (r, z0 + c), (r, z1 - c), (r - c, z1), (0, z1)], mat, seg, M=M)

    def torus(self, R, r, z, mat, seg=64, n=8, a0=0.0, a1=TAU, M=None):
        self.revolve([(R + r * math.cos(t), z + r * math.sin(t)) for t in (TAU * i / n for i in range(n))],
                     mat, seg, a0, a1, True, M)

    def box(self, centre, size, mat, M=None):
        c, s = Vector(centre), Vector(size) / 2
        v = [c + Vector((x * s.x, y * s.y, z * s.z)) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        off = (random.random(), random.random())
        uvs = []
        for k, f in enumerate(faces):
            ax = [(1, 2), (1, 2), (0, 2), (0, 2), (0, 1), (0, 1)][k]
            uvs.append([(v[i][ax[0]] / TILE + off[0], v[i][ax[1]] / TILE + off[1]) for i in f])
        self._add(v, faces, uvs, mat, M)

    def rod(self, p, q, r, mat, n=8, r2=None, M=None):
        p, q = Vector(p), Vector(q)
        L = (q - p).length
        r2 = r if r2 is None else r2
        F = frame(p, q - p)
        self.revolve([(0, 0), (r, 0), (r2, L), (0, L)], mat, n, M=M @ F if M else F)

    def beam(self, p, q, w, h, mat, up=(0, 0, 1), M=None):
        p, q = Vector(p), Vector(q)
        F = frame((p + q) / 2, q - p, up)
        self.box((0, 0, 0), (w, h, (q - p).length), mat, M @ F if M else F)

    def tube(self, pts, r, mat, sub=8, n=8, M=None):
        """Round tube along a Catmull-Rom spline."""
        p = [Vector(q) for q in pts]
        p = [p[0] * 2 - p[1]] + p + [p[-1] * 2 - p[-2]]
        path = []
        for i in range(1, len(p) - 2):
            a, b, c, d = p[i - 1:i + 3]
            for s in range(sub):
                t = s / sub
                path.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                  + (3 * b - a - 3 * c + d) * t ** 3))
        path.append(p[-2])
        N, verts = None, []
        for i, q in enumerate(path):
            T = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
            N = N or T.orthogonal()
            N = (N - T * N.dot(T)).normalized()
            B = T.cross(N)
            verts += [q + (N * math.cos(t) + B * math.sin(t)) * r for t in (TAU * j / n for j in range(n))]
        faces = [[i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j]
                 for i in range(len(path) - 1) for j in range(n)]
        faces += [list(range(n))[::-1], [(len(path) - 1) * n + j for j in range(n)]]
        self._add(verts, faces, [[(0, 0)] * len(f) for f in faces], mat, M)

    def truss(self, p, q, w, bays, r, mat, up=(0, 0, 1)):
        p, q = Vector(p), Vector(q)
        F, L = frame(p, q - p, up), (q - p).length
        cs = [(-w / 2, -w / 2), (w / 2, -w / 2), (w / 2, w / 2), (-w / 2, w / 2)]
        for i in range(4):
            a, b = cs[i], cs[(i + 1) % 4]
            self.rod((*a, 0), (*a, L), r, mat, 6, M=F)
            for k in range(bays + 1):
                z = L * k / bays
                self.rod((*a, z), (*b, z), r * .7, mat, 5, M=F)
                if k < bays:
                    s, e = (a, b) if (k + i) % 2 else (b, a)
                    self.rod((*s, z), (*e, z + L / bays), r * .6, mat, 5, M=F)

    # ---- dressing
    def plates(self, R, z0, z1, count, mats, t=.10, size=(.5, 2.2), a=(0, TAU)):
        """Curved armour panels standing proud of a cylinder."""
        for _ in range(count):
            h, w = random.uniform(*size), random.uniform(*size) / R
            z = random.uniform(z0, max(z0, z1 - h))
            s = random.uniform(*a)
            self.ring(R - .1, R + t * random.uniform(.5, 1.6), z, min(z + h, z1), random.choice(mats),
                      max(2, int(w * 10)), s, s + w, c=.03)

    def greebles(self, R, z0, z1, count, mats, size=.35, a=(0, TAU)):
        for _ in range(count):
            t = random.uniform(*a)
            M = Matrix.Rotation(t, 4, "Z") @ Matrix.Translation((R, 0, random.uniform(z0, z1)))
            self.box((0, 0, 0), (size * random.uniform(.5, 1.4), size * random.uniform(.5, 2),
                                 size * random.uniform(.4, 2.4)), random.choice(mats), M)

    def lights(self, R, z0, z1, count, size=.16, a=(0, TAU), clusters=True):
        for _ in range(count):
            t, z = random.uniform(*a), random.uniform(z0, z1)
            for k in range(random.choice((1, 2, 3, 5)) if clusters else 1):
                M = Matrix.Rotation(t + k * size * 1.7 / R, 4, "Z") @ Matrix.Translation((R, 0, z))
                self.box((0, 0, 0), (size * .6, size, size * random.choice((1, 1, 2))), "glow", M)

    def build(self, parent=None):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self.v, [], self.f)
        used = sorted(set(self.m))
        for k in used:
            me.materials.append(MATS[MAT_KEYS[k]])
        me.polygons.foreach_set("material_index", [used.index(k) for k in self.m])
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", [c for u in self.uv for c in u])
        me.polygons.foreach_set("use_smooth", [True] * len(self.f))
        me.set_sharp_from_angle(angle=math.radians(32))
        assert not me.validate(), self.name
        ob = bpy.data.objects.new(self.name, me)
        self.collection.objects.link(ob)
        ob.matrix_world = self.matrix
        ob.parent = parent
        return ob


def collection(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c


C_CORE, C_UPPER, C_LOWER, C_ENV = map(collection, ("Core", "Upper ring", "Lower boom", "Camera and lights"))
root = bpy.data.objects.new("Space station", None)
root.empty_display_size = 8
C_CORE.objects.link(root)
parts = []


def part(name, coll, M=None):
    p = Part(name, coll, M)
    parts.append(p)
    return p


# ---------------------------------------------------------------- core
def build_trunk():
    p = part("Trunk", C_CORE)
    R = 3.75
    breaks = [24.5, 17.2, 11.8, 6.8, 1.2, -4.0, -10.6, -17.0, -25.4, -33.6]
    for i, (hi, lo) in enumerate(zip(breaks, breaks[1:])):
        r = R + (0, -.10, .05, -.04)[i % 4]
        p.revolve([(r - .2, lo), (r, lo + .12), (r, hi - .12), (r - .2, hi)], "hull", 96)
        p.ring(r - .3, R + .22, lo - .16, lo + .16, "metal", 96)
        p.ring(r - .3, R + .10, lo + .28, lo + .40, "gun", 96)
        p.torus(R + .28, .07, lo + .5, "metal", 96, 6)
        z = lo + 1.3
        while z < hi - .8:  # thin hoops between the flanges
            p.ring(r - .1, r + .05, z, z + .06, "gun", 96, c=.01)
            z += random.uniform(1.1, 1.9)
        p.plates(r, lo + .5, hi - .3, 30, ("hull",) * 24 + ("dark",), .07, (.4, 1.7))
        p.plates(r, lo + .5, hi - .3, 6, ("black", "gun"), .03, (.2, .45))
        p.greebles(r, lo + .5, hi - .4, 26, ("metal", "gun", "hull", "gun"), .24)
        p.lights(r + .03, lo + .6, hi - .5, 8, .14)
    # conduits running down the shaft
    for a in (-.35, -1.0, -2.55, .8, 1.7, 2.6):
        hi, lo = random.choice(((24, 2), (24, -10), (10, -10), (-17, -33))) if a != -.35 else (-5.5, -12)
        for k in range(2):
            x = polar(R + .20, a + k * .085)
            p.rod(x + Vector((0, 0, lo)), x + Vector((0, 0, hi)), .10, ("metal", "gun")[k])
        for z in np.arange(lo, hi, 2.4):
            p.greebles(R + .15, z, z + .1, 1, ("gun",), .4, (a, a + .09))
    # equipment lockers above the boom, orange panel as in the painting
    p.box(polar(R + .35, -.32, -6.2), (1.0, 1.0, 2.6), "hull")
    p.box(polar(R + .55, -.42, -6.0), (.95, .8, 1.7), "orange")
    p.box(polar(R + .35, -2.35, -9.4), (.9, 1.1, 3.2), "gun")
    p.plates(R, -10.4, -4.4, 6, ("gun", "black"), .12, (.6, 1.4), (-2.3, -1.7))
    # base collar
    p.revolve([(R, -33.8), (4.35, -33.4), (4.35, -34.6), (4.05, -35.0)][::-1], "hull", 96)
    p.ring(3.4, 4.5, -34.3, -33.9, "metal", 96)
    p.revolve([(2.4, -36.1), (4.05, -35.0)], "metal", 96)
    p.greebles(4.35, -34.5, -33.5, 40, ("metal", "gun"), .22)


def build_docking_spike():
    p = part("Docking spike", C_CORE)
    p.revolve([(1.35, -42.0), (1.35, -35.2)], "dark", 32)
    p.lights(1.4, -41, -36, 8, .16)
    for z, r in ((-36.2, 2.6), (-37.4, 2.35), (-40.2, 2.35)):
        p.ring(r - .35, r, z - .16, z + .16, "metal", 48)
    for i in range(12):
        a = TAU * i / 12
        p.beam(polar(2.6, a, -35.2), polar(2.15, a, -40.2), .34, .42, "metal", polar(1, a))
    # gallery with railings
    p.ring(1.2, 2.75, -40.75, -40.4, "hull", 48)
    p.ring(1.2, 2.75, -42.0, -41.7, "hull", 48)
    for z in (-39.9, -39.4):
        p.torus(2.75, .05, z, "metal", 48, 6)
    for i in range(24):
        a = TAU * i / 24
        p.rod(polar(2.75, a, -42), polar(2.75, a, -39.4), .055, "metal", 6)
    p.revolve([(0, -44.0), (.55, -44.0), (.75, -43.5), (1.5, -43.1), (1.6, -42.6), (2.3, -42.0)], "hull", 48)
    p.ring(.4, .9, -44.0, -43.7, "gun", 32)
    p.rod((0, 0, -43.9), (0, 0, -50.4), .30, "metal", 16, .03)
    p.ring(.1, .42, -45.4, -45.2, "gun", 16)


def build_hub():
    p = part("Upper hub", C_CORE)
    p.revolve([(3.6, 24.2), (4.3, 24.7), (4.3, 25.0), (4.75, 25.2), (4.75, 27.2), (4.3, 27.5), (0, 27.7)], "hull", 96)
    p.ring(4.4, 5.05, 25.0, 25.25, "metal", 96)
    p.ring(4.4, 5.05, 27.0, 27.25, "metal", 96)
    p.plates(4.75, 25.3, 26.9, 30, ("dark", "metal", "hull", "black"), .1, (.5, 1.5))
    p.greebles(4.8, 25.3, 27, 60, ("metal", "gun"), .25)
    p.lights(4.85, 25.5, 26.8, 12, .15)
    p.torus(4.9, .05, 28.1, "metal", 64, 6)
    for i in range(28):
        a = TAU * i / 28
        p.rod(polar(4.9, a, 27.2), polar(4.9, a, 28.1), .045, "metal", 5)
    for i in range(18):  # buttresses down to the trunk
        a = TAU * i / 18
        p.beam(polar(4.6, a, 25), polar(3.75, a, 23.2), .2, .25, "metal", polar(1, a))
    for _ in range(22):
        c = polar(random.uniform(1.8, 4.2), random.uniform(0, TAU), 27.9)
        p.box(c, (random.uniform(.3, 1), random.uniform(.3, 1), random.uniform(.4, 1.5)),
              random.choice(("metal", "gun", "hull")))


def build_mast():
    p = part("Command mast", C_CORE)
    # thick stub carrying the sensor dish
    p.revolve([(1.75, 27.4), (1.75, 34.6), (1.5, 35.0), (0, 35.0)], "hull", 48, M=Matrix.Translation((-1.2, 0, 0)))
    s = Part("", None)
    s.plates(1.75, 28, 34.4, 26, ("hull", "metal", "dark"), .08, (.4, 1.3))
    s.lights(1.8, 28, 34, 8, .15)
    for z in (28.6, 30.4, 32.4, 34.2):
        s.ring(1.6, 1.95, z, z + .22, "metal", 48)
    p.v, base = p.v, len(p.v)
    p.v += [(x - 1.2, y, z) for x, y, z in s.v]
    p.f += [[i + base for i in f] for f in s.f]
    p.m += s.m
    p.uv += s.uv
    # stacked tanks on the right
    T = Matrix.Translation((1.9, -.6, 0))
    for z0, z1, r, m in ((27.4, 29.6, 1.35, "hull"), (29.8, 31.6, 1.1, "metal"), (31.9, 34.6, 1.25, "hull"),
                         (34.8, 36.4, .85, "dark"), (36.6, 38.4, .7, "hull")):
        p.disc(r, z0, z1, m, 32, T)
        p.ring(r - .2, r + .14, (z0 + z1) / 2 - .1, (z0 + z1) / 2 + .1, "gun", 32, M=T)
        p.ring(r - .3, r + .1, z1 - .15, z1 + .1, "metal", 32, M=T)
    p.tube([(3.3, -.6, 28), (3.7, -.8, 30), (3.3, -.7, 33), (2.9, -.6, 36)], .14, "metal")
    # lattice tower
    p.truss((.1, .9, 27.6), (.1, .9, 43.4), 2.3, 9, .11, "metal", (0, 1, 0))
    p.box((.1, .9, 36), (1.5, 1.5, 12), "dark")
    for z in (35.4, 39.0, 42.0):
        p.box((.1, .9, z), (3.2, 3.2, .16), "metal")
        for c in ((-1.5, -.7), (1.7, -.7), (-1.5, 2.5), (1.7, 2.5)):
            p.rod((*c, z), (*c, z + .9), .05, "metal", 5)
        for d in (.45, .9):
            p.rod((-1.5, -.7, z + d), (1.7, -.7, z + d), .035, "metal", 5)
            p.rod((-1.5, -.7, z + d), (-1.5, 2.5, z + d), .035, "metal", 5)
            p.rod((1.7, -.7, z + d), (1.7, 2.5, z + d), .035, "metal", 5)
    for i in range(10):
        p.box((.1 + random.uniform(-.5, .5), .1, 34 + i * .8), (.35, .1, .16), "glow")
    p.rod((.1, .9, 43), (.1, .9, 48.8), .16, "metal", 8, .03)
    p.ring(.05, .4, 44.6, 44.75, "metal", 12, M=Matrix.Translation((.1, .9, 0)))
    for x, y, h in ((-1.5, .2, 44.4), (1.8, 1.6, 43.8), (2.5, -.6, 42.8), (1.2, -.4, 45.2)):
        p.rod((x, y, 38), (x, y, h), .07, "metal", 6)
    p.box((2.5, -.6, 43), (.3, .3, 1.7), "pale")


# ---------------------------------------------------------------- drums and arms
def build_arm(name, M, L, r=1.55, coll=C_UPPER):
    p = part(name, coll, M)
    z, i = 3.2, 0
    pattern = (("hull", r * 1.12, 3.0), ("hull", r, 2.6), ("dark", r * .92, 2.4), ("hull", r * 1.05, 3.4))
    while z < L - .2:
        m, rr, h = pattern[i % 4]
        e = min(L, z + h)
        p.revolve([(rr - .15, z), (rr, z + .1), (rr, e - .1), (rr - .15, e)], m, 48)
        p.ring(rr - .3, rr + .16, e - .13, e + .13, "metal", 48)
        p.plates(rr, z + .1, e - .2, 9, ("hull", "hull", "hull", "dark"), .07, (.4, 1.2))
        p.lights(rr + .03, z + .3, e - .3, 3, .14)
        p.greebles(rr, z + .2, e - .2, 10, ("metal", "gun"), .22)
        z, i = e, i + 1
    p.revolve([(.7, 2), (.7, L)], "gun", 24)
    # hand rail / cable tray above, pipes below
    p.rod((0, r + .75, 3.5), (0, r + .75, L), .06, "metal", 6)
    for k in np.arange(4, L, 1.6):
        p.rod((0, r, k), (0, r + .75, k), .045, "metal", 5)
    for x in (-.45, .45):
        p.tube([(x, -3.4, 2.6), (x, -2.6, 4.2), (x, -r - .12, 6.2), (x, -r - .12, L)], .11, "gun")
    for x in (-1, 1):
        p.rod((x * 1.1, 2.3, 3), (x * .9, r * .8, 6.5), .12, "metal")
    return p


def spokes(p, r0, r1, z, n, w, h, mat, z1=None):
    z1 = z if z1 is None else z1
    for i in range(n):
        a = TAU * i / n
        p.beam(polar(r0, a, z), polar(r1, a, z1), w, h, mat)


def drum(p, R, z0, z1, bands, ribs=48):
    """Dark ribbed barrel, open at both ends."""
    n = bands * 2 - 1
    step = (z1 - z0) / n
    for k in range(n):
        a, b = z0 + k * step, z0 + (k + 1) * step
        if k % 2 == 0:
            p.ring(R - 1.1, R, a, b, "dark", 96, c=.18)
            p.ring(R - .2, R + .12, a + .05, a + .2, "gun", 96)
            p.ring(R - .2, R + .12, b - .2, b - .05, "gun", 96)
            p.plates(R, a + .25, b - .25, 26, ("dark", "gun", "dark", "dark"), .05, (.5, 1.9))
            p.lights(R + .06, a + .3, b - .3, 11, .19)
        else:
            p.ring(R - 1.1, R - .45, a - .1, b + .1, "black", 96)
            p.lights(R - .42, a + .1, b - .1, 14, .18)
    for i in range(ribs):
        a = TAU * i / ribs
        p.beam(polar(R - .1, a, z0 + .1), polar(R - .1, a, z1 - .1), .10, .34, "gun", polar(1, a))


def build_right_drum(M):
    p = part("Starboard drum", C_UPPER, M)
    R = 9.0
    drum(p, R, 0, 6.6, 3)
    p.disc(R - .9, .3, .7, "dark", 96)
    p.revolve([(R - 1, .9), (3.2, 2.0), (2.6, 5.5)], "black", 96)
    # outer face: many thin spokes on a shallow cone between hub and rim
    p.torus(R - .25, .26, 6.7, "gun", 96, 8)
    p.torus(R - 1.3, .12, 6.75, "metal", 96, 6)
    p.torus(R * .62, .13, 7.05, "metal", 96, 6)
    p.disc(R - 1.0, 4.6, 5.0, "black", 96)
    p.plates(6.0, 4.9, 5.2, 14, ("dark",), .1)
    for i in range(24):
        a = TAU * i / 24
        p.beam(polar(2.4, a, 7.3), polar(R - .3, a, 6.75), .17, .22, "gun", polar(1, a + math.pi / 2))
        if i % 2 == 0:
            p.beam(polar(3.2, a + .12, 5.1), polar(R - 1, a + .12, 5.1), .5, .3, "dark")
    for _ in range(34):
        a, r = random.uniform(0, TAU), random.uniform(3.6, R - 1.5)
        p.box(polar(r, a, 5.15), (random.uniform(.3, .9), random.uniform(.3, .9), .4),
              random.choice(("gun", "metal", "dark", "gun", "glow")))
    # pale hub
    p.revolve([(3.4, 5.0), (3.4, 6.8), (2.9, 7.4), (2.3, 7.5)], "dark", 64)
    p.ring(2.2, 3.0, 7.1, 7.6, "metal", 64)
    p.disc(2.3, 6.4, 7.7, "gun", 48)
    p.ring(1.05, 1.85, 7.5, 8.3, "pale", 48)
    p.disc(1.1, 7.4, 7.9, "black", 32)
    for a in (.5, 2.4, 4.3):  # clamps gripping the hub
        p.beam(polar(1.7, a, 7.7), polar(4.3, a, 7.3), 1.1, .5, "pale")
        p.box(polar(4.4, a, 7.2), (.7, .7, .6), "orange")
    # mounting collar towards the station, orange tab
    p.revolve([(1.6, -2.2), (2.6, -1.6), (2.9, 0), (4.5, .3)], "hull", 48)
    p.ring(2.2, 3.1, -1.0, -.5, "orange", 48)
    p.box((0, 2.6, -.6), (1.2, .6, 1.9), "orange")
    for i in range(12):
        a = TAU * i / 12
        p.beam(polar(2.5, a, -1.2), polar(R - .8, a, .2), .3, .5, "metal", polar(1, a))


def build_left_drum(M):
    """Big open basket at the far end with a smaller reactor drum in front (towards the station)."""
    p = part("Port reactor basket", C_UPPER, M)
    R = 10.8
    # basket ribs: quarter-ellipse from the rim to the back boss
    prof = lambda t: (R * math.cos(t) ** .75, 2 + 9.5 * math.sin(t))
    ts = [i / 12 * 1.35 for i in range(13)]
    for i in range(22):
        a = TAU * i / 22
        for s, e in zip(ts, ts[1:]):
            (r0, z0), (r1, z1) = prof(s), prof(e)
            p.beam(polar(r0, a, z0), polar(r1, a, z1), .34, .5, "gun", polar(1, a))
    for i, t in enumerate(ts[::2]):
        r, z = prof(t)
        p.ring(r - .35, r + .22, z - .4, z + .4, "dark" if i else "metal", 96)
        p.lights(r + .22, z - .3, z + .3, 12, .2)
    for k in range(3):  # solid armour hoops
        r, z = prof(.12 + k * .27)
        p.ring(r - .25, r + .06, z - .75, z + .75, "dark", 96)
        p.plates(r + .06, z - .7, z + .7, 22, ("dark", "gun", "metal"), .12, (.6, 1.8))
    for a in np.linspace(.35, TAU + .35, 9)[:-1]:  # pale longerons on the outside
        for s, e in zip(ts[:7], ts[1:8]):
            (r0, z0), (r1, z1) = prof(s), prof(e)
            p.beam(polar(r0 + .35, a, z0), polar(r1 + .35, a, z1), .55, .22, "metal", polar(1, a))
    p.disc(4.2, 9.6, 11.8, "dark", 64)
    # core inside the basket
    p.revolve([(4.2, 10.5), (4.2, 3.4), (3.8, 3.0), (2.6, 3.0)][::-1], "dark", 64)
    for z in (3.4, 5.2, 7.0, 8.8):
        p.ring(4.0, 4.6, z, z + .4, "metal" if z < 5 else "gun", 64)
        p.lights(4.3, z + .5, z + 1.6, 10, .22)
    p.ring(5.6, 6.4, 3.6, 5.8, "dark", 64)
    p.ring(6.2, 6.6, 3.5, 3.8, "metal", 64)
    p.lights(6.45, 4, 5.6, 14, .22)
    p.torus(5.3, .22, 3.4, "orange", 64)
    spokes(p, 4.2, R - .3, 4.6, 12, .32, .45, "gun")
    # joining shaft
    p.revolve([(2.7, 3.4), (2.7, -3.4)][::-1], "hull", 48)
    p.greebles(2.7, -1.5, 3, 40, ("metal", "gun", "orange"), .4)
    for z in (-1.0, .6, 2.2):
        p.ring(2.5, 3.1, z, z + .3, "metal", 48)

    q = part("Port reactor drum", C_UPPER, M)
    r = 7.0
    q_z0, q_z1 = -8.2, -2.6
    drum(q, r, q_z0, q_z1, 2, 36)
    q.disc(r - .9, q_z1 - .6, q_z1 - .2, "dark", 64)
    q.disc(r - .9, q_z0 + 1.8, q_z0 + 2.2, "black", 64)
    q.torus(r - .2, .24, q_z0 - .05, "metal", 96)
    q.torus(r * .66, .13, q_z0 + .15, "gun", 64, 6)
    spokes(q, 1.9, r - .2, q_z0 - .1, 16, .2, .3, "metal", q_z0 + .1)
    for i in range(10):
        a = TAU * (i + .5) / 10
        q.beam(polar(2.4, a, q_z0 + 1.6), polar(r - 1.1, a, q_z0 + 1.6), .9, .35, "dark")
        q.box(polar(3.3 + (i % 3) * .8, a + .2, q_z0 + 1.5), (.35, .6, .3), "glow")
    q.revolve([(1.55, q_z0 - 1.8), (2.3, q_z0 - 1.0), (2.3, q_z0 + 2)], "hull", 48)
    q.ring(1.9, 2.5, q_z0 - .7, q_z0 - .3, "orange", 48)
    # square yoke wrapping the drum
    for s in (-1, 1):
        for d in (-1.5, -.5, .5, 1.5):
            q.box((d, s * (r + .35), (q_z0 + q_z1) / 2), (.32, .5, 6.6), "metal")
            q.box((s * (r + .35), d, (q_z0 + q_z1) / 2), (.5, .32, 6.6), "metal")
        for z in np.linspace(q_z0, q_z1, 4):
            q.box((0, s * (r + .35), z), (3.6, .6, .35), "gun")
            q.box((s * (r + .35), 0, z), (.6, 3.6, .35), "gun")
        q.beam((0, s * (r + .2), q_z0 - .3), (0, s * 1.8, q_z0 - 1.2), 1.0, .35, "metal")
        q.beam((0, s * (r + .4), q_z1), (0, s * (R - .2), 2), .8, .35, "metal")


def build_pod(name, M, r, L, coll=C_UPPER):
    """Rear thruster pod: lens-like nose, stepped body, flared cage behind it. +Z is the nose."""
    p = part(name, coll, M)
    p.revolve([(r * .8, -L), (r, -L * .8), (r, 0), (r * .86, .5), (r * .86, 1.3), (r * .7, 1.7)], "dark", 64)
    for k, z in enumerate(np.linspace(-L * .8, 0, 5)):
        p.ring(r - .2, r + .22, z - .16, z + .16, "metal" if k % 2 else "gun", 64)
    p.plates(r, -L * .75, -.2, 34, ("dark", "gun", "metal", "hull"), .12, (.5, 1.5))
    p.lights(r + .1, -L * .75, -.2, 16, .2)
    p.greebles(r, -L * .75, 1, 40, ("gun", "metal"), .3)
    p.ring(r * .55, r * .78, 1.5, 2.1, "metal", 64)
    p.ring(r * .38, r * .55, 1.3, 1.8, "gun", 64)
    p.ring(r * .20, r * .36, 1.4, 1.95, "pale", 48)
    p.disc(r * .55, 1.0, 1.4, "black", 48)
    p.disc(r * .20, 1.3, 1.6, "lens", 32)
    for i in range(16):
        a = TAU * i / 16
        p.beam(polar(r * .72, a, 1.8), polar(r * 1.0, a, .2), .16, .25, "metal", polar(1, a))
    # flared cage at the back
    for i in range(14):
        a = TAU * i / 14
        p.beam(polar(r, a, -L * .7), polar(r * 1.45, a, -L * 1.25), .26, .4, "gun", polar(1, a))
    p.ring(r * 1.32, r * 1.5, -L * 1.36, -L * 1.16, "dark", 64)
    p.ring(r * 1.14, r * 1.24, -L * 1.0, -L * .9, "metal", 64)
    p.lights(r * 1.5, -L * 1.32, -L * 1.2, 10, .2)
    p.box((0, r + .3, -L * .4), (r * .7, .7, L * .6), "hull")
    p.box((r * .8, r * .8, -L * .3), (.7, .7, 1.4), "orange")


def build_top_dish(M):
    p = part("Sensor dish", C_UPPER, M)
    R = 7.4
    # dish frame opens along +Z
    prof = lambda t: (R * math.cos(t) ** .8, -4.6 * math.sin(t))
    ts = [i / 9 * 1.3 for i in range(10)]
    for i in range(28):
        a = TAU * i / 28
        for s, e in zip(ts, ts[1:]):
            (r0, z0), (r1, z1) = prof(s), prof(e)
            p.beam(polar(r0, a, z0), polar(r1, a, z1), .2, .34, "metal" if i % 2 else "gun", polar(1, a))
    for t in ts[::2]:
        r, z = prof(t)
        p.ring(r - .25, r + .2, z - .2, z + .2, "metal", 96)
    p.ring(R - .8, R + .1, -.5, .1, "dark", 96)
    p.ring(R - 1.5, R - .9, -1.2, -.2, "dark", 96)
    p.lights(R + .1, -.4, 0, 14, .18)
    p.disc(R - 1.6, -2.2, -1.8, "black", 64)
    for r in (2.6, 4.0, 5.2):
        p.torus(r, .13, -1.5, "gun", 64, 6)
    spokes(p, 1.6, R - 1.0, -1.4, 20, .16, .25, "gun", -.4)
    for _ in range(26):
        p.box(polar(random.uniform(2, 5.6), random.uniform(0, TAU), -1.7), (.6, .4, .35),
              random.choice(("gun", "metal", "dark", "glow")))
    for i in range(20):  # outer walkway with ladder teeth
        a = TAU * i / 20
        p.beam(polar(R, a, -.2), polar(R + .75, a, -.6), .12, .16, "metal")
    p.torus(R + .75, .07, -.6, "metal", 96, 6)
    # eye on a spindle
    p.revolve([(1.4, -3), (1.4, 3.6)], "dark", 32)
    for z in (0, 1.2, 2.4):
        p.ring(1.2, 1.75, z, z + .35, "metal", 32)
    p.revolve([(1.5, 3.2), (3.0, 4.2), (3.35, 5.0), (3.35, 6.0), (2.9, 6.7), (2.2, 7.0)], "metal", 64)
    p.ring(2.45, 3.5, 5.2, 5.9, "orange", 64)
    p.ring(2.0, 2.75, 6.4, 7.15, "orange", 64)
    p.ring(1.5, 2.1, 6.7, 7.5, "pale", 64)
    p.ring(1.25, 1.6, 6.5, 7.3, "gun", 64)
    p.revolve([(1.4, 6.8), (.9, 7.05), (0, 7.15)], "lens", 48)
    p.greebles(3.3, 4.5, 6.2, 34, ("gun", "metal"), .3)
    p.lights(3.45, 4.6, 6, 8, .18)
    # yoke back to the mast
    p.beam((0, 0, -4.2), (0, -5.0, -3.2), .9, .9, "hull")


def build_upper():
    axis = Vector((.80, -.60, .02)).normalized()
    c = Vector((0, 0, 26.2))
    build_arm("Starboard arm", frame(c, axis), 21.0)
    build_right_drum(frame(c + axis * 23.0, axis))
    left = Vector((-.88, .475, .03)).normalized()
    build_arm("Port arm", frame(c, left), 20.5)
    build_left_drum(frame(c + left * 29.0, left))
    # rear pods hang below the hub on short pylons
    for name, pos, nose, r, L in (
            ("Rear pod port outer", (-11.5, 13.5, 20.6), (.55, -.80, -.1), 3.3, 3.6),
            ("Rear pod port inner", (-6.0, 8.0, 18.2), (.80, -.60, -.05), 3.4, 4.2),
            ("Rear pod starboard", (10.6, 11.0, 19.2), (.38, -.92, 0), 4.1, 3.4),
            ("Rear pod starboard outer", (15.0, 15.0, 19.0), (.85, -.52, 0), 3.0, 2.8)):
        build_pod(name, frame(pos, nose), r, L)
    p = part("Rear pylons", C_UPPER)
    for a, b in (((-2, 3, 25.5), (-11.5, 15, 23.2)), ((-1.5, 3, 22.5), (-6.5, 9, 19)), ((2, 3, 25.5), (11, 12.5, 20.6)),
                 ((2, 3, 21.5), (11, 12.5, 17)), ((10, 12.5, 18), (16, 16.5, 18))):
        p.rod(a, b, .95, "hull", 24)
        for t in (.3, .6, .9):
            q = Vector(a).lerp(Vector(b), t)
            p.ring(.7, 1.15, -.15, .15, "metal", 24, M=frame(q, Vector(b) - Vector(a)))
    for pts in (((-3.6, 0, 25), (-7, 1, 25.4), (-9.3, 4, 22.5), (-8, 7, 18.8)),
                ((-3.6, .4, 24), (-6, 2, 23.6), (-7.5, 5, 21.5), (-6, 7, 19.8)),
                ((3.8, 0, 24.6), (7, 1, 25), (10.6, 4, 22.5), (12, 8.5, 19.5)),
                ((3.8, .3, 23.6), (6, 2, 23.6), (8.2, 5, 21), (9, 9, 18.8))):
        p.tube(pts, .17, "metal", 12)
    # dish on the mast
    d = Vector((.60, -.79, -.05)).normalized()
    build_top_dish(frame(Vector((-5.9, .6, 35.4)), d))
    p.beam((-1.2, 0, 32.6), (-6.4, 1.6, 34.2), 1.6, 1.4, "hull")
    p.beam((-1.2, 0, 29.4), (-7.0, 2.6, 33.0), .5, .5, "metal")


# ---------------------------------------------------------------- lower boom
ZB = -13.8


def build_boom():
    p = part("Boom", C_LOWER)
    y = -3.2
    # collar round the trunk
    p.ring(3.6, 4.5, ZB - 1.4, ZB - 1.0, "metal", 96)
    p.ring(3.6, 4.5, ZB + 1.2, ZB + 1.6, "metal", 96)
    p.ring(3.6, 4.2, ZB - 1.1, ZB + 1.3, "dark", 96)
    p.greebles(4.3, ZB - 1, ZB + 1.2, 60, ("metal", "gun", "hull"), .35)
    # box beam in telescoping sections
    x, i = -13.0, 0
    while x < 21:
        w = random.choice((1.4, 1.9, 2.6, 3.2))
        s = 1 - max(0, abs(x - 2) - 6) * .018
        p.box((x + w / 2, y - .9, ZB + .1), (w - .08, 1.9 * s, 2.0 * s), ("hull", "metal", "hull", "dark")[i % 4])
        p.box((x + w, y - .9, ZB + .1), (.18, 2.2 * s, 2.3 * s), "metal")
        for _ in range(9):
            p.box((x + random.uniform(.1, w), y - .9 - .95 * s, ZB + random.uniform(-.8, 1)),
                  (random.uniform(.2, .8), .22, random.uniform(.1, .4)), random.choice(("gun", "metal", "hull", "black")))
        if i % 2:
            p.box((x + w / 2, y - .95 - .95 * s, ZB + random.uniform(-.4, .6)), (.5, .12, .16), "glow")
        x, i = x + w, i + 1
    for dz in (-1.15, 1.35):
        p.rod((-13, y - 1.7, ZB + dz), (21, y - 1.7, ZB + dz), .13, "metal")
        p.rod((-13, y - .1, ZB + dz), (21, y - .1, ZB + dz), .13, "metal")
    for k in range(18):
        xx = -12.5 + k * 1.95
        p.rod((xx, y - 1.75, ZB - 1.15), (xx + .97, y - 1.75, ZB + 1.35), .06, "gun", 5)
        p.rod((xx + .97, y - 1.75, ZB + 1.35), (xx + 1.95, y - 1.75, ZB - 1.15), .06, "gun", 5)
    # guy wires
    for z in (2.9, 3.05):
        p.rod((-13.5, y - .9, ZB + z), (19.5, y - .9, ZB + z), .05, "metal", 5)
    for xx in (-12.6, -5, 5.5, 19):
        p.rod((xx, y - .9, ZB + .9), (xx, y - .9, ZB + 3.1), .09, "metal", 6)
    # telescope lying on top of the boom
    T = frame((1.0, y - 1.6, ZB + 2.35), (1, 0, 0))
    p.revolve([(0, 0), (.75, 0), (.75, 3.2), (.95, 3.3), (.95, 4.6), (.7, 4.6), (.7, 3.9), (0, 3.9)], "gun", 32, M=T)
    for z in (.5, 1.6, 2.7):
        p.ring(.6, .88, z, z + .2, "metal", 32, M=T)
    p.box((2.2, y - 1.6, ZB + 1.4), (2.6, .9, .7), "metal")
    # pale grapple claws hugging the front
    for s in (0, 1):
        o = Vector((-2.9 + s * 1.5, y - 2.3, ZB))
        p.tube([o + Vector(v) for v in ((.3, 0, 1.4), (-.35, -.5, .5), (-.1, -.7, -.7), (.7, -.4, -1.7))], .24, "pale")
    p.box((-1.9, y - 2.1, ZB + 1.35), (2.6, .5, .4), "pale")
    p.tube([(-13, y, ZB - 1), (-11.5, y - .5, ZB - 3.6), (-9.8, y - .5, ZB - 3), (-9.6, y - .8, ZB - 1)], .08, "metal")


def build_spoked_wheel(M):
    p = part("Spoked wheel", C_LOWER, M)
    R = 7.2
    p.ring(R - .45, R, -2.6, .2, "dark", 96)
    p.ring(R - .5, R + .15, -.1, .3, "gun", 96)
    p.ring(R - .5, R + .15, -2.8, -2.4, "gun", 96)
    p.torus(R - 1.1, .1, 0, "gun", 96, 6)
    p.plates(R, -2.3, -.2, 40, ("dark", "gun", "metal"), .1, (.5, 1.6))
    p.lights(R + .05, -2.2, -.3, 12, .18)
    for z in (-2.5, 0.0):
        for i in range(8):  # paired girders per spoke
            a = TAU * i / 8 + .25
            side = polar(1, a + math.pi / 2)
            for s in (-.24, .24):
                p.beam(polar(.8, a, z) + side * s, polar(R - .4, a, z) + side * s * 1.5, .15, .34,
                       "metal" if z == 0 else "gun")
            if z == 0:
                for k in range(8):
                    c = polar(1.5 + k * .68, a, z)
                    p.beam(c - side * .3, c + side * .3, .09, .2, "metal")
    for i in range(16):
        a = TAU * i / 16 + .05
        p.beam(polar(1, a, -1.6), polar(R - .4, a, -1.6), .14, .2, "gun")
    # louvred orange-lit panels between the spokes on the station side
    for a in (-.35, .02, .4, 2.0, 3.9):
        for k in range(5):
            p.beam(polar(2.3 + k * .75, a - .16, -1.2), polar(2.3 + k * .75, a + .16, -1.2), .34, .1,
                   "orange" if k % 2 and a < 1 else "dark")
    p.disc(1.25, -3.2, .5, "dark", 32)
    p.ring(.6, 1.0, .4, .75, "metal", 32)
    p.disc(.45, .4, .7, "pale", 24)
    p.rod((0, 0, -3), (0, 0, -4.5), .9, "hull", 24)


def build_boom_dish():
    y = -4.1
    p = part("Boom antenna", C_LOWER, frame((21.6, y, ZB + .2), (.93, -.36, 0)))
    r = 3.8
    p.revolve([(0, -.2), (1.2, 0), (2.6, .7), (r, 1.7), (r, 1.95), (2.5, .95), (1.1, .25), (0, .1)], "dark", 64)
    p.torus(r, .15, 1.8, "metal", 64)
    for i in range(16):
        a = TAU * i / 16
        p.beam(polar(.9, a, .3), polar(r, a, 1.95), .1, .14, "metal", polar(1, a))
        p.beam(polar(.9, a, -.2), polar(r, a, 1.6), .16, .3, "metal", polar(1, a))
    p.disc(1.3, -1.6, .5, "gun", 32)
    p.ring(.55, .95, .4, 1.1, "orange", 32)
    p.disc(.5, .4, 1.0, "lens", 24)
    for a in (.8, 2.9, 5.0):
        p.rod(polar(2.6, a, 1.1), (0, 0, 3.0), .06, "metal", 6)
    p.disc(.3, 2.7, 3.2, "pale", 16)
    p.box((0, 4.1, 1.4), (1.3, 1.1, .35), "pale")
    p.box((0, -4.1, 1.4), (1.3, 1.1, .35), "pale")

    q = part("Boom hoop", C_LOWER)
    x = 18.2
    for off in (0, .55):  # open C-shaped hoops
        q.tube([(x + 1.3 + off, y - 1.2, ZB + 3.4), (x - .7 + off, y - 1.5, ZB + 2.3), (x - 1.4 + off, y - 1.6, ZB),
                (x - 1.0 + off, y - 1.5, ZB - 2.8), (x + .3 + off, y - 1.3, ZB - 4.1), (x + 1.5 + off, y - 1.2, ZB - 2.9)],
               .14, "metal")
    for z in (-2.5, -.6, 1.5):
        q.beam((x - 1.3, y - 1.5, ZB + z), (x - .4, y - 1.5, ZB + z), .1, .16, "pale")
    q.rod((x + 1.2, y - 1.2, ZB - 3.2), (x + 1.9, y - 1.2, ZB + 7.2), .17, "metal", 8, .11)
    q.rod((x + 1.73, y - 1.2, ZB + 5.4), (x + 1.9, y - 1.2, ZB + 7.2), .2, "orange", 8)
    q.rod((x + 1.4, y, ZB), (x + 1.4, y - 1.4, ZB), .3, "gun")
    q.tube([(x, y - .8, ZB + 2.4), (x + 2.2, y - 1, ZB + 2.9), (x + 4, y - .8, ZB + 2.2)], .07, "metal")


def build_outriggers():
    p = part("Outriggers", C_LOWER)
    # port crane: two tapering jaws held by struts
    y = -3.0
    tip = Vector((-12.6, y - 1.5, -30.0))
    p.beam((-3.2, y, -28.2), (-8.6, y - 1.0, -29.0), .55, .5, "pale")
    p.beam((-8.4, y - 1.0, -29.0), tip, .85, .7, "hull")
    p.beam((-8.8, y - 1.0, -28.6), (-8.2, y - 1.0, -30.0), .5, .5, "metal")
    p.tube([tip + Vector((.2, 0, .3)), tip + Vector((-.2, 0, -.9)), tip + Vector((1.2, 0, -1.7)),
            tip + Vector((3.1, 0, -2.2))], .27, "pale")
    for k in range(5):
        p.box(tip + Vector((.8 + k * .75, 0, -.35 + k * .06)), (.22, .3, .5), "metal")
    p.rod((-9.5, y - 1.1, -32.1), (-3.4, y, -33.4), .16, "metal")
    p.rod((-9.7, y - 1.1, -29.6), (-3.0, y - .3, -30.8), .13, "metal")
    p.rod((-7.6, y - .9, -29.0), (-3.2, y, -32.0), .11, "metal")
    p.rod((-8.8, y - 1, -29.6), (-9.2, y - 1, -32.1), .13, "metal")
    # wires crossing the front of the trunk
    p.rod((-3.6, -4.4, -30.7), (4.3, -4.4, -31.6), .12, "metal")
    p.rod((-3.4, -4.3, -31.5), (4.3, -4.3, -30.4), .07, "metal", 6)
    p.ring(3.7, 4.25, -31.3, -30.9, "metal", 96)
    # starboard boom and flat radiator
    p.rod((4.0, y, -31.8), (14.4, y - 1.4, -33.6), .14, "metal")
    p.rod((4.0, y, -33.0), (14.0, y - 1.3, -34.0), .07, "metal", 6)
    p.box((14.4, y - 1.4, -33.7), (.25, .5, .9), "pale")
    p.box((10.0, y - 1.4, -34.6), (9.4, 2.2, .28), "pale")
    p.box((10.0, y - 1.4, -34.38), (9.0, 1.2, .2), "dark")
    for x in (6.2, 10, 13.6):
        p.rod((x, y - 1.3, -32.3 - (x - 4) * .17), (x, y - 1.4, -34.5), .06, "metal", 6)
    # clamp bracket on the starboard side
    p.tube([(4.0, -1.5, -28.3), (5.4, -2.2, -28.6), (5.6, -2.2, -31), (4.2, -1.8, -31.8)], .2, "metal")
    p.box((4.4, -1.8, -29.8), (1.1, 1.1, 1.2), "gun")


build_trunk()
build_docking_spike()
build_hub()
build_mast()
build_upper()
build_boom()
build_spoked_wheel(frame((-18.6, -4.6, ZB - .2), (-.50, -.86, 0)))
build_boom_dish()
build_outriggers()
objects = [p.build(root) for p in parts]

# ---------------------------------------------------------------- camera, lights, sky
DIST = 210
cam = bpy.data.objects.new("Painting camera", bpy.data.cameras.new("Painting camera"))
C_ENV.objects.link(cam)
cam.location = (-.3, -DIST, 0)
cam.rotation_euler = (math.pi / 2, 0, 0)
cam.data.sensor_fit = "VERTICAL"
cam.data.sensor_height = 36
cam.data.lens = 36 * DIST / 102.4
cam.data.clip_end = 2000
scene.camera = cam
scene.render.resolution_x, scene.render.resolution_y = 1536, 2048


def sun(name, towards, energy, colour, angle):
    light = bpy.data.lights.new(name, "SUN")
    light.energy, light.color, light.angle = energy, colour, math.radians(angle)
    ob = bpy.data.objects.new(name, light)
    C_ENV.objects.link(ob)
    ob.location = Vector(towards) * 60
    ob.rotation_euler = Vector(towards).to_track_quat("Z", "Y").to_euler()


sun("Key sun", (-.35, -.80, .55), 3.4, (1, .97, .92), 2)
sun("Rim sun", (.85, .45, .25), 2.2, (.85, .90, 1), 4)
sun("Soft fill", (.5, -.8, -.4), .55, (.9, .88, .95), 60)

world = bpy.data.worlds.new("Starfield")
scene.world = world
world.use_nodes = True
nt = world.node_tree
bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
direction = nt.nodes.new("ShaderNodeTexCoord").outputs["Generated"]


def math_node(op, a, b=0.0, c=0.0):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for s, v in zip(n.inputs, (a, b, c)):
        if isinstance(v, (int, float)):
            s.default_value = v
        else:
            nt.links.new(v, s)
    return n.outputs[0]


def smooth(v, a, b):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.interpolation_type = "SMOOTHSTEP"
    n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = a, b
    nt.links.new(v, n.inputs["Value"])
    return n.outputs["Result"]


def add_scaled(base, colour, factor):
    n = nt.nodes.new("ShaderNodeVectorMath")
    n.operation = "MULTIPLY_ADD"
    if isinstance(colour, tuple):
        n.inputs[0].default_value = colour
    else:
        nt.links.new(colour, n.inputs[0])
    nt.links.new(factor, n.inputs[1])
    if isinstance(base, tuple):
        n.inputs[2].default_value = base
    else:
        nt.links.new(base, n.inputs[2])
    return n.outputs[0]


sky = (.0022, .0024, .0034)
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(direction, sep.inputs[0])
noise = nt.nodes.new("ShaderNodeTexNoise")
for k, v in (("Scale", 11), ("Detail", 14), ("Roughness", .66), ("Distortion", .12)):
    noise.inputs[k].default_value = v
nt.links.new(direction, noise.inputs["Vector"])
# dusty band falling from upper left to lower right
dist = math_node("ADD", math_node("MULTIPLY", sep.outputs["X"], .82), math_node("MULTIPLY", sep.outputs["Z"], .57))
band = smooth(math_node("ABSOLUTE", math_node("ADD", dist, .005)), .11, 0)
low = smooth(sep.outputs["Z"], .16, -.22)
dust = math_node("MULTIPLY", math_node("MULTIPLY", band, low), smooth(noise.outputs[0], .40, .72))
sky = add_scaled(sky, (.15, .105, .10), dust)
for scale, size, keep, power in ((330, .17, .62, .7), (130, .11, .78, 2.2), (45, .07, .78, 6.0)):
    v = nt.nodes.new("ShaderNodeTexVoronoi")
    v.inputs["Scale"].default_value = scale
    nt.links.new(direction, v.inputs["Vector"])
    s = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(v.outputs["Color"], s.inputs[0])
    star = math_node("MULTIPLY", smooth(v.outputs["Distance"], size, size * .3), smooth(s.outputs[0], keep, 1))
    sky = add_scaled(sky, (.9 * power, .85 * power, .92 * power), star)
nt.links.new(sky, bg.inputs["Color"])
ambient = nt.nodes.new("ShaderNodeBackground")
ambient.inputs["Color"].default_value = (.045, .045, .052, 1)
mix = nt.nodes.new("ShaderNodeMixShader")
out = next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
nt.links.new(nt.nodes.new("ShaderNodeLightPath").outputs["Is Camera Ray"], mix.inputs[0])
nt.links.new(ambient.outputs[0], mix.inputs[1])
nt.links.new(bg.outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], out.inputs["Surface"])

# ---------------------------------------------------------------- render settings and save
scene.render.engine = "CYCLES"
scene.cycles.samples = 48
scene.cycles.use_denoising = True
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = True
    scene.cycles.device = "GPU"
except Exception as e:  # no Metal: render on the CPU
    print("CPU rendering:", e)
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = .35

for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == "VIEW_3D":
            area.spaces[0].clip_end = 2000
            area.spaces[0].region_3d.view_perspective = "CAMERA"
            area.spaces[0].shading.type = "MATERIAL"

bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "spacestation.blend"), compress=True)
print("SAVED", len(objects), "objects", sum(len(o.data.polygons) for o in objects), "faces")

if "--render" in ARGS:
    scene.render.filepath = os.path.join(HERE, "spacestation_render.png")
    bpy.ops.render.render(write_still=True)
