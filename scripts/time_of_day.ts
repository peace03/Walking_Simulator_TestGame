// 태양(DirectionalLight) 방향 시간대 전환: T 키로 황금빛 오후 -> 노을 -> 상쾌한 아침 -> 블루아워.
// 스크립트는 자기 엔티티 Transform 만 바꿀 수 있으므로 태양 방위·고도로 분위기를 바꾼다.
import type { ScriptContext } from "@yunreal/sdk";
import { announce, clamp, finite, game, lerp, safeDt, persistentStates } from "./game_state";

interface TodProps {
    basePitch?: number;
    baseYaw?: number;
}

interface Preset {
    name: string;
    bearing: number; // 태양 방위 (북=0, 동=90)
    elev: number;    // 태양 고도 (도)
    dusk: number;    // 0 = 낮, 1 = 노을·해질녘 (섭지코지 등대 빔 점등 정도)
}

// 고도 3.5° 미만이면 셰도맵이 지형에 길게 늘어져 계단 현상이 생기므로 해질녘 프리셋도 3.5° 이상으로 둔다.
const PRESETS: Preset[] = [
    { name: "황금빛 오후", bearing: 205, elev: 24, dusk: 0 },
    { name: "제주 노을", bearing: 252, elev: 5.5, dusk: 0.75 },
    { name: "상쾌한 아침", bearing: 105, elev: 30, dusk: 0 },
    { name: "해질녘 블루아워", bearing: 280, elev: 3.5, dusk: 1 },
];

interface TodState {
    index: number;
    seq: number;
    from: [number, number];
    to: [number, number];
    t: number;
    duskFrom: number;
}

// 핫 리로드 시에도 상태를 보존하도록 globalThis 에 보관
const states = persistentStates<TodState>("__jejuTimeOfDayStates");

/** (방위, 고도) -> 광선 진행 방향의 euler [pitch, yaw]. 광선 = -toSun. */
function eulerFor(bearing: number, elev: number): [number, number] {
    const b = (bearing * Math.PI) / 180;
    const e = (elev * Math.PI) / 180;
    const sx = Math.cos(e) * Math.sin(b), sy = Math.sin(e), sz = -Math.cos(e) * Math.cos(b);
    const pitch = (-Math.asin(clamp(sy, -1, 1)) * 180) / Math.PI;
    const yaw = (Math.atan2(sx, sz) * 180) / Math.PI;
    return [pitch, yaw];
}

function init(ctx: ScriptContext<TodProps>, props?: TodProps): TodState {
    const t = ctx.getTransform();
    const p0 = finite(props?.basePitch, finite(t.rotation_euler_deg[0], -24));
    const y0 = finite(props?.baseYaw, finite(t.rotation_euler_deg[1], -25));
    const g = game();
    const st: TodState = { index: 0, seq: g.todSeq, from: [p0, y0], to: [p0, y0], t: 1, duskFrom: 0 };
    g.dusk = PRESETS[0].dusk;
    states.set(ctx.entityId, st);
    return st;
}

export function onInit(ctx: ScriptContext<TodProps>, props: TodProps): void {
    init(ctx, props);
    ctx.log(`time_of_day: ${PRESETS[0].name} (T 키로 전환)`);
}

export function onUpdate(ctx: ScriptContext<TodProps>, dtRaw: number, props: TodProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    const g = game();
    if (g.todSeq !== st.seq) {
        st.seq = g.todSeq;
        st.index = (st.index + 1) % PRESETS.length;
        const p = PRESETS[st.index];
        const cur = ctx.getTransform().rotation_euler_deg;
        st.from = [finite(cur[0], st.to[0]), finite(cur[1], st.to[1])];
        st.to = eulerFor(p.bearing, p.elev);
        // 최단 각도로 회전
        st.to[1] = st.from[1] + ((((st.to[1] - st.from[1]) % 360) + 540) % 360) - 180;
        st.t = 0;
        st.duskFrom = finite(g.dusk, 0);
        announce(ctx, `[시간대] ${p.name} (태양 방위 ${p.bearing}°, 고도 ${p.elev}°)`);
    }
    if (st.t >= 1) return;
    st.t = Math.min(1, st.t + dt / 4.0);
    const s = st.t * st.t * (3 - 2 * st.t);
    g.dusk = lerp(finite(st.duskFrom, 0), PRESETS[st.index % PRESETS.length].dusk, s);
    const t = ctx.getTransform();
    const pitch = lerp(st.from[0], st.to[0], s);
    const yaw = lerp(st.from[1], st.to[1], s);
    if (!Number.isFinite(pitch) || !Number.isFinite(yaw)) return;
    ctx.setTransform({ ...t, rotation_euler_deg: [pitch, yaw, 0] });
}

export function onHotReload(ctx: ScriptContext<TodProps>, props: TodProps): void {
    if (!states.has(ctx.entityId)) init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<TodProps>): void {
    states.delete(ctx.entityId);
}
