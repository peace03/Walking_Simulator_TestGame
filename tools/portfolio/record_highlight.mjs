// 포트폴리오 하이라이트 영상 + 지역별 스크린샷 자동 구동 (실창 Release 플레이어, tools/playtest/lib.mjs 재사용).
//   node tools/portfolio/record_highlight.mjs [--shots-only]
// 화면 녹화는 ffmpeg gdigrab 으로 게임 창 "클라이언트 영역"만 잘라 낸다(제목 표시줄·테두리 제외).
// 환경 변수: FFMPEG (ffmpeg.exe 경로), PORTFOLIO_OUT (결과 폴더, 저장소 밖 권장), PORTFOLIO_W/H (기본 1920x1080).
// 오디오: 이 PC 에는 루프백 캡처 장치가 없어 영상만 만든다(보고서 참고).
import fs from "node:fs";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";
import * as L from "../playtest/lib.mjs";

const OUTDIR = process.env.PORTFOLIO_OUT || "C:/project/game/portfolio_out";
const FFMPEG = process.env.FFMPEG || "C:/project/game/portfolio_out/tools/ffmpeg-master-latest-win64-gpl/bin/ffmpeg.exe";
const W = +(process.env.PORTFOLIO_W || 1920), H = +(process.env.PORTFOLIO_H || 1080);
const SHOTS = path.join(L.ROOT, "docs/portfolio/screenshots");
fs.mkdirSync(OUTDIR, { recursive: true }); fs.mkdirSync(SHOTS, { recursive: true });
const shotsOnly = process.argv.includes("--shots-only");
const REGIONS = ["hyeopjae", "orchard", "seongsan", "baengnokdam", "saebyeol", "jeju_tour"]; // 이름은 파일명용(아래 확정)
const scene = JSON.parse(fs.readFileSync(path.join(L.ROOT, "scenes/main.yun.scene.json"), "utf8").replace(/^\uFEFF/, ""));
const posOf = (prefix) => scene.entities.filter((en) => en.id.startsWith(prefix)).map((en) => en.components.Transform.position);
const P = { tangerine: posOf("tangerine_"), pearl: posOf("pearl_") };
const nearestOrder = (pts, from) => { const left = pts.map((p, i) => ({ p, i })), out = []; let cur = from; while (left.length) { left.sort((a, b) => Math.hypot(a.p[0] - cur[0], a.p[2] - cur[1]) - Math.hypot(b.p[0] - cur[0], b.p[2] - cur[1])); const n = left.shift(); out.push(n); cur = [n.p[0], n.p[2]]; } return out; };

const g = L.launch("portfolio", { validation: false, extra: ["--width", String(W), "--height", String(H)] });
const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(4000);
const info = JSON.parse(spawnSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", `${L.ENGINE}/scripts/bg_external.ps1`, "-Action", "win-info", "-Process", "yunreal_player", "-Title", "YunReal"], { encoding: "utf8" }).stdout);
const { x: OX, y: OY } = info.clientOrigin; console.log("client", info.clientOrigin, info.clientSize);
const grabArgs = ["-hide_banner", "-loglevel", "error", "-f", "gdigrab", "-draw_mouse", "0", "-offset_x", String(OX), "-offset_y", String(OY), "-video_size", `${info.clientSize.w}x${info.clientSize.h}`];
const png = (file) => spawnSync(FFMPEG, [...grabArgs, "-i", "desktop", "-frames:v", "1", "-y", file]);
const t0 = Date.now(); const stamp = (s) => console.log(`[${((Date.now() - t0) / 1000).toFixed(1)}s] ${s}`);
let rec = null;
const rawMp4 = path.join(OUTDIR, "raw_highlight.mp4");
if (!shotsOnly) {
  rec = spawn(FFMPEG, [...grabArgs, "-framerate", "30", "-i", "desktop", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-y", rawMp4], { stdio: ["pipe", "ignore", "pipe"] });
  rec.stderr.on("data", () => {}); await L.sleep(1500);
}
const clip0 = Date.now(); const marks = [];
const mark = (n) => { marks.push({ n, t: +((Date.now() - clip0) / 1000).toFixed(1) }); stamp(n); };
const count = (re) => [...L.readLog(g).matchAll(re)].length;
const shotRegion = async (i, name) => { png(path.join(SHOTS, `${i}_${name}_a.png`)); await inj.hold("e", 1100); await L.sleep(700); png(path.join(SHOTS, `${i}_${name}_b.png`)); };
const stampPhoto = async () => { await inj.tap("p"); await L.sleep(1300); await inj.tap("f"); await L.sleep(2200); await inj.tap("p"); await L.sleep(700); };
const NAMES = JSON.parse(process.env.REGION_NAMES || '["hyeopjae","orchard","seongsan","baengnokdam","saebyeol","jeju_tour"]');

// 1 협재 — 시작 장면, 시간대 전환, 해녀 보물
mark("region1 start"); await L.sleep(3500);
await shotRegion(1, NAMES[0]);
if (!shotsOnly) {
  await inj.tap("t"); await L.sleep(5500); mark("tod1");
  await inj.tap("t"); await L.sleep(5500); mark("tod2");
  await inj.tap("1"); await L.sleep(6500); // 시선 다시 맞추기
  mark("pearls");
  let p = await L.pose(g, inj);
  let n = 0;
  for (const { p: t } of nearestOrder(P.pearl, [p.x, p.z]).slice(0, 3)) {
    const before = count(/\[해녀 보물\] .* 발견/g);
    await L.walkTo(g, inj, t[0], t[2], 1.8, 20, true);
    for (let k = 0; k < 3 && count(/\[해녀 보물\] .* 발견/g) === before; k++) { await inj.tap("f"); await L.sleep(500); }
    n++; await L.sleep(1200);
  }
  mark("pearls done");
}
// 2~6 지역 이동
for (let r = 2; r <= 6; r++) {
  await inj.tap(String(r)); await L.sleep(r === 2 ? 7500 : 7000); mark(`region${r} arrive`);
  await shotRegion(r, NAMES[r - 1]);
  if (shotsOnly) continue;
  if (r === 2) { // 감귤 수확
    let p = await L.pose(g, inj);
    for (const { p: t } of nearestOrder(P.tangerine, [p.x, p.z]).slice(0, 3)) {
      const before = count(/\[감귤 수확\]/g);
      await L.walkTo(g, inj, t[0], t[2], 1.6, 20, false);
      for (let k = 0; k < 3 && count(/\[감귤 수확\]/g) === before; k++) { await inj.tap("f"); await L.sleep(500); }
      await L.sleep(800);
    }
    mark("tangerines done");
  }
  if (r === 5) { // 소원 돌탑 첫 돌
    await L.walkTo(g, inj, -236, 130, 3.0, 25, false);
    const om = 1.5; let tries = 0; const deltas = [0.03, 0.0, 0.06, -0.02];
    await inj.tap("f", 60); let t0b = performance.now(); await L.sleep(300);
    while (tries < 4 && !/\[소원 돌탑\] 1\/7 단 안착/.test(L.readLog(g))) {
      let k = 1; while ((k * Math.PI) / om < 1.0) k++;
      const tp = t0b + ((k * Math.PI) / om - deltas[tries]) * 1000;
      while (performance.now() < tp - 15) await L.sleep(5);
      while (performance.now() < tp) {}
      await inj.tap("f", 50); tries++; await L.sleep(2600);
      if (!/1\/7 단 안착/.test(L.readLog(g))) t0b = performance.now() - 850;
    }
    mark(`stone tries=${tries}`);
  }
  await stampPhoto(); mark(`region${r} photo`);
  if (r === 4) { await inj.tap("t"); await L.sleep(5500); mark("tod3"); }
}
if (!shotsOnly) {
  // 드론 투어 (마지막 지역)
  await inj.tap("g"); await L.sleep(14000); mark("tour");
  await inj.tap("g"); await L.sleep(8000); mark("landed");
  await inj.tap("t"); await L.sleep(5500); mark("tod4");
  rec.stdin.write("q\n"); await new Promise((r) => rec.on("close", r));
}
const summary = L.summarizeLog(L.readLog(g));
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(path.join(OUTDIR, "record_result.json"), JSON.stringify({ marks, summary, client: info.clientSize }, null, 1));
console.log(JSON.stringify({ marks, summary }, null, 1));
