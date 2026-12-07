#!/usr/bin/env node
// 협재 해변 AI 비주얼 디렉터 폐루프: checkpoint -> 촬영·프로파일 -> 진단·patch -> 재촬영 -> keep/rollback.
//   node tools/vlm_director/director.mjs [--rounds 5] [--player <exe>] [--engine-root <dir>] [--out <dir>]
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { createCommandBackend } from "./backends/command.mjs";
import { createHeuristicBackend } from "./backends/heuristic.mjs";
import { reviewPose } from "./camera.mjs";
import { McpClient } from "./mcp_client.mjs";
import { decide, measure, scoreMetrics } from "./metrics.mjs";
import { ALLOWED, environmentState, sanitizeChanges, toJsonPatch } from "./patch.mjs";
import { contactSheet, decodePng, encodePng } from "./png.mjs";
import { renderReport } from "./report.mjs";
import { loadTerrain, segmentView } from "./segment.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REQUIRED_TOOLS = ["scene.patch", "scene.checkpoint", "scene.rollback", "render.capture_review_pack", "render.profile_frame"];
const ERROR_LINE = /Vulkan Validation:|NVRHI Error|VUID-|\[(error|critical)\]|Validation Error/i;
const WARNING_ONLY = /\[warning\]|\[warn\]/i;

const { values: args } = parseArgs({
    options: {
        project: { type: "string", default: path.resolve(HERE, "../..") },
        player: { type: "string", default: process.env.YUNREAL_PLAYER },
        "engine-root": { type: "string", default: process.env.YUNREAL_ENGINE_ROOT },
        target: { type: "string", default: path.join(HERE, "target.json") },
        rounds: { type: "string", default: "5" },
        out: { type: "string" },
        backend: { type: "string", default: "heuristic" },
        "backend-cmd": { type: "string", default: process.env.VLM_DIRECTOR_CMD },
    },
});

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8").replace(/^﻿/, ""));

/** CLI/환경 변수 우선, 없으면 yunreal.project.json 의 engine_root 에서 빌드 산출물을 찾는다. */
export function resolvePlayer(projectDir, { player, engineRoot } = {}) {
    const manifest = readJson(path.join(projectDir, "yunreal.project.json"));
    const root = path.resolve(projectDir, engineRoot ?? manifest.engine_root);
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

function playerEnv() {
    const env = { ...process.env, VK_LOADER_DEBUG: "layer" }; // 검증 레이어가 실제로 로드됐는지 로그로 확인
    const sdk = env.VULKAN_SDK;
    if (sdk && fs.existsSync(path.join(sdk, "Bin"))) {
        const key = Object.keys(env).find((k) => k.toUpperCase() === "PATH") ?? "PATH";
        env[key] = `${path.join(sdk, "Bin")}${path.delimiter}${env[key] ?? ""}`;
        env.VK_ADD_LAYER_PATH = path.join(sdk, "Bin");
    }
    return env;
}

const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];

async function main() {
    const projectDir = path.resolve(args.project);
    const target = readJson(args.target);
    const rounds = Number(args.rounds);
    const { exe, engineRoot, manifest } = resolvePlayer(projectDir, { player: args.player, engineRoot: args["engine-root"] });
    const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15);
    const outDir = path.resolve(args.out ?? path.join(projectDir, "out", "vlm_director", stamp));
    fs.mkdirSync(outDir, { recursive: true });
    const rel = (p) => path.relative(projectDir, p).replaceAll("\\", "/");
    const sceneFile = path.join(projectDir, manifest.default_scene);
    const fovDeg = readJson(sceneFile).entities.find((e) => e.id === target.capture.camera_entity_id).components.Camera.fov_deg;
    const terrain = loadTerrain(readJson(sceneFile), path.dirname(sceneFile));
    const backend = args.backend === "command" ? createCommandBackend(args["backend-cmd"]) : createHeuristicBackend();

    const log = fs.createWriteStream(path.join(outDir, "player.log"));
    const engine = { errorLines: [], validationLayerLoaded: false, warningLines: 0 };
    const onLog = (line) => {
        log.write(line + "\n");
        if (line.includes("VK_LAYER_KHRONOS_validation")) engine.validationLayerLoaded = true;
        if (WARNING_ONLY.test(line)) engine.warningLines++;
        else if (ERROR_LINE.test(line)) engine.errorLines.push(line);
    };

    console.log(`[director] player=${exe}\n[director] engine=${engineRoot}\n[director] out=${outDir}`);
    // 두 인스턴스: client 는 검증 레이어를 켜고 촬영·Vulkan 오류를 보고, perf 는 끄고 프레임 예산을 잰다.
    // (검증 레이어가 CPU 프레임을 2배 안팎 늘려 60 FPS 판정을 왜곡한다. 두 수치 모두 기록한다.)
    const client = new McpClient(exe, ["--project", projectDir, "--mcp"], { cwd: engineRoot, env: playerEnv(), onLog });
    const perf = new McpClient(exe, ["--project", projectDir, "--mcp", "--no-validation"], { cwd: engineRoot, env: playerEnv(), onLog: (l) => ERROR_LINE.test(l) && !WARNING_ONLY.test(l) && engine.errorLines.push(`[perf] ${l}`) });
    const engines = [client, perf];
    const masks = new Map();
    const events = [];
    try {
        await client.request("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "vlm-director", version: "1" } });
        const { tools } = await client.request("tools/list", {});
        fs.writeFileSync(path.join(outDir, "tools_list.json"), JSON.stringify(tools, null, 2));
        const missing = REQUIRED_TOOLS.filter((n) => !tools.some((t) => t.name === n));
        if (missing.length) throw new Error(`MCP 도구 결손: ${missing.join(", ")}`);

        await perf.request("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "vlm-director-perf", version: "1" } });

        // 라이브 씬 조회 도구가 없어 빈 패치를 쓴다. 돌려받은 문서의 인덱스는 다음 patch 한 번까지 유효하다.
        const docs = new Map();
        const patchScene = async (engineClient, patch) => {
            const doc = await engineClient.call("scene.patch", { patch, atomic: true });
            docs.set(engineClient, doc);
            return doc;
        };
        const sceneDoc = async (engineClient = client) => docs.get(engineClient) ?? patchScene(engineClient, []);
        const cameraId = target.capture.camera_entity_id;
        const first = await sceneDoc();
        if (!first.entities?.some((e) => e.id === cameraId)) throw new Error("라이브 씬에 협재 씬이 로드되지 않았습니다.");
        const snapshot = (doc) => JSON.stringify(doc.entities.map((e) => [e.id, e.components]).sort((a, b) => a[0].localeCompare(b[0])));

        const moveCamera = async (engineClient, pose) => {
            const doc = await sceneDoc(engineClient);
            const index = doc.entities.findIndex((e) => e.id === cameraId);
            const base = `/entities/${index}/components/Transform`;
            await patchScene(engineClient, [
                { op: "replace", path: `${base}/position`, value: pose.position },
                { op: "replace", path: `${base}/rotation_euler_deg`, value: pose.rotation_euler_deg },
            ]);
        };
        const profileAt = async (engineClient, count) => {
            const samples = [];
            for (let i = 0; i < count; i++)
                samples.push(await engineClient.call("render.profile_frame", { frames: target.performance.profile_frames }));
            return {
                gpu_ms: median(samples.map((p) => p.total_gpu_ms)),
                cpu_ms: median(samples.map((p) => p.total_cpu_ms)),
                width: samples[0].width,
                height: samples[0].height,
                validation_errors: Math.max(...samples.map((p) => p.validation_errors)),
            };
        };

        /** 멀티뷰 촬영 + 프로파일 + 측정 + 점수. 씬은 호출 전 상태 그대로 남는다. */
        const observe = async (tag) => {
            const dir = path.join(outDir, tag);
            const { camera_entity_id: _id, views: names, ...capture } = target.capture;
            const original = await sceneDoc();
            const home = original.entities.find((e) => e.id === cameraId).components.Transform;
            const perfHome = (await sceneDoc(perf)).entities.find((e) => e.id === cameraId).components.Transform;
            const reportViews = [];
            const profiles = [];
            for (const name of names) {
                const pose = reviewPose(capture.bounds_min, capture.bounds_max, name);
                await moveCamera(client, pose);
                const pack = await client.call("render.capture_review_pack", { ...capture, views: [name], output_dir: dir });
                const view = pack.views[0];
                if (view.pose.position.some((v, i) => Math.abs(v - pose.position[i]) > 0.01)) throw new Error(`${tag}/${name}: 포즈 공식이 엔진과 다릅니다.`);
                reportViews.push(view);
                const validated = await profileAt(client, 1); // 참고값 + validation_errors
                await moveCamera(perf, pose);
                const shipped = await profileAt(perf, target.performance.profile_samples);
                profiles.push({ view: name, ...shipped, validated });
            }
            await moveCamera(client, home);
            await moveCamera(perf, perfHome);
            const integrity = snapshot(await sceneDoc()) === snapshot(original);
            if (!integrity) throw new Error(`${tag}: 촬영 후 씬이 원상 복구되지 않았습니다.`);

            const report = { output_dir: dir, passed: reportViews.every((v) => v.exposure.warnings.length === 0), views: reportViews };
            fs.writeFileSync(path.join(dir, "review_report.json"), JSON.stringify(report, null, 2));
            // 프레임 예산은 6뷰 중 가장 느린 뷰로 판정한다.
            const worst = (pick) => Math.max(...profiles.map(pick));
            const profile = {
                gpu_ms: worst((p) => p.gpu_ms),
                cpu_ms: worst((p) => p.cpu_ms),
                frame_ms: worst((p) => Math.max(p.gpu_ms, p.cpu_ms)),
                validated_frame_ms: worst((p) => Math.max(p.validated.gpu_ms, p.validated.cpu_ms)),
                width: profiles[0].width,
                height: profiles[0].height,
                validation_errors: worst((p) => p.validated.validation_errors),
                views: profiles,
            };
            fs.writeFileSync(path.join(dir, "frame_profile.json"), JSON.stringify(profile, null, 2));
            const views = report.views.map((v) => {
                if (!masks.has(v.name)) masks.set(v.name, segmentView(terrain, v.pose, { fovDeg }));
                return { name: v.name, path: v.analyzed_path, image: decodePng(fs.readFileSync(v.analyzed_path)), mask: masks.get(v.name) };
            });
            const metrics = measure(views);
            const warnings = report.views.filter((v) => v.exposure.warnings.length).map((v) => ({ view: v.name, warnings: v.exposure.warnings }));
            const warningCount = warnings.reduce((n, w) => n + w.warnings.length, 0);
            const score = scoreMetrics(metrics, { warnings: warningCount });
            console.log(`[${tag}] score=${score.total.toFixed(2)} warnings=${warningCount} frame=${profile.frame_ms.toFixed(2)}ms (gpu ${profile.gpu_ms.toFixed(2)}, cpu ${profile.cpu_ms.toFixed(2)}; 검증 ON ${profile.validated_frame_ms.toFixed(2)}) vkErrors=${profile.validation_errors}`);
            return {
                tag, dir, report, profile, metrics, score, views,
                warnings: warningCount, warningList: warnings,
                frameMs: profile.frame_ms, validationErrors: profile.validation_errors,
            };
        };

        const r0 = await observe("R0");
        const r0Repeat = await observe("R0_repeat"); // 같은 씬 재촬영: 측정 노이즈
        const noise = Math.abs(r0.score.total - r0Repeat.score.total);
        const minGain = Math.max(0.3, noise * 2);
        const initialState = environmentState(await sceneDoc());

        for (let round = 1; round <= rounds; round++) {
            const tag = `R${round}`;
            const checkpoint = await client.call("scene.checkpoint", { label: `${tag}-before` });
            const perfCheckpoint = await perf.call("scene.checkpoint", { label: `${tag}-before` });
            const checkpointState = JSON.stringify(environmentState(await sceneDoc()));
            const before = await observe(`${tag}_before`);
            const state = environmentState(await sceneDoc());
            const history = events.map((e) => ({ defectId: e.defectId, moveId: e.moveId, keep: e.keep, gain: e.gain }));
            const advice = await backend.diagnose({
                prompt: target.prompt,
                images: before.views.map((v) => ({ view: v.name, path: v.path })),
                review_report: before.report,
                profile: before.profile,
                metrics: before.metrics,
                score: before.score,
                warnings: before.warningList,
                state,
                allowed: ALLOWED,
                history,
            });
            const changes = sanitizeChanges(advice.changes, state);
            const event = { round, checkpoint: checkpoint.id, ...advice, changes, before };
            if (changes.length === 0) {
                Object.assign(event, { after: before, keep: false, gain: 0, reasons: ["적용할 변경 없음"] });
            } else {
                for (const engineClient of engines) {
                    const patch = toJsonPatch(changes, await sceneDoc(engineClient));
                    if (engineClient === client) fs.writeFileSync(path.join(before.dir, "patch.json"), JSON.stringify({ advice, patch }, null, 2));
                    await patchScene(engineClient, patch);
                }
                const after = await observe(`${tag}_after`);
                const verdict = decide(before, after, { minGain, budgetMs: target.performance.frame_budget_ms });
                if (!verdict.keep) {
                    await client.call("scene.rollback", { id: checkpoint.id });
                    await perf.call("scene.rollback", { id: perfCheckpoint.id });
                    docs.clear(); // rollback 은 문서를 돌려주지 않는다
                    if (JSON.stringify(environmentState(await sceneDoc())) !== checkpointState) throw new Error(`${tag}: rollback 후 상태가 checkpoint 와 다릅니다.`);
                }
                Object.assign(event, { after, ...verdict });
            }
            events.push(event);
            console.log(`[${tag}] ${advice.summary} -> ${event.keep ? "KEEP" : "ROLLBACK"} (${event.reasons.join("; ") || `+${event.gain.toFixed(2)}`})`);
        }

        const final = await observe(`R${rounds}_final`);
        const finalState = environmentState(await sceneDoc());
        const exitCode = (await client.close()) || (await perf.close());

        const sheet = path.join(outDir, "compare_R0_vs_final.png");
        fs.writeFileSync(sheet, encodePng(contactSheet(r0.views.map((v, i) => [v.image, final.views[i].image]), 640, 360)));
        const finalPatch = Object.entries(finalState).flatMap(([component, fields]) =>
            Object.entries(fields)
                .filter(([field, value]) => JSON.stringify(value) !== JSON.stringify(initialState[component][field]))
                .map(([field, value]) => ({ component, field, from: initialState[component][field], value })),
        );
        fs.writeFileSync(path.join(outDir, "final_patch.json"), JSON.stringify(finalPatch, null, 2));

        const run = {
            outDir: rel(outDir), backend: backend.name, target, noise, minGain, exitCode, engine, finalPatch,
            r0, final, events, sheet: rel(sheet), rel,
        };
        const markdown = renderReport(run);
        fs.writeFileSync(path.join(outDir, "REPORT.md"), markdown.text);
        const { rel: _rel, ...serializable } = run;
        fs.writeFileSync(
            path.join(outDir, "run.json"),
            JSON.stringify({ ...serializable, verdict: markdown.verdict }, (key, value) => (key === "views" && value?.[0]?.image ? value.map((v) => v.path) : value), 2),
        );
        console.log(`[director] 판정 ${markdown.verdict.pass ? "PASS" : "KILL"} — ${path.join(outDir, "REPORT.md")}`);
        process.exitCode = markdown.verdict.pass ? 0 : 2;
    } catch (error) {
        console.error(`[director] 실패: ${error.message}`);
        fs.writeFileSync(path.join(outDir, "FAILURE.txt"), `${error.stack}\n\n${engine.errorLines.join("\n")}\n`);
        process.exitCode = 1;
        engines.forEach((e) => e.child.kill());
    } finally {
        log.end();
    }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
