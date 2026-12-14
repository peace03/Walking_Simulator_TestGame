// YunReal 엔진 루트를 한 곳에서 정한다. 우선순위:
//   1. 환경 변수 YUNREAL_ROOT (옛 이름 YUNREAL_ENGINE_ROOT 도 받는다)
//   2. git 에 올리지 않는 로컬 설정 yunreal.local.json 의 engine_root
//   3. yunreal.project.json 의 engine_root (저장소 기본값, 엔진 플레이어·package.ps1 도 이 값을 읽는다)
// 상대 경로는 프로젝트 폴더 기준. Python 쪽 사본은 tools/engine_root.py (같은 규칙).
// 사용법:
//   node tools/engine_root.mjs          엔진 루트 출력 (배치 파일이 읽는다)
//   node tools/engine_root.mjs tsc      엔진 SDK 의 tsc 로 타입 체크 (링크를 만들지 않는다: out/tsconfig.check.json 이 SDK 절대 경로를 준다)
//   node tools/engine_root.mjs --link   .yunreal-engine 링크 만들기 (IDE 가 tsconfig.json 의 SDK 타입을 찾을 때만 필요, 선택)
//   node tools/engine_root.mjs unlink   .yunreal-engine 링크만 끊는다 (대상 엔진 폴더는 건드리지 않음)
// 경고: .yunreal-engine 은 엔진 폴더를 가리키는 링크(junction)다. 워크트리를 지우거나 git clean·rm -rf·
//       git worktree remove --force 를 하기 전에 반드시 `node tools/engine_root.mjs unlink` (또는 cmd /c rmdir .yunreal-engine)
//       로 링크부터 끊을 것. 링크가 남은 채 재귀 삭제하면 링크를 따라 들어가 공용 엔진 파일을 지운다.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const PROJECT_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const LOCAL_CONFIG = "yunreal.local.json";
export const ENGINE_LINK = ".yunreal-engine";
export const ENV_VARS = ["YUNREAL_ROOT", "YUNREAL_ENGINE_ROOT"];

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8").replace(/^﻿/, ""));

/** { root, source }: root 는 절대 경로, source 는 값을 얻은 곳(환경 변수 이름 또는 파일 이름). */
export function resolveEngineRoot(projectDir = PROJECT_DIR, env = process.env) {
    const pick = (value, source) => ({ root: path.resolve(projectDir, value), source });
    for (const name of ENV_VARS) if (env[name]) return pick(env[name], name);
    const local = path.join(projectDir, LOCAL_CONFIG);
    if (fs.existsSync(local)) {
        const value = readJson(local).engine_root;
        if (value) return pick(value, LOCAL_CONFIG);
    }
    const value = readJson(path.join(projectDir, "yunreal.project.json")).engine_root;
    if (!value) throw new Error(`엔진 루트가 없습니다: ${ENV_VARS[0]} 나 ${LOCAL_CONFIG} 의 engine_root 를 설정하세요`);
    return pick(value, "yunreal.project.json");
}

/** 엔진 안의 경로 (예: engineFile("sdk/ts/package.json")). */
export const engineFile = (rel, projectDir = PROJECT_DIR, env = process.env) =>
    path.join(resolveEngineRoot(projectDir, env).root, rel);

/** <프로젝트>/.yunreal-engine 을 엔진 루트로 향하게 한다 (Windows 는 관리자 권한이 필요 없는 junction). */
export function linkEngine(projectDir = PROJECT_DIR, root = resolveEngineRoot(projectDir).root) {
    const link = path.join(projectDir, ENGINE_LINK);
    let current;
    try { current = fs.readlinkSync(link); } catch { current = undefined; }
    if (current !== undefined && path.resolve(current) === path.resolve(root)) return link;
    if (current === undefined && fs.existsSync(link)) throw new Error(`${link} 가 링크가 아닌 실제 폴더라 바꾸지 않습니다`);
    if (current !== undefined) {
        try { fs.unlinkSync(link); } catch { fs.rmdirSync(link); } // junction 은 플랫폼에 따라 rmdir 로 지운다
    }
    fs.symlinkSync(root, link, process.platform === "win32" ? "junction" : "dir");
    return link;
}

/** .yunreal-engine 링크만 끊는다. 링크가 아니면(실제 폴더·파일) 아무것도 지우지 않고 오류를 낸다. 재귀 삭제 금지. */
export function unlinkEngine(projectDir = PROJECT_DIR) {
    const link = path.join(projectDir, ENGINE_LINK);
    let st;
    try { st = fs.lstatSync(link); } catch { return false; }
    if (!st.isSymbolicLink()) throw new Error(`${link} 는 링크가 아니라 실제 폴더/파일이라 지우지 않습니다`);
    try { fs.unlinkSync(link); } catch { fs.rmdirSync(link); } // junction 은 rmdir (링크만 지움, 비재귀)
    return true;
}

/** 링크 없이 타입 체크: 프로젝트 tsconfig 를 상속하고 @yunreal/sdk 를 엔진 절대 경로로 덮는 임시 설정 (out/ 는 git 무시). */
export function writeCheckConfig(projectDir = PROJECT_DIR, root = resolveEngineRoot(projectDir).root) {
    const file = path.join(projectDir, "out", "tsconfig.check.json");
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const sdk = path.join(root, "sdk", "ts", "yunreal.d.ts").replace(/\\/g, "/");
    const base = path.join(projectDir, "tsconfig.json").replace(/\\/g, "/");
    fs.writeFileSync(file, JSON.stringify({ extends: base, compilerOptions: { baseUrl: projectDir.replace(/\\/g, "/"), paths: { "@yunreal/sdk": [sdk] } },
        include: [path.join(projectDir, "scripts").replace(/\\/g, "/") + "/**/*.ts"] }, null, 2));
    return file;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
    const [cmd, ...rest] = process.argv.slice(2);
    const { root, source } = resolveEngineRoot();
    if (!fs.existsSync(root)) console.error(`[engine_root] 경고: ${root} 가 없습니다 (출처: ${source})`);
    if (cmd === "--link") {
        const link = linkEngine(PROJECT_DIR, root);
        console.error(`[engine_root] ${link} -> ${root} (출처: ${source})`);
        console.error("[engine_root] 경고: 이 링크는 엔진 폴더를 가리킨다. 워크트리 삭제·git clean·rm -rf 전에 반드시 `node tools/engine_root.mjs unlink` 로 링크부터 끊을 것.");
    }
    if (cmd === "unlink") {
        console.error(unlinkEngine(PROJECT_DIR) ? `[engine_root] ${ENGINE_LINK} 링크를 끊었습니다 (엔진 폴더는 그대로)` : `[engine_root] ${ENGINE_LINK} 링크가 없습니다`);
    } else if (cmd === "tsc") {
        const tsc = path.join(root, "sdk", "ts", "node_modules", "typescript", "bin", "tsc");
        const r = spawnSync(process.execPath, [tsc, "-p", writeCheckConfig(PROJECT_DIR, root), "--noEmit", ...rest], { stdio: "inherit" });
        process.exit(r.status ?? 1);
    } else if (cmd === undefined) {
        console.log(root);
    } else if (cmd !== "--link" && cmd !== "unlink") {
        console.error(`알 수 없는 명령: ${cmd}`);
        process.exit(2);
    }
}
