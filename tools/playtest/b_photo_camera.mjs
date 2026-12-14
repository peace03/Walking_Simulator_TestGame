import fs from "node:fs";
import * as L from "./lib.mjs";
const res = {};
const g = L.launch("b_main");
const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(4000);
const mark = () => L.readLog(g).length;
const slice = (from) => L.readLog(g).slice(from).split(/\r?\n/).filter((l) => /\[yr_script\]|\[warning\]|\[error\]/.test(l)).map((l) => l.replace(/^\[[^\]]+\] \[yunreal_player\] /, ""));
// 카메라 연출: 달리기 (헤드밥 + FOV 킥)
let m = mark();
inj.down("w"); inj.down("shift"); await L.sleep(2500);
res.run_mid = L.shot("b01_run_fovkick");
await L.sleep(500); await inj.up("w"); await inj.up("shift"); await L.sleep(800);
res.run_log = slice(m);
// 점프
await inj.tap("space", 100); await L.sleep(250);
res.jump = L.shot("b02_jump");
await L.sleep(1500);
// 포토 모드
m = mark();
await inj.tap("p"); await L.sleep(1500);
res.photo_on = L.shot("b10_photo_on");
L.scroll(5); await L.sleep(1800);
res.photo_zoom = L.shot("b11_photo_zoom");
await inj.tap("f"); await L.sleep(4000); // 셔터 -> 저장
res.photo_shutter = L.shot("b12_photo_after_shutter_toast");
res.photo_log = slice(m);
await inj.tap("p"); await L.sleep(1500);
res.photo_off = L.shot("b13_photo_off");
res.userdata = (function walk(d) { return fs.existsSync(d) ? fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(d + "/" + e.name) : [d + "/" + e.name + " " + fs.statSync(d + "/" + e.name).size]) : []; })(g.data).map((f) => f.slice(g.data.length));
// 포토 DoF 켜고 다시
await inj.tap("o"); await L.sleep(500); await inj.tap("3"); await L.sleep(500); await inj.tap("o"); await L.sleep(500);
await inj.tap("p"); await L.sleep(2500);
res.photo_dof = L.shot("b14_photo_dof_on");
await inj.tap("p"); await L.sleep(800);
// 카메라 흔들림 끔 설정 토글 후 달리기 (연출 옵션이 설정을 따름)
await inj.tap("o"); await L.sleep(500); await inj.tap("1"); await L.sleep(500); await inj.tap("2"); await L.sleep(500); await inj.tap("o"); await L.sleep(500);
m = mark();
inj.down("w"); inj.down("shift"); await L.sleep(2500);
res.run_nofx = L.shot("b20_run_effects_off");
await inj.up("w"); await inj.up("shift");
res.summary = L.summarizeLog(L.readLog(g));
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(L.OUT + "/b_result.json", JSON.stringify(res, null, 2));
console.log(JSON.stringify({ photo_log: res.photo_log, run_log: res.run_log, files: res.userdata, summary: res.summary }, null, 1));
