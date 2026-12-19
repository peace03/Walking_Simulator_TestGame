import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { resolveEngineRoot } from "../engine_root.mjs";
import { playerEnv, resolvePlayer, resolveVulkanSdk } from "../vlm_director/engine.mjs";
// 실플레이 자동 구동 도구 (docs/playtest/REPORT.md). 엔진 루트는 tools/engine_root.mjs 규칙을 따른다.
export const ROOT = process.env.PLAYTEST_ROOT ? path.resolve(process.env.PLAYTEST_ROOT) : path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
export const OUT = process.env.PLAYTEST_OUT ? path.resolve(process.env.PLAYTEST_OUT) : path.join(ROOT, "out/playtest");
const HERE = path.dirname(fileURLToPath(import.meta.url));
fs.mkdirSync(OUT, { recursive: true });
export const ENGINE = resolveEngineRoot(ROOT).root;
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const BG = `${ENGINE}/scripts/bg_input.ps1`, EXT = `${ENGINE}/scripts/bg_external.ps1`;
const ps = (file, args) => spawnSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", file, ...args], { encoding: "utf8" });

export function launch(tag, { validation = true, extra = [], keepData = false } = {}) {
  const { exe, engineRoot } = resolvePlayer(ROOT);
  const data = path.join(OUT, tag + "_userdata");
  if (!keepData) fs.rmSync(data, { recursive: true, force: true });
  const logFile = path.join(OUT, tag + ".log");
  const log = fs.openSync(logFile, "w");
  const env = { ...playerEnv(resolveVulkanSdk()), YR_USER_DATA_DIR: data };
  const args = ["--project", ROOT, "--bg-input", ...(validation ? [] : ["--no-validation"]), ...extra];
  const child = spawn(exe, args, { cwd: engineRoot, env, stdio: ["ignore", log, log], windowsHide: false });
  process.env.PLAYTEST_PID = String(child.pid); // meter.ps1 이 이 프로세스의 오디오 세션을 잰다
  return { child, logFile, data, kill: () => { try { child.kill(); } catch {} }, exited: new Promise((r) => child.on("close", r)) };
}
export const readLog = (g) => fs.readFileSync(g.logFile, "utf8");
export async function waitLog(g, re, ms = 120000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { if (re.test(readLog(g))) return true; await sleep(500); }
  return false;
}
export function key(k, hold = 150, mods = []) {
  const r = ps(BG, ["-Action", "key", "-Process", "yunreal_player", "-Key", k, "-HoldMs", String(hold), ...(mods.length ? ["-Modifiers", mods.join(",")] : [])]);
  if (r.status) console.log("key fail", k, r.stdout, r.stderr);
}
export function keys(list, hold = 150) { for (const k of list) key(k, hold); }
export function drag(x, y, tx, ty) { ps(BG, ["-Action", "drag", "-Process", "yunreal_player", "-X", x, "-Y", y, "-ToX", tx, "-ToY", ty].map(String)); }
export function scroll(n) { ps(BG, ["-Action", "scroll", "-Process", "yunreal_player", "-X", "800", "-Y", "450", "-Notches", String(n)]); }
export function shot(name) {
  const out = path.join(OUT, name + ".png");
  const r = ps(EXT, ["-Action", "win-capture", "-Process", "yunreal_player", "-Title", "YunReal", "-Out", out]);
  return { out, info: r.stdout.trim().slice(-300), err: r.stderr.trim().slice(0, 200) };
}
export function summarizeLog(text) {
  const lines = text.split(/\r?\n/);
  const eng = lines.filter((l) => /^\[\d{4}-/.test(l));
  const vk = eng.filter((l) => /VUID|VK_ERROR|vkCreate\w* fail|\[error\]|\[critical\]/i.test(l));
  const mat = eng.filter((l) => /\[warning\]/.test(l) && /material|texture|albedo|mesh/i.test(l));
  const warn = eng.filter((l) => /\[warning\]/.test(l));
  return { vulkan_errors: vk.length, material_warnings: mat.length, other_warnings: warn.length - mat.length, warn_sample: warn.slice(0, 4), vk_sample: vk.slice(0, 5), mat_sample: mat.slice(0, 5), lines: lines.length };
}

const VK = { space: 0x20, shift: 0x10, esc: 0x1B, enter: 0x0D };
const vkOf = (k) => VK[k] ?? (k.length === 1 ? k.toUpperCase().charCodeAt(0) : 0);
export class Inj {
  constructor() {
    this.p = spawn("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(HERE, "inject.ps1")], { stdio: ["pipe", "pipe", "ignore"] });
    this.waiters = []; this.buf = "";
    this.p.stdout.setEncoding("utf8");
    this.p.stdout.on("data", (c) => { this.buf += c; let i; while ((i = this.buf.indexOf("\n")) >= 0) { const l = this.buf.slice(0, i).trim(); this.buf = this.buf.slice(i + 1); this.waiters.shift()?.(l); } });
    this.ready = new Promise((r) => this.waiters.push(r));
  }
  send(line) { return new Promise((r) => { this.waiters.push(r); this.p.stdin.write(line + "\n"); }); }
  down(k) { return this.send(`k ${vkOf(k)} 1`); }
  up(k) { return this.send(`k ${vkOf(k)} 0`); }
  async tap(k, hold = 120) { await this.down(k); await sleep(hold); await this.up(k); }
  async hold(ks, ms) { ks = [].concat(ks); for (const k of ks) await this.down(k); await sleep(ms); for (const k of ks) await this.up(k); }
  mouse(b, x, y) { return this.send(`m ${b} ${x} ${y}`); }
  close() { try { this.p.stdin.end(); this.p.kill(); } catch {} }
}
export function lastPose(g) {
  const m = [...readLog(g).matchAll(/\[pose\] (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)/g)].pop();
  return m ? { x: +m[1], y: +m[2], z: +m[3], yaw: +m[4], pitch: +m[5] } : null;
}
export async function pose(g, inj) {
  const before = [...readLog(g).matchAll(/\[pose\]/g)].length;
  await inj.tap("l", 80);
  for (let i = 0; i < 40; i++) { if ([...readLog(g).matchAll(/\[pose\]/g)].length > before) break; await sleep(50); }
  return lastPose(g);
}
export const yawTo = (dx, dz) => (Math.atan2(-dx, -dz) * 180) / Math.PI;
export const wrap = (a) => ((((a + 180) % 360) + 360) % 360) - 180;
/** 닫힌 고리 걷기: 목표 (x,z) 의 반경 r 안에 들 때까지. */
export async function walkTo(g, inj, tx, tz, r = 1.2, maxIter = 25, run = true) {
  for (let i = 0; i < maxIter; i++) {
    const p = await pose(g, inj);
    const dx = tx - p.x, dz = tz - p.z, d = Math.hypot(dx, dz);
    if (d <= r) return { ok: true, d, iter: i };
    const dyaw = wrap(yawTo(dx, dz) - p.yaw);
    if (Math.abs(dyaw) > 4) await inj.hold(dyaw > 0 ? "q" : "e", Math.min(2500, (Math.abs(dyaw) / 90) * 1000));
    const speed = run && d > 12 ? 11 : 4.2;
    const ms = Math.max(120, Math.min(3000, ((d - r * 0.6) / speed) * 1000));
    await inj.hold(run && d > 12 ? ["w", "shift"] : ["w"], ms);
    await sleep(150);
  }
  return { ok: false, d: -1, iter: maxIter };
}
