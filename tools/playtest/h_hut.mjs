// 초가 진입 검증: 창 모드 WASD 로 문 앞 -> 실내 -> 둘러보기. 스크린샷·실내외 오디오 피크·검증 오류 수를 남긴다.
// PLAYTEST_ROOT 로 다른 워크트리(전/후 비교용)를 돌릴 수 있다.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import * as L from "./lib.mjs";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const tag = process.argv[2] ?? "h_hut";
const door = [-447.1, 176.3];            // 문 앞 (문은 z≈178.4, 안쪽 +z)
const inside = [-447.1, 183.0];
const meterAsync = (sec) => new Promise((r) => { const p = spawn("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(HERE, "meter.ps1"), "-Sec", String(sec)], { stdio: ["ignore", "pipe", "ignore"] }); let o = ""; p.stdout.on("data", (c) => (o += c)); p.on("close", () => { try { r(JSON.parse(o.trim().split(/\r?\n/).pop())); } catch { r({ raw: o }); } }); });
const faceYaw = async (g, inj, tx, tz) => { for (let i = 0; i < 4; i++) { const p = await L.pose(g, inj); const d = L.wrap(L.yawTo(tx - p.x, tz - p.z) - p.yaw); if (Math.abs(d) < 4) return; await inj.hold(d > 0 ? "q" : "e", Math.min(2500, (Math.abs(d) / 90) * 1000)); } };
const res = { shots: {} };
const g = L.launch(tag); const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(7000);
res.shots.spawn = L.shot(tag + "_01_spawn").out;
res.walk_trail = await L.walkTo(g, inj, -450.5, 166.5, 1.0, 30, false);
res.walk_pre = await L.walkTo(g, inj, -447.1, 172.0, 0.8, 30, false);
res.walk_door = await L.walkTo(g, inj, door[0], door[1], 1.0, 30, false);
await faceYaw(g, inj, door[0], door[1] + 10); await L.sleep(600);
res.pose_door = await L.pose(g, inj);
res.shots.door = L.shot(tag + "_02_door").out;
res.outside_audio = await meterAsync(3);
if (process.env.BEFORE) { res.summary = L.summarizeLog(L.readLog(g)); inj.close(); g.kill(); await g.exited; fs.writeFileSync(path.join(L.OUT, tag + "_result.json"), JSON.stringify(res, null, 2)); console.log(JSON.stringify(res)); process.exit(0); }
res.walk_in = await L.walkTo(g, inj, inside[0], inside[1], 1.0, 30, false);
res.pose_in = await L.pose(g, inj);
await L.sleep(1200);
res.shots.in_a = L.shot(tag + "_03_inside_a").out;
res.inside_audio = await meterAsync(3);
for (let k = 0; k < 3; k++) { await inj.hold("q", 1000); await L.sleep(500); res.shots["in_" + "bcd"[k]] = L.shot(tag + "_0" + (4 + k) + "_inside_" + "bcd"[k]).out; }
res.pose_end = await L.pose(g, inj);
res.summary = L.summarizeLog(L.readLog(g));
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(path.join(L.OUT, tag + "_result.json"), JSON.stringify(res, null, 2));
console.log(JSON.stringify(res));
