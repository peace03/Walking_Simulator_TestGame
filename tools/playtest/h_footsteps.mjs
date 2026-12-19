// 발소리 검증: 발소리 외 모든 소리를 뺀 임시 씬으로 서 있을 때 vs W 로 걸을 때 오디오 세션 피크를 잰다.
// 사용: node tools/playtest/h_footsteps.mjs [tag] [--keep]  (yunreal.project.json 의 default_scene 을 임시로 바꿨다 되돌린다)
import fs from "node:fs";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import * as L from "./lib.mjs";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const tag = process.argv[2] ?? "h_footsteps";
const projPath = path.join(L.ROOT, "yunreal.project.json");
const projOrig = fs.readFileSync(projPath, "utf8");
const scene = JSON.parse(fs.readFileSync(path.join(L.ROOT, "scenes/main.yun.scene.json"), "utf8"));
const keepIds = new Set(scene.entities.filter((e) => /^player_(body|steps)$/.test(e.id)).map((e) => e.id));
for (const e of scene.entities) if (!keepIds.has(e.id)) { delete e.components.AudioSource; delete e.components.AmbientLayer; }
const tmp = "scenes/_fs_only.yun.scene.json";
fs.writeFileSync(path.join(L.ROOT, tmp), JSON.stringify(scene));
fs.writeFileSync(projPath, projOrig.replace(/"default_scene":\s*"[^"]+"/, `"default_scene": "${tmp}"`));
const meterAsync = (sec) => new Promise((r) => { const p = spawn("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(HERE, "meter.ps1"), "-Sec", String(sec)], { stdio: ["ignore", "pipe", "ignore"] }); let o = ""; p.stdout.on("data", (c) => (o += c)); p.on("close", () => { try { r(JSON.parse(o.trim().split(/\r?\n/).pop())); } catch { r({ raw: o }); } }); });
const res = {};
try {
  const g = L.launch(tag); const inj = new L.Inj(); await inj.ready;
  await L.waitLog(g, /시작:/, 180000); await L.sleep(6000);
  res.pose0 = await L.pose(g, inj);
  res.idle = await meterAsync(3);
  const m = meterAsync(5); await L.sleep(300); await inj.hold("w", 4500); res.walk = await m;
  const m3 = meterAsync(5); await L.sleep(300); await inj.hold("w", 4500); res.walk2 = await m3;
  const m2 = meterAsync(5); await L.sleep(300); await inj.hold(["w", "shift"], 4500); res.run = await m2;
  res.pose = await L.pose(g, inj);
  inj.close(); g.kill(); await g.exited;
} finally { fs.writeFileSync(projPath, projOrig); fs.rmSync(path.join(L.ROOT, tmp), { force: true }); }
fs.writeFileSync(path.join(L.OUT, tag + "_result.json"), JSON.stringify(res, null, 2));
console.log(JSON.stringify(res));
