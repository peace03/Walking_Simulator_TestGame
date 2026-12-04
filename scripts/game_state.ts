// 모든 스크립트가 공유하는 게임 상태 (단일 QuickJS 컨텍스트의 globalThis.__jejuGame).
// 각 스크립트는 esbuild 로 따로 번들되므로 이 모듈 코드는 복제되지만 상태 객체는 하나다.
import type { Transform, Vec3 } from "@yunreal/sdk";

export interface Region {
    name: string;
    x: number;
    z: number;
    lookX: number;
    lookZ: number;
    beaconX: number;
    beaconZ: number;
}

export interface Interactable {
    id: string;
    pos: Vec3;
    radius: number;
    label: string;
    frame: number;
}

export interface CameraPose {
    pos: Vec3;
    yaw: number;
    pitch: number;
    vel: Vec3;
    yawVel: number;
    pitchVel: number;
    updates: number;
}

export interface JejuGame {
    version: number;
    frame: number;
    time: number;
    cam: CameraPose;
    region: number;
    regions: Region[];
    photoMode: boolean;
    zoom: number;
    touring: boolean;
    /** 빠른 이동 비행 중. walker_camera 가 쓰고 디렉터가 읽는다. */
    flying: boolean;
    /** 설정 메뉴(ECR-U08)가 열려 있으면 숫자 키를 메뉴가 쓴다. 디렉터가 쓰고 walker 가 읽는다. */
    settingsOpen?: boolean;
    /** 이번 걷기 프레임의 충돌 캡슐 이동 요청. walker_camera 가 쓰고 player_body 가 소비한다. */
    body?: { x: number; y: number; z: number; vx: number; vz: number; teleport: boolean } | null;
    interactSeq: number;
    shutterSeq: number;
    todSeq: number;
    /** 0 = 낮, 1 = 노을·해질녘. time_of_day 가 쓰고 등대 빔 등이 읽는다. */
    dusk: number;
    claims: Record<string, number>;
    interactables: Record<string, Interactable>;
    tangerine: { harvested: number; total: number };
    stone: { phase: "idle" | "active" | "done"; level: number; levels: number; topY: number; swingAxis: [number, number] };
    haenyeo: { found: number; total: number };
    beacons: boolean[];
    flags: Record<string, boolean>;
    rewardY: Record<string, number>;
    events: string[];
}

const VERSION = 4;

function createGame(): JejuGame {
    return {
        version: VERSION,
        frame: 0,
        time: 0,
        cam: { pos: [0, 0, 0], yaw: 0, pitch: 0, vel: [0, 0, 0], yawVel: 0, pitchVel: 0, updates: 0 },
        region: -1,
        regions: [],
        photoMode: false,
        zoom: 0,
        touring: false,
        flying: false,
        interactSeq: 0,
        shutterSeq: 0,
        todSeq: 0,
        dusk: 0,
        claims: {},
        interactables: {},
        tangerine: { harvested: 0, total: 12 },
        stone: { phase: "idle", level: 0, levels: 7, topY: 0, swingAxis: [1, 0] },
        haenyeo: { found: 0, total: 8 },
        beacons: [false, false, false, false, false, false],
        flags: {},
        rewardY: {},
        events: [],
    };
}

export function game(): JejuGame {
    const g = globalThis as unknown as { __jejuGame?: JejuGame };
    const cur = g.__jejuGame;
    if (!cur || typeof cur !== "object") {
        g.__jejuGame = createGame();
    } else if (!(finite(cur.version, 0) >= VERSION)) {
        // 구버전 상태: 진행도를 보존한 채 새 필드만 채운다(병합 마이그레이션).
        // 버전이 더 높은(신버전 모듈이 만든) 상태는 구버전 모듈이 절대 덮어쓰지 않는다.
        g.__jejuGame = Object.assign(createGame(), cur, { version: VERSION });
    }
    return g.__jejuGame!;
}

/**
 * 스크립트 모듈별 엔티티 상태 Map. 엔진은 핫 리로드 때 모듈을 새로 평가하고 onHotReload 만 호출하므로,
 * 모듈 스코프 Map 대신 globalThis 에 보관해야 진행도(감귤 수확, 보트 위치, 카메라 위치)가 보존된다.
 */
export function persistentStates<T>(key: string): Map<number, T> {
    const g = globalThis as unknown as Record<string, unknown>;
    const cur = g[key];
    if (cur instanceof Map) return cur as Map<number, T>;
    const m = new Map<number, T>();
    g[key] = m;
    return m;
}

// ---------------------------------------------------------------- 수학 유틸
export function finite(v: unknown, fallback: number): number {
    return typeof v === "number" && Number.isFinite(v) ? v : fallback;
}

export function clamp(v: number, lo: number, hi: number): number {
    return v < lo ? lo : v > hi ? hi : v;
}

export function lerp(a: number, b: number, t: number): number {
    return a + (b - a) * t;
}

export function smooth01(t: number): number {
    const c = clamp(t, 0, 1);
    return c * c * (3 - 2 * c);
}

export function dist3(a: Vec3, b: Vec3): number {
    return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

export function safeDt(dt: number): number {
    return Number.isFinite(dt) && dt > 0 ? Math.min(dt, 0.1) : 0;
}

export function isFiniteVec(v: Vec3): boolean {
    return Number.isFinite(v[0]) && Number.isFinite(v[1]) && Number.isFinite(v[2]);
}

/** NaN/무한대가 섞인 Transform 은 기록하지 않는다. */
export function safeTransform(t: Transform): Transform | undefined {
    return isFiniteVec(t.position) && isFiniteVec(t.rotation_euler_deg) && isFiniteVec(t.scale) ? t : undefined;
}

/** 카메라(로컬 -Z 정면) yaw/pitch(도) -> 월드 정면 벡터. R = Ry(yaw) * Rx(pitch). */
export function forwardFromYawPitch(yawDeg: number, pitchDeg: number): Vec3 {
    const y = (yawDeg * Math.PI) / 180;
    const p = (pitchDeg * Math.PI) / 180;
    return [-Math.cos(p) * Math.sin(y), Math.sin(p), -Math.cos(p) * Math.cos(y)];
}

/** 방위 벡터 (dx,dz) 를 바라보는 카메라 yaw. */
export function yawToward(dx: number, dz: number): number {
    return (Math.atan2(-dx, -dz) * 180) / Math.PI;
}

// ---------------------------------------------------------------- 상호작용
/** 매 프레임 호출: 플레이어가 F 를 누르면 가장 가까운 대상이 claim 을 받는다. */
export function offerInteract(id: string, pos: Vec3, radius: number, label: string): void {
    const g = game();
    g.interactables[id] = { id, pos, radius, label, frame: g.frame };
}

export function withdrawInteract(id: string): void {
    delete game().interactables[id];
}

/** claim 이 있으면 소비하고 true. */
export function takeClaim(id: string): boolean {
    const g = game();
    if (g.claims[id] !== undefined) {
        delete g.claims[id];
        return true;
    }
    return false;
}

/** 로그와 화면 토스트(ECR-U01)로 알린다. ui 가 없는 헤드리스에서는 로그만 남는다. */
export function announce(ctx: { log(m: string): void; ui?: { toast(t: string, o?: { seconds?: number }): boolean } },
                         message: string): void {
    const g = game();
    g.events.push(message);
    if (g.events.length > 32) g.events.shift();
    ctx.log(message);
    ctx.ui?.toast(message, { seconds: 5 });
}
