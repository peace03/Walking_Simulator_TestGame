// node --test tools/asset_factory/test.mjs   (엔진 없이 도는 오케스트레이션 로직 테스트)
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { PROBES, captureTargets, errorLine, evaluateProbe, footprint, frameSummary, lookAt, materialWarning, percentile, probeDocument } from "./lib.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const readJson = (p) => JSON.parse(fs.readFileSync(path.join(ROOT, p), "utf8").replace(/^﻿/, ""));

test("프로브는 주 PBR 5종 슬롯을 하나씩만 바꾼다", () => {
    const doc = readJson("materials/asset_factory/hareubang.yun.mat.json");
    assert.deepEqual(Object.keys(PROBES).sort(), Object.keys(doc.textures).sort());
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
    assert.equal(eye.length, 3);
});

test("프레임 요약: p95 와 예산 초과", () => {
    assert.equal(percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.5), 5);
    assert.equal(percentile(Array.from({ length: 100 }, (_, i) => i + 1), 0.95), 95);
    assert.throws(() => percentile([], 0.5));
    const samples = Array.from({ length: 20 }, (_, i) => ({ view: "a", cpu: i === 0 ? 30 : 5, gpu: 8, passes: [] }));
    const s = frameSummary(samples, 16.67);
    assert.equal(s.frame_ms.p50, 8);
    assert.equal(s.frame_ms.max, 30);
    assert.equal(s.over_budget, 1);
});
