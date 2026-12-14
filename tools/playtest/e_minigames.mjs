import fs from "node:fs";
import path from "node:path";
import * as L from "./lib.mjs";
const scene = JSON.parse(fs.readFileSync(path.join(L.ROOT, "scenes/main.yun.scene.json"), "utf8").replace(/^\uFEFF/, ""));
const posOf = (prefix) => scene.entities.filter((en) => en.id.startsWith(prefix)).map((en) => en.components.Transform.position);
const P = { tangerine: posOf("tangerine_"), pearl: posOf("pearl_") };
const res = { steps: [] };
const g = L.launch("e_main");
const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(4000);
const log = () => L.readLog(g);
const count = (re) => [...log().matchAll(re)].length;
const rec = (name, ok, note = "") => { res.steps.push({ name, ok, note }); console.log(name, ok, note); };
const fly = async (i, wait = 6500) => { await inj.tap(String(i)); await L.sleep(wait); };
const photoStamp = async (region) => {
  await inj.tap("p"); await L.sleep(1200);
  const before = count(/스탬프|\[포토 투어\]|봉수대/g);
  await inj.tap("f"); await L.sleep(2500);
  const ok = count(/스탬프|\[포토 투어\]|봉수대/g) > before;
  res["photo_" + region] = L.shot(`e5${region}_photo_stamp_region${region}`);
  await inj.tap("p"); await L.sleep(800);
  return ok;
};
const nearestOrder = (pts, from) => { const left = pts.map((p, i) => ({ p, i })), out = []; let cur = from; while (left.length) { left.sort((a, b) => Math.hypot(a.p[0] - cur[0], a.p[2] - cur[1]) - Math.hypot(b.p[0] - cur[0], b.p[2] - cur[1])); const n = left.shift(); out.push(n); cur = [n.p[0], n.p[2]]; } return out; };

// ---- 1. 협재: 해녀 보물 + 포토 스탬프
try {
  await fly(1, 3500);
  res.haenyeo_start = L.shot("e10_haenyeo_start");
  let p = await L.pose(g, inj);
  for (const { p: t, i } of nearestOrder(P.pearl, [p.x, p.z])) {
    const before = count(/\[해녀 보물\] .* 발견/g);
    const w = await L.walkTo(g, inj, t[0], t[2], 1.8, 30, true);
    for (let k = 0; k < 3 && count(/\[해녀 보물\] .* 발견/g) === before; k++) { await inj.tap("f"); await L.sleep(500); }
    rec(`pearl_${i + 1}`, count(/\[해녀 보물\] .* 발견/g) > before, `walk ok=${w.ok} d=${w.d.toFixed ? w.d.toFixed(1) : w.d}`);
    if (i === 4) res.haenyeo_mid = L.shot("e11_haenyeo_mid");
  }
  await L.sleep(3500);
  res.haenyeo_done = L.shot("e12_haenyeo_done");
  rec("haenyeo_all", /\[해녀 보물 완료\]/.test(log()));
} catch (e) { rec("haenyeo_error", false, String(e)); }
// 포토 스탬프 1 (시작 지점으로 돌아가 셔터: 비행으로 시선이 절경을 향함)
try { await fly(1, 6500); rec("photo_1", await photoStamp(1)); } catch (e) { rec("photo_1_error", false, String(e)); }

// ---- 2. 과수원: 감귤 + 스탬프
try {
  await fly(2, 6500);
  res.tangerine_start = L.shot("e20_tangerine_start");
  let p = await L.pose(g, inj);
  for (const { p: t, i } of nearestOrder(P.tangerine, [p.x, p.z])) {
    const before = count(/\[감귤 수확\]/g);
    const w = await L.walkTo(g, inj, t[0], t[2], 1.6, 30, false);
    for (let k = 0; k < 3 && count(/\[감귤 수확\]/g) === before; k++) { await inj.tap("f"); await L.sleep(500); }
    rec(`tangerine_${i + 1}`, count(/\[감귤 수확\]/g) > before, `walk ok=${w.ok}`);
    if (i === 5) res.tangerine_mid = L.shot("e21_tangerine_mid");
  }
  await L.sleep(3000);
  res.tangerine_done = L.shot("e22_tangerine_done");
  rec("tangerine_all", /감귤.*(완료|등불)|tangerineDone|12\/12/.test(log()));
  await fly(2, 6500); // 걸어 다닌 뒤라 절경 방향이 틀어졌으므로 빠른 이동으로 시선을 다시 맞춘다
  rec("photo_2", await photoStamp(2));
} catch (e) { rec("tangerine_error", false, String(e)); }

// ---- 3,4. 스탬프만
for (const r of [3, 4]) { try { await fly(r, 7500); rec("photo_" + r, await photoStamp(r)); } catch (e) { rec(`photo_${r}_error`, false, String(e)); } }

// ---- 5. 새별오름: 돌탑 + 스탬프
try {
  await fly(5, 7000);
  let p = await L.pose(g, inj);
  const w = await L.walkTo(g, inj, -236, 130, 3.0, 25, false);
  rec("altar_reach", w.ok, JSON.stringify(w));
  res.stone_start = L.shot("e30_stone_start");
  // 시작: F -> 들어올리기 -> swing
  const OMEGA = (lvl) => 1.5 + lvl * 0.32;
  const stoneLog = [];
  let level = 0, delta = 0.03, tries = 0;
  const lvlNow = () => { const m = [...log().matchAll(/\[소원 돌탑\] (\d)\/7 단 안착/g)].pop(); return m ? +m[1] : 0; };
  await inj.tap("f", 60); let t0 = performance.now(); await L.sleep(300);
  const deltas = [0.03, 0.0, 0.06, -0.02, 0.09, 0.015, 0.045];
  while (tries < 40 && !/\[소원 돌탑 완성\]/.test(log())) {
    level = lvlNow();
    const om = OMEGA(level);
    // 다음 중심 통과 시각: clock = kπ/ω, clock >= 1.0 (swing 진입 0.8s 이후 여유)
    let k = 1; while ((k * Math.PI) / om < 1.0) k++;
    const tPress = t0 + ((k * Math.PI) / om - deltas[tries % deltas.length]) * 1000;
    while (performance.now() < tPress - 15) await L.sleep(5);
    while (performance.now() < tPress) {}
    const before = log().length;
    await inj.tap("f", 50);
    tries++;
    await L.sleep(2600); // dropping 0.35 + (실패 시 wobble 1.4 + lift 0.8)
    const after = log().slice(before);
    const m = after.match(/\[소원 돌탑\] ([^\r\n]+)/);
    stoneLog.push({ level, k, delta: deltas[(tries - 1) % deltas.length], res: m?.[1] });
    if (/단 안착|완성/.test(after)) {
      // 성공: 다음 돌은 F 로 시작해야 한다
      if (/\[소원 돌탑 완성\]/.test(log())) break;
      await L.sleep(800); await inj.tap("f", 60); t0 = performance.now(); await L.sleep(300);
    } else {
      // 실패: 흔들림 후 자동 재들어올림. 재들어올림 시작 시각 = 실패 F + ~0.35 + 1.4 (clock 0 부터 재시작)
      t0 = performance.now() - 0; // 아래에서 보정
      await L.sleep(0);
      // wobble(1.4s) 끝나면 clock=0. 위 sleep(2600) 은 0.35+1.4 = 1.75 후 +0.85 경과이므로 clock ≈ 0.85
      t0 = performance.now() - 850;
    }
  }
  res.stone_log = stoneLog;
  res.stone_done = L.shot("e31_stone_done");
  rec("stone_all", /\[소원 돌탑 완성\]/.test(log()), `tries=${tries}`);
  await fly(5, 6500);
  rec("photo_5", await photoStamp(5));
} catch (e) { rec("stone_error", false, String(e)); }

// ---- 6. 백록담 스탬프 -> 피날레
try { await fly(6, 7500); rec("photo_6", await photoStamp(6)); } catch (e) { rec("photo_6_error", false, String(e)); }
await L.sleep(2500);
res.finale = L.shot("e90_finale");
rec("finale", /섬의 숨결\] 4종 미니게임을 모두 완료/.test(log()));
res.script_log = log().split(/\r?\n/).filter((l) => /\[yr_script\]/.test(l)).map((l) => l.replace(/^\[[^\]]+\] \[yunreal_player\] /, ""));
res.summary = L.summarizeLog(log());
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(L.OUT + "/e_result.json", JSON.stringify(res, null, 2));
console.log(JSON.stringify({ steps: res.steps.filter((s) => !s.ok), summary: res.summary }, null, 1));
