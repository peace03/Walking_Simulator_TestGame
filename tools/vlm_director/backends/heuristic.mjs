// 결정적 로컬 비주얼 디렉터: 영역 통계의 부족분이 가장 큰 결함을 골라 그 결함의 다음 처방을 낸다.
// 같은 입력이면 같은 출력이다. 롤백된 처방은 다시 쓰지 않는다.
import { WEIGHTS } from "../metrics.mjs";

const scale = (v, k) => (Array.isArray(v) ? v.map((x) => x * k) : v * k);
const set = (component, field, value) => ({ component, field, value });
const mul = (s, component, field, k) => set(component, field, scale(s[component][field], k));
const add = (s, component, field, d) => set(component, field, s[component][field] + d);
const vec = (s, component, field, k) => set(component, field, s[component][field].map((x, i) => x * k[i]));

/** 결함 정의: loss 는 점수에서 잃은 점(가중치 단위), moves 는 시도 순서대로의 처방. */
export const DEFECTS = [
    {
        id: "water_not_emerald",
        label: "얕은 바다가 에메랄드빛이 아님",
        loss: ({ terms }) => WEIGHTS.emerald_water * (0.45 * (1 - terms.water_hue) + 0.35 * (1 - terms.water_saturation) + 0.2 * (1 - terms.water_brightness)),
        evidence: (m) => `얕은 바다 hue ${fmt(m.shallow_water.hue_deg, 0)}°(목표 160~180), 채도 ${fmt(m.shallow_water.saturation)}(≥0.55), 휘도 중앙값 ${fmt(m.shallow_water.median)}`,
        moves: [
            { id: "water.emerald_optics", summary: "청록 산란 강화 + 적색 흡수 증가", make: (s) => [
                set("WaterSurface", "scatter_color", [0.0, 0.42, 0.34]),
                mul(s, "WaterSurface", "scatter_strength", 1.6),
                vec(s, "WaterSurface", "absorption_rgb", [1.4, 0.8, 1.6]),
            ] },
            { id: "water.less_reflection", summary: "하늘 반사 약화로 물 본연색 노출", make: (s) => [
                mul(s, "WaterSurface", "reflection_strength", 0.6),
                mul(s, "WaterSurface", "wave_height_m", 0.6),
            ] },
            { id: "water.scatter_boost", summary: "산란 세기 추가 증가", make: (s) => [mul(s, "WaterSurface", "scatter_strength", 1.5)] },
            { id: "water.saturation_grade", summary: "AgX 채도 소폭 증가", make: (s) => [add(s, "PostProcessVolume", "tonemap_saturation", 0.12)] },
        ],
    },
    {
        id: "too_bright",
        label: "노출 과다(하이라이트 날림)",
        loss: ({ terms }, m) => (m.all.median > 0.48 || terms.tone_clipping < 1 ? WEIGHTS.tone / 4 * (3 - (m.all.median > 0.48 ? terms.tone_median : 1) - terms.tone_clipping - (m.all.p95 > 0.82 ? terms.tone_highlight : 1)) : 0),
        evidence: (m) => `휘도 중앙값 ${fmt(m.all.median)}, p95 ${fmt(m.all.p95)}, 클리핑 ${fmt(m.all.clipped_ratio * 100)}%`,
        moves: [
            { id: "exposure.down", summary: "노출 -0.4 EV", make: (s) => [add(s, "PostProcessVolume", "exposure_ev", -0.4)] },
            { id: "exposure.down_small", summary: "노출 -0.2 EV + 블룸 감소", make: (s) => [add(s, "PostProcessVolume", "exposure_ev", -0.2), mul(s, "PostProcessVolume", "bloom_intensity", 0.5)] },
        ],
    },
    {
        id: "too_dark",
        label: "노출 부족(암부 뭉개짐)",
        loss: ({ terms }, m) => (m.all.median < 0.48 ? WEIGHTS.tone / 4 * (3 - terms.tone_median - terms.tone_crush - terms.tone_highlight) : 0),
        evidence: (m) => `휘도 중앙값 ${fmt(m.all.median)}, p95 ${fmt(m.all.p95)}, 암부 ${fmt(m.all.crushed_ratio * 100)}%`,
        moves: [
            { id: "exposure.up", summary: "노출 +0.4 EV", make: (s) => [add(s, "PostProcessVolume", "exposure_ev", 0.4)] },
            { id: "exposure.up_small", summary: "노출 +0.2 EV", make: (s) => [add(s, "PostProcessVolume", "exposure_ev", 0.2)] },
        ],
    },
    {
        id: "hazy_air",
        label: "대기 원근이 뿌옇거나 하늘이 탁함",
        loss: ({ terms }) => (WEIGHTS.aerial / 3) * (3 - terms.sky_blue - terms.far_color - terms.far_contrast),
        evidence: (m) => `하늘 B-R ${m.sky.pixels ? fmt(m.sky.rgb[2] - m.sky.rgb[0]) : "n/a"}, 원경 채도 ${m.far.pixels ? fmt(m.far.chroma) : "n/a"}, 원경 대비 ${m.far.pixels ? fmt(m.far.p95 - m.far.p05) : "n/a"}`,
        moves: [
            { id: "air.clear_fog", summary: "볼류메트릭 안개·Mie 산란 감소", make: (s) => [
                mul(s, "PostProcessVolume", "fog_density", 0.35),
                mul(s, "SkyAtmosphere", "mie_scattering", 0.6),
            ] },
            { id: "air.less_aerial", summary: "대기 원근 세기 완화 + 구름 감소", make: (s) => [
                mul(s, "PostProcessVolume", "aerial_perspective_strength", 0.65),
                add(s, "SkyAtmosphere", "cloud_coverage", -0.12),
            ] },
            { id: "air.bluer_sky", summary: "Rayleigh 청색 산란 강화", make: (s) => [vec(s, "SkyAtmosphere", "rayleigh_scattering", [0.9, 1.05, 1.25])] },
        ],
    },
    {
        id: "flat_sand_rock",
        label: "백사장/현무암 대비·색이 부자연스러움",
        loss: ({ terms }) => (WEIGHTS.sand_basalt / 3) * (3 - terms.sand_brightness - terms.sand_warmth - terms.rock_contrast),
        evidence: (m) => (m.sand.pixels ? `백사장 휘도 ${fmt(m.sand.median)}(0.52~0.72), 온기 R-B ${fmt(m.sand.rgb[0] - m.sand.rgb[2])}(0.05~0.18), 대비 p95-p05 ${fmt(m.sand.p95 - m.sand.p05)}(≥0.5)` : "백사장 픽셀 없음"),
        moves: [
            { id: "contrast.agx", summary: "AgX 대비 증가 + GTAO 강화", make: (s) => [add(s, "PostProcessVolume", "tonemap_contrast", 0.12), add(s, "PostProcessVolume", "gtao_intensity", 0.2)] },
            { id: "sand.warmth", summary: "태양·화이트밸런스 색온도 보정", make: (s, m) => {
                const warm = m.sand.pixels && m.sand.rgb[0] - m.sand.rgb[2] > 0.18;
                return [
                    vec(s, "DirectionalLight", "color", warm ? [0.99, 1.04, 1.12] : [1.0, 0.98, 0.94]),
                    vec(s, "PostProcessVolume", "white_balance", warm ? [0.96, 1.0, 1.05] : [1.04, 1.0, 0.96]),
                ];
            } },
            { id: "contrast.sun", summary: "직사광 강화(그림자 대비)", make: (s) => [mul(s, "DirectionalLight", "intensity_lux", 1.12)] },
        ],
    },
];

function fmt(v, digits = 2) {
    return v === undefined ? "n/a" : v.toFixed(digits);
}

export function createHeuristicBackend() {
    return {
        name: "local-heuristic",
        async diagnose({ metrics, score, warnings, state, history }) {
            const failed = new Set(history.filter((h) => !h.keep).map((h) => h.moveId));
            const defects = DEFECTS.map((d) => ({ d, loss: d.loss(score, metrics) }))
                .filter((x) => x.loss > 0.05)
                .sort((a, b) => b.loss - a.loss);
            const exposureWarning = warnings.find((w) => w.warnings.some((x) => x !== "flat_contrast"));
            if (exposureWarning) {
                const want = exposureWarning.warnings.includes("overexposed") ? "too_bright" : "too_dark";
                defects.sort((a, b) => (b.d.id === want) - (a.d.id === want));
            }
            const diagnosis = defects.map(({ d, loss }) => ({ id: d.id, label: d.label, lost_points: Number(loss.toFixed(2)), evidence: d.evidence(metrics) }));
            // 아직 한 번도 손대지 않은 결함을 먼저 본 뒤, 남은 회전은 손실이 큰 순서로 다음 처방을 쓴다.
            const touched = new Set(history.map((h) => h.defectId));
            const ordered = [...defects.filter((x) => !touched.has(x.d.id) && x.loss >= 2), ...defects];
            for (const { d } of ordered) {
                const used = new Set(history.filter((h) => h.defectId === d.id).map((h) => h.moveId));
                const move = d.moves.find((m) => !used.has(m.id)) ?? d.moves.find((m) => !failed.has(m.id));
                if (move) return { diagnosis, defectId: d.id, moveId: move.id, summary: move.summary, changes: move.make(state, metrics) };
            }
            return { diagnosis, defectId: null, moveId: null, summary: "처방 소진", changes: [] };
        },
    };
}
