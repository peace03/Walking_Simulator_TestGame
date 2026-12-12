// 진단기가 낼 수 있는 변경의 허용 목록과, 변경 -> RFC 6902 패치 변환.
// 외부 VLM 출력도 이 검증을 통과해야만 씬에 적용된다.

/** "Component.field": [min, max] — 배열 필드는 원소마다 같은 범위. */
export const ALLOWED = {
    "PostProcessVolume.exposure_ev": [-3, 3],
    "PostProcessVolume.fog_density": [0, 0.02],
    "PostProcessVolume.aerial_perspective_strength": [0, 2],
    "PostProcessVolume.tonemap_contrast": [0.7, 1.5],
    "PostProcessVolume.tonemap_saturation": [0.7, 1.5],
    "PostProcessVolume.bloom_intensity": [0, 0.3],
    "PostProcessVolume.gtao_intensity": [0, 2],
    "PostProcessVolume.white_balance": [0.7, 1.3],
    "SkyAtmosphere.mie_scattering": [0, 2e-5],
    "SkyAtmosphere.rayleigh_scattering": [1e-6, 8e-5],
    "SkyAtmosphere.cloud_coverage": [0, 1],
    "SkyAtmosphere.sun_intensity": [5, 40],
    "DirectionalLight.intensity_lux": [20000, 250000],
    "DirectionalLight.color": [0, 1],
    "WaterSurface.absorption_rgb": [0.005, 2],
    "WaterSurface.scatter_color": [0, 1],
    "WaterSurface.scatter_strength": [0, 4],
    "WaterSurface.reflection_strength": [0, 1.5],
    "WaterSurface.wave_height_m": [0.05, 1.5],
};

/** 컴포넌트의 편집 대상 엔티티: 보이는 것(visible 이 false 가 아닌 것) 중 첫째. WaterSurface 는 엔진의 '첫 수면'처럼
 * 범위(radius_m·bounds_xz) 없는 바다를 먼저 고른다. 그래서 백록담 원판 수면이 엔티티 순서에 따라 대상이 되는 일이 없다. */
const bounded = (c) => c.radius_m > 0 || Array.isArray(c.bounds_xz);
const editTarget = (sceneDoc, name) => {
    const visible = (e) => e.components[name] && e.components[name].visible !== false;
    const sea = name === "WaterSurface" ? sceneDoc.entities.findIndex((e) => visible(e) && !bounded(e.components[name])) : -1;
    return sea >= 0 ? sea : sceneDoc.entities.findIndex(visible);
};

/** 현재 씬에서 편집 대상 컴포넌트 값만 뽑는다 (진단기 입력). */
export function environmentState(sceneDoc) {
    const state = {};
    const components = new Set(Object.keys(ALLOWED).map((k) => k.split(".")[0]));
    // 엔진은 재구성 때 엔티티 순서를 바꾸므로 키 순서는 컴포넌트 목록 기준으로 고정한다.
    for (const name of components) {
        const index = editTarget(sceneDoc, name);
        if (index >= 0) state[name] = structuredClone(sceneDoc.entities[index].components[name]);
    }
    return state;
}

const sig = (v) => Number(v.toPrecision(5));

/** 허용 목록 검증 + 범위 제한 + 현재 값과 같은 변경 제거. */
export function sanitizeChanges(changes, state) {
    const out = [];
    for (const { component, field, value } of changes ?? []) {
        const range = ALLOWED[`${component}.${field}`];
        const current = state[component]?.[field];
        if (!range || current === undefined) throw new Error(`허용되지 않은 패치 대상: ${component}.${field}`);
        const clamp = (v) => {
            if (typeof v !== "number" || !Number.isFinite(v)) throw new Error(`${component}.${field}: 유한한 수가 아닙니다.`);
            return sig(Math.min(range[1], Math.max(range[0], v)));
        };
        if (Array.isArray(current) !== Array.isArray(value) || (Array.isArray(value) && value.length !== current.length))
            throw new Error(`${component}.${field}: 값 형태가 다릅니다.`);
        const next = Array.isArray(value) ? value.map(clamp) : clamp(value);
        const before = Array.isArray(current) ? current.map(sig) : sig(current);
        if (JSON.stringify(next) !== JSON.stringify(before)) out.push({ component, field, from: before, value: next });
    }
    return out;
}

/** entities 인덱스는 월드 재구성마다 바뀔 수 있으므로 적용 직전의 씬 문서로 계산한다. */
export function toJsonPatch(changes, sceneDoc) {
    return changes.map(({ component, field, value }) => {
        const index = editTarget(sceneDoc, component);
        if (index < 0) throw new Error(`씬에 ${component} 컴포넌트가 없습니다.`);
        return { op: "replace", path: `/entities/${index}/components/${component}/${field}`, value };
    });
}
