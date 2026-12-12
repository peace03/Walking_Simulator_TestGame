"""YunReal FoliageField 산포(engine/render/pbr/src/foliage_scatter.cpp)의 파이썬 거울.

엔진은 종마다 지터 격자(셀 하나에 후보 하나, 난수 5개를 고정 순서로 뽑음)를 깔고 높이·경사·마스크 규칙으로 거른다.
같은 시드·밀도·지형 크기면 후보 위치가 바이트 단위로 같으므로, 생성기는 후보를 미리 알고
"남길 후보가 있는 마스크 픽셀만" 칠해 나무 하나하나의 위치를 고를 수 있다(충돌·감귤 열매 위치도 여기서 나온다).

거울이 따르는 엔진 규칙 (다르면 tools/test_tools.py 의 고정값 테스트와 엔진 instance 수 비교가 깨진다):
- Rng = SplitMix64 시드 + Xoshiro256++ (engine/core/src/rng.cpp), next_f32 = (u64 >> 40) / 2^24
- 종 si 의 시드 = field.seed * 0x9E3779B97F4A7C15 + si + 1
- 셀 크기 = f32(sqrt(1 / density)) (예산 4 * max_instances 셀 이하일 때), 셀 순서 iz 바깥 / ix 안쪽
- 셀마다 x, z, yaw, scale, bits 순으로 뽑고, 거부돼도 다음 셀의 난수는 밀리지 않는다
- 마스크 픽셀 = min(int(clamp(x / extent_x) * W), W - 1) (최근접, 행 0 = 지형 로컬 z = 0)
"""
from __future__ import annotations

import math

import numpy as np

M64 = (1 << 64) - 1
GOLDEN = 0x9E3779B97F4A7C15


def _splitmix(x):
    x = (x + GOLDEN) & M64
    z = x
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M64
    return x, z ^ (z >> 31)


def rng_stream(seed: int, count: int) -> np.ndarray:
    """Rng(seed) 의 next_u64() 처음 count 개 (uint64)."""
    x = seed & M64
    s = []
    for _ in range(4):
        x, v = _splitmix(x)
        s.append(v)
    s0, s1, s2, s3 = s
    out = np.empty(count, np.uint64)
    for i in range(count):
        r = (s0 + s3) & M64
        out[i] = (((r << 23) | (r >> 41)) + s0) & M64
        t = (s1 << 17) & M64
        s2 ^= s0
        s3 ^= s1
        s1 ^= s2
        s0 ^= s3
        s2 ^= t
        s3 = ((s3 << 45) | (s3 >> 19)) & M64
    return out


def _f32(u64: np.ndarray) -> np.ndarray:
    return (u64 >> np.uint64(40)).astype(np.float32) * np.float32(1.0 / 16777216.0)


def species_cell(density: float, area_m2: float, max_instances: int) -> float:
    density = float(np.float32(density))  # 씬 JSON 값이 f32 로 읽힌다
    cells = area_m2 * density
    budget = 4.0 * max_instances
    return float(np.float32(math.sqrt((cells / budget if cells > budget else 1.0) / density)))


def candidates(field_seed: int, species_index: int, density: float, scale_range, extent, max_instances: int):
    """종 하나의 모든 격자 후보 (지형 로컬 x, z 와 yaw, scale, seed). extent = (extent_x, extent_z) [m].
    배열 순서 = 셀 순서 (iz * nx + ix). valid = 지형 안 (엔진은 밖이면 버린다). area_min/max 는 쓰지 않는다(전체 지형)."""
    ex, ez = (np.float32(v) for v in extent)
    cell = np.float32(species_cell(density, float(ex) * float(ez), max_instances))
    nx = int(math.ceil(float(np.float32(ex / cell))))
    nz = int(math.ceil(float(np.float32(ez / cell))))
    seed = (field_seed * GOLDEN + species_index + 1) & M64
    r = rng_stream(seed, nx * nz * 5).reshape(nz * nx, 5)
    iz, ix = np.divmod(np.arange(nz * nx), nx)
    x = (ix.astype(np.float32) + _f32(r[:, 0])) * cell
    z = (iz.astype(np.float32) + _f32(r[:, 1])) * cell
    yaw = _f32(r[:, 2]) * np.float32(6.28318530718)
    lo, hi = np.float32(min(scale_range)), np.float32(max(scale_range))
    scale = lo + (hi - lo) * _f32(r[:, 3])
    bits = (r[:, 4] >> np.uint64(32)).astype(np.uint32)
    return {"x": x, "z": z, "yaw": yaw, "scale": scale, "seed": bits, "valid": (x < ex) & (z < ez),
            "cell": float(cell), "nx": nx, "nz": nz}


def mask_pixel(x, z, extent, size):
    """후보 위치 -> (px, py) 와 픽셀 경계까지의 거리(픽셀 단위, f32 반올림 여유 판단용)."""
    w, h = size
    ex, ez = (np.float32(v) for v in extent)
    fu = np.clip(np.asarray(x, np.float32) / ex, 0, 1) * np.float32(w)
    fv = np.clip(np.asarray(z, np.float32) / ez, 0, 1) * np.float32(h)
    px = np.minimum(fu.astype(np.int64), w - 1)
    py = np.minimum(fv.astype(np.int64), h - 1)
    edge = np.minimum(np.minimum(fu - np.floor(fu), np.ceil(fu) - fu), np.minimum(fv - np.floor(fv), np.ceil(fv) - fv))
    return px, py, edge
