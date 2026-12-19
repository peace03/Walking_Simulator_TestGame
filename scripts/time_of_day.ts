// 흐르는 하루: 태양(DirectionalLight)이 키 시각들을 따라 실제로 움직인다. 동적 하늘(G07)이 태양 방향으로
// 하늘색·노을·달빛을 계산하므로 스크립트는 자기 엔티티 Transform(태양 방향)과 g.dusk 만 바꾼다.
// T 키는 다음 키 시각으로 건너뛴다(4초 보간). 포토 모드 중에는 시간이 멈춘다(구도를 잡는 동안 빛이 변하지 않게).
import type { ScriptContext } from "@yunreal/sdk";
import { announce, clamp, finite, game, lerp, safeDt, persistentStates } from "./game_state";

// ---------------------------------------------------------------- 하루 주기 설정 (조절은 여기서만)
/** 실시간 하루 길이(초). 20분: 지역 6곳을 한 바퀴 돌면 아침·한낮·노을·밤을 한 번씩 본다. */
export const DAY_LENGTH_SEC = 1200;
/** 시작 시각(시). 08:30 아침: 가장 밝고 깨끗한 빛으로 시작하고, 노을까지 실시간 약 13분 낮이 이어진다. */
export const START_HOUR = 16.3;
/** 밤 밝기: 자동 노출 측광 하한(PostProcessVolume.min_ev, 엔진 기본 -4). 기본값이면 달밤이 거의 검게 나온다
 *  (화면 휘도 평균 0.011). -6.5 면 달빛 푸른 밤(0.13~0.15, 한낮 0.55 의 약 1/4), -9 면 낮처럼 밝아져 밤 같지 않다.
 *  낮 화면은 측광이 이 하한에 닿지 않아 바뀌지 않는다. 달빛 세기는 씬 SkyAtmosphere.moon_intensity(기본 0.02)를 그대로 쓴다. */
export const NIGHT_MIN_EV = -6.5;
/** 등장하는 키 시각. sec = 다음 키까지의 상대 길이(합계가 DAY_LENGTH_SEC 로 정규화된다).
 *  - 밤(태양 -12°)은 엔진이 달빛(태양 반대 방향, moon_intensity)으로 넘기는 구간이라 짧게(약 15%) 둔다.
 *  - 고도 3.5° 미만은 셰도맵이 지형에 길게 늘어지므로 일출·블루아워 키를 3.5° 로 두고 그 아래는 빨리 지나간다.
 *  - 태양 -1°~-4° 는 해·달 직사광이 모두 0 이고(엔진 atmo_cpu.cpp) -8° 까지도 달빛이 약해 지면이 검게 꺼진다.
 *    그래서 황혼·여명(-1.5°, 노을빛이 남은 하늘)에서 달밤(-12°)까지는 약 10초에 지나간다. */
interface Key {
    name: string;
    hour: number;
    bearing: number; // 태양 방위 (북=0, 동=90)
    elev: number;    // 태양 고도 (도)
    dusk: number;    // 0 = 낮, 1 = 노을·밤 (섭지코지 등대 빔 점등 정도)
    sec: number;     // 다음 키까지 상대 길이
}
export const KEYS: Key[] = [
    { name: "새벽", hour: 4.8, bearing: 45, elev: -12, dusk: 1, sec: 9 },
    { name: "여명", hour: 5.3, bearing: 55, elev: -1.5, dusk: 0.9, sec: 25 },
    { name: "일출", hour: 6.0, bearing: 72, elev: 3.5, dusk: 0.6, sec: 120 },
    { name: "상쾌한 아침", hour: 8.5, bearing: 105, elev: 22, dusk: 0, sec: 240 },
    { name: "한낮", hour: 12.5, bearing: 175, elev: 40, dusk: 0, sec: 240 },
    { name: "황금빛 오후", hour: 15.5, bearing: 205, elev: 24, dusk: 0, sec: 240 },
    { name: "제주 노을", hour: 18.0, bearing: 252, elev: 5.5, dusk: 0.75, sec: 75 },
    { name: "해질녘 블루아워", hour: 18.5, bearing: 280, elev: 3.5, dusk: 1, sec: 35 },
    { name: "황혼", hour: 19.0, bearing: 295, elev: -1.5, dusk: 1, sec: 9 },
    { name: "달밤", hour: 19.5, bearing: 305, elev: -12, dusk: 1, sec: 95 },
];

const SEC_SUM = KEYS.reduce((a, k) => a + k.sec, 0);
/** 키 i 의 주기 내 시작 시각(실시간 초). */
const KEY_T: number[] = KEYS.map((_, i) => (KEYS.slice(0, i).reduce((a, k) => a + k.sec, 0) / SEC_SUM) * DAY_LENGTH_SEC);
const segLen = (i: number): number => (KEYS[i].sec / SEC_SUM) * DAY_LENGTH_SEC;

interface TodProps {
    /** 시험용 덮어쓰기 (씬 생성기는 쓰지 않는다). */
    startHour?: number;
    speed?: number; // 시간 배속
}

export interface Sun {
    bearing: number;
    elev: number;
    dusk: number;
    hour: number;
    key: number; // 현재 구간의 시작 키
}

/** 주기 내 시각(초) -> 태양. 키 사이는 선형 보간(방위는 최단 방향). */
export function sunAt(clock: number): Sun {
    const c = ((clock % DAY_LENGTH_SEC) + DAY_LENGTH_SEC) % DAY_LENGTH_SEC;
    let i = KEYS.length - 1;
    while (i > 0 && KEY_T[i] > c) i--;
    const a = KEYS[i], b = KEYS[(i + 1) % KEYS.length];
    const u = clamp((c - KEY_T[i]) / segLen(i), 0, 1);
    const db = ((((b.bearing - a.bearing) % 360) + 540) % 360) - 180;
    const dh = (((b.hour - a.hour) % 24) + 24) % 24;
    return { bearing: a.bearing + db * u, elev: lerp(a.elev, b.elev, u), dusk: lerp(a.dusk, b.dusk, u), hour: (a.hour + dh * u) % 24, key: i };
}

/** 시각(시) -> 주기 내 시각(초). */
export function clockForHour(hour: number): number {
    const h = ((hour % 24) + 24) % 24;
    for (let i = 0; i < KEYS.length; i++) {
        const a = KEYS[i].hour, dh = (((KEYS[(i + 1) % KEYS.length].hour - a) % 24) + 24) % 24;
        const off = (((h - a) % 24) + 24) % 24;
        if (off < dh) return KEY_T[i] + (off / dh) * segLen(i);
    }
    return 0;
}

interface TodState {
    clock: number;
    seq: number;
    key: number;
    scale: number;
    blend: number; // 1 = 보간 끝
    from: [number, number, number]; // pitch, yaw, dusk
}

// 핫 리로드 시에도 시각을 보존하도록 globalThis 에 보관
const states = persistentStates<TodState>("__jejuTimeOfDayStates");

/** (방위, 고도) -> 광선 진행 방향의 euler [pitch, yaw]. 광선 = -toSun. */
export function eulerFor(bearing: number, elev: number): [number, number] {
    const b = (bearing * Math.PI) / 180;
    const e = (elev * Math.PI) / 180;
    const sx = Math.cos(e) * Math.sin(b), sy = Math.sin(e), sz = -Math.cos(e) * Math.cos(b);
    const pitch = (-Math.asin(clamp(sy, -1, 1)) * 180) / Math.PI;
    const yaw = (Math.atan2(sx, sz) * 180) / Math.PI;
    return [pitch, yaw];
}

function init(ctx: ScriptContext<TodProps>, props?: TodProps): TodState {
    const clock = clockForHour(finite(props?.startHour, START_HOUR));
    const st: TodState = { clock, seq: game().todSeq, key: sunAt(clock).key, scale: Math.max(0, finite(props?.speed, 1)), blend: 1, from: [0, 0, 0] };
    states.set(ctx.entityId, st);
    if (!ctx.setPostProcess({ min_ev: NIGHT_MIN_EV })) ctx.log("time_of_day: min_ev 적용 실패");
    apply(ctx, st);
    return st;
}

function apply(ctx: ScriptContext<TodProps>, st: TodState): void {
    const s = sunAt(st.clock);
    let [pitch, yaw] = eulerFor(s.bearing, s.elev);
    let dusk = s.dusk;
    if (st.blend < 1) {
        const k = st.blend * st.blend * (3 - 2 * st.blend);
        const dy = ((((yaw - st.from[1]) % 360) + 540) % 360) - 180;
        pitch = lerp(st.from[0], pitch, k);
        yaw = st.from[1] + dy * k;
        dusk = lerp(st.from[2], dusk, k);
    }
    game().dusk = dusk;
    if (!Number.isFinite(pitch) || !Number.isFinite(yaw)) return;
    ctx.setTransform({ ...ctx.getTransform(), rotation_euler_deg: [pitch, yaw, 0] });
}

const hhmm = (h: number): string => `${String(Math.floor(h)).padStart(2, "0")}:${String(Math.floor((h % 1) * 60)).padStart(2, "0")}`;

export function onInit(ctx: ScriptContext<TodProps>, props: TodProps): void {
    const st = init(ctx, props);
    ctx.log(`time_of_day: ${hhmm(sunAt(st.clock).hour)} 시작, 하루 ${DAY_LENGTH_SEC}초 (T 키로 다음 시간대)`);
}

export function onUpdate(ctx: ScriptContext<TodProps>, dtRaw: number, props: TodProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    const g = game();
    if (g.todSeq !== st.seq) {
        // T: 다음 키 시각으로 건너뛰고 지금 보이는 하늘에서 4초 보간
        st.seq = g.todSeq;
        const cur = ctx.getTransform().rotation_euler_deg;
        st.from = [finite(cur[0], 0), finite(cur[1], 0), finite(g.dusk, 0)];
        st.blend = 0;
        st.key = (sunAt(st.clock).key + 1) % KEYS.length;
        st.clock = KEY_T[st.key];
        const k = KEYS[st.key];
        announce(ctx, `[시간대] ${k.name} ${hhmm(k.hour)} (태양 방위 ${k.bearing}°, 고도 ${k.elev}°)`);
    } else if (!g.photoMode) {
        st.clock = (st.clock + dt * st.scale) % DAY_LENGTH_SEC;
        const key = sunAt(st.clock).key;
        if (key !== st.key) {
            st.key = key;
            announce(ctx, `[시간대] ${KEYS[key].name} ${hhmm(KEYS[key].hour)}`);
        }
    }
    if (st.blend < 1) st.blend = Math.min(1, st.blend + dt / 4.0);
    apply(ctx, st);
}

export function onHotReload(ctx: ScriptContext<TodProps>, props: TodProps): void {
    if (!states.has(ctx.entityId)) init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<TodProps>): void {
    states.delete(ctx.entityId);
}
