"""교체 스크립트·.yun.mat.json 검증·메시·텍스처 단위 테스트 (엔진 불필요).

    out/venv/Scripts/python.exe -m unittest discover -s tools/asset_factory -p "test_*.py"
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
import build  # noqa: E402
import geometry  # noqa: E402
import report  # noqa: E402
import swap  # noqa: E402
import textures  # noqa: E402
from engine_root import resolve_engine_root  # noqa: E402
from jeju_gltf import compute_tangents  # noqa: E402


def env_fixture():
    return {"scenes": [{"nodes": [0, 1, 2]}], "meshes": [{"name": "hareubang_0"}, {"name": "wall_0"}],
            "nodes": [{"mesh": 0, "translation": [1, 2, 3], "rotation": [0, 0, 0, 1]},
                      {"mesh": 1, "translation": [4, 5, 6]}, {"mesh": 0, "translation": [7, 8, 9]}]}


def scene_fixture():
    return {"entities": [{"id": "env", "components": {"Transform": {"position": [0, 0, 0]},
                                                      "MeshRenderer": {"mesh": swap.ENV_SOURCE, "material": ""}}}]}


class SwapTests(unittest.TestCase):
    def test_strip_moves_placements_and_keeps_others(self):
        env = env_fixture()
        out, placed = swap.strip_environment(env, ["hareubang_0"])
        self.assertEqual([n["mesh"] for n in out["nodes"]], [1])
        self.assertEqual(out["scenes"][0]["nodes"], [0])
        self.assertEqual([p["translation"] for p in placed["hareubang_0"]], [[1, 2, 3], [7, 8, 9]])
        self.assertEqual(len(env["nodes"]), 3, "원본은 바뀌지 않아야 한다")

    def test_strip_rejects_missing_target(self):
        with self.assertRaises(ValueError):
            swap.strip_environment(env_fixture(), ["house_0"])

    def test_patch_scene_is_idempotent_and_keeps_source(self):
        scene = scene_fixture()
        specs = [{"id": "af_x", "mesh": "../x.gltf", "material": "../x.yun.mat.json"}]
        once = swap.patch_scene(scene, specs)
        self.assertEqual(once, swap.patch_scene(once, specs))
        self.assertEqual(once["entities"][0]["components"]["MeshRenderer"]["mesh"], swap.ENV_STRIPPED)
        self.assertEqual(once["entities"][1]["components"]["MeshRenderer"]["material"], "../x.yun.mat.json")
        self.assertEqual(scene["entities"][0]["components"]["MeshRenderer"]["mesh"], swap.ENV_SOURCE)

    def test_patch_scene_applies_renderer_fields(self):
        specs = [{"id": "af_x", "mesh": "../x.gltf", "material": "../x.yun.mat.json", "renderer": build.CHOGA_LOD}]
        renderer = swap.patch_scene(scene_fixture(), specs)["entities"][1]["components"]["MeshRenderer"]
        self.assertEqual(renderer["lod1_distance"], build.CHOGA_LOD["lod1_distance"])
        self.assertLess(build.CHOGA_LOD["lod1_distance"], build.CHOGA_LOD["lod2_distance"])

    def test_real_scene_and_environment_swap(self):
        env = swap.read_json(ROOT / "assets/meshes/jeju_environment.gltf")
        out, placed = swap.strip_environment(env, build.TARGETS)
        self.assertEqual({k: len(v) for k, v in placed.items()}, {"hareubang_0": 7, "house_0": 5, "house_1": 4})
        self.assertEqual(len(out["nodes"]), len(env["nodes"]) - 16)
        swap.patch_scene(swap.read_json(ROOT / "scenes/main.yun.scene.json"), [])


class MaterialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "scenes").mkdir()
        (self.root / build.TEX_DIR).mkdir(parents=True)
        for name in build.MATERIALS:
            for slot in swap.PRIMARY_SLOTS:
                (self.root / build.TEX_DIR / f"{name}_{slot}.{swap.SLOT_EXT[slot]}").write_bytes(b"x")

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, doc):
        return swap.validate_material(doc, self.root / "scenes")

    def test_only_glowing_materials_bind_emissive(self):
        for name in build.MATERIALS:
            doc = build.material_doc(name)
            self.assertEqual(self.check(doc), [], name)
            expected = set(swap.PRIMARY_SLOTS) - ({"emissive"} if name != "choga_hanji" else set())
            self.assertEqual(set(doc["textures"]), expected, name)

    def test_glowing_material_requires_emissive_map(self):
        doc = build.material_doc("choga_hanji")
        doc["textures"].pop("emissive")
        self.assertTrue(any("누락: emissive" in e for e in self.check(doc)))

    def test_committed_materials_match_generator(self):
        for name in build.MATERIALS:
            path = ROOT / build.MAT_DIR / f"{name}.yun.mat.json"
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), build.material_doc(name), name)

    def test_generated_materials_obey_engine_schema_keys(self):
        schema = None
        candidate = resolve_engine_root(ROOT)[0]
        if (candidate / "schemas/yun.mat.schema.json").is_file():
            schema = json.loads((candidate / "schemas/yun.mat.schema.json").read_text(encoding="utf-8"))
        if schema is None:
            self.skipTest("YunReal 스키마가 없습니다")
        for name in build.MATERIALS:
            doc = build.material_doc(name)
            self.assertLessEqual(set(doc), set(schema["properties"]), name)
            self.assertLessEqual(set(schema["required"]), set(doc), name)
            ref = schema["properties"]["textures"]["additionalProperties"]
            for entry in doc["textures"].values():
                self.assertLessEqual(set(ref["required"]), set(entry))
                self.assertLessEqual(set(entry), set(ref["properties"]))

    def test_rejects_broken_materials(self):
        good = build.material_doc("hareubang")
        for mutate, expect in (
                (lambda d: d["textures"].pop("occlusion"), "누락: occlusion"),
                (lambda d: d["textures"]["normal"].update(color_space="srgb"), "color_space"),
                (lambda d: d["textures"]["albedo"].update(path="../nope.jpg"), "찾지 못했습니다"),
                (lambda d: d["textures"].update(roughness=d["textures"]["albedo"]), "알 수 없는 텍스처 슬롯"),
                (lambda d: d.update(texture={}), "알 수 없는 최상위 키")):
            doc = json.loads(json.dumps(good))
            mutate(doc)
            self.assertTrue(any(expect in e for e in self.check(doc)), expect)

    def test_paths_resolve_from_scene_dir_not_material_dir(self):
        self.assertIsNotNone(swap.resolve_asset(self.root / "scenes", f"{build.TEX_DIR}/hareubang_albedo.jpg"))
        self.assertIsNone(swap.resolve_asset(self.root / "scenes", "hareubang_albedo.jpg"))


class GeometryTests(unittest.TestCase):
    def check_mesh(self, mesh):
        p, n, uv, idx = mesh.arrays()
        self.assertTrue(np.isfinite(p).all() and np.isfinite(uv).all())
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1.0, atol=1e-3)
        t = compute_tangents(p, n, uv, idx)
        np.testing.assert_allclose(np.linalg.norm(t[:, :3], axis=1), 1.0, atol=1e-3)
        tri = idx.reshape(-1, 3)
        face = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
        self.assertLess(float((np.sum(face * n[tri].sum(1), axis=1) < 0).mean()), 0.005, "와인딩이 법선과 어긋남")
        return p, len(tri)

    def test_hareubang(self):
        p, tris = self.check_mesh(geometry.hareubang()["hareubang"])
        self.assertGreater(tris, 20 * 1660)
        self.assertAlmostEqual(p[:, 1].min(), 0.0, delta=0.03)
        self.assertAlmostEqual(p[:, 1].max(), 2.14, delta=0.05)
        self.assertLess(np.hypot(p[:, 0], p[:, 2]).max(), 0.48, "기존 충돌 반경을 크게 벗어나면 안 된다")

    def test_hareubang_has_no_flipped_triangle(self):
        """눈 테두리 밝은 점의 원인: 삼각형 하나만 뒤집히면 컬링돼 뒤의 지형이 비친다.
        닫힌 곡면에서 같은 방향의 모서리가 두 번 나오면 이웃끼리 감긴 방향이 어긋난 것이다."""
        p, _, _, idx = geometry.hareubang()["hareubang"].arrays()
        weld = np.unique(np.round(p, 6), axis=0, return_inverse=True)[1].reshape(-1)
        tri = weld[idx.reshape(-1, 3)]
        tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 2] != tri[:, 0])]
        edges = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
        self.assertEqual(len(edges) - len(np.unique(edges, axis=0)), 0, "감긴 방향이 어긋난 모서리")
        self.assertEqual(len(np.unique(np.sort(edges, axis=1), axis=0)) * 2, len(edges), "열린 모서리(구멍)")
        q = p[idx.reshape(-1, 3)]
        volume = np.sum(q[:, 0] * np.cross(q[:, 1], q[:, 2])) / 6
        self.assertGreater(volume, 0, "앞면이 바깥을 향해야 한다")

    def test_face_relief_is_front_only(self):
        self.assertGreater(float(geometry.face_relief(np.array(0.0), np.array(1.46))), 0.04)  # 코
        self.assertEqual(float(geometry.face_relief(np.array(0.9), np.array(1.46))), 0.0)     # 뒤통수

    def test_chogajip(self):
        parts = geometry.chogajip(np.random.default_rng(7))
        self.assertEqual(set(parts), set(build.HOUSE_PARTS))
        tris = 0
        for mesh in parts.values():
            p, count = self.check_mesh(mesh)
            tris += count
            self.assertLess(np.abs(p[:, 0]).max(), 6.6 / 2 + 1.0)
            self.assertLess(p[:, 1].max(), 3.8)
        self.assertGreater(tris, 20 * 896)
        for part in ("wood", "stone"):  # 벽·목재는 지붕(최고 3.4m) 아래
            self.assertLess(parts[part].arrays()[0][:, 1].max(), 2.0)

    def test_wall_cells_are_irregular_and_tile_the_wall(self):
        w = 6.6
        holes, _ = geometry._openings(w)
        cells = geometry.wall_cells(np.random.default_rng(7), w, holes)
        areas = np.array([geometry._area(list(p)) for _, p in cells])
        wall = (w - 0.09) * (1.86 - 0.08) - sum((x1 - x0) * (min(y1, 1.86) - max(y0, 0.08)) for x0, x1, y0, y1 in holes)
        self.assertLessEqual(areas.sum(), wall * 1.001, "돌이 서로 겹친다")
        self.assertGreater(areas.sum(), wall * 0.95, "벽에 빈 자리가 있다")
        self.assertLess(max(np.ptp(p[:, 0]) for _, p in cells), 0.9, "비정상적으로 긴 돌")
        self.assertGreater(areas.std() / areas.mean(), 0.45, "돌 크기가 고르다(블록 줄쌓기)")
        heights = np.round([c[1] for c, _ in cells], 2)
        self.assertGreater(len(np.unique(heights)), len(cells) * 0.6, "가로 줄눈이 줄지어 있다")

    def test_deterministic(self):
        a = geometry.chogajip(np.random.default_rng(7))["stone"].arrays()[0]
        b = geometry.chogajip(np.random.default_rng(7))["stone"].arrays()[0]
        np.testing.assert_array_equal(a, b)


class TextureTests(unittest.TestCase):
    def test_channel_conventions(self):
        with tempfile.TemporaryDirectory() as tmp:
            sets = textures.bake_all(Path(tmp), scale=0.0625)
            self.assertEqual(set(sets), {"hareubang", "choga_stone", "choga_thatch", "choga_wood", "choga_hanji"})
            for name, files in sets.items():
                glows = name == "choga_hanji"
                self.assertEqual(set(files), set(swap.PRIMARY_SLOTS) - (set() if glows else {"emissive"}), name)
                self.assertEqual((Path(tmp) / f"{name}_emissive.jpg").exists(), glows, name)
                load = lambda s: np.asarray(Image.open(files[s]).convert("RGB"), np.float32) / 255
                self.assertGreater((load("normal")[..., 2] * 2 - 1).min(), 0.0, f"{name}: 노멀 z 는 양수")
                self.assertLess(load("metallic_roughness")[..., 2].max(), 0.03, f"{name}: 비금속")
                self.assertGreater(load("metallic_roughness")[..., 1].mean(), 0.5, name)
                self.assertGreater(load("occlusion")[..., 0].std(), 0.01, f"{name}: AO 가 평평하다")
                if glows:
                    self.assertGreater(load("emissive").max(), 0.5, name)


class VramTests(unittest.TestCase):
    def test_texture_bytes_counts_unique_textures_with_mips(self):
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4)).save(Path(tmp) / "a.png")
            doc = {"textures": {"albedo": {"path": "a.png"}, "occlusion": {"path": "a.png"}}}
            self.assertEqual(swap.texture_bytes([doc, doc], Path(tmp)), (16 + 4 + 1) * 4)


class ReportTests(unittest.TestCase):
    def test_project_bbox_centres_target(self):
        pose = {"position": [0, 0, 10], "rotation_euler_deg": [0, 0, 0]}
        x0, y0, x1, y1 = report.project_bbox(pose, [-1, -1, -1], [1, 1, 1], 1280, 720)
        self.assertAlmostEqual((x0 + x1) / 2, 640, delta=2)
        self.assertAlmostEqual((y0 + y1) / 2, 360, delta=2)
        self.assertLess(x1 - x0, 200)

    def test_see_through_pixels_counts_background_inside_face(self):
        with tempfile.TemporaryDirectory() as tmp:
            hidden = Image.new("RGB", (10, 10), (136, 113, 78))
            solid = Image.new("RGB", (10, 10), (20, 20, 22))
            solid.putpixel((4, 4), (136, 113, 78))
            solid.putpixel((5, 5), (136, 113, 78))     # 색만 우연히 같은 픽셀 (노멀은 다르다)
            hidden.save(Path(tmp) / "h.png")
            solid.save(Path(tmp) / "s.png")
            Image.new("RGB", (10, 10), (125, 254, 116)).save(Path(tmp) / "hn.png")
            normal = Image.new("RGB", (10, 10), (128, 128, 255))
            normal.putpixel((4, 4), (125, 254, 116))
            normal.save(Path(tmp) / "sn.png")
            shot = {"albedo": Path(tmp) / "s.png", "normal": Path(tmp) / "sn.png"}
            back = {"albedo": Path(tmp) / "h.png", "normal": Path(tmp) / "hn.png"}
            self.assertEqual(report.see_through_pixels(shot, back, (0, 0, 10, 10)), 1)

    def test_asset_metrics_see_only_changed_pixels(self):
        hidden = np.zeros((40, 40, 3), np.float32)
        img = hidden.copy()
        img[10:30, 10:30:2] = 200
        m = report.asset_metrics(img, hidden, (0, 0, 40, 40))
        self.assertEqual(m["pixels"], 200)
        self.assertGreater(m["gradient"], 0)


if __name__ == "__main__":
    unittest.main()
