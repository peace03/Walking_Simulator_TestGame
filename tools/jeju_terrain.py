"""제주도 해석적 지형 함수 (scripts/jeju_terrain.ts 와 수식·상수가 완전히 같아야 함).

좌표계: +X = 동쪽, +Z = 남쪽, +Y = 위. 단위는 미터(실제 제주의 약 1:50).
numpy 배열과 파이썬 스칼라 모두 받는다. 수식을 바꾸면 TS 쪽도 똑같이 바꾸고
`python tools/jeju_terrain.py` 로 양쪽 오차(< 1e-4 m)를 확인한다.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

# ---- 섬 실루엣 (1,600m x 920m 타원) ----
ISLAND_CX = -40.0
ISLAND_A = 800.0
ISLAND_B = 460.0
SHORE_SCALE = 470.0          # (1 - d) -> 해안에서 내륙까지 거리(m) 근사
SEA_FLOOR = -16.0
SHORE_H = -0.8
SEA_LEVEL = 0.0
LAKE_LEVEL = 128.5           # 백록담 호수면

# ---- 6대 지형 중심 ----
HALLA = (0.0, 0.0)
SEONGSAN = (610.0, -35.0)
SAEBYEOL = (-255.0, 75.0)
SEOPJI = (415.0, 225.0)
HYEOPJAE = (-465.0, 165.0)
BIYANG = (-640.0, -110.0)
ORCHARD = (-120.0, 235.0)
# 섬 곳곳의 작은 오름 (x, z, 반경, 높이)
SMALL_OREUMS = ((-380.0, -150.0, 40.0, 16.0), (180.0, -220.0, 45.0, 20.0), (300.0, 70.0, 36.0, 15.0),
                (-150.0, -300.0, 42.0, 14.0), (420.0, -240.0, 38.0, 17.0), (90.0, 345.0, 30.0, 11.0),
                (250.0, -60.0, 28.0, 12.0))


def _ss(e0, e1, x):
    """GLSL smoothstep (e0 > e1 도 허용)."""
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _g(x, z, cx, cz, r):
    dx = (x - cx) / r
    dz = (z - cz) / r
    return np.exp(-(dx * dx + dz * dz))


def jeju_height(x, z):
    x = np.asarray(x, dtype=np.float64)
    z = np.asarray(z, dtype=np.float64)

    # 1) 해안선: 타원 + 저주파 굴곡 + 성산 쪽 동해안 당김 + 섭지코지 곶 돌출
    u = (x - ISLAND_CX) / ISLAND_A
    v = z / ISLAND_B
    d = np.sqrt(u * u + v * v)
    th = np.arctan2(v, u)
    d = d * (1.0 + 0.030 * np.sin(3.0 * th + 0.7) + 0.022 * np.sin(5.0 * th + 1.9)
             + 0.012 * np.sin(11.0 * th + 0.4))
    d = d + 0.13 * np.exp(-(th / 0.32) ** 2)
    d = d + 0.09 * _g(x, z, 520.0, 330.0, 130.0)
    s = (1.0 - d) * SHORE_SCALE

    # 2) 기본 단면: 바다 쪽은 -16m 해저까지 완만 하강, 육지 쪽은 완만한 상승
    sea = SHORE_H + (SEA_FLOOR - SHORE_H) * (1.0 - np.exp(np.minimum(s, 0.0) / 85.0))
    land = SHORE_H + 3.4 * (1.0 - np.exp(-np.maximum(s, 0.0) / 26.0)) + 0.016 * np.maximum(s, 0.0)
    h = np.where(s < 0.0, sea, land)
    land_w = _ss(0.0, 60.0, s)

    # 3) 낮은 기복 (육지에만)
    und = (1.7 * np.sin(x * 0.0131 + 0.5) * np.cos(z * 0.0167 + 1.3)
           + 0.9 * np.sin(x * 0.0307 + z * 0.0229 + 2.1)
           + 0.45 * np.sin(x * 0.0711 - z * 0.0533 + 0.4))
    h = h + und * land_w

    # 4) 한라산 순상 화산 + 정상 원추 + 백록담 분화구
    r0 = np.sqrt((x - HALLA[0]) ** 2 + (z - HALLA[1]) ** 2)
    h = h + 100.0 * np.exp(-(r0 / 175.0) ** 2) + 52.0 * np.exp(-(r0 / 62.0) ** 2)
    qc = (r0 / 27.0) ** 2
    h = h - 36.0 * np.exp(-qc * qc) + 7.5 * np.exp(-((r0 - 29.0) / 9.0) ** 2)
    # 방사형 침식 골짜기
    a0 = np.arctan2(z - HALLA[1], x - HALLA[0])
    gw = _ss(35.0, 70.0, r0) * _ss(240.0, 150.0, r0)
    h = h + 2.6 * gw * np.sin(11.0 * a0 + r0 * 0.045) * np.sin(5.0 * a0 - r0 * 0.02 + 1.3)
    for ox, oz, orad, oh in SMALL_OREUMS:
        h = h + oh * _g(x, z, ox, oz, orad) * land_w

    # 5) 성산일출봉 응회구 (평평한 정상 + 가파른 사면 + 분화구)
    r1 = np.sqrt((x - SEONGSAN[0]) ** 2 + (z - SEONGSAN[1]) ** 2)
    q1 = (r1 / 66.0) ** 2
    q1c = (r1 / 33.0) ** 2
    h = h + 69.0 * np.exp(-q1 * q1) - 29.0 * np.exp(-q1c * q1c)
    # 분화구 테두리(r~39m)의 톱니형 응회암 능선
    a1 = np.arctan2(z - SEONGSAN[1], x - SEONGSAN[0])
    rimw = np.exp(-(((r1 - 39.0) / 6.0) ** 2))
    t1 = np.maximum(np.sin(12.0 * a1 + 0.7), 0.0)
    t2 = np.maximum(np.sin(7.0 * a1 + 2.1), 0.0)
    h = h + rimw * (4.8 * t1 * t1 + 2.2 * t2 - 1.5)

    # 6) 새별오름
    h = h + 28.0 * _g(x, z, SAEBYEOL[0], SAEBYEOL[1], 78.0)

    # 7) 섭지코지 해안 절벽 대지
    ex = (x - 450.0) / 1.2
    ez = (z - 258.0)
    r2 = np.sqrt(ex * ex + ez * ez)
    mesa = 20.5 + 1.2 * np.sin(x * 0.05) * np.cos(z * 0.043) - 0.035 * (x - 450.0)
    h = h + (mesa - h) * _ss(96.0, 80.0, r2)

    # 8) 서귀포 감귤 과수원 남향 경사지
    h = h + 9.0 * _g(x, z, ORCHARD[0], ORCHARD[1] - 25.0, 125.0)

    # 9) 협재 해변 평탄화 (백사장)
    wb = _g(x, z, HYEOPJAE[0], HYEOPJAE[1] + 20.0, 150.0)
    beach_target = 0.9 + 0.018 * np.maximum(z - 150.0, 0.0)
    h = h + (beach_target - h) * (0.75 * wb)

    # 10) 협재 에메랄드 라군 (-0.4 ~ -2.5m) + 비양도 해협
    e1 = np.sqrt(((x + 600.0) / 275.0) ** 2 + ((z - 108.0) / 64.0) ** 2)
    lag = -0.4 - 2.1 * _ss(0.90, 0.30, e1)
    b1 = _ss(1.0, 0.78, e1)
    h = h + (lag - h) * b1
    e2 = np.sqrt(((x + 700.0) / 210.0) ** 2 + ((z + 90.0) / 140.0) ** 2)
    strait = -3.0 - 4.5 * _ss(0.85, 0.2, e2)
    b2 = _ss(1.0, 0.6, e2)
    h = h + (strait - h) * b2

    # 11) 비양도 소섬
    h = h + 22.0 * _g(x, z, BIYANG[0], BIYANG[1], 34.0)

    return h


def jeju_normal(x, z, eps=0.05):
    """중심 차분 노멀 (+Y 위)."""
    hx = (jeju_height(x + eps, z) - jeju_height(x - eps, z)) / (2 * eps)
    hz = (jeju_height(x, z + eps) - jeju_height(x, z - eps)) / (2 * eps)
    n = np.stack([-hx, np.ones_like(hx), -hz], axis=-1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


# ---- Python <-> TypeScript 일치 검증 ----
def verify_against_ts(root: Path, tol=1e-4) -> float:
    rng = np.random.default_rng(7)
    pts = np.concatenate([
        np.array([HALLA, SEONGSAN, SAEBYEOL, SEOPJI, HYEOPJAE, BIYANG, ORCHARD, (-478.0, 178.0)]),
        np.stack([rng.uniform(-1100, 1100, 400), rng.uniform(-700, 700, 400)], axis=1),
    ])
    ts = (root / "scripts" / "jeju_terrain.ts").resolve().as_uri()
    js = ("import {jejuHeight} from '%s';"
          "const pts=JSON.parse(require('fs').readFileSync(0,'utf8'));"
          "console.log(JSON.stringify(pts.map(p=>jejuHeight(p[0],p[1]))));") % ts
    js = "import {createRequire} from 'module';const require=createRequire(import.meta.url);" + js
    out = subprocess.run(["node", "--input-type=module", "-e", js], input=json.dumps(pts.tolist()),
                         capture_output=True, text=True, check=True)
    ts_h = np.array(json.loads(out.stdout))
    py_h = jeju_height(pts[:, 0], pts[:, 1])
    err = float(np.max(np.abs(ts_h - py_h)))
    assert err < tol, f"Python/TS 지형 높이 불일치: max err {err}"
    return err


if __name__ == "__main__":
    for name, p in [("한라산", HALLA), ("성산", SEONGSAN), ("새별오름", SAEBYEOL), ("섭지코지", SEOPJI),
                    ("협재", HYEOPJAE), ("비양도", BIYANG), ("과수원", ORCHARD)]:
        print(f"{name:6s} {p} -> {float(jeju_height(*p)):.2f} m")
    print("TS 최대 오차:", verify_against_ts(Path(__file__).resolve().parents[1]))
