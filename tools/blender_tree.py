"""Blender CLI: Poly Haven 나무(glTF 1k)를 재질별로 나눠 줄기·가지만 줄인다(잎은 손대지 않음, jeju_ph.tree_parts 가 파이썬에서 솎는다).

    blender -b -P tools/blender_tree.py -- <입력.gltf> <출력.gltf> <줄기 목표 삼각형> <가지 목표 삼각형>
"""
import sys

import bpy

src, dst, trunk_t, branch_t = sys.argv[sys.argv.index("--") + 1:][:4]
trunk_t, branch_t = int(trunk_t), int(branch_t)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
for o in meshes:
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.separate(type="MATERIAL")
bpy.ops.object.mode_set(mode="OBJECT")
for o in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
    name = o.active_material.name if o.active_material else o.name
    if "leaves" in name:
        continue
    target = branch_t if "branch" in name else trunk_t
    tris = sum(len(p.vertices) - 2 for p in o.data.polygons)
    if tris > target:
        bpy.context.view_layer.objects.active = o
        mod = o.modifiers.new("dec", "DECIMATE")
        mod.ratio = target / tris
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier="dec")
    print("PART", name, sum(len(p.vertices) - 2 for p in o.data.polygons))
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLTF_SEPARATE", export_image_format="NONE",
                          export_materials="EXPORT", export_apply=True, export_yup=True)
print("TREE_DONE", dst)
