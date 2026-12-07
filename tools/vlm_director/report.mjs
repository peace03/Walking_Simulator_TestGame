// 실행 결과 -> 전/후 비교 Markdown + PASS/KILL 판정.
import path from "node:path";
import { DEFECTS } from "./backends/heuristic.mjs";
import { WEIGHTS } from "./metrics.mjs";

const f = (v, d = 2) => (v === undefined || v === null ? "n/a" : Number(v).toFixed(d));

/** 남은 결함의 원인 분류(규칙 기반). 패치로 못 줄인 부분을 어느 층에서 풀어야 하는지 표시한다. */
const CATEGORY = {
    water_not_emerald: ["렌더러", "물 광학 파라미터(산란·흡수·반사)로 도달 가능한 색 범위의 한계"],
    hazy_air: ["렌더러", "동적 하늘·대기 원근·안개 합성 결과"],
    too_bright: ["렌더러", "자동 노출 + AgX 조합"],
    too_dark: ["렌더러", "자동 노출 + AgX 조합"],
    flat_sand_rock: ["에셋", "지형/히어로 패치 알베도와 현무암 소품 배치(후처리로는 대비를 만들 수 없음)"],
};

/** MCP 쪽 결손: 루프를 돌리며 남아 있는 제약(소스 확인 + 이번 실행에서 관측). */
export const MCP_GAPS = [
    "render.capture_review_pack 은 영역 마스크(깊이·ID AOV)를 주지 않아 디렉터가 높이맵 광선 행진으로 직접 분할(소품 가림 미반영)",
    "render.profile_frame 은 카메라 인자가 없어 뷰별 프로파일은 scene.patch 로 카메라를 옮겨 측정",
    "scene.patch 는 엔티티를 id 가 아닌 /entities/<index> 로만 지정",
    "scene.save 는 엔진 작업 디렉터리·로드된 씬 폴더에만 저장(out/ 직접 저장 불가)하고, ScriptComponent.module_path 를 절대 경로로 기록",
    "scene.patch 는 settings(environment_hdri 등)를 바꿀 수 없음",
    "render.profile_frame 은 마지막 1프레임 값만 반환, vram_used_mb 는 사용량이 아닌 전체 VRAM",
];

export function remainingDefects(state) {
    return DEFECTS.map((d) => ({ id: d.id, label: d.label, lost: d.loss(state.score, state.metrics), evidence: d.evidence(state.metrics) }))
        .filter((d) => d.lost > 0.05)
        .sort((a, b) => b.lost - a.lost)
        .slice(0, 3)
        .map((d) => ({ ...d, category: CATEGORY[d.id][0], why: CATEGORY[d.id][1] }));
}

export function judge({ r0, final, events, engine, exitCode, target, invariance, saved }) {
    const states = [r0, ...events.flatMap((e) => [e.before, e.after]), final];
    const vkErrors = Math.max(...states.map((s) => s.validationErrors));
    const budget = target.performance.frame_budget_ms;
    const gain = final.score.total - r0.score.total;
    const warnings = Math.max(...states.map((s) => s.warnings));
    const worstMs = Math.max(...states.map((s) => s.frameMs));
    const criteria = [
        { id: "1. 5회전 완주·수동 개입 0·Vulkan 에러 0", ok: events.length >= 5 && vkErrors === 0 && engine.errorLines.length === 0 && engine.validationLayerLoaded && exitCode === 0,
          value: `${events.length}회전, validation_errors ${vkErrors}, 오류 로그 ${engine.errorLines.length}줄, 검증 레이어 ${engine.validationLayerLoaded ? "로드 확인" : "미확인"}, player exit ${exitCode}` },
        { id: "0. review pack 2회 연속 호출 라이브 씬 불변", ok: invariance.ok, value: "invariance.json" },
        { id: "2a. 모든 촬영의 review_report 노출 경고 0", ok: warnings === 0, value: `R0 ${r0.warnings}건 → 최종 ${final.warnings}건, 전체 최대 ${warnings}건` },
        // 수치 문턱은 필요조건일 뿐이다. 시각 향상은 PNG 를 직접 보고 확정한다.
        { id: "2b. 목표 점수 향상(≥5점, 시각 확인 별도)", ok: gain >= 5, value: `${f(r0.score.total)} → ${f(final.score.total)} (+${f(gain)})` },
        { id: `2c. 60 FPS (frame_ms ≤ ${budget})`, ok: worstMs <= budget,
          value: `전체 촬영 최악 ${f(worstMs)}ms · 6뷰 중 최악: R0 ${f(r0.frameMs)}ms → 최종 ${f(final.frameMs)}ms @ ${final.profile.width}x${final.profile.height}, 검증 레이어 OFF (ON 에서는 ${f(r0.profile.validated_frame_ms)} → ${f(final.profile.validated_frame_ms)}ms)` },
        { id: "2d. scene.save 저장·재로드 일치·원본 불변", ok: saved.ok, value: "scene_save.json" },
        { id: "3. 미해결 결함 Top 3 정량 분류", ok: true, value: "아래 표" },
    ];
    return { pass: criteria.every((c) => c.ok), criteria };
}

export function renderReport(run) {
    const { r0, final, events, rel } = run;
    const verdict = judge(run);
    const lines = [];
    const table = (head, rows) => {
        lines.push(`| ${head.join(" | ")} |`, `| ${head.map(() => "---").join(" | ")} |`, ...rows.map((r) => `| ${r.join(" | ")} |`), "");
    };
    const describe = (c) => `\`${c.component}.${c.field}\` ${JSON.stringify(c.from)}→${JSON.stringify(c.value)}`;

    lines.push(`# 협재 해변 VLM 비주얼 디렉터 ${events.length}회전 리포트`, "");
    lines.push(`- 자동 판정(수치): **${verdict.pass ? "PASS" : "KILL"}**`);
    lines.push(`- 진단 백엔드: \`${run.backend}\` · 출력 디렉터리: \`${run.outDir}\``);
    lines.push(`- 목표 프롬프트: ${run.target.prompt}`);
    lines.push(`- 측정 노이즈(R0 재촬영 점수 차) ${f(run.noise, 3)} → keep 최소 이득 ${f(run.minGain, 2)}`, "");

    lines.push("## 성공/킬 기준", "");
    table(["기준", "결과", "실측"], verdict.criteria.map((c) => [c.id, c.ok ? "통과" : "**실패**", c.value]));

    lines.push("## review pack 2회 연속 호출 불변성", "");
    table(["호출", "camera_entity", "camera_applied", "camera_restored", "변경된 엔티티", "main_camera 전→후", "jeju_wind 전→후", "서로 다른 뷰 이미지"],
        run.invariance.calls.map((c) => {
            const pose = (id) => `${JSON.stringify(c.before[id]?.position)}→${JSON.stringify(c.after[id]?.position)}`;
            return [c.call, c.camera_entity, c.camera_applied, c.camera_restored, c.changed_entities.join(", ") || "없음", pose("main_camera"), pose("jeju_wind"), `${c.distinct_view_images}/${c.views}`];
        }));

    lines.push("## scene.save", "", `- 저장·재로드 검증 ${run.saved.ok ? "통과" : "**실패**"}: \`${run.saved.path}\`, 엔티티 ${run.saved.entity_count}/${run.saved.live_entity_count}, 재로드 불일치 ${run.saved.reload_mismatched_entities.length}개, 원본 씬 파일 ${run.saved.original_unchanged ? "불변" : "**변경됨**"}`, "");

    lines.push("## 라운드 요약", "");
    table(
        ["Round", "패치", "점수", "노출 경고", "frame_ms (FPS)", "판정"],
        [
            ["R0", "(초기 상태)", f(r0.score.total), r0.warnings, `${f(r0.frameMs)} (${f(1000 / r0.frameMs, 0)})`, "-"],
            ...events.map((e) => [
                `R${e.round}`,
                `${e.summary}<br>${e.changes.map(describe).join("<br>") || "-"}`,
                `${f(e.before.score.total)} → ${f(e.after.score.total)}`,
                `${e.before.warnings} → ${e.after.warnings}`,
                `${f(e.before.frameMs)} → ${f(e.after.frameMs)} (${f(1000 / e.after.frameMs, 0)})`,
                e.keep ? "**keep**" : `rollback (${e.reasons.join("; ")})`,
            ]),
        ],
    );

    lines.push("## R0 vs 최종 비교", "");
    const m = (s) => s.metrics;
    const rows = [
        ["종합 점수", (s) => f(s.score.total)],
        ...Object.keys(WEIGHTS).map((k) => [`· ${k} (/${WEIGHTS[k]})`, (s) => f(s.score.parts[k])]),
        ["노출 경고", (s) => s.warnings],
        ["얕은 바다 hue(°) / 채도", (s) => `${f(m(s).shallow_water.hue_deg, 0)} / ${f(m(s).shallow_water.saturation)}`],
        ["휘도 중앙값 / p95", (s) => `${f(m(s).all.median)} / ${f(m(s).all.p95)}`],
        ["클리핑 / 암부(%)", (s) => `${f(m(s).all.clipped_ratio * 100)} / ${f(m(s).all.crushed_ratio * 100)}`],
        ["원경 채도 / 대비", (s) => `${f(m(s).far.chroma)} / ${f(m(s).far.p95 - m(s).far.p05)}`],
        ["백사장 휘도 / R-B", (s) => `${f(m(s).sand.median)} / ${f(m(s).sand.rgb?.[0] - m(s).sand.rgb?.[2])}`],
        ["최악 뷰 GPU / CPU ms (검증 OFF)", (s) => `${f(s.profile.gpu_ms)} / ${f(s.profile.cpu_ms)}`],
        ["최악 뷰 frame_ms (검증 ON)", (s) => f(s.profile.validated_frame_ms)],
    ];
    table(["지표", "R0", "최종", ], rows.map(([name, get]) => [name, get(r0), get(final)]));

    lines.push("### 최종 누적 변경 (`final_patch.json`)", "");
    lines.push(...(run.finalPatch.length ? run.finalPatch.map((c) => `- ${describe(c)}`) : ["- 없음"]), "");

    lines.push("## 캡처", "", `- 전/후 대조 시트(왼쪽 R0, 오른쪽 최종, 위부터 ${r0.views.map((v) => v.name).join(", ")}): \`${run.sheet}\``);
    for (const [i, view] of r0.views.entries()) lines.push(`- ${view.name}: R0 \`${rel(view.path)}\` · 최종 \`${rel(final.views[i].path)}\``);
    lines.push(`- 라운드별 전/후: \`${run.outDir}/R<n>_before/\`, \`${run.outDir}/R<n>_after/\` (각 \`review_report.json\`, \`frame_profile.json\`)`, "");

    lines.push("## 미해결 결함 Top 3", "");
    table(["순위", "결함", "분류", "잃은 점수", "정량 근거", "원인"],
        remainingDefects(final).map((d, i) => [i + 1, d.label, d.category, f(d.lost), d.evidence, d.why]));
    lines.push("### MCP 결손(점수에 잡히지 않는 항목)", "", ...MCP_GAPS.map((g) => `- ${g}`), "");
    if (run.engine.errorLines.length) lines.push("## 엔진 오류 로그", "", "```", ...run.engine.errorLines.slice(0, 40), "```", "");
    lines.push(`## 재현`, "", "```powershell", `node ${path.posix.join("tools", "vlm_director", "director.mjs")} --engine-root <YunReal 루트>`, "```", "");
    return { text: lines.join("\n"), verdict };
}
