// 게임 디렉터: 지역 진입 안내, 주기적 진행 리포트, 4종 미니게임 전체 완료 피날레.
import type { ScriptContext } from "@yunreal/sdk";
import { Region, announce, finite, game, safeDt, persistentStates } from "./game_state";
import { jejuHeight } from "./jeju_terrain";

interface DirectorProps {
    regions?: Region[];
    reportEverySec?: number;
}

interface DirectorState {
    region: number;
    sinceReport: number;
    finale: boolean;
    flagsSeen: Record<string, boolean>;
}

// 핫 리로드 시에도 상태를 보존하도록 globalThis 에 보관
const states = persistentStates<DirectorState>("__jejuDirectorStates");
const REGION_RADIUS = 170;
/** 경계 근처(과수원↔새별오름)에서 안내가 반복되지 않도록 하는 지역 전환 히스테리시스(m). */
const REGION_HYSTERESIS = 20;

const GUIDE: string[] = [
    "에메랄드빛 라군과 목재 부두, 돌하르방이 반기는 올레 시작점. 해변의 진주·소라 8개를 찾아보세요.",
    "남향 돌담 과수원에 한라봉이 주렁주렁. 감귤 12개를 수확해 바구니를 채워보세요.",
    "하얀 등대와 육각 주상절리 절벽. 뷰파인더(P)로 해안 절경을 담아보세요.",
    "바다에서 솟은 응회구 분화구. 정상 능선에서 일출봉의 분화구를 내려다보세요.",
    "은빛 억새가 물결치는 오름. 소원 제단에서 7단 돌탑을 쌓아보세요.",
    "곶자왈 숲을 지나 백록담 화구호에 닿았습니다. 섬 전체가 발아래 펼쳐집니다.",
];

function init(ctx: ScriptContext<DirectorProps>, props?: DirectorProps): DirectorState {
    const g = game();
    if (g.regions.length === 0 && Array.isArray(props?.regions)) g.regions = props!.regions!;
    const st: DirectorState = { region: -2, sinceReport: 0, finale: false, flagsSeen: {} };
    states.set(ctx.entityId, st);
    return st;
}

function progress(): string {
    const g = game();
    const lit = g.beacons.filter(Boolean).length;
    return `감귤 ${g.tangerine.harvested}/${g.tangerine.total} · 돌탑 ${g.stone.level}/${g.stone.levels}단 · `
        + `해녀 보물 ${g.haenyeo.found}/${g.haenyeo.total} · 절경 스탬프 ${lit}/6`;
}

export function onInit(ctx: ScriptContext<DirectorProps>, props: DirectorProps): void {
    init(ctx, props);
    const g = game();
    const r0 = g.regions[0];
    const h0 = r0 ? jejuHeight(r0.x, r0.z) : 0;
    ctx.log(`=== JEJU OLLE: 섬의 숨결 === 지역 ${g.regions.length}곳, 시작 지점(협재) 지형고 ${h0.toFixed(2)}m`);
    ctx.log(`진행: ${progress()}`);
}

export function onUpdate(ctx: ScriptContext<DirectorProps>, dtRaw: number, props: DirectorProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx, props);
    const dt = safeDt(dtRaw);
    const g = game();
    const p = g.cam.pos;
    if (!Number.isFinite(p[0]) || !Number.isFinite(p[2])) return;

    // 지역 판정 (히스테리시스: 현재 지역보다 20m 이상 더 가까운 지역이 있거나, 반경+20m 밖으로 나가야 전환)
    let best = -1;
    let bd = Infinity;
    g.regions.forEach((r, i) => {
        const d = Math.hypot(r.x - p[0], r.z - p[2]);
        if (d < bd) { bd = d; best = i; }
    });
    let region = bd <= REGION_RADIUS ? best : -1;
    const cur = st.region >= 0 ? g.regions[st.region] : undefined;
    if (cur) {
        const dc = Math.hypot(cur.x - p[0], cur.z - p[2]);
        if (dc <= REGION_RADIUS + REGION_HYSTERESIS && (region === -1 || dc - bd < REGION_HYSTERESIS)) region = st.region;
    }
    // 빠른 이동 중에 지나가는 지역은 안내하지 않는다 (도착한 뒤 목적지만 판정)
    if (!g.flying && region !== st.region) {
        if (region >= 0 && st.region !== -2) {
            announce(ctx, `📍 ${region + 1}. ${g.regions[region].name} — ${GUIDE[region] ?? ""}`);
        } else if (region >= 0) {
            ctx.log(`📍 시작: ${g.regions[region].name} — ${GUIDE[region] ?? ""}`);
        }
        st.region = region;
        g.region = region;
    }

    // 주기 리포트
    st.sinceReport += dt;
    if (st.sinceReport >= Math.max(5, finite(props?.reportEverySec, 30))) {
        st.sinceReport = 0;
        ctx.log(`[진행] ${progress()}`);
    }

    // 피날레
    const done = ["tangerineDone", "stoneDone", "haenyeoDone", "photoDone"];
    if (!st.finale && done.every((f) => g.flags[f])) {
        st.finale = true;
        announce(ctx, "🌺 [섬의 숨결] 4종 미니게임을 모두 완료했습니다! 제주 올레의 모든 숨결을 느끼셨습니다. 고맙수다!");
    }
}

export function onHotReload(ctx: ScriptContext<DirectorProps>, props: DirectorProps): void {
    if (!states.has(ctx.entityId)) init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<DirectorProps>): void {
    states.delete(ctx.entityId);
}
