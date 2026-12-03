// 제주도 해석적 지형 함수 — tools/jeju_terrain.py 와 수식·상수가 완전히 같아야 한다.
// 좌표계: +X 동쪽, +Z 남쪽, +Y 위 (미터). `python tools/jeju_terrain.py` 가 양쪽 오차 < 1e-4 m 를 검증한다.

export const ISLAND_CX = -40.0;
export const ISLAND_A = 800.0;
export const ISLAND_B = 460.0;
export const SHORE_SCALE = 470.0;
export const SEA_FLOOR = -16.0;
export const SHORE_H = -0.8;
export const SEA_LEVEL = 0.0;
export const LAKE_LEVEL = 128.5;

export type XZ = readonly [number, number];
export const HALLA: XZ = [0.0, 0.0];
export const SEONGSAN: XZ = [610.0, -35.0];
export const SAEBYEOL: XZ = [-255.0, 75.0];
export const SEOPJI: XZ = [415.0, 225.0];
export const HYEOPJAE: XZ = [-465.0, 165.0];
export const BIYANG: XZ = [-640.0, -110.0];
export const ORCHARD: XZ = [-120.0, 235.0];
/** 섬 곳곳의 작은 오름 [x, z, 반경, 높이] */
export const SMALL_OREUMS: readonly (readonly [number, number, number, number])[] = [
    [-380.0, -150.0, 40.0, 16.0], [180.0, -220.0, 45.0, 20.0], [300.0, 70.0, 36.0, 15.0],
    [-150.0, -300.0, 42.0, 14.0], [420.0, -240.0, 38.0, 17.0], [90.0, 345.0, 30.0, 11.0],
    [250.0, -60.0, 28.0, 12.0],
];

function ss(e0: number, e1: number, x: number): number {
    let t = (x - e0) / (e1 - e0);
    t = t < 0 ? 0 : t > 1 ? 1 : t;
    return t * t * (3.0 - 2.0 * t);
}

function g(x: number, z: number, cx: number, cz: number, r: number): number {
    const dx = (x - cx) / r;
    const dz = (z - cz) / r;
    return Math.exp(-(dx * dx + dz * dz));
}

function sq(v: number): number {
    return v * v;
}

export function jejuHeight(x: number, z: number): number {
    if (!Number.isFinite(x) || !Number.isFinite(z)) return 0.0;

    // 1) 해안선
    const u = (x - ISLAND_CX) / ISLAND_A;
    const v = z / ISLAND_B;
    let d = Math.sqrt(u * u + v * v);
    const th = Math.atan2(v, u);
    d = d * (1.0 + 0.030 * Math.sin(3.0 * th + 0.7) + 0.022 * Math.sin(5.0 * th + 1.9)
        + 0.012 * Math.sin(11.0 * th + 0.4));
    d = d + 0.13 * Math.exp(-sq(th / 0.32));
    d = d + 0.09 * g(x, z, 520.0, 330.0, 130.0);
    const s = (1.0 - d) * SHORE_SCALE;

    // 2) 기본 단면
    const sea = SHORE_H + (SEA_FLOOR - SHORE_H) * (1.0 - Math.exp(Math.min(s, 0.0) / 85.0));
    const land = SHORE_H + 3.4 * (1.0 - Math.exp(-Math.max(s, 0.0) / 26.0)) + 0.016 * Math.max(s, 0.0);
    let h = s < 0.0 ? sea : land;
    const landW = ss(0.0, 60.0, s);

    // 3) 낮은 기복
    const und = 1.7 * Math.sin(x * 0.0131 + 0.5) * Math.cos(z * 0.0167 + 1.3)
        + 0.9 * Math.sin(x * 0.0307 + z * 0.0229 + 2.1)
        + 0.45 * Math.sin(x * 0.0711 - z * 0.0533 + 0.4);
    h = h + und * landW;

    // 4) 한라산 + 백록담
    const r0 = Math.sqrt(sq(x - HALLA[0]) + sq(z - HALLA[1]));
    h = h + 100.0 * Math.exp(-sq(r0 / 175.0)) + 52.0 * Math.exp(-sq(r0 / 62.0));
    const qc = sq(r0 / 27.0);
    h = h - 36.0 * Math.exp(-qc * qc) + 7.5 * Math.exp(-sq((r0 - 29.0) / 9.0));
    // 방사형 침식 골짜기
    const a0 = Math.atan2(z - HALLA[1], x - HALLA[0]);
    const gw = ss(35.0, 70.0, r0) * ss(240.0, 150.0, r0);
    h = h + 2.6 * gw * Math.sin(11.0 * a0 + r0 * 0.045) * Math.sin(5.0 * a0 - r0 * 0.02 + 1.3);
    for (const [ox, oz, orad, oh] of SMALL_OREUMS) {
        h = h + oh * g(x, z, ox, oz, orad) * landW;
    }

    // 5) 성산일출봉
    const r1 = Math.sqrt(sq(x - SEONGSAN[0]) + sq(z - SEONGSAN[1]));
    const q1 = sq(r1 / 66.0);
    const q1c = sq(r1 / 33.0);
    h = h + 69.0 * Math.exp(-q1 * q1) - 29.0 * Math.exp(-q1c * q1c);
    // 분화구 테두리(r~39m)의 톱니형 응회암 능선
    const a1 = Math.atan2(z - SEONGSAN[1], x - SEONGSAN[0]);
    const rimw = Math.exp(-sq((r1 - 39.0) / 6.0));
    const t1 = Math.max(Math.sin(12.0 * a1 + 0.7), 0.0);
    const t2 = Math.max(Math.sin(7.0 * a1 + 2.1), 0.0);
    h = h + rimw * (4.8 * t1 * t1 + 2.2 * t2 - 1.5);

    // 6) 새별오름
    h = h + 28.0 * g(x, z, SAEBYEOL[0], SAEBYEOL[1], 78.0);

    // 7) 섭지코지 절벽 대지
    const ex = (x - 450.0) / 1.2;
    const ez = z - 258.0;
    const r2 = Math.sqrt(ex * ex + ez * ez);
    const mesa = 20.5 + 1.2 * Math.sin(x * 0.05) * Math.cos(z * 0.043) - 0.035 * (x - 450.0);
    h = h + (mesa - h) * ss(96.0, 80.0, r2);

    // 8) 감귤 과수원
    h = h + 9.0 * g(x, z, ORCHARD[0], ORCHARD[1] - 25.0, 125.0);

    // 9) 협재 백사장 평탄화
    const wb = g(x, z, HYEOPJAE[0], HYEOPJAE[1] + 20.0, 150.0);
    const beachTarget = 0.9 + 0.018 * Math.max(z - 150.0, 0.0);
    h = h + (beachTarget - h) * (0.75 * wb);

    // 10) 협재 라군 + 비양도 해협
    const e1 = Math.sqrt(sq((x + 600.0) / 275.0) + sq((z - 108.0) / 64.0));
    const lag = -0.4 - 2.1 * ss(0.90, 0.30, e1);
    h = h + (lag - h) * ss(1.0, 0.78, e1);
    const e2 = Math.sqrt(sq((x + 700.0) / 210.0) + sq((z + 90.0) / 140.0));
    const strait = -3.0 - 4.5 * ss(0.85, 0.2, e2);
    h = h + (strait - h) * ss(1.0, 0.6, e2);

    // 11) 비양도
    h = h + 22.0 * g(x, z, BIYANG[0], BIYANG[1], 34.0);

    return Number.isFinite(h) ? h : 0.0;
}

/** 걷기용 지면 높이: 바다·호수 위에서는 수면 아래로 내려가지 않는다(물 위를 걷는 '해녀 수영' 높이). */
export function walkableHeight(x: number, z: number): number {
    const h = jejuHeight(x, z);
    const r0 = Math.sqrt(x * x + z * z);
    const water = r0 < 40.0 ? LAKE_LEVEL : SEA_LEVEL;
    return Math.max(h, water - 0.9);
}
