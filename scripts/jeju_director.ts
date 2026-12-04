// 게임 디렉터: 지역 진입 안내, 주기적 진행 리포트, 4종 미니게임 전체 완료 피날레.
import type { ScriptContext, UiNode } from "@yunreal/sdk";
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
    /** 마지막으로 그린 HUD 내용. 바뀔 때만 ctx.ui.draw 를 다시 보낸다. */
    hudKey: string;
    /** 설정 메뉴 키 엣지 검출 */
    keys: Record<string, boolean>;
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
    const st: DirectorState = { region: -2, sinceReport: 0, finale: false, flagsSeen: {}, hudKey: "", keys: {} };
    states.set(ctx.entityId, st);
    return st;
}

function progress(): string {
    const g = game();
    const lit = g.beacons.filter(Boolean).length;
    return `감귤 ${g.tangerine.harvested}/${g.tangerine.total} · 돌탑 ${g.stone.level}/${g.stone.levels}단 · `
        + `해녀 보물 ${g.haenyeo.found}/${g.haenyeo.total} · 절경 스탬프 ${lit}/6`;
}

const WHITE: [number, number, number, number] = [1, 1, 1, 1];
const PANEL: [number, number, number, number] = [0, 0, 0, 0.38];

// ---------------------------------------------------------------- ECR-U08 설정 메뉴 (O)
// 엔진이 바로 적용하는 키(색약 필터·UI 크기·볼륨·FPS 제한)와 게임이 읽는 키(camera.*, photo.dof)를 같은 메뉴에서 바꾼다.
interface SettingItem { key: string; label: string; values: unknown[]; names: string[] }
const SETTINGS: SettingItem[] = [
    { key: "camera.head_bob", label: "카메라 흔들림", values: [true, false], names: ["켬", "끔"] },
    { key: "camera.fov_kick", label: "달리기 시야 넓힘", values: [true, false], names: ["켬", "끔"] },
    { key: "photo.dof", label: "포토 모드 배경 흐림", values: [false, true], names: ["끔", "켬"] },
    { key: "accessibility.color_filter", label: "색각 보정", values: ["off", "protanopia", "deuteranopia", "tritanopia"],
      names: ["끔", "적색약", "녹색약", "청색약"] },
    { key: "ui.scale", label: "글자·HUD 크기", values: [1, 1.25, 1.5, 0.75], names: ["100%", "125%", "150%", "75%"] },
    { key: "audio.master_volume", label: "전체 볼륨", values: [1, 0.7, 0.4, 0], names: ["100%", "70%", "40%", "음소거"] },
    { key: "video.max_fps", label: "최대 FPS", values: [0, 60, 30], names: ["제한 없음", "60", "30"] },
];

function keyPressed(ctx: ScriptContext<DirectorProps>, st: DirectorState, key: string): boolean {
    const down = ctx.isKeyDown(key), was = st.keys[key] === true;
    st.keys[key] = down;
    return down && !was;
}

function settingIndex(ctx: ScriptContext<DirectorProps>, it: SettingItem): number {
    const v = ctx.settings.get<unknown>(it.key, it.values[0]);
    return Math.max(0, it.values.findIndex((x) => x === v));
}

function updateSettingsMenu(ctx: ScriptContext<DirectorProps>, st: DirectorState): void {
    const g = game();
    let changed = false;
    if (keyPressed(ctx, st, "o")) {
        g.settingsOpen = !g.settingsOpen;
        changed = true;
    }
    SETTINGS.forEach((it, i) => {
        if (!keyPressed(ctx, st, String(i + 1)) || !g.settingsOpen) return;
        const next = it.values[(settingIndex(ctx, it) + 1) % it.values.length];
        if (it.key === "accessibility.color_filter") ctx.settings.set("accessibility.color_filter_mode", "correct");
        // FPS 제한은 vsync 를 꺼야 적용된다. '제한 없음'으로 돌아오면 엔진 기본(vsync 켬)으로 되돌린다.
        if (it.key === "video.max_fps") ctx.settings.set("video.vsync", next === 0);
        if (!ctx.settings.set(it.key, next)) ctx.log(`[설정] ${it.key} 저장 실패`);
        changed = true;
    });
    if (!changed) return;
    if (!g.settingsOpen) {
        ctx.ui.remove("settings");
        return;
    }
    ctx.ui.draw("settings", {
        type: "stack", anchor: [0.5, 0.5], gap: 10, padding: 28, background: [0.05, 0.07, 0.1, 0.82], cornerRadius: 12,
        children: [
            { type: "text", text: "설정  (숫자 키로 바꾸기 · O 키로 나가기)", fontSize: 34, color: WHITE },
            ...SETTINGS.map((it, i): UiNode => ({
                type: "text", fontSize: 28, color: [1, 0.95, 0.85, 1],
                text: `[${i + 1}] ${it.label}: ${it.names[settingIndex(ctx, it)]}`,
            })),
        ],
    });
}

/** 플레이어 위치에서 상호작용 반경 안의 가장 가까운 대상 (walker 의 routeInteract 와 같은 기준). */
function nearestInteract(): { id: string; label: string; pos: [number, number, number] } | null {
    const g = game();
    const p = g.cam.pos;
    let best = null, bd = Infinity;
    for (const id in g.interactables) {
        const it = g.interactables[id];
        if (g.frame - it.frame > 2) continue;
        const d = Math.hypot(it.pos[0] - p[0], it.pos[1] - p[1], it.pos[2] - p[2]);
        if (d <= it.radius && d < bd) { bd = d; best = it; }
    }
    return best ? { id: best.id, label: best.label, pos: best.pos } : null;
}

const HUD_IDS = ["hud", "hud_compass", "hud_help", "hud_prompt"];

/** ECR-U01 HUD: 지역·진행도, 나침반(6개 지역), 상호작용 프롬프트, 조작 안내. 포토 모드에서는 숨긴다. */
function drawHud(ctx: ScriptContext<DirectorProps>, st: DirectorState): void {
    const g = game();
    const near = g.photoMode ? null : nearestInteract();
    const region = st.region >= 0 ? g.regions[st.region]?.name ?? "" : "제주 올레";
    const key = [g.photoMode, region, progress(), near?.id ?? "", near?.label ?? ""].join("|");
    if (key === st.hudKey) return;
    st.hudKey = key;
    if (g.photoMode) {
        for (const id of HUD_IDS) ctx.ui.remove(id);
        return;
    }
    // 요소마다 따로 그린다. 루트는 화면에 붙지만, 화면 크기 패널 하나에 담으면 그 패널이 ui.scale 배로 커져
    // 125%·150% 에서 아래 안내가 화면 밖으로 나가고 나침반이 치우친다.
    ctx.ui.draw("hud", { type: "stack", anchor: [0, 0], offset: [28, 24], gap: 4, padding: 12, background: PANEL, cornerRadius: 8,
                         children: [{ type: "text", text: region, fontSize: 30, color: WHITE },
                                    { type: "text", text: progress(), fontSize: 22, color: [1, 0.93, 0.75, 1] }] });
    ctx.ui.draw("hud_compass", { type: "compass", anchor: [0.5, 0], offset: [0, 20], size: [640, 44],
        markers: g.regions.map((r, i) => ({ worldPos: [r.x, jejuHeight(r.x, r.z), r.z], label: `${i + 1} ${r.name.split(" ")[0]}`,
                                            color: i === st.region ? [1, 0.75, 0.2, 1] : [1, 1, 1, 0.85] })) });
    ctx.ui.draw("hud_help", { type: "text", anchor: [0, 1], offset: [28, -24], fontSize: 20, color: [1, 1, 1, 0.85], background: PANEL,
        padding: 8, cornerRadius: 6, text: "WASD 이동 · Shift 달리기 · Space 점프 · F 상호작용 · P 포토 · 1~6 이동 · G 투어 · T 시간대 · O 설정" });
    if (near) ctx.ui.draw("hud_prompt", { type: "worldPrompt", worldPos: [near.pos[0], near.pos[1] + 1.2, near.pos[2]], text: `[F] ${near.label}`, fontSize: 26 });
    else ctx.ui.remove("hud_prompt");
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
    drawHud(ctx, st);
    updateSettingsMenu(ctx, st);
}

export function onHotReload(ctx: ScriptContext<DirectorProps>, props: DirectorProps): void {
    const st = states.get(ctx.entityId);
    if (st) { st.hudKey = st.hudKey ?? ""; st.keys = {}; } else init(ctx, props);
}

export function onDestroy(ctx: ScriptContext<DirectorProps>): void {
    states.delete(ctx.entityId);
    // 메뉴가 열린 채 소멸하면 보이지 않는 메뉴가 1~6 빠른 이동을 막는다.
    game().settingsOpen = false;
    for (const id of [...HUD_IDS, "settings"]) ctx.ui.remove(id);
}
