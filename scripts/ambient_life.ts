// 환경 생동감: 갈매기 선회(gull), 테우/어선 물결 흔들림(boat), 등대 회전 등화(beam),
// 미니게임 보상 조명(reward: flag 가 켜지면 지면 아래 대기 위치에서 점등 위치로 솟아오름).
import type { ScriptContext, Transform } from "@yunreal/sdk";
import { finite, game, lerp, safeDt, safeTransform, persistentStates } from "./game_state";

interface AmbientProps {
    mode?: "gull" | "boat" | "beam" | "reward";
    cx?: number;
    cy?: number;
    cz?: number;
    radius?: number;
    speed?: number;
    phase?: number;
    flag?: string;
    litY?: number;
    hiddenY?: number;
}

interface AmbientState {
    home: Transform;
    clock: number;
    lit: number;
}

// 핫 리로드 시에도 상태를 보존하도록 globalThis 에 보관
const states = persistentStates<AmbientState>("__jejuAmbientStates");

function init(ctx: ScriptContext<AmbientProps>, props?: AmbientProps): AmbientState {
    const st: AmbientState = { home: ctx.getTransform(), clock: finite(props?.phase, 0), lit: 0 };
    states.set(ctx.entityId, st);
    return st;
}

function gull(st: AmbientState, p: AmbientProps): Transform {
    const cx = finite(p.cx, st.home.position[0]);
    const cz = finite(p.cz, st.home.position[2]);
    const cy = finite(p.cy, st.home.position[1]);
    const r = finite(p.radius, 12);
    const w = finite(p.speed, 0.4);
    const a = st.clock * w;
    // 8자에 가까운 리사주 선회 + 상하 활공
    const x = cx + Math.cos(a) * r;
    const z = cz + Math.sin(a * 1.0) * r * 0.75 + Math.sin(a * 2.0) * r * 0.15;
    const y = cy + Math.sin(a * 1.7) * 1.6;
    const dx = -Math.sin(a) * r;
    const dz = Math.cos(a) * r * 0.75 + Math.cos(a * 2.0) * r * 0.3;
    const yaw = (Math.atan2(dx, dz) * 180) / Math.PI; // +Z 정면 메시
    const bank = -18 * Math.sign(w) + Math.sin(st.clock * 7.5) * 4;
    const flap = Math.sin(st.clock * 9.0) * 6;
    return { position: [x, y, z], rotation_euler_deg: [flap, yaw, bank], scale: st.home.scale };
}

function boat(st: AmbientState): Transform {
    const h = st.home;
    const t = st.clock;
    return {
        position: [h.position[0], h.position[1] + Math.sin(t * 1.1) * 0.08 - 0.06, h.position[2]],
        rotation_euler_deg: [Math.sin(t * 0.9) * 2.2, h.rotation_euler_deg[1] + Math.sin(t * 0.21) * 3, Math.sin(t * 1.3 + 0.7) * 3],
        scale: h.scale,
    };
}

/** 등대 회전 빔: 낮(오후·아침)에는 숨기고 노을·해질녘(g.dusk)에만 은은하게 점등. */
function beam(st: AmbientState, p: AmbientProps): Transform {
    const h = st.home;
    const k = Math.max(0, Math.min(1, finite(game().dusk, 0)));
    const s = k < 0.02 ? 0.001 : k;
    return {
        position: h.position,
        rotation_euler_deg: [0, (st.clock * finite(p.speed, 24)) % 360, 0],
        scale: [h.scale[0] * s, h.scale[1] * s, h.scale[2] * s],
    };
}

function reward(st: AmbientState, p: AmbientProps, dt: number): Transform | undefined {
    const g = game();
    const flag = p.flag ?? "";
    if (!g.flags[flag]) return undefined;
    st.lit = Math.min(1, st.lit + dt / 1.5);
    const h = st.home;
    const litY = finite(g.rewardY[flag], finite(p.litY, h.position[1]));
    const e = 1 - Math.pow(1 - st.lit, 3);
    const flick = 1 + Math.sin(st.clock * 11) * 0.05;
    const s = lerp(0.1, 1, e) * flick;
    return {
        position: [h.position[0], litY - 0.25 * (1 - e), h.position[2]],
        rotation_euler_deg: [0, st.clock * 30, 0],
        scale: [h.scale[0] * s, h.scale[1] * s, h.scale[2] * s],
    };
}

export function onInit(ctx: ScriptContext<AmbientProps>, props: AmbientProps): void {
    init(ctx, props);
}

export function onUpdate(ctx: ScriptContext<AmbientProps>, dtRaw: number, props: AmbientProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    st.clock += dt;
    const p = props ?? {};
    let tr: Transform | undefined;
    switch (p.mode) {
        case "gull": tr = gull(st, p); break;
        case "boat": tr = boat(st); break;
        case "beam": tr = beam(st, p); break;
        case "reward": tr = reward(st, p, dt); break;
        default: return;
    }
    const safe = tr ? safeTransform(tr) : undefined;
    if (safe) ctx.setTransform(safe);
}

export function onHotReload(ctx: ScriptContext<AmbientProps>, props: AmbientProps): void {
    if (!states.has(ctx.entityId)) init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<AmbientProps>): void {
    states.delete(ctx.entityId);
}

