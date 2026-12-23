"""Export assets/spacestation.glb from the space station .blend.

    blender --background assets/spacestation.blend --python-exit-code 1 --python assets/export_station.py

The .blend is never modified. Output: one mesh in metres, +Y up, axis through the origin,
with ambient occlusion in the vertex colours. The plating textures tile, so nothing is
unwrapped.
"""
import os

import bpy
from mathutils import Matrix

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spacestation.glb")
SCALE = 8.0  # metres per Blender unit: lit windows come out about the size of a person

scene = bpy.context.scene
meshes = [o for o in scene.collection.all_objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = station = meshes[0]
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.join()
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
station.name = station.data.name = "Spacestation"

# --- ambient occlusion
ao = station.data.color_attributes.new("AO", "BYTE_COLOR", "CORNER")
station.data.color_attributes.active_color = ao
station.data.color_attributes.render_color_index = 0
scene.render.engine = "CYCLES"
scene.cycles.samples = 48
scene.world.light_settings.distance = 5.0
bpy.ops.object.bake(type="AO", target="VERTEX_COLORS")

for mat in station.data.materials:
    mat.use_backface_culling = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    # See-through materials cost an extra pass and would draw over the clouds.
    bsdf.inputs["Transmission Weight"].default_value = 0
    bsdf.inputs["Alpha"].default_value = 1

station.data.transform(Matrix.Scale(SCALE, 4))
bpy.ops.export_scene.gltf(
    filepath=OUT,
    export_format="GLB",
    use_selection=True,
    use_active_scene=True,
    export_yup=True,
    export_vertex_color="ACTIVE",
    export_image_format="WEBP",
    export_image_quality=88,
    export_meshopt_compression_enable=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
)
station.data.calc_loop_triangles()
print("EXPORTED", OUT, f"{os.path.getsize(OUT) / 1e6:.1f} MB", len(station.data.loop_triangles), "tris",
      "size", tuple(round(v, 1) for v in station.dimensions), [m.name for m in station.data.materials])
