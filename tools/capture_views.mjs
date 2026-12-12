#!/usr/bin/env node
// 대표 시점 헤드리스 촬영과 전후 비교. 엔진·생성기 변경의 회귀 확인용 (실제 yunreal_player --mcp, 검증 레이어 켬).
//   node tools/capture_views.mjs --out out/views/before
//   node tools/capture_views.mjs --out out/views/after --compare out/views/before
// 결과: <out>/<시점>/lit.png, <out>/summary.json (재질 경고·Vulkan 에러·검증 레이어 로드 여부, --compare 시 픽셀 차이).
// 엔진 루트는 tools/engine_root.mjs 규칙(--engine-root > YUNREAL_ROOT > yunreal.local.json > yunreal.project.json).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { errorLine, lookAt, materialWarning } from "./asset_factory/lib.mjs";
import { inspectScene, playerEnv, resolvePlayer, resolveVulkanSdk } from "./vlm_director/engine.mjs";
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

/** 소품 재질이 고르게 보이는 기본 시점. 다른 작업은 자기 시점을 덧붙여 쓴다. */
export function defaultViews(env, camera) {
    const { position, rotation_euler_deg } = camera.components.Transform;
    return [
        { name: "spawn", pose: { position, rotation_euler_deg } },
        { name: "hareubang", pose: near(env, "hareubang_0", [1.2, 1.8, 3.0], [0, 1.2, 0]) },
        { name: "choga", pose: near(env, "house_0", [4, 2.2, 11], [0, 1.6, 0]) },
        { name: "lighthouse", pose: near(env, "lighthouse_0", [20, 6, 20], [0, 7, 0]) },
        { name: "orchard", pose: near(env, "tangerine_0", [5, 2.4, 5], [0, 1.5, 0]) },
        { name: "beacon", pose: near(env, "beacon_0", [5, 2.5, 5], [0, 1.2, 0]) },
    ];
}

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

async function main() {
    const { values: args } = parseArgs({
        options: {
            out: { type: "string" }, compare: { type: "string" }, scene: { type: "string" },
            player: { type: "string" }, "engine-root": { type: "string" }, "vulkan-sdk": { type: "string" },
            width: { type: "string", default: "1280" }, height: { type: "string", default: "720" },
            frames: { type: "string", default: "16" },
        },
    });
    const outDir = path.resolve(args.out ?? path.join(ROOT, "out", "views", new Date().toISOString().replace(/[:.]/g, "-")));
    fs.mkdirSync(outDir, { recursive: true });
    const scene = path.resolve(args.scene ?? path.join(ROOT, "scenes", "main.yun.scene.json"));
    const { exe, engineRoot } = resolvePlayer(ROOT, { player: args.player, engineRoot: args["engine-root"] });
    const sdk = resolveVulkanSdk(args["vulkan-sdk"]);
    const env = readJson(path.join(ROOT, "assets", "meshes", "jeju_environment.gltf"));
    const views = defaultViews(env, readJson(scene).entities.find((e) => e.id === CAMERA));

    const engine = { validation_layer_loaded: false, material_warnings: [], error_lines: [] };
    const log = fs.createWriteStream(path.join(outDir, "player.log"));
    const client = new McpClient(exe, ["--project", ROOT, "--mcp"], {
        cwd: engineRoot, env: playerEnv(sdk), onLog: (line) => {
            log.write(`${line}\n`);
            if (line.includes("VK_LAYER_KHRONOS_validation")) engine.validation_layer_loaded = true;
            if (materialWarning(line)) engine.material_warnings.push(line);
            if (!/\[warn(ing)?\]/i.test(line) && errorLine(line)) engine.error_lines.push(line);
        },
    });
    const shots = {};
    try {
        await client.request("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "capture-views", version: "1" } });
        await client.call("scene.load", { scene_path: scene });
        const index = (await inspectScene(client)).entities.findIndex((e) => e.id === CAMERA);
        const base = `/entities/${index}/components/Transform`;
        for (const view of views) {
            await client.call("scene.patch", { atomic: true, patch: [
                { op: "replace", path: `${base}/position`, value: view.pose.position },
                { op: "replace", path: `${base}/rotation_euler_deg`, value: view.pose.rotation_euler_deg },
            ] });
            const dir = path.join(outDir, view.name);
            await client.call("render.capture_aov", { output_dir: dir, aovs: ["lit"], width: Number(args.width), height: Number(args.height), frames: Number(args.frames) });
            shots[view.name] = path.join(dir, "lit.png");
            console.log(`[capture] ${view.name}`);
        }
    } finally {
        await client.close();
        log.end();
    }
    const summary = {
        player: exe, engine_root: engineRoot, scene, views,
        validation_layer_loaded: engine.validation_layer_loaded,
        material_warnings: engine.material_warnings.length, vulkan_errors: engine.error_lines.length,
        material_warning_lines: engine.material_warnings, error_lines: engine.error_lines, shots,
    };
    if (args.compare) {
        summary.compare_to = path.resolve(args.compare);
        summary.diff = Object.fromEntries(Object.entries(shots).map(([name, file]) => [name,
            diffImages(decodePng(fs.readFileSync(file)), decodePng(fs.readFileSync(path.join(summary.compare_to, name, "lit.png"))))]));
    }
    fs.writeFileSync(path.join(outDir, "summary.json"), JSON.stringify(summary, null, 2) + "\n");
    console.log(JSON.stringify({ out: outDir, validation_layer_loaded: summary.validation_layer_loaded, material_warnings: summary.material_warnings, vulkan_errors: summary.vulkan_errors, diff: summary.diff }, null, 2));
    if (summary.material_warnings || summary.vulkan_errors) process.exitCode = 1;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
