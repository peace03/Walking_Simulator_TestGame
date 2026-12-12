"""CLI 한 번으로 텍스처·메시·.yun.mat.json·교체 씬을 만든다.

    python tools/asset_factory/build.py                      # scenes/asset_factory.yun.scene.json (원본 씬 불변)
    python tools/asset_factory/build.py --scene-out scenes/main.yun.scene.json   # 본편 씬에 적용
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
import geometry  # noqa: E402
import swap  # noqa: E402
import textures  # noqa: E402
from jeju_gltf import GltfBuilder  # noqa: E402

MESH_DIR = "assets/asset_factory/meshes"
TEX_DIR = "assets/asset_factory/textures"
MAT_DIR = "materials/asset_factory"

# 머티리얼 이름 -> .yun.mat.json 의 텍스처 외 항목. metallic/roughness 1 = 텍스처 값을 그대로 사용.
MATERIALS = {
    "hareubang": {},
    "choga_stone": {},
    # 젖고 이끼 낀 돌, 돌 틈 속 그늘: 같은 텍스처에 틴트만 준다(텍스처 메모리 추가 없음)
    "choga_stone_damp": {"textures": "choga_stone", "vectors": {"base_color": [0.64, 0.66, 0.56, 1.0]}},
    "choga_gap": {"textures": "choga_stone", "vectors": {"base_color": [0.26, 0.24, 0.21, 1.0]}},
    "choga_thatch": {"double_sided": True},
    "choga_wood": {},
    # 집줄: 이엉 텍스처에 틴트. 이엉과 대비가 크면 원경에서 유리온실 살, 위에서 자로 그은 그물처럼 보인다
    "choga_rope": {"textures": "choga_thatch", "vectors": {"base_color": [0.80, 0.74, 0.64, 1.0]}},
    "choga_hanji": {"vectors": {"emissive": [1.5, 1.5, 1.5]}},
}
HOUSE_PARTS = ("thatch", "stone", "stone_damp", "gap", "wood", "rope", "hanji")
# 초가 LOD: 엔진이 2000 삼각형 이상 메시마다 meshoptimizer 로 LOD1(50%)·LOD2(20%)를 만든다(engine mesh_lod.cpp).
# 자동 거리(경계구 반지름 x 10 / x 25)는 파트마다 47~58m / 116~144m 로 달라 한 집이 따로따로 바뀌고 늦다.
# 집 전체가 같은 거리에서 바뀌게 고정한다: 24m 부터는 짚 끝·줄이 몇 픽셀이라 LOD1 과 구분되지 않는다.
CHOGA_LOD = {"lod1_distance": 24.0, "lod2_distance": 60.0}
# 환경 glTF 의 메시 이름 -> (파일 접두사, 파트 -> 머티리얼, 빌더)
TARGETS = {
    "hareubang_0": ("hareubang", {"hareubang": "hareubang"}, lambda: geometry.hareubang()),
    "house_0": ("choga_a", {p: f"choga_{p}" for p in HOUSE_PARTS},
                lambda: geometry.chogajip(np.random.default_rng(7))),
    "house_1": ("choga_b", {p: f"choga_{p}" for p in HOUSE_PARTS},
                lambda: geometry.chogajip(np.random.default_rng(8), 7.2, 4.0)),
}


def material_doc(name: str) -> dict:
    extra = MATERIALS[name]
    doc = {"version": "1.0", "shader": "pbr_forward", "alpha_mode": "opaque",
           "double_sided": extra.get("double_sided", False),
           "scalars": {"metallic": 1.0, "roughness": 1.0},
           "textures": {slot: {"path": f"../{TEX_DIR}/{extra.get('textures', name)}_{slot}.{swap.SLOT_EXT[slot]}", "color_space": space}
                        for slot, space in swap.PRIMARY_SLOTS.items()
                        if slot != "emissive" or "emissive" in extra.get("vectors", {})}}
    if "vectors" in extra:
        doc["vectors"] = extra["vectors"]
    return doc


def triangles(gltf: dict, mesh: dict) -> int:
    return sum(gltf["accessors"][p["indices"]]["count"] // 3 for p in mesh["primitives"])


def write_gltf(path: Path, name: str, mesh, placements) -> int:
    g = GltfBuilder(name)
    # glTF 머티리얼에는 텍스처를 넣지 않는다: 화면의 질감은 전부 .yun.mat.json 에서 온다.
    mat = g.material(name, roughness=1.0, metallic=0.0)
    index = g.mesh(name, [(mesh, mat)])
    for p in placements:
        g.node(index, t=p.get("translation", (0, 0, 0)), r=p.get("rotation"), s=p.get("scale"))
    return g.save(path)["triangles"]


def build(root: Path, scene_in: Path, scene_out: Path, texture_scale: float = 1.0) -> dict:
    started = time.time()
    env_path = root / "assets" / "meshes" / "jeju_environment.gltf"
    env = swap.read_json(env_path)
    stripped, placements = swap.strip_environment(env, TARGETS)

    textures.bake_all(root / TEX_DIR, texture_scale)
    (root / MAT_DIR).mkdir(parents=True, exist_ok=True)
    for name in MATERIALS:
        (root / MAT_DIR / f"{name}.yun.mat.json").write_text(
            json.dumps(material_doc(name), indent=2) + "\n", encoding="utf-8", newline="\n")

    entities, assets = [], {}
    for env_name, (prefix, parts, builder) in TARGETS.items():
        meshes = builder()
        per_part = {}
        for part, material in parts.items():
            file = f"{prefix}_{part}.gltf" if len(parts) > 1 else f"{prefix}.gltf"
            per_part[part] = write_gltf(root / MESH_DIR / file, file[:-5], meshes[part], placements[env_name])
            entities.append({"id": f"{swap.ENTITY_PREFIX}{file[:-5]}", "mesh": f"../{MESH_DIR}/{file}",
                             "material": f"../{MAT_DIR}/{material}.yun.mat.json",
                             **({"renderer": CHOGA_LOD} if env_name.startswith("house_") else {})})
        before = next(m for m in env["meshes"] if m["name"] == env_name)
        assets[env_name] = {"instances": len(placements[env_name]), "triangles_before": triangles(env, before),
                            "triangles_after": sum(per_part.values()), "triangles_after_by_part": per_part,
                            "materials": sorted(set(parts.values()))}

    env_out = root / "assets" / "meshes" / "jeju_environment_af.gltf"
    env_out.write_text(json.dumps(stripped, separators=(",", ":")), encoding="utf-8")
    scene = swap.patch_scene(swap.read_json(scene_in), entities)
    scene_out.write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    errors = {name: swap.validate_material(swap.read_json(root / MAT_DIR / f"{name}.yun.mat.json"), scene_out.parent)
              for name in MATERIALS}
    if any(errors.values()):
        raise SystemExit(f"머티리얼 검증 실패: {errors}")
    from PIL import Image
    manifest = {
        "scene": scene_out.relative_to(root).as_posix(),
        "entities": entities,
        "assets": assets,
        "placements": placements,
        "materials": {name: {slot: list(Image.open(scene_out.parent / ref["path"]).size)
                             for slot, ref in material_doc(name)["textures"].items()} for name in MATERIALS},
        "texture_bytes": swap.texture_bytes([material_doc(name) for name in MATERIALS], scene_out.parent),
        "seconds": round(time.time() - started, 1),
    }
    return manifest


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scene-in", default=str(ROOT / "scenes" / "main.yun.scene.json"))
    ap.add_argument("--scene-out", default=str(ROOT / "scenes" / "asset_factory.yun.scene.json"))
    ap.add_argument("--manifest", default=str(ROOT / "out" / "asset_factory" / "build_manifest.json"))
    args = ap.parse_args()
    manifest = build(ROOT, Path(args.scene_in).resolve(), Path(args.scene_out).resolve())
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for name, a in manifest["assets"].items():
        print(f"{name}: tris {a['triangles_before']} -> {a['triangles_after']} x{a['instances']}")
    print(f"scene -> {manifest['scene']} ({manifest['seconds']}s)")


if __name__ == "__main__":
    main()
