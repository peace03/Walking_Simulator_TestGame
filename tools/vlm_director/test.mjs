// node --test tools/vlm_director/test.mjs   (엔진 없이 도는 순수 로직 검증)
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { createHeuristicBackend } from "./backends/heuristic.mjs";
import { decide, measure, scoreMetrics } from "./metrics.mjs";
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
