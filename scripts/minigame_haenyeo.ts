// 해녀의 진주·소라 보물 찾기: 협재 해변·조수 웅덩이·부두 주변 8개.
// 청록 발광 + 공간 차임(AudioSource tone)이 단서. F 로 수집하면 부두 위 테왁 옆으로 모인다.
import type { ScriptContext, Transform, Vec3 } from "@yunreal/sdk";
import { announce, clamp, dist3, finite, game, lerp, offerInteract, safeDt, safeTransform, takeClaim, withdrawInteract, persistentStates } from "./game_state";

interface PearlProps {
    index?: number;
    total?: number;
    kind?: string;
    tewakId?: string;
}

interface PearlState {
    id: string;
    name: string;
    home: Transform;
    phase: "hidden" | "flying" | "collected";
    t: number;
    clock: number;
    from: Vec3;
    to: Vec3;
}

// 핫 리로드 시에도 상태를 보존하도록 globalThis 에 보관
const states = persistentStates<PearlState>("__jejuHaenyeoStates");

function init(ctx: ScriptContext<PearlProps>, props?: PearlProps): PearlState {
    const idx = Math.floor(finite(props?.index, 0));
    game().haenyeo.total = Math.max(1, Math.floor(finite(props?.total, 8)));
    const st: PearlState = {
        id: `pearl_${idx}`,
        name: props?.kind === "conch" ? "황금 소라" : "진주 조개",
        home: ctx.getTransform(),
        phase: "hidden",
        t: 0,
        clock: idx * 0.9,
        from: [0, 0, 0],
        to: [0, 0, 0],
    };
    states.set(ctx.entityId, st);
    return st;
}

export function onInit(ctx: ScriptContext<PearlProps>, props: PearlProps): void {
    init(ctx, props);
}

export function onUpdate(ctx: ScriptContext<PearlProps>, dtRaw: number, props: PearlProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    const g = game();
    st.clock += dt;
    const h = st.home;

    if (st.phase === "hidden") {
        // 물결에 살짝 들썩이며 반짝임
        const pos: Vec3 = [h.position[0], h.position[1] + Math.max(0, Math.sin(st.clock * 1.3)) * 0.02, h.position[2]];
        const tr = safeTransform({ ...h, position: pos, rotation_euler_deg: [0, h.rotation_euler_deg[1] + Math.sin(st.clock * 0.7) * 12, 0] });
        if (tr) ctx.setTransform(tr);
        offerInteract(st.id, pos, 3.0, st.name);
        if (takeClaim(st.id)) {
            const tewak = ctx.findTransform(props?.tewakId ?? "tewak_buoy");
            if (!tewak) {
                ctx.log("tewak_buoy 엔티티를 찾을 수 없습니다");
                return;
            }
            const slot = g.haenyeo.found++;
            const a = (slot / Math.max(1, g.haenyeo.total)) * Math.PI * 2;
            st.from = pos;
            st.to = [tewak.position[0] + Math.cos(a) * 0.55, tewak.position[1] - 0.62, tewak.position[2] + Math.sin(a) * 0.55];
            st.phase = "flying";
            st.t = 0;
            withdrawInteract(st.id);
            announce(ctx, `[해녀 보물] ${st.name} 발견! ${g.haenyeo.found}/${g.haenyeo.total} — 테왁으로 옮깁니다`);
        }
        return;
    }
    if (st.phase === "flying") {
        const d = dist3(st.from, st.to);
        st.t = Math.min(1, st.t + dt / clamp(0.8 + d * 0.025, 0.8, 2.2));
        const t = st.t;
        const pos: Vec3 = [lerp(st.from[0], st.to[0], t), lerp(st.from[1], st.to[1], t) + 4 * (1.5 + d * 0.12) * t * (1 - t), lerp(st.from[2], st.to[2], t)];
        const tr = safeTransform({ ...h, position: pos, rotation_euler_deg: [0, t * 720, 0] });
        if (tr) ctx.setTransform(tr);
        if (st.t >= 1) {
            st.phase = "collected";
            ctx.setTransform({ ...h, position: st.to, scale: [h.scale[0] * 0.8, h.scale[1] * 0.8, h.scale[2] * 0.8] });
            const all = [...states.values()].every((s) => s.phase === "collected");
            if (all && !g.flags.haenyeoDone) {
                g.flags.haenyeoDone = true;
                announce(ctx, "[해녀 보물 완료] 진주·소라 8개를 모두 테왁에 모았습니다! 숨비소리가 바다에 퍼집니다 🌊");
            }
        }
    }
}

export function onHotReload(ctx: ScriptContext<PearlProps>, props: PearlProps): void {
    if (!states.has(ctx.entityId)) init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<PearlProps>): void {
    const st = states.get(ctx.entityId);
    if (st) withdrawInteract(st.id);
    states.delete(ctx.entityId);
}
