// 발소리 음원. proc:footsteps 는 CharacterController 가 있는 엔티티에선 "grounded" 일 때만 울린다.
// 플레이어 캡슐은 지면에서 BODY_LIFT 만큼 떠 있어 grounded 가 아니므로 소리가 나지 않았다 (플레이테스트 피드백).
// 캡슐과 같은 위치를 따라가는 별도 엔티티(CharacterController 없음)에 소리를 두면 엔진이 Transform 이동량으로 보폭을 센다.
import type { ScriptContext } from "@yunreal/sdk";

const BODY_ID = "player_body";

export function onUpdate(ctx: ScriptContext): void {
    const body = ctx.findTransform(BODY_ID);
    if (!body) return;
    const t = ctx.getTransform();
    t.position = [body.position[0], body.position[1], body.position[2]];
    ctx.setTransform(t);
}
