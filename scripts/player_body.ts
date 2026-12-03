// 플레이어 충돌 캡슐(CharacterController). walker_camera 가 g.body 에 넣은 요청을 한 번 소비한다.
// 수평 위치는 물리(소품 콜라이더에 막혀 미끄러짐)가, 높이는 walker 의 지형 걷기·점프가 정한다.
// 요청이 없으면(빠른 이동·투어 비행·하강) 캡슐을 끈다.
import type { ScriptContext } from "@yunreal/sdk";
import { game } from "./game_state";

export function onUpdate(ctx: ScriptContext): void {
    const g = game();
    const r = g.body;
    g.body = null;
    ctx.setCharacterEnabled(!!r);
    if (!r) return;
    const t = ctx.getTransform();
    if (r.teleport) {
        t.position[0] = r.x;
        t.position[2] = r.z;
    }
    t.position[1] = r.y;
    ctx.setTransform(t);
    ctx.moveCharacter([r.vx, 0, r.vz]);
}
