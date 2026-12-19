// 장시간 실행 소크: 투어(G) 자동 비행 + 가끔 걷기 입력을 주며 프로세스 메모리·핸들·스레드를 주기적으로 기록하고,
// 종료 여부·검증/디바이스 오류 로그를 확인한다. 사용: node tools/playtest/h_soak.mjs <분> [tag]
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import * as L from "./lib.mjs";
const minutes = Number(process.argv[2] ?? 15), tag = process.argv[3] ?? "h_soak";
const g = L.launch(tag); const inj = new L.Inj(); await inj.ready;
await L.waitLog(g, /시작:/, 180000); await L.sleep(5000);
const sample = () => {
  const r = spawnSync("powershell", ["-NoProfile", "-Command", `$p=Get-Process -Id ${g.child.pid} -ErrorAction SilentlyContinue; if($p){ '{0} {1} {2} {3}' -f [int]($p.WorkingSet64/1MB),[int]($p.PrivateMemorySize64/1MB),$p.HandleCount,$p.Threads.Count } else { 'DEAD' }`], { encoding: "utf8" });
  return r.stdout.trim();
};
const rows = []; const t0 = Date.now(); let alive = true; let i = 0;
await inj.tap("g"); // 투어 시작
while ((Date.now() - t0) / 60000 < minutes) {
  const s = sample(); const m = ((Date.now() - t0) / 60000).toFixed(1);
  rows.push({ min: +m, raw: s }); console.log(m, s);
  if (s === "DEAD") { alive = false; break; }
  if (++i % 6 === 0) { await inj.tap("g"); await L.sleep(1500); await inj.hold(["w"], 1500); await inj.tap("g"); } // 투어 <-> 걷기 전환
  await L.sleep(20000);
}
const log = L.readLog(g);
const errs = log.split(/\r?\n/).filter((l) => /VUID|VK_ERROR|DeviceLost|\[error\]|\[critical\]|exception|Exception/i.test(l));
const out = { minutes, alive, rows, errors: errs.slice(0, 10), error_count: errs.length, summary: L.summarizeLog(log) };
inj.close(); g.kill(); await g.exited;
fs.writeFileSync(path.join(L.OUT, tag + "_result.json"), JSON.stringify(out, null, 2));
console.log(JSON.stringify({ alive, error_count: errs.length, first: rows[0]?.raw, last: rows.at(-1)?.raw }));
