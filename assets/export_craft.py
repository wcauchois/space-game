"""Bake a ship flown by the computer to one texture and export a light .glb for the game.

    blender --background assets/scout.blend --python-exit-code 1 --python assets/export_craft.py -- scout
    blender --background assets/b94.blend --python-exit-code 1 --python assets/export_craft.py -- b94

The .blend is never modified. Several of these fly at once, so the model is cut down a lot.
Output: meshes "Near" and "Far", sharing one material. In metres, origin at the ship's
centre, nose towards glTF +Z, +Y up.
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

SHIPS = {
    # output file, metres per Blender unit, triangles near and far, whether to centre it
    "scout": ("scout.glb", 1.0, 45_000, 5_000, False),
    "b94": ("b94_light.glb", 2.0, 50_000, 5_000, True),
}
FILE, SCALE, NEAR_TRIANGLES, FAR_TRIANGLES, CENTRE = SHIPS[sys.argv[sys.argv.index("--") + 1]]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), FILE)
SIZE = 2048
SMALLEST_PART = 0.4  # metres; anything smaller can't be made out in flight

scene = bpy.context.scene
view = bpy.context.view_layer
root = bpy.data.objects.get("Scout ship")  # the scout's scene also has a backdrop
parts = [o for o in (root.children_recursive if root else scene.objects) if o.type == "MESH" and not o.hide_render]


def activate(*objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    view.objects.active = objs[0]


def triangles(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def decimate(obj, count):
    activate(obj)
    modifier = obj.modifiers.new("Decimate", "DECIMATE")
    modifier.ratio = min(1, count / triangles(obj))
    bpy.ops.object.modifier_apply(modifier=modifier.name)


# --- one light mesh. The hull plates are drawn from both sides, so they need no thickness.
kept = []
for o in parts:
    size = Vector(map(max, zip(*o.bound_box))) - Vector(map(min, zip(*o.bound_box)))
    if size.length * SCALE < SMALLEST_PART:
        continue
    o.data = o.data.copy()
    o.modifiers.clear()
    kept.append(o)
activate(*kept)
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.join()
ship = view.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
ship.name = ship.data.name = "Near"
full = triangles(ship)
decimate(ship, NEAR_TRIANGLES)

# --- a second set of UVs in which every face has its own space
old_uv = ship.data.uv_layers.active.name
atlas = ship.data.uv_layers.new(name="Atlas")
ship.data.uv_layers.active = atlas
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0015)
bpy.ops.object.mode_set(mode="OBJECT")
ship.data.uv_layers[old_uv].active_render = True  # the ship's own materials still use these

# --- bake
scene.render.engine = "CYCLES"
scene.render.bake.margin = 4
materials = [m for m in ship.data.materials if m]
targets = {}
for m in materials:
    nodes = m.node_tree.nodes
    targets[m.name] = nodes.new("ShaderNodeTexImage")
    nodes.active = targets[m.name]


def bake(name, kind, samples):
    image = bpy.data.images.new(name, SIZE, SIZE, float_buffer=True)
    image.colorspace_settings.name = "Non-Color"
    for node in targets.values():
        node.image = image
    scene.cycles.samples = samples
    activate(ship)
    bpy.ops.object.bake(type=kind)
    pixels = np.empty(SIZE * SIZE * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return pixels.reshape(-1, 4)


occlusion = bake("occlusion", "AO", 32)[:, 0]


def emit(value_of):
    """Make every material glow with one of its own inputs, which bakes exactly."""
    for m in materials:
        tree = m.node_tree
        bsdf = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
        glow = tree.nodes.new("ShaderNodeEmission")
        value_of(tree, bsdf, glow)
        tree.links.new(glow.outputs[0], out.inputs["Surface"])


def follow(tree, socket, to):
    if socket.is_linked:
        tree.links.new(socket.links[0].from_socket, to)
    elif to.type == "RGBA" and socket.type == "VALUE":
        to.default_value = (socket.default_value,) * 3 + (1,)
    else:
        to.default_value = socket.default_value


def colour(tree, bsdf, glow):
    follow(tree, bsdf.inputs["Base Color"], glow.inputs["Color"])


def surface(tree, bsdf, glow):
    combine = tree.nodes.new("ShaderNodeCombineColor")
    follow(tree, bsdf.inputs["Roughness"], combine.inputs[1])
    follow(tree, bsdf.inputs["Metallic"], combine.inputs[2])
    tree.links.new(combine.outputs[0], glow.inputs["Color"])


emit(colour)
base = bake("base", "EMIT", 4)
emit(surface)
rough_metal = bake("surface", "EMIT", 4)


def finished(name, pixels, colourspace):
    image = bpy.data.images.new(name, SIZE, SIZE)
    image.colorspace_settings.name = colourspace
    pixels = np.clip(pixels, 0, 1)
    if colourspace == "sRGB":  # an 8-bit image's pixels are set as they are stored
        rgb = pixels[:, :3]
        pixels[:, :3] = np.where(rgb < 0.0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - 0.055)
    pixels[:, 3] = 1
    image.pixels.foreach_set(pixels.ravel())
    image.pack()
    return image


base[:, :3] *= (0.25 + 0.75 * occlusion)[:, None]
rough_metal[:, 0] = 1

material = bpy.data.materials.new("Craft")
material.use_nodes = True
nodes, links = material.node_tree.nodes, material.node_tree.links
bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
image = nodes.new("ShaderNodeTexImage")
image.image = finished("Colour", base, "sRGB")
links.new(image.outputs["Color"], bsdf.inputs["Base Color"])
image = nodes.new("ShaderNodeTexImage")
image.image = finished("Surface", rough_metal, "Non-Color")
split = nodes.new("ShaderNodeSeparateColor")
links.new(image.outputs["Color"], split.inputs[0])
links.new(split.outputs[1], bsdf.inputs["Roughness"])
links.new(split.outputs[2], bsdf.inputs["Metallic"])
material.use_backface_culling = False

ship.data.materials.clear()
ship.data.materials.append(material)
ship.data.polygons.foreach_set("material_index", [0] * len(ship.data.polygons))
ship.data.uv_layers.remove(ship.data.uv_layers[old_uv])
for name in [a.name for a in ship.data.color_attributes]:
    ship.data.color_attributes.remove(ship.data.color_attributes[name])

# --- nose from Blender +X to -Y, which glTF calls +Z
centre = Vector()
if CENTRE:
    corners = np.array([v.co for v in ship.data.vertices])
    centre = Vector((corners.min(axis=0) + corners.max(axis=0)) / 2)
ship.data.transform(Matrix.Rotation(-math.pi / 2, 4, "Z") @ Matrix.Scale(SCALE, 4) @ Matrix.Translation(-centre))
far = ship.copy()
far.data = ship.data.copy()
far.name = far.data.name = "Far"
scene.collection.objects.link(far)
decimate(far, FAR_TRIANGLES)

activate(ship, far)
bpy.ops.export_scene.gltf(
    filepath=OUT,
    export_format="GLB",
    use_selection=True,
    use_active_scene=True,
    export_yup=True,
    export_image_format="WEBP",
    export_image_quality=88,
    export_meshopt_compression_enable=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
)
print("EXPORTED", OUT, f"{os.path.getsize(OUT) / 1e6:.1f} MB", len(kept), "of", len(parts), "parts;",
      full, "->", triangles(ship), "and", triangles(far), "triangles; centre", tuple(round(v, 2) for v in centre), "size",
      tuple(round(v, 1) for v in ship.dimensions))
