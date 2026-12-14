// 1인칭 워커 카메라: 지형을 따라 걷기·달리기·점프, 시선 회전, 빠른 이동(1~6), 가이드 드론 투어(G),
// 포토 모드(P/C) + 망원 줌(휠), 상호작용(F/좌클릭) 라우팅, 시간대 전환(T).
import type { ScriptContext, Transform, Vec3 } from "@yunreal/sdk";
import { FovKick, HeadBob, loadCameraFeelOptions } from "@yunreal/sdk";
import { walkableHeight } from "./jeju_terrain";
import {
    Region, announce, clamp, finite, forwardFromYawPitch, game, lerp, persistentStates, safeDt, safeTransform, yawToward,
} from "./game_state";

interface WalkerProps {
    eyeHeight?: number;
    walkSpeed?: number;
    runSpeed?: number;
    turnSpeed?: number;
    regions?: Region[];
    tour?: [number, number][];
}

interface WalkerState {
    x: number;
    y: number;
    z: number;
    vy: number;
    /** 지면에 붙어 있는지 (내리막에서도 점프 가능) */
    grounded: boolean;
    /** 마지막으로 충돌 캡슐에 맞춘 위치. x,z 가 이것과 다르면 순간이동(도착·하강·핫 리로드)으로 본다 */
    sync?: [number, number] | null;
    /** 걷기 중 화면에 쓰는 수평 위치. 캡슐이 VIEW_SLACK 넘게 벗어나야 따라간다 */
    view?: [number, number] | null;
    /** 투어 종료 후 공중에서 지면으로 부드럽게 하강 중 */
    descending: boolean;
    yaw: number;
    pitch: number;
    /** ECR-U03 게임필: 걷기 헤드밥(렌더 전용 오프셋), 달리기·착지 FOV 킥 */
    headBob: HeadBob;
    fovKick: FovKick;
    /** ECR-U06 포토 모드 피사계 심도: 켜기 전 DoF 설정(복원용)과 현재 초점 거리 */
    dofSaved: { dof_enabled: boolean; focus_distance_m: number; aperture_f_stop: number } | null;
    focus: number;
    keys: Record<string, boolean>;
    mouseX: number;
    mouseY: number;
    mouseDown: boolean;
    dragPixels: number;
    tourS: number;
    tourBlend: number;
    zoom: number;
    /** fromY: 출발 시점의 (현재 고도 - 지면 눈높이). 0 으로 보간해 투어 고도에서의 순간 낙하를 없앤다. */
    flight: { fromX: number; fromZ: number; fromY: number; toX: number; toZ: number; yaw: number; pitch: number; t: number } | null;
    cfg: Required<Omit<WalkerProps, "regions" | "tour">>;
    tour: [number, number][];
}

// 핫 리로드 때 모듈이 새로 평가돼도 카메라 위치가 튀지 않도록 상태를 globalThis 에 둔다.
const states = persistentStates<WalkerState>("__jejuWalkerStates");
const BOUNDS = { x0: -880, x1: 780, z0: -500, z1: 500 };
/** 씬의 충돌 캡슐 엔티티 id, 발밑 여유(m). 생성기의 BODY_LIFT 와 같아야 한다. */
const BODY_ID = "player_body";
const BODY_LIFT = 0.25;
/**
 * 오목한 틈(돌담·집 모서리)에 대고 밀면 물리의 접촉 해소가 순환해 캡슐이 최대 11cm 폭으로 왕복한다.
 * 밀기를 멈추면 둥근 면을 타고 도는 느린 이동까지 막히므로, 물리는 두고 카메라에만 이만큼 여유를 준다.
 */
const VIEW_SLACK = 0.06;
/** 포토 모드 조리개(약하게 흐리는 f/8). */
const PHOTO_F_STOP = 8;

/** 시선 방향으로 처음 닿는 지형·소품까지 거리(m). 지형은 콜라이더가 없어 높이 함수로 따로 찾는다. */
function focusDistance(ctx: ScriptContext<WalkerProps>, pos: Vec3, fwd: Vec3): number {
    let d = 300;
    for (let t = 1; t < 300; t += t < 20 ? 0.5 : 2) {
        if (pos[1] + fwd[1] * t < walkableHeight(pos[0] + fwd[0] * t, pos[2] + fwd[2] * t)) { d = t; break; }
    }
    const hit = ctx.raycast(pos, fwd, d);
    return clamp(hit.hit ? finite(hit.distance, d) : d, 1, 300);
}

/** 포토 모드에 들어가면 DoF 를 켜고, 나오면 원래 값으로 되돌린다. */
function setPhotoDof(ctx: ScriptContext<WalkerProps>, st: WalkerState, on: boolean): void {
    if (on && !st.dofSaved) {
        const pp = ctx.getPostProcess();
        if (!pp) return;
        st.dofSaved = { dof_enabled: pp.dof_enabled ?? false, focus_distance_m: pp.focus_distance_m ?? 10, aperture_f_stop: pp.aperture_f_stop ?? 2.8 };
        ctx.setPostProcess({ dof_enabled: true, focus_distance_m: st.focus, aperture_f_stop: PHOTO_F_STOP });
    } else if (!on && st.dofSaved) {
        ctx.setPostProcess(st.dofSaved);
        st.dofSaved = null;
    }
}

/** 생성기의 Camera.fov_deg 와 같아야 한다. */
const BASE_FOV = 55;
const EDGE_KEYS = ["f", "p", "c", "g", "t", "space", "1", "2", "3", "4", "5", "6"];

function readCfg(props: WalkerProps | undefined): WalkerState["cfg"] {
    const p = props ?? {};
    return {
        eyeHeight: clamp(finite(p.eyeHeight, 1.72), 0.5, 5),
        walkSpeed: clamp(finite(p.walkSpeed, 4.2), 0.5, 30),
        runSpeed: clamp(finite(p.runSpeed, 11), 1, 80),
        turnSpeed: clamp(finite(p.turnSpeed, 90), 10, 360),
    };
}

function init(ctx: ScriptContext<WalkerProps>, props: WalkerProps | undefined): WalkerState {
    const t = ctx.getTransform();
    const cfg = readCfg(props);
    const g = game();
    if (Array.isArray(props?.regions)) g.regions = props!.regions!.filter((r) => Number.isFinite(r.x));
    const x = finite(t.position[0], -478);
    const z = finite(t.position[2], 178);
    const st: WalkerState = {
        x, z,
        y: walkableHeight(x, z) + cfg.eyeHeight,
        vy: 0,
        grounded: true,
        descending: false,
        pitch: finite(t.rotation_euler_deg[0], 0),
        yaw: finite(t.rotation_euler_deg[1], 0),
        headBob: new HeadBob(),
        fovKick: new FovKick(BASE_FOV, { maxKickDeg: 12, halfLife: 0.12 }),
        dofSaved: null,
        focus: 30,
        keys: {},
        mouseX: 0,
        mouseY: 0,
        mouseDown: false,
        dragPixels: 0,
        tourS: 0,
        tourBlend: 0,
        zoom: 0,
        flight: null,
        cfg,
        tour: Array.isArray(props?.tour) ? props!.tour!.filter((p) => Number.isFinite(p[0]) && Number.isFinite(p[1])) : [],
    };
    states.set(ctx.entityId, st);
    g.flying = false; // 새 상태에는 비행이 없다 (이전 비행 표시가 남으면 지역 안내가 막힌다)
    return st;
}

function pressed(ctx: ScriptContext<WalkerProps>, st: WalkerState, key: string): boolean {
    const down = ctx.isKeyDown(key);
    const was = st.keys[key] === true;
    st.keys[key] = down;
    return down && !was;
}

function shiftDown(ctx: ScriptContext<WalkerProps>): boolean {
    return ctx.isKeyDown("shift") || ctx.isKeyDown("left shift") || ctx.isKeyDown("right shift");
}

/** Catmull-Rom 투어 경로 위치. */
function tourPoint(path: [number, number][], s: number): [number, number] {
    const n = path.length;
    const i = Math.floor(s);
    const t = s - i;
    const p = (k: number) => path[((i + k) % n + n) % n];
    const [p0, p1, p2, p3] = [p(-1), p(0), p(1), p(2)];
    const cr = (a: number, b: number, c: number, d: number) =>
        0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (-a + 3 * b - 3 * c + d) * t * t * t);
    return [cr(p0[0], p1[0], p2[0], p3[0]), cr(p0[1], p1[1], p2[1], p3[1])];
}

function startFlight(ctx: ScriptContext<WalkerProps>, st: WalkerState, idx: number): void {
    const r = game().regions[idx];
    if (!r) return;
    const yaw = yawToward(r.lookX - r.x, r.lookZ - r.z);
    const eye = walkableHeight(r.x, r.z) + st.cfg.eyeHeight;
    const target = walkableHeight(r.lookX, r.lookZ) + 2;
    const pitch = clamp((Math.atan2(target - eye, Math.hypot(r.lookX - r.x, r.lookZ - r.z)) * 180) / Math.PI, -35, 25);
    const fromY = st.y - (walkableHeight(st.x, st.z) + st.cfg.eyeHeight);
    st.flight = { fromX: st.x, fromZ: st.z, fromY: finite(fromY, 0), toX: r.x, toZ: r.z, yaw, pitch, t: 0 };
    st.descending = false;
    st.tourBlend = 0;
    game().touring = false;
    announce(ctx, `[빠른 이동] ${idx + 1}. ${r.name} (으)로 이동합니다`);
}

/** (x, z) 에 서면 소품 속인가. 지형은 콜라이더가 없으므로 위에서 쏜 광선에 맞는 것은 모두 소품이다. */
function propAt(ctx: ScriptContext<WalkerProps>, x: number, z: number): boolean {
    const top = walkableHeight(x, z) + 60;
    return [[0, 0], [0.45, 0], [-0.45, 0], [0, 0.45], [0, -0.45]]
        .some(([ox, oz]) => ctx.raycast([x + ox, top, z + oz], [0, -1, 0], 60 - BODY_LIFT).hit);
}

/** 투어 종료 하강 지점이 소품 위면 가장 가까운 빈 곳 (24m 안에 없으면 null). */
function clearSpot(ctx: ScriptContext<WalkerProps>, x: number, z: number): [number, number] | null {
    for (let r = 1.5; r <= 24; r += 1.5) {
        for (let k = 0; k < 8; k++) {
            const px = x + r * Math.cos((k * Math.PI) / 4), pz = z + r * Math.sin((k * Math.PI) / 4);
            if (!propAt(ctx, px, pz)) return [px, pz];
        }
    }
    return null;
}

function routeInteract(ctx: ScriptContext<WalkerProps>, pos: Vec3): void {
    const g = game();
    g.interactSeq++;
    let best: string | null = null;
    let bestD = Infinity;
    for (const id in g.interactables) {
        const it = g.interactables[id];
        if (g.frame - it.frame > 2) continue;
        const d = Math.hypot(it.pos[0] - pos[0], it.pos[1] - pos[1], it.pos[2] - pos[2]);
        if (d <= it.radius && d < bestD) {
            best = id;
            bestD = d;
        }
    }
    if (best) {
        g.claims[best] = g.interactSeq;
    } else {
        ctx.log("[F] 주변에 상호작용할 대상이 없습니다 (감귤·진주·소원 제단 근처에서 눌러 보세요)");
    }
}

export function onInit(ctx: ScriptContext<WalkerProps>, props: WalkerProps): void {
    const st = init(ctx, props);
    const g = game();
    g.cam.pos = [st.x, st.y, st.z];
    g.cam.yaw = st.yaw;
    g.cam.pitch = st.pitch;
    ctx.log(`JEJU OLLE 워커 준비: (${st.x.toFixed(1)}, ${st.y.toFixed(2)}, ${st.z.toFixed(1)}) yaw=${st.yaw.toFixed(1)}`
        + ` | WASD 이동, Shift 달리기, Space 점프, 드래그/QE/RV 시선, F 상호작용, P 포토, 1~6 이동, G 투어, T 시간대`);
}

export function onUpdate(ctx: ScriptContext<WalkerProps>, dtRaw: number, props: WalkerProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    const g = game();
    g.frame++;
    g.time += dt;
    const cfg = st.cfg;
    const prevX = st.x, prevY = st.y, prevZ = st.z, prevYaw = st.yaw, prevPitch = st.pitch;
    const wasGrounded = st.grounded, prevVy = st.vy;

    // ---- 토글 / 단발 키 ----
    // 두 키의 엣지 상태를 모두 갱신한다 (|| 단락 평가로 c 의 이전 상태가 갱신되지 않던 버그 수정)
    const pPress = pressed(ctx, st, "p");
    const cPress = pressed(ctx, st, "c");
    if (pPress || cPress) {
        g.photoMode = !g.photoMode;
        st.zoom = 0;
        announce(ctx, g.photoMode ? "[포토 모드] 뷰파인더 ON — 휠: 망원 줌, F: 셔터(사진 저장)" : "[포토 모드] OFF");
        // 잎·소품 다수는 콜라이더가 없어 초점이 뒤 지면에 맞으면 가까운 피사체가 흐려진다. 그래서 기본 꺼짐, 설정으로 켠다.
        setPhotoDof(ctx, st, g.photoMode && ctx.settings.get<boolean>("photo.dof", false) === true);
    }
    if (pressed(ctx, st, "g")) {
        g.touring = !g.touring;
        st.flight = null;
        st.descending = !g.touring; // 투어 종료: 자유낙하 대신 현재 위치의 지면으로 부드럽게 하강
        st.vy = 0;
        if (g.touring && st.tour.length >= 4) {
            let best = 0, bd = Infinity;
            st.tour.forEach((p, i) => {
                const d = Math.hypot(p[0] - st.x, p[1] - st.z);
                if (d < bd) { bd = d; best = i; }
            });
            st.tourS = best;
        }
        announce(ctx, g.touring ? "[가이드 드론 투어] 제주 전역 비행을 시작합니다 (G: 종료)" : "[가이드 드론 투어] 종료");
    }
    if (pressed(ctx, st, "t")) {
        g.todSeq++;
    }
    for (let i = 0; i < 6; i++) {
        if (pressed(ctx, st, String(i + 1)) && !g.settingsOpen) startFlight(ctx, st, i);
    }
    const fPress = pressed(ctx, st, "f");
    // 실플레이 검증용 위치 보고(L): 자동 구동 스크립트(docs/playtest)가 닫힌 고리로 걸을 때 읽는다.
    if (pressed(ctx, st, "l")) ctx.log(`[pose] ${st.x.toFixed(2)} ${st.y.toFixed(2)} ${st.z.toFixed(2)} ${st.yaw.toFixed(1)} ${st.pitch.toFixed(1)}`);

    // ---- 마우스: 드래그 시선 회전, 짧은 좌클릭 = 상호작용, 휠 = 줌 ----
    const m = ctx.getMouse();
    const mx = finite(m.x, 0), my = finite(m.y, 0);
    const anyDown = (m.buttons & 3) !== 0;
    let click = false;
    if (anyDown && st.mouseDown) {
        const dx = mx - st.mouseX, dy = my - st.mouseY;
        st.dragPixels += Math.abs(dx) + Math.abs(dy);
        st.yaw -= dx * 0.16;
        st.pitch = clamp(st.pitch - dy * 0.12, -80, 80);
    } else if (anyDown && !st.mouseDown) {
        st.dragPixels = 0;
    } else if (!anyDown && st.mouseDown && st.dragPixels < 6) {
        click = true;
    }
    st.mouseDown = anyDown;
    st.mouseX = mx;
    st.mouseY = my;
    // 휠 줌(시선 방향 돌리)은 포토 모드 전용이다. 걷기 중에는 카메라 = 플레이어 위치이므로
    // 상호작용 거리 판정 기준이 화면과 항상 일치한다.
    const wheel = finite(m.wheelY, 0);
    if (!g.photoMode) st.zoom = 0;
    else if (wheel !== 0) st.zoom = clamp(st.zoom + wheel * 4, 0, 45);

    // ---- 키보드 시선 ----
    const turn = cfg.turnSpeed * dt;
    if (ctx.isKeyDown("q")) st.yaw += turn;
    if (ctx.isKeyDown("e")) st.yaw -= turn;
    if (ctx.isKeyDown("r")) st.pitch = clamp(st.pitch + turn * 0.6, -80, 80);
    if (ctx.isKeyDown("v")) st.pitch = clamp(st.pitch - turn * 0.6, -80, 80);

    let mode = "walk";
    g.body = null; // 걷기에서만 다시 채운다
    if (st.flight || g.touring) st.sync = null;
    if (st.flight) {
        // ---- 빠른 이동: 하늘로 솟았다가 내려앉는 비행 ----
        const f = st.flight;
        const dist = Math.hypot(f.toX - f.fromX, f.toZ - f.fromZ);
        f.t = Math.min(1, f.t + dt / clamp(dist / 160, 1.2, 4.5));
        const s = f.t * f.t * (3 - 2 * f.t);
        st.x = lerp(f.fromX, f.toX, s);
        st.z = lerp(f.fromZ, f.toZ, s);
        const ground = walkableHeight(st.x, st.z) + cfg.eyeHeight;
        st.y = ground + lerp(f.fromY, 0, s) + Math.sin(Math.PI * s) * clamp(dist * 0.18, 8, 120);
        st.yaw = lerp(st.yaw, f.yaw + Math.round((st.yaw - f.yaw) / 360) * 360, clamp(dt * 3, 0, 1));
        st.pitch = lerp(st.pitch, f.t < 0.85 ? -18 : f.pitch, clamp(dt * 3, 0, 1));
        st.vy = 0;
        if (f.t >= 1) {
            st.yaw = f.yaw;
            st.pitch = f.pitch;
            st.flight = null;
            st.grounded = true;
        }
        mode = "flight";
    } else if (g.touring && st.tour.length >= 4) {
        // ---- 가이드 드론 투어 ----
        st.tourBlend = Math.min(1, st.tourBlend + dt * 0.4);
        const speed = 24;
        const [ax, az] = tourPoint(st.tour, st.tourS);
        const [bx, bz] = tourPoint(st.tour, st.tourS + 0.05);
        const segLen = Math.max(Math.hypot(bx - ax, bz - az) / 0.05, 1);
        st.tourS = (st.tourS + (speed * dt) / segLen) % st.tour.length;
        const [px, pz] = tourPoint(st.tour, st.tourS);
        const [lx, lz] = tourPoint(st.tour, st.tourS + 0.6);
        let alt = 0;
        for (let k = 0; k <= 4; k++) {
            const [sx, sz] = tourPoint(st.tour, st.tourS + k * 0.15);
            alt = Math.max(alt, walkableHeight(sx, sz));
        }
        const targetY = alt + 30;
        const b = st.tourBlend * dt * 2;
        st.x = lerp(st.x, px, clamp(b, 0, 1));
        st.z = lerp(st.z, pz, clamp(b, 0, 1));
        st.y = lerp(st.y, targetY, clamp(dt * 1.2, 0, 1));
        const wantYaw = yawToward(lx - px, lz - pz);
        st.yaw = lerp(st.yaw, wantYaw + Math.round((st.yaw - wantYaw) / 360) * 360, clamp(dt * 1.5, 0, 1));
        st.pitch = lerp(st.pitch, -14, clamp(dt, 0, 1));
        mode = "tour";
    } else {
        // ---- 걷기 ----
        const body = st.descending ? undefined : ctx.findTransform(BODY_ID);
        // 지난 프레임에 맞춰 둔 위치 그대로면 물리 결과(소품에 막힌 위치)를 따른다
        const follow = !!body && !!st.sync && st.x === st.sync[0] && st.z === st.sync[1];
        if (body && follow) {
            st.x = finite(body.position[0], st.x);
            st.z = finite(body.position[2], st.z);
        }
        let fx = 0, sx = 0;
        if (ctx.isKeyDown("w") || ctx.isKeyDown("up")) fx += 1;
        if (ctx.isKeyDown("s") || ctx.isKeyDown("down")) fx -= 1;
        if (ctx.isKeyDown("d") || ctx.isKeyDown("right")) sx += 1;
        if (ctx.isKeyDown("a") || ctx.isKeyDown("left")) sx -= 1;
        const len = Math.hypot(fx, sx);
        const speed = shiftDown(ctx) ? cfg.runSpeed : cfg.walkSpeed;
        let nx = st.x, nz = st.z;
        if (len > 0) {
            const yr = (st.yaw * Math.PI) / 180;
            const fwdX = -Math.sin(yr), fwdZ = -Math.cos(yr);
            const rightX = Math.cos(yr), rightZ = -Math.sin(yr);
            nx += ((fwdX * fx + rightX * sx) / len) * speed * dt;
            nz += ((fwdZ * fx + rightZ * sx) / len) * speed * dt;
        }
        nx = clamp(nx, BOUNDS.x0, BOUNDS.x1);
        nz = clamp(nz, BOUNDS.z0, BOUNDS.z1);
        if (!body) {
            st.x = nx;
            st.z = nz;
        }
        if (st.descending && propAt(ctx, st.x, st.z)) {
            const spot = clearSpot(ctx, st.x, st.z);
            if (spot) {
                const d = Math.hypot(spot[0] - st.x, spot[1] - st.z);
                const k = Math.min(1, (8 * dt) / Math.max(d, 1e-6));
                st.x = lerp(st.x, spot[0], k);
                st.z = lerp(st.z, spot[1], k);
            }
        }
        const ground = walkableHeight(st.x, st.z) + cfg.eyeHeight;
        const jump = pressed(ctx, st, "space");
        if (st.descending) {
            // 투어 종료 하강: 하강 속도(st.vy, 아래 방향 양수)를 부드럽게 가속해 최대 9m/s 로 내려가다가
            // 지면에 가까워지면 남은 높이에 비례해 감속 (자유낙하·급강하 없음)
            const diff = Math.max(0, st.y - ground);
            const want = clamp(diff * 1.1, 0.8, 9.0);
            st.vy = Math.max(0, finite(st.vy, 0));
            st.vy = st.vy < want ? Math.min(want, st.vy + 7.0 * dt) : want;
            st.y = Math.max(ground, st.y - st.vy * dt);
            if (st.y - ground < 0.05) {
                if (propAt(ctx, st.x, st.z)) [st.x, st.z] = clearSpot(ctx, st.x, st.z) ?? [st.x, st.z];
                st.vy = 0;
                st.y = ground;
                st.descending = false;
                st.grounded = true;
            }
        } else {
            if (jump && st.grounded) {
                st.vy = 4.6;
                st.grounded = false;
            }
            st.vy -= 9.81 * dt;
            st.y += st.vy * dt;
            if (st.y <= ground) {
                // 착지 / 오르막: 지면 아래로 내려가지 않는다
                st.y = ground;
                st.vy = 0;
                st.grounded = true;
            } else if (st.vy <= 0 && st.y - ground < 0.6) {
                // 내리막: 지면을 따라 붙는다 (이 상태도 grounded 라 내리막에서 점프할 수 있다)
                st.y = lerp(st.y, ground, clamp(dt * 12, 0, 1));
                st.vy = 0;
                st.grounded = true;
            } else {
                st.grounded = false;
            }
        }
        if (body && dt > 0) {
            g.body = {
                x: st.x, z: st.z, y: st.y - cfg.eyeHeight + BODY_LIFT,
                vx: (nx - st.x) / dt, vz: (nz - st.z) / dt, teleport: !follow,
            };
            st.sync = [st.x, st.z];
        }
    }

    // ---- 상호작용 / 셔터 ----
    if (fPress || click) {
        if (g.photoMode) {
            g.shutterSeq++;
            // ECR-U06: HUD 없이 사진을 사용자 사진 폴더(Pictures/<프로젝트>)에 저장. 헤드리스에서는 false.
            // 기본(4K) 저장은 약 1.5초 멈추므로 1440p 로 저장한다.
            if (ctx.captureScreenshot({ width: 2560, height: 1440, hideUI: true })) ctx.ui.toast("사진을 저장했습니다 (사진 폴더)", { seconds: 2 });
        } else {
            routeInteract(ctx, [st.x, st.y, st.z]);
        }
    }

    // ---- 최종 카메라 Transform (포토 줌 = 시선 방향 돌리 인) ----
    const fwd = forwardFromYawPitch(st.yaw, st.pitch);
    st.zoom = Number.isFinite(st.zoom) ? st.zoom : 0;
    g.zoom = lerp(g.zoom, st.zoom, clamp(dt * 6, 0, 1));
    let vx = st.x, vz = st.z, vy = st.y;
    if (mode === "walk" && st.view) {
        const d = Math.hypot(st.x - st.view[0], st.z - st.view[1]);
        // 1m 넘게 벌어지면 순간이동이므로 바로 맞춘다
        const k = d > 1 ? 0 : d > VIEW_SLACK ? VIEW_SLACK / d : 1;
        vx += (st.view[0] - st.x) * k;
        vz += (st.view[1] - st.z) * k;
        vy += walkableHeight(vx, vz) - walkableHeight(st.x, st.z); // 비탈에서 높이도 같이 흔들리지 않게
    }
    st.view = mode === "walk" ? [vx, vz] : null;
    let cx = vx + fwd[0] * g.zoom;
    let cz = vz + fwd[2] * g.zoom;
    let cy = vy + fwd[1] * g.zoom;
    cy = Math.max(cy, walkableHeight(cx, cz) + 0.6);
    const out: Transform = {
        position: [cx, cy, cz],
        rotation_euler_deg: [st.pitch, st.yaw, 0],
        scale: [1, 1, 1],
    };
    if (!safeTransform(out)) {
        // NaN 방어: 마지막 정상 상태로 복구
        st.x = prevX; st.y = prevY; st.z = prevZ; st.yaw = prevYaw; st.pitch = prevPitch; st.vy = 0;
        return;
    }
    ctx.setTransform(out);
    // ---- 게임필 (ECR-U03): 설정의 camera.head_bob / fov_kick 을 따른다. 포토 모드·비행 중에는 끈다 ----
    const feel = loadCameraFeelOptions(ctx);
    const walking = mode === "walk" && !g.photoMode && dt > 0;
    const speed = walking ? Math.min(Math.hypot(st.x - prevX, st.z - prevZ) / dt, 20) : 0;
    // 가파른 내리막을 달리면 잠깐씩 공중 판정이 나므로 FOV 는 수평 속도만, 헤드밥은 접지 중에만 본다
    st.headBob.update(ctx, st.grounded ? speed : 0, dt, { headBob: feel.headBob && !g.photoMode, headBobStrength: feel.headBobStrength });
    st.fovKick.setSustained(speed > cfg.walkSpeed + 1 ? 6 : 0);
    if (mode === "walk" && st.grounded && !wasGrounded && prevVy < -4) st.fovKick.kick(3);
    st.fovKick.update(ctx, dt, feel.fovKick && !g.photoMode);
    // ---- 포토 모드 초점: 화면 중앙 피사체 거리로 부드럽게 따라간다 ----
    if (g.photoMode && st.dofSaved) {
        const want = focusDistance(ctx, [cx, cy, cz], fwd);
        const next = lerp(st.focus, want, clamp(dt * 4, 0, 1));
        if (Math.abs(next - st.focus) > st.focus * 0.01) {
            ctx.setPostProcess({ focus_distance_m: next });
            st.focus = next;
        }
    }
    g.flying = st.flight !== null; // 도착·중단(G) 모두 g.cam 위치와 같은 프레임에 반영
    // 뷰파인더 등이 1프레임 지연 없이 따라오도록 렌더 위치·속도를 공유
    const idt = dt > 0 ? 1 / dt : 0;
    const prev = g.cam.pos;
    g.cam = {
        pos: [cx, cy, cz],
        yaw: st.yaw,
        pitch: st.pitch,
        vel: [(cx - prev[0]) * idt, (cy - prev[1]) * idt, (cz - prev[2]) * idt],
        yawVel: (st.yaw - prevYaw) * idt,
        pitchVel: (st.pitch - prevPitch) * idt,
        updates: g.cam.updates + 1,
    };
}

export function onHotReload(ctx: ScriptContext<WalkerProps>, props: WalkerProps): void {
    const st = states.get(ctx.entityId);
    if (st) {
        st.cfg = readCfg(props);
        st.keys = {};
        st.headBob = st.headBob ?? new HeadBob();
        st.fovKick = st.fovKick ?? new FovKick(BASE_FOV, { maxKickDeg: 12, halfLife: 0.12 });
        st.dofSaved = st.dofSaved ?? null;
        st.focus = finite(st.focus, 30);
        st.grounded = st.grounded ?? true;
        st.descending = st.descending ?? false;
        if (st.flight && !Number.isFinite(st.flight.fromY)) st.flight.fromY = 0;
        game().flying = st.flight !== null; // director 가 walker 갱신보다 먼저 돌아도 맞게
    } else {
        init(ctx, props);
    }
    ctx.log("walker_camera 핫 리로드");
}

export function onDestroy(ctx: ScriptContext<WalkerProps>): void {
    const st = states.get(ctx.entityId);
    if (st) setPhotoDof(ctx, st, false);
    states.delete(ctx.entityId);
    game().flying = false;
}
