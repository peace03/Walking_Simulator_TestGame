"""엔진 경로 해석·소품 재질 파일 단위 테스트 (엔진 불필요, 스키마 검사는 엔진이 있을 때만).

    python -m unittest discover -s tools -p "test_*.py"
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import engine_root  # noqa: E402
import generate_jeju_world as W  # noqa: E402
import prop_materials as PM  # noqa: E402
from jeju_gltf import GltfBuilder  # noqa: E402


class EngineRootTest(unittest.TestCase):
    def project(self, manifest_root="C:/Default/YunReal", local=None):
        d = Path(tempfile.mkdtemp())
        (d / "yunreal.project.json").write_text(json.dumps({"engine_root": manifest_root}), encoding="utf-8")
        if local is not None:
            (d / engine_root.LOCAL_CONFIG).write_text(json.dumps({"engine_root": local}), encoding="utf-8")
        return d

    def test_priority_env_then_local_then_manifest(self):
        d = self.project(local="../LocalEngine")
        env = {"YUNREAL_ROOT": "C:/EnvEngine", "YUNREAL_ENGINE_ROOT": "C:/OldEnv"}
        self.assertEqual(engine_root.resolve_engine_root(d, env), (Path("C:/EnvEngine"), "YUNREAL_ROOT"))
        self.assertEqual(engine_root.resolve_engine_root(d, {"YUNREAL_ENGINE_ROOT": "C:/OldEnv"})[1], "YUNREAL_ENGINE_ROOT")
        root, source = engine_root.resolve_engine_root(d, {})
        self.assertEqual((root, source), (Path(os.path.abspath(d.parent / "LocalEngine")), engine_root.LOCAL_CONFIG))
        (d / engine_root.LOCAL_CONFIG).unlink()
        self.assertEqual(engine_root.resolve_engine_root(d, {}), (Path("C:/Default/YunReal"), "yunreal.project.json"))

    def test_empty_values_fall_through(self):
        d = self.project(local="")
        self.assertEqual(engine_root.resolve_engine_root(d, {"YUNREAL_ROOT": ""})[1], "yunreal.project.json")

    def test_tracked_files_have_no_engine_path_but_the_manifest_default(self):
        manifest = json.loads((ROOT / "yunreal.project.json").read_text(encoding="utf-8"))
        needle = manifest["engine_root"].lower()
        hits = []
        for rel in ("tsconfig.json", "PlayGame.bat", "OpenEditor.bat", "PackageGame.bat", "tools/sim_gameplay.mjs",
                    "tools/vlm_director/engine.mjs", "tools/asset_factory/test_asset_factory.py"):
            if needle in (ROOT / rel).read_text(encoding="utf-8").lower().replace("\\", "/"):
                hits.append(rel)
        self.assertEqual(hits, [])


def _resolved(doc: dict, mat: dict) -> dict:
    """glTF 재질의 텍스처 인덱스를 이미지 URI 로 바꾼 사본 (파일마다 인덱스가 달라도 비교 가능)."""
    mat = json.loads(json.dumps(mat))
    uris = [doc["images"][t["source"]]["uri"] for t in doc.get("textures", [])]
    for slot in (mat.get("pbrMetallicRoughness", {}), mat):
        for key, ref in list(slot.items()):
            if isinstance(ref, dict) and "index" in ref:
                ref["index"] = uris[ref["index"]]
    return mat


class PropMaterialsTest(unittest.TestCase):
    def test_files_round_trip(self):
        files = sorted(PM.MAT_DIR.glob("*.yun.mat.json"))
        self.assertGreaterEqual(len(files), 28)
        for f in files:
            name = f.name.removesuffix(".yun.mat.json")
            self.assertEqual(PM.to_doc(PM.load(name)), json.loads(f.read_text(encoding="utf-8")), name)

    def test_every_referenced_file_exists_and_every_file_is_used(self):
        used = set(W.STD_MATERIALS.values()) | {m for _, mats in W.INTERACTIVES.values() for m in mats.values()}
        on_disk = {f.name.removesuffix(".yun.mat.json") for f in PM.MAT_DIR.glob("*.yun.mat.json")}
        self.assertEqual(used, on_disk)

    def test_texture_paths_exist(self):
        for f in PM.MAT_DIR.glob("*.yun.mat.json"):
            for slot, tex in json.loads(f.read_text(encoding="utf-8")).get("textures", {}).items():
                self.assertTrue((PM.MAT_DIR / tex["path"]).is_file(), f"{f.name} {slot}")

    def test_emissive_is_hdr_and_splits_back_to_gltf_factor_and_strength(self):
        d = Path(tempfile.mkdtemp())
        kw = {"color": (0.25, 0.14, 0.06, 1), "roughness": 0.4, "emissive": (1.0, 0.55, 0.20), "emissive_strength": 1.6}
        doc = PM.to_doc(kw, d)
        self.assertEqual(doc["vectors"]["emissive"], [1.6, 0.88, 0.32])  # 엔진 glTF 로더와 같은 곱
        PM.path_of("x", d).write_text(PM.dump(doc), encoding="utf-8")
        back = PM.load("x", d)
        self.assertEqual((back["emissive"], back["emissive_strength"]), ((1.0, 0.55, 0.2), 1.6))

    def test_committed_gltf_materials_match_files(self):
        """파일을 고치고 생성기를 다시 돌리지 않으면 실패한다 (python tools/generate_jeju_world.py --fast)."""
        expect = {"jeju_environment": {name: name for name in W.STD_MATERIALS.values()}}  # glTF 이름 -> 파일
        for gl, (_, mats) in W.INTERACTIVES.items():
            expect[gl] = {part: file for part, file in mats.items()}
        expect["foliage_grass_tuft"] = {"grass": "grass"}
        expect["foliage_eulalia_clump"] = expect["foliage_eulalia_clump_lod1"] = {"eulalia": "eulalia"}
        for kind, v, _ in W.fol_species_list():
            if W.FOL_TREES[kind]["fn"] is not None:
                parts = W.tree_variants()[kind][v][0]
                for lod in ("", "_lod1"):
                    expect[f"foliage_{kind}_{v}{lod}"] = {k: W.STD_MATERIALS[k] for k in parts}
        for gl, by_name in expect.items():
            doc = json.loads((W.MESHES / f"{gl}.gltf").read_text(encoding="utf-8"))
            self.assertEqual(sorted(m["name"] for m in doc["materials"]), sorted(by_name), gl)
            for mat in doc["materials"]:
                g = GltfBuilder("probe")
                g.material(mat["name"], **PM.load(by_name[mat["name"]]))
                self.assertEqual(_resolved(doc, mat), _resolved(g.doc, g.doc["materials"][0]), f"{gl}:{mat['name']}")

    def test_files_obey_engine_schema_keys(self):
        schema_file = engine_root.resolve_engine_root(ROOT)[0] / "schemas" / "yun.mat.schema.json"
        if not schema_file.is_file():
            self.skipTest("YunReal 스키마가 없습니다")
        schema = json.loads(schema_file.read_text(encoding="utf-8"))
        ref = schema["properties"]["textures"]["additionalProperties"]
        for f in PM.MAT_DIR.glob("*.yun.mat.json"):
            doc = json.loads(f.read_text(encoding="utf-8"))
            self.assertLessEqual(set(doc), set(schema["properties"]), f.name)
            self.assertLessEqual(set(schema["required"]), set(doc), f.name)
            self.assertIn(doc["alpha_mode"], schema["properties"]["alpha_mode"]["enum"])
            for v in doc.get("vectors", {}).values():
                self.assertTrue(2 <= len(v) <= 4, f.name)
            for entry in doc.get("textures", {}).values():
                self.assertLessEqual(set(ref["required"]), set(entry))
                self.assertLessEqual(set(entry), set(ref["properties"]))


def _land_species():
    scene = json.loads((ROOT / "scenes" / "main.yun.scene.json").read_text(encoding="utf-8"))
    return next(e for e in scene["entities"] if e["id"] == "jeju_land")["components"]["FoliageField"]["species"]


class FoliagePlacementTest(unittest.TestCase):
    """나무·큰 억새 다발은 FoliageSpecies.placements 로 레이아웃 자리를 그대로 받는다 (생성물 사이의 일관성)."""

    def test_placements_match_collision_trunks(self):
        col = json.loads((W.MESHES / "jeju_collision.gltf").read_text(encoding="utf-8"))
        names = [col["meshes"][n["mesh"]]["name"] for n in col["nodes"]]
        species = _land_species()
        per_kind = {}
        for kind, v, si in W.fol_species_list():
            sp = species[si]
            self.assertEqual(sp["density_per_m2"], 0.0, f"{kind}_{v}")
            self.assertTrue(0 < len(sp["placements"]) <= 65536, f"{kind}_{v}")
            self.assertTrue((ROOT / "scenes" / sp["mesh"]).is_file())
            for pl in sp["placements"]:
                self.assertEqual(pl["position"][1], 0.0)
                self.assertGreater(pl["scale"], 0.0)
            per_kind[kind] = per_kind.get(kind, 0) + len(sp["placements"])
            if kind not in W.NO_COLLIDE_KINDS:  # 줄기 충돌 노드 = 자리 (변형별 메시 이름 kind_v)
                self.assertEqual(names.count(f"{kind}_{v}"), len(sp["placements"]), f"{kind}_{v}")
        self.assertEqual(set(per_kind), set(W.FOL_TREES))

    def test_leaf_part_materials_match_gltf_material_names(self):
        species = _land_species()
        for kind, v, si in W.fol_species_list():
            if W.FOL_TREES[kind]["fn"] is None:
                continue
            sp = species[si]
            self.assertNotIn("material", sp, f"{kind}_{v}")  # 줄기는 glTF 재질 그대로
            self.assertTrue((ROOT / "scenes" / W.FOL_LEAF_MAT).is_file())
            for mesh in (sp["mesh"], sp["lod1_mesh"]):
                doc = json.loads((ROOT / "scenes" / mesh).read_text(encoding="utf-8"))
                leaves = {m["name"] for m in doc["materials"] if not W.is_wood(m["name"])}
                self.assertEqual({pm["part"] for pm in sp["part_materials"]}, leaves, mesh)
                self.assertEqual({pm["material"] for pm in sp["part_materials"]}, {W.FOL_LEAF_MAT})
                # 엔진은 파일의 모든 노드 변환을 굽는다: 노드 하나, 변환 없음(모양이 그대로)
                self.assertEqual(len(doc["nodes"]), 1, mesh)
                self.assertFalse({"rotation", "scale", "matrix"} & set(doc["nodes"][0]), mesh)
                self.assertEqual(doc["nodes"][0].get("translation", [0, 0, 0]), [0, 0, 0], mesh)

    def test_tree_leaves_carry_wind_colors(self):
        doc = json.loads((W.MESHES / "foliage_tangerine_0.gltf").read_text(encoding="utf-8"))
        prims = {doc["materials"][p["material"]]["name"]: p for p in doc["meshes"][0]["primitives"]}
        self.assertIn("COLOR_0", prims["leaf_tangerine"]["attributes"])
        self.assertIn("COLOR_0", prims["bark"]["attributes"])


if __name__ == "__main__":
    unittest.main()
