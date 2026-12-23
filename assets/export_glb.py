"""Bake the ship's procedural materials and export assets/spaceship.glb.

    blender --background assets/spaceship.blend --python-exit-code 1 --python assets/export_glb.py

The .blend is never modified. The ship is mirrored, so only the near half and the
centreline parts are baked; the far half reuses the same texels.
Output: one mesh, origin at the ship's centre, nose towards glTF +Z, +Y up.
"""
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Vector

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spaceship.glb")
COLOR_SIZE, NORMAL_SIZE = 4096, 2048
FAR_SUFFIX = "_mir"  # build_ship.py names mirrored mesh data <mesh>_mir

scene = bpy.data.scenes["Spaceship"]
bpy.context.window.scene = scene
view = bpy.context.view_layer
meshes = [o for o in scene.collection.all_objects if o.type == "MESH"]
far = [o for o in meshes if FAR_SUFFIX in o.data.name]
mirrored = {o.data.name.split(FAR_SUFFIX)[0] for o in far}
near = [o for o in meshes if o not in far]
assert far and near

# Centre plane, from the overall bounds of the symmetric ship
corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector(map(min, zip(*corners)))
hi = Vector(map(max, zip(*corners)))
centre = (lo + hi) / 2


def activate(*objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    view.objects.active = objs[0]


def join(name, objs):
    activate(*objs)
    if len(objs) > 1:
        bpy.ops.object.join()
    objs[0].name = objs[0].data.name = name
    return objs[0]


def keep_faces(obj, predicate):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    layer = bm.faces.layers.int.get("centreline")
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not predicate(f, layer)], context="FACES")
    bm.to_mesh(obj.data)
    bm.free()


# --- one mesh holding the near half and centreline, tagged per face
parts = []
for o in near:
    c = o.copy()
    c.data = o.data.copy()
    scene.collection.objects.link(c)
    if not c.data.uv_layers:
        c.data.uv_layers.new(name="UVMap")
    tag = c.data.attributes.new("centreline", "INT", "FACE")
    is_centre = o.data.name not in mirrored
    tag.data.foreach_set("value", [int(is_centre)] * len(c.data.polygons))
    parts.append(c)
half = join("half", parts)


def procedural(mat):
    return any(n.type == "TEX_IMAGE" and n.projection == "BOX" for n in mat.node_tree.nodes)


is_proc = [procedural(m) for m in half.data.materials]
hull = half
rest = half.copy()
rest.data = half.data.copy()
scene.collection.objects.link(rest)
keep_faces(hull, lambda f, _: is_proc[f.material_index])
keep_faces(rest, lambda f, _: not is_proc[f.material_index])
# Drop unused slots: baking writes to the active image of every slot, even one with
# no faces, which would overwrite the livery and checker textures.
activate(hull)
bpy.ops.object.material_slot_remove_unused()
assert all(procedural(m) for m in hull.data.materials)

# --- unwrap and bake. Stripes read the render UV layer, the bake writes to the active one.
hull.data.uv_layers["UVMap"].active_render = True
hull.data.uv_layers.active = hull.data.uv_layers.new(name="bake")
hull.data.uv_layers["UVMap"].active_render = True
activate(hull)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.0004)
bpy.ops.object.mode_set(mode="OBJECT")

scene.render.engine = "CYCLES"
scene.cycles.samples = 4
scene.cycles.use_denoising = False
scene.render.bake.margin = 4


def bake(kind, size, non_color, **kw):
    img = bpy.data.images.new(f"spaceship_{kind.lower()}", size, size, alpha=False)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    for mat in hull.data.materials:
        nodes = mat.node_tree.nodes
        node = nodes.new("ShaderNodeTexImage")
        node.image = img
        for n in nodes:
            n.select = False
        node.select = True
        nodes.active = node
    activate(hull)
    bpy.ops.object.bake(type=kind, **kw)
    img.pack()
    return img


color = bake("DIFFUSE", COLOR_SIZE, False, pass_filter={"COLOR"})
normal = bake("NORMAL", NORMAL_SIZE, True)

mat = bpy.data.materials.new("hull")
mat.use_nodes = True
nt = mat.node_tree
bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
bsdf.inputs["Roughness"].default_value = 0.45
bsdf.inputs["Metallic"].default_value = 0.0
tex = nt.nodes.new("ShaderNodeTexImage")
tex.image = color
nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
ntex = nt.nodes.new("ShaderNodeTexImage")
ntex.image = normal
nmap = nt.nodes.new("ShaderNodeNormalMap")
nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

# hull keeps only the baked UVs and the single baked material
hull.data.uv_layers.remove(hull.data.uv_layers["UVMap"])
hull.data.uv_layers["bake"].name = "UVMap"
hull.data.materials.clear()
hull.data.materials.append(mat)
hull.data.polygons.foreach_set("material_index", [0] * len(hull.data.polygons))

# --- reassemble: near + centreline, plus a mirrored copy without the centreline
ship = join("Spaceship", [hull, rest])
other = ship.copy()
other.data = ship.data.copy()
scene.collection.objects.link(other)
keep_faces(other, lambda f, layer: f[layer] == 0)
other.data.transform(Matrix.Translation((0, 2 * centre.y, 0)) @ Matrix.Diagonal((1, -1, 1, 1)))
other.data.flip_normals()
ship = join("Spaceship", [ship, other])
ship.data.attributes.remove(ship.data.attributes["centreline"])
# Blender +X nose -> -Y, which the exporter turns into glTF +Z
ship.data.transform(Matrix.Rotation(-math.pi / 2, 4, "Z") @ Matrix.Translation(-centre))
for m in ship.data.materials:
    if m:
        m.name = m.name.removeprefix("SS_")
activate(ship)
bpy.ops.object.material_slot_remove_unused()

bpy.ops.export_scene.gltf(
    filepath=OUT,
    export_format="GLB",
    use_selection=True,
    use_active_scene=True,
    export_yup=True,
    export_image_format="WEBP",
    export_image_quality=88,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
)
ship.data.calc_loop_triangles()
print("EXPORTED", OUT, f"{os.path.getsize(OUT) / 1e6:.1f} MB", len(ship.data.loop_triangles), "tris",
      "size", tuple(round(v, 2) for v in ship.dimensions), [m.name for m in ship.data.materials])
