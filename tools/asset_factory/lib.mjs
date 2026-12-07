// run.mjs 의 순수 함수 (엔진 없이 테스트한다).
export const VIEWS = ["hero", "orbit_front", "orbit_right", "orbit_back", "orbit_left", "top_down"];

/** 슬롯별 극단값 텍스처. 판정은 evaluateProbe 가 재질 점유 픽셀 안에서 한다. */
export const PROBES = {
    albedo: { rgb: [255, 0, 255] },
    normal: { rgb: [218, 128, 218] },
    metallic_roughness: { rgb: [0, 10, 255] },
    emissive: { rgb: [0, 255, 0] },
    occlusion: { rgb: [0, 0, 0] },
};

export function probeDocument(doc, slot, texturePath) {
    const out = structuredClone(doc);
    out.textures[slot] = { ...out.textures[slot], path: texturePath };
    return out;
}

const differs = (a, b, i, channels, threshold = 6) => channels.some((c) => Math.abs(a.data[i + c] - b.data[i + c]) > threshold);
const luma = (img, i) => 0.2126 * img.data[i] + 0.7152 * img.data[i + 1] + 0.0722 * img.data[i + 2];

/** 재질이 화면에서 차지한 픽셀: albedo 프로브가 albedo AOV 를 바꾼 곳 (RGBA 바이트 오프셋 목록). */
export function footprint(base, probed) {
    if (base.width !== probed.width || base.height !== probed.height) throw new Error("이미지 크기가 다릅니다.");
    const at = [];
    for (let i = 0; i < base.data.length; i += 4) if (differs(base, probed, i, [0, 1, 2])) at.push(i);
    return at;
}

/**
 * 슬롯 판정. base/shot/repeat 는 {lit, albedo, normal, roughness_metallic} 디코드 이미지.
 * value 의 단위: albedo = 화면 점유 비율, normal·MR·emissive = 점유 픽셀 중 변한 비율, occlusion = 점유 픽셀 평균 휘도 변화(0~255).
 */
export function evaluateProbe(slot, mask, base, shot, repeat) {
    const share = (a, b, test) => (mask.length ? mask.filter((i) => test(a, b, i)).length / mask.length : 0);
    if (slot === "albedo") {
        const pixels = base.albedo.width * base.albedo.height;
        const value = mask.length / pixels;
        const noise = footprint(base.albedo, repeat.albedo).length / pixels;
        return { value, noise, bound: value > Math.max(0.002, noise * 3) };
    }
    if (slot === "normal" || slot === "metallic_roughness") {
        const [aov, channels] = slot === "normal" ? ["normal", [0, 1, 2]] : ["roughness_metallic", [1, 2]];
        const test = (a, b, i) => differs(a, b, i, channels);
        const value = share(base[aov], shot[aov], test);
        const noise = share(base[aov], repeat[aov], test);
        return { value, noise, bound: value > 0.5 && value > noise * 3 };
    }
    if (slot === "emissive") { // 초록 발광: 점유 픽셀의 lit 이 초록 쪽으로 옮겨가야 한다
        const greener = (a, b, i) => b.data[i + 1] - b.data[i] - (a.data[i + 1] - a.data[i]) > 20;
        const value = share(base.lit, shot.lit, greener);
        const noise = share(base.lit, repeat.lit, greener);
        return { value, noise, bound: value > 0.5 && value > noise * 3 };
    }
    const delta = (other) => mask.reduce((sum, i) => sum + luma(other, i) - luma(base.lit, i), 0) / Math.max(1, mask.length);
    const value = delta(shot.lit);
    const noise = Math.abs(delta(repeat.lit));
    return { value, noise, bound: value < -3 && -value > noise * 3 };
}

export const materialWarning = (line) => /\bMaterial '.*\.yun\.mat\.json'|Material texture (skipped|upload failed)/.test(line);
export const errorLine = (line) => /Vulkan Validation:|NVRHI Error|VUID-|\[(error|critical)\]|Validation Error/i.test(line);

/** 카메라(-Z 전방, euler YXZ)가 eye 에서 target 을 보는 포즈. */
export function lookAt(eye, target) {
    const d = target.map((v, i) => v - eye[i]);
    const deg = 180 / Math.PI;
    return {
        position: eye,
        rotation_euler_deg: [Math.atan2(d[1], Math.hypot(d[0], d[2])) * deg, Math.atan2(-d[0], -d[2]) * deg, 0],
    };
}

const firstNode = (env, meshName) => {
    const node = env.nodes.find((n) => env.meshes[n.mesh]?.name === meshName);
    if (!node) throw new Error(`환경 glTF 에 ${meshName} 배치가 없습니다.`);
    return node;
};
const yawOf = (node) => 2 * Math.atan2(node.rotation?.[1] ?? 0, node.rotation?.[3] ?? 1);
/** 노드 로컬 (x, y, z) -> 월드 */
const toWorld = (node, [x, y, z]) => {
    const a = yawOf(node), s = node.scale?.[0] ?? 1;
    return [
        node.translation[0] + s * (x * Math.cos(a) + z * Math.sin(a)),
        node.translation[1] + s * y,
        node.translation[2] + s * (-x * Math.sin(a) + z * Math.cos(a)),
    ];
};

/** 협재의 첫 돌하르방·초가를 대상으로 한 6방위 bounds 와 눈높이 시점. */
export function captureTargets(env, camera) {
    const statue = firstNode(env, "hareubang_0");
    const house = firstNode(env, "house_0");
    const box = (node, [hx, hz], top) => ({
        bounds_min: [node.translation[0] - hx, node.translation[1] - 0.05, node.translation[2] - hz],
        bounds_max: [node.translation[0] + hx, node.translation[1] + top, node.translation[2] + hz],
    });
    const packs = [
        { name: "hareubang", ...box(statue, [0.65, 0.65], 2.5) },
        { name: "choga", ...box(house, [4.4, 4.0], 3.6) },
    ];
    const houseMaterials = ["choga_thatch", "choga_stone", "choga_wood", "choga_rope", "choga_hanji"];
    const { position, rotation_euler_deg } = camera.components.Transform;
    const eye = [
        { name: "hareubang_face", materials: ["hareubang"], pose: lookAt(toWorld(statue, [0, 1.7, 2.1]), toWorld(statue, [0, 1.25, 0])) },
        { name: "choga_front", materials: houseMaterials, pose: lookAt(toWorld(house, [1.8, 1.65, 6.4]), toWorld(house, [0, 1.35, 0])) },
        { name: "spawn", materials: [], pose: { position, rotation_euler_deg } },
    ];
    return { packs, eye };
}

export function percentile(values, q) {
    if (!values.length) throw new Error("표본이 없습니다.");
    const sorted = [...values].sort((a, b) => a - b);
    return sorted[Math.min(sorted.length - 1, Math.ceil(q * sorted.length) - 1 < 0 ? 0 : Math.ceil(q * sorted.length) - 1)];
}

const stats = (v) => ({ p50: percentile(v, 0.5), p95: percentile(v, 0.95), max: Math.max(...v) });

/** 표본 {view, cpu, gpu, passes} 요약. frame_ms = max(cpu, gpu). */
export function frameSummary(samples, budgetMs) {
    const frame = samples.map((s) => Math.max(s.cpu, s.gpu));
    const views = [...new Set(samples.map((s) => s.view))].map((view) => {
        const mine = samples.filter((s) => s.view === view);
        return { view, ...stats(mine.map((s) => Math.max(s.cpu, s.gpu))), gpu_p50: percentile(mine.map((s) => s.gpu), 0.5) };
    });
    const passes = {};
    for (const s of samples)
        for (const p of s.passes ?? []) {
            const name = p.name ?? p.pass_name;
            (passes[name] ??= []).push(p.gpu_ms ?? p.gpu_time_ms ?? 0);
        }
    return {
        n: samples.length,
        frame_ms: stats(frame),
        cpu_ms: stats(samples.map((s) => s.cpu)),
        gpu_ms: stats(samples.map((s) => s.gpu)),
        over_budget: frame.filter((v) => v > budgetMs).length,
        worst_view_p95: Math.max(...views.map((v) => v.p95)),
        views,
        passes: Object.fromEntries(Object.entries(passes).map(([k, v]) => [k, percentile(v, 0.5)])),
    };
}
