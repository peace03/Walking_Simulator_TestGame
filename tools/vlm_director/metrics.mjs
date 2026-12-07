// 멀티뷰 PNG 를 영역별 통계로 줄이고(측정), 협재 목표 기준 점수(0~100)를 매긴다(판정).
// 판정은 진단 백엔드와 분리돼 있어, 외부 VLM 이 패치를 제안해도 keep/rollback 기준은 같다.
import { CLASS, CLASS_NAMES } from "./segment.mjs";

const FAR_M = 150;
const luma = (r, g, b) => (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;

class Pool {
    constructor() {
        this.n = 0;
        this.rgb = [0, 0, 0];
        this.chroma = 0;
        this.hist = new Float64Array(256);
    }
    add(r, g, b) {
        this.n++;
        this.rgb[0] += r;
        this.rgb[1] += g;
        this.rgb[2] += b;
        this.chroma += (Math.max(r, g, b) - Math.min(r, g, b)) / 255;
        this.hist[Math.round(luma(r, g, b) * 255)]++;
    }
    percentile(q) {
        let acc = 0;
        for (let i = 0; i < 256; i++) {
            acc += this.hist[i];
            if (acc >= q * this.n && acc > 0) return i / 255;
        }
        return 0;
    }
    summary() {
        if (this.n === 0) return { pixels: 0 };
        const rgb = this.rgb.map((v) => v / this.n / 255);
        const { hue, saturation } = hsv(...rgb);
        let clipped = 0, crushed = 0;
        for (let i = 0; i < 256; i++) {
            if (i / 255 > 0.97) clipped += this.hist[i];
            if (i / 255 < 0.03) crushed += this.hist[i];
        }
        return {
            pixels: this.n,
            rgb,
            hue_deg: hue,
            saturation,
            chroma: this.chroma / this.n,
            p05: this.percentile(0.05),
            median: this.percentile(0.5),
            p95: this.percentile(0.95),
            clipped_ratio: clipped / this.n,
            crushed_ratio: crushed / this.n,
        };
    }
}

export function hsv(r, g, b) {
    const max = Math.max(r, g, b), d = max - Math.min(r, g, b);
    let h = 0;
    if (d > 0) h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return { hue: (h * 60 + 360) % 360, saturation: max > 0 ? d / max : 0 };
}

/** @param {{image:{width,height,data}, mask:{width,height,classes,distance}}[]} views */
export function measure(views) {
    const pools = Object.fromEntries(["all", "far", ...CLASS_NAMES].map((n) => [n, new Pool()]));
    for (const { image, mask } of views) {
        for (let y = 0; y < mask.height; y++) {
            const iy = Math.floor(((y + 0.5) * image.height) / mask.height);
            for (let x = 0; x < mask.width; x++) {
                const ix = Math.floor(((x + 0.5) * image.width) / mask.width);
                const at = (iy * image.width + ix) * 4;
                const [r, g, b] = [image.data[at], image.data[at + 1], image.data[at + 2]];
                const m = y * mask.width + x;
                pools.all.add(r, g, b);
                pools[CLASS_NAMES[mask.classes[m]]].add(r, g, b);
                if (mask.classes[m] !== CLASS.SKY && mask.distance[m] > FAR_M) pools.far.add(r, g, b);
            }
        }
    }
    return Object.fromEntries(Object.entries(pools).map(([k, p]) => [k, p.summary()]));
}

/** a 이하 0, b~c 1, d 이상 0 인 사다리꼴 소속도. */
export const trapezoid = (v, a, b, c, d) => (v <= a || v >= d ? 0 : v < b ? (v - a) / (b - a) : v > c ? (d - v) / (d - c) : 1);
/** a 에서 0, b 에서 1 (a > b 이면 감소). */
export const ramp = (v, a, b) => Math.min(1, Math.max(0, (v - a) / (b - a)));
const mean = (...v) => v.reduce((s, x) => s + x, 0) / v.length;

// 시각 항목만 점수화한다. 성능은 측정 노이즈가 커서 점수에 섞지 않고 decide() 의 게이트로만 쓴다.
export const WEIGHTS = { emerald_water: 30, tone: 25, aerial: 25, sand_basalt: 20 };
const WARNING_PENALTY = 3;

/**
 * @param m measure() 결과  @param warnings review_report.json 의 노출 경고 총수
 * @returns {{total:number, parts:object, terms:object}} terms 는 0~1 세부 항목(진단 근거)
 */
export function scoreMetrics(m, { warnings = 0 } = {}) {
    const water = m.shallow_water, sky = m.sky, far = m.far, sand = m.sand, all = m.all;
    const land = m.sand.pixels ? m.sand : m.land;
    const terms = {
        // 에메랄드/터쿼이즈 160~180°. 190° 대는 육안으로 파란 바다다.
        water_hue: water.pixels ? trapezoid(water.hue_deg, 130, 160, 180, 205) : 0,
        water_saturation: water.pixels ? ramp(water.saturation, 0.1, 0.55) : 0,
        water_brightness: water.pixels ? trapezoid(water.median, 0.15, 0.4, 0.68, 0.9) : 0,
        tone_median: trapezoid(all.median, 0.2, 0.4, 0.56, 0.75),
        tone_clipping: ramp(all.clipped_ratio, 0.03, 0.0),
        tone_crush: ramp(all.crushed_ratio, 0.08, 0.005),
        tone_highlight: trapezoid(all.p95, 0.5, 0.72, 0.92, 0.985),
        sky_blue: sky.pixels ? ramp(sky.rgb[2] - sky.rgb[0], 0.02, 0.25) : 0,
        far_color: far.pixels ? ramp(far.chroma, 0.03, 0.2) : 0,
        far_contrast: far.pixels ? ramp(far.p95 - far.p05, 0.08, 0.4) : 0,
        sand_brightness: sand.pixels ? trapezoid(sand.median, 0.25, 0.52, 0.72, 0.9) : 0,
        sand_warmth: sand.pixels ? trapezoid(sand.rgb[0] - sand.rgb[2], -0.02, 0.05, 0.18, 0.32) : 0,
        rock_contrast: land.pixels ? ramp(land.p95 - land.p05, 0.15, 0.5) : 0,
    };
    const parts = {
        emerald_water: WEIGHTS.emerald_water * (0.45 * terms.water_hue + 0.35 * terms.water_saturation + 0.2 * terms.water_brightness),
        tone: WEIGHTS.tone * mean(terms.tone_median, terms.tone_clipping, terms.tone_crush, terms.tone_highlight),
        aerial: WEIGHTS.aerial * mean(terms.sky_blue, terms.far_color, terms.far_contrast),
        sand_basalt: WEIGHTS.sand_basalt * mean(terms.sand_brightness, terms.sand_warmth, terms.rock_contrast),
    };
    const total = Object.values(parts).reduce((a, b) => a + b, 0) - WARNING_PENALTY * warnings;
    return { total, parts, terms };
}

/** 패치 유지 여부. 점수·노출 경고·프레임 예산·Vulkan 오류 중 하나라도 악화되면 되돌린다. */
export function decide(before, after, { minGain = 0.3, budgetMs = 16.67 } = {}) {
    const reasons = [];
    const gain = after.score.total - before.score.total;
    if (gain < minGain) reasons.push(`점수 이득 ${gain.toFixed(2)} < ${minGain.toFixed(2)}`);
    if (after.warnings > before.warnings) reasons.push(`노출 경고 ${before.warnings} → ${after.warnings}`);
    const limit = Math.max(budgetMs, before.frameMs * 1.05);
    if (after.frameMs > limit) reasons.push(`frame_ms ${after.frameMs.toFixed(2)} > ${limit.toFixed(2)}`);
    if (after.validationErrors > before.validationErrors) reasons.push("Vulkan 검증 오류 증가");
    return { keep: reasons.length === 0, gain, reasons };
}
