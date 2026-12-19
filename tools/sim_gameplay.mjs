// 미니게임 4종 + 워커/디렉터 헤드리스 로직 시뮬레이션 (+ 교차 리뷰 P1 결함 회귀 테스트).
// 씬의 ScriptComponent 들을 엔진과 같은 방식(스크립트별 esbuild 번들, 단일 전역 컨텍스트)으로 불러와
// 모의 ScriptContext 로 프레임을 돌리고, 입력 타임라인으로 감귤 12·진주 8·돌탑 7단·절경 6곳을 끝까지 진행한다.
// 사용법: node tools/sim_gameplay.mjs  (실패 시 exit 1)
import { createRequire } from "module";
import { mkdirSync, readFileSync } from "fs";
import { tmpdir } from "os";
import { join, resolve, dirname } from "path";
import { fileURLToPath, pathToFileURL } from "url";
import { engineFile } from "./engine_root.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const esbuild = createRequire(engineFile("sdk/ts/package.json"))("esbuild");
const scene = JSON.parse(readFileSync(join(ROOT, "scenes/main.yun.scene.json"), "utf8"));
const OUT = join(tmpdir(), "jeju_sim_bundles");
mkdirSync(OUT, { recursive: true });

let bundleSeq = 0;
/** 엔진처럼 스크립트마다 따로 번들해 새 모듈 인스턴스로 불러온다 (핫 리로드 = 다시 호출). */
async function loadModule(rel) {
    const outfile = join(OUT, `${rel.replace(/[\\/]/g, "_")}.${bundleSeq++}.mjs`);
    esbuild.buildSync({
        entryPoints: [join(ROOT, rel)], bundle: true, format: "esm", platform: "neutral",
        target: "es2020", outfile, alias: { "@yunreal/sdk": engineFile("sdk/ts/src/index.ts") }, logLevel: "error",
    });
    return import(pathToFileURL(outfile).href);
}

const terrain = await loadModule("scripts/jeju_terrain.ts");
const gameState = await loadModule("scripts/game_state.ts");
const modules = {};
for (const e of scene.entities) {
    const sc = e.components.ScriptComponent;
    if (sc && !modules[sc.module_path]) modules[sc.module_path] = await loadModule(sc.module_path);
}

// ---- 모의 물리: 씬의 mesh 콜라이더 glTF 삼각형 vs 플레이어 캡슐(구 4개 근사). 지형은 콜라이더가 없다 ----
const colEntity = scene.entities.find((e) => e.components.Collider);
const colPath = join(ROOT, "scenes", colEntity.components.MeshRenderer.mesh);
const col = JSON.parse(readFileSync(colPath, "utf8"));
const colBin = readFileSync(join(dirname(colPath), col.buffers[0].uri));
function accessor(i, width) {
    const a = col.accessors[i], off = col.bufferViews[a.bufferView].byteOffset;
    const Type = a.componentType === 5125 ? Uint32Array : Float32Array;
    return new Type(colBin.buffer.slice(colBin.byteOffset + off, colBin.byteOffset + off + a.count * width * 4));
}
const CELL = 4;
const buckets = new Map(); // "ix,iz" -> 삼각형 [ax,ay,az,bx,by,bz,cx,cy,cz]
const propNodes = []; // { name, t }
for (const node of col.nodes) {
    const mesh = col.meshes[node.mesh];
    const t = node.translation, s = node.scale ?? [1, 1, 1], [qx, qy, qz, qw] = node.rotation ?? [0, 0, 0, 1];
    propNodes.push({ name: mesh.name, t });
    for (const prim of mesh.primitives) {
        const pos = accessor(prim.attributes.POSITION, 3), idx = accessor(prim.indices, 1);
        const world = [];
        for (let v = 0; v < pos.length; v += 3) {
            const x = pos[v] * s[0], y = pos[v + 1] * s[1], z = pos[v + 2] * s[2];
            const cx = 2 * (qy * z - qz * y), cy = 2 * (qz * x - qx * z), cz = 2 * (qx * y - qy * x);
            world.push([x + qw * cx + qy * cz - qz * cy + t[0], y + qw * cy + qz * cx - qx * cz + t[1],
                z + qw * cz + qx * cy - qy * cx + t[2]]);
        }
        for (let k = 0; k < idx.length; k += 3) {
            const tri = [...world[idx[k]], ...world[idx[k + 1]], ...world[idx[k + 2]]];
            const xs = [tri[0], tri[3], tri[6]], zs = [tri[2], tri[5], tri[8]];
            for (let i = Math.floor((Math.min(...xs) - 0.5) / CELL); i <= Math.floor((Math.max(...xs) + 0.5) / CELL); i++) {
                for (let j = Math.floor((Math.min(...zs) - 0.5) / CELL); j <= Math.floor((Math.max(...zs) + 0.5) / CELL); j++) {
                    const key = `${i},${j}`;
                    if (!buckets.has(key)) buckets.set(key, []);
                    buckets.get(key).push(tri);
                }
            }
        }
    }
}
const trisAt = (x, z) => buckets.get(`${Math.floor(x / CELL)},${Math.floor(z / CELL)}`) ?? [];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
/** 점-삼각형 최단 거리 (Ericson, Real-Time Collision Detection 5.1.5). */
function triDist(p, q) {
    const a = [q[0], q[1], q[2]], b = [q[3], q[4], q[5]], c = [q[6], q[7], q[8]];
    const ab = sub(b, a), ac = sub(c, a), ap = sub(p, a);
    const at = (v, w) => Math.hypot(...[0, 1, 2].map((i) => p[i] - a[i] - ab[i] * v - ac[i] * w));
    const d1 = dot(ab, ap), d2 = dot(ac, ap);
    if (d1 <= 0 && d2 <= 0) return at(0, 0);
    const bp = sub(p, b), d3 = dot(ab, bp), d4 = dot(ac, bp);
    if (d3 >= 0 && d4 <= d3) return at(1, 0);
    const vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0) return at(d1 / (d1 - d3), 0);
    const cp = sub(p, c), d5 = dot(ab, cp), d6 = dot(ac, cp);
    if (d6 >= 0 && d5 <= d6) return at(0, 1);
    const vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) return at(0, d2 / (d2 - d6));
    const va = d3 * d6 - d5 * d4;
    if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {
        const w = (d4 - d3) / (d4 - d3 + (d5 - d6));
        return at(1 - w, w);
    }
    const den = 1 / (va + vb + vc);
    return at(vb * den, vc * den);
}
const capsule = scene.entities.find((e) => e.id === "player_body").components.CharacterController;
/** 발 높이 feet 의 캡슐이 (x, z) 에서 소품과 겹치는가. */
function overlaps(x, feet, z) {
    const r = capsule.radius, h = capsule.height - 2 * r;
    const centers = [0, 1 / 3, 2 / 3, 1].map((k) => [x, feet + r + h * k, z]);
    return trisAt(x, z).some((t) => centers.some((c) => triDist(c, t) < r - 1e-4));
}
/** 아래로 쏜 광선이 maxDist 안에서 소품에 맞는가. */
function rayDown([x, y, z], maxDist) {
    return trisAt(x, z).some((t) => {
        const [ax, ay, az, bx, by, bz, cx, cy, cz] = t;
        const den = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz);
        if (Math.abs(den) < 1e-9) return false;
        const u = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / den;
        const v = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / den;
        if (u < 0 || v < 0 || u + v > 1) return false;
        const d = y - (u * ay + v * by + (1 - u - v) * cy);
        return d >= 0 && d <= maxDist;
    });
}
const character = { enabled: true, input: null };
/** CharacterVirtual 근사: 막히면 한 축씩 시도해 미끄러진다. */
function physicsStep() {
    if (!character.enabled || !character.input) return;
    const p = transforms.get("player_body").position, [vx, , vz] = character.input;
    character.last = character.input;
    character.input = null;
    // 오목한 틈에 낀 상태: 밀어도 11cm 폭으로 왕복만 한다
    if (character.jam === "shake") { p[0] += (character.side = -(character.side ?? -1)) * 0.11; return; }
    // 둥근 면을 거의 정면에서 타는 상태: 의도의 5% 속도로만 미끄러진다
    if (character.jam === "creep") { p[0] += vx * DT * 0.05; p[2] += vz * DT * 0.05; return; }
    const free = (x, z) => !overlaps(x, p[1], z);
    const x = p[0] + vx * DT, z = p[2] + vz * DT;
    if (free(x, z)) [p[0], p[2]] = [x, z];
    else if (free(x, p[2])) p[0] = x;
    else if (free(p[0], z)) p[2] = z;
}

// ---- 모의 월드 ----
const keys = new Set();
/** 렌더 전용 카메라 효과(ECR-U03)·사용자 설정·HUD(ECR-U01) 기록 */
const feel = { offset: [0, 0, 0], fov: 55, fovMax: 55 };
const settings = new Map();
const ui = { trees: new Map(), toasts: [] };
/** 첫 PostProcessVolume (ECR-U06 포토 모드 DoF) */
const pp = { ...scene.entities.find((e) => e.components.PostProcessVolume).components.PostProcessVolume };
const logs = [];
const transforms = new Map(); // scene id -> Transform
scene.entities.forEach((e) => {
    const t = e.components.Transform ?? { position: [0, 0, 0], rotation_euler_deg: [0, 0, 0], scale: [1, 1, 1] };
    transforms.set(e.id, structuredClone(t));
});
const initial = new Map([...transforms].map(([k, v]) => [k, structuredClone(v)]));
const clone = (t) => structuredClone(t);
const finiteT = (t) => [...t.position, ...t.rotation_euler_deg, ...t.scale].every(Number.isFinite);

const scripted = scene.entities
    .filter((e) => e.components.ScriptComponent)
    .map((e, i) => {
        const sc = e.components.ScriptComponent;
        const props = JSON.parse(sc.props_json);
        const ctx = {
            entityId: 1000 + i,
            props,
            audio: { setParameter: () => {} },
            getTransform: () => clone(transforms.get(e.id)),
            isKeyDown: (k) => keys.has(k),
            getMouse: () => ({ x: 0, y: 0, buttons: 0, wheelX: 0, wheelY: 0 }),
            isMouseDown: () => false,
            getWheel: () => ({ x: 0, y: 0 }),
            findTransform: (id) => (transforms.has(id) ? clone(transforms.get(id)) : undefined),
            setTransform: (t) => {
                if (!finiteT(t)) throw new Error(`${e.id}: NaN/Inf transform`);
                transforms.set(e.id, clone(t));
            },
            getName: () => e.name ?? e.id,
            setCharacterEnabled: (v) => { character.enabled = v; },
            moveCharacter: (v) => { character.input = v; },
            raycast: (origin, dir, maxDist) => {
                if (dir[1] !== -1) return { hit: false }; // 모의 물리는 아래 방향만 지원 (포토 초점은 지형 높이로 찾음)
                return { hit: rayDown(origin, maxDist) };
            },
            log: (m) => logs.push(`[${e.id}] ${m}`),
            setCameraOffset: (o) => { feel.offset = o.position ?? [0, 0, 0]; },
            getPostProcess: () => ({ ...pp }),
            setPostProcess: (v) => (Object.assign(pp, v), true),
            captureScreenshot: () => false,
            setCameraFov: (f) => { feel.fov = f; feel.fovMax = Math.max(feel.fovMax, f); },
            settings: { get: (k, fb) => (settings.has(k) ? settings.get(k) : fb), set: (k, v) => (settings.set(k, v), true) },
            ui: {
                draw: (id, tree) => (ui.trees.set(id, tree), true),
                remove: (id) => ui.trees.delete(id),
                clear: () => ui.trees.clear(),
                toast: (t) => (ui.toasts.push(t), true),
            },
        };
        return { id: e.id, path: sc.module_path, mod: modules[sc.module_path], ctx, props };
    });

// 엔진은 unordered_map 순서로 호출하므로 순서에 의존하지 않는지 보려고 섞는다 (결정론적)
let seed = 7;
const rand = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
scripted.sort(() => rand() - 0.5);

const DT = 1 / 60;
let frame = 0;
for (const s of scripted) s.mod.onInit?.(s.ctx, s.props);
const camY = () => transforms.get("main_camera").position[1];
let maxCamStep = 0; // 프레임당 카메라 이동 최대값 (순간이동 감지)
function step(n = 1) {
    for (let k = 0; k < n; k++) {
        const before = transforms.get("main_camera").position.slice();
        for (const s of scripted) s.mod.onUpdate?.(s.ctx, DT, s.props);
        physicsStep();
        const after = transforms.get("main_camera").position;
        maxCamStep = Math.max(maxCamStep, Math.abs(after[1] - before[1]));
        frame++;
    }
}
function tap(key, hold = 2) {
    keys.add(key);
    step(hold);
    keys.delete(key);
    step(1);
}
const G = () => globalThis.__jejuGame;
const walker = () => [...globalThis.__jejuWalkerStates.values()][0];
function claimNearest(prefix) {
    const g = G();
    const ids = Object.keys(g.interactables).filter((id) => id.startsWith(prefix) && g.frame - g.interactables[id].frame <= 2);
    if (!ids.length) return null;
    g.claims[ids[0]] = ++g.interactSeq;
    return ids[0];
}
let checks = 0;
function assert(cond, msg) {
    if (!cond) {
        console.error("FAIL:", msg);
        console.error(logs.slice(-15).join("\n"));
        process.exit(1);
    }
    checks++;
    console.log("  ok -", msg);
}
const logCount = (re) => logs.filter((l) => re.test(l)).length;

/** 현재 카메라 화면(세로 FOV 55°, 16:9)의 광선 중 12m 안에서 지형에 막히는 비율. */
function nearOcclusion() {
    const c = G().cam;
    const yaw = (c.yaw * Math.PI) / 180, pitch = (c.pitch * Math.PI) / 180;
    const tv = Math.tan((27.5 * Math.PI) / 180), th = (tv * 16) / 9;
    let hit = 0;
    for (let i = 0; i < 32; i++) {
        for (let j = 0; j < 18; j++) {
            const u = (((i + 0.5) / 32) * 2 - 1) * th, v = (1 - ((j + 0.5) / 18) * 2) * tv;
            const dy = v * Math.cos(pitch) + Math.sin(pitch), fz = v * Math.sin(pitch) - Math.cos(pitch);
            const dx = u * Math.cos(yaw) + fz * Math.sin(yaw), dz = -u * Math.sin(yaw) + fz * Math.cos(yaw);
            const len = Math.hypot(dx, dy, dz);
            for (let t = 0.3; t < 12; t += 0.25) {
                const k = t / len;
                if (terrain.jejuHeight(c.pos[0] + dx * k, c.pos[2] + dz * k) > c.pos[1] + dy * k) {
                    hit++;
                    break;
                }
            }
        }
    }
    return hit / (32 * 18);
}
/** 카메라에서 (x, z) 지면까지 시선이 지형에 가리지 않는가. */
function groundVisible(x, z) {
    const p = G().cam.pos, y = terrain.jejuHeight(x, z) + 0.3;
    for (let k = 0.01; k < 0.98; k += 0.01) {
        if (terrain.jejuHeight(p[0] + (x - p[0]) * k, p[2] + (z - p[2]) * k) > p[1] + (y - p[1]) * k) return false;
    }
    return true;
}

console.log(`스크립트 엔티티 ${scripted.length}개, 모듈 ${Object.keys(modules).length}개 로드`);
step(30);

// 0) 배치 검증: 해저 진주 접지 / 등대 빔 낮 시간 숨김
console.log("[배치]");
for (let i = 1; i <= 8; i++) {
    const p = initial.get(`pearl_${i}`).position;
    assert(Math.abs(p[1] - (terrain.jejuHeight(p[0], p[2]) + 0.04)) < 0.01, `pearl_${i} 지면/해저면 접지 (y=${p[1].toFixed(2)})`);
}
assert(transforms.get("lighthouse_beam").scale[0] < 0.01, "등대 빔: 낮(황금빛 오후)에는 숨김");

// 1) 감귤 수확
console.log("[감귤]");
for (let i = 0; i < 12; i++) {
    assert(claimNearest("tangerine_") !== null, `감귤 ${i + 1} 상호작용 제공`);
    step(110);
}
assert(G().tangerine.harvested === 12 && G().flags.tangerineDone, "감귤 12/12 수확 + 완료 플래그");
step(120);
assert(transforms.get("orchard_lantern_light").position[1] > 10, "과수원 황금 등불 점등 위치로 상승");

// 2) 해녀 보물
console.log("[해녀]");
for (let i = 0; i < 8; i++) {
    assert(claimNearest("pearl_") !== null, `보물 ${i + 1} 상호작용 제공`);
    step(160);
}
assert(G().haenyeo.found === 8 && G().flags.haenyeoDone, "진주·소라 8/8 + 완료 플래그");
{
    // 테왁 = 부두 루트 + Ry(8°)·(0.7, 0.76, -6) -> 루트를 역산해 수집품이 데크(폭 ±1.5m) 안쪽에 놓였는지 확인
    const tw = transforms.get("tewak_buoy").position;
    const yaw = (8 * Math.PI) / 180, c = Math.cos(yaw), s = Math.sin(yaw);
    const root = [tw[0] - (0.7 * c + -6 * s), tw[1] - 0.76, tw[2] - (-0.7 * s + -6 * c)];
    for (let i = 1; i <= 8; i++) {
        const p = transforms.get(`pearl_${i}`).position;
        const dx = p[0] - root[0], dz = p[2] - root[2];
        const lx = dx * c - dz * s, lz = dx * s + dz * c;
        assert(Math.abs(lx) <= 1.45 && lz < 0 && lz > -46 && p[1] >= root[1] - 0.01 && p[1] - root[1] < 0.3,
            `pearl_${i} 부두 데크 위 안착 (로컬 x=${lx.toFixed(2)}, 데크 위 ${(p[1] - root[1]).toFixed(2)}m)`);
    }
}

// 3) 소원 돌탑: 일부러 한 번 실패(지면 낙하) + 입력 버퍼링 회귀 + 7단 성공
console.log("[돌탑]");
assert(claimNearest("stone_altar") !== null, "소원 제단 상호작용 제공");
step(60);
const altar = scripted.find((s) => s.id === "wish_stone_1").props;
const stonePos = (lv) => transforms.get(`wish_stone_${lv + 1}`).position;
const offsetOf = (lv) => Math.hypot(stonePos(lv)[0] - altar.altarX, stonePos(lv)[2] - altar.altarZ);
let guard = 0;
while (offsetOf(0) < 0.7 && guard++ < 600) step(1);
claimNearest("stone_altar");
step(21 + 84 - 4); // 낙하 + 흔들림·지면 낙하 연출 끝 무렵
{
    const p = stonePos(0);
    const gy = terrain.jejuHeight(p[0], p[2]);
    assert(Math.abs(p[1] - gy) < 0.45 && Math.hypot(p[0] - altar.altarX, p[2] - altar.altarZ) > 1.2,
        `실패한 돌이 제단 밖 실제 지면으로 떨어짐 (지면 위 ${(p[1] - gy).toFixed(2)}m)`);
}
step(20);
assert(G().stone.level === 0, "큰 오차 -> 같은 단 재시도");
for (let lv = 0; lv < 7; lv++) {
    if (lv > 0) assert(claimNearest("stone_altar") !== null, `${lv + 1}단 돌 들어올리기`);
    if (lv === 2) {
        // 회귀: 들어올리는 중 누른 F 가 swing 진입 첫 프레임에 소비되어 자동 실패하면 안 된다
        step(10);
        claimNearest("stone_altar");
        const fails = logCount(/돌이 흔들려 떨어집니다/);
        step(80);
        assert(logCount(/돌이 흔들려 떨어집니다/) === fails && G().stone.level === 2, "들어올리는 중 누른 F 는 폐기 (자동 실패 없음)");
    } else {
        step(70);
    }
    guard = 0;
    while (offsetOf(lv) > 0.08 && guard++ < 900) step(1);
    assert(claimNearest("stone_altar") !== null, `${lv + 1}단 내려놓기`);
    step(40);
    assert(G().stone.level === lv + 1, `${lv + 1}단 안착`);
}
assert(G().flags.stoneDone, "7단 돌탑 완성 플래그");
step(120);
assert(Math.abs(transforms.get("wish_flame").position[1] - G().rewardY.stoneDone) < 0.5, "황금 소원 불꽃이 돌탑 꼭대기에서 점화");

// 4) 포토 투어: 1~6 빠른 이동 -> 시선 판정 -> 셔터
console.log("[포토 투어]");
tap("p");
assert(G().photoMode, "포토 모드 ON");
for (let i = 0; i < 6; i++) {
    tap(String(i + 1));
    step(330);
    const r = G().regions[i];
    const c = G().cam.pos;
    assert(Math.hypot(c[0] - r.x, c[2] - r.z) < 1.5, `${i + 1}번 명소 도착 (${r.name})`);
    const vf = transforms.get("viewfinder").position;
    assert(Math.hypot(vf[0] - c[0], vf[1] - c[1], vf[2] - c[2]) < 1.0, "뷰파인더가 카메라 앞에 표시");
    if (i === 3) {
        // 회귀: 성산 도착 시야가 코앞 경사면에 가려지면 안 되고, 분화구 바닥이 내려다보여야 한다
        const near = nearOcclusion();
        assert(near < 0.1, `성산 도착 시야: 12m 안 지형 가림 ${(near * 100).toFixed(0)}% (< 10%)`);
        const [sx, sz] = terrain.SEONGSAN;
        assert([[0, 0], [10, 0], [-10, 0], [0, 10], [0, -10]].every(([ox, oz]) => groundVisible(sx + ox, sz + oz)),
            "성산 도착 시야: 분화구 바닥이 보임");
    }
    // 회귀: 하늘을 보고 / 등 뒤를 보고 찍으면 스탬프 실패
    const w = walker();
    const [yaw0, pitch0] = [w.yaw, w.pitch];
    w.pitch = 75;
    tap("f");
    step(3);
    assert(!G().beacons[i], `#${i + 1} 하늘을 보고 찍으면 실패`);
    w.pitch = 0;
    w.yaw = yaw0 + 180;
    tap("f");
    step(3);
    assert(!G().beacons[i], `#${i + 1} 등 뒤를 보고 찍으면 실패`);
    w.yaw = yaw0;
    w.pitch = pitch0;
    step(2);
    tap("f");
    step(5);
    assert(G().beacons[i], `봉수대 #${i + 1} 점화 (절경을 정면으로 촬영)`);
}
step(150);
for (let i = 0; i < 6; i++) {
    const b = scripted.find((s) => s.id === `beacon_flame_${i + 1}`);
    assert(Math.abs(transforms.get(b.id).position[1] - b.props.litY) < 0.2, `봉수대 불꽃 #${i + 1} 점등 높이`);
}
assert(G().flags.photoDone, "포토 투어 6/6 완료 플래그");
step(10);
assert(logs.some((l) => l.includes("[섬의 숨결]")), "디렉터 피날레 메시지");
tap("p");

// 5) 워커: 내리막 점프 / 투어 중 빠른 이동 / 투어 종료 하강
console.log("[워커]");
{
    // 한라산 남사면을 따라 남쪽으로 내려가며 점프
    const w = walker();
    w.yaw = 180; // 정면 = +Z(남쪽)
    w.pitch = 0;
    keys.add("w");
    let bobMax = 0;
    for (let k = 0; k < 30; k++) { step(1); bobMax = Math.max(bobMax, Math.abs(feel.offset[1])); }
    assert(bobMax > 0.005 && bobMax < 0.05, `걷기 헤드밥이 렌더 오프셋으로 들어감 (최대 ${(bobMax * 100).toFixed(1)}cm)`);
    const ground0 = terrain.walkableHeight(w.x, w.z) + 1.72;
    assert(terrain.walkableHeight(w.x, w.z + 4) < terrain.walkableHeight(w.x, w.z) - 0.5, "테스트 지점이 내리막");
    keys.add("space");
    step(2);
    keys.delete("space");
    step(12);
    const above = w.y - (terrain.walkableHeight(w.x, w.z) + 1.72);
    keys.delete("w");
    assert(above > 0.4, `내리막에서도 점프 가능 (지면 위 ${above.toFixed(2)}m, 출발 지면 ${ground0.toFixed(1)})`);
    feel.fovMax = 55;
    step(90);
    assert(feel.fovMax > 55.5 && Math.abs(feel.fov - 55) < 0.2, `착지 FOV 킥 후 기본 FOV 로 복귀 (최대 ${feel.fovMax.toFixed(1)}도)`);
    keys.add("w"); keys.add("shift");
    step(60);
    assert(feel.fov > 59, `달리기 FOV 증가 (${feel.fov.toFixed(1)}도)`);
    settings.set("camera.head_bob", false); settings.set("camera.fov_kick", false);
    step(60);
    assert(Math.abs(feel.offset[1]) < 0.002 && Math.abs(feel.fov - 55) < 0.01, "설정으로 헤드밥·FOV 킥 끄기");
    settings.clear();
    keys.delete("w"); keys.delete("shift");
    step(30);
}
tap("g");
step(400);
assert(G().touring, "가이드 드론 투어 동작");
{
    const w = walker();
    const alt = w.y - (terrain.walkableHeight(w.x, w.z) + 1.72);
    assert(alt > 15, `투어 비행 고도 (지면 위 ${alt.toFixed(1)}m)`);
    maxCamStep = 0;
    tap("1");
    step(10);
    assert(maxCamStep < 0.6, `투어 중 빠른 이동 시작: 순간 낙하 없음 (프레임당 최대 ${maxCamStep.toFixed(2)}m)`);
    step(310);
    assert(Math.abs(w.y - (terrain.walkableHeight(w.x, w.z) + 1.72)) < 0.05, "빠른 이동 후 지면 착지");
}
tap("g");
step(400);
{
    const w = walker();
    maxCamStep = 0;
    const startAlt = w.y - (terrain.walkableHeight(w.x, w.z) + 1.72);
    tap("g");
    assert(!G().touring, "투어 종료");
    let landed = -1;
    for (let k = 0; k < 900 && landed < 0; k++) {
        step(1);
        if (!w.descending) landed = k;
    }
    // 같은 고도 자유낙하는 sqrt(2h/g) 초. 하강은 그보다 충분히 느리고, 프레임당 이동은 9m/s 상한 이하
    const freeFall = Math.sqrt((2 * startAlt) / 9.81);
    assert(landed > 0 && landed * DT > freeFall * 1.3 && maxCamStep <= 9.0 * DT + 0.02,
        `투어 종료 시 자유낙하 없이 부드럽게 하강 (${startAlt.toFixed(0)}m 를 ${(landed * DT).toFixed(1)}s, 자유낙하 ${freeFall.toFixed(1)}s, 프레임당 최대 ${maxCamStep.toFixed(3)}m)`);
    step(30);
    assert(Math.abs(w.y - (terrain.walkableHeight(w.x, w.z) + 1.72)) < 0.05 && !w.descending, "하강 후 지면 착지");
}

// 6) 흐르는 하루 + 시간대(T) + 등대 빔
console.log("[시간대]");
{
    const tod = modules["scripts/time_of_day.ts"];
    const { sunAt, clockForHour, KEYS, DAY_LENGTH_SEC } = tod;
    // 순수 함수: 주기 전체를 1초 간격으로 훑어 연속성·밤 비율 확인
    let maxStep = 0, dark = 0, dead = 0, minElev = 90, prev = sunAt(0);
    for (let c = 1; c <= DAY_LENGTH_SEC; c++) {
        const s = sunAt(c);
        maxStep = Math.max(maxStep, Math.abs(s.elev - prev.elev), Math.abs(((s.bearing - prev.bearing + 540) % 360) - 180));
        if (s.elev < -1) dark++;
        if (s.elev < -2 && s.elev > -8) dead++;
        minElev = Math.min(minElev, s.elev);
        prev = s;
    }
    assert(maxStep <= 1.2, `태양은 초당 1.2° 이하로 연속 이동 (최대 ${maxStep.toFixed(2)}°/s, 주기 끝-처음 이음 포함)`);
    assert(dark / DAY_LENGTH_SEC >= 0.08 && dark / DAY_LENGTH_SEC <= 0.2 && minElev >= -12,
        `밤(태양 -1° 미만)은 주기의 8~20%, 최저 -12° (${((100 * dark) / DAY_LENGTH_SEC).toFixed(1)}%, ${minElev}°)`);
    assert(dead <= 30, `해·달 빛이 모두 약한 -2°~-8° 띠는 하루 30초 이하 (${dead}초)`);
    assert([0, 5.5, 8.5, 13, 18.25, 23].every((h) => Math.abs(((sunAt(clockForHour(h)).hour - h + 36) % 24) - 12) < 1e-6), "시각 <-> 주기 시각 왕복");
    assert(pp.min_ev === tod.NIGHT_MIN_EV, `밤 밝기: 자동 노출 측광 하한 min_ev = ${pp.min_ev}`);
    assert(sunAt(clockForHour(12.5)).dusk === 0 && sunAt(clockForHour(18.5)).dusk === 1 && sunAt(clockForHour(22)).dusk === 1, "dusk: 한낮 0, 블루아워·밤 1");

    const st = () => [...globalThis.__jejuTimeOfDayStates.values()][0];
    const sunRot = () => transforms.get("sun_main").rotation_euler_deg.slice();
    const rotDiff = (a, b) => Math.max(Math.abs(a[0] - b[0]), Math.abs(((a[1] - b[1] + 540) % 360) - 180));
    // 입력 없이 시간이 흐른다
    const r0 = sunRot(), c0 = st().clock;
    step(600);
    assert(Math.abs(st().clock - c0 - 10) < 0.01 && rotDiff(sunRot(), r0) > 0.01 && rotDiff(sunRot(), r0) < 5, "입력 없이 10초에 태양이 조금 움직임");
    // 포토 모드에서는 멈춘다
    tap("p");
    const r1 = sunRot(), c1 = st().clock;
    step(300);
    assert(st().clock === c1 && rotDiff(sunRot(), r1) < 1e-9, "포토 모드 중 시간 정지");
    tap("p");
    assert(!G().photoMode, "포토 모드 종료");
    // 자연 경과로 노을에 들어서면 알림 + 등대 빔
    st().clock = clockForHour(18.0) - 3;
    const ev = logs.length;
    step(600);
    assert(logs.slice(ev).some((m) => m.includes("[시간대] 제주 노을")) && transforms.get("lighthouse_beam").scale[0] > 0.5,
        "시간이 흘러 노을 도달: 알림 + 등대 빔 점등");
    // T: 다음 키로 건너뛰고 4초 보간 후 키 값에 도달
    const tapUntil = (name) => {
        for (let i = 0; i < KEYS.length; i++) {
            tap("t");
            step(300);
            if (KEYS[st().key].name === name) return true;
        }
        return false;
    };
    assert(tapUntil("상쾌한 아침") && transforms.get("lighthouse_beam").scale[0] < 0.01 && Math.abs(G().dusk) < 1e-6, "T -> 아침: 등대 빔 숨김");
    assert(tapUntil("해질녘 블루아워") && transforms.get("lighthouse_beam").scale[0] > 0.9 && -sunRot()[0] > 0,
        "T -> 블루아워: 빔 점등 + 태양은 아직 지평선 위");
    assert(tapUntil("달밤") && G().dusk === 1 && -sunRot()[0] < -11, "T -> 달밤: 태양 지평선 아래, 빔 유지");
    tapUntil("상쾌한 아침");
}

/** 엔진의 핫 리로드: 모든 모듈을 새 인스턴스로 불러와 onHotReload 호출. */
async function hotReload() {
    const reloaded = {};
    for (const p of Object.keys(modules)) reloaded[p] = await loadModule(p);
    for (const s of scripted) {
        s.mod = reloaded[s.path];
        s.mod.onHotReload?.(s.ctx, s.props);
    }
}

// 7) 핫 리로드: 모든 스크립트 모듈을 새 인스턴스로 다시 불러와 onHotReload -> 진행도·위치 보존
console.log("[핫 리로드]");
{
    const camBefore = transforms.get("main_camera").position.slice();
    const boatBefore = transforms.get("boat_1").position[1];
    const sunBefore = transforms.get("sun_main").rotation_euler_deg.slice();
    await hotReload();
    step(60);
    const cam = transforms.get("main_camera").position;
    assert(G().tangerine.harvested === 12 && !Object.keys(G().interactables).some((k) => k.startsWith("tangerine_")),
        "핫 리로드 후 감귤 재수확 없음 (12/12 유지)");
    assert(Math.abs(transforms.get("boat_1").position[1] - boatBefore) < 0.3, "핫 리로드 후 보트 침몰 없음");
    assert(Math.hypot(cam[0] - camBefore[0], cam[2] - camBefore[2]) < 1.0 && Math.abs(cam[1] - camBefore[1]) < 1.0,
        "핫 리로드 후 카메라 점프 없음");
    assert(G().stone.level === 7 && G().beacons.every(Boolean), "핫 리로드 후 돌탑·봉수대 진행도 유지");
    const sunAfter = transforms.get("sun_main").rotation_euler_deg;
    assert(Math.abs(sunAfter[0] - sunBefore[0]) < 1 && Math.abs(((sunAfter[1] - sunBefore[1] + 540) % 360) - 180) < 1, "핫 리로드 후 시각 보존(태양 점프 없음)");
}

// 8) game_state 버전 마이그레이션
console.log("[마이그레이션]");
{
    const cur = G();
    const old = { ...structuredClone(cur), version: 3 };
    delete old.dusk;
    globalThis.__jejuGame = old;
    const m = gameState.game();
    assert(m.version === 4 && m.tangerine.harvested === 12 && m.dusk === 0 && m.flags.stoneDone, "구버전(3) 상태 -> 진행도 보존 병합 마이그레이션");
    const future = { ...structuredClone(cur), version: 99, marker: 1 };
    globalThis.__jejuGame = future;
    assert(gameState.game() === future, "신버전(99) 상태는 구버전 모듈이 덮어쓰지 않음");
    globalThis.__jejuGame = cur;
}

// 9) 디렉터 지역 전환 히스테리시스 (과수원 <-> 새별오름 경계를 반복 왕복)
console.log("[디렉터]");
{
    const dir = scripted.find((s) => s.id === "jeju_director");
    const [a, b] = [G().regions[1], G().regions[4]];
    const mid = [(a.x + b.x) / 2, (a.z + b.z) / 2];
    const ux = (a.x - b.x) / Math.hypot(a.x - b.x, a.z - b.z), uz = (a.z - b.z) / Math.hypot(a.x - b.x, a.z - b.z);
    const g = G();
    const saved = g.cam.pos;
    g.cam.pos = [mid[0] + ux * 30, 20, mid[1] + uz * 30];
    dir.mod.onUpdate(dir.ctx, DT, dir.props);
    const before = logCount(/📍/);
    for (let k = 0; k < 40; k++) {
        const o = k % 2 ? 8 : -8;
        g.cam.pos = [mid[0] + ux * o, 20, mid[1] + uz * o];
        dir.mod.onUpdate(dir.ctx, DT, dir.props);
    }
    assert(logCount(/📍/) - before <= 1, `경계 ±8m 왕복 40회에 지역 안내 ${logCount(/📍/) - before}회 (반복 없음)`);
    g.cam.pos = saved;
}

// 10) 빠른 이동 중에는 지나가는 지역을 안내하지 않고, 걸어서 들어가면 안내한다
console.log("[빠른 이동 안내]");
{
    const arrivals = (from) => logs.slice(from).map((l) => l.match(/📍 (\d)\./)?.[1]).filter(Boolean).join(",");
    tap("1");
    step(330);
    for (const dest of [2, 4, 6, 1]) {
        const from = logs.length;
        tap(String(dest));
        step(330);
        assert(arrivals(from) === String(dest), `${dest}번 빠른 이동: 목적지 안내만 출력 (실제 [${arrivals(from)}])`);
    }
    // 비행 도중 G(투어)로 끊어도 지역 안내가 다시 동작한다
    tap("6");
    step(20);
    tap("g");
    tap("g");
    step(600);
    let from = logs.length;
    const w = walker();
    const r = G().regions[4];
    w.x = r.x;
    w.z = r.z;
    step(5);
    assert(arrivals(from) === "5", `비행 중단 후 걸어서 진입하면 안내 (실제 [${arrivals(from)}])`);

    /** 비행이 끝난 뒤 걸어서(순간 배치) 지역에 들어가면 안내가 나와야 한다 = 비행 상태가 남아 있지 않다. */
    const walkInto = (n, label) => {
        const mark = logs.length;
        const st = walker(), to = G().regions[n - 1];
        st.x = to.x;
        st.z = to.z;
        step(5);
        assert(G().flying === false && arrivals(mark) === String(n),
            `${label}: 이후 걸어서 진입하면 안내 (flying=${G().flying}, 실제 [${arrivals(mark)}])`);
    };
    const takeOff = (key) => {
        tap(key);
        step(20);
        assert(walker().flight !== null && G().flying === true, `${key}번 비행 중 상태 일치`);
    };

    // 연속 빠른 이동: 도착 전에 다음 목적지를 누르면 마지막 목적지만 안내
    tap("1");
    step(330);
    from = logs.length;
    for (const key of ["2", "6"]) takeOff(key);
    tap("4");
    step(330);
    assert(arrivals(from) === "4", `연속 빠른 이동: 마지막 목적지만 안내 (실제 [${arrivals(from)}])`);
    walkInto(5, "연속 빠른 이동");

    // 비행 중 핫 리로드: 비행이 이어지고 목적지만 안내
    from = logs.length;
    takeOff("1");
    await hotReload();
    assert(walker().flight !== null && G().flying === true, "비행 중 핫 리로드 직후 상태 일치");
    step(330);
    assert(arrivals(from) === "1", `비행 중 핫 리로드: 목적지 안내만 (실제 [${arrivals(from)}])`);
    walkInto(2, "비행 중 핫 리로드");

    // flying 필드가 없던 이전 코드의 상태에서 핫 리로드: walker 갱신 전에 director 가 먼저 돌아도 맞아야 한다
    takeOff("6");
    delete G().flying;
    await hotReload();
    assert(G().flying === true, `이전 코드 상태에서 핫 리로드하면 flying 복원 (실제 ${G().flying})`);
    step(330);

    // 비행 중 walker 가 제거되거나 상태 없이 다시 만들어지면 flying 이 남으면 안 된다
    const cam = scripted.find((s) => s.id === "main_camera");
    takeOff("1");
    cam.mod.onDestroy(cam.ctx);
    assert(G().flying === false, `비행 중 walker 제거: flying 해제 (실제 ${G().flying})`);
    cam.mod.onInit(cam.ctx, cam.props);
    step(5);
    walkInto(4, "비행 중 walker 제거");
    takeOff("1");
    globalThis.__jejuWalkerStates.clear();
    cam.mod.onHotReload(cam.ctx, cam.props);
    assert(G().flying === false, `비행 중 상태 유실 후 핫 리로드: flying 해제 (실제 ${G().flying})`);
    step(5);
    walkInto(5, "비행 중 상태 유실");
}

// 11) 소품 충돌
console.log("[충돌]");
{
    const eye = 1.72, lift = 0.25;
    const body = scene.entities.find((e) => e.id === "player_body").components.CharacterController;
    assert(colEntity.components.Collider.shape === "mesh" && colEntity.components.MeshRenderer.visible === false,
        "충돌 전용 mesh 콜라이더는 렌더에서 숨김");
    assert(body.gravity_factor === 0 && body.eye_height === 0, "캡슐 높이는 walker 가 정함 (중력 없음)");
    const kinds = new Set(propNodes.map((n) => n.name.replace(/_\d+$/, "")));
    assert(["house", "hareubang", "wall", "rock", "forest", "palm"].every((k) => kinds.has(k))
        && !["pier", "deck", "grass", "eulalia"].some((k) => kinds.has(k)), `충돌 소품 종류: ${[...kinds].join(", ")}`);
    const feetAt = (x, z) => terrain.walkableHeight(x, z) + lift;
    const blocked = (x, z) => overlaps(x, feetAt(x, z), z);
    const start = scene.entities.find((e) => e.id === "main_camera").components.Transform.position;

    /** (x, z) 에서 0.4m 격자로 25m 밖까지 걸어 나갈 수 있는가 = 갇히지 않고 바깥에서 올 수 있다. */
    const escapes = (x, z) => {
        if (blocked(x, z)) return false;
        const seen = new Set(["0,0"]), queue = [[0, 0]];
        while (queue.length) {
            const [i, j] = queue.pop();
            if (Math.hypot(i, j) * 0.4 > 25) return true;
            for (const [a, b] of [[i + 1, j], [i - 1, j], [i, j + 1], [i, j - 1]]) {
                const key = `${a},${b}`;
                if (seen.has(key)) continue;
                seen.add(key);
                if (!blocked(x + a * 0.4, z + b * 0.4)) queue.push([a, b]);
            }
        }
        return false;
    };
    assert(escapes(start[0], start[2]), "시작 지점이 열려 있음");
    for (const [i, r] of G().regions.entries()) assert(escapes(r.x, r.z), `${i + 1}번 명소 도착 지점에서 걸어 나갈 수 있음`);
    /** 대상의 상호작용 반경(눈 위치 기준 3D) 안에, 바깥과 이어진 설 자리가 있는가. */
    const reachable = (p, radius) => {
        for (let r = 0; r <= radius; r += 0.4) {
            for (let k = 0; k < 24; k++) {
                const x = p[0] + r * Math.cos((k * Math.PI) / 12), z = p[2] + r * Math.sin((k * Math.PI) / 12);
                const d = Math.hypot(x - p[0], terrain.walkableHeight(x, z) + eye - p[1], z - p[2]);
                if (d <= radius - 0.2 && escapes(x, z)) return true;
            }
        }
        return false;
    };
    const fruit = [...initial].filter(([id]) => id.startsWith("tangerine_"));
    assert(fruit.length === 12 && fruit.every(([, t]) => reachable(t.position, 3.2)), "감귤 12개 모두 걸어가서 딸 수 있음");
    for (let i = 1; i <= 8; i++) {
        assert(reachable(initial.get(`pearl_${i}`).position, 3.0), `pearl_${i} 걸어가서 주울 수 있음`);
    }
    assert(reachable([altar.altarX, altar.altarTop + 0.8, altar.altarZ], 5.0), "소원 제단 걸어가서 상호작용 가능");

    // 비탈에 묻힌 집은 지면이 벽보다 높다: 점프 높이에서도 둘레 어디서든 막혀야 지붕 속에 못 들어간다
    const open = propNodes.filter((n) => n.name.startsWith("house")).flatMap(({ t }) =>
        [...Array(16).keys()].filter((k) => {
            for (let d = 8; d >= 1.5; d -= 0.1) {
                if (overlaps(t[0] + d * Math.cos((k * Math.PI) / 8), t[1] + 4, t[2] + d * Math.sin((k * Math.PI) / 8))) return false;
            }
            return true;
        }));
    assert(open.length === 0, `집은 바닥 +4m 높이에서도 둘레가 막힘 (뚫린 방향 ${open.length}개)`);

    // 실제 워커로 걷기: 집·돌하르방을 향해 돌진해도 캡슐이 소품과 겹치지 않는다. 스크립트 호출 순서 양쪽 모두
    const w = () => walker();
    const place = (x, z, yaw) => {
        Object.assign(w(), { x, z, yaw, pitch: 0, y: terrain.walkableHeight(x, z) + eye, vy: 0, descending: false });
        step(3);
    };
    const walk = (held, frames) => {
        let hits = 0, maxStep = 0;
        held.forEach((k) => keys.add(k));
        for (let f = 0; f < frames; f++) {
            const [x, z] = [w().x, w().z];
            step(1);
            maxStep = Math.max(maxStep, Math.hypot(w().x - x, w().z - z));
            if (blocked(w().x, w().z)) hits++;
        }
        held.forEach((k) => keys.delete(k));
        step(3);
        return { hits, maxStep };
    };
    const bodyIndex = () => scripted.findIndex((s) => s.id === "player_body");
    for (const bodyFirst of [true, false]) {
        const [bs] = scripted.splice(bodyIndex(), 1);
        if (bodyFirst) scripted.unshift(bs);
        else scripted.push(bs);
        const order = bodyFirst ? "캡슐 먼저" : "워커 먼저";
        for (const name of ["house", "hareubang"]) {
            const t = propNodes.find((n) => n.name.startsWith(name)).t;
            // 소품 중심에서 가장 가까운 빈 자리(마당 안)에서 중심을 향해 달린다
            let from = null;
            for (let d = name === "house" ? 4.5 : 3; d <= 8 && !from; d += 0.25) {
                for (let k = 0; k < 16 && !from; k++) {
                    const a = (k * Math.PI) / 8;
                    const x = t[0] + d * Math.cos(a), z = t[2] + d * Math.sin(a);
                    if (!blocked(x, z)) from = [x, z];
                }
            }
            assert(from, `${name} 앞에 설 자리`);
            place(from[0], from[1], gameState.yawToward(t[0] - from[0], t[2] - from[1]));
            const r = walk(["w", "shift"], 180);
            const left = Math.hypot(w().x - t[0], w().z - t[2]);
            assert(r.hits === 0 && left > (name === "house" ? 1.5 : 0.5) && r.maxStep <= 11 * DT + 0.01,
                `${order}: ${name} 로 3초 돌진해도 속에 들어가지 않음 (겹침 ${r.hits}프레임, 중심까지 ${left.toFixed(1)}m)`);
        }
        // 재현 절차: 시작 지점에서 S 4s -> W -> Shift+W -> D
        place(start[0], start[2], -50);
        let hits = 0;
        for (const [held, n] of [[["s"], 240], [["w"], 240], [["w", "shift"], 120], [["d"], 180]]) hits += walk(held, n).hits;
        assert(hits === 0, `${order}: 재현 절차(S, W, Shift+W, D) 내내 소품과 겹치지 않음 (${hits}프레임)`);
        // 빈 곳에서는 걷기 속도가 그대로다
        place(start[0], start[2], -50);
        const [x0, z0] = [w().x, w().z];
        walk(["w"], 60);
        const dist = Math.hypot(w().x - x0, w().z - z0);
        assert(Math.abs(dist - 4.2) < 0.15, `${order}: 1초 걷기 거리 유지 (${dist.toFixed(2)}m)`);
    }

    // 빠른 이동 비행은 소품에 막히지 않는다
    tap("2");
    step(20);
    assert(character.enabled === false, "비행 중 캡슐 꺼짐");
    step(330);
    assert(Math.hypot(w().x - G().regions[1].x, w().z - G().regions[1].z) < 0.01 && character.enabled, "도착 후 캡슐 다시 켜짐");
    // 투어를 집 위에서 끝내면 빈 곳으로 비켜 내려앉는다
    const house = propNodes.find((n) => n.name.startsWith("house")).t;
    tap("g");
    step(5);
    Object.assign(w(), { x: house[0], z: house[2], y: terrain.walkableHeight(house[0], house[2]) + eye + 30 });
    G().touring = false;
    Object.assign(w(), { descending: true, vy: 0 });
    step(700);
    assert(!w().descending && !blocked(w().x, w().z),
        `집 위에서 하강: 빈 곳에 착지 (집 중심에서 ${Math.hypot(w().x - house[0], w().z - house[2]).toFixed(1)}m)`);
    // 틈에서 캡슐이 왕복해도 카메라는 떨지 않고, 느리게 미끄러지는 이동은 막지 않는다
    const camXZ = () => transforms.get("main_camera").position.filter((_, i) => i !== 1);
    const speed = () => Math.hypot(character.last[0], character.last[2]);
    place(start[0], start[2], -50);
    keys.add("w");
    character.jam = "shake";
    step(10);
    let moved = 0;
    for (let f = 0, at = camXZ(); f < 60; f++, at = camXZ()) {
        step(1);
        moved = Math.max(moved, Math.hypot(camXZ()[0] - at[0], camXZ()[1] - at[1]));
    }
    assert(moved < 0.005, `캡슐이 틈에서 왕복해도 카메라는 가만히 있음 (프레임당 최대 ${(moved * 100).toFixed(1)}cm)`);
    character.jam = "creep";
    const from = camXZ();
    step(240);
    const crept = Math.hypot(camXZ()[0] - from[0], camXZ()[1] - from[1]);
    assert(speed() > 4 && crept > 0.7, `느리게 미끄러지는 중에는 계속 밀고 카메라가 따라감 (${crept.toFixed(2)}m)`);
    keys.delete("w");
    character.jam = false;
    step(3);
}

console.log("[HUD]");
{
    const hud = JSON.stringify(ui.trees.get("hud") ?? {});
    assert(!G().photoMode && ui.trees.get("hud_compass")?.type === "compass" && hud.includes("감귤 12/12"), "HUD 트리: 나침반·진행도 표시 (ECR-U01)");
    const roots = ["hud", "hud_compass", "hud_help"].map((id) => ui.trees.get(id));
    assert(roots.every((t) => t && t.type !== "panel" && !t.size?.some((v) => v >= 1000)) && roots[2].anchor[1] === 1,
        "HUD 요소는 각자 화면에 붙는 루트 (UI 크기 125%·150% 에도 화면 기준 배치, D1)");
    assert(ui.toasts.some((t) => t.includes("섬의 숨결")), `announce 가 토스트로 표시됨 (${ui.toasts.length}건)`);
    tap("p");
    step(2);
    assert(!pp.dof_enabled, "포토 모드 DoF 는 기본 꺼짐");
    tap("p");
    step(2);
    settings.set("photo.dof", true);
    tap("p");
    step(60);
    assert(!ui.trees.has("hud"), "포토 모드에서 HUD 숨김");
    assert(pp.dof_enabled === true && pp.focus_distance_m >= 1 && pp.focus_distance_m <= 300,
        `설정 photo.dof 로 포토 모드 DoF 켜짐, 초점 ${pp.focus_distance_m.toFixed(1)}m (ECR-U06)`);
    tap("p");
    step(2);
    assert(ui.trees.has("hud"), "포토 모드 종료 후 HUD 복귀");
    assert(pp.dof_enabled === false, "포토 모드 종료 후 DoF 원래대로 꺼짐");
    settings.clear();
}

console.log("[설정 메뉴]");
{
    const before = walker().flight;
    tap("o");
    step(2);
    assert(G().settingsOpen === true && ui.trees.has("settings"), "O 로 설정 메뉴 열림 (ECR-U08)");
    tap("1");
    tap("4");
    step(5);
    assert(settings.get("camera.head_bob") === false && settings.get("accessibility.color_filter") === "protanopia",
        "숫자 키로 설정 변경 (헤드밥 끔, 색각 보정 적색약)");
    assert(walker().flight === before && !G().flying, "메뉴가 열려 있으면 숫자 키 빠른 이동 안 함");
    assert(JSON.stringify(ui.trees.get("settings")).includes("적색약"), "메뉴에 바뀐 값 표시");
    tap("o");
    step(2);
    assert(!G().settingsOpen && !ui.trees.has("settings"), "O 로 설정 메뉴 닫힘");
    settings.clear();
    // D2: FPS 를 한 바퀴(60 -> 30 -> 제한 없음) 돌리면 vsync 도 기본(켬)으로 돌아온다
    tap("o");
    tap("7");
    assert(settings.get("video.max_fps") === 60 && settings.get("video.vsync") === false, "FPS 60: vsync 끔");
    tap("7");
    tap("7");
    assert(settings.get("video.max_fps") === 0 && settings.get("video.vsync") === true, "FPS 제한 없음으로 돌아오면 vsync 다시 켬 (D2)");
    // D3: 메뉴가 열린 채 디렉터가 소멸하면 settingsOpen·UI 정리
    assert(G().settingsOpen === true, "메뉴 열린 상태");
    const dir = scripted.find((x) => x.path === "scripts/jeju_director.ts");
    dir.mod.onDestroy(dir.ctx);
    assert(!G().settingsOpen && !ui.trees.has("settings") && !ui.trees.has("hud"), "디렉터 소멸 시 settingsOpen·메뉴·HUD 정리 (D3)");
    settings.clear();
}

for (const [id, t] of transforms) if (!finiteT(t)) assert(false, `${id} transform 유한`);

console.log(`\n시뮬레이션 통과: 검사 ${checks}건, ${frame} 프레임 (${(frame * DT).toFixed(0)}s), 로그 ${logs.length}줄`);
console.log(logs.filter((l) => /완료|완성|섬의 숨결\]/.test(l)).join("\n"));
