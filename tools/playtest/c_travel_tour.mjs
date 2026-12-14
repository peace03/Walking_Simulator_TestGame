import fs from "node:fs";
import * as L from "./lib.mjs";
const res = { travel: [] };
const g = L.launch("c_main");
const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(4000);
const slice = (from) => L.readLog(g).slice(from).split(/\r?\n/).filter((l) => /\[yr_script\]|\[warning\]|\[error\]/.test(l)).map((l) => l.replace(/^\[[^\]]+\] \[yunreal_player\] /, ""));
for (let i = 1; i <= 6; i++) {
  const m = L.readLog(g).length;
  await inj.tap(String(i)); await L.sleep(1100);
  const mid = L.shot(`c0${i}a_flight_mid`);
  await L.sleep(i === 1 ? 2000 : 6500);
  const arr = L.shot(`c0${i}b_arrive`);
  const p = await L.pose(g, inj);
  res.travel.push({ key: i, pose: p, log: slice(m) });
}
// 드론 투어
const m = L.readLog(g).length;
await inj.tap("g"); await L.sleep(7000);
res.tour_a = L.shot("c10_tour_a");
await L.sleep(9000); res.tour_b = L.shot("c11_tour_b");
await L.sleep(9000); res.tour_c = L.shot("c12_tour_c");
const pA = await L.pose(g, inj);
await inj.tap("g"); await L.sleep(2000);
res.tour_descend = L.shot("c13_tour_descending");
await L.sleep(9000);
res.tour_landed = L.shot("c14_tour_landed");
const pB = await L.pose(g, inj);
res.tour = { poseDuring: pA, poseAfter: pB, log: slice(m) };
res.summary = L.summarizeLog(L.readLog(g));
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(L.OUT + "/c_result.json", JSON.stringify(res, null, 2));
console.log(JSON.stringify({ travel: res.travel.map((t) => [t.key, t.pose, t.log]), tour: res.tour, summary: res.summary }, null, 1));
