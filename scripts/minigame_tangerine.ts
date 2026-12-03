// 제주 감귤 수확 챌린지: 귤나무에 달린 12개 감귤. 가까이서 F -> 포물선을 그리며 수확 바구니에 쌓인다.
import type { ScriptContext, Transform, Vec3 } from "@yunreal/sdk";
import { announce, clamp, dist3, finite, game, lerp, offerInteract, safeDt, safeTransform, takeClaim, withdrawInteract, persistentStates } from "./game_state";

interface TangerineProps {
    index?: number;
    total?: number;
    basketId?: string;
}

interface FruitState {
    id: string;
    home: Transform;
    phase: "hanging" | "flying" | "basket";
    t: number;
    from: Vec3;
    to: Vec3;
    slot: number;
    clock: number;
    spin: number;
}

// 핫 리로드 시에도 상태를 보존하도록 globalThis 에 보관
const states = persistentStates<FruitState>("__jejuTangerineStates");

/** 바구니 로컬(스케일 전) 적재 위치: 실제 크기 감귤(반지름 5.5cm)이 바닥부터 6+5+1 개로 소복이 쌓인다. */
function slotOffset(slot: number): Vec3 {
    const layers: [number, number, number][] = [[6, 0.20, 0.16], [5, 0.115, 0.235], [1, 0.0, 0.30]]; // [개수, 반경, 높이]
    let s = Math.max(0, Math.floor(slot));
    for (let li = 0; li < layers.length; li++) {
        const [n, r, y] = layers[li];
        if (s < n) {
            const a = s * ((Math.PI * 2) / n) + li * 0.55;
            return [Math.cos(a) * r, y, Math.sin(a) * r];
        }
        s -= n;
    }
    return [0, 0.30 + 0.07 * s, 0];
}

function init(ctx: ScriptContext<TangerineProps>, props?: TangerineProps): FruitState {
    const idx = Math.floor(finite(props?.index, 0));
    const g = game();
    g.tangerine.total = Math.max(1, Math.floor(finite(props?.total, 12)));
    const st: FruitState = {
        id: `tangerine_${idx}`,
        home: ctx.getTransform(),
        phase: "hanging",
        t: 0,
        from: [0, 0, 0],
        to: [0, 0, 0],
        slot: -1,
        clock: idx * 0.73,
        spin: 0,
    };
    states.set(ctx.entityId, st);
    return st;
}

export function onInit(ctx: ScriptContext<TangerineProps>, props: TangerineProps): void {
    init(ctx, props);
}

export function onUpdate(ctx: ScriptContext<TangerineProps>, dtRaw: number, props: TangerineProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    const g = game();
    st.clock += dt;
    const h = st.home;

    if (st.phase === "hanging") {
        // 해풍에 은은하게 흔들림
        const sway = Math.sin(st.clock * 1.7) * 0.025;
        const pos: Vec3 = [h.position[0] + sway, h.position[1] + Math.sin(st.clock * 2.3) * 0.012, h.position[2] + sway * 0.6];
        const tr = safeTransform({ ...h, position: pos, rotation_euler_deg: [Math.sin(st.clock * 1.7) * 8, h.rotation_euler_deg[1], 0] });
        if (tr) ctx.setTransform(tr);
        offerInteract(st.id, pos, 3.2, "감귤 수확");
        if (takeClaim(st.id)) {
            const basket = ctx.findTransform(props?.basketId ?? "harvest_basket");
            if (!basket) {
                ctx.log("harvest_basket 엔티티를 찾을 수 없습니다");
                return;
            }
            st.slot = g.tangerine.harvested++;
            const off = slotOffset(st.slot);
            const s = finite(basket.scale[0], 1);
            st.from = pos;
            st.to = [basket.position[0] + off[0] * s, basket.position[1] + off[1] * s, basket.position[2] + off[2] * s];
            st.phase = "flying";
            st.t = 0;
            withdrawInteract(st.id);
            announce(ctx, `[감귤 수확] ${g.tangerine.harvested}/${g.tangerine.total} 개 — 바구니로 쏙!`);
        }
        return;
    }

    if (st.phase === "flying") {
        const d = dist3(st.from, st.to);
        st.t = Math.min(1, st.t + dt / clamp(0.6 + d * 0.06, 0.7, 1.6));
        const t = st.t;
        const arc = 1.2 + d * 0.18;
        const pos: Vec3 = [
            lerp(st.from[0], st.to[0], t),
            lerp(st.from[1], st.to[1], t) + 4 * arc * t * (1 - t),
            lerp(st.from[2], st.to[2], t),
        ];
        st.spin += dt * 540;
        const tr = safeTransform({ ...h, position: pos, rotation_euler_deg: [st.spin * 0.5, st.spin, 0] });
        if (tr) ctx.setTransform(tr);
        if (st.t >= 1) {
            st.phase = "basket";
            ctx.setTransform({ ...h, position: st.to, rotation_euler_deg: [0, st.slot * 41, 0] });
            const done = states.size > 0 && [...states.values()].every((s) => s.phase === "basket");
            if (done && !g.flags.tangerineDone) {
                g.flags.tangerineDone = true;
                announce(ctx, "[감귤 수확 완료] 12개 모두 수확! 과수원 황금 등불이 밝혀집니다 🍊");
            }
        }
    }
}

export function onHotReload(ctx: ScriptContext<TangerineProps>, props: TangerineProps): void {
    if (!states.has(ctx.entityId)) init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<TangerineProps>): void {
    const st = states.get(ctx.entityId);
    if (st) withdrawInteract(st.id);
    states.delete(ctx.entityId);
}
