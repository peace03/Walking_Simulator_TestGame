// 플레이어 실행 환경과, 엔진 도구 응답을 라이브 씬으로 교차 검증하는 호출 묶음.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { resolveEngineRoot } from "../engine_root.mjs";

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8").replace(/^﻿/, ""));
const sha256 = (file) => crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");

/** --engine-root 우선, 없으면 tools/engine_root.mjs 규칙(YUNREAL_ROOT > yunreal.local.json > yunreal.project.json)으로 빌드 산출물을 찾는다(release 우선). */
export function resolvePlayer(projectDir, { player, engineRoot } = {}) {
    const manifest = readJson(path.join(projectDir, "yunreal.project.json"));
    const root = engineRoot ? path.resolve(projectDir, engineRoot) : resolveEngineRoot(projectDir).root;
    const exe = process.platform === "win32" ? "yunreal_player.exe" : "yunreal_player";
    const candidates = player
        ? [path.resolve(player)]
        : ["windows-msvc-release", "windows-msvc-debug"].map((p) => path.join(root, "build", p, "apps", "yunreal_player", exe));
    const found = candidates.find((c) => fs.existsSync(c));
    if (!found) throw new Error(`yunreal_player 를 찾지 못했습니다. --player 또는 --engine-root 를 지정하세요. 확인한 경로:\n  ${candidates.join("\n  ")}`);
    // 셰이더·TS SDK 는 cwd 에서 위로 찾으므로, 실행 파일이 속한 엔진 루트를 cwd 로 쓴다.
    let cwd = path.dirname(found);
    while (!fs.existsSync(path.join(cwd, "shaders")) && path.dirname(cwd) !== cwd) cwd = path.dirname(cwd);
    if (!fs.existsSync(path.join(cwd, "shaders"))) cwd = root;
    return { exe: found, engineRoot: cwd, manifest };
}

/** --vulkan-sdk > VULKAN_SDK > %LOCALAPPDATA%/YunReal/VulkanSDK 의 최신 버전. */
export function resolveVulkanSdk(explicit, env = process.env) {
    if (explicit ?? env.VULKAN_SDK) return explicit ?? env.VULKAN_SDK;
    const base = env.LOCALAPPDATA && path.join(env.LOCALAPPDATA, "YunReal", "VulkanSDK");
    if (!base || !fs.existsSync(base)) return undefined;
    const latest = fs.readdirSync(base)
        .filter((v) => fs.existsSync(path.join(base, v, "Bin")))
        .sort((a, b) => a.localeCompare(b, "en", { numeric: true }))
        .at(-1);
    return latest && path.join(base, latest);
}

/** 플레이어 자식 프로세스 환경: VULKAN_SDK 설정 + PATH 맨 앞에 SDK Bin. */
export function playerEnv(sdk, base = process.env) {
    const env = { ...base, VK_LOADER_DEBUG: "layer" }; // 검증 레이어가 실제로 로드됐는지 로그로 확인
    if (sdk && fs.existsSync(path.join(sdk, "Bin"))) {
        const key = Object.keys(env).find((k) => k.toUpperCase() === "PATH") ?? "PATH";
        env.VULKAN_SDK = sdk;
        env[key] = `${path.join(sdk, "Bin")}${path.delimiter}${env[key] ?? ""}`;
        env.VK_ADD_LAYER_PATH = path.join(sdk, "Bin");
    }
    return env;
}

/** 라이브 씬 문서. scene.inspect 는 월드를 재구성하지 않는 읽기 전용 조회다. */
export const inspectScene = (client) => client.call("scene.inspect", {});

/** 값이나 순서가 달라진 엔티티 id (순서만 바뀌어도 오염으로 본다). */
export function changedEntities(before, after) {
    const ids = [];
    for (let i = 0; i < Math.max(before.entities.length, after.entities.length); i++) {
        if (JSON.stringify(before.entities[i]) !== JSON.stringify(after.entities[i]))
            ids.push(before.entities[i]?.id ?? after.entities[i]?.id);
    }
    return ids;
}

const reviewPack = (client, { camera_entity_id: _id, ...capture }, outputDir) =>
    client.call("render.capture_review_pack", { ...capture, output_dir: outputDir });

/**
 * 엔진 정식 review pack(자동 카메라, 전 뷰 1회 호출).
 * 응답의 camera_restored 를 믿지 않고 호출 전/후 라이브 씬을 직접 비교한다.
 */
export async function capturePack(client, capture, outputDir) {
    const before = await inspectScene(client);
    const pack = await reviewPack(client, capture, outputDir);
    const changed = changedEntities(before, await inspectScene(client));
    if (changed.length) throw new Error(`review pack 이 라이브 씬을 바꿨습니다: ${changed.join(", ")}`);
    if (!pack.camera_applied || !pack.camera_restored || pack.camera_entity !== capture.camera_entity_id)
        throw new Error(`review pack 카메라 이상: camera_applied=${pack.camera_applied} camera_restored=${pack.camera_restored} camera_entity=${pack.camera_entity}`);
    if (pack.views.length !== capture.views.length) throw new Error(`review pack 뷰 수 ${pack.views.length}/${capture.views.length}`);
    return pack;
}

/** review pack 2회 연속 호출의 불변성 증거. 실패해도 예외 없이 그대로 기록한다. */
export async function probeInvariance(client, capture, outputDir, watchIds) {
    const watch = (doc) => Object.fromEntries(watchIds.map((id) => [id, doc.entities.find((e) => e.id === id)?.components.Transform]));
    const initial = await inspectScene(client);
    const calls = [];
    for (const call of [1, 2]) {
        const before = await inspectScene(client);
        const pack = await reviewPack(client, capture, path.join(outputDir, `call${call}`));
        const after = await inspectScene(client);
        const changed = changedEntities(before, after);
        calls.push({
            call,
            camera_applied: pack.camera_applied,
            camera_restored: pack.camera_restored,
            camera_entity: pack.camera_entity,
            before: watch(before),
            after: watch(after),
            changed_entities: changed,
            scene_unchanged: changed.length === 0,
            // 카메라가 실제로 움직였다는 증거: 뷰마다 다른 화면이어야 한다.
            distinct_view_images: new Set(pack.views.map((v) => sha256(v.analyzed_path))).size,
            views: pack.views.length,
        });
    }
    const unchangedOverall = changedEntities(initial, await inspectScene(client)).length === 0;
    return {
        entity_count: initial.entities.length,
        calls,
        unchanged_overall: unchangedOverall,
        ok: unchangedOverall && calls.every((c) => c.scene_unchanged && c.camera_applied && c.camera_restored && c.distinct_view_images === capture.views.length),
    };
}

/**
 * 최종 라이브 씬을 scene.save 로 저장해 검증한다. 엔진은 작업 디렉터리와 로드된 씬 폴더에만 쓰게 하므로
 * 씬 폴더에 임시 이름으로 저장 -> 다시 로드해 비교 -> outDir 로 옮긴다. 원본 씬 파일은 해시로 확인한다.
 */
export async function saveFinalScene(client, { sceneFile, outDir, stamp }) {
    const originalHash = sha256(sceneFile);
    const staged = path.join(path.dirname(sceneFile), `vlm_director_${stamp}.tmp.yun.scene.json`);
    if (fs.existsSync(staged)) throw new Error(`임시 저장 경로가 이미 있습니다: ${staged}`);
    const target = path.join(outDir, "final_scene.yun.scene.json");
    const live = await inspectScene(client);
    const byId = (doc) => ({ entities: [...doc.entities].sort((a, b) => a.id.localeCompare(b.id)) });
    try {
        const saved = await client.call("scene.save", { scene_path: staged });
        await client.call("scene.load", { scene_path: staged });
        const mismatched = changedEntities(byId(live), byId(await inspectScene(client)));
        fs.copyFileSync(staged, target);
        const originalUnchanged = sha256(sceneFile) === originalHash;
        return {
            ok: saved.ok === true && saved.entity_count === live.entities.length && mismatched.length === 0 && originalUnchanged,
            path: target,
            entity_count: saved.entity_count,
            live_entity_count: live.entities.length,
            reload_mismatched_entities: mismatched,
            original_unchanged: originalUnchanged,
            original_sha256: originalHash,
        };
    } finally {
        fs.rmSync(staged, { force: true });
    }
}
