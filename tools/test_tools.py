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
import foliage_scatter as FS  # noqa: E402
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
        expect["foliage_eulalia_clump"] = {"eulalia": "eulalia"}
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


class FoliageScatterTest(unittest.TestCase):
    """엔진 산포 거울. 엔진과의 일치는 엔진 instance 수로 확인했다(capture_views summary.foliage.total_instances
    = 잔디·억새 + place_foliage 가 고른 수). 여기서는 거울이 바뀌지 않았는지와 생성물 사이의 일관성을 본다."""

    def test_rng_matches_xoshiro256pp_reference(self):
        # Rng(42) 의 처음 세 값 (SplitMix64 시드 + Xoshiro256++; 엔진 instance 수 일치로 검증된 구현의 고정값)
        self.assertEqual([int(v) for v in FS.rng_stream(42, 3)],
                         [15021278609987233951, 5881210131331364753, 18149643915985481100])

    def test_candidates_stay_in_their_cells(self):
        c = FS.candidates(11, 5, 0.25, (0.9, 1.15), (100.0, 60.0), 400000)
        self.assertEqual((c["nx"], c["nz"], c["cell"]), (50, 30, 2.0))
        iz, ix = np.divmod(np.arange(len(c["x"])), c["nx"])
        self.assertTrue(np.all(np.floor(c["x"] / c["cell"]) == ix) and np.all(np.floor(c["z"] / c["cell"]) == iz))
        self.assertTrue(np.all((c["scale"] >= np.float32(0.9)) & (c["scale"] <= np.float32(1.15))))

    def test_mask_tree_pixels_match_collision_trunks_and_scene_species(self):
        """B 채널 픽셀 수 = 충돌 glTF 의 감귤·동백 줄기 수, A 채널 ≥ 야자·활엽수 줄기 수 (나머지는 억새 다발)."""
        from PIL import Image
        mask = np.asarray(Image.open(W.FOL / "placement0.png").convert("RGBA"))
        col = json.loads((W.MESHES / "jeju_collision.gltf").read_text(encoding="utf-8"))
        names = [col["meshes"][n["mesh"]]["name"].rsplit("_", 1)[0] for n in col["nodes"]]
        self.assertEqual(int((mask[..., 2] > 0).sum()), names.count("tangerine") + names.count("camellia"))
        self.assertGreater(int((mask[..., 3] > 0).sum()), names.count("palm") + names.count("forest"))
        scene = json.loads((ROOT / "scenes" / "main.yun.scene.json").read_text(encoding="utf-8"))
        species = next(e for e in scene["entities"] if e["id"] == "jeju_land")["components"]["FoliageField"]["species"]
        for kind, v, si in W.fol_species_list():
            sp = species[si]
            self.assertEqual((sp["splat_layer"], sp["density_per_m2"], sp["min_normal_y"]),
                             (W.FOL_TREES[kind]["channel"], W.FOL_DENSITY, 0.0), f"{kind}_{v}")
            self.assertTrue((ROOT / "scenes" / sp["mesh"]).is_file())

    def test_tree_leaves_carry_wind_colors(self):
        doc = json.loads((W.MESHES / "foliage_tangerine_0.gltf").read_text(encoding="utf-8"))
        prims = {doc["materials"][p["material"]]["name"]: p for p in doc["meshes"][0]["primitives"]}
        self.assertIn("COLOR_0", prims["leaf_tangerine"]["attributes"])
        self.assertIn("COLOR_0", prims["bark"]["attributes"])


if __name__ == "__main__":
    unittest.main()
