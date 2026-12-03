// 제주 6대 절경 포토 투어 & 봉수대 점화.
// mode "viewfinder": P/C 포토 모드일 때 카메라 앞에 DSLR 브래킷을 띄우고, 셔터(F) 시 가장 가까운 절경을 판정한다.
// mode "beacon": 해당 지역이 촬영되면 봉수대 위로 HDR 불꽃 + 포인트 라이트 + 불씨 파티클이 솟아오른다.
import type { ScriptContext, Transform, Vec3 } from "@yunreal/sdk";
import { announce, clamp, finite, forwardFromYawPitch, game, lerp, safeDt, safeTransform, persistentStates } from "./game_state";
import { jejuHeight } from "./jeju_terrain";

interface PhotoProps {
    mode?: "viewfinder" | "beacon";
    index?: number;
    litY?: number;
    hiddenY?: number;
    region?: string;
    distance?: number;
}

interface PhotoState {
    home: Transform;
    clock: number;
    seenShutter: number;
    updates: number;
    lit: number; // 0..1 점화 애니메이션
}

// 핫 리로드 시에도 상태를 보존하도록 globalThis 에 보관
const states = persistentStates<PhotoState>("__jejuPhotoBeaconStates");
/** 셔터 판정: 절경 목표점까지 최대 거리(m)와 시선 원뿔 반각(도). */
const PHOTO_RANGE = 170;
const PHOTO_HALF_ANGLE = 30;

function init(ctx: ScriptContext<PhotoProps>): PhotoState {
    const st: PhotoState = { home: ctx.getTransform(), clock: 0, seenShutter: game().shutterSeq, updates: 0, lit: 0 };
    states.set(ctx.entityId, st);
    return st;
}

/**
 * 셔터 판정: 시선 벡터와 각 절경 목표점(lookX, 지형고+4m, lookZ) 방향의 내적이 cos(30°) 이상이고
 * 거리 170m 이내인 절경 중 가장 정면에 가까운 곳을 고른다. 하늘·등 뒤를 찍으면 실패한다.
 */
export function pickPhotoTarget(pos: Vec3, yaw: number, pitch: number): { index: number; facing: number; dist: number } {
    const g = game();
    const f = forwardFromYawPitch(yaw, pitch);
    const minFacing = Math.cos((PHOTO_HALF_ANGLE * Math.PI) / 180);
    let best = -1;
    let bestFacing = -2;
    let bestDist = Infinity;
    g.regions.forEach((r, i) => {
        const tx = r.lookX - pos[0];
        const ty = jejuHeight(r.lookX, r.lookZ) + 4 - pos[1];
        const tz = r.lookZ - pos[2];
        const dist = Math.hypot(tx, ty, tz);
        if (!(dist > 1e-3) || dist > PHOTO_RANGE) return;
        const facing = (f[0] * tx + f[1] * ty + f[2] * tz) / dist;
        if (facing >= minFacing && facing > bestFacing) {
            best = i;
            bestFacing = facing;
            bestDist = dist;
        }
    });
    return { index: best, facing: bestFacing, dist: bestDist };
}

function shutter(ctx: ScriptContext<PhotoProps>): void {
    const g = game();
    const pick = pickPhotoTarget(g.cam.pos, g.cam.yaw, g.cam.pitch);
    const best = pick.index;
    if (best < 0) {
        announce(ctx, "[찰칵] 절경이 뷰파인더 안에 없어요 — 1~6 키로 명소로 이동한 뒤 절경 쪽(화면 중앙 30° 이내)을 바라보고 찍어 보세요");
        return;
    }
    const r = g.regions[best];
    if (g.beacons[best]) {
        announce(ctx, `[찰칵] ${r.name} — 이미 스탬프를 받은 절경입니다 (봉수대 점화됨)`);
        return;
    }
    g.beacons[best] = true;
    const n = g.beacons.filter(Boolean).length;
    announce(ctx, `[찰칵! 스탬프 ${n}/6] ${r.name} — 고대 봉수대 #${best + 1} 에 불꽃이 피어오릅니다 🔥`);
    if (n === 6 && !g.flags.photoDone) {
        g.flags.photoDone = true;
        announce(ctx, "[포토 투어 완료] 제주 6대 절경 스탬프 완성! 섬 전역의 봉수대가 밤바다를 밝힙니다");
    }
}

function updateViewfinder(ctx: ScriptContext<PhotoProps>, st: PhotoState, dt: number, props: PhotoProps): void {
    const g = game();
    if (g.shutterSeq !== st.seenShutter) {
        st.seenShutter = g.shutterSeq;
        shutter(ctx);
    }
    const cam = g.cam;
    // 실행 순서 보정: 이번 프레임에 워커가 아직 갱신 전이면 (워커 갱신 횟수 < 내 갱신 횟수) 속도로 1프레임 외삽
    st.updates++;
    const stale = cam.updates < st.updates;
    const k = stale ? dt : 0;
    const pos: Vec3 = [cam.pos[0] + cam.vel[0] * k, cam.pos[1] + cam.vel[1] * k, cam.pos[2] + cam.vel[2] * k];
    const yaw = cam.yaw + cam.yawVel * k;
    const pitch = cam.pitch + cam.pitchVel * k;
    if (!g.photoMode) {
        const tr = safeTransform({ position: [pos[0], pos[1] - 80, pos[2]], rotation_euler_deg: [0, 0, 0], scale: [0.001, 0.001, 0.001] });
        if (tr) ctx.setTransform(tr);
        return;
    }
    const d = clamp(finite(props.distance, 0.6), 0.2, 2);
    const f = forwardFromYawPitch(yaw, pitch);
    const tr = safeTransform({
        position: [pos[0] + f[0] * d, pos[1] + f[1] * d, pos[2] + f[2] * d],
        rotation_euler_deg: [pitch, yaw, 0],
        scale: [d / 0.6, d / 0.6, d / 0.6],
    });
    if (tr) ctx.setTransform(tr);
}

function updateBeacon(ctx: ScriptContext<PhotoProps>, st: PhotoState, dt: number, props: PhotoProps): void {
    const g = game();
    const idx = Math.floor(finite(props.index, 0));
    const litY = finite(props.litY, st.home.position[1]);
    const h = st.home;
    if (!g.beacons[idx]) {
        if (st.lit !== 0) {
            st.lit = 0;
        }
        return; // 씬에서 지면 아래(hiddenY)에 대기
    }
    st.lit = Math.min(1, st.lit + dt / 1.6);
    st.clock += dt;
    const e = 1 - Math.pow(1 - st.lit, 3);
    const flick = 1 + Math.sin(st.clock * 13.0) * 0.06 + Math.sin(st.clock * 23.0 + 1.3) * 0.04;
    const sx = finite(h.scale[0], 1) * lerp(0.15, 1, e) * flick;
    const sy = finite(h.scale[1], 1) * lerp(0.1, 1, e) * (2 - flick);
    const tr = safeTransform({
        position: [h.position[0], litY - 0.3 * (1 - e), h.position[2]],
        rotation_euler_deg: [0, h.rotation_euler_deg[1] + st.clock * 35, Math.sin(st.clock * 3) * 3],
        scale: [sx, sy, sx],
    });
    if (tr) ctx.setTransform(tr);
}

export function onInit(ctx: ScriptContext<PhotoProps>, props: PhotoProps): void {
    init(ctx);
    if (props?.mode === "viewfinder") ctx.log("포토 투어 준비: P/C 로 뷰파인더, F 셔터로 6대 절경 스탬프 & 봉수대 점화");
}

export function onUpdate(ctx: ScriptContext<PhotoProps>, dtRaw: number, props: PhotoProps): void {
    const st = states.get(ctx.entityId) ?? init(ctx);
    const dt = safeDt(dtRaw);
    if ((props?.mode ?? "beacon") === "viewfinder") updateViewfinder(ctx, st, dt, props ?? {});
    else updateBeacon(ctx, st, dt, props ?? {});
}

export function onHotReload(ctx: ScriptContext<PhotoProps>): void {
    if (!states.has(ctx.entityId)) init(ctx);
}

export function onDestroy(ctx: ScriptContext<PhotoProps>): void {
    states.delete(ctx.entityId);
}
