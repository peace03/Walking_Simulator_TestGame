// node --test tools/test_engine_root.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { ENGINE_LINK, LOCAL_CONFIG, linkEngine, resolveEngineRoot, unlinkEngine, writeCheckConfig } from "./engine_root.mjs";

function project({ manifest = "C:/Default/YunReal", local } = {}) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "yr-root-"));
    fs.writeFileSync(path.join(dir, "yunreal.project.json"), JSON.stringify({ engine_root: manifest }));
    if (local !== undefined) fs.writeFileSync(path.join(dir, LOCAL_CONFIG), JSON.stringify({ engine_root: local }));
    return dir;
}

test("우선순위: YUNREAL_ROOT > YUNREAL_ENGINE_ROOT > yunreal.local.json > yunreal.project.json", () => {
    const dir = project({ local: "../LocalEngine" });
    assert.deepEqual(resolveEngineRoot(dir, { YUNREAL_ROOT: "C:/EnvEngine", YUNREAL_ENGINE_ROOT: "C:/Old" }),
        { root: path.resolve("C:/EnvEngine"), source: "YUNREAL_ROOT" });
    assert.equal(resolveEngineRoot(dir, { YUNREAL_ENGINE_ROOT: "C:/Old" }).source, "YUNREAL_ENGINE_ROOT");
    assert.deepEqual(resolveEngineRoot(dir, {}), { root: path.resolve(dir, "../LocalEngine"), source: LOCAL_CONFIG });
    fs.rmSync(path.join(dir, LOCAL_CONFIG));
    assert.deepEqual(resolveEngineRoot(dir, {}), { root: path.resolve("C:/Default/YunReal"), source: "yunreal.project.json" });
});

test("빈 값은 다음 단계로 넘어간다", () => {
    assert.equal(resolveEngineRoot(project({ local: "" }), { YUNREAL_ROOT: "" }).source, "yunreal.project.json");
});

test("linkEngine 은 링크를 만들고 다른 엔진으로 다시 걸며, 실제 폴더는 지우지 않는다", () => {
    const dir = project();
    const a = fs.mkdtempSync(path.join(os.tmpdir(), "yr-engine-a-"));
    const b = fs.mkdtempSync(path.join(os.tmpdir(), "yr-engine-b-"));
    fs.writeFileSync(path.join(b, "marker"), "b");
    const link = linkEngine(dir, a);
    assert.equal(path.resolve(fs.readlinkSync(link)), path.resolve(a));
    linkEngine(dir, b);
    assert.equal(fs.readFileSync(path.join(dir, ENGINE_LINK, "marker"), "utf8"), "b");
    assert.ok(fs.existsSync(a), "이전 대상 폴더는 그대로");
    const real = project();
    fs.mkdirSync(path.join(real, ENGINE_LINK));
    assert.throws(() => linkEngine(real, a), /실제 폴더/);
});

test("unlinkEngine 은 링크만 끊고 대상 엔진 파일은 남기며, 실제 폴더는 거부한다", () => {
    const dir = project();
    const engine = fs.mkdtempSync(path.join(os.tmpdir(), "yr-engine-c-"));
    fs.writeFileSync(path.join(engine, "marker"), "keep");
    assert.equal(unlinkEngine(dir), false, "링크가 없으면 false");
    linkEngine(dir, engine);
    assert.equal(unlinkEngine(dir), true);
    assert.ok(!fs.existsSync(path.join(dir, ENGINE_LINK)));
    assert.equal(fs.readFileSync(path.join(engine, "marker"), "utf8"), "keep", "엔진 파일은 그대로");
    fs.mkdirSync(path.join(dir, ENGINE_LINK));
    assert.throws(() => unlinkEngine(dir), /실제 폴더/);
});

test("writeCheckConfig 는 링크 없이 SDK 절대 경로를 준다", () => {
    const dir = project();
    const file = writeCheckConfig(dir, "C:/Some/Engine");
    const cfg = JSON.parse(fs.readFileSync(file, "utf8"));
    assert.deepEqual(cfg.compilerOptions.paths["@yunreal/sdk"], ["C:/Some/Engine/sdk/ts/yunreal.d.ts"]);
    assert.ok(!fs.existsSync(path.join(dir, ENGINE_LINK)));
});
