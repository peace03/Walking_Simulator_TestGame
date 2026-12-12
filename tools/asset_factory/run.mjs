#!/usr/bin/env node
// 실험 C 무인 파이프라인: 기준점(실험 B) 재생성·촬영 → 에셋 빌드·교체 → 촬영 → 슬롯 프로브 → B/C 프레임 측정 → 리포트.
//   node tools/asset_factory/run.mjs [--engine-root <YunReal 루트>]  (생략 시 YUNREAL_ROOT > yunreal.local.json > yunreal.project.json)
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { capturePack, inspectScene, playerEnv, resolvePlayer, resolveVulkanSdk } from "../vlm_director/engine.mjs";
import { McpClient } from "../vlm_director/mcp_client.mjs";
import { decodePng, encodePng } from "../vlm_director/png.mjs";
import { VIEWS, captureTargets, errorLine, evaluateProbe, footprint, frameSummary, isolateMeshPaths, materialWarning, probeDocument, profileView, withPoseCameras, PROBES } from "./lib.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../..");
const CAMERA = "main_camera";
const BUDGET_MS = 16.67;
const BASELINE_COMMIT = "2f4fb14"; // 실험 B
const GENERATED = ["assets/asset_factory", "assets/meshes/jeju_environment_af.gltf", "scenes/asset_factory.yun.scene.json"];

const { values: args } = parseArgs({
    options: {
        player: { type: "string", default: process.env.YUNREAL_PLAYER },
        "engine-root": { type: "string" }, // 생략 시 tools/engine_root.mjs 규칙
        "vulkan-sdk": { type: "string" },
        python: { type: "string" },
        out: { type: "string" },
        samples: { type: "string", default: "30" },
        rounds: { type: "string", default: "2" },
        "perf-only": { type: "string" }, // 기존 실행 폴더: 프레임 측정만 다시 하고 리포트를 갱신한다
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

/** 기준점 에셋: 실험 B 커밋의 소스를 out/ 에 풀어 그 빌드 스크립트로 다시 만든다. */
function ensureBaseline(python) {
    const dir = path.join(ROOT, "out", `baseline_${BASELINE_COMMIT}`);
    const scene = path.join(dir, "scenes", "asset_factory.yun.scene.json");
    if (!fs.existsSync(scene)) {
        fs.mkdirSync(dir, { recursive: true });
        const tar = path.join(ROOT, "out", `baseline_${BASELINE_COMMIT}.tar`);
        git(ROOT, "archive", "--format=tar", "-o", tar, BASELINE_COMMIT);
        execFileSync("tar", ["-xf", path.relative(dir, tar)], { cwd: dir });
        fs.rmSync(tar);
        execFileSync(python, [path.join(dir, "tools", "asset_factory", "build.py")], { stdio: "inherit" });
    }
    fs.writeFileSync(scene, JSON.stringify(isolateMeshPaths(readJson(scene), path.basename(dir)), null, 2));
    return { dir, scene };
}

async function main() {
    const t0 = Date.now();
    const { exe, engineRoot } = resolvePlayer(ROOT, { player: args.player, engineRoot: args["engine-root"] });
    const sdk = resolveVulkanSdk(args["vulkan-sdk"]);
    const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15);
    const outDir = path.resolve(args["perf-only"] ?? args.out ?? path.join(ROOT, "out", "asset_factory", stamp));
    fs.mkdirSync(outDir, { recursive: true });
    const mainScene = path.join(ROOT, "scenes", "main.yun.scene.json");
    const afterScene = path.join(ROOT, "scenes", "asset_factory.yun.scene.json");
    if (readJson(mainScene).entities.some((e) => e.id.startsWith("af_")))
        throw new Error("main 씬에 이미 교체가 적용돼 있어 Before 를 잴 수 없습니다. 원본 씬으로 되돌린 뒤 실행하세요.");
    const python = ensurePython();
    const baseline = ensureBaseline(python);
    if (!args["perf-only"]) GENERATED.forEach((p) => fs.rmSync(path.join(ROOT, p), { recursive: true, force: true })); // 매번 처음부터

    const env = readJson(path.join(ROOT, "assets", "meshes", "jeju_environment.gltf"));
    const { packs, eye } = captureTargets(env, readJson(mainScene).entities.find((e) => e.id === CAMERA));

    const engine = { errorLines: [], materialWarnings: [], validationLayerLoaded: false, warningLines: [] };
    const log = fs.createWriteStream(path.join(outDir, "player.log"), { flags: args["perf-only"] ? "a" : "w" });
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

    let perf;
    const usesPoseCameras = async (engineClient) =>
        "camera_entity" in ((await engineClient.request("tools/list", {})).tools.find((t) => t.name === "render.profile_frame")?.inputSchema?.properties ?? {});
    /** 씬을 한 번 로드하고 시점마다 work(name, camera) 를 부른다. 엔진이 camera_entity 를 모르면 카메라를 패치로 옮긴다. */
    const forEachPose = async (engineClient, scene, poses, byCamera, work) => {
        const temp = path.join(path.dirname(scene), `asset_factory_perf.tmp.yun.scene.json`);
        const { scene: doc, ids } = withPoseCameras(readJson(scene), poses.map((p) => p.pose), CAMERA);
        try {
            if (byCamera) writeJson(temp, doc);
            await engineClient.call("scene.load", { scene_path: byCamera ? temp : scene });
            await profileView(engineClient, 60); // 씬 로드 직후의 업로드·스트리밍은 표본에서 뺀다
            for (const [i, { name, pose }] of poses.entries()) {
                if (!byCamera) await moveCamera(engineClient, pose);
                await work(name, byCamera ? ids[i] : undefined);
            }
        } finally {
            fs.rmSync(temp, { force: true });
        }
    };
    /** 검증 레이어를 끈 인스턴스에서 전/후를 번갈아 재서 호스트 부하 편향을 줄인다. 부하는 CPU 점유율로 함께 남긴다. */
    async function measure(poses, scenes) {
        const busy = () => os.cpus().reduce((t, c) => {
            const total = Object.values(c.times).reduce((a, b) => a + b, 0);
            return [t[0] + total - c.times.idle, t[1] + total];
        }, [0, 0]);
        const load0 = busy();
        const perfStart = Date.now();
        perf = await start("perf", ["--no-validation"]);
        const tool = (await perf.request("tools/list", {})).tools.find((t) => t.name === "render.profile_frame");
        const samples = { before: [], after: [] };
        let size;
        const byCamera = await usesPoseCameras(perf);
        for (let round = 0; round < Number(args.rounds); round++) {
            for (const [tag, scene] of Object.entries(scenes)) {
                await forEachPose(perf, scene, poses, byCamera, async (name, camera) => {
                    for (const group of await profileView(perf, Number(args.samples), camera)) {
                        size = group.size;
                        samples[tag].push({ round, view: name, ...group });
                    }
                });
                console.log(`[perf] round ${round + 1} ${tag}: ${samples[tag].reduce((n, g) => n + g.n, 0)} samples`);
            }
        }
        const perfSeconds = (Date.now() - perfStart) / 1000;
        const load1 = busy();

        // 프로파일링 시간 비교: 같은 시점·같은 표본 수를 다중 프레임 1회와 1프레임 반복으로 잰다.
        await perf.call("scene.load", { scene_path: scenes.after });
        await moveCamera(perf, poses[0].pose);
        await profileView(perf, 120);
        const timed = async (work) => {
            const from = Date.now();
            await work();
            return (Date.now() - from) / 1000;
        };
        const count = Number(args.samples);
        const multi = [], single = [];
        for (let i = 0; i < 3; i++) {
            multi.push(await timed(() => profileView(perf, count)));
            single.push(await timed(async () => {
                for (let k = 0; k < count; k++) await perf.call("render.profile_frame", { frames: 1 });
            }));
        }
        const median = (v) => [...v].sort((a, b) => a - b)[1];
        await perf.close();
        return {
            size,
            performance: Object.fromEntries(Object.entries(samples).map(([tag, list]) => [tag, frameSummary(list, BUDGET_MS)])),
            profiler: {
                schema: tool?.inputSchema, perf_seconds: perfSeconds, view_switch: byCamera ? "camera_entity" : "scene.patch",
                benchmark: { samples: count, repeats: 3, multi_seconds: median(multi), single_seconds: median(single) },
                host_cpu_busy: (load1[0] - load0[0]) / (load1[1] - load0[1]),
            },
        };
    }

    const report = () => execFileSync(python, [path.join(HERE, "report.py"), path.join(outDir, "run.json")], { stdio: "inherit" });
    if (args["perf-only"]) {
        const previous = readJson(path.join(outDir, "run.json"));
        const measured = await measure(previous.poses, previous.scenes);
        writeJson(path.join(outDir, "run.json"), { ...previous, ...measured });
        report();
        log.end();
        return;
    }

    console.log(`[factory] player=${exe}\n[factory] vulkan_sdk=${sdk}\n[factory] out=${outDir}`);
    const client = await start("validated");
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
                const aovs = view.name === "hareubang_eyes" ? ["lit", "albedo", "normal"] : ["lit"];
                const files = await aov(client, path.join(outDir, tag, "eye", view.name), aovs);
                result.eye[view.name] = files.lit;
                if (files.albedo) result.eyes = { albedo: files.albedo, normal: files.normal };
            }
            await moveCamera(client, original);
            console.log(`[${tag}] 촬영 완료`);
            return result;
        };

        await client.call("scene.load", { scene_path: baseline.scene });
        const before = await shoot("before");

        console.log("[build] 텍스처·메시·.yun.mat.json·교체 씬 생성");
        const manifestFile = path.join(outDir, "build_manifest.json");
        execFileSync(python, [path.join(HERE, "build.py"), "--manifest", manifestFile], { stdio: "inherit" });
        const manifest = readJson(manifestFile);

        await client.call("scene.load", { scene_path: afterScene });
        const after = await shoot("after");
        const afterRepeat = await shoot("after_repeat"); // 같은 씬 재촬영: 측정 노이즈

        // 교체 에셋을 숨긴 촬영: 전/후 화면에서 대상이 차지한 픽셀을 가려내는 기준.
        const setVisible = async (visible, materials) => {
            const doc = await inspectScene(client);
            const wanted = (e) => e.id.startsWith("af_") && (!materials || materials.some((m) => e.components.MeshRenderer.material.endsWith(`/${m}.yun.mat.json`)));
            await patch(client, doc.entities.flatMap((e, i) => (wanted(e) ? [{ op: "add", path: `/entities/${i}/components/MeshRenderer/visible`, value: visible }] : [])));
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
            if (!view) throw new Error(`${name} 을 비추는 눈높이 시점이 없습니다.`);
            await moveCamera(client, view.pose);
            const dir = path.join(probeDir, name);
            if (name === "choga_gap") await setVisible(false, ["choga_stone", "choga_stone_damp"]); // 속벽은 돌에 가려 있다
            const base = load(await aov(client, path.join(dir, "base"), AOVS));
            const repeat = load(await aov(client, path.join(dir, "base_repeat"), AOVS));
            let mask;
            const declared = readJson(matFile(name)).textures;
            for (const slot of Object.keys(PROBES).filter((s) => s in declared)) { // albedo 가 먼저: 재질 점유 픽셀을 정한다
                const doc = probeDocument(readJson(matFile(name)), slot, path.join(probeDir, `${slot}.png`).replaceAll("\\", "/"));
                const file = path.join(dir, `${slot}.yun.mat.json`);
                writeJson(file, doc);
                await useMaterial(name, file.replaceAll("\\", "/"));
                const shot = load(await aov(client, path.join(dir, slot), AOVS));
                await useMaterial(name, `../materials/asset_factory/${name}.yun.mat.json`);
                mask ??= footprint(base.albedo, shot.albedo);
                probes.push({ material: name, slot, ...evaluateProbe(slot, mask, base, shot, repeat) });
            }
            if (name === "choga_gap") await setVisible(true, ["choga_stone", "choga_stone_damp"]);
            console.log(`[probe] ${name}: ${probes.filter((p) => p.material === name && p.bound).length}/${Object.keys(declared).length} 슬롯 반영 확인`);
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
        const scenes = { before: baseline.scene, after: afterScene };
        const validation = {};
        const byCamera = await usesPoseCameras(client);
        for (const [tag, scene] of Object.entries(scenes)) {
            let errors = 0;
            await forEachPose(client, scene, poses, byCamera, async (name, camera) => {
                for (const group of await profileView(client, 4, camera)) errors = Math.max(errors, group.validation_errors);
            });
            validation[tag] = errors;
        }
        await client.close();

        // 프레임 예산: 검증 레이어를 끈 인스턴스, 전/후를 번갈아 재서 호스트 부하 편향을 줄인다.
        const measured = await measure(poses, scenes);
        const result = {
            stamp, outDir, budget_ms: BUDGET_MS, samples_per_view: Number(args.samples), rounds: Number(args.rounds), poses, scenes,
            engine_commit: git(engineRoot, "rev-parse", "--short", "HEAD"),
            engine_dirty: git(engineRoot, "status", "--porcelain", "--untracked-files=no") !== "",
            vulkan_sdk: path.basename(sdk ?? ""),
            validation_layer_loaded: engine.validationLayerLoaded,
            validation_errors: { ...validation, headless: loaded.validation_errors },
            error_lines: [...engine.errorLines, ...loaded.error_lines],
            warning_lines: [...new Set(engine.warningLines)],
            material_warnings: [...engine.materialWarnings, ...loaded.material_warnings],
            negative_control_warnings: negative.material_warnings,
            probes, manifest, packs, eye, ...measured,
            baseline: { commit: BASELINE_COMMIT, dir: baseline.dir },
            captures: { before, after, after_repeat: afterRepeat, hidden },
            seconds: Math.round((Date.now() - t0) / 1000),
        };
        writeJson(path.join(outDir, "run.json"), result);
        report();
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
