"""Builds the patchwork scout ship from the concept sheet and saves assets/scout.blend.

    blender --background --factory-startup --python-exit-code 1 --python assets/build_scout.py
    ... -- --render      also renders assets/scout_render.png

Ship space: nose +X, port +Y, up +Z. About 21 units long. Ring angles are in degrees:
0 port, 90 dorsal, 180 starboard, -90 belly.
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
random.seed(77)
rng = np.random.default_rng(77)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.name = "Scout"
root = bpy.data.objects.new("Scout ship", None)
sc.collection.objects.link(root)


def coll(name):
    c = bpy.data.collections.new(name)
    sc.collection.children.link(c)
    return c


HULL, AFT, ENG, GUNS, DETAIL, STAGE = [
    coll(n) for n in ("Hull", "Aft section", "Engines", "Turret", "Detail", "Camera and lights")
]

# ------------------------------------------------------------------ paint
WHITE, GREY, ORANGE, AMBER, RUST, GREEN, BLUE, PALE, DARK = range(9)
PAL = np.array(
    [
        (0.73, 0.72, 0.70), (0.55, 0.56, 0.57), (0.82, 0.41, 0.15), (0.86, 0.57, 0.24), (0.66, 0.28, 0.17),
        (0.25, 0.41, 0.28), (0.29, 0.43, 0.57), (0.52, 0.62, 0.69), (0.15, 0.145, 0.145),
    ],
    np.float32,
)


def noise(h, w, cells_h, cells_w, octaves=3):
    """Smooth value noise in 0..1."""
    out = np.zeros((h, w), np.float32)
    amp = total = 0
    for o in range(octaves):
        gh, gw = max(2, int(cells_h * 2**o)) + 1, max(2, int(cells_w * 2**o)) + 1
        g = rng.random((gh, gw)).astype(np.float32)
        y, x = np.linspace(0, gh - 1.001, h), np.linspace(0, gw - 1.001, w)
        yi, xi = y.astype(int), x.astype(int)
        fy, fx = y - yi, x - xi
        fy, fx = (fy * fy * (3 - 2 * fy))[:, None], (fx * fx * (3 - 2 * fx))[None]
        a = g[yi][:, xi] * (1 - fx) + g[yi][:, xi + 1] * fx
        b = g[yi + 1][:, xi] * (1 - fx) + g[yi + 1][:, xi + 1] * fx
        amp = 0.5**o
        total += amp
        out += (a * (1 - fy) + b * fy) * amp
    return out / total


def voronoi(h, w, cell, warp):
    """Cell id per pixel for warped Voronoi cells `cell` pixels across, plus the seed positions."""
    gh, gw = int(h / cell) + 3, int(w / cell) + 3
    sy, sx = rng.random((gh, gw)), rng.random((gh, gw))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32) / cell
    k = max(2, h / cell * 1.6), max(2, w / cell * 1.6)
    yy += 1 + (noise(h, w, *k) - 0.5) * warp
    xx += 1 + (noise(h, w, *k) - 0.5) * warp
    yi, xi = np.floor(yy).astype(int), np.floor(xx).astype(int)
    best = np.full((h, w), 1e9, np.float32)
    ids = np.zeros((h, w), np.int32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            a, b = np.clip(yi + dy, 0, gh - 1), np.clip(xi + dx, 0, gw - 1)
            d = (a + sy[a, b] - yy) ** 2 + (b + sx[a, b] - xx) ** 2
            m = d < best
            best[m] = d[m]
            ids[m] = (a * gw + b)[m]
    cy = (np.arange(gh)[:, None] + sy - 1) * cell
    cx = (np.arange(gw)[None] + sx - 1) * cell
    return ids, cy.ravel(), cx.ravel()


def edges(ids, width):
    e = np.zeros(ids.shape, bool)
    for r in range(1, width + 1):
        e[:, r:] |= ids[:, r:] != ids[:, :-r]
        e[r:] |= ids[r:] != ids[:-r]
    return e


def paint(name, w, h, ppu, zone, shapes=(), blob=0.8, cell=1.0):
    """Paint a w*h patchwork livery. zone(u, v) -> ({colour: weight}, blob probability), u and v in 0..1.

    Returns a colour image and a height image."""
    ids = np.zeros((h, w), np.int32)
    base = np.zeros((h, w), np.int32)
    n = [0]
    small = 0.32 * ppu

    def pick(weights):
        return random.choices(list(weights), list(weights.values()))[0]

    def split(x, y, ww, hh):
        big = max(ww, hh)
        if big > small and min(ww, hh) > 0.12 * ppu and (big > cell * ppu or random.random() < 0.6):
            f = random.choice((0.33, 0.5, 0.5, 0.67))
            if ww > hh * random.uniform(0.7, 1.5):
                k = int(ww * f)
                split(x, y, k, hh)
                split(x + k, y, ww - k, hh)
            else:
                k = int(hh * f)
                split(x, y, ww, k)
                split(x, y + k, ww, hh - k)
            return
        n[0] += 1
        ids[y : y + hh, x : x + ww] = n[0]
        base[y : y + hh, x : x + ww] = pick(zone((x + ww / 2) / w, (y + hh / 2) / h)[0])

    split(0, 0, w, h)
    # rounded, hand-painted patches sit over the rectangular plating
    vid, cy, cx = voronoi(h, w, blob * ppu, 0.9)
    lut = np.full(len(cy), -1)
    for i in range(len(cy)):
        weights, prob = zone(min(max(cx[i] / w, 0), 1), min(max(cy[i] / h, 0), 1))
        if random.random() < prob:
            lut[i] = pick({c: k for c, k in weights.items() if c not in (WHITE, GREY)} or weights)
    patch = lut[vid]
    on = patch >= 0
    base[on] = patch[on]
    region = np.where(on, 100000 + patch, base)
    ink = edges(ids, 2)
    # hand-placed shapes: (colour, mask function over u, v grids)
    vv, uu = np.mgrid[0:h, 0:w].astype(np.float32)
    vv /= h
    uu /= w
    for i, (c, fn) in enumerate(shapes):
        m = fn(uu, vv)
        base[m] = c
        region[m] = 200000 + i
    del uu, vv
    bold = edges(region, max(3, int(ppu * 0.017)))
    # crackled ink drawing inside the coloured patches
    fid, _, _ = voronoi(h, w, 0.2 * ppu, 1.0)
    crack = edges(fid, 2) & np.isin(base, (ORANGE, RUST, AMBER)) & (noise(h, w, h / ppu, w / ppu) > 0.40)
    col = PAL[base]
    tone = rng.uniform(0.86, 1.08, n[0] + 1).astype(np.float32)[ids]
    ftone = rng.uniform(0.9, 1.08, fid.max() + 1).astype(np.float32)[fid]
    col = col * (tone * np.where(np.isin(base, (ORANGE, RUST, AMBER)), ftone, 1))[..., None]
    fine = np.zeros((h, w), bool)
    for _ in range(int(w * h / ppu**2 * 9)):  # short broken panel seams
        x, y, l = random.randrange(w), random.randrange(h), int(random.uniform(0.08, 0.5) * ppu)
        if random.random() < 0.5:
            fine[y : y + 1, x : x + l] = True
        else:
            fine[y : y + l, x : x + 1] = True
    height = np.full((h, w), 0.75, np.float32) + (tone - 1) * 0.6
    # ports, louvres, stencil lettering
    for _ in range(int(w * h / ppu**2 * 5)):
        x, y = random.randrange(w - ppu // 2), random.randrange(h - ppu // 3)
        r = random.random()
        s = ppu / 100
        if r < 0.4:
            a, b = int(random.uniform(5, 15) * s), int(random.uniform(4, 11) * s)
            col[y : y + b, x : x + a] = 0.045
            height[y : y + b, x : x + a] = 0.1
        elif r < 0.62:
            for k in range(random.randint(3, 7)):
                yy = y + int(k * 4 * s)
                col[yy : yy + int(1.8 * s) + 1, x : x + int(20 * s)] *= 0.2
                height[yy : yy + int(1.8 * s) + 1, x : x + int(20 * s)] = 0.2
        elif r < 0.8:
            for k in range(random.randint(3, 6)):  # glyphs built from random strokes
                gx, g = x + int(k * 6.5 * s), int(4.5 * s)
                t = max(1, int(1.3 * s))
                for q in random.sample(range(5), 3):
                    ys, xs = [(slice(y, y + t), slice(gx, gx + g)), (slice(y + 2 * g - t, y + 2 * g), slice(gx, gx + g)),
                              (slice(y, y + 2 * g), slice(gx, gx + t)), (slice(y, y + 2 * g), slice(gx + g - t, gx + g)),
                              (slice(y + g, y + g + t), slice(gx, gx + g))][q]
                    col[ys, xs] *= 0.15
        else:
            for k in range(random.randint(2, 6)):
                col[y : y + max(2, int(1.8 * s)), x + int(k * 5 * s) : x + int(k * 5 * s) + max(2, int(1.8 * s))] = 0.05
    # wear: grime, streaks along the hull, chipped paint
    g = noise(h, w, h / ppu * 1.2, w / ppu * 1.2, 5)
    col *= (0.42 + 0.92 * g)[..., None]
    streak = noise(h, w, h / ppu * 14, w / ppu * 0.9, 2)
    col *= (1 - 0.55 * np.clip(streak - 0.55, 0, 1) / 0.45)[..., None]
    chip = noise(h, w, h / ppu * 16, w / ppu * 16, 3)
    col[(chip > 0.77) & (base != WHITE)] = PAL[GREY] * 0.9
    col[(chip < 0.22)] *= 0.4
    for m, k, d in ((fine, 0.35, 0.4), (ink, 0.18, 0.25), (crack, 0.2, 0.6), (bold, 0.08, 0.45)):
        col[m] *= k
        height[m] = np.minimum(height[m], d)

    def image(nm, a, data):
        im = bpy.data.images.new(nm, w, h, alpha=False)
        if data:
            im.colorspace_settings.name = "Non-Color"
        px = np.ones((h, w, 4), np.float32)
        px[..., :3] = np.clip(a, 0, 1) if a.ndim == 3 else np.clip(a, 0, 1)[..., None]
        im.pixels.foreach_set(px.ravel())
        im.update()
        im.pack()
        return im

    return image(name + " colour", col, False), image(name + " height", height, True)


def principled(name, rough, metal):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m, b


def plain(name, rgb, rough=0.55, metal=0.0, emit=0):
    m, b = principled(name, rough, metal)
    b.inputs["Base Color"].default_value = (*rgb, 1)
    m.diffuse_color = (*rgb, 1)
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


def textured(name, images, rough=0.6, metal=0.0, bump=0.02):
    m, b = principled(name, rough, metal)
    nt = m.node_tree
    a = nt.nodes.new("ShaderNodeTexImage")
    a.image = images[0]
    hgt = nt.nodes.new("ShaderNodeTexImage")
    hgt.image = images[1]
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Distance"].default_value = bump
    bp.inputs["Strength"].default_value = 0.7
    nt.links.new(a.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(hgt.outputs["Color"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    a.location, hgt.location, bp.location = (-600, 200), (-600, -150), (-250, -150)
    return m


# hull livery is painted for the hull: u runs tail to nose, v is the ring angle from the belly round
HX0, HX1 = -3.1, 10.45
ang = lambda v: v * 360 - 90
hx = lambda u: HX0 + u * (HX1 - HX0)


def hull_zone(u, v):
    x = hx(u)
    if x > 7.6:
        return {BLUE: 6, PALE: 1.5, ORANGE: 1.2, RUST: 1, GREEN: 0.8, WHITE: 0.4}, 0.35
    if x > 6.3:
        return {WHITE: 4, PALE: 1, GREEN: 1.5, AMBER: 1.2, ORANGE: 1, BLUE: 0.6}, 0.35
    if x > 3.6:
        return {ORANGE: 4, AMBER: 3, RUST: 3, GREY: 0.7, WHITE: 0.4}, 0.6
    if x > 2.9:
        return {WHITE: 5, GREY: 1.5, PALE: 0.8, GREEN: 0.8}, 0.12
    top = 35 < ang(v) < 145
    return {WHITE: 11, GREY: 4, ORANGE: 1.2, RUST: 1.0, GREEN: 0.6, BLUE: 0.8, AMBER: 0.4}, 0.06 if top else 0.27


def cloud(x0, x1, a0, a1, wob=4):
    ph = random.random() * 6

    def fn(u, v):
        x, a = hx(u), ang(v)
        mid = (a0 + a1) / 2
        t = np.clip((x - x0) / (x1 - x0), 0, 1)
        half = (a1 - a0) / 2 * np.sqrt(np.clip(1 - (2 * t - 1) ** 6, 0, 1)) + wob * np.sin(x * 5.5 + ph) * 0.6
        return (np.abs(a - mid) < half) & (x > x0) & (x < x1)

    return fn


band = lambda x0, x1: lambda u, v: (hx(u) > x0) & (hx(u) < x1)
LIVERY = [
    (ORANGE, band(7.55, 7.78)),
    (WHITE, band(6.3, 6.62)),
    (GREEN, cloud(-1.3, 2.9, 1, 10, 3)),
    (GREEN, cloud(1.3, 2.75, -16, 8, 3)),
    (BLUE, cloud(2.05, 2.7, 13, 30, 0)),
    (AMBER, cloud(1.15, 2.1, 21, 33, 0)),
    (RUST, cloud(0.4, 1.2, 23, 35, 0)),
    (ORANGE, cloud(-2.7, -1.9, -38, -8, 3)),
    (BLUE, cloud(-0.5, 3.6, 150, 158, 2)),
    (BLUE, cloud(1.0, 1.7, 118, 156, 3)),
    (AMBER, cloud(-0.6, 0.9, 134, 147, 2)),
    (GREEN, cloud(-1.8, 2.4, 186, 200, 5)),
]
M_HULL = textured("Hull patchwork", paint("Hull", 4096, 3072, 300, hull_zone, LIVERY))
M_WHITE = textured("White patchwork", paint("White", 2048, 2048, 300, lambda u, v: (
    {WHITE: 11, GREY: 5, PALE: 1.2, ORANGE: 1.2, RUST: 0.7, GREEN: 0.8, BLUE: 0.8}, 0.13), cell=0.8, blob=0.6))
M_BLUE = textured("Blue patchwork", paint("Blue", 1024, 1024, 300, lambda u, v: (
    {BLUE: 5, PALE: 2, WHITE: 2, GREEN: 2, ORANGE: 1.6, RUST: 1}, 0.3), cell=0.8, blob=0.6))
M_ORANGE = textured("Orange patchwork", paint("Orange", 2048, 2048, 300, lambda u, v: (
    {ORANGE: 8, RUST: 5, AMBER: 2.0, GREY: 0.7, BLUE: 0.4}, 0.25), cell=0.7, blob=0.5))
M_DARK = textured("Dark plating", paint("Dark", 1024, 1024, 300, lambda u, v: ({DARK: 30, RUST: 0.4}, 0.0), cell=0.7),
                  rough=0.42, metal=0.45)
def grubby(name, rgb, rough, metal):
    """Plain paint broken up by object-space noise, so frames and pipes do not look factory fresh."""
    m, b = principled(name, rough, metal)
    m.diffuse_color = (*rgb, 1)
    nt = m.node_tree
    tc, no, mx = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "TexNoise", "ValToRGB"))
    no.inputs["Scale"].default_value, no.inputs["Detail"].default_value = 5, 8
    mx.color_ramp.elements[0].position, mx.color_ramp.elements[1].position = 0.38, 0.62
    mx.color_ramp.elements[0].color = (*(c * 0.18 for c in rgb), 1)
    mx.color_ramp.elements[1].color = (*rgb, 1)
    nt.links.new(tc.outputs["Object"], no.inputs["Vector"])
    nt.links.new(no.outputs[0], mx.inputs[0])
    nt.links.new(mx.outputs[0], b.inputs["Base Color"])
    return m


M_STEEL = grubby("Bare steel", (0.34, 0.33, 0.32), 0.45, 0.5)
M_PALE = grubby("Pale frame", (0.40, 0.39, 0.37), 0.65, 0)
M_GUN = plain("Gunmetal", (0.045, 0.043, 0.042), 0.4, 0.6)
M_BLACK = plain("Void", (0.008, 0.008, 0.009), 0.8)
M_GLASS = plain("Glass", (0.012, 0.016, 0.022), 0.06)
M_ORG = grubby("Orange trim", (0.58, 0.15, 0.03), 0.6, 0)
M_COPPER = plain("Heated tip", (0.9, 0.42, 0.2), 0.3, 0.8)
TILE = {M_WHITE: 6.83, M_ORANGE: 6.83, M_BLUE: 3.41, M_DARK: 3.41}


# ------------------------------------------------------------------ geometry helpers
def mesh(name, verts, faces, mats, col, uvs=None, smooth=True, midx=None, sharp=35):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    for m in mats if isinstance(mats, (list, tuple)) else [mats]:
        me.materials.append(m)
    layer = me.uv_layers.new(name="UVMap")
    if uvs:
        for p in me.polygons:
            for k, li in enumerate(p.loop_indices):
                layer.data[li].uv = uvs[p.index][k]
    if midx:
        me.polygons.foreach_set("material_index", midx)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if smooth:
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(sharp):
                e.smooth = False
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    o.parent = root
    col.objects.link(o)
    return o


def pchip(xs, ys):
    """Monotone cubic interpolation: smooth hull lines with no overshoot."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    h, d = np.diff(xs), np.diff(ys) / np.diff(xs)
    m = np.concatenate(([d[0]], [0 if a * b <= 0 else 2 * a * b / (a + b) for a, b in zip(d, d[1:])], [d[-1]]))

    def f(x):
        i = min(max(int(np.searchsorted(xs, x)) - 1, 0), len(h) - 1)
        t = (x - xs[i]) / h[i]
        return ((2 * t**3 - 3 * t**2 + 1) * ys[i] + (t**3 - 2 * t**2 + t) * h[i] * m[i]
                + (3 * t**2 - 2 * t**3) * ys[i + 1] + (t**3 - t**2) * h[i] * m[i + 1])

    return f


class Body:
    """A body of revolution-ish form along X from sections (x, y, z, ry, rz, squareness), nose to tail in any order."""

    def __init__(self, secs, linear=False):
        secs = sorted(secs)
        self.xs = [s[0] for s in secs]
        col = lambda k: [s[k] if len(s) > k else 2 for s in secs]
        mk = (lambda a, b: lambda x: float(np.interp(x, a, b))) if linear else pchip
        self.f = [mk(self.xs, col(k)) for k in range(1, 6)]
        self.linear = linear

    def at(self, x, deg, off=0.0):
        y, z, ry, rz, q = (f(x) for f in self.f)
        t = math.radians(deg)
        c, s = math.cos(t), math.sin(t)
        if abs(q - 2) > 1e-3:
            c, s = (math.copysign(abs(k) ** (2 / q), k) for k in (c, s))
        return Vector((x, y + (ry + off) * c, z + (rz + off) * s))


def shell(name, body, mat, col, cuts=(), n=72, step=0.16, wall=0.07, inner=None, hull_uv=False, caps=False,
          frame=None, frame_r=0.026):
    """Skin a Body, leaving real openings at cuts [(x0, x1, deg0, deg1)] with a frame round each."""
    x0, x1 = body.xs[0], body.xs[-1]
    xs = {round(x, 4) for c in cuts for x in c[:2]} | set(round(x, 4) for x in body.xs)
    if not body.linear:
        for x in np.linspace(x0, x1, max(2, int((x1 - x0) / step))):
            if all(abs(x - k) > step * 0.35 for k in xs):
                xs.add(round(float(x), 4))
    xs = sorted(xs)
    norm = lambda a: (a + 90) % 360 - 90
    an = {round(norm(a), 3) for c in cuts for a in c[2:4]}
    for a in np.arange(n) * 360 / n - 90:
        if all(abs(a - k) > 1.2 for k in an):
            an.add(round(float(a), 3))
    an = sorted(an)
    k = len(an)
    V = [body.at(x, a) for x in xs for a in an]
    F, U = [], []
    rad = max(body.f[3](x) for x in body.xs)
    T = TILE.get(mat, 1)
    ou, ov = random.random(), random.random()

    def uv(x, a):
        if hull_uv:
            return ((x - HX0) / (HX1 - HX0), (a + 90) / 360)
        return (x / T + ou, math.radians(a) * rad / T + ov)

    for i in range(len(xs) - 1):
        xm = (xs[i] + xs[i + 1]) / 2
        for j in range(k):
            a, b = an[j], an[(j + 1) % k] + (360 if j == k - 1 else 0)
            am = (a + b) / 2
            if any(c[0] < xm < c[1] and (am - c[2]) % 360 < (c[3] - c[2]) for c in cuts):
                continue
            j2 = (j + 1) % k
            F.append((i * k + j, i * k + j2, (i + 1) * k + j2, (i + 1) * k + j))
            U.append((uv(xs[i], a), uv(xs[i], b), uv(xs[i + 1], b), uv(xs[i + 1], a)))
    if caps:
        for i in (0, len(xs) - 1):
            F.append(tuple(range(i * k, i * k + k)))
            U.append(tuple(uv(xs[i], a) for a in an))
    o = mesh(name, V, F, [mat, inner or M_GUN], col, U)
    if wall:
        s = o.modifiers.new("Skin thickness", "SOLIDIFY")
        s.thickness, s.offset, s.material_offset = wall, -1, 1
        s.material_offset_rim = 1
    for i, (cx0, cx1, a0, a1) in enumerate(cuts):
        m = max(2, int((a1 - a0) / 5))
        w = max(2, int((cx1 - cx0) / 0.15))
        loop = [body.at(cx0, a0 + (a1 - a0) * t / m) for t in range(m)]
        loop += [body.at(cx0 + (cx1 - cx0) * t / w, a1) for t in range(w)]
        loop += [body.at(cx1, a1 + (a0 - a1) * t / m) for t in range(m)]
        loop += [body.at(cx1 + (cx0 - cx1) * t / w, a0) for t in range(w)]
        tube(f"{name} opening {i}", loop, frame_r, frame or M_PALE, col, n=6, closed=True)
    return o


def solid(name, secs, mat, col, n=48, linear=False, **k):
    return shell(name, Body(secs, linear), mat, col, n=n, wall=0, caps=True, **k)


def curve(pts, sub):
    p = [Vector(q) for q in pts]
    p = [p[0] * 2 - p[1]] + p + [p[-1] * 2 - p[-2]]
    out = []
    for i in range(1, len(p) - 2):
        for s in range(sub):
            t = s / sub
            a, b, c, d = p[i - 1 : i + 3]
            out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t**3))
    return out + [p[-2]]


def tube(name, pts, r, mat, col, sub=1, n=10, closed=False):
    q = curve(pts, sub) if sub > 1 else [Vector(p) for p in pts]
    rad = r if isinstance(r, (list, tuple)) else [r] * len(pts)
    N, V, F, U = None, [], [], []
    L = len(q)
    length = 0
    lens = []
    T = TILE.get(mat, 1)
    for i, p in enumerate(q):
        d = q[(i + 1) % L] - q[i - 1] if closed else q[min(i + 1, L - 1)] - q[max(i - 1, 0)]
        d.normalize()
        if N is None:
            N = d.orthogonal().normalized()
        N = (N - d * N.dot(d)).normalized()
        B = d.cross(N)
        f = i / max(1, L - 1) * (len(rad) - 1)
        a = min(int(f), len(rad) - 2)
        rr = rad[a] + (rad[a + 1] - rad[a]) * (f - a)
        V += [p + (N * math.cos(t) + B * math.sin(t)) * rr for t in (2 * math.pi * j / n for j in range(n))]
        length += (p - q[i - 1]).length if i else 0
        lens.append(length)
    for i in range(L if closed else L - 1):
        i2 = (i + 1) % L
        for j in range(n):
            j2 = (j + 1) % n
            F.append((i * n + j, i * n + j2, i2 * n + j2, i2 * n + j))
            u0, u1, v0, v1 = lens[i] / T, lens[i2] / T, j / n, (j + 1) / n
            U.append(((u0, v0), (u0, v1), (u1, v1), (u1, v0)))
    if not closed:
        for i in (0, L - 1):
            F.append(tuple(range(i * n, i * n + n)))
            U.append(((0, 0),) * n)
    return mesh(name, V, F, mat, col, U)


def boxes(name, items, mats, col, bevel=0.0):
    """items: (centre, half-axis x, half-axis y, half-axis z, material index)"""
    V, F, U, M = [], [], [], []
    for c, ax, ay, az, mi in items:
        b = len(V)
        V += [Vector(c) + ax * i + ay * j + az * k for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
        T = TILE.get((mats if isinstance(mats, list) else [mats])[mi], 1)
        ou, ov = random.random(), random.random()
        for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
            q = [V[b + i] for i in f]
            e = ((q[1] - q[0]).length / T, (q[2] - q[1]).length / T)
            F.append(tuple(b + i for i in f))
            U.append(((ou, ov), (ou + e[0], ov), (ou + e[0], ov + e[1]), (ou, ov + e[1])))
            M.append(mi)
    o = mesh(name, V, F, mats, col, U, smooth=False, midx=M)
    if bevel:
        m = o.modifiers.new("Bevel", "BEVEL")
        m.width, m.segments = bevel, 1
    return o


X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def box(name, c, sx, sy, sz, mat, col, bevel=0.03):
    return boxes(name, [(c, X * sx / 2, Y * sy / 2, Z * sz / 2, 0)], mat, col, bevel)


def prism(name, prof, y0, y1, mat, col, bevel=0.04):
    """Extrude an (x, z) profile from y0 to y1."""
    n, T = len(prof), TILE.get(mat, 1)
    V = [(x, y, z) for y in (y0, y1) for x, z in prof]
    F = [tuple(range(n)), tuple(range(n, 2 * n))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    face = tuple((x / T, z / T) for x, z in prof)
    U = [face, face]
    for i in range(n):
        x0, x1 = prof[i][0], prof[(i + 1) % n][0]
        U.append(((x0 / T, y0 / T), (x1 / T, y0 / T), (x1 / T, y1 / T), (x0 / T, y1 / T)))
    o = mesh(name, V, F, mat, col, U, smooth=False)
    m = o.modifiers.new("Bevel", "BEVEL")
    m.width, m.segments = bevel, 2
    return o


def greebles(name, body, count, xr, ar, size, height, mats, weights, col, off=0.0):
    it = []
    for _ in range(count):
        x, a = random.uniform(*xr), random.uniform(*ar)
        p = body.at(x, a, off)
        t = (body.at(x, a + 2, off) - body.at(x, a - 2, off)).normalized()
        l = (body.at(min(x + 0.05, xr[1]), a, off) - body.at(max(x - 0.05, xr[0]), a, off)).normalized()
        nrm = l.cross(t).normalized()
        it.append((p, l * size * random.uniform(0.4, 1.8), t * size * random.uniform(0.25, 0.8),
                   nrm * height * random.uniform(0.4, 1), random.choices(range(len(mats)), weights)[0]))
    return boxes(name, it, mats, col)


def ring(name, body, x, w, off, mat, col, h=0.05, n=64, a=(0, 360)):
    """A raised band round a body."""
    full = a[1] - a[0] >= 360
    m = n if full else n + 1
    an = [a[0] + (a[1] - a[0]) * i / n for i in range(m)]
    V = [body.at(x + dx, t, o) for dx, o in ((-w / 2, off), (-w / 2, off + h), (w / 2, off + h), (w / 2, off)) for t in an]
    F = [(r * m + i, r * m + (i + 1) % m, ((r + 1) % 4) * m + (i + 1) % m, ((r + 1) % 4) * m + i)
         for r in range(4) for i in range(m if full else m - 1)]
    if not full:
        F += [(0, m, 2 * m, 3 * m), (m - 1, 2 * m - 1, 3 * m - 1, 4 * m - 1)]
    return mesh(name, V, F, mat, col, None)


def truss(name, a, b, w, h, bays, r, mat, col, taper=1.0):
    """Four-rail lattice girder from a to b."""
    a, b = Vector(a), Vector(b)
    d = (b - a).normalized()
    s = d.cross(Z).normalized()
    up = s.cross(d)
    k = lambda t, i: a.lerp(b, t) + (s * w * (1, 1, -1, -1)[i] + up * h * (1, -1, -1, 1)[i]) / 2 * (1 + (taper - 1) * t)
    for i in range(4):
        tube(f"{name} rail {i}", [k(0, i), k(1, i)], r, mat, col, n=6)
    for j in range(bays + 1):
        t = j / bays
        for i in range(4):
            tube(f"{name} brace", [k(t, i), k(t, (i + 1) % 4)], r * 0.7, mat, col, n=5)
            if j < bays:
                tube(f"{name} diagonal", [k(t, i), k((j + 1) / bays, (i + 1) % 4)], r * 0.6, mat, col, n=5)


# ------------------------------------------------------------------ main hull
hull = Body([
    (10.45, 0, -0.18, 0.22, 0.2), (10.1, 0, -0.14, 0.5, 0.46), (9.4, 0, -0.08, 0.85, 0.82), (8.4, 0, -0.05, 1.13, 1.12),
    (7.3, 0, -0.02, 1.35, 1.36), (6.3, 0, 0, 1.55, 1.55), (4.8, 0, 0, 1.78, 1.76), (3.2, 0, 0, 1.93, 1.9),
    (1.0, 0, 0, 2.0, 1.94), (-1.2, 0, 0.03, 1.93, 1.88), (-3.1, 0, 0.08, 1.72, 1.7),
])


def part(body, x0, x1, n=14):
    return Body([(x, *(f(x) for f in body.f)) for x in np.linspace(x0, x1, n)])


nose_cuts = [(7.85, 8.65, 22, 56), (7.85, 8.65, 124, 158), (7.9, 8.6, 64, 116)]
shell("Nose hull", part(hull, 6.28, 10.45), M_HULL, HULL, nose_cuts, n=96, hull_uv=True)
hull_cuts = [
    (4.05, 5.95, 20, 48), (4.05, 5.95, 52, 80), (4.05, 5.95, 100, 128), (4.05, 5.95, 132, 160),  # upper bay
    (5.2, 5.95, -15, -3), (5.2, 5.95, -30, -17), (5.2, 5.95, -46, -32),  # port ladder of open panels
    (4.4, 5.9, 186, 202), (4.4, 5.9, 205, 221),
    (2.95, 3.35, 18, 28), (2.75, 3.3, 38, 48), (1.05, 1.4, -8, 0), (-0.5, 0.15, -11, -2), (0.45, 0.8, -7, -3),
    (-2.75, -1.75, -4, 15), (-2.75, -1.75, 18, 40),  # port aft bay, engine visible through it
    (-2.75, -1.1, 140, 163), (-2.75, -1.1, 166, 184), (-2.75, -1.1, 187, 205),
    (1.9, 3.0, 164, 174), (0.2, 1.4, 164, 174), (-1.4, -0.6, -34, -26),
]
shell("Main hull", part(hull, -3.1, 6.1, 24), M_HULL, HULL, hull_cuts, n=108, hull_uv=True)
solid("Nose tip", [(10.42, 0, -0.18, 0.25, 0.23), (10.62, 0, -0.18, 0.2, 0.17), (10.95, 0, -0.2, 0.035, 0.03)], M_GUN, HULL)
for i in range(6):
    a = i * 60 + 20
    tube("Nose probe", [hull.at(10.35, a), Vector((11.0, 0, -0.2)) + (hull.at(10.35, a) - Vector((10.35, 0, -0.18))) * 0.15],
         0.022, M_STEEL, HULL, n=6)

# structure showing through the openings
core = Body([(x, 0, f[1](x), f[2](x) * 0.74, f[3](x) * 0.74) for f in [hull.f] for x in np.linspace(-3.0, 7.6, 16)])
shell("Pressure core", core, M_DARK, HULL, wall=0, caps=True, n=64)
greebles("Core machinery", core, 420, (-2.9, 6.2), (-60, 240), 0.11, 0.13, [M_GUN, M_DARK, M_STEEL, M_ORG], [6, 5, 1.6, 1], HULL)
for i, x in enumerate(np.arange(-2.6, 6.3, 0.62)):
    ring("Frame rib", core, float(x), 0.07, 0.0, M_GUN, HULL, h=hull.f[2](x) * 0.2)
for i in range(16):
    a = i * 22.5 + 8
    tube("Stringer", [hull.at(x, a, -0.2) for x in np.linspace(-2.9, 6.0, 8)], 0.03, M_STEEL if i % 3 else M_ORG, HULL, n=6)
for x, w, m in ((6.19, 0.2, M_GUN), (6.32, 0.06, M_PALE), (6.05, 0.06, M_PALE)):
    ring("Collar", hull, x, w, -0.09 if m is M_GUN else -0.02, m, HULL)
for x, m in ((3.62, M_PALE), (-1.62, M_PALE), (-3.06, M_STEEL), (7.78, M_PALE), (10.12, M_GUN)):
    ring("Hull band", hull, x, 0.07, -0.01, m, HULL, h=0.035)
# cockpit: glazing set behind the forward openings
glass = Body([(x, 0, hull.f[1](x), hull.f[2](x) - 0.12, hull.f[3](x) - 0.12) for x in np.linspace(7.8, 8.7, 5)])
shell("Cockpit glazing", glass, M_GLASS, HULL, wall=0, n=64)
for a in (39, 90, 141):
    tube("Canopy bar", [hull.at(x, a) for x in (7.85, 8.25, 8.65)], 0.025, M_PALE, HULL, n=6)
for a0, a1 in ((20, 80), (100, 160)):
    tube("Bay arch", [hull.at(4.95, a) for a in range(a0, a1 + 1, 6)], 0.05, M_PALE, HULL, n=8)

# raised plates and pipework
clear = lambda x, a: not any(c[0] - 0.12 < x < c[1] + 0.12 and (a - c[2] + 4) % 360 < c[3] - c[2] + 8 for c in hull_cuts + nose_cuts)
it = []
while len(it) < 520:
    x, a = random.uniform(-2.9, 7.4), random.uniform(-80, 260)
    if not clear(x, a) or 5.9 < x < 6.45:
        continue
    p = hull.at(x, a)
    t = (hull.at(x, a + 2) - hull.at(x, a - 2)).normalized()
    l = (hull.at(x + 0.05, a) - hull.at(x - 0.05, a)).normalized()
    s = random.choice((0.02, 0.03, 0.04, 0.07))
    it.append((p, l * s * random.uniform(0.8, 2.6), t * s * random.uniform(0.6, 1.4), l.cross(t) * random.uniform(0.015, 0.045),
               random.choices(range(5), (4, 2, 2, 1, 1.4))[0]))
boxes("Hull fittings", it, [M_PALE, M_STEEL, M_GUN, M_ORG, M_BLACK], DETAIL)
for a, x0, x1, r in ((0.5, -1.6, 3.5, 0.022), (-14, -0.9, 0.9, 0.022), (49, -2.6, 2.6, 0.03), (52, -2.2, 1.2, 0.02), (131, -2.8, 3.4, 0.045),
                     (134.5, -2.8, 3.4, 0.045), (138, -2.8, 2.6, 0.03), (180, -0.9, 3.8, 0.028), (209, -1.0, 4.2, 0.028), (76, -2.9, 1.0, 0.035), (104, -2.9, 1.0, 0.035)):
    tube("Conduit", [hull.at(x, a, 0.03) for x in np.linspace(x0, x1, 12)], r, M_PALE, DETAIL, n=7)
# starboard dorsal fairing with louvres, from the side elevation
fair = Body([(4.3, -1.35, 1.0, 0.05, 0.05), (3.4, -1.4, 1.05, 0.3, 0.26), (0.5, -1.45, 1.08, 0.4, 0.36), (-2.2, -1.4, 1.1, 0.36, 0.36), (-3.3, -1.3, 1.1, 0.28, 0.3)])
shell("Starboard fairing", fair, M_BLUE, HULL, [(-2.6, -1.6, 120, 190), (0.6, 1.5, 130, 180), (-0.6, 0.3, 130, 180)], n=40)
solid("Fairing core", [(3.2, -1.4, 1.05, 0.2, 0.17), (-3.4, -1.3, 1.1, 0.2, 0.2)], M_DARK, HULL, n=24)

# ------------------------------------------------------------------ side cage pod (port)
pod = Body([(3.35, 1.72, -1.28, 0.08, 0.08), (3.2, 1.72, -1.28, 0.32, 0.34), (2.8, 1.74, -1.3, 0.56, 0.6), (2.0, 1.76, -1.33, 0.7, 0.76),
            (0.4, 1.74, -1.36, 0.72, 0.78), (-0.9, 1.66, -1.3, 0.6, 0.66)])
shell("Pod cowl", part(pod, 1.95, 3.35, 8), M_WHITE, HULL, n=48)
shell("Pod drum", Body([(x, pod.f[0](x), pod.f[1](x), pod.f[2](x) * 0.66, pod.f[3](x) * 0.66) for x in np.linspace(-0.85, 2.4, 7)]),
      M_DARK, HULL, wall=0, caps=True, n=40)
for x in (1.95, 1.3, 0.6, -0.1, -0.85):
    ring("Pod hoop", pod, x, 0.07, -0.03, M_PALE, HULL, h=0.07, n=40)
for a in range(-150, 91, 30):
    tube("Pod stringer", [pod.at(x, a) for x in np.linspace(-0.85, 1.95, 6)], 0.035, M_PALE if a % 60 else M_STEEL, HULL, n=6)
greebles("Pod machinery", pod, 90, (-0.8, 1.9), (-140, 80), 0.08, 0.1, [M_GUN, M_STEEL, M_ORG], [6, 2, 1], HULL, off=-0.22)
tube("Pod fuel line", [(0.3, 2.35, -0.85), (-0.35, 2.4, -1.0), (-0.6, 2.35, -1.5), (-0.2, 2.2, -2.05), (0.2, 1.9, -2.2)], 0.035, M_COPPER, HULL, sub=6, n=8)

# ------------------------------------------------------------------ ventral boom
boom = Body([(9.4, 0.25, -1.88, 0.16, 0.12, 4), (8.6, 0.25, -1.9, 0.26, 0.19, 4), (5.0, 0.2, -1.98, 0.42, 0.27, 4), (1.5, 0.1, -2.0, 0.6, 0.36, 4),
             (-1.5, 0.0, -1.9, 0.55, 0.36, 4), (-3.0, 0, -1.65, 0.3, 0.2, 4)], linear=False)
shell("Ventral boom", boom, M_WHITE, HULL, [(8.0, 8.55, -25, 25), (8.75, 9.2, -25, 25), (5.2, 5.6, -28, 28), (8.0, 8.55, 155, 205)], n=40, frame_r=0.025)
solid("Boom core", [(9.35, 0.25, -1.88, 0.1, 0.07, 4), (0, 0.1, -2.0, 0.3, 0.2, 4)], M_DARK, HULL, n=20)
truss("Boom hanger", (7.2, 0.2, -1.55), (5.0, 0.2, -1.72), 0.42, 0.34, 5, 0.025, M_GUN, HULL)
for x in (7.0, 6.4, 5.8):
    tube("Boom strut", [(x, 0.2, -1.8), hull.at(x - 0.2, -84)], 0.05, M_GUN, HULL, n=8)
greebles("Boom fittings", boom, 60, (0, 9.0), (-30, 215), 0.06, 0.035, [M_STEEL, M_GUN, M_ORG], [3, 4, 1], DETAIL)


# ------------------------------------------------------------------ engines
def engine(tag, y, z, x_front, r, cowl_len, body_len, mat, cuts=()):
    """Cowled engine firing aft: nacelle, dark throat, orange combustion can, nozzle."""
    xa = x_front - cowl_len
    nac = Body([(x_front, y, z, r * 0.62, r * 0.62), (x_front - 0.12, y, z, r * 0.82, r * 0.82), (x_front - 0.45, y, z, r * 0.97, r * 0.97),
                (x_front - cowl_len * 0.6, y, z, r, r), (xa, y, z, r * 0.98, r * 0.98)])
    shell(f"{tag} nacelle", nac, mat, ENG, cuts, n=72, frame_r=0.03)
    solid(f"{tag} nacelle front", [(x_front + 0.02, y, z, r * 0.55, r * 0.55), (x_front - 0.1, y, z, r * 0.66, r * 0.66)], M_DARK, ENG)
    solid(f"{tag} turbine", [(x_front - 0.2, y, z, r * 0.6, r * 0.6), (xa - 0.25, y, z, r * 0.55, r * 0.55)], M_DARK, ENG, n=40)
    inner = Body([(x_front - 0.3, y, z, r * 0.62, r * 0.62), (xa - 0.3, y, z, r * 0.6, r * 0.6)], linear=True)
    greebles(f"{tag} throat machinery", inner, 90, (xa - 0.15, x_front - 0.35), (0, 360), 0.07, 0.12, [M_GUN, M_STEEL, M_ORG], [6, 2, 1.2], ENG)
    ring(f"{tag} cowl lip", nac, xa + 0.03, 0.1, -0.02, M_STEEL, ENG, h=0.05)
    ring(f"{tag} cowl band", nac, xa + 0.32, 0.05, -0.01, M_ORG, ENG, h=0.03)
    for i in range(12):
        t = math.radians(i * 30)
        d = Vector((0, math.cos(t), math.sin(t)))
        tube(f"{tag} strut", [Vector((xa + 0.05, y, z)) + d * r * 0.93, Vector((xa - 0.32, y, z)) + d * r * 0.58], 0.03, M_GUN, ENG, n=6)
    b0, b1 = xa - 0.22, xa - 0.22 - body_len
    can = Body([(b0, y, z, r * 0.58, r * 0.58), (b0 - 0.15, y, z, r * 0.66, r * 0.66), (b0 - body_len * 0.55, y, z, r * 0.7, r * 0.7),
                (b0 - body_len * 0.6, y, z, r * 0.8, r * 0.8), (b0 - body_len * 0.85, y, z, r * 0.84, r * 0.84), (b1, y, z, r * 0.74, r * 0.74)])
    shell(f"{tag} combustion can", can, M_ORANGE, ENG, n=56)
    for f in (0.12, 0.56):
        ring(f"{tag} can band", can, b0 - body_len * f, 0.07, -0.01, M_GUN, ENG, h=0.04)
    noz = Body([(b1 + 0.08, y, z, r * 0.72, r * 0.72), (b1 - 0.1, y, z, r * 0.74, r * 0.74), (b1 - 0.3, y, z, r * 0.66, r * 0.66)])
    shell(f"{tag} nozzle", noz, M_GUN, ENG, n=56, wall=0.06)
    ring(f"{tag} nozzle rim", noz, b1 - 0.27, 0.08, -0.05, M_STEEL, ENG, h=0.08)
    ring(f"{tag} nozzle collar", noz, b1 - 0.02, 0.07, -0.01, M_STEEL, ENG, h=0.04)
    bell = Body([(b1 - 0.28, y, z, r * 0.58, r * 0.58), (b1 + 0.3, y, z, r * 0.4, r * 0.4), (b1 + 0.55, y, z, r * 0.2, r * 0.2)])
    shell(f"{tag} bell", bell, M_DARK, ENG, n=48, wall=0)
    solid(f"{tag} bell throat", [(b1 + 0.5, y, z, r * 0.3, r * 0.3), (b1 + 0.56, y, z, r * 0.3, r * 0.3)], M_BLACK, ENG, n=32)
    return b1 - 0.3


engine("Dorsal engine", 0.25, 2.64, 3.95, 0.8, 1.95, 1.75, M_BLUE,
       [(2.45, 3.0, 28, 62), (3.08, 3.55, 28, 62), (2.45, 3.0, 66, 100), (3.08, 3.55, 66, 100), (2.6, 3.4, 125, 165)])
truss("Dorsal cradle", (3.3, 0.2, 1.93), (0.7, 0.2, 1.98), 0.75, 0.3, 5, 0.03, M_GUN, ENG)
for x in (3.0, 2.3, 1.7):
    box("Dorsal pylon", (x, 0.2, 1.95), 0.14, 0.5, 0.5, M_GUN, ENG)
box("Cradle deck", (2.0, 0.2, 1.8), 2.8, 0.95, 0.1, M_PALE, ENG)
for y in (-0.35, 0.75):
    tube("Cradle brace", [(1.2, y, 1.85), (0.6, 0.25 + (y - 0.2) * 0.5, 2.3)], 0.045, M_GUN, ENG)

engine("Ventral engine", 1.3, -2.12, -2.35, 0.66, 1.9, 1.45, M_WHITE)
solid("Ventral engine fairing", [(-0.4, 1.0, -1.62, 0.1, 0.1), (-1.3, 1.15, -1.85, 0.34, 0.32), (-2.5, 1.3, -2.12, 0.6, 0.6)], M_ORANGE, ENG)
for x, t in ((-2.7, 0.2), (-3.6, 0.0)):
    tube("Ventral engine strut", [(x, 1.2, -1.7), (x + 0.5, 0.75, -1.0 + t)], 0.13, M_GUN, ENG, n=10)
prism("Ventral engine pylon", [(-1.6, -1.2), (-3.9, -0.7), (-3.9, -1.0), (-3.3, -1.7), (-1.9, -1.7)], 0.95, 1.2, M_DARK, ENG)

# ------------------------------------------------------------------ aft drive section
axz = 0.1
liner = Body([(-1.0, 0, axz, 1.0, 1.0), (-3.1, 0, axz, 1.0, 1.0)], linear=True)
solid("Hull bulkhead", [(-2.95, 0, 0.08, 1.55, 1.55), (-2.85, 0, 0.08, 1.55, 1.55)], M_DARK, AFT, linear=True)
greebles("Bulkhead machinery", Body([(-3.4, 0, 0.08, 1.25, 1.25), (-2.9, 0, 0.08, 1.25, 1.25)], True), 110, (-3.3, -2.9), (0, 360), 0.12, 0.16,
         [M_GUN, M_STEEL, M_ORG], [6, 1.5, 1.2], AFT)
sleeve = Body([(-3.15, 0, axz, 0.98, 0.98), (-3.3, 0, axz, 1.1, 1.1), (-4.6, 0, axz, 1.15, 1.15), (-6.9, 0, axz, 1.12, 1.12)])
shell("Drive sleeve", sleeve, M_WHITE, AFT,
      [(-5.2, -4.55, 28, 44), (-6.35, -5.95, 5, 24), (-5.4, -4.4, 140, 170), (-5.4, -4.4, 175, 200), (-6.7, -5.7, 150, 195)], n=84)
for x in (-3.4, -4.4, -5.6, -6.85):
    ring("Sleeve band", sleeve, x, 0.08, -0.01, M_PALE, AFT, h=0.04)
drum = Body([(-3.2, 0, axz, 0.84, 0.84), (-8.5, 0, axz, 0.84, 0.84)], linear=True)
shell("Drive drum inner", drum, M_DARK, AFT, wall=0, caps=True)
barrel = Body([(-6.98, 0, axz, 0.93, 0.93), (-7.05, 0, axz, 1.0, 1.0), (-8.3, 0, axz, 1.0, 1.0), (-8.37, 0, axz, 0.93, 0.93)], linear=True)
shell("Drive drum", barrel, M_DARK, AFT, wall=0, caps=True, n=64)
for x in (-7.3, -7.65, -8.0):
    ring("Drum band", barrel, x, 0.05, 0, M_GUN, AFT, h=0.035)
for a in (-20, 22, 70, 160, 200):
    tube("Drum tag", [barrel.at(-7.15, a, 0.01), barrel.at(-7.5, a, 0.01)], 0.045, M_ORG, AFT, n=4)
for i in range(18):
    a = i * 20
    tube("Drum coupling", [sleeve.at(-6.8, a, -0.08), barrel.at(-7.2, a, 0.03)], 0.028, M_STEEL if i % 3 else M_ORG, AFT, n=6)
greebles("Drive machinery", drum, 130, (-7.0, -3.3), (0, 360), 0.09, 0.1, [M_GUN, M_STEEL, M_ORG], [6, 2, 1], AFT)
# aft cowl morphs from round to a faceted end plate
cowl = Body([(-8.3, 0, axz, 0.88, 0.88), (-8.42, 0, axz, 0.98, 0.98), (-9.3, 0, axz, 1.02, 1.02), (-9.9, 0, axz, 1.02, 1.0)])
shell("Aft cowl", cowl, M_WHITE, AFT, [(-9.3, -8.85, -24, 0), (-9.75, -9.4, -24, 0), (-9.6, -8.9, 20, 42), (-9.6, -8.9, 150, 185)], n=72)
shell("Aft cowl core", Body([(-8.35, 0, axz, 0.8, 0.8), (-10.1, 0, axz, 0.8, 0.8)], True), M_DARK, AFT, wall=0, caps=True)
oct_ = lambda x, s, dz=0.0: [Vector((x, s * 1.0 * py, axz + dz + s * pz)) for py, pz in
                             ((1, 0.32), (0.62, 0.98), (-0.62, 0.98), (-1, 0.32), (-0.9, -0.5), (-0.5, -0.95), (0.5, -0.95), (0.9, -0.5))]


def facets(name, rings_, mats, col, caps):
    V = [v for r in rings_ for v in r]
    n, F, U, M = 8, [], [], []
    for i in range(len(rings_) - 1):
        for j in range(n):
            j2 = (j + 1) % n
            f = (i * n + j, i * n + j2, (i + 1) * n + j2, (i + 1) * n + j)
            F.append(f)
            o_, p_ = random.random(), random.random()
            e = (V[f[1]] - V[f[0]]).length / 6.83, (V[f[2]] - V[f[1]]).length / 6.83
            U.append(((o_, p_), (o_, p_ + e[0]), (o_ + e[1], p_ + e[0]), (o_ + e[1], p_)))
            M.append(j % len(mats))
    for r in caps:
        F.append(tuple(range(r * n, r * n + n)))
        U.append(tuple((V[r * n + k].y / 6.83, V[r * n + k].z / 6.83) for k in range(n)))
        M.append(0)
    ob = mesh(name, V, F, mats, col, U, smooth=False, midx=M)
    bv = ob.modifiers.new("Bevel", "BEVEL")
    bv.width, bv.segments = 0.025, 2
    return ob


facets("Tail housing", [oct_(-9.75, 1.06), oct_(-10.35, 1.08), oct_(-10.75, 0.86, -0.03), oct_(-10.75, 0.66, -0.06), oct_(-10.35, 0.6, -0.06)],
       [M_WHITE, M_ORANGE, M_WHITE, M_ORANGE], AFT, (0,))
tube("Tail rim", oct_(-10.36, 1.09), 0.035, M_PALE, AFT, n=6, closed=True)
fan = Body([(-10.3, 0, 0.04, 0.6, 0.6), (-10.82, 0, 0.04, 0.6, 0.6)], linear=True)
shell("Fan duct", fan, M_GUN, AFT, wall=0.06, n=56)
ring("Fan rim", fan, -10.8, 0.1, -0.06, M_ORG, AFT, h=0.13)
solid("Fan backing", [(-10.38, 0, 0.04, 0.58, 0.58), (-10.32, 0, 0.04, 0.58, 0.58)], M_BLACK, AFT, linear=True)
solid("Fan hub", [(-10.4, 0, 0.04, 0.15, 0.15), (-10.68, 0, 0.04, 0.13, 0.13), (-10.8, 0, 0.04, 0.03, 0.03)], M_STEEL, AFT, n=24)
V, F = [], []
for i in range(9):
    t = i * 2 * math.pi / 9
    d, s = Vector((0, math.cos(t), math.sin(t))), Vector((0, -math.sin(t), math.cos(t)))
    b, c = len(V), Vector((-10.55, 0, 0.04))
    V += [c + d * 0.1 - s * 0.05 + X * 0.05, c + d * 0.1 + s * 0.05 - X * 0.05, c + d * 0.54 + s * 0.17 - X * 0.08, c + d * 0.54 - s * 0.12 + X * 0.08]
    F.append((b, b + 1, b + 2, b + 3))
blades = mesh("Fan blades", V, F, M_STEEL, AFT, smooth=False)
blades.modifiers.new("Blade thickness", "SOLIDIFY").thickness = 0.03

# side intake pipe, port, merging into the hull
intake = Body([(-1.3, 1.45, -0.55, 0.12, 0.2), (-2.2, 1.55, -0.58, 0.46, 0.48), (-3.2, 1.58, -0.62, 0.52, 0.5), (-4.7, 1.52, -0.64, 0.48, 0.47)])
shell("Side thruster", intake, M_ORANGE, AFT, [(-4.0, -3.7, -15, 25)], n=56)
tail_ = part(intake, -4.75 + 0.05, -4.1, 4)
shell("Side thruster sleeve", Body([(x, 1.53, -0.63, r, r) for x, r in ((-4.15, 0.53), (-4.9, 0.53))], True), M_WHITE, AFT, n=56)
ring("Side thruster lip", Body([(-4.0, 1.53, -0.63, 0.53, 0.53), (-5, 1.53, -0.63, 0.53, 0.53)], True), -4.88, 0.08, -0.06, M_PALE, AFT, h=0.1)
solid("Side thruster core", [(-2.0, 1.55, -0.6, 0.3, 0.3), (-4.45, 1.53, -0.63, 0.3, 0.3)], M_BLACK, AFT, n=32)
intake_s = Body([(x, -y, z, a, b) for x, y, z, a, b in ((-1.3, 1.45, -0.75, 0.12, 0.2), (-2.4, 1.5, -0.78, 0.4, 0.42), (-4.3, 1.4, -0.8, 0.4, 0.4))])
shell("Starboard thruster", intake_s, M_WHITE, AFT, n=48)
solid("Starboard thruster core", [(-2.0, -1.45, -0.78, 0.24, 0.24), (-4.0, -1.4, -0.8, 0.24, 0.24)], M_BLACK, AFT, n=24)

# dorsal gantry over the drive: orange slab roof, open beams, end boxes
for s in (1, -1):
    y0, y1 = (0.62, 1.12) if s > 0 else (-1.12, -0.62)
    prism(f"Gantry slab {'port' if s > 0 else 'starboard'}",
          [(-1.2, 1.5), (-2.2, 1.78), (-4.6, 2.06), (-6.0, 1.82), (-7.0, 1.72), (-7.0, 1.55), (-5.8, 1.55), (-4.6, 1.72), (-3.0, 1.36), (-2.6, 1.0), (-2.2, 1.0)],
          y0, y1, M_ORANGE, AFT)
    y = s * 0.87
    box("Gantry window", (-4.72, s * 1.125, 1.88), 0.42, 0.03, 0.2, M_BLACK, AFT, 0)
    tube("Gantry window frame", [(x, s * 1.14, z) for x, z in ((-4.5, 1.77), (-4.94, 1.77), (-4.94, 1.99), (-4.5, 1.99))], 0.025, M_PALE, AFT, closed=True, n=5)
    truss("Gantry arm", (-6.8, y, 1.62), (-9.3, y * 0.9, 1.7), 0.34, 0.22, 7, 0.028, M_STEEL, AFT)
    prism("Gantry end box", [(-8.2, 1.58), (-8.4, 1.9), (-9.9, 1.94), (-10.0, 1.5), (-9.6, 1.42)], s * 0.45, s * 1.1, M_WHITE, AFT)
    box("End box slot", (-9.35, s * 1.105, 1.75), 0.5, 0.03, 0.18, M_BLACK, AFT, 0)
    box("End box slot aft", (-9.99, s * 0.78, 1.74), 0.04, 0.44, 0.22, M_BLACK, AFT, 0)
    for x in (-3.4, -5.0, -6.6, -8.8):
        tube("Gantry post", [(x, y, 1.65), (x + 0.15, s * 0.5, 0.95)], 0.05, M_GUN, AFT, n=8)
box("Gantry spine", (-4.6, 0, 1.55), 5.6, 1.15, 0.14, M_DARK, AFT)
greebles("Gantry machinery", Body([(-8.6, 0, 1.45, 0.62, 0.3), (-1.8, 0, 1.45, 0.62, 0.3)], True), 150, (-8.4, -2.0), (20, 160), 0.12, 0.09,
         [M_GUN, M_STEEL, M_ORG, M_PALE], [5, 3, 1.2, 1.5], AFT)
for y, z in ((0.5, 1.8), (0.32, 1.84), (0.1, 1.82), (-0.2, 1.84), (-0.45, 1.8)):
    tube("Gantry pipe", [(-1.5, y, 1.8), (-3.5, y, z), (-6.5, y * 1.1, z - 0.05), (-9.0, y, z - 0.15)], 0.045, random.choice((M_PALE, M_STEEL)), AFT, sub=5, n=8)
# belly tray beneath the drive
prism("Belly tray", [(-6.0, -1.02), (-6.6, -1.28), (-8.9, -1.3), (-9.5, -1.0)], -0.45, 0.6, M_ORANGE, AFT)
truss("Belly rail", (-3.0, 0.45, -1.35), (-6.6, 0.45, -1.2), 0.2, 0.2, 9, 0.022, M_STEEL, AFT)
truss("Belly rail", (-3.0, -0.6, -1.35), (-8.6, -0.5, -1.2), 0.2, 0.2, 12, 0.022, M_STEEL, AFT)
prism("Belly fin", [(-8.8, -1.0), (-9.4, -0.85), (-9.85, -1.42), (-9.55, -1.42)], 0.35, 0.45, M_ORG, AFT, 0.01)

# ------------------------------------------------------------------ belly turret
tur = Vector((1.55, 0.75, -2.75))
tube("Turret post", [(1.55, 0.6, -2.0), tur], 0.13, M_GUN, GUNS, n=14)
tube("Turret post B", [(2.1, 0.6, -2.05), tur + Vector((0.3, 0, 0.05))], 0.06, M_ORG, GUNS, n=8)
tube("Turret post C", [(1.1, 0.6, -2.05), tur + Vector((-0.2, 0, 0.05))], 0.05, M_ORG, GUNS, n=8)
prism("Turret ammo box", [(2.55, -2.2), (2.25, -2.2), (2.6, -2.9), (2.9, -2.8)], 0.55, 0.95, M_ORG, GUNS, 0.02)
tube("Turret feed", [(2.7, 0.75, -2.75), (2.3, 0.75, -2.95), tur], 0.05, M_GUN, GUNS, sub=5, n=8)
gun_dir = Vector((-1, 0.0, -0.17)).normalized()
for dy, dz, l in ((-0.32, 0.05, 2.9), (0.34, -0.12, 2.55)):
    p = tur + Vector((0.25, dy, dz))
    at = lambda d: p + gun_dir * d
    tube("Gun breech", [at(-0.35), at(-0.25), at(0.35), at(0.55)], [0.12, 0.2, 0.2, 0.1], M_GUN, GUNS, n=16)
    tube("Gun sleeve", [at(0.5), at(1.1)], 0.085, M_STEEL, GUNS, n=12)
    tube("Gun barrel", [at(1.0), at(l)], 0.048, M_GUN, GUNS, n=10)
    tube("Gun muzzle", [at(l), at(l + 0.2)], 0.085, M_COPPER, GUNS, n=12)
tube("Turret yoke", [tur + Vector((0.2, -0.42, 0)), tur + Vector((0.2, 0.42, -0.08))], 0.12, M_GUN, GUNS, n=12)

# ------------------------------------------------------------------ rails, rods and antennas
for y in (-0.3, 0.7):
    tube("Dorsal rail", [(6.7, y * 0.5, 1.62), (4.1, y, 2.38)], [0.03, 0.055], M_GUN, DETAIL)
for i in range(6):
    t = i / 6 + 0.08
    p, q = Vector((6.7, -0.15, 1.62)).lerp(Vector((4.1, -0.3, 2.38)), t), Vector((6.7, 0.35, 1.62)).lerp(Vector((4.1, 0.7, 2.38)), t)
    tube("Rail rung", [p, q], 0.025, M_STEEL, DETAIL, n=6)
    tube("Rail post", [q, hull.at(q.x, 74)], 0.022, M_GUN, DETAIL, n=6)
ROD = [((-0.2, -0.5, 1.9), (-2.9, -0.7, 2.75)), ((-0.6, -0.3, 1.9), (-3.4, -0.4, 2.5)), ((-1.0, 0.5, 1.75), (-3.2, 0.6, 2.3)),
       ((-4.6, 1.4, -1.05), (-7.0, 1.4, -1.12)), ((-9.4, 0.4, -1.2), (-11.7, 0.5, -1.25)), ((-4.0, 0.4, -1.9), (-9.2, 0.7, -2.0)),
       ((-7.0, -0.9, -0.8), (-11.6, -1.3, -1.2)), ((-7.2, -0.9, 0.9), (-11.9, -1.35, 0.95)), ((-8.4, -0.3, 1.8), (-12.0, -0.5, 1.95))]
for i, (a, b) in enumerate(ROD):
    a, b = Vector(a), Vector(b)
    tube(f"Antenna {i}", [a, a.lerp(b, 0.5), b], [0.04, 0.03, 0.018], M_GUN if i % 2 else M_STEEL, DETAIL, n=7)
    d = (b - a).normalized()
    tube(f"Antenna tip {i}", [b - d * 0.18, b], 0.045, M_PALE, DETAIL, n=8)
    tube(f"Antenna base {i}", [a - d * 0.1, a + d * 0.4], 0.075, M_GUN, DETAIL, n=8)
solid("Rod anchor", [(-3.0, 0.4, -1.75, 0.2, 0.15), (-4.2, 0.4, -1.88, 0.12, 0.12)], M_DARK, DETAIL, n=16)
greebles("Dorsal clutter", hull, 80, (-2.8, 0.6), (62, 118), 0.1, 0.13, [M_GUN, M_STEEL, M_PALE, M_ORG], [4, 3, 3, 1], DETAIL)

# ------------------------------------------------------------------ stage
AZ, EL = math.radians(35), math.radians(5)
look = Vector((-0.8, 0, 0.1))


def camera(name, az, el, dist, lens, target=look, roll=0):
    d = Vector((-math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    cam.data.lens, cam.data.clip_end = lens, 2000
    cam.location = target + d * dist
    cam.rotation_euler = ((-d).to_track_quat("-Z", "Y").to_matrix().to_4x4() @ Matrix.Rotation(math.radians(roll), 4, "Z")).to_euler()
    STAGE.objects.link(cam)
    return cam


hero = camera("Hero camera", AZ, EL, 62, 98)
camera("Starboard camera", math.pi, math.radians(3), 66, 94)
camera("Port front camera", math.radians(-35), math.radians(18), 62, 100)
sc.camera = hero


def sun(name, d, energy, colour, angle):
    l = bpy.data.lights.new(name, "SUN")
    l.energy, l.color, l.angle = energy, colour, math.radians(angle)
    o = bpy.data.objects.new(name, l)
    o.rotation_euler = Vector(d).to_track_quat("Z", "Y").to_euler()
    STAGE.objects.link(o)


# directions point towards each light
sun("Key sun", (-0.15, 0.75, 0.85), 3.1, (1, 0.96, 0.9), 3)
sun("Rim sun", (0.5, -0.8, 0.5), 1.5, (0.85, 0.92, 1), 4)
sun("Tail fill", (-1, 0.3, -0.1), 0.7, (1, 0.93, 0.85), 20)
world = bpy.data.worlds.new("Paper space")
sc.world = world
world.use_nodes = True
nt = world.node_tree
bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
out = next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
bg.inputs[0].default_value, bg.inputs[1].default_value = (0.55, 0.57, 0.6, 1), 0.30
flat = nt.nodes.new("ShaderNodeBackground")
flat.inputs[0].default_value = (0.0232, 0.0212, 0.0194, 1)
lp, mix = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMixShader")
nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
nt.links.new(bg.outputs[0], mix.inputs[1])
nt.links.new(flat.outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], out.inputs[0])
# stars on a distant sphere
bm = bmesh.new()
bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1)
ball = np.array([v.co for v in bm.verts])
tris = np.array([[v.index for v in f.verts] for f in bm.faces])
bm.free()
STARS = 3600
at = rng.normal(size=(STARS, 3))
at *= 400 / np.linalg.norm(at, axis=1)[:, None]
size = rng.choice((0.12, 0.16, 0.2, 0.34), STARS)
me = bpy.data.meshes.new("Stars")
me.from_pydata((at[:, None] + ball[None] * size[:, None, None]).reshape(-1, 3).tolist(), [],
               (tris[None] + np.arange(STARS)[:, None, None] * len(ball)).reshape(-1, 3).tolist())
me.materials.append(plain("Star", (1, 0.97, 0.92), emit=0.9))
stars = bpy.data.objects.new("Stars", me)
stars.visible_diffuse = stars.visible_glossy = stars.visible_shadow = False
STAGE.objects.link(stars)

sc.render.engine = "CYCLES"
sc.cycles.samples = 64
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
sc.view_settings.view_transform = "Standard"

ship = [o for o in root.children]
bpy.context.view_layer.update()
pts = [o.matrix_world @ Vector(c) for o in ship for c in o.bound_box]
print("SCOUT objects", len(ship), "faces", sum(len(o.data.polygons) for o in ship),
      "min", [round(min(p[i] for p in pts), 2) for i in range(3)], "max", [round(max(p[i] for p in pts), 2) for i in range(3)])
for a in [a for w in bpy.data.window_managers for win in w.windows for a in win.screen.areas if a.type == "VIEW_3D"]:
    a.spaces[0].shading.type = "MATERIAL"
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "scout.blend"), compress=True)

if "--render" in sys.argv:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("METAL", "OPTIX", "CUDA", "HIP"):  # first GPU backend this machine has, else CPU
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.refresh_devices()
        for d in prefs.devices:
            d.use = True
        sc.cycles.device = "GPU"
        break
    sc.render.filepath = os.path.join(HERE, "scout_render.png")
    bpy.ops.render.render(write_still=True)
