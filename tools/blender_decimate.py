"""Blender CLI 로 Poly Haven 스캔 메시를 게임용 삼각형 수로 줄인다 (UV 유지, 텍스처 내보내기 없음).

    blender -b -P tools/blender_decimate.py -- <입력.gltf> <출력.gltf> <목표 삼각형 수(오브젝트당)>
이후 tools/jeju_ph.py 가 출력 glTF 의 위치·노말·UV 를 읽어 환경 glTF 에 합친다(텍스처는 assets/textures/ph_*).
"""
import sys

import bpy

src, dst, target = sys.argv[sys.argv.index("--") + 1:][:3]
target = int(target)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
for o in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    tris = sum(len(p.vertices) - 2 for p in o.data.polygons)
    if tris > target:
        mod = o.modifiers.new("dec", "DECIMATE")
        mod.ratio = target / tris
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier="dec")
    bpy.ops.object.shade_smooth()
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLTF_SEPARATE", export_image_format="NONE",
                          export_materials="NONE", export_apply=True, export_yup=True)
print("DECIMATED", dst)
