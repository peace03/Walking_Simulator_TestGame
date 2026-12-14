import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import * as L from "./lib.mjs";
const res = {};
const meter = (sec) => { const r = spawnSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(path.dirname(fileURLToPath(import.meta.url)), "meter.ps1"), "-Sec", String(sec)], { encoding: "utf8" }); try { return JSON.parse(r.stdout.trim().split(/\r?\n/).pop()); } catch { return { raw: r.stdout, err: r.stderr.slice(0, 300) }; } };
const g = L.launch("f_audio");
const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(5000);
res.spawn_far_from_pearls = meter(3);
await inj.tap("1"); await L.sleep(4500);
const pearl = [-548, 168];
const w = await L.walkTo(g, inj, pearl[0], pearl[1], 1.3, 30, true);
res.walk = w;
await L.sleep(1000);
res.near_pearl_100 = meter(4);
// 전체 볼륨 100% -> 70% -> 40% -> 음소거 (6 키 3회)
await inj.tap("o"); await L.sleep(400);
for (let i = 0; i < 3; i++) { await inj.tap("6"); await L.sleep(600); }
await inj.tap("o"); await L.sleep(1500);
res.near_pearl_muted = meter(4);
res.shot = L.shot("f01_audio_test_near_pearl");
res.vol_log = L.readLog(g).split(/\r?\n/).filter((l) => /오디오|audio|Audio|volume/i.test(l)).slice(0, 10);
res.summary = L.summarizeLog(L.readLog(g));
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(L.OUT + "/f_result.json", JSON.stringify(res, null, 2));
console.log(JSON.stringify(res, null, 1));
