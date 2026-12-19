"""JEJU OLLE: 섬의 숨결 — 월드 전체(HDRI·텍스처·glTF·씬) 결정론적 생성기.

사용법 (프로젝트 루트에서):
    python tools/generate_jeju_world.py            # 전체 생성
    python tools/generate_jeju_world.py --fast     # 텍스처/HDRI 재생성 생략 (메시·씬만)

지형은 tools/gen_terrain_assets.py 가 만든 assets/terrain/ 을 읽는다(terrain.json, 스플랫, 레이어 ORM). 둘 다 다시 만들
때는 gen_terrain_assets.py 를 먼저 돌린다.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jeju_props as P
import jeju_ph as PH  # noqa: E402
import prop_materials as PM  # noqa: E402
import jeju_textures as T  # noqa: E402
import engine2026 as E26  # noqa: E402
from jeju_gltf import GltfBuilder, Mesh, normalize, prism, quat_from_euler_yxz  # noqa: E402
from jeju_terrain import (BIYANG, HALLA, HYEOPJAE, LAKE_LEVEL, ORCHARD, SAEBYEOL, SEA_LEVEL, SEONGSAN,  # noqa: E402
                          SEOPJI, jeju_height, jeju_normal, verify_against_ts)

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
TEX = ASSETS / "textures"
MESHES = ASSETS / "meshes"
ENV = ASSETS / "env"
TEXURI = "../textures/"

# 지형 메시/텍스처가 덮는 코어 영역 (바깥은 해저 스커트)
TX0, TX1, TZ0, TZ1 = -900.0, 800.0, -520.0, 520.0
TERRAIN_TEX = 4096
GRID_X, GRID_Z = 257, 161          # 옛 메시 지형 타일 격자. 히어로 패치 경계(HERO_BOUNDS)만 이 격자로 정한다
# 협재 시작 구역 고해상도 히어로 패치: 타일 2 의 셀 [102,175) x [34,72) 를 4배 세분 + 6cm/텍셀 전용 텍스처
HERO_CELLS = (102, 175, 34, 72)
HERO_SUB = 4
_DX, _DZ = (round((TX0 + TX1) / 2) - TX0) / (GRID_X - 1), (TZ1 - 0.0) / (GRID_Z - 1)
HERO_BOUNDS = (TX0 + HERO_CELLS[0] * _DX, TX0 + HERO_CELLS[1] * _DX, HERO_CELLS[2] * _DZ, HERO_CELLS[3] * _DZ)
HERO_TEX = (4096, 2048)
# 히어로 패치는 본 Terrain(assets/terrain) 위에 얹힌다. Terrain 은 패치 경계에서 HERO_FEATHER_M 안쪽만 구멍을 내고,
# 패치 알베도 알파(MASK)가 경계 HERO_FEATHER_M 띠에서 노이즈로 0 -> 1 이 되어 밑의 Terrain 과 섞인다.
# HERO_LIFT 는 띠에서 두 면이 겹칠 때 패치가 위에 오게 한다(out/hero_boundary/REPORT.md §4).
HERO_FEATHER_M = 6.0
# 백록담 화구호. 수면 LAKE_LEVEL(jeju_terrain), 실제 물가는 r ≈ 17.5m(수심 최대 약 2.4m).
# 수면·반경을 바꾸면 이 표 하나만 고친다: 호수 WaterSurface(build_scene), 호수 바닥 색(bake_region), 식생 제외(scatter·fol_rules)
# 가 모두 여기서 읽는다. 걷기 높이는 scripts/jeju_terrain.ts 의 LAKE_LEVEL·'r < 40m 이면 호수' 규칙이므로 반경은 40m 미만.
# 물가는 방향마다 r 16~18m 이고 r 18.5m 부터는 사방 지형이 수면 위라, 원판 가장자리 페이드(18.5~20m)는 화구벽 속에 묻힌다.
LAKE_RADIUS = 20.0                 # WaterSurface radius_m(호수 중심 HALLA)
LAKE_EDGE_SOFT = 1.5               # WaterSurface edge_softness_m
LAKE_BED_R = 30.0                  # 호수 바닥 색을 칠하는 반경(수면 아래만)
LAKE_CLEAR_SCATTER = (34.0, 0.4)   # 소품·옛 식생 scatter 제외: (반경 m, 수면 위 여유 m)
LAKE_CLEAR_FOLIAGE = (36.0, 0.6)   # FoliageField 잔디·억새 마스크(fol_rules) 제외


def in_lake(x, z, h, clear):
    """(x, z) 가 백록담 제외 구역인지. clear = (반경 m, 수면 위 여유 m). 스칼라·배열 모두."""
    return (np.hypot(x - HALLA[0], z - HALLA[1]) < clear[0]) & (h < LAKE_LEVEL + clear[1])
HERO_LIFT = 0.02

# 낮은 오후 태양(룩뎁): 방위 232°(남서), 고도 15°. 긴 그림자·역광 림라이트·명암 대비를 위해 한낮(고도 48°)보다 낮게 둔다
SUN_BEARING, SUN_ELEV = 232.0, 15.0


def sun_dir():
    b, e = math.radians(SUN_BEARING), math.radians(SUN_ELEV)
    return np.array([math.cos(e) * math.sin(b), math.sin(e), -math.cos(e) * math.cos(b)])


def H(x, z):
    return float(jeju_height(x, z))


def yaw_to(dx, dz):
    """+Z 정면 소품이 (dx,dz) 를 향하게 하는 Ry 각도(도)."""
    return math.degrees(math.atan2(dx, dz))


# ======================================================================================
# 올레길 / 지역 데이터 (TS 쪽은 씬 props 로 전달받는다)
# ======================================================================================
TRAILS = [
    # 협재 해변 → 새별오름 소원 제단
    [(-560, 184), (-520, 186), (-478, 178), (-450, 168), (-420, 162), (-388, 156), (-352, 146),
     (-318, 128), (-288, 116), (-258, 116), (-236, 120)],
    # 새별오름 → 서귀포 감귤 과수원
    [(-236, 120), (-212, 146), (-186, 176), (-160, 204), (-138, 220), (-120, 228)],
    # 과수원 → 한라산 백록담 남쪽 능선
    [(-120, 228), (-88, 206), (-56, 178), (-28, 146), (-4, 112), (8, 82), (6, 48)],
    # 과수원 → 섭지코지
    [(-120, 228), (-62, 246), (8, 260), (90, 266), (170, 260), (250, 248), (320, 236), (372, 230),
     (415, 232), (448, 258), (468, 286)],
    # 섭지코지 → 성산일출봉
    [(415, 232), (446, 180), (480, 122), (514, 62), (540, 14), (556, -16), (566, -34)],
]

# 1~6 빠른 이동 지점: (이름, 순간이동 x,z, 바라볼 x,z, 봉수대 x,z)
REGIONS = [
    ("협재 에메랄드 해변 & 돌담 포구", (-478.0, 178.0), (-432.0, 146.0), (-505.0, 205.0)),
    ("서귀포 감귤 과수원 마을", (-108.0, 222.0), (-130.0, 252.0), (-88.0, 210.0)),
    ("섭지코지 등대 & 주상절리 절벽", (418.0, 240.0), (482.0, 300.0), (402.0, 214.0)),
    # 테두리 바깥(r>40)에 서면 눈앞 능선이 화면을 가린다 -> 능선 마루에서 분화구 건너편을 내려다본다
    ("성산일출봉 분화구 전망대", (576.0, -18.0), (630.0, -46.0), (565.0, -58.0)),
    ("새별오름 억새 언덕 & 소원 돌탑", (-226.0, 128.0), (-255.0, 78.0), (-255.0, 75.0)),
    ("한라산 백록담 & 곶자왈 숲길", (2.0, 31.0), (0.0, 0.0), (0.0, -33.0)),
]
START = dict(pos=(-478.0, 178.0), bearing=50.0, pitch=-1.5)

# 가이드 드론 투어 순환 경로 (중복 웨이포인트·180° 급선회 없이 섬을 한 바퀴):
# 협재 -> 새별오름 -> 과수원 -> 남해안 -> 섭지코지 -> 성산일출봉 -> 북동 해안 -> 한라산 백록담 -> 서부 곶자왈 -> 협재
TOUR = [(-560, 184), (-478, 178), (-420, 162), (-352, 146), (-288, 116), (-236, 120), (-186, 176), (-138, 220),
        (-62, 246), (8, 260), (90, 266), (170, 260), (250, 248), (330, 236), (400, 240), (452, 268),
        (505, 236), (535, 160), (552, 80), (575, 10), (590, -70), (520, -160), (400, -215), (260, -230),
        (130, -170), (50, -80), (-10, -10), (-90, 40), (-190, -20), (-320, -40), (-440, 0), (-530, 80),
        (-585, 140)]

PIER_YAW = 8.0  # 협재 목재 부두 회전 (도)


def rot_offset(origin, local, yaw_deg):
    """origin + Ry(yaw) * local. YunReal/glTF Ry: x' = x cos + z sin, z' = -x sin + z cos."""
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    lx, ly, lz = local
    return (origin[0] + lx * c + lz * s, origin[1] + ly, origin[2] - lx * s + lz * c)


BEACHES = [(-470.0, 170.0, 175.0), (150.0, -452.0, 90.0), (-250.0, 452.0, 85.0), (520.0, 90.0, 55.0)]


def seg_dist(px, pz, a, b):
    ax, az = a
    bx, bz = b
    vx, vz = bx - ax, bz - az
    t = np.clip(((px - ax) * vx + (pz - az) * vz) / max(vx * vx + vz * vz, 1e-9), 0, 1)
    return np.hypot(px - (ax + t * vx), pz - (az + t * vz))


def trail_dist(px, pz):
    d = np.full(np.shape(px), 1e9)
    for tr in TRAILS:
        for a, b in zip(tr[:-1], tr[1:]):
            d = np.minimum(d, seg_dist(px, pz, a, b))
    return d


def beach_weight(x, z):
    w = np.zeros(np.shape(x))
    for bx, bz, r in BEACHES:
        w = np.maximum(w, np.exp(-(((x - bx) / r) ** 2 + ((z - bz) / (r * 0.75)) ** 2)))
    return w


# ======================================================================================
# 월드 좌표 해시 노이즈 (지형 매크로 텍스처용)
# ======================================================================================
def _hash(ix, iz, seed):
    return np.modf(np.sin(ix * 127.1 + iz * 311.7 + seed * 74.7) * 43758.5453)[0] % 1.0


def wnoise(x, z, scale, seed=0):
    x = x / scale
    z = z / scale
    ix, iz = np.floor(x), np.floor(z)
    fx, fz = x - ix, z - iz
    fx = fx * fx * (3 - 2 * fx)
    fz = fz * fz * (3 - 2 * fz)
    a = _hash(ix, iz, seed)
    b = _hash(ix + 1, iz, seed)
    c = _hash(ix, iz + 1, seed)
    d = _hash(ix + 1, iz + 1, seed)
    return (a + (b - a) * fx) * (1 - fz) + (c + (d - c) * fx) * fz


def wfbm(x, z, scale, octaves, seed=0):
    out = 0.0
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        out = out + amp * wnoise(x, z, scale / (2 ** o), seed + o * 13)
        tot += amp
        amp *= 0.5
    return out / tot


# ======================================================================================
# 지형 매크로 텍스처 (바이옴: 백사장·젖은 모래·현무암 해안·초원·곶자왈·억새·화산송이 올레길·해저)
# ======================================================================================
def bake_region(name, x0, x1, z0, z1, NX, NZ, hero=False):
    """지형 바이옴 텍스처 베이크. hero=True 면 cm 단위 디테일(물결 자국·자갈·조개 조각)을 추가."""
    alb_img = np.zeros((NZ, NX, 3), np.uint8)
    nrm_img = np.zeros((NZ, NX, 3), np.uint8)
    mr_img = np.zeros((NZ, NX, 3), np.uint8)
    texel_x = (x1 - x0) / NX
    texel_z = (z1 - z0) / NZ
    xs = x0 + (np.arange(NX) + 0.5) * texel_x
    CH = 256
    C = T.col
    for r0 in range(0, NZ, CH):
        rows = np.arange(r0 - 1, min(r0 + CH, NZ) + 1)
        zs = z0 + (rows + 0.5) * texel_z
        X, Z = np.meshgrid(xs, zs)
        h = jeju_height(X, Z)
        hz, hx = np.gradient(h, texel_z, texel_x)
        sl = slice(1, -1)
        X, Z, h, hx, hz = X[sl], Z[sl], h[sl], hx[sl], hz[sl]
        slope = np.hypot(hx, hz)
        r0d = np.hypot(X - HALLA[0], Z - HALLA[1])

        n1 = wfbm(X, Z, 9.0, 4, 1)
        n2 = wfbm(X, Z, 60.0, 4, 2)
        n3 = wfbm(X, Z, 1.6, 3, 3)
        beach = beach_weight(X, Z)
        # 올레길 경계: 노이즈로 흔들리되 전이 폭은 좁게(또렷하게)
        trail = T.ss(1.08, 0.82, trail_dist(X, Z) + (n3 - 0.5) * 0.35)
        # 고주파 마이크로 노이즈 (잔디·자갈·현무암 알갱이)
        nh = wfbm(X, Z, 0.7, 2, 7)

        # --- 육지 기본: 초원 ---
        grass = T.lerp(C(0.075, 0.15, 0.035), C(0.19, 0.27, 0.07), n1 * 0.7 + n2 * 0.3)
        alb = grass.copy()
        rough = 0.9 + 0.06 * n3
        detail = n3 * 0.05 + n1 * 0.04

        # 곶자왈 이끼숲 (한라산 산록 + 서부 숲)
        forest = np.clip(T.ss(240, 200, r0d) * T.ss(70, 95, r0d) * (0.55 + 0.6 * n2), 0, 1)
        forest = np.maximum(forest, np.exp(-(((X + 380) / 95) ** 2 + ((Z - 20) / 70) ** 2)) * 0.9)
        alb = T.lerp(alb, T.lerp(C(0.035, 0.07, 0.022), C(0.07, 0.12, 0.035), n1), forest)
        rough = rough + 0.04 * forest

        # 억새 언덕 (새별오름 일대): 사막 모래색이 아닌 올리브-황금 초원
        eul = T.ss(150, 90, np.hypot(X - SAEBYEOL[0], Z - SAEBYEOL[1])) * (0.7 + 0.5 * n2)
        eul = np.clip(eul, 0, 1)
        meadow = T.lerp(C(0.15, 0.17, 0.055), C(0.30, 0.27, 0.10), n1 * 0.75 + nh * 0.25)
        meadow = T.lerp(meadow, C(0.36, 0.31, 0.16), T.ss(0.62, 0.85, n2) * 0.6)  # 마른 억새 군락 얼룩
        alb = T.lerp(alb, meadow, eul)

        # 감귤 과수원 (흙 이랑)
        orch = (T.ss(-180, -170, X) * T.ss(-62, -72, X) * T.ss(230, 238, Z) * T.ss(318, 308, Z))
        rows_m = 0.5 + 0.5 * np.sin(Z * 2 * np.pi / 6.5)
        alb = T.lerp(alb, T.lerp(C(0.10, 0.17, 0.05), C(0.20, 0.14, 0.08), rows_m * 0.6), orch * 0.8)

        # 한라산 고지대: 관목·암석
        alp = T.ss(95, 60, r0d)
        alb = T.lerp(alb, T.lerp(C(0.10, 0.12, 0.07), C(0.20, 0.19, 0.15), n1), alp)
        crater = T.ss(30, 22, r0d)
        alb = T.lerp(alb, C(0.13, 0.12, 0.09), crater)

        # 성산일출봉 응회암 (경사면) / 일반 절벽 현무암: 30° 이상 경사면은 암반 노출
        r1d = np.hypot(X - SEONGSAN[0], Z - SEONGSAN[1])
        seong = T.ss(95, 70, r1d)
        cliff = T.ss(0.50, 0.78, slope)
        # 성산 분화구 테두리 능선: 경사와 무관하게 응회암 암반 노출 (톱니 능선 실루엣 강조)
        rim = T.ss(18, 30, r1d) * T.ss(60, 44, r1d)
        cliff = np.maximum(cliff, rim * T.ss(0.25, 0.55, slope + 0.35 * nh))
        rockc = T.lerp(C(0.07, 0.07, 0.068), C(0.16, 0.15, 0.135), n3 * 0.6 + nh * 0.4)
        tuff = T.lerp(C(0.24, 0.17, 0.10), C(0.38, 0.28, 0.17), n1 * 0.7 + nh * 0.3)
        tuff = T.lerp(tuff, tuff * 0.62, T.ss(0.45, 0.6, 0.5 + 0.5 * np.sin(h * 1.9 + n1 * 3.0)) * 0.6)  # 층리
        alb = T.lerp(alb, T.lerp(rockc, tuff, seong), cliff)
        rough = rough * (1 - cliff) + 0.85 * cliff
        detail = detail + cliff * (n3 * 0.25 + n1 * 0.12 + nh * 0.18)
        # 초지·숲 전역 마이크로 디테일 (잔디 결 / 자갈)
        alb = alb * (0.92 + 0.16 * nh)[..., None]
        detail = detail + nh * 0.035

        # --- 해안 띠: 백사장 or 검은 현무암 ---
        coast = T.ss(1.9, 1.0, h) * T.ss(-1.2, -0.2, h)
        sand = T.lerp(C(0.50, 0.41, 0.28), C(0.62, 0.52, 0.36), n1 * 0.6 + n3 * 0.4)
        sand_zone = np.clip(beach * 1.6 - 0.25, 0, 1)
        basalt_shore = T.lerp(C(0.035, 0.035, 0.038), C(0.10, 0.095, 0.09), n3 * 0.7 + n1 * 0.3)
        shore = T.lerp(basalt_shore, sand, sand_zone)
        # 백사장은 내륙 쪽으로 더 넓게
        wide_sand = sand_zone * T.ss(2.9, 2.2, h) * T.ss(-0.8, 0.0, h)
        cov = np.maximum(coast, wide_sand)
        alb = T.lerp(alb, shore, cov)
        rough = rough * (1 - cov) + cov * (0.93 * sand_zone + 0.8 * (1 - sand_zone))
        ripple = 0.5 + 0.5 * np.sin(X * 2.6 + Z * 1.1 + n1 * 6)
        detail = detail + cov * (sand_zone * ripple * 0.03 + (1 - sand_zone) * (n3 * 0.3 + n1 * 0.15))

        # 젖은 모래 밴드 (파도선): albedo x0.65, roughness 0.25
        wet = T.ss(0.75, 0.15, h) * T.ss(-0.6, -0.1, h)
        alb = T.lerp(alb, alb * 0.65, wet)
        rough = rough * (1 - wet) + 0.25 * wet

        # 화산송이 올레길 (붉은 스코리아)
        trail = trail * T.ss(0.2, 0.6, h) * (1 - 0.35 * sand_zone)
        alb = T.lerp(alb, T.lerp(C(0.13, 0.06, 0.035), C(0.22, 0.10, 0.06), n3), trail)
        rough = rough * (1 - trail) + 0.95 * trail
        detail = detail + trail * n3 * 0.06

        # --- 해저: 깊이별 에메랄드 -> 청록 -> 코발트 (굴절 수면 아래 색 변화) ---
        depth = np.clip(-h, 0, 20)
        sea_m = T.ss(-0.15, -0.6, h)
        # 수심별 에메랄드(0~1.5m) -> 청록(3~6m) -> 깊은 남색(9m~)
        emer = T.lerp(C(0.40, 0.74, 0.62), C(0.22, 0.64, 0.58), n2)
        teal = T.lerp(C(0.05, 0.36, 0.44), C(0.04, 0.30, 0.40), n1)
        navy = C(0.012, 0.055, 0.15)
        bed = T.lerp(emer, teal, T.ss(1.0, 4.5, depth))
        bed = T.lerp(bed, navy, T.ss(5.0, 12.0, depth))
        weed = T.ss(0.55, 0.75, wfbm(X, Z, 25.0, 4, 9)) * T.ss(2.0, 4.0, depth)
        bed = T.lerp(bed, bed * 0.72, weed)
        # 백록담 호수 바닥
        lake = (r0d < LAKE_BED_R) & (h < LAKE_LEVEL)
        bed = np.where(lake[..., None], T.lerp(C(0.14, 0.32, 0.26), C(0.05, 0.16, 0.14),
                                               T.ss(0, 2.5, LAKE_LEVEL - h))[...], bed)
        sea_m = np.where(lake, T.ss(LAKE_LEVEL - 0.1, LAKE_LEVEL - 0.6, h), sea_m)
        alb = T.lerp(alb, bed, sea_m)
        rough = rough * (1 - sea_m) + 0.55 * sea_m

        # 해안선 흰 파도 포말 띠: 물가 수심 0~0.3m + 파도가 밀려 올라오는 스워시 0~0.15m.
        # 수면 아래 깊은 곳은 굴절·반사에 묻히므로 물가 경계에 걸쳐 그린다. 해안선과 평행한 줄무늬 + 끊김 노이즈.
        streak = 0.5 + 0.5 * np.sin(h * 30.0 + n1 * 5.0)
        foam = T.ss(-0.32, -0.12, h) * T.ss(0.17, 0.05, h) * (0.5 + 0.5 * streak) * T.ss(0.2, 0.55, n3 + 0.3 * nh)
        foam = foam * (1.0 - lake)
        alb = T.lerp(alb, C(0.80, 0.84, 0.82), np.clip(foam, 0, 1) * 0.85)
        rough = rough * (1 - foam) + 0.6 * foam

        # 큰 스케일 명암 얼룩 (단조로움 방지)
        alb = alb * (0.88 + 0.24 * n2)[..., None]

        if hero:
            # 경계에서는 매크로 텍스처와 이어지도록 디테일을 서서히 줄인다
            e = np.clip(np.minimum.reduce([X - x0, x1 - X, Z - z0, z1 - Z]) / 10.0, 0, 1)
            n4 = wfbm(X, Z, 0.45, 3, 21)
            n5 = wnoise(X, Z, 0.06, 33)
            n6 = wnoise(X, Z, 0.045, 44)
            land = 1 - sea_m
            sandy = cov * sand_zone * land
            grassy = (1 - cov) * land * (1 - trail)
            mod = 1 + e * (sandy * (0.16 * (n4 - 0.5)) + grassy * (0.35 * (n4 - 0.5)) + trail * 0.3 * (n5 - 0.5))
            alb = alb * mod[..., None]
            peb = T.ss(0.90, 0.95, n5) * e * (sandy * 0.7 + trail * 0.6)
            alb = T.lerp(alb, C(0.05, 0.05, 0.05), peb * 0.75)
            shell = T.ss(0.95, 0.985, n6) * e * sandy
            alb = T.lerp(alb, C(0.75, 0.72, 0.66), shell * 0.8)
            ripple = np.sin(X * 9.0 + Z * 3.4 + n4 * 5.0)
            detail = detail + e * (sandy * (0.012 * ripple + 0.004 * n5) + peb * 0.02 + trail * 0.012 * n5
                                   + grassy * 0.015 * n5 + wet * 0.003 * ripple)
            rough = rough - e * wet * 0.15

        nrm = T.height_to_normal(detail.astype(np.float32), 1.0 / ((texel_x + texel_z) * 0.5), wrap=False)
        sl2 = slice(r0, r0 + len(rows) - 2)
        alb_img[sl2] = T._to8(T.linear_to_srgb(alb))
        nrm_img[sl2] = T._to8(nrm * 0.5 + 0.5)
        mr_img[sl2] = T._to8(np.dstack([np.ones_like(rough), np.clip(rough, 0.04, 1), np.zeros_like(rough)]))
    from PIL import Image
    if hero:
        alb_img, mr_img = hero_finish(alb_img, mr_img, x0, x1, z0, z1)
    Image.fromarray(alb_img).save(TEX / f"{name}_albedo.png", compress_level=6)
    Image.fromarray(nrm_img, "RGB").save(TEX / f"{name}_normal.png", compress_level=6)
    Image.fromarray(mr_img, "RGB").save(TEX / f"{name}_mr.png", compress_level=6)
    return [f"{name}_albedo.png", f"{name}_normal.png", f"{name}_mr.png"]


def hero_finish(alb_img, mr_img, x0, x1, z0, z1):
    """히어로 패치를 본 Terrain 과 잇는다 (out/hero_boundary/REPORT.md §4-3·4).
    - 거칠기: 물·포말 띠 위 육지 텍셀의 G 를 그 자리 스플랫 가중 레이어 평균 거칠기로 바꾼다. 원래 0.93 이라 근경 잔디와
      직선 색 경계가 생겼다. 레이어 평균은 assets/terrain/layers/*_orm.jpg (gen_terrain_assets.py 출력)에서 읽는다.
    - 알파(RGBA): 경계에서 HERO_FEATHER_M 안쪽까지 노이즈와 함께 0 -> 1 (glTF MASK 컷오프 0.5).
    """
    import gen_terrain_assets as GT  # 순환 import 를 피해 여기서 (GT 는 모듈 상단에서 이 파일을 import)
    from PIL import Image
    NZ, NX = mr_img.shape[:2]
    xs = x0 + (np.arange(NX) + 0.5) * (x1 - x0) / NX
    zs = z0 + (np.arange(NZ) + 0.5) * (z1 - z0) / NZ
    X, Z = np.meshgrid(xs, zs)
    land = T.ss(0.17, 0.6, jeju_height(X, Z))  # bake_region 의 포말 상한 0.17 위
    w, _h = GT.weights_on_grid(x0, x1, z0, z1, NX, NZ)
    rbar = np.array([np.asarray(Image.open(GT.OUT / "layers" / f"L{k}_{n}_orm.jpg").convert("RGB"))[..., 1].mean() / 255
                     for k, (n, *_r) in enumerate(GT.LAYERS)])
    r = (w * rbar).sum(-1) / np.maximum(w.sum(-1), 1e-4)
    mr = mr_img.copy()
    mr[..., 1] = T._to8(mr_img[..., 1] / 255.0 * (1 - land) + r * land)
    d = np.minimum.reduce([X - x0, x1 - X, Z - z0, z1 - Z])
    n = 0.6 * wfbm(X, Z, 3.0, 3, 71) + 0.4 * wfbm(X, Z, 0.8, 2, 73)  # 0.5~3m 무더기
    # [0,1] 로 자른다. 꼬리를 두면 Terrain 구멍 안쪽(d >= m)에서 알파가 컷오프 아래로 떨어져 바다·하늘이 보인다
    n = np.clip((n - n.mean()) / (n.std() * 3.4) + 0.5, 0, 1)
    m = HERO_FEATHER_M
    a = np.clip(0.5 + (d / m - 0.5 + 0.9 * (n - 0.5)) * 6.0, 0, 1)
    a[d <= 0.02] = 0.0
    a[d >= m] = 1.0  # 구멍 위는 반드시 덮는다
    return np.dstack([alb_img, T._to8(a)]), mr


def bake_terrain_textures():
    files = bake_region("terrain", TX0, TX1, TZ0, TZ1, TERRAIN_TEX, TERRAIN_TEX)
    files += bake_region("hero_beach", *HERO_BOUNDS, HERO_TEX[0], HERO_TEX[1], hero=True)
    return files


# ======================================================================================
# HDRI: 제주 황금빛 오후 해안 하늘 (2048x1024 Radiance RGBE)
# ======================================================================================
def write_hdr(path: Path, rgb: np.ndarray):
    h, w, _ = rgb.shape
    rgb = np.maximum(rgb.astype(np.float64), 0.0)
    m = rgb.max(axis=2)
    mant, ex = np.frexp(m)
    scale = np.where(m > 1e-32, mant * 256.0 / np.maximum(m, 1e-32), 0.0)
    rgbe = np.zeros((h, w, 4), np.uint8)
    rgbe[..., :3] = np.clip(rgb * scale[..., None], 0, 255).astype(np.uint8)
    rgbe[..., 3] = np.where(m > 1e-32, ex + 128, 0).astype(np.uint8)
    if rgbe[0, 0, 0] == 2 and rgbe[0, 0, 1] == 2:  # RLE 헤더로 오인 방지
        rgbe[0, 0, 0] = 3
    header = f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\nEXPOSURE=1.0\n\n-Y {h} +X {w}\n".encode("ascii")
    path.write_bytes(header + rgbe.tobytes())


SKY_SCALE = 0.91  # 하늘 반구 앰비언트 (이전 0.65 대비 1.4배: 분화구 내벽·돌담 그림자가 남색으로 뭉개지지 않게)
SUN_LUX = 220000.0  # 노출 +0.35 EV 에서 맑은 오후 하이라이트·그늘 대비 확보


def make_hdri(W=2048, Hh=1024):
    u = (np.arange(W) + 0.5) / W
    v = (np.arange(Hh) + 0.5) / Hh
    U, V = np.meshgrid(u, v)
    phi = (U - 0.5) * 2 * np.pi
    th = V * np.pi
    d = np.stack([np.cos(phi) * np.sin(th), np.cos(th), np.sin(phi) * np.sin(th)], -1)
    s = sun_dir()
    y = d[..., 1]
    cosg = np.clip(np.sum(d * s, -1), -1, 1)
    g = np.arccos(cosg)

    up = np.clip(y, 0, 1)
    # 하늘 그라데이션: 천정 코발트 -> 수평선 따뜻한 연무
    zen = np.array([0.045, 0.12, 0.42])
    mid = np.array([0.13, 0.28, 0.62])
    hor = np.array([0.46, 0.55, 0.66])
    t1 = np.power(1 - up, 5.0)[..., None]
    sky = zen + (mid - zen) * np.power(1 - up, 1.4)[..., None]
    sky = sky + (hor - sky) * t1 * 0.85
    # 태양 쪽 수평선이 더 따뜻하게
    az_warm = np.clip(0.5 + 0.5 * cosg, 0, 1) ** 2
    sky = sky + np.array([0.75, 0.45, 0.18]) * (t1[..., 0] * az_warm * az_warm)[..., None]
    # 미 산란 광휘 + 태양 원반
    glow = 0.9 * np.exp(-g / 0.06) + 0.35 * np.exp(-g / 0.35)
    sky = sky + np.array([1.0, 0.78, 0.48]) * glow[..., None]
    disk = T.ss(0.0115, 0.0085, g)
    sky = sky + np.array([1.0, 0.86, 0.66])[None, None, :] * (disk * 42.0)[..., None]

    # 적운: 구름 평면 투영 fBm
    yy = np.maximum(y, 0.035)
    px = d[..., 0] / yy * 1.6
    pz = d[..., 2] / yy * 1.6
    n = wfbm(px * 100, pz * 100, 160.0, 6, 77)
    n2 = wfbm(px * 100 + 37, pz * 100 - 11, 55.0, 4, 91)
    cover = T.ss(0.50, 0.70, n * 0.8 + n2 * 0.2)
    fade = T.ss(0.02, 0.12, y) * T.ss(0.95, 0.55, y)
    cloud = cover * fade
    thick = T.ss(0.55, 0.85, n)
    lit = 0.55 + 0.45 * np.clip(cosg, 0, 1)
    ccol = np.array([1.05, 0.95, 0.82]) * lit[..., None] * (1.25 - 0.55 * thick)[..., None]
    ccol = ccol + np.array([0.9, 0.6, 0.3]) * (np.exp(-g / 0.25) * (1 - thick))[..., None] * 1.5  # 은빛 테두리
    shadow = np.array([0.38, 0.40, 0.46])
    ccol = ccol * (1 - thick)[..., None] * 1.0 + shadow * thick[..., None] * (0.7 + 0.3 * lit)[..., None]
    sky = sky * (1 - cloud[..., None]) + ccol * cloud[..., None]

    # 아래 반구: 바다 (수평선 반사 + 태양 반짝임)
    down = np.clip(-y, 0, 1)
    sea = np.array([0.015, 0.06, 0.08]) + np.array([0.10, 0.20, 0.28]) * np.exp(-down * 9)[..., None]
    rs = s * np.array([1, -1, 1])
    glint = np.exp(-np.arccos(np.clip(np.sum(d * rs, -1), -1, 1)) / 0.08) * 1.8
    sea = sea + np.array([1.0, 0.8, 0.5]) * glint[..., None]
    out = np.where((y >= 0)[..., None], sky, sea)
    # 수평선 연무 블렌드
    band = np.exp(-np.abs(y) * 40)[..., None]
    out = out * (1 - band * 0.35) + hor * band * 0.35
    # 하늘 앰비언트가 저고도 태양 직사광을 압도하지 않도록 전체 휘도를 낮춘다 (태양:하늘 조도비 ≈ 실제 맑은 날)
    out = out * SKY_SCALE
    write_hdr(ENV / "jeju_golden_sky.hdr", out.astype(np.float32))
    return "jeju_golden_sky.hdr"


# ======================================================================================
# 지형 / 바다 glTF
# ======================================================================================
def hero_patch():
    """히어로 패치: 지형 함수 높이 + HERO_LIFT. 경계도 jeju_height (밑의 Terrain 은 0.5m 하이트맵이라 거친 메시와
    맞출 T-정션이 없다)."""
    x0, x1, z0, z1 = HERO_BOUNDS
    ci, cj = HERO_CELLS[1] - HERO_CELLS[0], HERO_CELLS[3] - HERO_CELLS[2]
    nx, nz = ci * HERO_SUB + 1, cj * HERO_SUB + 1
    xs = np.linspace(x0, x1, nx)
    zs = np.linspace(z0, z1, nz)
    X, Z = np.meshgrid(xs, zs)
    Y = jeju_height(X, Z) + HERO_LIFT
    N = jeju_normal(X, Z)
    p = np.stack([X, Y, Z], -1).reshape(-1, 3)
    uv = np.stack([(X - x0) / (x1 - x0), (Z - z0) / (z1 - z0)], -1).reshape(-1, 2)
    I, J = np.meshgrid(np.arange(nx - 1), np.arange(nz - 1))
    a = (J * nx + I).reshape(-1)
    idx = np.stack([a, a + nx, a + 1, a + 1, a + nx, a + nx + 1], -1).reshape(-1)
    return Mesh().add(p, N.reshape(-1, 3), uv, idx)


def seabed_skirt(outer=((-3700.0, 3600.0), (-3650.0, 3650.0)), n_edge=96):
    """코어 지형 경계 -> 바깥 -16m 해저로 이어지는 스커트."""
    def ring(x0, x1, z0, z1, n):
        pts = []
        for k in range(n):
            pts.append((x0 + (x1 - x0) * k / n, z0))
        for k in range(n):
            pts.append((x1, z0 + (z1 - z0) * k / n))
        for k in range(n):
            pts.append((x1 - (x1 - x0) * k / n, z1))
        for k in range(n):
            pts.append((x0, z1 - (z1 - z0) * k / n))
        return np.array(pts)
    inner = ring(TX0, TX1, TZ0, TZ1, n_edge)
    outr = ring(outer[0][0], outer[0][1], outer[1][0], outer[1][1], n_edge)
    m = len(inner)
    hi = jeju_height(inner[:, 0], inner[:, 1])
    mid = inner + (outr - inner) * 0.18
    hm = np.minimum(jeju_height(mid[:, 0], mid[:, 1]), -11.0)
    rings = [np.c_[inner[:, 0], hi, inner[:, 1]], np.c_[mid[:, 0], hm, mid[:, 1]],
             np.c_[outr[:, 0], np.full(m, -16.5), outr[:, 1]]]
    uvi = np.c_[np.clip((inner[:, 0] - TX0) / (TX1 - TX0), 0.0005, 0.9995),
                np.clip((inner[:, 1] - TZ0) / (TZ1 - TZ0), 0.0005, 0.9995)]
    p = np.concatenate(rings)
    uv = np.concatenate([uvi, uvi, uvi])
    nrm = np.tile([0.0, 1.0, 0.0], (len(p), 1))
    idx = []
    for r in range(2):
        for k in range(m):
            a, b = r * m + k, r * m + (k + 1) % m
            c, d = a + m, b + m
            idx += [a, b, c, b, d, c]
    return Mesh().add(p, nrm, uv, idx)


def build_terrain():
    """코어 지형은 Terrain 컴포넌트(build_land)가 그린다. 이 glTF 에는 협재 히어로 패치와 코어 밖 해저 스커트만 남는다."""
    g = GltfBuilder("jeju_terrain")
    mat = g.material("jeju_terrain", base=TEXURI + "terrain_albedo.png", normal=TEXURI + "terrain_normal.png",
                     mr=TEXURI + "terrain_mr.png", roughness=1.0, metallic=0.0)
    hero = g.material("hyeopjae_hero_beach", base=TEXURI + "hero_beach_albedo.png",
                      normal=TEXURI + "hero_beach_normal.png", mr=TEXURI + "hero_beach_mr.png", roughness=1.0,
                      alpha="MASK", cutoff=0.5)
    g.node(g.mesh("hyeopjae_hero_patch", [(hero_patch(), hero)]), name="hyeopjae_hero_patch")
    mi = g.mesh("seabed_skirt", [(seabed_skirt(), mat)])
    g.node(mi, name="seabed_skirt")
    return g.save(MESHES / "jeju_terrain.gltf")


# ======================================================================================
# 환경 머티리얼 (glTF 공용)
# ======================================================================================
# 소품 함수 parts 키 -> 재질 파일 materials/props/<이름>.yun.mat.json (이름 = glTF 재질 이름). 값은 파일에서 고친다
STD_MATERIALS = {
    "basalt": "basalt", "thatch": "thatch", "plaster": "plaster_white", "wood": "weathered_wood", "bark": "bark",
    "leaf_tangerine": "leaf_tangerine", "leaf_camellia": "leaf_camellia", "leaf_forest": "leaf_forest",
    "palm": "palm_frond", "eulalia": "eulalia", "grass": "grass", "ribbon": "olle_ribbon", "weave": "weave",
    "window": "window_glow", "clay": "clay", "rock": "rockface", "ph_rock_07": "ph_rock_07", "ph_rock_moss_set_01": "ph_rock_moss_set_01",
    "ph_ceramic_pot": "ph_ceramic_pot", **{f"ph_it{n}_{k}": f"ph_it{n}_{k}" for n in (1, 2, 3) for k in ("trunk", "twig", "leaf")}, "ph_planter_pot_clay": "ph_planter_pot_clay", "lamp": "lighthouse_lamp", "redcap": "red_metal", "ember": "ember_ash",
    # 2차 실사 교체 (docs/PHOTOREAL_ASSETS.md)
    "palm_trunk": "palm_bark", "rope": "straw_rope", "ph_citrus_leaf": "ph_citrus_leaf", "ph_tangerine_peel": "ph_tangerine_peel",
    "ph_driftwood": "ph_driftwood", "ph_lambis_shell": "ph_lambis_shell",
}


def std_materials(g: GltfBuilder):
    return {k: g.material(name, **PM.load(name)) for k, name in STD_MATERIALS.items()}


def add_prop(g, M, name, parts):
    return g.mesh(name, [(m, M[k]) for k, m in parts.items()])


# ======================================================================================
# 월드 배치
# ======================================================================================
class Layout:
    def __init__(self, seed=2024):
        self.rng = np.random.default_rng(seed)
        self.inst: dict[str, list] = {}
        self.blocked: list[tuple[float, float, float]] = []  # (x, z, r) 건물·구조물 점유
        self.fol: dict[str, list] = {}  # FoliageField 나무 (place_foliage)

    def free(self, x, z, r):
        for bx, bz, br in self.blocked:
            if (x - bx) ** 2 + (z - bz) ** 2 < (r + br) ** 2:
                return False
        return True

    def ground_span(self, x, z, foot, n=3):
        """footprint(±foot) 격자 지형고 (min, median, max)."""
        hs = [H(x + dx, z + dz) for dx in np.linspace(-foot, foot, n) for dz in np.linspace(-foot, foot, n)]
        return min(hs), float(np.median(hs)), max(hs)

    def add(self, kind, x, z, yaw=0.0, scale=1.0, sink=0.05, y=None, foot=0.6, block=0.0, pitch=0.0, roll=0.0):
        if y is None:
            hs = [H(x + dx, z + dz) for dx, dz in ((0, 0), (foot, 0), (-foot, 0), (0, foot), (0, -foot))]
            y = min(hs) - sink
        s = scale if hasattr(scale, "__len__") else (scale, scale, scale)
        self.inst.setdefault(kind, []).append(((x, y, z), quat_from_euler_yxz(pitch, yaw, roll), s))
        if block > 0:
            self.blocked.append((x, z, block))
        return y


def scatter(L: Layout, kind, n, region_fn, min_h, max_h=999.0, max_slope=0.7, trail_clear=3.0,
            scale=(0.8, 1.2), sink=0.08, tries=40, block=0.0, foot=0.5, rotate=True):
    rng = L.rng
    placed = 0
    for _ in range(n * tries):
        if placed >= n:
            break
        x, z = region_fn(rng)
        h = H(x, z)
        if not (min_h <= h <= max_h):
            continue
        nrm = jeju_normal(x, z)
        if math.sqrt(1 - nrm[1] ** 2) / max(nrm[1], 1e-3) > max_slope:
            continue
        if trail_clear > 0 and float(trail_dist(x, z)) < trail_clear:
            continue
        if not L.free(x, z, 1.5):
            continue
        # 백록담 호수(수면 아래·호수 반경 내)는 식생 배치에서 제외
        if in_lake(x, z, h, LAKE_CLEAR_SCATTER):
            continue
        L.add(kind, x, z, yaw=rng.uniform(0, 360) if rotate else 0.0, scale=rng.uniform(*scale), sink=sink,
              foot=foot, block=block)
        placed += 1
    return placed


def disc(cx, cz, r):
    def f(rng):
        a = rng.uniform(0, 2 * math.pi)
        rr = r * math.sqrt(rng.random())
        return cx + rr * math.cos(a), cz + rr * math.sin(a)
    return f


def annulus(cx, cz, r0, r1):
    def f(rng):
        a = rng.uniform(0, 2 * math.pi)
        rr = math.sqrt(rng.uniform(r0 * r0, r1 * r1))
        return cx + rr * math.cos(a), cz + rr * math.sin(a)
    return f


def rect(x0, x1, z0, z1):
    return lambda rng: (rng.uniform(x0, x1), rng.uniform(z0, z1))


def wall_line(L: Layout, a, b, gap_at=None, gap=3.0):
    ax, az = a
    bx, bz = b
    length = math.hypot(bx - ax, bz - az)
    n = max(1, int(round(length / 4.0)))
    yaw = math.degrees(math.atan2(-(bz - az), bx - ax))  # 로컬 +X 를 선 방향으로
    for k in range(n):
        t = (k + 0.5) / n
        x, z = ax + (bx - ax) * t, az + (bz - az) * t
        if gap_at is not None and abs(t - gap_at) * length < gap:
            continue
        if float(trail_dist(x, z)) < 2.2 or H(x, z) < 0.3:
            continue
        L.add("wall", x, z, yaw=yaw, scale=(length / n / 4.0, 1.0, 1.0), sink=0.12, foot=1.6)


def wall_rect(L, cx, cz, w, d, yaw_deg, gap_side="front"):
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))

    def tr(px, pz):  # Ry(yaw) 적용
        return cx + px * c + pz * s, cz - px * s + pz * c
    corners = [tr(-w / 2, -d / 2), tr(w / 2, -d / 2), tr(w / 2, d / 2), tr(-w / 2, d / 2)]
    for k in range(4):
        wall_line(L, corners[k], corners[(k + 1) % 4], gap_at=0.5 if (k == 2 and gap_side == "front") else None)


def house(L, x, z, face_x, face_z):
    yaw = yaw_to(face_x - x, face_z - z)
    L.add("house", x, z, yaw=yaw, sink=0.25, foot=3.0, block=6.0)
    wall_rect(L, x, z, 12.5, 9.5, yaw)
    return yaw


HUT_INFO: dict = {}  # 진입 가능한 초가의 배치 (build_scene 이 음향 박스·실내 조명·잔향 구역에 쓴다)


def enterable_hut(L, x, z, face_x, face_z):
    """진입 가능한 초가. 정면(+Z)이 가장 가까운 축(0/90/180/270도)을 향하게 맞춰 박스 콜라이더·잔향 상자를 축 정렬로 둔다.
    바닥 윗면은 발치 지형의 가장 높은 곳 +0.04 (문턱 없음; 지형 기복 0.15m 이하인 자리를 고른다)."""
    yaw = round(yaw_to(face_x - x, face_z - z) / 90.0) * 90.0
    lo, _, hi = L.ground_span(x, z, 4.0, n=5)
    y = hi + 0.04 - P.HUT_FLOOR
    L.add("hut", x, z, yaw=yaw, y=y, block=7.0)
    HUT_INFO.update(x=x, z=z, y=y, yaw=yaw, span=hi - lo)
    wall_rect(L, x, z, 12.5, 9.5, yaw)
    print(f"      진입 초가: x={x:.1f} z={z:.1f} 바닥y={y + P.HUT_FLOOR:.2f} yaw={yaw:.0f} 지형 기복 {hi - lo:.2f} m")
    return yaw


def add_deck(L: Layout, x, z, yaw):
    """전망 데크: 경사면 최고점 기준으로 올려 데크가 사면에 묻히지 않게 하고,
    view_deck 의 목재 기둥(아래로 9m 연장)이 낮은 쪽 지면까지 받친다."""
    _, med, mx = L.ground_span(x, z, 2.9, n=5)
    y = max(med, mx - 0.75)  # 데크 상면(로컬 0.975)이 가장 높은 지면보다 ~0.2m 위
    return L.add("deck", x, z, yaw=yaw, y=y, block=4)


def build_layout():
    L = Layout()
    rng = L.rng

    # ---------------- 협재 해변 & 돌담 포구 ----------------
    cam = START["pos"]
    b = math.radians(START["bearing"])
    fwd = np.array([math.sin(b), -math.cos(b)])
    right = np.array([math.cos(b), math.sin(b)])
    c = np.array(cam)
    # 돌하르방 문주 (올레길 양옆, 카메라 쪽을 바라봄)
    t0 = np.array(TRAILS[0][3]) - np.array(TRAILS[0][2])
    t0 = t0 / np.linalg.norm(t0)
    tn = np.array([-t0[1], t0[0]])
    gate = c + t0 * 11.0
    for side in (-1, 1):
        p = gate + tn * side * 2.4
        L.add("hareubang", p[0], p[1], yaw=yaw_to(*(-t0)), scale=1.15, sink=0.1, foot=0.4, block=0.8)
    # 초가집 마을 (트레일 오른쪽/남쪽, 트레일에서 9m 이상)
    # 시작 지점 가까이(약 24m) 진입 가능한 초가 1채 + 그 자리의 옛 초가 대신 나머지 마을
    hp = c + fwd * 22 + right * 22          # 옛 초가 자리: 올레 돌담 틈(문)과 정면이 맞는다
    htp = c + fwd * 24 + right * 12
    enterable_hut(L, hp[0], hp[1], htp[0], htp[1])
    for f_, r_ in ((40, 25), (12, 34), (56, 33), (32, 42)):
        p = c + fwd * f_ + right * r_
        if float(trail_dist(p[0], p[1])) < 9.0 or H(p[0], p[1]) < 0.8:
            print("      [skip] 초가집 위치 부적합", p)
            continue
        tp = c + fwd * (f_ + 2) + right * (r_ - 10)
        house(L, p[0], p[1], tp[0], tp[1])
    # 목재 부두 (해변 -> 북쪽 라군)
    pier_root = (-440.0, 156.0)
    deck_y = max(1.35, H(*pier_root) + 0.35)
    L.inst["pier"] = [((pier_root[0], deck_y, pier_root[1]), quat_from_euler_yxz(0, PIER_YAW, 0), (1, 1, 1))]
    L.blocked.append((pier_root[0], pier_root[1] - 20, 4))
    # 야자수 해변
    for k in range(16):
        x = -560 + k * 10 + rng.uniform(-3, 3)
        z = 162 + rng.uniform(-6, 6) + (0 if k % 2 else 10)
        if H(x, z) < 0.6 or float(trail_dist(x, z)) < 3.0 or not L.free(x, z, 2.0):
            continue
        L.add("palm", x, z, yaw=rng.uniform(0, 360), scale=rng.uniform(0.9, 1.15), sink=0.2)
    # 갯바위 / 조수 웅덩이
    for k in range(22):
        x, z = -585 + rng.uniform(0, 70), 150 + rng.uniform(-4, 22)
        if -0.6 < H(x, z) < 1.2:
            L.add("rock", x, z, yaw=rng.uniform(0, 360), scale=(rng.uniform(0.6, 1.8),) * 3, sink=0.25)
    # 동백 (마을 돌담 주변)
    scatter(L, "camellia", 14, disc(c[0] + fwd[0] * 35 + right[0] * 22, c[1] + fwd[1] * 35 + right[1] * 22, 40),
            0.8, trail_clear=4.0)
    scatter(L, "grass", 60, disc(c[0] + fwd[0] * 20, c[1] + fwd[1] * 20 + 12, 45), 1.6, trail_clear=1.5,
            scale=(0.8, 1.4), sink=0.02)
    lp = gate - tn * 3.8
    L.add("lantern", lp[0], lp[1], yaw=yaw_to(*(-t0)), sink=0.1, block=0.6)
    # 올레길 오른쪽(마을 쪽) 현무암 돌담
    tr0 = TRAILS[0]
    for a, b2 in zip(tr0[2:6], tr0[3:7]):
        dv = np.array(b2, float) - np.array(a, float)
        dv /= np.linalg.norm(dv)
        rv = np.array([-dv[1], dv[0]]) * 3.4
        wall_line(L, tuple(np.array(a) + rv + dv * 4.5), tuple(np.array(b2) + rv - dv * 1.0))
    # 카메라 근처 갯바위·몽돌
    for k, (x, z, sc) in enumerate([(-489.0, 163.0, 0.9), (-470.0, 157.0, 0.6), (-497.0, 158.0, 1.3),
                                     (-458.0, 152.0, 0.7), (-506.0, 167.0, 0.5), (-481.0, 154.0, 0.45)]):
        L.add("rock", x, z, yaw=k * 67.0, scale=(sc * 1.2, sc * 0.8, sc), sink=0.2, foot=0.5)
    L.add("tower", -535.0, 196.0, scale=0.9, block=1.5)

    # ---------------- 서귀포 감귤 과수원 ----------------
    trees = []
    for ix, x in enumerate(np.arange(-172, -66, 6.5)):
        for iz, z in enumerate(np.arange(238, 312, 6.5)):
            if float(trail_dist(x, z)) < 4.5:
                continue
            xj, zj = x + rng.uniform(-0.8, 0.8), z + rng.uniform(-0.8, 0.8)
            trees.append((xj, zj))
            L.add("tangerine", xj, zj, yaw=rng.uniform(0, 360), scale=rng.uniform(0.9, 1.15), sink=0.1)
    for zc in (236, 262, 288, 314):
        wall_line(L, (-176, zc - 1.5), (-64, zc - 1.5), gap_at=0.55, gap=4)
    for xc in (-176, -150, -124, -98, -64):
        wall_line(L, (xc, 233), (xc, 313), gap_at=0.5, gap=3)
    entrance = (-118.0, 228.0)
    for k in range(10):
        L.add("camellia", -176 + k * 12 + rng.uniform(-1, 1), 231.0 + rng.uniform(-1, 1), yaw=rng.uniform(0, 360))
    house(L, -150, 214, -130, 222)
    house(L, -176, 222, -150, 228)
    house(L, -84, 222, -100, 228)
    L.add("lantern", -112.5, 231.5, yaw=yaw_to(-1, -1), sink=0.08, block=0.6)
    for side in (-1, 1):
        L.add("hareubang", -118 + side * 2.4, 236.0, yaw=180.0, scale=1.0, sink=0.1, block=0.8)

    # ---------------- 새별오름 억새 언덕 & 소원 돌탑 ----------------
    altar = (-236.0, 130.0)
    # 제단: 경사면 최고점 기준으로 올려 묻히지 않게 하고, 현무암 받침(아래로 2m 연장)이 낮은 쪽 지면까지 닿는다
    _, a_med, a_max = L.ground_span(altar[0], altar[1], 1.3)
    L.add("altar", altar[0], altar[1], yaw=yaw_to(SAEBYEOL[0] - altar[0], SAEBYEOL[1] - altar[1]),
          y=max(a_med, a_max - 0.08), block=2.6)
    # 새별오름 억새 군락 (밀도 대폭 상향)
    scatter(L, "eulalia", 1500, disc(SAEBYEOL[0], SAEBYEOL[1], 155), 6.0, max_slope=0.95, trail_clear=1.6,
            scale=(1.1, 1.7), sink=0.05)
    for k, a in enumerate((40, 160, 280)):
        x, z = altar[0] + 6.5 * math.cos(math.radians(a)), altar[1] + 6.5 * math.sin(math.radians(a))
        L.add("tower", x, z, scale=0.8 + 0.1 * k, sink=0.1, block=1.3)

    # ---------------- 섭지코지 등대 & 주상절리 ----------------
    L.add("lighthouse", 482.0, 300.0, yaw=yaw_to(-1, -1), sink=0.3, foot=2.4, block=3.5)
    add_deck(L, 445.0, 318.0, yaw_to(0, 1))
    # 섭지코지 해안 절벽선의 웅장한 주상절리 (높이 9~14m): 절벽 대지 가장자리에서 바깥으로 훑어
    # 해수면(H≈0.4m)에 닿는 지점, 즉 실제 해안 절벽 발치에 세운다 (물속에 잠기지 않게)
    for ang in np.linspace(30, 150, 7):
        a = math.radians(ang)
        x = z = None
        for rr in np.arange(70, 150, 0.5):
            px, pz = 450 + 1.2 * rr * math.cos(a), 258 + rr * math.sin(a)
            if H(px, pz) < 0.4:
                break
            x, z = px, pz
        if x is None:
            continue
        s = rng.uniform(3.0, 4.5)
        L.add("columns", x, z, yaw=yaw_to(math.cos(a), math.sin(a)), scale=(s, s * 0.48, s),
              y=L.ground_span(x, z, 1.0)[0] - 0.2, block=3.0)
    for x0 in (-30.0, 10.0, 60.0):  # 남쪽 해안 중문 주상절리대
        zz = None
        for zp in np.arange(380, 520, 0.5):
            if H(x0, zp) < 0.4:
                break
            zz = zp
        if zz is None:
            continue
        s = rng.uniform(3.0, 3.8)
        L.add("columns", x0, zz, yaw=0.0, scale=(s, s * 0.45, s), y=L.ground_span(x0, zz, 1.0)[0] - 0.2)
    L.add("hareubang", 410.0, 236.0, yaw=yaw_to(-1, 0.3), sink=0.1, block=0.8)
    scatter(L, "grass", 70, disc(445, 262, 70), 12.0, trail_clear=1.2, scale=(0.8, 1.5), sink=0.02)

    # ---------------- 성산일출봉 ----------------
    add_deck(L, 566.0, -46.0, yaw_to(1, 0))
    house(L, 518, 24, 540, 10)
    house(L, 500, 0, 525, -5)
    house(L, 530, 46, 548, 30)
    for side in (-1, 1):
        L.add("hareubang", 545 + side * 2.4, 5.0, yaw=yaw_to(-1, 0.5), sink=0.1, block=0.8)
    scatter(L, "palm", 8, disc(520, 40, 50), 1.0, trail_clear=3.0)

    # ---------------- 한라산 & 곶자왈 ----------------
    scatter(L, "forest", 260, annulus(0, 0, 85, 245), 8.0, max_slope=0.75, trail_clear=4.0, scale=(0.85, 1.3),
            sink=0.15, block=0.0)
    scatter(L, "forest", 60, disc(-380, 20, 85), 3.0, trail_clear=4.0, scale=(0.85, 1.25), sink=0.15)
    add_deck(L, 7.0, 38.0, 180.0)

    # ---------------- 섬 전역 ----------------
    # 해안 현무암 갯바위 (백사장 제외)
    def coast_pt(rng):
        return rng.uniform(TX0 + 20, TX1 - 20), rng.uniform(TZ0 + 20, TZ1 - 20)
    placed = 0
    for _ in range(40000):
        if placed >= 170:
            break
        x, z = coast_pt(rng)
        h = H(x, z)
        if -0.9 < h < 1.6 and float(beach_weight(x, z)) < 0.25 and L.free(x, z, 1):
            L.add("rock", x, z, yaw=rng.uniform(0, 360), scale=(rng.uniform(0.9, 2.6), rng.uniform(0.7, 1.8),
                                                              rng.uniform(0.9, 2.4)), sink=0.3, foot=0.8)
            placed += 1
    scatter(L, "palm", 10, disc(-250, 430, 60), 0.8, trail_clear=3.0)
    scatter(L, "palm", 8, disc(150, -430, 60), 0.8, trail_clear=3.0)
    scatter(L, "camellia", 40, rect(-700, 700, -400, 400), 3.0, trail_clear=4.0)
    scatter(L, "forest", 60, rect(-700, 700, -420, 420), 4.0, trail_clear=4.0)
    scatter(L, "eulalia", 120, rect(-700, 700, -420, 420), 4.0, trail_clear=2.0, scale=(0.8, 1.2))
    scatter(L, "rock", 40, rect(-700, 700, -420, 420), 2.0, trail_clear=3.0, scale=(0.5, 1.2), sink=0.3)
    # 올레 이정표: 트레일 따라 ~55m 마다
    for tr in TRAILS:
        acc = 25.0
        for a, b2 in zip(tr[:-1], tr[1:]):
            seg = math.hypot(b2[0] - a[0], b2[1] - a[1])
            dirx, dirz = (b2[0] - a[0]) / seg, (b2[1] - a[1]) / seg
            t = acc
            while t < seg:
                x, z = a[0] + dirx * t + dirz * 1.9, a[1] + dirz * t - dirx * 1.9
                if H(x, z) > 0.5:
                    L.add("sign", x, z, yaw=yaw_to(dirx, dirz) + 90, sink=0.15, block=0.3)
                t += 55.0
            acc = t - seg
    # 봉수대 석단
    for name, tp, look, bc in REGIONS:
        L.add("beacon", bc[0], bc[1], yaw=rng.uniform(0, 360), sink=0.35, foot=1.6, block=2.4)
    # 2차: 협재 백사장 유목(dead_tree_trunk_02 스캔)·조개껍데기(lambis_shell 스캔). 별도 난수라 기존 배치는 그대로
    main_rng, L.rng = L.rng, np.random.default_rng(77)
    scatter(L, "driftwood", 7, rect(-575, -420, 140, 186), 0.35, max_h=1.6, trail_clear=3.0, scale=(0.45, 0.8), sink=0.12)
    scatter(L, "shell", 18, rect(-575, -420, 140, 186), 0.25, max_h=1.4, trail_clear=1.5, scale=(0.8, 1.3), sink=0.01)
    L.rng = main_rng
    return L


# ======================================================================================
# 환경 glTF (GPU 인스턴싱)
# ======================================================================================
def build_environment(L: Layout):
    g = GltfBuilder("jeju_environment")
    M = std_materials(g)
    rng = np.random.default_rng(99)
    variants = {
        "hareubang": [P.hareubang(rng)],
        "house": [P.chogajip(rng), P.chogajip(rng, 7.2, 4.0)],
        "wall": [P.wall_segment(rng) for _ in range(3)],
        "lighthouse": [P.lighthouse(rng)],
        "columns": [P.columnar_joints(rng) for _ in range(2)],
        "rock": [P.coastal_rock(rng, k) for k in range(3)],
        "pier": [P.pier()],
        "deck": [P.view_deck()],
        "beacon": [P.beacon_base(rng)],
        "altar": [P.wish_altar(rng)],
        "tower": [P.bangsatap(rng)],
        "sign": [P.olle_sign(rng)],
        "lantern": [P.stone_lantern(rng)],
        "hut": [P.enterable_hut(rng)],
        "driftwood": [P.driftwood(rng)],
        "shell": [P.beach_shell(rng) for _ in range(2)],
    }
    # 충돌·음향용 저폴리 변형 (스캔 돌담·바위는 삼각형이 많아 엔진 음향 기하 한도 40만을 넘는다)
    P.LOW = True
    low = {"wall": [P.wall_segment(np.random.default_rng(5 + k)) for k in range(3)],
           "rock": [P.coastal_rock(rng, k) for k in range(3)]}
    P.LOW = False
    stats = {}
    for kind, insts in L.inst.items():
        if kind in FOL_KINDS:  # 나무·억새·풀은 FoliageField (build_land)
            continue
        meshes = [add_prop(g, M, f"{kind}_{k}", parts) for k, parts in enumerate(variants[kind])]
        for n, (t, q, s) in enumerate(insts):
            g.node(meshes[n % len(meshes)], t=t, r=q, s=s)
        stats[kind] = len(insts)
    info = g.save(MESHES / "jeju_environment.gltf")
    info["instances"] = stats
    return [info, build_collision(L, {**variants, **low})]


# 충돌에서 빼는 것: 잎 카드·풀(통과), 부두·전망 데크(지면 높이를 따라 걷는 현재 방식에서는 바닥판이 벽이 된다)
NO_COLLIDE_KINDS = {"pier", "deck", "grass", "eulalia", "shell"}
NO_COLLIDE_PARTS = {"leaf_tangerine", "leaf_camellia", "leaf_forest", "palm", "ribbon", "rope"}


def is_wood(key):
    """나무 줄기·가지 부분 키 (절차 나무 'bark', Poly Haven 나무 'ph_itN_trunk' / 'ph_itN_twig')."""
    return key == "bark" or key.endswith("_trunk") or key.endswith("_twig")


def is_leaf(key):
    """잎 반투과(FOL_LEAF_MAT)를 받을 부분: 줄기·가지도 아니고 열매 껍질(`*_peel`)도 아닌 것."""
    return not is_wood(key) and not key.endswith("_peel")


def no_collide_part(key):
    return key in NO_COLLIDE_PARTS or key.endswith("_leaf") or key.endswith("_twig") or key.endswith("_peel")


def simple_trunk(m: Mesh, radius=0.3, max_h=3.2) -> Mesh:
    """스캔 줄기(6천 삼각형)를 충돌·음향용 육각기둥으로 (엔진 음향 기하 한도 40만 삼각형 때문)."""
    p = m.arrays()[0]
    return Mesh().extend(prism(radius, radius * 0.8, min(max_h, float(p[:, 1].max())), 6, y0=0.0))


def ph_tree_fn(ids, height):
    """FOL_TREES 용: Poly Haven 나무(island_tree_0N, CC0)를 LOD0/LOD1 부분 사전으로. 변형 순번마다 ids 를 돈다."""
    count = [0]

    def fn(rng):
        n = ids[count[0] % len(ids)]
        count[0] += 1
        h = height * float(rng.uniform(0.9, 1.15))
        lods = []
        for lod in (0, 1):
            parts = PH.tree_parts(f"island_tree_0{n}", h, lod, seed=n * 13 + count[0])
            lods.append({f"ph_it{n}_" + {"bark": "trunk", "twig": "twig", "leaf_ph": "leaf"}[k]: m for k, m in parts.items()})
        return tuple(lods)
    return fn


def house_guard(thatch: Mesh, height=8.0) -> Mesh:
    """처마 윤곽을 위로 늘인 벽과 뚜껑. 비탈에 묻힌 집은 점프하면 2m 벽을 넘어 지붕 속에 들어가진다.
    윤곽 = 처마 아래쪽(최저점 +0.2m 안) 정점을 방위각 72칸으로 나눠 칸마다 가장 바깥 점."""
    p = thatch.arrays()[0]
    low = p[p[:, 1] < p[:, 1].min() + 0.2]
    ang = np.arctan2(low[:, 2], low[:, 0])
    rad = np.hypot(low[:, 0], low[:, 2])
    bins = np.floor((ang + math.pi) / (2 * math.pi) * 72).astype(int) % 72
    ring = []
    for k in range(72):
        sel = np.where(bins == k)[0]
        if len(sel):
            j = sel[rad[sel].argmax()]
            ring.append((low[j, 0], low[j, 2]))
    ring = np.array(ring)
    m, n = Mesh(), len(ring)
    pts = [(x, y, z) for y in (0.0, height) for x, z in ring]
    idx = []
    for i in range(n):
        j = (i + 1) % n
        idx += [i, n + i, j, j, n + i, n + j]  # 바깥을 향하는 옆면
    for i in range(1, n - 1):
        idx += [n, n + i + 1, n + i]  # 위를 향하는 뚜껑
    nrm = [normalize(np.array([[x, 0.0, z]]))[0] for _ in range(2) for x, z in ring]
    return m.add(pts, nrm, np.zeros((2 * n, 2)), idx)


def build_collision(L: Layout, variants):
    """렌더 환경과 같은 배치의 단단한 부분만 담은 충돌 전용 glTF (씬의 mesh 콜라이더가 읽는다)."""
    g = GltfBuilder("jeju_collision")
    mat = g.material("collision")
    for kind, insts in L.inst.items():
        if kind in NO_COLLIDE_KINDS or kind in FOL_KINDS:
            continue
        meshes = []
        for k, parts in enumerate(variants[kind]):
            solid = [(m, mat) for key, m in parts.items() if not no_collide_part(key)]
            if kind == "house":
                solid.append((house_guard(parts["thatch"]), mat))
            meshes.append(g.mesh(f"{kind}_{k}", solid))
        for n, (t, q, s) in enumerate(insts):
            g.node(meshes[n % len(meshes)], t=t, r=q, s=s)
    # FoliageField 나무: 엔진이 뿌릴 자리(place_foliage)에 줄기·가지만
    for kind, picks in L.fol.items():
        if kind in NO_COLLIDE_KINDS:
            continue
        meshes = [g.mesh(f"{kind}_{k}", [(simple_trunk(m) if key.endswith("_trunk") else m, mat)
                                         for key, m in lod0.items() if not no_collide_part(key)])
                  for k, (lod0, _) in enumerate(tree_variants()[kind])]
        for t, q, s, v, _ in picks:
            g.node(meshes[v], t=t, r=q, s=s)
    return g.save(MESHES / "jeju_collision.gltf")


def build_single(name, parts_fn, mats):
    """mats: parts 키 -> 재질 파일 이름 (glTF 재질 이름은 parts 키)."""
    g = GltfBuilder(name)
    rng = np.random.default_rng(sum(map(ord, name)))
    parts = parts_fn(rng)
    mm = {k: g.material(k, **PM.load(mats[k])) for k in parts}
    g.node(g.mesh(name, [(m, mm[k]) for k, m in parts.items()]), name=name)
    return g.save(MESHES / f"{name}.gltf")


# 인터랙티브 glTF: 이름 -> (소품 함수, parts 키 -> materials/props 재질 파일)
INTERACTIVES = {
    "tangerine_fruit": (P.tangerine_fruit, {"peel": "tangerine_peel", "leaf": "leaf_camellia"}),
    "basalt_stone": (P.basalt_stone, {"rock": "rockface"}),
    "haenyeo_pearl": (P.haenyeo_pearl, {"shell": "pearl_shell", "pearl": "haenyeo_pearl"}),
    "haenyeo_conch": (P.haenyeo_conch, {"conch": "haenyeo_conch"}),  # 2차: lambis_shell 스캔
    "beacon_flame": (P.beacon_flame, {"flame": "beacon_flame", "flame_core": "beacon_flame_core"}),
    "harvest_basket": (P.harvest_basket, {"weave": "ph_wicker"}),  # 2차: wicker_basket_02 스캔
    "tewak_buoy": (P.tewak_buoy, {"tewak": "tewak", "weave": "tewak_weave"}),
    "lighthouse_beam": (P.lighthouse_beam, {"beam": "lighthouse_beam"}),
    "seagull": (P.seagull, {"gull_white": "gull_white", "gull_gray": "gull_gray", "gull_beak": "gull_beak"}),
    "tewoo_boat": (P.tewoo_boat, {"wood": "weathered_wood", "ph_driftwood": "ph_driftwood"}),  # 2차: 통나무 스캔
    "viewfinder_frame": (P.viewfinder_frame, {"hud": "viewfinder_hud"}),
}


def build_interactives():
    return [build_single(name, fn, mats) for name, (fn, mats) in INTERACTIVES.items()]


# ======================================================================================
# 씬 JSON
# ======================================================================================
# ======================================================================================
# G01·G02 본 지형(Terrain) + ECR-G03 식생 대량 배치(FoliageField)
# Terrain 값은 tools/gen_terrain_assets.py 가 쓴 assets/terrain/terrain.json (0.5m 하이트맵·8레이어). 엔진은 첫 Terrain
# 하나만 그리고 FoliageField 도 그 엔티티 것만 뿌리므로 둘을 한 엔티티에 둔다. 협재 히어로 패치 자리는 구멍(hole)으로
# 비우고 메시 패치(build_terrain)가 덮는다. 걷기·소품 높이는 지금처럼 지형 함수(jejuHeight)가 정한다 -> 콜라이더 없음.
# 식생 배치 규칙(길·건물·소품 주변·모래·호수 비움)은 배치 마스크(assets/foliage/placement0.png)에 굽는다(fol_mask).
# ======================================================================================
FOL = ASSETS / "foliage"
TERRAIN_DIR = ASSETS / "terrain"
# 소품 종류별 비우는 반경(m). 벽·바위는 풀이 메시 안에 묻혀 보이지 않아 비우지 않는다
FOL_CLEAR = {"house": 8.0, "pier": 26.0, "deck": 5.0, "altar": 7.0, "beacon": 3.0, "tower": 3.0, "lighthouse": 7.0,
             "lantern": 1.5, "sign": 1.0, "hareubang": 1.5, "columns": 6.0, "hut": 9.0}


# ECR-G04 역광 투과: 재질 파일이 glTF 재질 위에 translucency 를 얹는다(값은 materials/foliage_*.yun.mat.json)
FOL_MAT = "../materials/foliage_{}.yun.mat.json"
FOL_LEAF_MAT = FOL_MAT.format("leaf")  # 나무 잎 부분(part_materials)에만. 줄기는 glTF 재질 그대로


def foliage_wind():
    """ECR-G04 전역 바람(첫 WindSettings 하나만 쓰인다). 북서 계절풍, 엔진 기본 세기·돌풍.
    캐릭터(CharacterController 발)가 0.8m 안의 풀을 밀어낸다."""
    return {"id": "jeju_wind", "name": "JejuWind", "tags": ["environment", "wind"], "components": {
        "Transform": tf((0, -100, 0)),
        "WindSettings": {"direction": [0.6, 0.8], "strength": 1.0, "gust_strength": 0.5,
                         "interaction_radius_m": 0.8, "interaction_strength": 1.0}}}


def fol_rules(cx, cz, L: Layout, ents):
    """셀 중심 (cx, cz) 에서 잔디·억새를 허용할지 (bool 2장). G03 운반용 mask.png 와 같은 규칙."""
    h = jeju_height(cx, cz)
    sand = (beach_weight(cx, cz) * 1.6 - 0.25 > 0.2) & (h < 3.6)  # 지형 텍스처의 모래밭(bake_region 과 같은 경계)
    td = trail_dist(cx, cz)
    ok = (h > 2.2) & ~sand & (td > 1.6)
    ok &= ~in_lake(cx, cz, h, LAKE_CLEAR_FOLIAGE)
    holes = [(x, z, r + 0.5) for x, z, r in L.blocked]
    holes += [(t[0], t[2], FOL_CLEAR[k]) for k, insts in L.inst.items() if k in FOL_CLEAR for t, _, _ in insts]
    for e in ents:  # 미니게임·연출 소품(땅 위에 있는 것만)
        tr = e["components"].get("Transform")
        if tr and "MeshRenderer" in e["components"] and any(tr["position"]):
            x, y, z = tr["position"]
            if abs(y - H(x, z)) < 6.0:
                holes.append((x, z, 2.5))
    sp = cx[0, 1] - cx[0, 0]
    x0, z0 = cx[0, 0] - sp / 2, cz[0, 0] - sp / 2
    nh, nw = cx.shape
    for x, z, r in holes:
        i0, i1 = int(max(0, (x - r - x0) // sp)), int(min(nw, (x + r - x0) // sp + 1))
        j0, j1 = int(max(0, (z - r - z0) // sp)), int(min(nh, (z + r - z0) // sp + 1))
        if i0 < i1 and j0 < j1:
            sub = ok[j0:j1, i0:i1]
            sub &= np.hypot(cx[j0:j1, i0:i1] - x, cz[j0:j1, i0:i1] - z) >= r
    patch = wfbm(cx, cz, 30.0, 3, 41)                        # 풀 무더기: 밭 사이사이 빈 곳
    grass = ok & (T.ss(0.40, 0.50, patch) >= 0.5)
    eul = ok & (td > 3.5) & (T.ss(150, 110, np.hypot(cx - SAEBYEOL[0], cz - SAEBYEOL[1]))
                             * T.ss(0.45, 0.55, wfbm(cx, cz, 18.0, 2, 43)) >= 0.5)
    return grass, eul


def fol_mask(L: Layout, ents):
    """식생 배치 마스크 assets/foliage/placement0.png (FoliageField.placement_masks, 0.5m 셀 = 바이옴 스플랫 격자).
    R = 잔디 다발 허용(fol_rules 그대로, 바이옴 무관 -> 옛 mask.png 와 같은 규칙), G = 억새 허용(fol_rules ∩ 바이옴 L1 ≥ 0.5),
    B·A = 0 (나무·큰 억새 다발은 placements 로 자리를 직접 준다). 값은 0/255.
    엔진은 종의 splat_layer 채널을 렌더 스플랫 대신 이 마스크에서 최근접으로 읽어 min_splat_weight 와 비교한다."""
    from PIL import Image
    l1 = np.asarray(Image.open(TERRAIN_DIR / "splat0.png").convert("RGBA"))[..., 1]
    nh, nw = l1.shape
    sp = (TX1 - TX0) / nw
    out = np.zeros((nh, nw, 4), np.uint8)
    for r0 in range(0, nh, 256):  # 행 0 = TZ0 (엔진 scatter 의 v = z / extent_z)
        rows = slice(r0, min(r0 + 256, nh))
        cx, cz = np.meshgrid(TX0 + (np.arange(nw) + 0.5) * sp, TZ0 + (np.arange(rows.start, rows.stop) + 0.5) * sp)
        grass, eul = fol_rules(cx, cz, L, ents)
        out[rows, :, 0] = grass * 255
        out[rows, :, 1] = (eul & (l1[rows] >= 128)) * 255
    FOL.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(FOL / "placement0.png", optimize=False, compress_level=9)
    return {"grass": float((out[..., 0] > 0).sum() * sp * sp), "eulalia": float((out[..., 1] > 0).sum() * sp * sp)}  # m^2


SHORE_FOAM_MASK = TERRAIN_DIR / "shore_foam_mask.png"
SHORE_FOAM_PX_M = 2.0     # 마스크 해상도(m/px). 포말 띠(수심 0~1.2m)는 해저 경사 1:6 에서 폭 약 7m
# 협재 히어로 패치: 안쪽은 구운 포말(bake_region)이 있어 동적 포말을 SHORE_FOAM_HERO_IN 으로 낮추고, 패치 알파가 섞이는
# 경계 띠(안쪽 HERO_FEATHER_M)에서 시작해 바깥 SHORE_FOAM_HERO_RAMP_M 까지 1 로 올린다. 옛 규칙(안 0, 밖 30m 에 걸쳐
# 0 -> 1)은 경계 밖 약 15m 가 구운 포말도 동적 포말도 없는 맨물이었다.
SHORE_FOAM_HERO_IN = 0.55
SHORE_FOAM_HERO_RAMP_M = 12.0
SHORE_FOAM_COLUMNS_R = (14.0, 26.0)           # 주상절리 기둥 중심에서 0 -> 1 (기둥 밑동 흰 테 방지)
# 해저 경사 SHORE_FOAM_GENTLE -> 1. 협재 만 같은 완경사(포말 띠 경사 중앙값 0.05~0.07)는 띠가 수십 m 로 넓어져
# 강하면 물결 무늬가 되므로 낮추되, 0 으로 끄면 만 둘레 물가가 통째로 맨물이 된다. 열린 해안(중앙값 0.13)은 그대로
SHORE_FOAM_SLOPE = (0.06, 0.10)
SHORE_FOAM_GENTLE = 0.45


def shore_foam_mask(L: Layout):
    """WaterSurface.shore_foam_mask (R = 해안 포말 강도 배수, UV = Terrain.splatmaps / placement_masks 와 같음).
    엔진 포말은 수심만 보므로 물을 뚫는 메시 둘레에도 흰 테가 생긴다. 그래서 해안선(해저가 -3m 보다 얕은 곳)만 1로 두고,
    - 협재 히어로 패치(포말이 텍스처에 구워져 있음) 안은 SHORE_FOAM_HERO_IN, 경계 띠부터 밖 SHORE_FOAM_HERO_RAMP_M 까지 1,
    - 완경사 해저(SHORE_FOAM_SLOPE)는 SHORE_FOAM_GENTLE 로 낮추고, 주상절리 기둥 둘레는 0 으로 칠한다."""
    from PIL import Image
    nw, nh = int(round((TX1 - TX0) / SHORE_FOAM_PX_M)), int(round((TZ1 - TZ0) / SHORE_FOAM_PX_M))
    # 엔진은 텍셀 중심 정렬 선형 필터: 텍셀 i 의 중심 u = (i + 0.5) / nw
    cx, cz = np.meshgrid(TX0 + (np.arange(nw) + 0.5) * SHORE_FOAM_PX_M, TZ0 + (np.arange(nh) + 0.5) * SHORE_FOAM_PX_M)
    h = jeju_height(cx, cz)
    m = T.ss(-6.0, -3.0, h)  # 깊은 바다의 배·부표 둘레는 0
    gz, gx = np.gradient(h, SHORE_FOAM_PX_M)
    m = m * T.lerp(SHORE_FOAM_GENTLE, 1.0, T.ss(*SHORE_FOAM_SLOPE, np.hypot(gx, gz)))
    x0, x1, z0, z1 = HERO_BOUNDS
    ex, ez = np.maximum(x0 - cx, cx - x1), np.maximum(z0 - cz, cz - z1)  # 부호 거리: 밖 +, 안 -
    d = np.where((ex > 0) | (ez > 0), np.hypot(np.maximum(ex, 0), np.maximum(ez, 0)), np.maximum(ex, ez))
    m = m * T.lerp(SHORE_FOAM_HERO_IN, 1.0, T.ss(-HERO_FEATHER_M, SHORE_FOAM_HERO_RAMP_M, d))
    for t, _, _ in L.inst.get("columns", []):
        m = m * T.ss(*SHORE_FOAM_COLUMNS_R, np.hypot(cx - t[0], cz - t[2]))
    v = np.round(np.clip(m, 0, 1) * 255).astype(np.uint8)
    out = np.zeros((nh, nw, 4), np.uint8)
    out[..., 0] = v  # 행 0 = TZ0
    out[..., 3] = 255
    Image.fromarray(out, "RGBA").save(SHORE_FOAM_MASK, optimize=False, compress_level=9)
    return float((v > 127).sum() * SHORE_FOAM_PX_M ** 2)  # m^2 (마스크 ≥ 0.5)


# ---- FoliageField 나무·억새 (감귤·동백·야자·곶자왈 활엽수·정적 억새) ----
# 레이아웃(build_layout)의 나무 자리·yaw·크기를 FoliageSpecies.placements 로 그대로 넣는다(density 0 = 자리만).
# 높이는 엔진이 지형 표면에서 잰다(placements_on_terrain). 엔진이 그리는 나무 = L.fol 이고, 충돌(줄기)과
# 감귤 열매 위치도 L.fol 에서 나온다.
FOL_SEED = 11  # FoliageField.seed (잔디·억새 산포, 바람 위상)
FOL_BASE_SPECIES = 2  # 0 잔디, 1 억새(바이옴 마스크) 다음부터 나무 종
# kind: 소품 함수(-> (LOD0, LOD1) parts), 변형 수, 박는 깊이(m, 메시에 굽는다), LOD1·임포스터·컬 거리(m), 그림자.
#       임포스터 거리: 엔진 688319f 가 임포스터에도 커버리지 보존 알파·CSM 그림자를 주므로 멀리 밀 필요 없이
#       LOD1 바로 뒤(+60~100m)로 둔다. 잎 alpha_cutoff 는 0.5(엔진 권고).
FOL_TREES = {
    "tangerine": dict(fn=P.tangerine_tree, variants=2, sink=0.10, lod1=20.0, impostor=60.0, cull=500.0, shadows=True),
    "camellia": dict(fn=ph_tree_fn((2, 3), 4.4), variants=2, sink=0.08, lod1=25.0, impostor=100.0, cull=600.0, shadows=True),
    "palm": dict(fn=P.palm_tree, variants=2, sink=0.20, lod1=35.0, impostor=140.0, cull=900.0, shadows=True),
    "forest": dict(fn=ph_tree_fn((1, 2, 3), 6.0), variants=3, sink=0.15, lod1=30.0, impostor=140.0, cull=900.0, shadows=True),
    # 새별오름·섬 전역의 큰 억새 다발(정적 배치). 메시는 foliage_eulalia_clump(.gltf, _lod1.gltf, 잎 띠 + 이삭 카드)
    "eulalia": dict(fn=None, variants=1, sink=0.0, lod1=0.0, impostor=70.0, cull=300.0, shadows=False),
}
EULALIA_SPECIES = {"mesh": "../assets/meshes/foliage_eulalia_clump.gltf", "lod1_mesh": "../assets/meshes/foliage_eulalia_clump_lod1.gltf",
                   "lod1_distance_m": 30.0, "material": FOL_MAT.format("eulalia")}
FOL_KINDS = set(FOL_TREES) | {"grass"}  # 환경·충돌 glTF 에서 빠지는 종류 (작은 풀은 FoliageField 잔디가 대신)


def tree_variants():
    """kind -> [(LOD0 parts, LOD1 parts)] (박는 깊이 적용 전). 결정론적이라 매번 같다."""
    global _TREE_VARIANTS
    if "_TREE_VARIANTS" not in globals():
        out = {}
        for kind, cfg in FOL_TREES.items():
            if cfg["fn"] is None:
                continue
            rng = np.random.default_rng(sum(map(ord, kind)) * 7 + 99)
            out[kind] = [cfg["fn"](rng) for _ in range(cfg["variants"])]
        _TREE_VARIANTS = out
    return _TREE_VARIANTS


def fol_species_list():
    """FoliageField 나무 종 [(kind, variant, 종 번호)] (씬 species 순서와 같다)."""
    out = []
    for kind, cfg in FOL_TREES.items():
        for v in range(cfg["variants"]):
            out.append((kind, v, FOL_BASE_SPECIES + len(out)))
    return out


def terrain_heights():
    tj = json.loads((TERRAIN_DIR / "terrain.json").read_text(encoding="utf-8"))
    t = tj["Terrain"]
    raw = np.fromfile(TERRAIN_DIR / Path(t["heightmap"]).name, "<u2").reshape(t["heightmap_height"], t["heightmap_width"])
    h = np.float32(t["height_offset"]) + np.float32(t["height_scale"]) * (raw.astype(np.float32) / np.float32(65535.0))
    return tj, h.astype(np.float32)


def sample_heights(h, spacing, x, z):
    """엔진 sample_heightfield (삼각형 보간, f32) 거울."""
    hh, ww = h.shape
    sp = np.float32(spacing)
    u = np.clip(np.asarray(x, np.float32) / sp, 0, np.float32(ww - 1))
    v = np.clip(np.asarray(z, np.float32) / sp, 0, np.float32(hh - 1))
    i = np.minimum(u.astype(np.int64), ww - 2)
    j = np.minimum(v.astype(np.int64), hh - 2)
    fx, fz = u - i.astype(np.float32), v - j.astype(np.float32)
    h00, h10, h01, h11 = h[j, i], h[j, i + 1], h[j + 1, i], h[j + 1, i + 1]
    return np.where(fz >= fx, h00 + fz * (h01 - h00) + fx * (h11 - h01), h00 + fx * (h10 - h00) + fz * (h11 - h10))


def place_foliage(L: Layout):
    """L.fol[kind] = [(월드 위치, 회전, 크기, 변형, 자리)] 엔진이 그릴 나무. 자리 = FoliageSpecies.placements 항목
    (x·z 지형 로컬, y 0 = 지형 표면). 위치는 반올림한 자리 값에서 다시 계산해 충돌·열매가 엔진과 같은 점을 쓴다.
    나무 종류의 L.inst 는 실제 자리(박는 깊이를 뺀 메시 원점)로 바뀐다(감귤 열매 등이 쓴다)."""
    tj, heights = terrain_heights()
    t = tj["Terrain"]
    ox, oy, oz = (float(v) for v in tj["transform_position"])
    sp = t["sample_spacing_m"]
    ext = ((t["heightmap_width"] - 1) * sp, (t["heightmap_height"] - 1) * sp)
    L.fol, missed = {}, {}
    for kind, cfg in FOL_TREES.items():
        fol, inst = [], []
        for n, (pos, q, s) in enumerate(L.inst.get(kind, [])):
            lx, lz = round(pos[0] - ox, 3), round(pos[2] - oz, 3)
            if not (0.0 <= lx <= ext[0] and 0.0 <= lz <= ext[1]):
                missed[kind] = missed.get(kind, 0) + 1
                continue
            yaw = round(math.degrees(2.0 * math.atan2(q[1], q[3])) % 360.0, 3)  # 나무는 yaw 만 (quat_from_euler_yxz)
            sc = round(float(s[0]), 4)
            y = oy + float(sample_heights(heights, sp, lx, lz))
            r = math.radians(yaw)
            qq = (0.0, math.sin(r / 2), 0.0, math.cos(r / 2))  # 엔진 instance_local_to_world 와 같은 +Y 회전
            wx, wz = ox + lx, oz + lz
            fol.append(((wx, y, wz), qq, (sc, sc, sc), n % cfg["variants"],
                        {"position": [lx, 0.0, lz], "yaw_deg": yaw, "scale": sc}))
            inst.append(((wx, y - cfg["sink"] * sc, wz), qq, (sc, sc, sc)))
        L.fol[kind] = fol
        L.inst[kind] = inst
    return {k: len(v) for k, v in L.fol.items()}, missed


def wind_colors(parts, height):
    """COLOR_0 바람 가중치 (R 가지 흔들림, G 잎 떨림, B 위상, A 얇음 = 1). 반투과는 잎 부분에만 part_materials 로
    준다(FOL_LEAF_MAT, 줄기는 glTF 재질 그대로 반투과 0). 줄기: 흔들림 약하게·떨림 0. 잎: 줄기 축에서 멀수록 크게
    흔들린다. 위상은 위치의 느린 함수라 한 카드 안에서 거의 같다(카드가 찢어지지 않음)."""
    for key, m in parts.items():
        p = m.arrays()[0]
        r = np.hypot(p[:, 0], p[:, 2])
        phase = np.mod(0.37 * p[:, 0] + 0.21 * p[:, 1] + 0.53 * p[:, 2], 1.0)
        if is_wood(key):
            rgba = np.c_[np.clip(r / (0.5 * height), 0, 1) * 0.5, np.zeros_like(r), phase, np.ones_like(r)]
        else:
            rgba = np.c_[np.clip(0.3 + 0.7 * r / max(r.max(), 1e-3), 0, 1), np.ones_like(r), phase, np.ones_like(r)]
        m.set_colors(rgba)
    return parts


def build_foliage_meshes(L: Layout):
    """나무 종 glTF (LOD0, LOD1) 를 쓰고 FoliageField species 항목(자리 = L.fol)을 돌려준다."""
    out = []
    for kind, v, _ in fol_species_list():
        cfg = FOL_TREES[kind]
        entry = {"density_per_m2": 0.0, "impostor_distance_m": cfg["impostor"], "cull_distance_m": cfg["cull"],
                 "fade_width_m": 6.0, "cast_shadows": cfg["shadows"],
                 "placements": [f[4] for f in L.fol.get(kind, []) if f[3] == v]}
        if cfg["fn"] is None:  # 억새 다발
            out.append({**EULALIA_SPECIES, **entry})
            continue
        files = {}
        for lod, parts in zip(("", "_lod1"), tree_variants()[kind][v]):
            sunk = {k: Mesh().extend(m, np.array([[1, 0, 0, 0], [0, 1, 0, -cfg["sink"]], [0, 0, 1, 0], [0, 0, 0, 1.0]]))
                    for k, m in parts.items()}
            height = max(float(m.arrays()[0][:, 1].max()) for m in sunk.values())
            wind_colors(sunk, height)
            name = f"foliage_{kind}_{v}{lod}"
            g = GltfBuilder(name)
            g.node(g.mesh(name, [(m, g.material(k, **PM.load(STD_MATERIALS[k]))) for k, m in sunk.items()]), name=name)
            g.save(MESHES / f"{name}.gltf")
            files[lod] = f"../assets/meshes/{name}.gltf"
        leaves = [{"part": k, "material": FOL_LEAF_MAT} for k in tree_variants()[kind][v][0] if is_leaf(k)]
        if E26.FEATURES["pivot_wind"]:
            entry["pivot_wind"] = True  # 0634463: 엔진이 로드 때 피벗을 자동으로 굽는다(에셋 변경 없음)
        out.append({"mesh": files[""], "lod1_mesh": files["_lod1"], "lod1_distance_m": cfg["lod1"],
                    "part_materials": leaves, **entry})
    return out


def build_land(L: Layout, ents):
    """본 Terrain + FoliageField 엔티티. 식생 glTF 도 쓴다."""
    tj = json.loads((TERRAIN_DIR / "terrain.json").read_text(encoding="utf-8"))
    terrain = dict(tj["Terrain"])
    ox, _oy, oz = tj["transform_position"]
    x0, x1, z0, z1 = HERO_BOUNDS
    m = HERO_FEATHER_M
    terrain["holes"] = [{"min": [x0 + m - ox, z0 + m - oz], "max": [x1 - m - ox, z1 - m - oz], "cut_collider": False}]
    terrain["generate_collider"] = False
    terrain["macro_tint_strength"] = 0.5  # 2차 룩뎁: 매크로 색(과포화 초록)보다 레이어 사진 결이 보이게
    areas = fol_mask(L, ents)
    print("      식생 마스크 허용(m²):", {k: round(v) for k, v in areas.items()})
    # 식생 메시: 환경 glTF 와 같은 소품 함수·재질
    for name, fn, seed, lod in (("grass_tuft", P.grass_tuft, 7, 0), ("grass_tuft_lod1", P.grass_tuft, 7, 1),
                                ("eulalia_clump", P.eulalia_clump, 8, 0), ("eulalia_clump_lod1", P.eulalia_clump, 8, 1)):
        g = GltfBuilder(f"foliage_{name}")
        parts = fn(np.random.default_rng(seed)) if not lod else fn(np.random.default_rng(seed), lod=1)
        k = next(iter(parts))  # 단일 재질 (grass / eulalia), std_materials 와 같은 파일
        mat = g.material(k, **PM.load(STD_MATERIALS[k]))
        g.node(g.mesh(name, [(parts[k], mat)]), name=name)
        g.save(MESHES / f"foliage_{name}.gltf")
    # 2차: LOD0 = grass_medium_01 스캔 포기(약 1천 삼각형), 14m 밖은 같은 아틀라스의 포기 사진 카드 3장
    grass = {"mesh": "../assets/meshes/foliage_grass_tuft.gltf", "lod1_mesh": "../assets/meshes/foliage_grass_tuft_lod1.gltf",
             "lod1_distance_m": 10.0, "material": FOL_MAT.format("grass"), "density_per_m2": 0.45,
             "splat_layer": 0, "min_splat_weight": 0.5, "min_normal_y": 0.85, "min_scale": 0.7, "max_scale": 1.3,
             "impostor_distance_m": 0.0, "cull_distance_m": 90.0, "fade_width_m": 12.0, "cast_shadows": False}
    grass_field = {"GrassField": E26.GRASS_FIELD} if E26.FEATURES["grass_field"] else {}
    return {"id": "jeju_land", "name": "JejuLand", "tags": ["static", "ground", "foliage"], "components": {
        "Transform": tf(tj["transform_position"]),
        "Terrain": terrain,
        **grass_field,
        "FoliageField": {"seed": FOL_SEED, "max_instances": 400000, "shadow_mesh_cascades": 1, "placement_masks": ["../assets/foliage/placement0.png"],
                         "species": [
            grass,
            {**EULALIA_SPECIES, "density_per_m2": 0.15, "splat_layer": 1,
             "min_splat_weight": 0.5, "min_normal_y": 0.8, "min_scale": 0.8, "max_scale": 1.2,
             "impostor_distance_m": 70.0, "cull_distance_m": 300.0, "fade_width_m": 12.0, "cast_shadows": False},
            *build_foliage_meshes(L)]}}}


# 2차 룩뎁: 원경 깊이 레이어 (경로 D 의 저안개·계곡 안개처럼 LocalFogVolume 으로 먼바다 연무·한라산 기슭 안개·호수 물안개)
FOG_VOLUMES = [
    ("fog_sea_haze_west", (-1150.0, 6.0, 0.0), (900.0, 24.0, 2400.0), 0.0035, 0.12, 90.0),
    ("fog_sea_haze_north", (0.0, 6.0, 900.0), (2600.0, 24.0, 700.0), 0.0035, 0.12, 90.0),
    ("fog_halla_foothill", (0.0, 70.0, 0.0), (520.0, 50.0, 520.0), 0.004, 0.05, 70.0),
    ("fog_lake_mist", (0.0, 129.5, 0.0), (44.0, 3.0, 44.0), 0.03, 0.6, 6.0),
]


def local_fog():
    out = []
    for fid, pos, scale, dens, falloff, noise in FOG_VOLUMES:
        out.append({"id": fid, "name": fid, "tags": ["environment", "fog"], "components": {
            "Transform": tf(pos, (0, 0, 0), scale),
            "LocalFogVolume": {"shape": "box" if "lake" not in fid else "ellipsoid", "density": dens, "albedo": [0.92, 0.94, 0.97],
                               "height_falloff": falloff, "edge_softness": 0.6, "noise_strength": 0.7, "noise_scale_m": noise,
                               "wind_mps": [1.5, 0.0, 0.5], "visible": True}}})
    return out


def tf(pos, rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)):
    return {"position": [round(float(v), 4) for v in pos], "rotation_euler_deg": [round(float(v), 3) for v in rot],
            "scale": [float(v) for v in scale]}


def mesh_r(mesh, cast=True):
    return {"mesh": f"../assets/meshes/{mesh}", "material": "", "cast_shadows": cast, "visible": True}


def script(module, props):
    return {"module_path": f"scripts/{module}", "props_json": json.dumps(props, ensure_ascii=False,
                                                                        separators=(",", ":")), "enabled": True}


BODY_LIFT = 0.25  # scripts/player_body.ts 의 BODY_LIFT 와 같아야 한다

def build_hut_entities():
    """진입 가능한 초가의 보이지 않는 부분: 벽·바닥·천장 박스 콜라이더(물리 + 엔진 acoustics 의 차폐·잔향 추정 입력),
    실내 잔향 구역, 호롱 불빛, 실내 감지 스크립트(바깥 바람 침대를 줄인다). 방향이 0/90/180/270도라 박스가 축 정렬이다."""
    if not HUT_INFO:
        return []
    h = HUT_INFO
    yaw = h["yaw"]
    c, sn = round(math.cos(math.radians(yaw))), round(math.sin(math.radians(yaw)))
    swap = abs(sn) == 1

    def world(lx, ly, lz):  # Ry(yaw): 로컬 +X -> (cos, -sin), +Z -> (sin, cos)
        return (h["x"] + lx * c + lz * sn, h["y"] + ly, h["z"] - lx * sn + lz * c)

    def box_ent(name, lx, ly, lz, hx, hy, hz):
        px, py, pz = world(lx, ly, lz)
        ex = (hz, hy, hx) if swap else (hx, hy, hz)
        return {"id": name, "name": name, "tags": ["static", "hut_collider"], "components": {
            "Transform": tf((px, py, pz)), "Collider": {"shape": "box", "half_extents": [round(v, 4) for v in ex]}}}

    F = P.HUT_FLOOR
    ents = []
    for i, (cx, cy, cz, hx, hy, hz) in enumerate(P.hut_walls()):
        ents.append(box_ent(f"hut_wall_{i}", cx, cy + F, cz, hx, hy, hz))
    iw, idp = P.HUT_W / 2 - P.HUT_T, P.HUT_D / 2 - P.HUT_T
    ents.append(box_ent("hut_ceiling", 0, P.HUT_H + F + 0.03, 0, iw, 0.03, idp))
    ents.append(box_ent("hut_floor", 0, F - 0.15, 0, iw, 0.15, idp))
    zx, zy, zz = world(0, F + 1.2, 0)
    ex = (idp, 1.2, iw) if swap else (iw, 1.2, idp)
    ents.append({"id": "hut_reverb", "name": "HutReverb", "tags": ["audio", "reverb"], "components": {
        "Transform": tf((zx, zy, zz)),
        "ReverbZone": {"shape": "box", "half_extents": [round(v, 3) for v in ex], "blend_distance_m": 0.4, "priority": 5,
                       "decay_time_s": 1.2, "early_delay_ms": 10.0, "early_gain": 0.5, "lowpass_hz": 5000.0, "wet": 0.5}}})
    lx, ly, lz = world(-0.2, F + 1.75, 0.5)
    ents.append({"id": "hut_lamp", "name": "HutLamp", "tags": ["light", "hut"], "components": {
        "Transform": tf((lx, ly, lz)),
        "PointLight": {"color": [1.0, 0.72, 0.4], "intensity_lumens": 900.0, "radius": 6.0, "source_radius": 0.1,
                       "flicker": 0.15}}})
    ents.append({"id": "hut_interior", "name": "HutInterior", "tags": ["audio", "hut"], "components": {
        "Transform": tf((zx, zy, zz)),
        "ScriptComponent": script("hut_interior.ts", {
            "cx": round(zx, 3), "cz": round(zz, 3), "hx": round(ex[0] if not swap else ex[0], 3), "hz": round(ex[2], 3),
            "y0": round(h["y"], 3), "y1": round(h["y"] + P.HUT_H + F, 3)})}})
    return ents


PENTA = [523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]


def build_scene(L: Layout):
    ents = []
    cx, cz = START["pos"]
    cy = H(cx, cz) + 1.72
    regions_json = [{"name": n, "x": tp[0], "z": tp[1], "lookX": lk[0], "lookZ": lk[1], "beaconX": bc[0],
                     "beaconZ": bc[1]} for n, tp, lk, bc in REGIONS]
    tour = TOUR
    ents.append({"id": "main_camera", "name": "MainCamera", "tags": ["camera", "listener", "player"],
                 "components": {
                     "Transform": tf((cx, cy, cz), (START["pitch"], -START["bearing"], 0.0)),
                     "Camera": {"fov_deg": 55.0, "near_plane": 0.3, "far_plane": 2400.0, "primary": True},
                     "AudioListener": {"active": True, "master_volume": 1.0, **E26.listener_extra()},
                     "ScriptComponent": script("walker_camera.ts", {
                         "eyeHeight": 1.72, "walkSpeed": 4.2, "runSpeed": 11.0, "turnSpeed": 90.0,
                         "regions": regions_json, "tour": [[float(x), float(z)] for x, z in tour]})}})
    sd = sun_dir()
    pitch = -math.degrees(math.asin(sd[1]))
    yaw = math.degrees(math.atan2(sd[0], sd[2]))
    ents.append({"id": "sun_main", "name": "SunLight", "tags": ["lighting", "sun"], "components": {
        "Transform": tf((0.0, 400.0, 0.0), (pitch, yaw, 0.0)),
        "DirectionalLight": {"color": [1.0, 0.80, 0.58], "intensity_lux": SUN_LUX, "cast_shadows": True},
        "ScriptComponent": script("time_of_day.ts", {})}})  # 하루 주기 설정은 time_of_day.ts 상단
    ents.append({"id": "sky_env", "name": "SkyEnvironment", "tags": ["environment", "postfx"], "components": {
        "SkyAtmosphere": {"sun_intensity": 22.0, "rayleigh_scattering": [5.8e-06, 1.35e-05, 3.31e-05],
                          "mie_scattering": 1.2e-05, "mie_anisotropy": 0.8, "planet_radius_km": 6360.0,
                          "atmosphere_height_km": 60.0, "ozone_density": 1.0,
                          # ECR-G07: 태양 방향으로 하늘·IBL 을 매 프레임 계산 + 볼류메트릭 구름.
                          # 켜면 environment_hdri 대신 동적 Sky-SH/IBL 을 쓴다(엔진이 경고 1줄을 남김).
                          # 구름 기본값(덮개 0.5, 그림자 1.0)은 걷는 곳 대부분을 그늘지게 해 황금빛 톤과 코스틱이
                          # 사라졌다. 덮개 0.3, 그림자 0.3 으로 낮춘다.
                          "dynamic_sky": True, "cloud_enabled": True,
                          # 2차 룩뎁(경로 D 설정 참고): 옅은 연무(mie 3배)·구름 무게감(덮개 0.45, 그림자 0.8)·하늘빛 0.85
                          "cloud_coverage": 0.45, "cloud_type": 0.3, "cloud_density": 0.6, "cloud_shadow_strength": 0.8,
                          "sky_intensity": 0.85},
        "PostProcessVolume": {"bloom_enabled": True, "bloom_intensity": 0.10, "bloom_threshold": 1.0,
                              "taa_enabled": True, "exposure_ev": 0.2, "volumetric_fog_enabled": True,
                              "fog_density": 0.0042, "fog_anisotropy": 0.6, "gtao_radius": 1.5,
                              # 룩뎁(경로 D 14/14 설정): 공기 원근·높이 안개·하늘빛 안개·미세 그림자·살짝 따뜻한 화이트밸런스
                              "aerial_perspective_strength": 1.0, "fog_height_falloff": 0.05, "fog_base_height": 0.0,
                              "fog_sky_ambient": 1.0, "fog_smooth_froxels": True, "micro_shadow_intensity": 0.6,
                              # 2차: 대비 1.15·채도 0.85(잔디·바다의 과포화 억제)·따뜻한 화이트밸런스(경로 D 1.08/0.88)
                              "tonemap_contrast": 1.15, "tonemap_saturation": 0.85, "vignette_intensity": 0.24,
                              "white_balance": [1.08, 1.0, 0.88],
                              "gtao_intensity": 0.62, "contact_shadows_enabled": True,
                              # ECR-10: Punchy 톤매핑 (하이라이트 덜 눌림, 휘도 p95 0.705 -> 0.868)
                              "tonemap_look": 1,
                              # ECR-G08: 히스토그램 자동 노출(exposure_ev 는 보정값으로 남음). 터널·숲 그늘 적응.
                              # DoF 는 기본 꺼 두고 포토 모드에서만 켠다(ECR-U06). 모션 블러는 끔(걷기 멀미 방지).
                              "auto_exposure_enabled": True,
                              # 엔진 72bfba8 신기능 (tools/engine2026.py FEATURES 로 켜고 끈다)
                              **E26.postprocess_extra()}}})
    ents.append({"id": "jeju_terrain", "name": "JejuTerrain", "tags": ["static", "ground"], "components": {
        "Transform": tf((0, 0, 0)), "MeshRenderer": mesh_r("jeju_terrain.gltf")}})
    # ECR-G05: 엔진 WaterSurface 바다(수심 흡수색·해안 포말·파도). 백록담 호수는 아래 baengnokdam_water.
    foam_area = shore_foam_mask(L)
    print(f"      해안 포말 마스크 ≥0.5 면적: {foam_area:.0f} m²")
    ents.append({"id": "jeju_ocean", "name": "EmeraldOcean", "tags": ["static", "water"], "components": {
        "Transform": tf((0, 0, 0)),
        # 클립맵 기본 6단은 투어·빠른 이동 고도(100m+)에서 수평선 앞에서 끊겨 9단으로 넓힌다
        "WaterSurface": {"sea_level_y": SEA_LEVEL, "clipmap_levels": 9,
                         # 먼바다 FFT 해상 상태(오너 결정, docs/experiments/fft_ocean_jejuolle/water_open_sea.json).
                         # 바람 세기(wind_speed_mps)는 엔진 기본을 쓴다
                         "wave_mode": "fft", "wave_spectrum": "jonswap", "fetch_km": 120.0,
                         "detiling": 1.0, "shallow_depth_m": 3.0,
                         # 지형 전환으로 사라진 해안 포말을 엔진 포말로 되살린다. 마스크(shore_foam_mask)가 협재 히어로
                         # 패치 안(포말이 구워져 있음)과 완경사 만은 낮추고, 주상절리 기둥 둘레는 0 으로 끈다
                         "shore_foam_intensity": 1.0,
                         "shore_foam_mask": "../assets/terrain/shore_foam_mask.png",
                         # ECR-G06: SSR 반사(가장 쌈), 얕은 물 코스틱, 해안 젖음 띠
                         "reflection_mode": "ssr", "caustics_intensity": 1.0,
                         "wet_darken": 0.5, "wet_roughness_drop": 0.7}}})
    # 백록담 화구호 WaterSurface: 호수 중심 원판(radius_m), 잔잔한 물결·짙은 녹색 흡수. 무한 바다를 먼저 그리고
    # 범위 수면을 그리므로 순서는 상관없지만, 젖은 해안선·shore_foam_mask 는 첫 수면(바다)만 쓴다.
    ents.append({"id": "baengnokdam_water", "name": "BaengnokdamWater", "tags": ["static", "water"], "components": {
        "Transform": tf((HALLA[0], LAKE_LEVEL, HALLA[1])),
        "WaterSurface": {"sea_level_y": LAKE_LEVEL, "radius_m": LAKE_RADIUS, "edge_softness_m": LAKE_EDGE_SOFT,
                         "wave_mode": "gerstner", "wave_height_m": 0.02, "wave_length_m": 2.5, "wind_dir_deg": 35.0,
                         "choppiness": 0.3,
                         # 화구호 녹색: 적·청을 빨리 먹고 녹색을 남긴다. 수심 최대 약 2.4m 라 경로 상한도 짧게
                         "absorption_rgb": [0.9, 0.12, 0.35], "scatter_color": [0.02, 0.22, 0.14],
                         "max_depth_m": 4.0,
                         # 물가 포말: 위에서 보면 도달선이 가는 흰 테두리로 보여서(메시 호수·0.15 모두) 거의 끈다.
                         # edge_fade_m 은 물이 지형에 닿는 선 자체를 알파로 풀어 흰 선 대신 젖은 경계로 보이게 한다
                         "shore_foam_depth_m": 0.6, "shore_foam_intensity": 0.05, "crest_foam_intensity": 0.0,
                         "edge_fade_m": 0.4,
                         # 반경 20m 호수: 클립맵 4단·25cm 셀이면 화구벽까지 덮는다(밖 패치는 그리지 않음)
                         "clipmap_levels": 4, "clipmap_cell_m": 0.25,
                         # 반사: ssr 은 눈높이에서 레이 적중·미스 경계가 세로 띠로 갈라지고, ibl 은 화구 안에 하늘을 비춘다.
                         # planar 는 화구벽을 거울상으로 비춘다(파고 0.04m 이면 빈 픽셀이 흰 점으로 남아 0.02m 로 낮춤)
                         "reflection_mode": "planar", "caustics_intensity": 0.5, "caustics_max_depth_m": 2.5}}})
    ents.append({"id": "jeju_environment", "name": "JejuEnvironment", "tags": ["static", "instanced"],
                 "components": {"Transform": tf((0, 0, 0)), "MeshRenderer": {
                     **mesh_r("jeju_environment.gltf"),
                     # 바위·돌담·돌하르방 밑동이 지형 레이어로 이어지고(Height-Lerp) 위를 보는 면에 이끼가 낀다 (엔진 7edee15 G15)
                     "part_materials": [{"part": k, "material": "../materials/rock_terrain_blend.yun.mat.json"}
                                        for k in ("ph_rock_07", "ph_rock_moss_set_01", "rockface")]}}})

    # ---- 소품 충돌 (ECR-U04): 보이지 않는 정적 mesh 콜라이더 + 플레이어 캡슐 ----
    ents.append({"id": "jeju_collision", "name": "JejuCollision", "tags": ["static", "collision"], "components": {
        "Transform": tf((0, 0, 0)),
        "MeshRenderer": {**mesh_r("jeju_collision.gltf", cast=False), "visible": False},
        "Collider": {"shape": "mesh"}}})
    # 캡슐은 수평 충돌만 맡는다(높이는 walker 가 지형 함수로 정해 매 프레임 넣는다). 발밑 BODY_LIFT 만큼 띄워
    # 낮은 돌에는 걸리지 않는다. 반지름은 카메라 근평면(0.3m)이 벽을 뚫지 않게 0.4
    ents.append({"id": "player_body", "name": "PlayerBody", "tags": ["player"], "components": {
        "Transform": tf((cx, H(cx, cz) + BODY_LIFT, cz)),
        "CharacterController": {"radius": 0.4, "height": 1.65, "step_height": 0.0, "eye_height": 0.0,
                                "gravity_factor": 0.0},
        "ScriptComponent": script("player_body.ts", {})}})

    # ---- 감귤 12 + 수확 바구니 ----
    basket = (-114.5, 0.0, 229.5)
    basket = (basket[0], H(basket[0], basket[2]) + 0.0, basket[2])
    ents.append({"id": "harvest_basket", "name": "HarvestBasket", "tags": ["minigame", "tangerine"], "components": {
        "Transform": tf(basket, (0, 20, 0), (1.3, 1.3, 1.3)), "MeshRenderer": mesh_r("harvest_basket.gltf")}})
    trees = sorted(L.inst["tangerine"], key=lambda t: (t[0][0] + 118) ** 2 + (t[0][2] - 236) ** 2)[:6]
    rng = np.random.default_rng(5)
    k = 0
    entrance = np.array([-118.0, 228.0])
    for (tx, ty, tz), q, s in trees:
        # 과수원 입구(플레이어 쪽)를 향한 수관 표면에 실제 크기 감귤을 단다: 수관 타원체(중심 1.75, 반경 1.15/0.85)의
        # r = 0.88 배 표면, 아래·옆쪽 위도(-25°~+15°)
        face = math.atan2(entrance[1] - tz, entrance[0] - tx)
        for j in range(2):
            a = face + rng.uniform(-0.9, 0.9)
            e = math.radians(rng.uniform(-25, 15))
            rx, ry = 0.88 * 1.15 * s[0], 0.88 * 0.85 * s[1]
            pos = (tx + rx * math.cos(e) * math.cos(a), ty + 1.75 * s[1] + ry * math.sin(e),
                   tz + rx * math.cos(e) * math.sin(a))
            k += 1
            ents.append({"id": f"tangerine_{k:02d}", "name": f"Tangerine{k:02d}", "tags": ["minigame", "tangerine"],
                         "components": {"Transform": tf(pos, (0, rng.uniform(0, 360), 0), (1.0, 1.0, 1.0)),
                                        "MeshRenderer": mesh_r("tangerine_fruit.gltf"),
                                        "ScriptComponent": script("minigame_tangerine.ts", {
                                            "index": k - 1, "total": 12, "basketId": "harvest_basket"})}})
    # 과수원 황금 등불 (완료 보상)
    lp = (-112.5, H(-112.5, 231.5) + 1.35, 231.5)
    ents.append({"id": "orchard_lantern_light", "name": "OrchardGoldenLantern", "tags": ["reward"], "components": {
        "Transform": tf((lp[0], lp[1] - 60, lp[2])),
        "PointLight": {"color": [1.0, 0.72, 0.3], "intensity_lumens": 9000.0, "radius": 16.0},
        "ScriptComponent": script("ambient_life.ts", {"mode": "reward", "flag": "tangerineDone",
                                                      "litY": lp[1], "hiddenY": lp[1] - 60})}})

    # ---- 소원 돌탑 7단 ----
    altar = L.inst["altar"][0][0]
    top = altar[1] + 0.82
    for i in range(7):
        a = math.radians(200 + i * 22)
        pos = (altar[0] + 2.6 * math.cos(a), H(altar[0] + 2.6 * math.cos(a), altar[2] + 2.6 * math.sin(a)) + 0.12,
               altar[2] + 2.6 * math.sin(a))
        sc = 1.0 - i * 0.085
        ents.append({"id": f"wish_stone_{i + 1}", "name": f"WishStone{i + 1}", "tags": ["minigame", "stone"],
                     "components": {"Transform": tf(pos, (0, i * 47.0, 0), (sc, sc, sc)),
                                    "MeshRenderer": mesh_r("basalt_stone.gltf"),
                                    "ScriptComponent": script("minigame_stone_stack.ts", {
                                        "index": i, "levels": 7, "altarX": altar[0], "altarZ": altar[2],
                                        "altarTop": top})}})
    ents.append({"id": "wish_flame", "name": "WishGoldenFlame", "tags": ["reward"], "components": {
        "Transform": tf((altar[0], top - 60, altar[2]), (0, 0, 0), (0.5, 0.6, 0.5)),
        "MeshRenderer": mesh_r("beacon_flame.gltf", cast=False),
        "PointLight": {"color": [1.0, 0.78, 0.35], "intensity_lumens": 8000.0, "radius": 14.0},
        "ParticleEmitter": {"rate_per_sec": 30.0, "lifetime_sec": 1.4, "start_speed": 0.8, "start_size": 0.05,
                            "start_color": [8.0, 5.0, 1.6, 1.0], "gravity": [0.0, 1.2, 0.0], "max_particles": 64,
                            "enabled": True},
        "ScriptComponent": script("ambient_life.ts", {"mode": "reward", "flag": "stoneDone",
                                                      "litY": top + 0.05 + 7 * 0.25, "hiddenY": top - 60})}})

    # ---- 해녀 진주·소라 8 + 테왁 ----
    pier = L.inst["pier"][0][0]
    # 부두는 yaw 8° 회전돼 있으므로 로컬 오프셋(데크 폭 ±1.5m 안쪽 x=0.7, 바다 쪽 z=-6)을 회전해 배치한다.
    # 수집 진주는 테왁 둘레 0.55m 링(y-0.62)에 놓이므로 데크 안쪽(|x| <= 1.25)에 정확히 얹힌다.
    tewak = rot_offset(pier, (0.7, 0.76, -6.0), PIER_YAW)
    ents.append({"id": "tewak_buoy", "name": "HaenyeoTewak", "tags": ["minigame", "haenyeo"], "components": {
        "Transform": tf(tewak), "MeshRenderer": mesh_r("tewak_buoy.gltf")}})
    pearls = [(-455.0, 151.0), (-472.0, 149.0), (-503.0, 156.0), (-528.0, 160.0), (-548.0, 168.0),
              (-415.0, 154.0), (-492.0, 190.0), (-436.0, 140.0)]
    for i, (x, z) in enumerate(pearls):
        y = H(x, z) + 0.04  # 해저 진주도 실제 해저면에 접지
        kind = "conch" if i % 3 == 2 else "pearl"
        ents.append({"id": f"pearl_{i + 1}", "name": f"Haenyeo{kind.title()}{i + 1}", "tags": ["minigame", "haenyeo"],
                     "components": {
                         "Transform": tf((x, y, z), (0, i * 61.0, 0), (1.6, 1.6, 1.6)),
                         "MeshRenderer": mesh_r(f"haenyeo_{kind}.gltf"),
                         "AudioSource": {"clip": f"tone:{PENTA[i % 5]}", "volume": 0.06, "pitch": 1.0,
                                         "looping": True, "play_on_start": True, "spatial": True,
                                         "min_distance": 1.0, "max_distance": 9.0},
                         "ScriptComponent": script("minigame_haenyeo.ts", {
                             "index": i, "total": len(pearls), "kind": kind, "tewakId": "tewak_buoy"})}})

    # ---- 봉수대 불꽃 6 (+PointLight + ParticleEmitter) ----
    # 파티클 색은 HDR 값이다: 1.0 근처면 낮 하늘보다 어두워 불티가 검은 점으로 보인다.
    for i, (name, tp, lk, bc) in enumerate(REGIONS):
        base = [t for t in L.inst["beacon"] if abs(t[0][0] - bc[0]) < 0.01 and abs(t[0][2] - bc[1]) < 0.01][0]
        lit_y = base[0][1] + 2.15
        ents.append({"id": f"beacon_flame_{i + 1}", "name": f"BeaconFlame{i + 1}", "tags": ["minigame", "beacon"],
                     "components": {
                         "Transform": tf((bc[0], lit_y - 60.0, bc[1]), (0, i * 30.0, 0), (0.9, 1.0, 0.9)),
                         "MeshRenderer": mesh_r("beacon_flame.gltf", cast=False),
                         "PointLight": {"color": [1.0, 0.55, 0.18], "intensity_lumens": 14000.0, "radius": 22.0},
                         "ParticleEmitter": {"rate_per_sec": 45.0, "lifetime_sec": 1.8, "start_speed": 1.4,
                                             "start_size": 0.07, "start_color": [10.0, 4.0, 0.8, 1.0],
                                             "gravity": [0.0, 2.2, 0.0], "max_particles": 128, "enabled": True},
                         "AudioSource": {"clip": f"tone:{PENTA[(i + 2) % 6] / 2:.2f}", "volume": 0.05, "pitch": 1.0,
                                         "looping": True, "play_on_start": True, "spatial": True,
                                         "min_distance": 1.0, "max_distance": 10.0},
                         "ScriptComponent": script("minigame_photo_beacon.ts", {
                             "mode": "beacon", "index": i, "litY": lit_y, "hiddenY": lit_y - 60.0,
                             "region": name})}})

    # ---- 등대 회전 등화 ----
    lh = L.inst["lighthouse"][0][0]
    ents.append({"id": "lighthouse_beam", "name": "LighthouseBeam", "tags": ["ambient"], "components": {
        "Transform": tf((lh[0], lh[1] + 13.3, lh[2])), "MeshRenderer": mesh_r("lighthouse_beam.gltf", cast=False),
        "PointLight": {"color": [1.0, 0.92, 0.75], "intensity_lumens": 6000.0, "radius": 18.0},
        "ScriptComponent": script("ambient_life.ts", {"mode": "beam", "speed": 24.0})}})

    # ---- 갈매기 6 ----
    gull_centers = [(-470, 130, 14), (-440, 120, 18), (-520, 150, 12), (470, 300, 30), (600, -40, 75), (-640, -110, 28)]
    for i, (x, z, y) in enumerate(gull_centers):
        ents.append({"id": f"gull_{i + 1}", "name": f"Seagull{i + 1}", "tags": ["ambient"], "components": {
            "Transform": tf((x + 12, y, z), (0, 0, 0), (1.5, 1.5, 1.5)),
            "MeshRenderer": mesh_r("seagull.gltf", cast=False),
            "ScriptComponent": script("ambient_life.ts", {"mode": "gull", "cx": x, "cz": z, "cy": y,
                                                          "radius": 10.0 + i * 2.5, "speed": 0.35 + 0.05 * i,
                                                          "phase": i * 1.3})}})
    # ---- 테우 / 어선 2 ----
    for i, (x, z, yaw) in enumerate([(-428.0, 128.0, 25.0), (-478.0, 122.0, -60.0)]):
        ents.append({"id": f"boat_{i + 1}", "name": f"TewooBoat{i + 1}", "tags": ["ambient"], "components": {
            "Transform": tf((x, 0.0, z), (0, yaw, 0)), "MeshRenderer": mesh_r("tewoo_boat.gltf"),
            "ScriptComponent": script("ambient_life.ts", {"mode": "boat", "phase": i * 2.1})}})
    # ---- 뷰파인더 ----
    ents.append({"id": "viewfinder", "name": "DslrViewfinder", "tags": ["hud"], "components": {
        "Transform": tf((cx, cy - 80, cz), (0, 0, 0), (0.001, 0.001, 0.001)),
        "MeshRenderer": mesh_r("viewfinder_frame.gltf", cast=False),
        "ScriptComponent": script("minigame_photo_beacon.ts", {"mode": "viewfinder", "distance": 0.6})}})
    # ---- 게임 디렉터 ----
    ents.append({"id": "jeju_director", "name": "JejuDirector", "tags": ["director"], "components": {
        "Transform": tf((0, -100, 0)),
        "ScriptComponent": script("jeju_director.ts", {"regions": regions_json, "reportEverySec": 30.0})}})
    ents.append(build_land(L, ents))
    ents.append(foliage_wind())
    ents += local_fog()
    # ---- 엔진 72bfba8 신기능: 절차 데칼·창 인테리어·폭포·proc: 소리 ----
    if E26.FEATURES["decals"]:
        ents += E26.build_decals(L, H)
    if E26.FEATURES["interior"]:
        E26.build_interior_pane(MESHES)
        ents += E26.build_interior_windows(L)
    ents += build_hut_entities()
    if E26.FEATURES["proc_audio"]:
        if E26.FEATURES["waterfall"]:
            ents.append(E26.build_waterfall(H, LAKE_LEVEL))
        snd, extra = E26.build_audio(L, H, REGIONS, calm=[HERO_BOUNDS])
        ents += snd
        for e in ents:
            e["components"].update(extra.get(e["id"], {}))

    scene = {"$schema": "../../YunReal/schemas/yun.scene.schema.json", "version": "1.0", "settings": {
        "fixed_dt": 0.016666667, "seed": 42, "render_graph": "shaders/rdg/default_pbr.yun.rdg.json",
        "environment_hdri": "../assets/env/jeju_golden_sky.hdr", "gravity": [0.0, -9.81, 0.0]},
        "entities": ents}
    (ROOT / "scenes").mkdir(exist_ok=True)
    (ROOT / "scenes" / "main.yun.scene.json").write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n",
                                                          encoding="utf-8")
    return len(ents)


# ======================================================================================
def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="텍스처·HDRI 생략")
    args = ap.parse_args()
    for d in (TEX, MESHES, ENV):
        d.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    report = {}
    report["ts_height_max_err"] = verify_against_ts(ROOT)
    print(f"[1/6] Python<->TS 지형 높이 일치: max err = {report['ts_height_max_err']:.3e} m")
    for name, p in [("한라산 백록담", HALLA), ("성산일출봉", SEONGSAN), ("새별오름", SAEBYEOL), ("섭지코지", SEOPJI),
                    ("협재", HYEOPJAE), ("비양도", BIYANG), ("과수원", ORCHARD)]:
        print(f"      {name:8s} {p} -> {H(*p):7.2f} m")
    if not args.fast:
        files = []
        files += T.tex_basalt(TEX)
        files += T.tex_thatch(TEX)
        files += T.tex_plaster(TEX)
        files += T.tex_wood(TEX)
        files += T.tex_bark(TEX)
        files += T.tex_tangerine_peel(TEX)
        files += T.tex_pearl(TEX)
        files += T.tex_olle_ribbon(TEX)
        files += T.tex_foliage(TEX)
        files += T.tex_misc(TEX)
        print(f"[2/6] 재질 텍스처 {len(files)}장 ({time.time() - t0:.1f}s)")
        files += bake_terrain_textures()
        print(f"[3/6] 지형 매크로 텍스처 {TERRAIN_TEX}^2 x3 ({time.time() - t0:.1f}s)")
        make_hdri()
        print(f"[4/6] HDRI jeju_golden_sky.hdr ({time.time() - t0:.1f}s)")
    L = build_layout()
    placed, missed = place_foliage(L)
    print(f"      FoliageField 나무 자리: {placed} (지형 밖이라 뺀 자리: {missed})")
    infos = [build_terrain(), *build_environment(L)] + build_interactives()
    for i in infos:
        print(f"[5/6] {i['file']:28s} nodes={i['nodes']:5d} meshes={i['meshes']:3d} tris={i['triangles']:7d} "
              f"bin={i['bytes'] / 1e6:6.2f}MB")
    print("      인스턴스:", infos[1]["instances"])
    n = build_scene(L)
    print(f"[6/6] scenes/main.yun.scene.json 엔티티 {n}개 ({time.time() - t0:.1f}s)")
    (ROOT / "out").mkdir(exist_ok=True)
    (ROOT / "out" / "world_stats.json").write_text(json.dumps({
        "terrain": "Terrain (assets/terrain/terrain.json) + hero patch", "terrain_tex": TERRAIN_TEX,
        "gltf": infos, "entities": n, "ts_height_max_err": report["ts_height_max_err"]}, ensure_ascii=False,
        indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
