// 외부 VLM 어댑터: 요청 JSON 을 stdin 으로 넘기고 stdout 의 응답 JSON 을 읽는다.
// API 키는 그 명령의 환경 변수에만 두며 이 저장소·로그·리포트에는 남기지 않는다.
//
// 요청: { prompt, images:[{view, path}], review_report, profile, metrics, score, warnings,
//         state: {Component: {...}}, allowed: {"Component.field": [min,max]}, history:[...] }
// 응답: { diagnosis:[{id,label,evidence}], summary, defectId?, moveId?,
//         changes:[{component, field, value}] }
import { spawn } from "node:child_process";

export function createCommandBackend(command) {
    if (!command) throw new Error("--backend command 에는 --backend-cmd 가 필요합니다.");
    return {
        name: "external-command",
        diagnose(request) {
            return new Promise((resolve, reject) => {
                const child = spawn(command, { shell: true, stdio: ["pipe", "pipe", "inherit"], timeout: 600000 });
                let out = "";
                child.stdout.setEncoding("utf8");
                child.stdout.on("data", (c) => (out += c));
                child.on("error", reject);
                child.on("close", (code) => {
                    if (code !== 0) return reject(new Error(`VLM 어댑터 명령 실패 (exit ${code})`));
                    try {
                        const reply = JSON.parse(out);
                        if (!Array.isArray(reply.changes)) throw new Error("changes 배열이 없습니다.");
                        resolve({ diagnosis: [], summary: "", defectId: "vlm", moveId: `vlm-${request.history.length + 1}`, ...reply });
                    } catch (e) {
                        reject(new Error(`VLM 어댑터 응답 해석 실패: ${e.message}`));
                    }
                });
                child.stdin.end(JSON.stringify(request));
            });
        },
    };
}
