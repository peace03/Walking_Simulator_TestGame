// 소원 돌탑 쌓기 밸런스 게임 (새별오름 소원 제단, 7단).
// F(또는 좌클릭)로 시작 -> 현재 돌이 제단 위를 좌우로 왕복 -> 중심에서 F 로 떨어뜨려 안착.
// 위로 갈수록 돌이 작아지고 빨라지며, 오차가 허용 범위를 넘으면 흔들리다 같은 단을 재시도한다.
import type { ScriptContext, Transform, Vec3 } from "@yunreal/sdk";
import { announce, clamp, finite, forwardFromYawPitch, game, lerp, offerInteract, safeDt, safeTransform, takeClaim, persistentStates } from "./game_state";
import { jejuHeight } from "./jeju_terrain";

interface StoneProps {
    index?: number;
    levels?: number;
    altarX?: number;
    altarZ?: number;
    altarTop?: number;
}

type Phase = "pile" | "lifting" | "swing" | "dropping" | "wobble" | "placed";

interface StoneState {
    index: number;
    home: Transform;
    phase: Phase;
    t: number;
    clock: number;
    from: Vec3;
    landY: number;
    offset: number;
    success: boolean;
    thickness: number;
    /** 실패 시 돌이 굴러떨어질 지면 위치 */
    fallTo: Vec3;
}

const ALTAR_ID = "stone_altar";
// 핫 리로드 시에도 상태를 보존하도록 globalThis 에 보관
const states = persistentStates<StoneState>("__jejuStoneStackStates");

function cfg(props?: StoneProps) {
    return {
        levels: Math.max(1, Math.floor(finite(props?.levels, 7))),
        ax: finite(props?.altarX, 0),
        az: finite(props?.altarZ, 0),
        top: finite(props?.altarTop, 0),
    };
}

function init(ctx: ScriptContext<StoneProps>, props?: StoneProps): StoneState {
    const home = ctx.getTransform();
    const index = Math.floor(finite(props?.index, 0));
    const g = game();
    const c = cfg(props);
    g.stone.levels = c.levels;
    if (g.stone.topY === 0) g.stone.topY = c.top;
    const st: StoneState = {
        index, home, phase: "pile", t: 0, clock: 0, from: [...home.position] as Vec3, landY: 0, offset: 0,
        success: false, thickness: 0.34 * finite(home.scale[1], 1) * 0.92,
        fallTo: [...home.position] as Vec3,
    };
    states.set(ctx.entityId, st);
    return st;
}

function swingPos(st: StoneState, c: ReturnType<typeof cfg>): Vec3 {
    const g = game();
    const level = st.index;
    const omega = 1.5 + level * 0.32;
    const amp = 0.95;
    st.offset = Math.sin(st.clock * omega) * amp;
    const [ux, uz] = g.stone.swingAxis;
    return [c.ax + ux * st.offset, g.stone.topY + 1.1 + st.thickness * 0.5, c.az + uz * st.offset];
}

export function onInit(ctx: ScriptContext<StoneProps>, props: StoneProps): void {
    init(ctx, props);
}

export function onUpdate(ctx: ScriptContext<StoneProps>, dtRaw: number, props: StoneProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    const g = game();
    const c = cfg(props);
    const s = g.stone;
    st.clock += dt;
    const mine = s.level === st.index && s.phase !== "done";
    const h = st.home;
    let pos: Vec3 = [...h.position] as Vec3;
    let rot: Vec3 = [...h.rotation_euler_deg] as Vec3;

    if (mine) {
        offerInteract(ALTAR_ID, [c.ax, c.top + 0.8, c.az], 5.0, "소원 돌탑");
        // 입력 버퍼링 방지: 돌이 왕복 중(swing)일 때만 F 를 받는다. 들어올리기·낙하·흔들림 중에 누른
        // claim 은 즉시 폐기해야 swing 진입 첫 프레임에 소비돼 자동 실패하지 않는다.
        if (st.phase === "lifting" || st.phase === "dropping" || st.phase === "wobble") takeClaim(ALTAR_ID);
    }

    switch (st.phase) {
        case "pile":
            if (mine && takeClaim(ALTAR_ID)) {
                if (s.phase === "idle") {
                    s.phase = "active";
                    announce(ctx, "[소원 돌탑] 7단 돌탑 쌓기 시작! 돌이 제단 중심에 올 때 F(또는 좌클릭)로 내려놓으세요");
                }
                // 플레이어 시선의 좌우 축으로 왕복해야 중심 맞추기가 보인다
                const f = forwardFromYawPitch(g.cam.yaw, 0);
                s.swingAxis = [-f[2], f[0]];
                st.phase = "lifting";
                st.t = 0;
                st.from = [...h.position] as Vec3;
                st.clock = 0;
            }
            break;
        case "lifting": {
            st.t = Math.min(1, st.t + dt / 0.8);
            const target = swingPos(st, c);
            const e = st.t * st.t * (3 - 2 * st.t);
            pos = [lerp(st.from[0], target[0], e), lerp(st.from[1], target[1], e) + Math.sin(Math.PI * e) * 0.8, lerp(st.from[2], target[2], e)];
            if (st.t >= 1) st.phase = "swing";
            break;
        }
        case "swing": {
            pos = swingPos(st, c);
            rot = [Math.sin(st.clock * 2) * 4, h.rotation_euler_deg[1] + st.clock * 10, 0];
            if (takeClaim(ALTAR_ID)) {
                const tol = clamp(0.32 - st.index * 0.032, 0.15, 0.4);
                st.success = Math.abs(st.offset) <= tol;
                st.from = pos;
                st.landY = s.topY + st.thickness * 0.5;
                st.t = 0;
                st.phase = "dropping";
            }
            break;
        }
        case "dropping": {
            st.t = Math.min(1, st.t + dt / 0.35);
            const keep = st.success ? 0.35 : 1.0; // 성공 시 오차의 일부만 남기고 중심 쪽으로 자리잡음
            const [ux, uz] = s.swingAxis;
            const tx = c.ax + ux * st.offset * keep;
            const tz = c.az + uz * st.offset * keep;
            const e = st.t * st.t;
            pos = [lerp(st.from[0], tx, st.t), lerp(st.from[1], st.landY, e), lerp(st.from[2], tz, st.t)];
            if (st.t >= 1) {
                if (st.success) {
                    st.phase = "placed";
                    st.from = pos;
                    s.topY = st.landY + st.thickness * 0.5;
                    s.level++;
                    if (s.level >= s.levels) {
                        s.phase = "done";
                        g.flags.stoneDone = true;
                        g.rewardY.stoneDone = s.topY + 0.1;
                        announce(ctx, "[소원 돌탑 완성] 7단 돌탑 완성! 황금 소원 불꽃이 타오릅니다 ✨");
                    } else {
                        announce(ctx, `[소원 돌탑] ${s.level}/${s.levels} 단 안착 (오차 ${(Math.abs(st.offset) * 100).toFixed(0)}cm)`);
                    }
                } else {
                    st.phase = "wobble";
                    st.from = pos;
                    st.t = 0;
                    // 오차 방향으로 제단 밖 지면에 굴러떨어진다
                    const side = st.offset >= 0 ? 1 : -1;
                    const fx = c.ax + ux * side * 1.9;
                    const fz = c.az + uz * side * 1.9;
                    st.fallTo = [fx, jejuHeight(fx, fz) + st.thickness * 0.5, fz];
                    announce(ctx, `[소원 돌탑] 오차 ${(Math.abs(st.offset) * 100).toFixed(0)}cm — 돌이 흔들려 떨어집니다. ${s.level + 1}단 재시도!`);
                }
            }
            break;
        }
        case "wobble": {
            // 0~0.3: 탑 위에서 흔들림 -> 0.3~0.75: 바깥으로 기울며 지면까지 포물선 낙하 -> 0.75~1: 지면에서 구르다 멈춤
            st.t = Math.min(1, st.t + dt / 1.4);
            const t = st.t;
            if (t < 0.3) {
                const w = Math.sin(t * 60) * 12;
                pos = [st.from[0], st.from[1] + Math.abs(Math.sin(t * 30)) * 0.04, st.from[2]];
                rot = [w, h.rotation_euler_deg[1], w * 0.6];
            } else if (t < 0.75) {
                const u = (t - 0.3) / 0.45;
                const arc = Math.sin(Math.PI * Math.min(u * 1.6, 1)) * 0.35;
                pos = [lerp(st.from[0], st.fallTo[0], u), lerp(st.from[1], st.fallTo[1], u * u) + arc * (1 - u), lerp(st.from[2], st.fallTo[2], u)];
                rot = [u * 120, h.rotation_euler_deg[1] + u * 40, u * 75];
            } else {
                const u = (t - 0.75) / 0.25;
                pos = [...st.fallTo] as Vec3;
                rot = [120 + Math.sin(u * 9) * (1 - u) * 6, h.rotation_euler_deg[1] + 40, 75 + 15 * u];
            }
            if (st.t >= 1) {
                // 떨어진 자리에서 다시 들어올려 같은 단을 재시도
                st.phase = "lifting";
                st.from = [...st.fallTo] as Vec3;
                st.t = 0;
                st.clock = 0;
            }
            break;
        }
        case "placed":
            pos = st.from;
            rot = [0, h.rotation_euler_deg[1] + st.index * 23, 0];
            break;
    }
    const tr = safeTransform({ ...h, position: pos, rotation_euler_deg: rot });
    if (tr) ctx.setTransform(tr);
}

export function onHotReload(ctx: ScriptContext<StoneProps>, props: StoneProps): void {
    if (!states.has(ctx.entityId)) init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<StoneProps>): void {
    states.delete(ctx.entityId);
}
