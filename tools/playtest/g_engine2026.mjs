// 엔진 72bfba8 신기능 통합 실창 검증: 실제 창(검증 레이어 켬)에서 WASD 이동, 지역 이동(1~6), 음향 세션 피크, 창 캡처, 로그 오류 집계.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";
import * as L from "./lib.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const meter = (sec) => new Promise((res) => {
  const p = spawn("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(HERE, "meter.ps1"), "-Sec", String(sec)], { stdio: ["ignore", "pipe", "ignore"] });
  let out = ""; p.stdout.on("data", (c) => (out += c)); p.on("close", () => { try { res(JSON.parse(out.trim().split(/\r?\n/).pop())); } catch { res({ raw: out }); } });
});
const res = {};
const g = L.launch("g_e26");
const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 240000); await L.sleep(6000);
res.spawn_pose = await L.pose(g, inj);
res.spawn_audio = await meter(3);                       // 협재 해안: 파도 proc: + 바람 침대
res.shot_spawn = L.shot("g01_spawn");
// WASD 걷기 4초 (W 전진) + 발걸음 소리
const p0 = await L.pose(g, inj);
const walkMeter = meter(5);
await inj.hold("w", 4000);
res.walk_audio = await walkMeter;
const p1 = await L.pose(g, inj);
res.walk = { from: p0, to: p1, moved_m: Math.hypot(p1.x - p0.x, p1.z - p0.z) };
await inj.hold("d", 1500); const p2 = await L.pose(g, inj);
res.strafe_moved_m = Math.hypot(p2.x - p1.x, p2.z - p1.z);
res.shot_walk = L.shot("g02_after_walk");
// 6번 지역 (백록담 & 곶자왈): 폭포 소리·숲
await inj.tap("6"); await L.sleep(6000);
res.halla_pose = await L.pose(g, inj);
res.halla_audio = await meter(3);
res.shot_halla = L.shot("g03_halla");
// 4번 지역 후 5번 (새별오름) 다시 걷기
await inj.tap("2"); await L.sleep(6000);
await inj.hold("w", 2500); res.orchard_pose = await L.pose(g, inj);
res.shot_orchard = L.shot("g04_orchard");
res.summary = L.summarizeLog(L.readLog(g));
res.engine_log_features = L.readLog(g).split(/\r?\n/).filter((l) => /probe|restir|many_lights|audio|Audio|binaural|acoustic|decal|Decal|rt_|ray/i.test(l)).slice(0, 25);
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(L.OUT + "/g_result.json", JSON.stringify(res, null, 2));
console.log(JSON.stringify(res, null, 1));
