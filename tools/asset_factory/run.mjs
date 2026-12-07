#!/usr/bin/env node
// 실험 B 무인 파이프라인: Before 촬영 → 에셋 빌드·교체 → After 촬영 → 슬롯 프로브 → 전/후 프레임 측정 → 리포트.
//   node tools/asset_factory/run.mjs --engine-root <YunReal 루트>
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { capturePack, inspectScene, playerEnv, resolvePlayer, resolveVulkanSdk } from "../vlm_director/engine.mjs";
import { McpClient } from "../vlm_director/mcp_client.mjs";
import { decodePng, encodePng } from "../vlm_director/png.mjs";
import { VIEWS, captureTargets, errorLine, evaluateProbe, footprint, frameSummary, materialWarning, probeDocument, PROBES } from "./lib.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../..");
const CAMERA = "main_camera";
const BUDGET_MS = 16.67;
const GENERATED = ["assets/asset_factory", "assets/meshes/jeju_environment_af.gltf", "scenes/asset_factory.yun.scene.json"];

const { values: args } = parseArgs({
    options: {
        player: { type: "string", default: process.env.YUNREAL_PLAYER },
        "engine-root": { type: "string", default: process.env.YUNREAL_ENGINE_ROOT },
        "vulkan-sdk": { type: "string" },
        python: { type: "string" },
        out: { type: "string" },
        samples: { type: "string", default: "30" },
        rounds: { type: "string", default: "2" },
    },
});

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8").replace(/^﻿/, ""));
const writeJson = (file, value) => fs.writeFileSync(file, JSON.stringify(value, null, 2));

/** numpy·Pillow 가 있는 파이썬. 없으면 out/venv 를 만들어 requirements.txt 를 설치한다. */
function ensurePython() {
    const venv = path.join(ROOT, "out", "venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
    const usable = (exe) => {
        try {
            execFileSync(exe, ["-c", "import numpy, PIL"], { stdio: "ignore" });
            return true;
        } catch {
            return false;
        }
    };
    if (args.python) return args.python;
    if (usable(venv)) return venv;
    const base = process.platform === "win32" ? "python" : "python3";
    execFileSync(base, ["-m", "venv", path.join(ROOT, "out", "venv")], { stdio: "inherit" });
    execFileSync(venv, ["-m", "pip", "install", "--quiet", "-r", path.join(HERE, "requirements.txt")], { stdio: "inherit" });
    return venv;
}

const git = (dir, ...a) => execFileSync("git", ["-C", dir, ...a], { encoding: "utf8" }).trim();

async function main() {
    const t0 = Date.now();
    const { exe, engineRoot } = resolvePlayer(ROOT, { player: args.player, engineRoot: args["engine-root"] });
    const sdk = resolveVulkanSdk(args["vulkan-sdk"]);
    const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15);
    const outDir = path.resolve(args.out ?? path.join(ROOT, "out", "asset_factory", stamp));
    fs.mkdirSync(outDir, { recursive: true });
    const mainScene = path.join(ROOT, "scenes", "main.yun.scene.json");
    const afterScene = path.join(ROOT, "scenes", "asset_factory.yun.scene.json");
    if (readJson(mainScene).entities.some((e) => e.id.startsWith("af_")))
        throw new Error("main 씬에 이미 교체가 적용돼 있어 Before 를 잴 수 없습니다. 원본 씬으로 되돌린 뒤 실행하세요.");
    const python = ensurePython();
    GENERATED.forEach((p) => fs.rmSync(path.join(ROOT, p), { recursive: true, force: true })); // 매번 처음부터

    const env = readJson(path.join(ROOT, "assets", "meshes", "jeju_environment.gltf"));
    const { packs, eye } = captureTargets(env, readJson(mainScene).entities.find((e) => e.id === CAMERA));

    const engine = { errorLines: [], materialWarnings: [], validationLayerLoaded: false, warningLines: [] };
    const log = fs.createWriteStream(path.join(outDir, "player.log"));
    const watch = (tag) => (line) => {
        log.write(`[${tag}] ${line}\n`);
        if (line.includes("VK_LAYER_KHRONOS_validation")) engine.validationLayerLoaded = true;
        if (materialWarning(line)) engine.materialWarnings.push(line);
        if (/\[warn(ing)?\]/i.test(line)) engine.warningLines.push(`[${tag}] ${line}`);
        else if (errorLine(line)) engine.errorLines.push(`[${tag}] ${line}`);
    };
    const start = async (tag, extra = []) => {
        const client = new McpClient(exe, ["--project", ROOT, "--mcp", ...extra], { cwd: engineRoot, env: playerEnv(sdk), onLog: watch(tag) });
        await client.request("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "asset-factory", version: "1" } });
        return client;
    };

    const patch = (client, ops) => client.call("scene.patch", { patch: ops, atomic: true });
    const entityIndex = async (client, id) => (await inspectScene(client)).entities.findIndex((e) => e.id === id);
    const moveCamera = async (client, pose) => {
        const base = `/entities/${await entityIndex(client, CAMERA)}/components/Transform`;
        await patch(client, [
            { op: "replace", path: `${base}/position`, value: pose.position },
            { op: "replace", path: `${base}/rotation_euler_deg`, value: pose.rotation_euler_deg },
        ]);
    };
    const aov = async (client, dir, aovs = ["lit"]) => {
        await client.call("render.capture_aov", { output_dir: dir, aovs, width: 1280, height: 720, frames: 16 });
        return Object.fromEntries(aovs.map((a) => [a, path.join(dir, `${a}.png`)]));
    };

    console.log(`[factory] player=${exe}\n[factory] vulkan_sdk=${sdk}\n[factory] out=${outDir}`);
    const client = await start("validated");
    let perf;
    try {
        /** 대상별 6방위 review pack + 눈높이 촬영. */
        const shoot = async (tag) => {
            const result = { packs: {}, eye: {} };
            for (const target of packs) {
                const report = await capturePack(client, { camera_entity_id: CAMERA, bounds_min: target.bounds_min, bounds_max: target.bounds_max, views: VIEWS, width: 1280, height: 720, frames: 16 }, path.join(outDir, tag, target.name));
                result.packs[target.name] = report.views.map((v) => ({ view: v.name, pose: v.pose, path: v.analyzed_path, warnings: v.exposure.warnings }));
            }
            const original = (await inspectScene(client)).entities.find((e) => e.id === CAMERA).components.Transform;
            for (const view of eye) {
                await moveCamera(client, view.pose);
                result.eye[view.name] = (await aov(client, path.join(outDir, tag, "eye", view.name))).lit;
            }
            await moveCamera(client, original);
            console.log(`[${tag}] 촬영 완료`);
            return result;
        };

        const before = await shoot("before");

        console.log("[build] 텍스처·메시·.yun.mat.json·교체 씬 생성");
        const manifestFile = path.join(outDir, "build_manifest.json");
        execFileSync(python, [path.join(HERE, "build.py"), "--manifest", manifestFile], { stdio: "inherit" });
        const manifest = readJson(manifestFile);

        await client.call("scene.load", { scene_path: afterScene });
        const after = await shoot("after");
        const afterRepeat = await shoot("after_repeat"); // 같은 씬 재촬영: 측정 노이즈

        // 교체 에셋을 숨긴 촬영: 전/후 화면에서 대상이 차지한 픽셀을 가려내는 기준.
        const setVisible = async (visible) => {
            const doc = await inspectScene(client);
            await patch(client, doc.entities.flatMap((e, i) => (e.id.startsWith("af_") ? [{ op: "add", path: `/entities/${i}/components/MeshRenderer/visible`, value: visible }] : [])));
        };
        await setVisible(false);
        const hidden = await shoot("hidden");
        await setVisible(true);

        // 슬롯 프로브: 머티리얼의 한 슬롯만 극단값 텍스처로 바꿔, 해당 AOV 가 실제로 변하는지 확인한다.
        const probeDir = path.join(outDir, "probes");
        fs.mkdirSync(probeDir, { recursive: true });
        for (const [slot, probe] of Object.entries(PROBES)) {
            const data = Buffer.alloc(8 * 8 * 4);
            for (let i = 0; i < 64; i++) data.set([...probe.rgb, 255], i * 4);
            fs.writeFileSync(path.join(probeDir, `${slot}.png`), encodePng({ width: 8, height: 8, data }));
        }
        const matFile = (name) => path.join(ROOT, "materials", "asset_factory", `${name}.yun.mat.json`);
        const useMaterial = async (name, file) => {
            const doc = await inspectScene(client);
            await patch(client, doc.entities.flatMap((e, i) => (manifest.entities.some((m) => m.id === e.id && m.material.endsWith(`/${name}.yun.mat.json`)) ? [{ op: "replace", path: `/entities/${i}/components/MeshRenderer/material`, value: file }] : [])));
        };
        const AOVS = ["lit", "albedo", "normal", "roughness_metallic"];
        const load = (files) => Object.fromEntries(Object.entries(files).map(([k, f]) => [k, decodePng(fs.readFileSync(f))]));
        const probes = [];
        for (const name of Object.keys(manifest.materials)) {
            const view = eye.find((v) => v.materials.includes(name));
            await moveCamera(client, view.pose);
            const dir = path.join(probeDir, name);
            const base = load(await aov(client, path.join(dir, "base"), AOVS));
            const repeat = load(await aov(client, path.join(dir, "base_repeat"), AOVS));
            let mask;
            for (const slot of Object.keys(PROBES)) { // albedo 가 먼저: 재질 점유 픽셀을 정한다
                const doc = probeDocument(readJson(matFile(name)), slot, path.join(probeDir, `${slot}.png`).replaceAll("\\", "/"));
                const file = path.join(dir, `${slot}.yun.mat.json`);
                writeJson(file, doc);
                await useMaterial(name, file.replaceAll("\\", "/"));
                const shot = load(await aov(client, path.join(dir, slot), AOVS));
                await useMaterial(name, `../materials/asset_factory/${name}.yun.mat.json`);
                mask ??= footprint(base.albedo, shot.albedo);
                probes.push({ material: name, slot, ...evaluateProbe(slot, mask, base, shot, repeat) });
            }
            console.log(`[probe] ${name}: ${probes.filter((p) => p.material === name && p.bound).length}/5 슬롯 반영 확인`);
        }

        // 재질 경고는 --mcp 에서 안 보인다(로그 레벨이 Error). Info 로그가 나오는 --headless 로 확인하고,
        // 없는 텍스처를 가리키는 음성 대조군이 실제로 경고를 내야 "경고 0" 을 증거로 인정한다.
        const headless = (scene) => {
            const r = spawnSync(exe, ["--project", ROOT, "--scene", scene, "--headless", "--frames", "3"], { cwd: engineRoot, env: playerEnv(sdk), encoding: "utf8", maxBuffer: 64 << 20, timeout: 600000 });
            const lines = `${r.stdout}\n${r.stderr}`.split(/\r?\n/);
            lines.forEach((l) => log.write(`[headless] ${l}\n`));
            const summary = lines.find((l) => l.startsWith('{"ok"'));
            if (r.status !== 0 || !summary) throw new Error(`headless 실행 실패 (exit ${r.status}): ${scene}`);
            return {
                validation_errors: JSON.parse(summary).validation_errors,
                material_warnings: lines.filter(materialWarning),
                error_lines: lines.filter((l) => errorLine(l) && !/\[warn(ing)?\]/i.test(l)),
            };
        };
        const loaded = headless(afterScene);
        const negativeScene = path.join(ROOT, "scenes", `asset_factory_negative_${stamp}.tmp.yun.scene.json`);
        let negative;
        try {
            const first = manifest.entities[0];
            const file = path.join(probeDir, "negative_control.yun.mat.json");
            writeJson(file, probeDocument(readJson(matFile(path.basename(first.material, ".yun.mat.json"))), "albedo", path.join(probeDir, "does_not_exist.png").replaceAll("\\", "/")));
            const scene = readJson(afterScene);
            scene.entities.find((e) => e.id === first.id).components.MeshRenderer.material = file.replaceAll("\\", "/");
            writeJson(negativeScene, scene);
            negative = headless(negativeScene);
        } finally {
            fs.rmSync(negativeScene, { force: true });
        }
        console.log(`[headless] 재질 경고 ${loaded.material_warnings.length}건, 음성 대조군 ${negative.material_warnings.length}건`);

        // 검증 레이어 ON 상태의 validation_errors (전/후 모든 시점)
        const poses = [
            ...packs.flatMap((t) => after.packs[t.name].map((v) => ({ name: `${t.name}/${v.view}`, pose: v.pose }))),
            ...eye.map((v) => ({ name: `eye/${v.name}`, pose: v.pose })),
        ];
        const scenes = { before: mainScene, after: afterScene };
        const validation = {};
        for (const [tag, scene] of Object.entries(scenes)) {
            await client.call("scene.load", { scene_path: scene });
            let errors = 0;
            for (const { pose } of poses) {
                await moveCamera(client, pose);
                errors = Math.max(errors, (await client.call("render.profile_frame", { frames: 4 })).validation_errors);
            }
            validation[tag] = errors;
        }
        await client.close();

        // 프레임 예산: 검증 레이어를 끈 인스턴스, 전/후를 번갈아 재서 호스트 부하 편향을 줄인다.
        perf = await start("perf", ["--no-validation"]);
        const samples = { before: [], after: [] };
        let size;
        for (let round = 0; round < Number(args.rounds); round++) {
            for (const [tag, scene] of Object.entries(scenes)) {
                await perf.call("scene.load", { scene_path: scene });
                for (const { name, pose } of poses) {
                    await moveCamera(perf, pose);
                    for (let i = 0; i < Number(args.samples); i++) {
                        const r = await perf.call("render.profile_frame", { frames: 1 });
                        size = [r.width, r.height];
                        samples[tag].push({ round, view: name, cpu: r.total_cpu_ms, gpu: r.total_gpu_ms, passes: r.passes });
                    }
                }
                console.log(`[perf] round ${round + 1} ${tag}: ${samples[tag].length} samples`);
            }
        }
        await perf.close();

        const performance = Object.fromEntries(Object.entries(samples).map(([tag, list]) => [tag, frameSummary(list, BUDGET_MS)]));
        const result = {
            stamp, outDir, budget_ms: BUDGET_MS, size, samples_per_view: Number(args.samples), rounds: Number(args.rounds),
            engine_commit: git(engineRoot, "rev-parse", "--short", "HEAD"),
            engine_dirty: git(engineRoot, "status", "--porcelain", "--untracked-files=no") !== "",
            vulkan_sdk: path.basename(sdk ?? ""),
            validation_layer_loaded: engine.validationLayerLoaded,
            validation_errors: { ...validation, headless: loaded.validation_errors },
            error_lines: [...engine.errorLines, ...loaded.error_lines],
            warning_lines: [...new Set(engine.warningLines)],
            material_warnings: [...engine.materialWarnings, ...loaded.material_warnings],
            negative_control_warnings: negative.material_warnings,
            probes, performance, manifest, packs, eye,
            captures: { before, after, after_repeat: afterRepeat, hidden },
            seconds: Math.round((Date.now() - t0) / 1000),
        };
        writeJson(path.join(outDir, "run.json"), result);
        execFileSync(python, [path.join(HERE, "report.py"), path.join(outDir, "run.json")], { stdio: "inherit" });
    } catch (error) {
        fs.writeFileSync(path.join(outDir, "FAILURE.txt"), `${error.stack}\n\n${engine.errorLines.join("\n")}\n`);
        client.child.kill();
        perf?.child.kill();
        throw error;
    } finally {
        log.end();
    }
}

await main();
