// node --test tools/asset_factory/test.mjs   (엔진 없이 도는 오케스트레이션 로직 테스트)
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { HITCH_MS, PROBES, assetViews, captureTargets, errorLine, evaluateProbe, footprint, frameSummary, lookAt, isolateMeshPaths, materialWarning, percentile, probeDocument, profileView, withPoseCameras } from "./lib.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const readJson = (p) => JSON.parse(fs.readFileSync(path.join(ROOT, p), "utf8").replace(/^﻿/, ""));

test("프로브는 주 PBR 5종 슬롯을 하나씩만 바꾼다", () => {
    const doc = readJson("materials/asset_factory/hareubang.yun.mat.json");
    const hanji = readJson("materials/asset_factory/choga_hanji.yun.mat.json");
    assert.deepEqual(Object.keys(PROBES).sort(), Object.keys(hanji.textures).sort());
    assert.deepEqual(Object.keys(doc.textures).sort(), Object.keys(PROBES).filter((s) => s !== "emissive").sort(), "발광 없는 재질은 emissive 생략");
    const probed = probeDocument(doc, "normal", "X.png");
    assert.equal(probed.textures.normal.path, "X.png");
    assert.equal(probed.textures.normal.color_space, "linear");
    assert.equal(probed.textures.albedo.path, doc.textures.albedo.path);
    assert.notEqual(doc.textures.normal.path, "X.png");
});

test("프로브 판정은 재질 점유 픽셀 안에서만 본다", () => {
    const img = (...px) => ({ width: px.length, height: 1, data: Buffer.from(px.flatMap((p) => [...p, 255])) });
    const set = (over = {}) => ({ lit: img([100, 100, 100], [50, 50, 50]), albedo: img([10, 10, 10], [10, 10, 10]), normal: img([128, 128, 255], [128, 128, 255]), roughness_metallic: img([0, 200, 0], [0, 200, 0]), ...over });
    const base = set();
    const mask = footprint(base.albedo, img([255, 0, 255], [10, 10, 10]));
    assert.deepEqual(mask, [0]);
    const run = (slot, over) => evaluateProbe(slot, mask, base, set(over), set()).bound;
    assert.ok(run("albedo", {}));
    assert.ok(run("normal", { normal: img([218, 128, 218], [128, 128, 255]) }));
    assert.ok(!run("normal", { normal: img([128, 128, 255], [0, 0, 0]) }), "점유 밖의 변화는 증거가 아니다");
    assert.ok(run("metallic_roughness", { roughness_metallic: img([0, 10, 255], [0, 200, 0]) }));
    assert.ok(run("emissive", { lit: img([40, 220, 40], [50, 50, 50]) }));
    assert.ok(!run("emissive", { lit: img([200, 200, 200], [50, 50, 50]) }), "단순 노출 변화는 emissive 가 아니다");
    assert.ok(run("occlusion", { lit: img([60, 60, 60], [90, 90, 90]) }));
    assert.ok(!run("occlusion", { lit: img([100, 100, 100], [10, 10, 10]) }));
});

test("엔진 로그 분류", () => {
    assert.ok(materialWarning("[warn] Material 'x.yun.mat.json': texture 'albedo' not found: a.png"));
    assert.ok(materialWarning("[warn] Material texture upload failed: oom"));
    assert.ok(!materialWarning("[info] Loaded scene"));
    assert.ok(errorLine("Vulkan Validation: VUID-vkCmdDraw-None-02699"));
    assert.ok(!errorLine("[info] ready"));
});

test("기준점 씬의 메시 문자열은 현재 씬과 겹치지 않는다", () => {
    // 엔진 mesh_cache 의 키는 씬 폴더가 아니라 MeshRenderer.mesh 문자열이다. 겹치면 B 메시가 C 에 재사용된다.
    const scene = { entities: [{ id: "a", components: { MeshRenderer: { mesh: "../assets/m/x.gltf" } } }, { id: "cam", components: {} }, { id: "p", components: { MeshRenderer: { mesh: "procedural://uv_sphere" } } }] };
    const out = isolateMeshPaths(scene, "baseline_abc");
    assert.equal(out.entities[0].components.MeshRenderer.mesh, "../../baseline_abc/assets/m/x.gltf");
    assert.equal(out.entities[2].components.MeshRenderer.mesh, "procedural://uv_sphere");
    assert.equal(scene.entities[0].components.MeshRenderer.mesh, "../assets/m/x.gltf");
    assert.deepEqual(isolateMeshPaths(out, "baseline_abc"), out, "두 번 적용해도 같다");
});

test("lookAt: -Z 전방 규약", () => {
    assert.deepEqual(lookAt([0, 0, 5], [0, 0, 0]).rotation_euler_deg.map((v) => Math.round(v) + 0), [0, 0, 0]);
    assert.equal(Math.round(lookAt([5, 0, 0], [0, 0, 0]).rotation_euler_deg[1]), 90);
    assert.equal(Math.round(lookAt([0, 5, 5], [0, 0, 0]).rotation_euler_deg[0]), -45);
});

test("촬영 대상은 환경 glTF 의 첫 돌하르방·초가", () => {
    const camera = readJson("scenes/main.yun.scene.json").entities.find((e) => e.id === "main_camera");
    const { packs, eye } = captureTargets(readJson("assets/meshes/jeju_environment.gltf"), camera);
    assert.deepEqual(packs.map((p) => p.name), ["hareubang", "choga"]);
    for (const p of packs) assert.ok(p.bounds_min.every((v, i) => v < p.bounds_max[i]));
    assert.equal(eye.length, 6);
    const materials = fs.readdirSync(path.join(ROOT, "materials/asset_factory")).map((f) => f.replace(".yun.mat.json", ""));
    for (const name of materials) assert.ok(eye.some((v) => v.materials.includes(name)), `${name}: 프로브할 시점이 없다`);
});

test("capture_views 에셋 시점: 눈높이 5 + 돌하르방·초가 6방위", () => {
    const camera = readJson("scenes/main.yun.scene.json").entities.find((e) => e.id === "main_camera");
    const views = assetViews(readJson("assets/meshes/jeju_environment.gltf"), camera);
    const names = views.map((v) => v.name);
    assert.equal(new Set(names).size, names.length);
    for (const name of ["eye/choga_front", "eye/choga_far", "eye/hareubang_eyes", "choga/top_down", "hareubang/orbit_back"]) assert.ok(names.includes(name), name);
    assert.equal(views.length, 15);
    for (const { pose } of views) assert.ok([...pose.position, ...pose.rotation_euler_deg].every(Number.isFinite));
    assert.ok(views.find((v) => v.name === "choga/top_down").pose.rotation_euler_deg[0] < -80, "위에서 내려다본다");
});

// 다중 프레임을 아는 엔진(frames_sampled 반환)과 모르는 구버전을 흉내 낸다.
const fakeClient = (multi, times) => {
    const calls = [];
    let i = 0;
    return {
        calls,
        async call(name, args) {
            calls.push(args.frames);
            const base = { width: 1600, height: 900, validation_errors: 0, total_cpu_ms: times[i % times.length], total_gpu_ms: 4, passes: [] };
            if (!multi) { i++; return base; }
            const mine = Array.from({ length: args.frames }, () => times[i++ % times.length]).sort((a, b) => a - b);
            return { ...base, frames_sampled: args.frames, p50_ms: percentile(mine, 0.5), p95_ms: percentile(mine, 0.95), max_ms: mine.at(-1), hitch_count: mine.filter((v) => v > HITCH_MS).length };
        },
    };
};

test("프로파일러는 다중 프레임 API 를 한 번만 부른다", async () => {
    const client = fakeClient(true, [8, 9, 30]);
    const g = await profileView(client, 30);
    assert.deepEqual(client.calls, [30]);
    assert.equal(g.length, 1);
    assert.deepEqual([g[0].mode, g[0].n, g[0].max, g[0].over], ["multi", 30, 30, 10]);
});

test("600 프레임 상한을 넘으면 나눠 부른다", async () => {
    const client = fakeClient(true, [8]);
    const g = await profileView(client, 700);
    assert.deepEqual(client.calls, [600, 100]);
    assert.equal(g.reduce((n, x) => n + x.n, 0), 700);
});

test("시점 카메라를 지정하면 모든 호출에 camera_entity 를 보낸다", async () => {
    const seen = [];
    const client = { async call(name, args) { seen.push(args); return { total_cpu_ms: 8, total_gpu_ms: 4 }; } };
    await profileView(client, 2, "perf_cam_3");
    assert.deepEqual(seen.map((a) => a.camera_entity), ["perf_cam_3", "perf_cam_3", "perf_cam_3"]);
});

test("시점마다 카메라 엔티티를 넣되 주 카메라와 스크립트는 건드리지 않는다", () => {
    const scene = { entities: [{ id: "main_camera", tags: ["player"], components: { Transform: { position: [0, 0, 0], rotation_euler_deg: [0, 0, 0], scale: [1, 1, 1] }, Camera: { fov_deg: 55, primary: true }, ScriptComponent: {} } }] };
    const { scene: out, ids } = withPoseCameras(scene, [{ name: "hero", position: [1, 2, 3], rotation_euler_deg: [4, 5, 6] }], "main_camera");
    assert.deepEqual(ids, ["perf_cam_0"]);
    assert.deepEqual(out.entities[0], scene.entities[0]);
    assert.deepEqual(out.entities[1], { id: "perf_cam_0", name: "perf_cam_0", tags: [], components: { Transform: { position: [1, 2, 3], rotation_euler_deg: [4, 5, 6], scale: [1, 1, 1] }, Camera: { fov_deg: 55, primary: false } } });
    assert.equal(scene.entities.length, 1);
});

test("구버전 엔진이면 1프레임 호출 반복으로 폴백한다", async () => {
    const client = fakeClient(false, [8, 9, 30, 10]);
    const [g] = await profileView(client, 4);
    assert.deepEqual(client.calls, [4, 1, 1, 1, 1]);
    assert.deepEqual([g.mode, g.n, g.p50, g.p95, g.max, g.over], ["single", 4, 9, 30, 30, 1]);
});

test("프레임 요약: 전체 p95 의 상한과 예산 판정", () => {
    assert.equal(percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.5), 5);
    assert.equal(percentile(Array.from({ length: 100 }, (_, i) => i + 1), 0.95), 95);
    assert.throws(() => percentile([], 0.5));
    const group = (view, p95, over, n = 30) => ({ view, mode: "multi", n, p50: 9, p95, max: p95 + 5, over, gpu: 4, passes: [] });
    const good = frameSummary([group("a", 12, 0), group("b", 15, 0)], 16.67);
    assert.deepEqual([good.n, good.frame_ms.p95_max, good.frame_ms.p95_min, good.frame_ms.max, good.pass], [60, 15, 12, 20, true]);
    // 한 시점이 느려도 16.6ms 초과가 전체의 5% 이하면 전체 p95 는 예산 안이다
    const spike = frameSummary([group("a", 20, 3), group("b", 12, 0)], 16.67);
    assert.deepEqual([spike.worst_view_p95, spike.over_budget, spike.pass], [20, 3, true]);
    assert.equal(frameSummary([group("a", 20, 4), group("b", 12, 0)], 16.67).pass, false);
});
