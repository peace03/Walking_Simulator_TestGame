import fs from "node:fs";
import * as L from "./lib.mjs";
const res = {};
const g = L.launch("a_main");
const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(4000);
const T0 = L.readLog(g).length;
res.start = L.shot("a01_start_morning");
// --- 구름: 하늘 보기 (R = 시선 위로)
await inj.hold("r", 1100); await L.sleep(1200);
res.cloud_morning = L.shot("a02_clouds_morning_lookup");
await inj.hold("v", 1100);
// --- 시간대 전환 T x10 (한 바퀴)
const names = [];
for (let i = 0; i < 10; i++) {
  await inj.tap("t"); await L.sleep(5500);
  const m = [...L.readLog(g).matchAll(/\[시간대\] ([^\r\n]+)/g)].pop()?.[1];
  names.push(m);
  res["tod_" + i] = L.shot(`a1${i}_tod_${i}`);
  if (i === 3 || i === 7) { await inj.hold("r", 1100); await L.sleep(1000); res["tod_up_" + i] = L.shot(`a1${i}_tod_${i}_lookup`); await inj.hold("v", 1100); }
}
res.tod_names = names;
// --- 설정 메뉴
await inj.tap("o"); await L.sleep(1200);
res.settings_open = L.shot("a20_settings_open");
await inj.tap("5"); await L.sleep(800); // ui.scale 125%
await inj.tap("6"); await L.sleep(800); // volume 70%
await inj.tap("3"); await L.sleep(800); // photo.dof 켬
await L.sleep(800);
res.settings_changed = L.shot("a21_settings_changed");
const dir = g.data;
await inj.tap("o"); await L.sleep(800);
res.hud_scaled = L.shot("a22_hud_scale125");
res.log_slice = L.readLog(g).slice(T0).split(/\r?\n/).filter((l) => /\[yr_script\]|\[warning\]|\[error\]/.test(l)).slice(0, 60);
res.summary = L.summarizeLog(L.readLog(g));
inj.close(); g.kill(); await g.exited; await L.sleep(1500);
// settings 파일 확인
const walk = (d) => fs.existsSync(d) ? fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(d + "/" + e.name) : [d + "/" + e.name]) : [];
res.userdata_files = walk(dir).map((f) => f.slice(dir.length));
const sf = walk(dir).find((f) => /settings\.json$/.test(f));
res.settings_json = sf ? fs.readFileSync(sf, "utf8") : null;
// 재실행: 설정 복원
const g2 = L.launch("a_relaunch", { keepData: true });
const inj2 = new L.Inj(); await inj2.ready;
await L.waitLog(g2, /시작:/, 180000); await L.sleep(4000);
res.relaunch_hud = L.shot("a30_relaunch_hud_scale");
res.relaunch_summary = L.summarizeLog(L.readLog(g2));
inj2.close(); g2.kill(); await g2.exited;
fs.writeFileSync(L.OUT + "/a_result.json", JSON.stringify(res, null, 2));
console.log(JSON.stringify({ tod: res.tod_names, files: res.userdata_files, settings: res.settings_json, summary: res.summary, re: res.relaunch_summary }, null, 1));
