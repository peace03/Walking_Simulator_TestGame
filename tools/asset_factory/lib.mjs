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

/** 상대 메시 경로를 프로젝트 폴더 이름을 거치는 문자열로 바꿔, 다른 프로젝트 사본의 씬과 캐시 키가 겹치지 않게 한다. */
export function isolateMeshPaths(scene, dirName) {
    const out = structuredClone(scene);
    for (const entity of out.entities) {
        const renderer = entity.components.MeshRenderer;
        if (renderer?.mesh?.startsWith("../assets/")) renderer.mesh = `../../${dirName}/${renderer.mesh.slice(3)}`;
    }
    return out;
}

/**
 * 시점마다 카메라 엔티티를 하나씩 넣은 씬. render.profile_frame 의 camera_entity 로 고르면 시점을 바꿀 때
 * scene.patch 가 필요 없다(패치는 카메라만 옮겨도 다음 프레임에 월드 에셋을 다시 올려 수 초가 걸린다).
 */
export function withPoseCameras(scene, poses, cameraId) {
    const out = structuredClone(scene);
    const { Transform, Camera } = out.entities.find((e) => e.id === cameraId).components;
    const ids = poses.map(({ position, rotation_euler_deg }, i) => { // review pack 포즈의 다른 키는 씬 파서가 거부한다
        const id = `perf_cam_${i}`;
        out.entities.push({ id, name: id, tags: [], components: { Transform: { ...Transform, position, rotation_euler_deg }, Camera: { ...Camera, primary: false } } });
        return id;
    });
    return { scene: out, ids };
}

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
    const houseMaterials = ["choga_thatch", "choga_stone", "choga_stone_damp", "choga_gap", "choga_wood", "choga_rope", "choga_hanji"];
    const { position, rotation_euler_deg } = camera.components.Transform;
    const eye = [
        { name: "hareubang_face", materials: ["hareubang"], pose: lookAt(toWorld(statue, [0, 1.7, 2.1]), toWorld(statue, [0, 1.25, 0])) },
        { name: "choga_front", materials: houseMaterials, pose: lookAt(toWorld(house, [1.8, 1.65, 6.4]), toWorld(house, [0, 1.35, 0])) },
        { name: "spawn", materials: [], pose: { position, rotation_euler_deg } },
        // 실험 C: 눈 근접(밝은 점 확인), 초가 원경(지붕 줄 격자), 벽 근접(돌 쌓기)
        { name: "hareubang_eyes", materials: [], pose: lookAt(toWorld(statue, [0, 1.57, 0.95]), toWorld(statue, [0, 1.53, 0])) },
        { name: "choga_far", materials: [], pose: lookAt(toWorld(house, [9, 4.2, 24]), toWorld(house, [0, 1.6, 0])) },
        { name: "choga_wall", materials: [], pose: lookAt(toWorld(house, [7.2, 1.5, 2.4]), toWorld(house, [3.3, 0.95, 0])) },
    ];
    return { packs, eye };
}

/**
 * capture_views.mjs 의 에셋 시점(--views asset): 눈높이·근접 시점과, review pack 6방위를 대신하는 고정 궤도 시점.
 * 실험 C 의 6방위는 엔진이 bounds 로 포즈를 정해 엔진마다 달라질 수 있어, 전후 비교는 고정 포즈로 한다.
 */
export function assetViews(env, camera) {
    const { eye } = captureTargets(env, camera);
    const statue = firstNode(env, "hareubang_0");
    const house = firstNode(env, "house_0");
    const orbit = (name, node, radius, height, focus, top) => [
        ...[["orbit_front", 0], ["orbit_right", 90], ["orbit_back", 180], ["orbit_left", 270]].map(([view, deg]) => {
            const a = (deg * Math.PI) / 180;
            return { name: `${name}/${view}`, pose: lookAt(toWorld(node, [Math.sin(a) * radius, height, Math.cos(a) * radius]), toWorld(node, [0, focus, 0])) };
        }),
        { name: `${name}/top_down`, pose: lookAt(toWorld(node, [0, top, top * 0.12]), toWorld(node, [0, 0, 0])) },
    ];
    return [
        ...eye.filter((v) => v.name !== "spawn").map((v) => ({ name: `eye/${v.name}`, pose: v.pose })),
        ...orbit("hareubang", statue, 4.2, 2.0, 1.2, 6.5),
        ...orbit("choga", house, 12.5, 4.5, 1.6, 15),
    ];
}

export function percentile(values, q) {
    if (!values.length) throw new Error("표본이 없습니다.");
    const sorted = [...values].sort((a, b) => a - b);
    return sorted[Math.min(sorted.length - 1, Math.ceil(q * sorted.length) - 1 < 0 ? 0 : Math.ceil(q * sorted.length) - 1)];
}

const stats = (v) => ({ p50: percentile(v, 0.5), p95: percentile(v, 0.95), max: Math.max(...v) });

/** 엔진 hitch_count 의 기준 (frame_report.hpp kHitchThresholdMs). 예산 16.67ms 보다 약간 엄격하다. */
export const HITCH_MS = 16.6;
const MAX_FRAMES_PER_CALL = 600;

/**
 * 현재 시점에서 frames 개 프레임 시간을 잰다. 결과는 표본 묶음 목록.
 * render.profile_frame 의 다중 프레임(frames_sampled·p50_ms·p95_ms·max_ms·hitch_count)을 우선 쓰고,
 * 응답에 frames_sampled 가 없거나 요청과 다르면(구버전 엔진) 1프레임 호출 반복으로 폴백한다.
 * 두 방식의 프레임 시간 정의가 다르다: 다중 = 파이프라인 연속 프레임의 벽시계 시간, 단일 = max(cpu, gpu).
 */
export async function profileView(client, frames, camera) {
    const view = camera ? { camera_entity: camera } : {};
    const groups = [];
    const exact = (r) => ({ cpu: r.total_cpu_ms, gpu: r.total_gpu_ms, passes: r.passes, size: [r.width, r.height], validation_errors: r.validation_errors });
    for (let left = frames; left > 0; left -= MAX_FRAMES_PER_CALL) {
        const n = Math.min(left, MAX_FRAMES_PER_CALL);
        if (n > 1) {
            const r = await client.call("render.profile_frame", { frames: n, ...view });
            if (r.frames_sampled === n) {
                groups.push({ mode: "multi", n, p50: r.p50_ms, p95: r.p95_ms, max: r.max_ms, over: r.hitch_count, ...exact(r) });
                continue;
            }
        }
        const times = [];
        let last;
        for (let i = 0; i < n; i++) {
            last = await client.call("render.profile_frame", { frames: 1, ...view });
            times.push(Math.max(last.total_cpu_ms, last.total_gpu_ms));
        }
        groups.push({ mode: "single", n, ...stats(times), over: times.filter((v) => v > HITCH_MS).length, ...exact(last) });
    }
    return groups;
}

/**
 * 묶음 {view, n, p50, p95, max, over, gpu, passes} 요약. 원시 표본이 없으므로 전체 백분위는 범위로 말한다:
 * 전체 p95 는 묶음 p95 의 최솟값과 최댓값 사이에 있다. 또 16.6ms 초과가 5% 이하면 전체 p95 ≤ 16.6ms 다.
 */
export function frameSummary(groups, budgetMs) {
    const n = groups.reduce((s, g) => s + g.n, 0);
    const over = groups.reduce((s, g) => s + g.over, 0);
    const p50s = groups.map((g) => g.p50), p95s = groups.map((g) => g.p95);
    const views = [...new Set(groups.map((g) => g.view))].map((view) => {
        const mine = groups.filter((g) => g.view === view);
        return {
            view, p50: percentile(mine.map((g) => g.p50), 0.5), p95: Math.max(...mine.map((g) => g.p95)),
            max: Math.max(...mine.map((g) => g.max)), over: mine.reduce((s, g) => s + g.over, 0),
            gpu: percentile(mine.map((g) => g.gpu), 0.5),
        };
    });
    const passes = {};
    for (const g of groups)
        for (const p of g.passes ?? []) (passes[p.pass_name ?? p.name] ??= []).push(p.gpu_time_ms ?? p.gpu_ms ?? 0);
    const frame_ms = {
        p50: percentile(p50s, 0.5), p50_min: Math.min(...p50s), p50_max: Math.max(...p50s),
        p95_median: percentile(p95s, 0.5), p95_min: Math.min(...p95s), p95_max: Math.max(...p95s),
        max: Math.max(...groups.map((g) => g.max)),
    };
    return {
        n, frame_ms, over_budget: over,
        pass: frame_ms.p95_max <= budgetMs || over / n <= 0.05,
        worst_view_p95: Math.max(...views.map((v) => v.p95)),
        gpu_ms: stats(groups.map((g) => g.gpu)),   // 묶음마다 1프레임(대기열이 빈 상태의 패스 계측)
        modes: [...new Set(groups.map((g) => g.mode))],
        views,
        passes: Object.fromEntries(Object.entries(passes).map(([k, v]) => [k, percentile(v, 0.5)])),
    };
}
