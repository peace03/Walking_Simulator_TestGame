// 진입 가능한 초가 실내 감지. 카메라가 실내 상자 안이면 믹서 파라미터 "outdoor" 를 0 으로 내려
// 야외 바람 침대(AmbientLayer, parameter "outdoor")를 줄이고 작은 실내 침대만 남긴다.
// 공간 음원(파도·잎)은 엔진 acoustics 가 벽 박스 콜라이더로 차폐하고 ReverbZone 이 실내 잔향을 입힌다.
import type { ScriptContext } from "@yunreal/sdk";
import { game } from "./game_state";

interface HutProps {
    /** 실내 상자 중심(x, z), 반 폭(x, z), 바닥 y, 천장 y (월드, 축 정렬) */
    cx: number; cz: number; hx: number; hz: number; y0: number; y1: number;
}

let lastOutdoor = -1;

export function onUpdate(ctx: ScriptContext<HutProps>, _dt: number, p: HutProps): void {
    if (!p) return;
    const [x, y, z] = game().cam.pos;
    const inside = Math.abs(x - p.cx) < p.hx && Math.abs(z - p.cz) < p.hz && y > p.y0 && y < p.y1;
    const v = inside ? 0 : 1;
    if (v !== lastOutdoor) {
        lastOutdoor = v;
        ctx.audio.setParameter("outdoor", v);
        game().flags["hutInside"] = inside;
    }
}
