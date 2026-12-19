#!/usr/bin/env node
// 대표 시점 헤드리스 촬영과 전후 비교. 엔진·생성기 변경의 회귀 확인용 (실제 yunreal_player --mcp, 검증 레이어 켬).
//   node tools/capture_views.mjs --out out/views/before
//   node tools/capture_views.mjs --out out/views/after --compare out/views/before
//   node tools/capture_views.mjs --out out/views/after --perf 300   (시점마다 300프레임 프로파일, 검증 레이어 끈 별도 인스턴스)
//   node tools/capture_views.mjs --scene scenes/asset_factory.yun.scene.json --views asset --perf 300 --perf-variants scene
//   node tools/capture_views.mjs --out out/views/lake --only spawn,baengnokdam_shore --perf 300 --perf-variants scene,no_lake
//     (돌하르방·초가 눈높이·근접·6방위 시점, 식생 그림자 비교 씬 없이)
// 결과: <out>/<시점>/lit.png, <out>/summary.json (재질 경고·Vulkan 에러·검증 레이어 로드 여부, --compare 시 픽셀 차이,
// --perf 시 프레임 시간·패스별 GPU·식생 카운터, 그리고 식생 그림자를 끈 같은 씬과의 차이 = 식생 그림자 비용).
// 엔진 루트는 tools/engine_root.mjs 규칙(--engine-root > YUNREAL_ROOT > yunreal.local.json > yunreal.project.json).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { HITCH_MS, assetViews, errorLine, frameSummary, lookAt, materialWarning, withPoseCameras } from "./asset_factory/lib.mjs";
import { playerEnv, resolvePlayer, resolveVulkanSdk } from "./vlm_director/engine.mjs";
import { McpClient } from "./vlm_director/mcp_client.mjs";
import { decodePng } from "./vlm_director/png.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CAMERA = "main_camera";
const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8").replace(/^﻿/, ""));

/** 환경 glTF 의 첫 배치(meshName) 기준 시점: eye/target 은 배치 위치에서의 월드 오프셋. */
function near(env, meshName, eye, target) {
    const node = env.nodes.find((n) => env.meshes[n.mesh]?.name === meshName);
    if (!node) throw new Error(`환경 glTF 에 ${meshName} 배치가 없습니다.`);
    const at = (o) => node.translation.map((v, i) => v + o[i]);
    return lookAt(at(eye), at(target));
}

/** near() 와 같되 오프셋을 배치의 yaw(쿼터니언)로 돌려, 로컬 +Z(오두막 앞면) 기준으로 잡는다. nth = 같은 소품의 n번째 배치. */
function nearRot(env, meshName, eye, target, nth = 0) {
    const node = env.nodes.filter((n) => env.meshes[n.mesh]?.name === meshName)[nth];
    if (!node) throw new Error(`환경 glTF 에 ${meshName} #${nth} 배치가 없습니다.`);
    const q = node.rotation ?? [0, 0, 0, 1];
    const yaw = 2 * Math.atan2(q[1], q[3]);
    const rot = (o) => [o[0] * Math.cos(yaw) + o[2] * Math.sin(yaw), o[1], -o[0] * Math.sin(yaw) + o[2] * Math.cos(yaw)];
    const at = (o) => node.translation.map((v, i) => v + rot(o)[i]);
    return lookAt(at(eye), at(target));
}

/** 실사 마감(데칼·창 인테리어·암벽) 대표 시점. */
export const FINISH_VIEWS = (env) => [
    { name: "hut_front", pose: nearRot(env, "house_0", [1.5, 1.7, 7.5], [0.5, 1.2, 1.9]) },     // 오두막 앞면 정면(창·처마 물 얼룩·바닥 때)
    { name: "hut_window", pose: nearRot(env, "house_0", [1.2, 1.5, 4.2], [2.0, 1.15, 1.9]) },   // 창 근접(인테리어 매핑)
    { name: "hut_side", pose: nearRot(env, "house_0", [8.5, 1.7, 2.0], [3.3, 1.1, 0.0]) },     // 측면 벽(균열·물 얼룩)
    { name: "wall_close", pose: lookAt([-468.2, 3.3, 174.1], [-467.0, 2.3, 177.4]) },      // 돌담 면(이끼 데칼)
    { name: "hut_wall_close", pose: lookAt([-449.6, 3.2, 174.0], [-447.9, 2.4, 179.0]) },  // 오두막 앞벽 근접(물 얼룩·때)
    { name: "hut_enter_front", pose: nearRot(env, "hut_0", [2.5, 1.7, 10.5], [0.0, 1.5, 3.0]) },  // 진입 가능한 초가 정면
    { name: "hut_interior", pose: nearRot(env, "hut_0", [0.0, 1.6, 2.6], [0.4, 1.2, -2.2]) },    // 초가 실내 (온돌방·부뚜막 쪽)
    { name: "hut_interior_shelf", pose: nearRot(env, "hut_0", [-0.6, 1.5, 1.2], [-0.5, 0.9, -2.0]) },  // 선반·옹기
    { name: "rock_close", pose: lookAt([-545.0, 3.0, 162.0], [-544.0, 0.4, 157.0]) },
];

/** 소품 재질이 고르게 보이는 기본 시점. 다른 작업은 자기 시점을 덧붙여 쓴다.
 * 식생은 FoliageField 로 옮겨 환경 glTF 에 없으므로 식생 시점은 월드 좌표로 고정한다(전후 비교가 같은 자리를 본다). */
export function defaultViews(env, camera) {
    const { position, rotation_euler_deg } = camera.components.Transform;
    return [
        { name: "spawn", pose: { position, rotation_euler_deg } },
        { name: "hareubang", pose: near(env, "hareubang_0", [1.2, 1.8, 3.0], [0, 1.2, 0]) },
        { name: "choga", pose: near(env, "house_0", [4, 2.2, 11], [0, 1.6, 0]) },
        { name: "lighthouse", pose: near(env, "lighthouse_0", [20, 6, 20], [0, 7, 0]) },
        { name: "orchard", pose: lookAt([-166.4, 21.3, 243.8], [-171.4, 20.4, 238.8]) },
        { name: "beacon", pose: near(env, "beacon_0", [5, 2.5, 5], [0, 1.2, 0]) },
        ...FOLIAGE_VIEWS,
        ...WATER_VIEWS,
        ...FINISH_VIEWS(env),
    ];
}

/** 물 대표 시점: 협재 히어로 패치 서쪽 경계(x -561) 너머 만 둘레 포말, 백록담 화구호. */
export const WATER_VIEWS = [
    { name: "hyeopjae_edge", pose: lookAt([-545, 4.9, 172], [-600, 0.2, 157]) },      // 해변 눈높이: 구운 포말 -> 동적 포말 경계
    { name: "hyeopjae_bay", pose: lookAt([-560, 16.0, 200], [-585, 0.0, 150]) },     // 경계 위 내려다보기
    { name: "sea_horizon", pose: lookAt([-548, 5.5, 175], [-900, 2.5, 150]) },      // 먼바다 수평선 방향(먼바다 FFT 옵션 비교)
    { name: "sea_aerial", pose: lookAt([-570, 45, 215], [-800, 0, 120]) },            // 위에서 넓은 바다
    { name: "baengnokdam_rim", pose: lookAt([28, 149.5, 6], [-4, 128.5, -2]) },     // 화구 테두리에서 호수
    { name: "baengnokdam_shore", pose: lookAt([17.5, 130.6, 3], [-10, 128.4, -4]) }, // 호숫가 눈높이
    { name: "baengnokdam_top", pose: lookAt([0, 185, 22], [0, 128.5, 0]) },          // 위에서 호수 전체(물가 포말 테두리)
];

/** 식생 대표 시점 (eye, target 월드 좌표; 지면 높이는 generate_jeju_world.H 로 구함). */
export const FOLIAGE_VIEWS = [
    { name: "orchard_rows", pose: lookAt([-118, 28.0, 224], [-130, 18.6, 262]) },      // 과수원 입구에서 감귤 열
    { name: "orchard_close", pose: lookAt([-168.6, 20.5, 241.6], [-171.4, 20.6, 238.8]) }, // 감귤 수관 근경
    { name: "camellia", pose: lookAt([-455, 3.9, 188], [-459.3, 4.4, 183.9]) },         // 협재 마을 동백
    { name: "palm_beach", pose: lookAt([-548, 5.0, 180], [-542.5, 7.0, 168.2]) },       // 협재 야자수
    { name: "palm_close", pose: lookAt([-545.5, 4.9, 171.5], [-542, 9.5, 167.5]) },      // 야자 잎 근접(엔진 요청서 ECR-G: 유리 같은 잎)
    { name: "palm_far_shadow", pose: lookAt([-396, 3.9, 145], [-542.5, 2.6, 168.2]) },   // 100m 밖 임포스터 줄기 밑동 그림자(엔진 요청서)
    { name: "saebyeol_close", pose: lookAt([-243, 44.0, 100], [-250, 43.3, 92]) },        // 억새 근경(모델 교체 확인)
    { name: "gotjawal", pose: lookAt([-360, 10.3, 50], [-380, 9.5, 20]) },              // 서쪽 곶자왈 활엽수
    { name: "saebyeol", pose: lookAt([-236, 37.2, 124], [-255, 44.0, 75]) },            // 새별오름 억새
    { name: "halla_forest", pose: lookAt([7, 143.0, 38], [10, 70, 140]) },              // 한라산 전망 데크에서 숲 띠
];

/** 2차 실사 교체(해변 소품·초가 지붕·잔디) 근접 시점. 32시점 성능 표본과 섞이지 않게 --views pass2 로만 더한다. */
export const PASS2_VIEWS = (env) => [
    { name: "hut_roof", pose: nearRot(env, "hut_0", [6.5, 3.4, 7.5], [0.0, 3.0, 0.0]) },          // 초가 지붕 처마·용마루
    { name: "hut_eave", pose: nearRot(env, "hut_0", [2.8, 1.75, 4.6], [1.2, 2.6, 1.6]) },          // 처마 밑에서 올려다보기(두께감)
    { name: "conch_beach", pose: lookAt([-413.2, 3.5, 156.6], [-415, 2.15, 154]) },               // 해변 소라(pearl_6)
    { name: "tewak_pier", pose: lookAt([-437.6, 3.7, 153.2], [-440.1, 2.5, 150.0]) },             // 부두 위 테왁
    { name: "boat_close", pose: lookAt([-423.5, 3.2, 136.5], [-428, 0.3, 128]) },                 // 테우 배
    { name: "basket_close", pose: lookAt([-112.3, 26.8, 232.2], [-114.5, 25.5, 229.5]) },         // 감귤 수확 바구니
    { name: "grass_close", pose: lookAt([-300, 17.6, 140], [-303, 16.2, 132]) },                  // 잔디 근경
];

/** 같은 크기 RGBA 두 장의 차이: 채널 최대·평균 절대 차, 어느 채널이든 threshold 를 넘는 픽셀 비율. */
export function diffImages(a, b, threshold = 2) {
    if (a.width !== b.width || a.height !== b.height) throw new Error("이미지 크기가 다릅니다");
    let max = 0, sum = 0, over = 0;
    for (let p = 0; p < a.data.length; p += 4) {
        let px = 0;
        for (let c = 0; c < 3; c++) {
            const d = Math.abs(a.data[p + c] - b.data[p + c]);
            sum += d;
            if (d > px) px = d;
        }
        if (px > max) max = px;
        if (px > threshold) over++;
    }
    const pixels = a.width * a.height;
    return { max_abs: max, mean_abs: sum / (pixels * 3), over_threshold_ratio: over / pixels, threshold };
}

export const TEMP_SCENE = "capture_views.tmp.yun.scene.json"; // scenes/*.tmp.yun.scene.json 는 git 무시

/** 시점마다 카메라 엔티티를 넣은 임시 씬(같은 폴더라 상대 경로 유지). mutate(doc) 로 변형본도 만든다. */
function poseScene(scene, views, suffix = "", mutate = (d) => d) {
    const { scene: doc, ids } = withPoseCameras(readJson(scene), views.map((v) => v.pose), CAMERA);
    const file = path.join(path.dirname(scene), suffix ? TEMP_SCENE.replace(".tmp.", `.${suffix}.tmp.`) : TEMP_SCENE);
    fs.writeFileSync(file, JSON.stringify(mutate(doc), null, 2));
    return { file, ids };
}

/** FoliageField 종의 그림자를 모두 끈 씬 (식생 그림자 비용 = 원본 - 이 씬). */
export function withoutFoliageShadows(doc) {
    for (const e of doc.entities) for (const sp of e.components.FoliageField?.species ?? []) sp.cast_shadows = false;
    return doc;
}

const isShadowPass = (name) => /shadow|csm|cascade/i.test(name);

async function profile(client, views, ids, frames) {
    const groups = [];
    for (const [i, view] of views.entries()) {
        const r = await client.call("render.profile_frame", { frames, camera_entity: ids[i] });
        const passes = r.passes ?? [];
        groups.push({
            view: view.name, mode: "multi", n: r.frames_sampled, p50: r.p50_ms, p95: r.p95_ms, max: r.max_ms, over: r.hitch_count,
            gpu: r.total_gpu_ms, cpu: r.total_cpu_ms, passes,
            shadow_gpu_ms: passes.filter((p) => isShadowPass(p.pass_name)).reduce((t, p) => t + p.gpu_time_ms, 0),
            foliage: r.foliage, mesh_lod_instances: r.mesh_lod_instances,
        });
    }
    return groups;
}

/** 검증 레이어 끈 인스턴스에서 원본·식생 그림자 끔 씬을 번갈아 rounds 번 잰다. */
export async function measure({ exe, engineRoot, sdk, scene, views, frames, rounds, onLog, perfSize = [1920, 1080],
    mutations = { scene: (d) => d, no_foliage_shadow: withoutFoliageShadows } }) {
    const variants = Object.fromEntries(Object.entries(mutations).map(([tag, fn]) => [tag, poseScene(scene, views, tag.replace(/_/g, ""), fn)]));
    const client = new McpClient(exe, ["--project", ROOT, "--mcp", "--no-validation", "--width", String(perfSize[0]), "--height", String(perfSize[1])], { cwd: engineRoot, env: playerEnv(sdk), onLog });
    const samples = Object.fromEntries(Object.keys(variants).map((k) => [k, []]));
    try {
        await client.request("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "capture-views-perf", version: "1" } });
        for (let round = 0; round < rounds; round++) {
            for (const [tag, { file, ids }] of Object.entries(variants)) {
                await client.call("scene.load", { scene_path: file });
                await profile(client, views.slice(0, 1), ids, 120); // 로드 직후 업로드·식생 빌드는 표본에서 뺀다
                samples[tag].push(...(await profile(client, views, ids, frames)).map((g) => ({ round, ...g })));
                console.log(`[perf] round ${round + 1} ${tag}`);
            }
        }
    } finally {
        await client.close();
        for (const { file } of Object.values(variants)) fs.rmSync(file, { force: true });
    }
    const out = {};
    for (const [tag, groups] of Object.entries(samples)) {
        const median = (v) => [...v].sort((a, b) => a - b)[Math.floor(v.length / 2)];
        out[tag] = {
            ...frameSummary(groups, 16.67),
            round_p50: Object.fromEntries([...new Set(groups.map((g) => g.round))].map((r) => [r, +median(groups.filter((g) => g.round === r).map((g) => g.p50)).toFixed(3)])),
            shadow_gpu_ms: Object.fromEntries(views.map((v) => [v.name, median(groups.filter((g) => g.view === v.name).map((g) => g.shadow_gpu_ms))])),
            foliage: Object.fromEntries(views.map((v) => [v.name, groups.find((g) => g.view === v.name)?.foliage])),
            mesh_lod_instances: Object.fromEntries(views.map((v) => [v.name, groups.find((g) => g.view === v.name)?.mesh_lod_instances])),
        };
    }
    if (!out.scene || !out.no_foliage_shadow) return out;
    out.foliage_shadow_cost = Object.fromEntries(views.map((v) => [v.name, {
        shadow_gpu_ms: +(out.scene.shadow_gpu_ms[v.name] - out.no_foliage_shadow.shadow_gpu_ms[v.name]).toFixed(3),
        frame_p95_ms: +((out.scene.views.find((x) => x.view === v.name)?.p95 ?? 0) - (out.no_foliage_shadow.views.find((x) => x.view === v.name)?.p95 ?? 0)).toFixed(3),
    }]));
    out.hitch_ms = HITCH_MS;
    return out;
}

async function main() {
    const { values: args } = parseArgs({
        options: {
            out: { type: "string" }, compare: { type: "string" }, scene: { type: "string" },
            player: { type: "string" }, "engine-root": { type: "string" }, "vulkan-sdk": { type: "string" },
            width: { type: "string", default: "1280" }, height: { type: "string", default: "720" },
            frames: { type: "string", default: "16" }, only: { type: "string" },
            perf: { type: "string" }, rounds: { type: "string", default: "2" },
            views: { type: "string", default: "default" },        // default | asset | all | pass2(default + 2차 근접 시점)
            "perf-variants": { type: "string", default: "scene,no_foliage_shadow" },
            variants: { type: "string" }, // 기능 켜기/끄기 변형 JSON: {태그: {엔티티id: {컴포넌트: {필드: 값}}}} (perf-variants 에 태그로 넣는다)
            apply: { type: "string" },    // 촬영 씬에 variants 의 이 태그를 적용(전후 비교 스크린샷용)
            water: { type: "string" }, // WaterSurface 필드 덮어쓰기 JSON({"emerald_ocean":{...}}): 촬영 씬과 perf 변형 "water" 에 적용
        },
    });
    const outDir = path.resolve(args.out ?? path.join(ROOT, "out", "views", new Date().toISOString().replace(/[:.]/g, "-")));
    fs.mkdirSync(outDir, { recursive: true });
    const scene = path.resolve(args.scene ?? path.join(ROOT, "scenes", "main.yun.scene.json"));
    const waterFields = args.water ? readJson(path.resolve(args.water)) : null;
    const variantDefs = args.variants ? readJson(path.resolve(args.variants)) : {};
    const patcher = (patch) => (d) => {
        for (const [id, comps] of Object.entries(patch ?? {})) {
            if (id.startsWith("__remove_tag:")) { // 변형 전용: 태그가 붙은 엔티티를 통째로 뺀다 (예: 데칼 비용)
                const tag = id.slice("__remove_tag:".length);
                d.entities = d.entities.filter((x) => !(x.tags ?? []).includes(tag));
                continue;
            }
            const e = d.entities.find((x) => x.id === id);
            if (!e) throw new Error(`variants: 엔티티 ${id} 없음`);
            if (comps.__foliage_species) { // 변형 전용: FoliageField 모든 종에 필드 덮어쓰기 (예: pivot_wind 끔)
                for (const sp of e.components.FoliageField.species) if (!/eulalia/.test(sp.mesh)) Object.assign(sp, comps.__foliage_species);
                continue;
            }
            for (const [c, f] of Object.entries(comps)) e.components[c] = f === null ? undefined : { ...(e.components[c] ?? {}), ...f };
        }
        return d;
    };
    const withWater = (d) => (d.entities.forEach((e) => waterFields?.[e.id] && Object.assign(e.components.WaterSurface, waterFields[e.id])), d);
    const { exe, engineRoot } = resolvePlayer(ROOT, { player: args.player, engineRoot: args["engine-root"] });
    const sdk = resolveVulkanSdk(args["vulkan-sdk"]);
    const env = readJson(path.join(ROOT, "assets", "meshes", "jeju_environment.gltf"));
    const camera = readJson(scene).entities.find((e) => e.id === CAMERA);
    let views = [...(args.views !== "asset" ? defaultViews(env, camera) : []), ...(["asset", "all"].includes(args.views) ? assetViews(env, camera) : []),
        ...(args.views === "pass2" ? PASS2_VIEWS(env) : [])];
    if (args.only) views = views.filter((v) => args.only.split(",").includes(v.name));

    const engine = { validation_layer_loaded: false, material_warnings: [], error_lines: [] };
    const log = fs.createWriteStream(path.join(outDir, "player.log"));
    const onLog = (line) => {
        log.write(`${line}\n`);
        if (line.includes("VK_LAYER_KHRONOS_validation")) engine.validation_layer_loaded = true;
        if (materialWarning(line)) engine.material_warnings.push(line);
        if (!/\[warn(ing)?\]/i.test(line) && errorLine(line)) engine.error_lines.push(line);
    };
    const client = new McpClient(exe, ["--project", ROOT, "--mcp"], { cwd: engineRoot, env: playerEnv(sdk), onLog });
    const shots = {};
    const { file: temp, ids } = poseScene(scene, views, "", (d) => patcher(variantDefs[args.apply])(withWater(d)));
    let foliage;
    try {
        await client.request("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "capture-views", version: "1" } });
        await client.call("scene.load", { scene_path: temp });
        for (const [i, view] of views.entries()) {
            const dir = path.join(outDir, view.name);
            await client.call("render.capture_aov", { output_dir: dir, aovs: ["lit"], camera_entity: ids[i], width: Number(args.width), height: Number(args.height), frames: Number(args.frames) });
            shots[view.name] = path.join(dir, "lit.png");
            console.log(`[capture] ${view.name}`);
        }
        foliage = (await client.call("render.profile_frame", { frames: 1, camera_entity: ids[0] })).foliage;
    } finally {
        await client.close();
        fs.rmSync(temp, { force: true });
    }
    const summary = {
        player: exe, engine_root: engineRoot, scene, views,
        validation_layer_loaded: engine.validation_layer_loaded,
        material_warnings: engine.material_warnings.length, vulkan_errors: engine.error_lines.length,
        material_warning_lines: engine.material_warnings, error_lines: engine.error_lines, shots, foliage,
    };
    if (args.compare) {
        summary.compare_to = path.resolve(args.compare);
        summary.diff = Object.fromEntries(Object.entries(shots).filter(([name]) => fs.existsSync(path.join(summary.compare_to, name, "lit.png"))).map(([name, file]) => [name,
            diffImages(decodePng(fs.readFileSync(file)), decodePng(fs.readFileSync(path.join(summary.compare_to, name, "lit.png"))))]));
    }
    if (args.perf) {
        // no_lake: 백록담 WaterSurface 를 숨긴 같은 씬(같은 부하에서 호수 수면 비용 짝 비교)
        const noLake = (d) => (d.entities.forEach((e) => e.id === "baengnokdam_water" && (e.components.WaterSurface.visible = false)), d);
        const all = { scene: (d) => d, no_foliage_shadow: withoutFoliageShadows, no_lake: noLake, water: withWater };
        const mutations = Object.fromEntries(args["perf-variants"].split(",").map((k) => [k, all[k] ?? patcher(variantDefs[k] ?? (() => { throw new Error(`변형 ${k} 없음`); })())]));
        summary.perf = await measure({ exe, engineRoot, sdk, scene, views, frames: Number(args.perf), rounds: Number(args.rounds), onLog, mutations });
        summary.vulkan_errors = engine.error_lines.length;
        summary.error_lines = engine.error_lines;
    }
    log.end();
    fs.writeFileSync(path.join(outDir, "summary.json"), JSON.stringify(summary, null, 2) + "\n");
    const perf = summary.perf && Object.fromEntries(Object.keys(summary.perf).filter((k) => summary.perf[k]?.frame_ms).map((k) => [k, { pass: summary.perf[k].pass, n: summary.perf[k].n, over: summary.perf[k].over_budget, ...summary.perf[k].frame_ms }]));
    console.log(JSON.stringify({ out: outDir, validation_layer_loaded: summary.validation_layer_loaded, material_warnings: summary.material_warnings, vulkan_errors: summary.vulkan_errors, foliage, perf, diff: summary.diff }, null, 2));
    if (summary.material_warnings || summary.vulkan_errors) process.exitCode = 1;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
