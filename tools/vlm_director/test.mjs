// node --test tools/vlm_director/test.mjs   (엔진 없이 도는 순수 로직 검증)
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import os from "node:os";
import { createHeuristicBackend } from "./backends/heuristic.mjs";
import { capturePack, playerEnv, probeInvariance, resolveVulkanSdk, saveFinalScene } from "./engine.mjs";
import { decide, measure, scoreMetrics } from "./metrics.mjs";
import { judge } from "./report.mjs";
import { environmentState, sanitizeChanges, toJsonPatch } from "./patch.mjs";
import { decodePng, encodePng } from "./png.mjs";
import { CLASS, loadTerrain, segmentView } from "./segment.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const scene = JSON.parse(fs.readFileSync(path.join(ROOT, "scenes/main.yun.scene.json"), "utf8"));

const solid = (r, g, b, width = 8, height = 8) => {
    const data = Buffer.alloc(width * height * 4);
    for (let i = 0; i < width * height; i++) data.set([r, g, b, 255], i * 4);
    return { width, height, data };
};
const mask = (cls) => ({ width: 8, height: 8, classes: new Uint8Array(64).fill(cls), distance: new Float32Array(64).fill(200) });

test("PNG 인코드/디코드 왕복", () => {
    const image = solid(12, 200, 34, 5, 3);
    image.data.set([1, 2, 3, 255], 16);
    assert.deepEqual(decodePng(encodePng(image)), image);
});

test("협재 해안: 내륙에서 바다를 보면 하늘·바다·백사장이 위에서 아래로 잡힌다", () => {
    const terrain = loadTerrain(scene, path.join(ROOT, "scenes"));
    const m = segmentView(terrain, { position: [-470, 15, 200], rotation_euler_deg: [-8, 0, 0] }, { width: 32, height: 18 });
    const at = (x, y) => m.classes[y * 32 + x];
    assert.equal(at(16, 0), CLASS.SKY);
    assert.ok(m.classes.includes(CLASS.SHALLOW));
    assert.ok([CLASS.SAND, CLASS.LAND].includes(at(16, 17)));
});

test("에메랄드 물이 회청색 물보다 높은 점수", () => {
    const score = (r, g, b) => scoreMetrics(measure([{ image: solid(r, g, b), mask: mask(CLASS.SHALLOW) }])).parts.emerald_water;
    assert.ok(score(40, 170, 160) > score(110, 125, 140) + 10);
});

test("점수·경고·프레임 예산이 악화되면 롤백", () => {
    const state = (total, warnings, frameMs) => ({ score: { total }, warnings, frameMs, validationErrors: 0 });
    assert.equal(decide(state(50, 0, 10), state(53, 0, 10)).keep, true);
    assert.equal(decide(state(50, 0, 10), state(50.1, 0, 10)).keep, false);
    assert.equal(decide(state(50, 0, 10), state(60, 1, 10)).keep, false);
    assert.equal(decide(state(50, 0, 10), state(60, 0, 20)).keep, false);
});

test("허용 목록 밖 패치는 거부, 범위는 제한, 인덱스는 컴포넌트로 찾는다", () => {
    const state = environmentState(scene);
    assert.throws(() => sanitizeChanges([{ component: "Camera", field: "fov_deg", value: 10 }], state));
    const changes = sanitizeChanges([{ component: "PostProcessVolume", field: "exposure_ev", value: 99 }], state);
    assert.equal(changes[0].value, 3);
    const [op] = toJsonPatch(changes, scene);
    assert.equal(scene.entities[Number(op.path.split("/")[2])].id, "sky_env");
});

test("휴리스틱은 결정적이고 롤백된 처방을 반복하지 않는다", async () => {
    const metrics = measure([{ image: solid(110, 125, 140), mask: mask(CLASS.SHALLOW) }]);
    // 씬 파일은 물 광학 기본값을 생략하므로 라이브 문서처럼 채운다.
    const live = structuredClone(scene);
    const water = live.entities.find((e) => e.components.WaterSurface).components.WaterSurface;
    Object.assign(water, { absorption_rgb: [0.45, 0.07, 0.02], scatter_color: [0, 0.2, 0.26], scatter_strength: 1, reflection_strength: 1, wave_height_m: 0.6 });
    const input = { metrics, score: scoreMetrics(metrics), warnings: [], state: environmentState(live), history: [] };
    const backend = createHeuristicBackend();
    const a = await backend.diagnose(input);
    assert.deepEqual(a, await backend.diagnose(input));
    const b = await backend.diagnose({ ...input, history: [{ defectId: a.defectId, moveId: a.moveId, keep: false }] });
    assert.notEqual(b.moveId, a.moveId);
});

test("환경 상태 비교는 엔티티 순서에 영향받지 않는다", () => {
    const reversed = { ...scene, entities: [...scene.entities].reverse() };
    assert.equal(JSON.stringify(environmentState(reversed)), JSON.stringify(environmentState(scene)));
});

const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "vlm-director-test-"));
const VIEWS = ["hero", "top_down"];

/** 엔진 대역. leak 은 review pack 이 라이브 씬을 오염시키는 옛 결함을 흉내 낸다. */
function fakeEngine({ leak = false, restored = true, saveDrift = false } = {}) {
    const calls = [];
    const doc = {
        entities: [
            { id: "main_camera", components: { Transform: { position: [-478, 3.8, 178] } } },
            { id: "jeju_wind", components: { Transform: { position: [0, -100, 0] } } },
        ],
    };
    const files = new Map();
    return {
        calls, doc,
        async call(name, args) {
            calls.push([name, args]);
            if (name === "scene.inspect") return structuredClone(doc);
            if (name === "render.capture_review_pack") {
                if (leak) doc.entities[1].components.Transform.position = [-478, 3.8, 178];
                fs.mkdirSync(args.output_dir, { recursive: true });
                const views = args.views.map((v) => {
                    const file = path.join(args.output_dir, `${v}.png`);
                    fs.writeFileSync(file, v);
                    return { name: v, pose: {}, analyzed_path: file, exposure: { warnings: [] } };
                });
                return { camera_applied: true, camera_restored: restored, camera_entity: "main_camera", views };
            }
            if (name === "scene.save") {
                fs.writeFileSync(args.scene_path, JSON.stringify(doc));
                files.set(args.scene_path, structuredClone(doc));
                return { ok: true, scene_path: args.scene_path, entity_count: doc.entities.length };
            }
            if (name === "scene.load") {
                const loaded = structuredClone(files.get(args.scene_path));
                if (saveDrift) loaded.entities[0].components.Transform.position = [0, 0, 0];
                doc.entities = loaded.entities;
                return { ok: true };
            }
            throw new Error(`unexpected tool ${name}`);
        },
    };
}
const capture = { bounds_min: [0, 0, 0], bounds_max: [1, 1, 1], views: VIEWS, frames: 16, camera_entity_id: "main_camera" };

test("review pack 은 모든 뷰를 한 번에, 카메라 포인터 없이 호출한다", async () => {
    const engine = fakeEngine();
    const pack = await capturePack(engine, capture, tmp());
    const [, args] = engine.calls.find(([n]) => n === "render.capture_review_pack");
    assert.deepEqual(args.views, VIEWS);
    assert.equal("camera_transform_pointer" in args, false);
    assert.equal("camera_entity_id" in args, false);
    assert.equal(pack.views.length, 2);
    assert.equal(engine.calls.some(([n]) => n === "scene.patch"), false);
});

test("라이브 씬이 오염되거나 camera_restored 가 거짓이면 실패한다", async () => {
    await assert.rejects(capturePack(fakeEngine({ leak: true }), capture, tmp()), /jeju_wind/);
    await assert.rejects(capturePack(fakeEngine({ restored: false }), capture, tmp()), /camera_restored/);
});

test("2회 연속 호출 불변성 기록은 오염을 숨기지 않는다", async () => {
    const clean = await probeInvariance(fakeEngine(), capture, tmp(), ["main_camera", "jeju_wind"]);
    assert.equal(clean.ok, true);
    assert.equal(clean.calls.length, 2);
    assert.equal(clean.calls[1].distinct_view_images, 2);
    const dirty = await probeInvariance(fakeEngine({ leak: true }), capture, tmp(), ["main_camera", "jeju_wind"]);
    assert.equal(dirty.ok, false);
    assert.equal(dirty.calls[0].camera_restored, true);
    assert.equal(dirty.calls[0].scene_unchanged, false);
});

test("scene.save 는 원본을 건드리지 않고 다시 불러 검증한 뒤 out 으로 옮긴다", async () => {
    const dir = tmp();
    const original = path.join(dir, "main.yun.scene.json");
    fs.writeFileSync(original, "원본");
    const outDir = path.join(dir, "out");
    fs.mkdirSync(outDir);
    const saved = await saveFinalScene(fakeEngine(), { sceneFile: original, outDir, stamp: "t" });
    assert.equal(saved.ok, true);
    assert.equal(fs.readFileSync(original, "utf8"), "원본");
    assert.ok(fs.existsSync(saved.path));
    assert.equal(path.dirname(saved.path), outDir);
    assert.deepEqual(fs.readdirSync(dir).sort(), ["main.yun.scene.json", "out"]);
    const drift = await saveFinalScene(fakeEngine({ saveDrift: true }), { sceneFile: original, outDir, stamp: "d" });
    assert.equal(drift.ok, false);
});

test("Vulkan SDK 는 인자·환경 변수 우선, 없으면 LOCALAPPDATA 의 최신 버전", () => {
    const local = tmp();
    for (const v of ["1.4.9.0", "1.4.363.1"]) fs.mkdirSync(path.join(local, "YunReal", "VulkanSDK", v, "Bin"), { recursive: true });
    const latest = path.join(local, "YunReal", "VulkanSDK", "1.4.363.1");
    assert.equal(resolveVulkanSdk(undefined, { LOCALAPPDATA: local }), latest);
    assert.equal(resolveVulkanSdk(undefined, { LOCALAPPDATA: local, VULKAN_SDK: "X" }), "X");
    assert.equal(resolveVulkanSdk("Y", { VULKAN_SDK: "X" }), "Y");
    const env = playerEnv(latest, { Path: "z" });
    assert.equal(env.VULKAN_SDK, latest);
    assert.ok(env.Path.startsWith(path.join(latest, "Bin") + path.delimiter));
});

test("노출 경고·프레임 예산은 중간 라운드까지 전부 판정한다", () => {
    const state = (extra = {}) => ({ score: { total: 90 }, warnings: 0, frameMs: 8, validationErrors: 0, profile: { width: 1, height: 1, validated_frame_ms: 9 }, ...extra });
    const run = {
        r0: state(), final: state({ score: { total: 96 } }),
        events: Array.from({ length: 5 }, () => ({ before: state(), after: state() })),
        engine: { errorLines: [], validationLayerLoaded: true }, exitCode: 0,
        target: { performance: { frame_budget_ms: 16.67 } }, invariance: { ok: true }, saved: { ok: true },
    };
    assert.equal(judge(run).pass, true);
    run.events[2].after = state({ warnings: 1 });
    assert.equal(judge(run).pass, false);
    run.events[2].after = state({ frameMs: 20 });
    assert.equal(judge(run).pass, false);
    run.events[2].after = state();
    run.saved = { ok: false };
    assert.equal(judge(run).pass, false);
});
