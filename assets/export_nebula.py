"""Render the procedural nebula world to an equirectangular sky, assets/nebula.webp.

    blender --background assets/spaceship.blend --python-exit-code 1 --python assets/export_nebula.py

The .blend is never modified. The panorama is oriented to line up with
spaceship.glb when used as an equirectangular background in three.js.
"""
import math
import os

import bpy

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nebula.webp")
WIDTH = 4096

scene = bpy.data.scenes["Spaceship"]
bpy.context.window.scene = scene
# Only the world should render: take the ship and lights out of the (unsaved) scene.
for c in list(scene.collection.children):
    scene.collection.children.unlink(c)
for o in list(scene.collection.objects):
    scene.collection.objects.unlink(o)

# The image centre (three.js +X) is Blender +Y, because export_glb.py turns the ship.
cam = bpy.data.objects.new("panorama", bpy.data.cameras.new("panorama"))
scene.collection.objects.link(cam)
cam.rotation_euler = (math.pi / 2, 0, 0)
cam.data.type = "PANO"
cam.data.panorama_type = "EQUIRECTANGULAR"
scene.camera = cam
assert list(scene.collection.all_objects) == [cam]

scene.render.engine = "CYCLES"
scene.cycles.samples = 8
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x, scene.render.resolution_y = WIDTH, WIDTH // 2
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "WEBP"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.quality = 90
scene.render.filepath = OUT
bpy.ops.render.render(write_still=True)
print("EXPORTED", OUT, f"{os.path.getsize(OUT) / 1e6:.2f} MB")
