"""돌하르방·초가집 고밀도 메시. 로컬 원점 = 바닥 중심, +Z 정면 (jeju_props 와 같은 규약·외형 치수).

돌하르방은 회전 프로파일 위에 얼굴·손·갓을 부조 변위로 새긴 단일 격자라 UV 가 겹치지 않는다
(sculpt() 를 textures.py 가 같이 써서 노멀·AO 를 같은 형상에서 굽는다).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jeju_gltf import Mesh, normalize  # noqa: E402


# --------------------------------------------------------------------------------------
# 3D 노이즈 (정수 해시, 결정론적)
# --------------------------------------------------------------------------------------
def _hash(ix, iy, iz, seed):
  with np.errstate(over="ignore"):     # uint32 곱은 일부러 넘친다
    h = (ix.astype(np.uint32) * np.uint32(374761393) + iy.astype(np.uint32) * np.uint32(668265263)
         + iz.astype(np.uint32) * np.uint32(1442695041) + np.uint32((seed * 2246822519) & 0xFFFFFFFF))
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    return ((h ^ (h >> np.uint32(16))) & np.uint32(0xFFFFFF)).astype(np.float32) / float(0xFFFFFF)


def noise3(p, cell, seed=0):
    """값 노이즈 [0,1]. p: (...,3) 미터, cell: 격자 크기(미터)."""
    q = np.asarray(p, np.float32) / cell
    i = np.floor(q).astype(np.int64)
    f = q - i
    f = f * f * (3 - 2 * f)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = ((f[..., 0] if dx else 1 - f[..., 0]) * (f[..., 1] if dy else 1 - f[..., 1])
                     * (f[..., 2] if dz else 1 - f[..., 2]))
                out = out + w * _hash(i[..., 0] + dx, i[..., 1] + dy, i[..., 2] + dz, seed)
    return out


def worley3(p, cell, seed=0):
    """(가장 가까운 특징점 거리/cell, 그 셀의 난수)."""
    q = np.asarray(p, np.float32) / cell
    i = np.floor(q).astype(np.int64)
    f1 = np.full(q.shape[:-1], 9.0, np.float32)
    rid = np.zeros_like(f1)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                x, y, z = i[..., 0] + dx, i[..., 1] + dy, i[..., 2] + dz
                d = np.sqrt((x + _hash(x, y, z, seed) - q[..., 0]) ** 2 + (y + _hash(x, y, z, seed + 1) - q[..., 1]) ** 2
                            + (z + _hash(x, y, z, seed + 2) - q[..., 2]) ** 2)
                closer = d < f1
                f1 = np.where(closer, d, f1)
                rid = np.where(closer, _hash(x, y, z, seed + 3), rid)
    return f1, rid


def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# --------------------------------------------------------------------------------------
# 공통 조립
# --------------------------------------------------------------------------------------
def orient(p, n, idx):
    """삼각형 와인딩을 정점 법선 쪽(glTF CCW = 앞면)으로 맞춘다."""
    tri = np.asarray(idx).reshape(-1, 3).copy()
    face = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    flip = np.sum(face * (n[tri[:, 0]] + n[tri[:, 1]] + n[tri[:, 2]]), axis=1) < 0
    tri[flip, 1], tri[flip, 2] = tri[flip, 2], tri[flip, 1].copy()
    return tri.reshape(-1)


def grid_index(nrows, ncols):
    a = (np.arange(nrows - 1)[:, None] * ncols + np.arange(ncols - 1)[None, :]).reshape(-1)
    return np.stack([a, a + ncols, a + 1, a + 1, a + ncols, a + ncols + 1], 1).reshape(-1)


def drop_degenerate(p, idx):
    tri = idx.reshape(-1, 3)
    area = np.linalg.norm(np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]]), axis=1)
    return tri[area > 1e-10].reshape(-1)


def grid_normals(P, outward, closed_u=False):
    """격자 위치 (rows, cols, 3) 의 수치 법선. 방향은 격자 전체에서 한 번만 outward 쪽으로 맞춘다
    (정점마다 뒤집으면 급경사 부조에서 법선이 안팎으로 갈린다)."""
    dv = np.gradient(P, axis=0)
    du = np.gradient(P, axis=1)
    if closed_u:
        du[:, 0] = du[:, -1] = (P[:, 1] - P[:, -2]) * 0.5
    n = np.cross(du, dv)
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    out = normalize(outward)
    ok = ln > 1e-10
    sign = -1.0 if np.sum(np.where(ok, n, 0.0) * out) < 0 else 1.0
    return np.where(ok, sign * n / np.maximum(ln, 1e-12), out)


def add_grid(mesh, P, N, UV):
    """격자의 삼각형은 모두 같은 방향으로 감긴다. 삼각형마다 orient() 로 뒤집으면 일부가 뒷면이 되어
    컬링돼 구멍이 난다(실험 B 의 눈 테두리 밝은 점)."""
    p, n, uv = P.reshape(-1, 3), N.reshape(-1, 3), UV.reshape(-1, 2)
    idx = drop_degenerate(p, grid_index(*P.shape[:2]))
    tri = idx.reshape(-1, 3)
    face = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    if np.sum(face * (n[tri[:, 0]] + n[tri[:, 1]] + n[tri[:, 2]])) < 0:
        idx = tri[:, [0, 2, 1]].reshape(-1)
    return mesh.add(p, n, uv, idx)


# --------------------------------------------------------------------------------------
# 돌하르방
# --------------------------------------------------------------------------------------
# (반지름, 높이): 기단 → 몸통 → 목 → 큰 머리 → 벙거지 챙과 모자
_PROFILE = np.array([
    (0.0, 0.0), (0.22, 0.0), (0.41, 0.0), (0.43, 0.035), (0.425, 0.20), (0.40, 0.25), (0.315, 0.265),
    (0.318, 0.40), (0.345, 0.66), (0.352, 0.90), (0.338, 1.06), (0.290, 1.16), (0.252, 1.21),
    (0.280, 1.27), (0.302, 1.40), (0.300, 1.56), (0.280, 1.68), (0.262, 1.722), (0.298, 1.728),
    (0.352, 1.742), (0.366, 1.778), (0.348, 1.818), (0.288, 1.848), (0.262, 1.885), (0.240, 1.965),
    (0.200, 2.045), (0.135, 2.105), (0.065, 2.132), (0.0, 2.14)])
_ZFLAT = 0.9  # 앞뒤로 살짝 눌린 단면


def _dense_profile():
    pts = np.vstack([_PROFILE[0], _PROFILE, _PROFILE[-1]])
    out = []
    for k in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[k - 1], pts[k], pts[k + 1], pts[k + 2]
        t = np.linspace(0, 1, 24, endpoint=False)[:, None]
        out.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                          + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3))
    line = np.vstack(out + [_PROFILE[-1:]])
    line[:, 0] = np.maximum(line[:, 0], 0.0)
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    keep = np.r_[True, np.diff(s) > 1e-7]
    return line[keep], s[keep]


PROFILE_LINE, PROFILE_S = _dense_profile()
PROFILE_LENGTH = float(PROFILE_S[-1])


def profile_at(s):
    """호 길이 s 의 (r, y, 법선 r성분, 법선 y성분)."""
    r = np.interp(s, PROFILE_S, PROFILE_LINE[:, 0])
    y = np.interp(s, PROFILE_S, PROFILE_LINE[:, 1])
    e = 0.006
    s0, s1 = np.clip(s - e, 0, PROFILE_LENGTH), np.clip(s + e, 0, PROFILE_LENGTH)
    dr = np.interp(s1, PROFILE_S, PROFILE_LINE[:, 0]) - np.interp(s0, PROFILE_S, PROFILE_LINE[:, 0])
    dy = np.interp(s1, PROFILE_S, PROFILE_LINE[:, 1]) - np.interp(s0, PROFILE_S, PROFILE_LINE[:, 1])
    ln = np.maximum(np.hypot(dr, dy), 1e-9)
    return r, y, dy / ln, -dr / ln


def smax(a, b, k=0.010):
    """부드러운 합집합: 덧붙인 덩어리가 아니라 한 돌에서 깎은 것처럼 이어진다."""
    h = np.clip(0.5 + 0.5 * (a - b) / k, 0, 1)
    return a * h + b * (1 - h) + k * h * (1 - h) * np.clip(np.maximum(a, b) / k, 0, 1)


def _soft(q, power=1.3):
    """가장자리 기울기가 유한한 둥근 돌출 (q = 중심 거리 / 반경)."""
    return np.clip(1 - q * q, 0, 1) ** power


def _capsule(x, y, a, b, radius, height, power=0.9):
    """선분 a-b 를 따라 둥글게 솟은 부조."""
    ax, ay = a
    vx, vy = b[0] - ax, b[1] - ay
    t = np.clip(((x - ax) * vx + (y - ay) * vy) / max(vx * vx + vy * vy, 1e-9), 0, 1)
    return height * _soft(np.hypot(x - ax - t * vx, y - ay - t * vy) / radius, power)


def _oval(x, y, cx, cy, rx, ry):
    return np.hypot((x - cx) / rx, (y - cy) / ry)


def face_relief(x, y):
    """정면 기준 호 거리 x(m), 높이 y(m) 의 부조 높이(m). 눈·눈썹·코·입·귀·팔·손·옷깃."""
    up = np.zeros_like(x)      # 돌출부는 smax 로 합친다
    cut = np.zeros_like(x)     # 음각은 따로 뺀다
    for sx in (-1, 1):
        ex, ey = sx * 0.102, 1.535
        # 눈두덩: 눈 둘레를 넓게 판 얕은 자리 위에 퉁방울 눈알이 솟는다 (둘레 고리 없음)
        cut += 0.012 * _soft(_oval(x, y, ex, ey, 0.100, 0.078), 1.5)
        up = smax(up, 0.045 * _soft(_oval(x, y, ex, ey - 0.002, 0.066, 0.052), 0.65), 0.006)
        # 윗눈꺼풀만 두툼하게, 아랫눈꺼풀은 가늘게
        lid_y = ey + 0.052 - 6.5 * (x - ex) ** 2
        span = ss(0.092, 0.052, np.abs(x - ex))
        up = smax(up, 0.030 * np.exp(-((y - lid_y) / 0.009) ** 2) * span, 0.006)
        low_y = ey - 0.050 + 4.5 * (x - ex) ** 2
        up = smax(up, 0.013 * np.exp(-((y - low_y) / 0.008) ** 2) * ss(0.080, 0.045, np.abs(x - ex)), 0.005)
        q = _oval(x, y, ex, ey - 0.002, 0.066, 0.052)
        cut += 0.0065 * np.exp(-((q - 1.02) / 0.13) ** 2)
        # 눈썹뼈: 콧대에서 관자놀이로 흐르는 넓은 능선
        up = smax(up, _capsule(x, y, (sx * 0.018, 1.600), (sx * 0.105, 1.628), 0.040, 0.031), 0.016)
        up = smax(up, _capsule(x, y, (sx * 0.105, 1.628), (sx * 0.185, 1.592), 0.036, 0.022), 0.016)
        # 콧방울
        up = smax(up, 0.045 * _soft(_oval(x, y, sx * 0.040, 1.425, 0.042, 0.036), 0.8), 0.018)
        cut += 0.007 * np.exp(-(np.hypot(x - sx * 0.030, y - 1.398) / 0.012) ** 2)
        # 광대
        up = smax(up, 0.012 * _soft(_oval(x, y, sx * 0.155, 1.430, 0.085, 0.070), 1.4), 0.02)
        # 긴 귀: 뒤쪽 가장자리가 머리에서 들려 나온 귀바퀴(둥근 테) + 오목한 귓바퀴 안 + 도톰한 귓불.
        # 실험 C 는 높이가 고른 판이라 옆에서 납작해 보였다.
        q = np.hypot(np.abs((x - sx * 0.455) / 0.056), np.abs((y - 1.475) / 0.152))
        back = np.clip((sx * x - 0.455) / 0.056, -1, 1)                  # -1 = 얼굴 쪽, +1 = 뒤통수 쪽
        shell = ss(1.12, 0.78, q) * (0.030 + 0.030 * (back + 1) / 2)
        rim = 0.016 * np.exp(-((q - 0.80) / 0.13) ** 2) * ss(-0.9, -0.2, back + 0.3 * (y - 1.475) / 0.15)
        ear = shell + rim - 0.026 * _soft(_oval(x, y, sx * 0.452, 1.492, 0.026, 0.090), 1.1)
        up = smax(up, ear, 0.006)
        up = smax(up, 0.046 * _soft(_oval(x, y, sx * 0.450, 1.355, 0.036, 0.044), 0.9), 0.012)
    # 콧대 → 넓적한 콧등 (주먹코)
    t = np.clip((1.615 - y) / 0.185, 0, 1)
    width = 0.028 + 0.036 * t
    nose = (0.026 + 0.046 * t) * _soft(np.abs(x) / width, 0.7) * ss(1.635, 1.585, y) * ss(1.395, 1.440, y)
    up = smax(up, nose, 0.016)
    # 꾹 다문 입: 얕고 넓게, 양끝이 살짝 처진다
    mouth_y = 1.330 - 1.1 * x * x
    span = ss(0.125, 0.070, np.abs(x))
    up = smax(up, 0.012 * np.exp(-((y - mouth_y - 0.018) / 0.012) ** 2) * span, 0.006)
    up = smax(up, 0.011 * np.exp(-((y - mouth_y + 0.020) / 0.013) ** 2) * span, 0.006)
    cut += 0.013 * np.exp(-((y - mouth_y) / 0.0078) ** 2) * span
    # 팔: 어깨에서 흘러내려 배 앞에서 만나는 얕은 부조 (오른손이 위)
    for sx, hand_y in ((1, 0.935), (-1, 0.790)):
        elbow = (sx * 0.395, hand_y - 0.045)
        arm = _capsule(x, y, (sx * 0.43, 1.085), elbow, 0.112, 0.030, 0.7)
        arm = smax(arm, _capsule(x, y, elbow, (sx * 0.150, hand_y), 0.080, 0.029, 0.7), 0.02)
        rim = ss(0.001, 0.012, arm)
        cut += 0.036 * rim * (1 - rim) * ss(0.11, 0.17, sx * x)
        up = smax(up, 1.25 * arm, 0.014)
        # 손: 한 덩이 손바닥에 손가락은 얕은 홈으로만
        hand = _capsule(x, y, (sx * 0.150, hand_y), (-sx * 0.030, hand_y - 0.014), 0.068, 0.032, 0.5)
        rim = ss(0.001, 0.016, hand)
        cut += 0.034 * rim * (1 - rim)
        up = smax(up, 1.25 * hand, 0.008)
        along = sx * x
        finger = ss(-0.095, -0.055, along) * ss(0.085, 0.045, along)
        for k in (-1, 0, 1):
            line = hand_y - 0.007 + k * 0.027 + (along - 0.05) * 0.08
            cut += 0.0095 * np.exp(-((y - line) / 0.0050) ** 2) * finger
        up = smax(up, _capsule(x, y, (sx * 0.135, hand_y + 0.050), (sx * 0.060, hand_y + 0.068), 0.026, 0.028), 0.008)
        cut += 0.006 * np.exp(-((along - 0.185 - 0.4 * (y - hand_y)) / 0.007) ** 2) * np.exp(-((y - hand_y) / 0.055) ** 4)
    # 옷깃 V 와 기단 이음새, 모자 띠
    collar = np.abs(y - (1.085 + 0.45 * np.abs(x)))
    cut += 0.006 * np.exp(-(collar / 0.008) ** 2) * ss(0.19, 0.12, np.abs(x))
    cut += 0.007 * np.exp(-((y - 0.30) / 0.008) ** 2) + 0.005 * np.exp(-((y - 1.855) / 0.009) ** 2)
    return up - cut


def sculpt(theta, s):
    """(θ, 호 길이 s) → (표면 위치, 기본 법선, 부조·풍화 변위). θ=0 이 정면(+Z)."""
    r, y, nr, ny = profile_at(s)
    sin, cos = np.sin(theta), np.cos(theta)
    base = np.stack([r * sin, y, r * cos * _ZFLAT], -1)
    n0 = normalize(np.stack([nr * sin, ny, nr * cos / _ZFLAT], -1))
    d = face_relief(theta * r, y) * ss(0.10, 0.22, r)
    d = d + 0.016 * (noise3(base, 0.19, 11) - 0.5) + 0.008 * (noise3(base, 0.065, 12) - 0.5)
    # 큰 이 빠짐: 기단과 챙 모서리
    chip, rid = worley3(base, 0.12, 13)
    edge = np.maximum(np.exp(-((y - 0.235) / 0.05) ** 2), np.exp(-((y - 1.78) / 0.045) ** 2))
    d = d - 0.022 * edge * ss(0.55, 0.15, chip) * (rid > 0.55)
    return base, n0, d


def hareubang(n_theta=224, n_v=232) -> dict:
    u = np.linspace(-1, 1, n_theta + 1)
    theta = math.pi * (0.55 * u + 0.45 * u ** 3)          # 정면(얼굴·손)에 두 배 밀도
    # 호 길이 샘플: 얼굴·챙·손 구간을 촘촘히
    s_fine = np.linspace(0, PROFILE_LENGTH, 4000)
    y_fine = profile_at(s_fine)[1]
    density = 1.0 + 1.6 * np.exp(-((y_fine - 1.47) / 0.17) ** 4) + 1.0 * np.exp(-((y_fine - 0.9) / 0.20) ** 4) \
        + 0.8 * np.exp(-((y_fine - 1.79) / 0.06) ** 2)
    cdf = np.r_[0.0, np.cumsum((density[1:] + density[:-1]) * 0.5)]
    s = np.interp(np.linspace(0, cdf[-1], n_v + 1), cdf, s_fine)
    T, S = np.meshgrid(theta, s)
    base, n0, d = sculpt(T, S)
    P = base + n0 * d[..., None]
    P[0], P[-1] = P[0].mean(0), P[-1].mean(0)             # 극점은 한 점: 아니면 꼭대기에 구멍이 남는다
    N = grid_normals(P, n0, closed_u=True)
    N[0], N[-1] = n0[0], n0[-1]                           # 극점
    UV = np.stack([(T + math.pi) / (2 * math.pi), 1.0 - S / PROFILE_LENGTH], -1)
    return {"hareubang": add_grid(Mesh(), P, N, UV)}


# --------------------------------------------------------------------------------------
# 둥근 돌 / 둥근 각재 / 튜브
# --------------------------------------------------------------------------------------
_FACES = [((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
          ((1, 0, 0), (0, 0, -1), (0, 1, 0)), ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
          ((0, 1, 0), (1, 0, 0), (0, 0, -1)), ((0, -1, 0), (1, 0, 0), (0, 0, 1))]


def rock(mesh, center, size, rng, n=4, roughness=0.24, skip=None, boxiness=0.34):
    """모난 현무암 덩이: 큐브 격자를 초타원체로 둥글리고 노이즈로 깨뜨린다. skip: 가려지는 면 법선."""
    half = np.asarray(size, float) / 2
    seed = int(rng.integers(1, 1 << 20))
    offset = rng.random(2)
    for normal, uax, vax in _FACES:
        if skip is not None and np.dot(normal, skip) > 0.9:
            continue
        g = np.linspace(-1, 1, n + 1)
        U, V = np.meshgrid(g, g)
        c = np.asarray(normal, float) + U[..., None] * uax + V[..., None] * vax
        sph = normalize(c)
        cube = c / np.max(np.abs(c), axis=-1, keepdims=True)
        shape = sph * (1 - boxiness) + cube * boxiness
        world = shape * half
        k = 1.0 + roughness * 2.0 * (noise3(world + center, 0.17, seed) - 0.5) \
            + roughness * (noise3(world + center, 0.07, seed + 1) - 0.5)
        P = world * k[..., None] + center
        N = grid_normals(P, sph / half)
        UV = np.stack([np.sum(P * uax, -1), -np.sum(P * vax, -1)], -1) + offset
        add_grid(mesh, P, N, UV)
    return mesh


def beam(mesh, center, size, bevel=0.012, uv_scale=1.0, rng=None):
    """모서리를 둥글린 각재. 나뭇결(V)은 가장 긴 축을 따른다."""
    half = np.asarray(size, float) / 2
    b = min(bevel, float(half.min()) * 0.8)
    long_axis = int(np.argmax(half))
    offset = rng.random(2) if rng is not None else np.zeros(2)
    for normal, uax, vax in _FACES:
        axis = int(np.argmax(np.abs(normal)))
        au, av = (axis + 1) % 3, (axis + 2) % 3
        if au == long_axis:
            au, av = av, au
        gu = np.array([-half[au], -half[au] + b, half[au] - b, half[au]])
        gv = np.array([-half[av], -half[av] + b, half[av] - b, half[av]])
        U, V = np.meshgrid(gu, gv)
        p = np.zeros(U.shape + (3,))
        p[..., axis] = normal[axis] * half[axis]
        p[..., au] = U
        p[..., av] = V
        core = np.clip(p, -(half - b), half - b)
        N = normalize(p - core)
        P = core + N * b + center
        UV = np.stack([P[..., au], P[..., av]], -1) * uv_scale + offset
        add_grid(mesh, P, N, UV)
    return mesh


def tube(mesh, path, radius, sides=6, uv_scale=1.0):
    path = np.asarray(path, float)
    tan = normalize(np.gradient(path, axis=0))
    ref = np.where(np.abs(tan[:, 1:2]) > 0.95, [[1.0, 0.0, 0.0]], [[0.0, 1.0, 0.0]])
    a = normalize(np.cross(tan, ref))
    b = np.cross(tan, a)
    ang = np.linspace(0, 2 * math.pi, sides + 1)
    N = a[:, None, :] * np.cos(ang)[None, :, None] + b[:, None, :] * np.sin(ang)[None, :, None]
    P = path[:, None, :] + N * radius
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    UV = np.stack(np.broadcast_arrays(ang[None, :] * radius * uv_scale, s[:, None] * uv_scale), -1)
    return add_grid(mesh, P, N, UV)


# --------------------------------------------------------------------------------------
# 초가지붕
# --------------------------------------------------------------------------------------
def _sq(c, e=0.75):
    return np.sign(c) * np.abs(c) ** e


class Roof:
    """각진 타원 돔 + 겹겹이 이은 짚단 + 이엉에 반쯤 묻힌 가는 집줄."""

    LAYERS = 4.6

    def __init__(self, w, d, rng):
        self.rx, self.ry, self.rz = w / 2 + 0.75, 1.55, d / 2 + 0.75

        def spaced(half):     # 손으로 맨 줄: 간격이 고르지 않다
            xs = [-half + rng.uniform(0.05, 0.25)]
            while xs[-1] + 0.45 < half:
                xs.append(xs[-1] + rng.uniform(0.40, 0.70))
            return np.array(xs)

        self.rope_x = spaced(self.rx * 0.88)
        self.rope_z = spaced(self.rz * 0.84)
        # 줄마다 다른 기울기: 손으로 당겨 맨 줄은 축에 나란하지 않아 위에서 자로 그은 격자가 되지 않는다
        self.rope_skew_x = rng.normal(0, 0.07, len(self.rope_x))
        self.rope_skew_z = rng.normal(0, 0.07, len(self.rope_z))

    def base(self, th, ph):
        y = np.sin(ph)
        return np.stack([_sq(np.cos(ph) * np.cos(th)) * self.rx, 1.85 + y * self.ry - 0.25 * (1 - y),
                         _sq(np.cos(ph) * np.sin(th)) * self.rz], -1)

    def layer_coord(self, b, ph):
        """이엉 단 번호(실수). 단의 경계가 크게 굽이쳐 가로 줄무늬가 되지 않는다."""
        return ph / (math.pi / 2) * self.LAYERS + 1.25 * (noise3(b, 0.85, 21) - 0.5) + 0.45 * (noise3(b, 0.27, 22) - 0.5)

    def displaced(self, th, ph):
        b = self.base(th, ph)
        out = normalize((b - [0, 1.35, 0]) / np.array([self.rx, self.ry, self.rz]) ** 2)
        layer = self.layer_coord(b, ph)
        f = layer - np.floor(layer)
        fade = ss(self.LAYERS - 0.4, self.LAYERS - 1.4, layer)
        d = 0.075 * (1 - f) ** 1.6 * ss(0.0, 0.16, f) * fade * (0.35 + 1.3 * noise3(b, 0.6, 25))
        # 짚단: 흘러내리는 방향으로 길쭉한 뭉치
        flow = b * np.array([1.0, 0.28, 1.0])
        d = d + 0.085 * (noise3(flow, 0.24, 26) - 0.5) + 0.035 * (noise3(flow, 0.08, 27) - 0.5)
        # 집줄이 살짝 누른 자리
        press = np.maximum(np.max(np.exp(-((b[..., 0:1] - self.rope_x - self.rope_skew_x * b[..., 2:3]) / 0.05) ** 2), axis=-1),
                           np.max(np.exp(-((b[..., 2:3] - self.rope_z - self.rope_skew_z * b[..., 0:1]) / 0.05) ** 2), axis=-1))
        d = d - 0.004 * press + 0.09 * (noise3(b, 0.75, 23) - 0.5) + 0.02 * (noise3(b, 0.09, 24) - 0.5)
        p = b + out * d[..., None]
        # 처마 선은 곧지 않고 처지고 뜯긴다
        eave = ss(0.30, 0.0, np.asarray(ph, float))
        p[..., 1] += eave * (0.17 * (noise3(b, 0.9, 28) - 0.5) + 0.08 * (noise3(b, 0.2, 29) - 0.5))
        return p, out

    def params_at(self, x, z):
        """윗면에서 본 (x, z) 의 (θ, φ). 지붕 밖이면 None."""
        a = abs(x / self.rx) ** (1 / 0.75)
        b = abs(z / self.rz) ** (1 / 0.75)
        c = math.hypot(a, b)
        if c >= 0.999:
            return None
        return math.atan2(math.copysign(b, z), math.copysign(a, x)), math.acos(c)

    def surface(self, mesh, n_th=192, n_ph=44, cap_phi=math.radians(62), tile=2.0):
        th = np.linspace(0, 2 * math.pi, n_th + 1)
        for lo, hi, rows, planar in ((0.0, cap_phi, n_ph, False), (cap_phi, math.pi / 2, n_ph // 3, True)):
            TH, PH = np.meshgrid(th, np.linspace(lo, hi, rows + 1))
            P, out = self.displaced(TH, PH)
            if planar:
                P[-1] = P[-1].mean(0)                     # 꼭대기 한 점
            N = grid_normals(P, out, closed_u=True)
            if planar:
                N[-1] = (0, 1, 0)
                UV = P[..., [0, 2]] / tile                # 꼭대기는 평면 투영(극점 짜임 방지)
            else:
                ring = self.base(th, np.full_like(th, 0.35))
                u = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(ring, axis=0), axis=1))]
                u = u / u[-1] * round(u[-1] / tile)       # 이음새에서 정수 반복
                col = np.linalg.norm(np.diff(self.base(np.zeros(rows + 1), PH[:, 0]), axis=0), axis=1)
                v = np.r_[0.0, np.cumsum(col)] / tile * 1.15
                UV = np.stack([np.broadcast_to(u, TH.shape), np.broadcast_to(-v[:, None], TH.shape)], -1)
            add_grid(mesh, P, N, UV)
        return mesh

    def ropes(self, mesh, rng, radius=0.0145):
        """바람을 막는 집줄: 굽이치고, 이엉 속에 묻혔다 드러나기를 반복한다."""
        def run(axis, value, skew):
            span = self.rz if axis == "x" else self.rx
            phase = rng.uniform(0, 50)
            pars = []
            for t in np.linspace(-1, 1, 72):
                wobble = 0.30 * (float(noise3(np.array([t * span, phase, value]), 0.9, 61)) - 0.5) + skew * t * span
                x, z = (value + wobble, t * span) if axis == "x" else (t * span, value + wobble)
                par = self.params_at(x, z)
                if par is not None:
                    pars.append(par)
            if len(pars) < 10:
                return
            th, ph = np.array(pars).T
            surf, out = self.displaced(th, ph)
            for _ in range(2):
                surf[1:-1] = (surf[:-2] + surf[1:-1] * 2 + surf[2:]) / 4
            sink = noise3(surf + phase, 0.45, 62) - 0.5          # + 드러남, - 묻힘 (위에서 줄이 끊겨 보인다)
            pts = surf + out * (radius * (0.25 + 2.8 * sink))[:, None]
            tube(mesh, pts, radius * rng.uniform(0.8, 1.2), sides=4, uv_scale=3.0)

        for x, skew in zip(self.rope_x, self.rope_skew_x):
            run("x", x, skew)
        for z, skew in zip(self.rope_z, self.rope_skew_z):
            run("z", z, skew)
        th = np.linspace(0, 2 * math.pi, 193)                     # 처마를 두른 거스렁 줄
        p, out = self.displaced(th, 0.10 + 0.05 * (noise3(np.stack([np.cos(th), np.sin(th), th * 0], -1), 0.3, 63) - 0.5))
        tube(mesh, p + out * 0.008, radius * 1.3, sides=5, uv_scale=3.0)
        return mesh

    def straws(self, mesh, rng, fringe=1600, loose=1500, layered=1800):
        """처마에 늘어진 두 겹 짚 끝, 단마다 겹쳐 내려온 짚 끝, 표면에서 들뜬 지푸라기."""
        def blades(th, ph, length, width, droop, lift=0.012):
            count = len(th)
            p, out = self.displaced(th, ph)
            if droop:
                grow = normalize(out * [0.45, 0.0, 0.45] + np.array([0.0, -1.0, 0.0]) + rng.normal(0, 0.24, (count, 3)))
            else:
                down = np.array([0.0, -1.0, 0.0]) - out * (-out[:, 1:2])
                grow = normalize(normalize(down) + out * 0.10 + rng.normal(0, 0.14, (count, 3)))
            side = normalize(np.cross(grow, out)) * (width[:, None] / 2)
            tip = p + grow * length[:, None] + out * lift
            mid = p + grow * (length * 0.5)[:, None] + out * (lift * 1.4)
            pts = np.stack([p - side, p + side, mid - side * 0.7, mid + side * 0.7, tip - side * 0.15,
                            tip + side * 0.15], 1)
            nrm = np.repeat(normalize(out + [0.0, 0.15, 0.0])[:, None, :], 6, 1)
            u0 = rng.random(count)
            uv = np.stack([u0[:, None] + np.array([0, 0.012, 0, 0.012, 0, 0.012]),
                           rng.random(count)[:, None] + length[:, None] / 2.0 * np.array([0, 0, 0.5, 0.5, 1, 1])], -1)
            idx = (np.arange(count)[:, None] * 6 + np.array([0, 1, 3, 0, 3, 2, 2, 3, 5, 2, 5, 4])).reshape(-1)
            p3, n3 = pts.reshape(-1, 3), nrm.reshape(-1, 3)
            mesh.add(p3, n3, uv.reshape(-1, 2), orient(p3, n3, idx))

        around = lambda n: rng.uniform(0, 2 * math.pi, n)
        blades(around(fringe), rng.uniform(0.0, 0.05, fringe), rng.uniform(0.10, 0.30, fringe),
               rng.uniform(0.010, 0.026, fringe), True)
        upper = fringe // 2                                        # 처마 윗겹 (단차)
        blades(around(upper), rng.uniform(0.13, 0.19, upper), rng.uniform(0.12, 0.26, upper),
               rng.uniform(0.010, 0.022, upper), True, 0.03)
        # 단의 아랫선(layer 정수) 가까이에서 시작하는 짚 끝
        th = around(layered * 6)
        ph = rng.uniform(0.15, 1.15, layered * 6)
        layer = self.layer_coord(self.base(th, ph), ph)
        keep = np.where((layer - np.floor(layer)) < 0.20)[0][:layered]
        blades(th[keep], ph[keep], rng.uniform(0.10, 0.24, len(keep)), rng.uniform(0.008, 0.018, len(keep)), False, 0.022)
        blades(around(loose), np.arccos(rng.uniform(0.12, 1.0, loose)), rng.uniform(0.10, 0.28, loose),
               rng.uniform(0.006, 0.012, loose), False)
        return mesh

    def soffit(self, mesh, w, d):
        """처마 밑면 (아래를 보는 고리)."""
        th = np.linspace(0, 2 * math.pi, 129)
        outer, _ = self.displaced(th, np.zeros_like(th))
        inner = np.stack([_sq(np.cos(th), 0.3) * w * 0.46, np.full_like(th, 2.02), _sq(np.sin(th), 0.3) * d * 0.44], -1)
        P = np.stack([outer, inner])
        N = np.broadcast_to([0.0, -1.0, 0.0], P.shape)
        return add_grid(mesh, P, N, P[..., [0, 2]] / 2.0)


# --------------------------------------------------------------------------------------
# 초가집
# --------------------------------------------------------------------------------------
def _openings(w):
    """정면 개구부 (x0, x1, y0, y1): 문 1 + 창 2."""
    wx = min(2.0, w * 0.30)
    return [(-0.56, 0.56, 0.0, 1.74), (-wx - 0.50, -wx + 0.50, 0.74, 1.56), (wx - 0.50, wx + 0.50, 0.74, 1.56)], wx


def _clip(poly, normal, offset):
    """볼록 다각형을 반평면 normal·x <= offset 으로 자른다."""
    out = []
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        da, db = float(np.dot(normal, a)) - offset, float(np.dot(normal, b)) - offset
        if da <= 0:
            out.append(a)
        if (da < 0 < db) or (db < 0 < da):
            out.append(a + (b - a) * (da / (da - db)))
    return out


def _area(poly):
    if len(poly) < 3:
        return 0.0
    p = np.array(poly)
    return 0.5 * abs(float(np.dot(p[:, 0], np.roll(p[:, 1], -1)) - np.dot(p[:, 1], np.roll(p[:, 0], -1))))


def wall_cells(rng, length, holes, y0=0.08, y1=1.86, squash=1.35):
    """메쌓기 돌 윤곽: 크기가 제각각인 씨앗의 파워 다이어그램. 아래는 큰 돌, 사이는 잔돌.
    squash > 1 이면 돌이 옆으로 눕는다. 개구부는 잘라낸다. 반환: [(씨앗, (n, 2) 다각형)]."""
    seeds, radii = [], []
    half = length / 2 - 0.045           # 끝돌이 모서리 기둥 밖으로 삐져나오지 않게
    for attempt in range(2600):
        c = np.array([rng.uniform(-half, half), rng.uniform(y0, y1)])
        if any(h0 < c[0] < h1 and v0 < c[1] < v1 for h0, h1, v0, v1 in holes):
            continue
        big = attempt < 900
        r = (rng.uniform(0.13, 0.27) if big else rng.uniform(0.075, 0.13)) * (1.12 - 0.22 * (c[1] - y0) / (y1 - y0))
        q = c * [1.0, squash]
        if all(np.hypot(*(q - o)) > 0.80 * (r + ro) for o, ro in zip(seeds, radii)):
            seeds.append(q)
            radii.append(r)
    seeds_a, radii_a = np.array(seeds), np.array(radii)
    cells = []
    rect = [np.array(p, float) for p in ((-half, y0 * squash), (half, y0 * squash), (half, y1 * squash), (-half, y1 * squash))]
    for i, (c, r) in enumerate(zip(seeds_a, radii_a)):
        poly = rect
        for j in np.argsort(np.sum((seeds_a - c) ** 2, axis=1)):   # 모든 씨앗(가까운 순)과 가른다
            if j == i:
                continue
            o, ro = seeds_a[j], radii_a[j]
            poly = _clip(poly, 2 * (o - c), float(o @ o - c @ c - ro * ro + r * r))
            if len(poly) < 3:
                break
        pieces = [poly]
        for h0, h1, v0, v1 in holes:       # 개구부와 겹친 돌은 좌·우·아래·위 조각으로 나눈다
            split = []
            for q in pieces:
                if len(q) < 3:
                    continue
                p = np.array(q)
                if p[:, 0].max() <= h0 or p[:, 0].min() >= h1 or p[:, 1].max() <= v0 * squash or p[:, 1].min() >= v1 * squash:
                    split.append(q)
                    continue
                middle = _clip(_clip(q, np.array((-1.0, 0)), -h0), np.array((1.0, 0)), h1)
                split += [_clip(q, np.array((1.0, 0)), h0), _clip(q, np.array((-1.0, 0)), -h1)]
                if len(middle) >= 3:
                    split += [_clip(middle, np.array((0, 1.0)), v0 * squash), _clip(middle, np.array((0, -1.0)), -v1 * squash)]
            pieces = split
        for q in pieces:
            if _area(q) > 0.004:
                flat = np.array(q) / [1.0, squash]
                cells.append((flat.mean(0), flat))
    return cells


def wall_stone(mesh, rng, poly, ax, nrm, dist, m=12):
    """다각형 윤곽을 따라 깎인 자연석 한 개: 뒤쪽 옆면 → 모서리 → 울퉁불퉁한 앞면."""
    closed = np.vstack([poly, poly[:1]])
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))]
    t = np.linspace(0, s[-1], m, endpoint=False)
    outline = np.stack([np.interp(t, s, closed[:, 0]), np.interp(t, s, closed[:, 1])], -1)
    outline = (np.roll(outline, 1, 0) + 6 * outline + np.roll(outline, -1, 0)) / 8          # 모서리를 살짝 마모
    centre = outline.mean(0)
    seed = int(rng.integers(1, 1 << 20))
    size = float(np.sqrt(max(_area(list(poly)), 1e-4)))
    gap = rng.uniform(0.002, 0.012)
    reach = np.linalg.norm(outline - centre, axis=1, keepdims=True)
    outline = centre + (outline - centre) * np.maximum(1 - gap / np.maximum(reach, 1e-3), 0.5)
    outline += rng.normal(0, 0.007, outline.shape)
    bulge = rng.uniform(0.028, 0.060) * min(1.4, 0.4 + 2.2 * size)
    tilt = rng.normal(0, 0.13, 2)
    shift = rng.uniform(-0.025, 0.02)
    # 앞면은 둥근 돔(호박돌)이 아니라 깨진 면 몇 개가 만나는 모난 덩이: 평면들의 최솟값
    spread = float(np.mean(reach))
    angles = rng.uniform(0, 2 * math.pi) + np.arange(5) * (2 * math.pi / 5) + rng.normal(0, 0.35, 5)
    dirs = np.stack([np.cos(angles), np.sin(angles)], -1)
    lift = 1.0 + rng.uniform(-0.12, 0.25, 5)
    slope = rng.uniform(0.9, 1.5, 5)

    def facets(pts):
        h = np.min(lift[None] - slope[None] * ((pts - centre) @ dirs.T) / spread, axis=1)
        return bulge * np.clip(h, 0.25, 1.0)

    rings = ((1.00, -0.150), (1.04, -0.040), (0.99, -0.004), (0.94, None), (0.66, None), (0.33, None), (0.0, None))
    P = []
    for k, (scale, depth) in enumerate(rings):
        pts = centre + (outline - centre) * scale
        pts = np.vstack([pts, pts[:1]])
        z = facets(pts) if depth is None else np.full(len(pts), depth)
        world = ax * pts[:, :1] + np.array([0, 1.0, 0]) * pts[:, 1:]
        if k >= 1:                                   # 이웃 링이 함께 움직여야 면이 접히지 않는다
            z = z + (pts - centre) @ tilt * min(1.0, scale * 1.5)
        if k >= 2:
            weight = 0.35 if k == 2 else 1.0
            z += weight * (0.030 * (noise3(world, 0.13, seed) - 0.5) + 0.016 * (noise3(world, 0.05, seed + 1) - 0.5))
            if k == len(rings) - 1:
                z[:] = z.mean()
        P.append(world + nrm * (dist + shift + z)[:, None])
    P = np.array(P)
    mid = ax * centre[0] + np.array([0, centre[1], 0]) + nrm * (dist - 0.16)
    N = grid_normals(P, P - mid, closed_u=True)
    N[-1] = normalize(N[-2][:-1].mean(0))
    deep = P @ nrm                                       # 옆면에서 UV 가 깊이 방향으로 늘어나지 않게
    UV = np.stack([P @ ax + 0.8 * deep, -P[..., 1] + 0.6 * deep], -1) + rng.random(2)
    add_grid(mesh, P, N, UV)


def stone_walls(stone, damp, gap, rng, w, d):
    openings, _ = _openings(w)
    # (길이, 벽 중심까지 거리, 로컬 x 축, 바깥 법선, 개구부)
    sides = [(w, d / 2, np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), openings),
             (w, d / 2, np.array([-1.0, 0, 0]), np.array([0, 0, -1.0]), []),
             (d, w / 2, np.array([0, 0, -1.0]), np.array([1.0, 0, 0]), []),
             (d, w / 2, np.array([0, 0, 1.0]), np.array([-1.0, 0, 0]), [])]
    for length, dist, ax, nrm, holes in sides:
        for seed, poly in wall_cells(rng, length, holes):
            # 빗물이 튀는 아랫단과 몇몇 돌은 젖고 이끼 낀 색
            wet = float(noise3(ax * seed[0] + [0, seed[1], 0] + nrm * dist, 0.55, 71)) + 0.45 * max(0.0, 0.75 - seed[1])
            wall_stone(damp if wet + rng.uniform(-0.12, 0.12) > 0.70 else stone, rng, poly, ax, nrm, dist - 0.035)
    # 돌 틈 속의 어두운 속벽
    beam(gap, (0, 0.95, 0), (w - 0.34, 1.84, d - 0.34), bevel=0.02)
    # 기단석과 댓돌
    for length, dist, ax, nrm, _ in sides:
        x = -length / 2 - 0.12
        while x < length / 2 + 0.1:
            sw = rng.uniform(0.26, 0.74)
            centre = ax * (x + sw / 2) + nrm * (dist + 0.04 + rng.uniform(-0.03, 0.03)) + [0, 0.07, 0]
            rock(damp, centre, np.abs(ax) * sw + np.abs(nrm) * 0.34 + [0, rng.uniform(0.17, 0.27), 0], rng,
                 skip=np.array([0, -1.0, 0]))
            x += sw * 0.98
    for x in (-0.38, 0.38):
        rock(stone, np.array([x, 0.07, d / 2 + 1.18]), (0.74, 0.17, 0.46), rng, n=6, roughness=0.1)
    return stone


def timber(mesh, rng, w, d):
    openings, wx = _openings(w)
    front = d / 2
    for sx in (-1, 1):                                              # 모서리 기둥
        for sz in (-1, 1):
            beam(mesh, (sx * (w / 2 - 0.01), 0.92, sz * (d / 2 - 0.01)), (0.17, 1.84, 0.17), 0.035, rng=rng)
    for z in (front + 0.02, -front - 0.02):                         # 도리
        beam(mesh, (0, 1.76, z), (w - 0.1, 0.13, 0.13), 0.03, rng=rng)
    for x in (w / 2 + 0.02, -w / 2 - 0.02):
        beam(mesh, (x, 1.76, 0), (0.13, 0.13, d - 0.1), 0.03, rng=rng)
    for x in np.linspace(-w / 2 + 0.95, w / 2 - 0.95, 10):          # 서까래 마구리
        for sz in (-1, 1):
            beam(mesh, (x, 1.84, sz * (front + 0.22)), (0.085, 0.085, 0.46), 0.035, rng=rng)
    for x in np.linspace(-d / 2 + 0.7, d / 2 - 0.7, 4):
        for sx in (-1, 1):
            beam(mesh, (sx * (w / 2 + 0.22), 1.84, x), (0.46, 0.085, 0.085), 0.035, rng=rng)
    # 문틀·창틀
    for x0, x1, y0, y1 in openings:
        z = front + 0.015
        beam(mesh, (x0 + 0.045, (y0 + y1) / 2, z), (0.09, y1 - y0 + 0.02, 0.11), rng=rng)
        beam(mesh, (x1 - 0.045, (y0 + y1) / 2, z), (0.09, y1 - y0 + 0.02, 0.11), rng=rng)
        beam(mesh, ((x0 + x1) / 2, y1, z + 0.005), (x1 - x0 + 0.14, 0.095, 0.13), rng=rng)
        beam(mesh, ((x0 + x1) / 2, max(y0, 0.46), z + 0.005), (x1 - x0 + 0.10, 0.075, 0.14), rng=rng)
    # 창살 (띠살): 세로살 + 위·중·아래 가로띠
    for cx in (-wx, wx):
        for x in np.linspace(cx - 0.41, cx + 0.41, 9)[1:-1]:
            beam(mesh, (x, 1.15, front - 0.005), (0.020, 0.76, 0.020), 0.004, rng=rng)
        for y in (0.86, 0.92, 1.12, 1.18, 1.38, 1.44):
            beam(mesh, (cx, y, front + 0.008), (0.84, 0.018, 0.016), 0.004, rng=rng)
    # 두 짝 널문: 세로널 + 띠장
    for sx in (-1, 1):
        for k in range(3):
            x = sx * (0.012 + 0.157 * k + 0.078)
            beam(mesh, (x, 1.07, front - 0.035), (0.150, 1.26, 0.035), 0.008, rng=rng)
        for y in (0.62, 1.12, 1.58):
            beam(mesh, (sx * 0.25, y, front - 0.008), (0.45, 0.065, 0.030), 0.008, rng=rng)
        beam(mesh, (sx * 0.07, 1.04, front + 0.015), (0.030, 0.11, 0.035), 0.01, rng=rng)
    # 툇마루: 널마루 + 귀틀 + 동바리
    length = w - 0.35
    for k in range(5):
        beam(mesh, (0, 0.40, front + 0.18 + k * 0.158), (length, 0.055, 0.150), 0.01, rng=rng)
    beam(mesh, (0, 0.335, front + 0.90), (length + 0.04, 0.095, 0.10), 0.018, rng=rng)
    for x in np.linspace(-length / 2 + 0.08, length / 2 - 0.08, 7):
        beam(mesh, (x, 0.17, front + 0.86), (0.11, 0.30, 0.11), 0.025, rng=rng)
        beam(mesh, (x, 0.335, front + 0.50), (0.09, 0.085, 0.82), 0.018, rng=rng)
    posts = w - 2.0                                                  # 처마 안쪽에 들어오는 폭
    for x in (-posts / 2, -0.78, 0.78, posts / 2):                   # 툇기둥
        beam(mesh, (x, 1.06, front + 0.46), (0.11, 1.34, 0.11), 0.04, rng=rng)
    beam(mesh, (0, 1.74, front + 0.46), (posts + 0.2, 0.11, 0.11), 0.035, rng=rng)
    return mesh


def paper_windows(mesh, w, d):
    openings, _ = _openings(w)
    for x0, x1, y0, y1 in openings[1:]:
        xs, ys = np.linspace(x0 + 0.06, x1 - 0.06, 2), np.linspace(y0 + 0.02, y1 - 0.02, 2)
        X, Y = np.meshgrid(xs, ys)
        P = np.stack([X, Y, np.full_like(X, d / 2 - 0.025)], -1)
        UV = np.stack([(X - xs[0]) / (xs[1] - xs[0]), 1 - (Y - ys[0]) / (ys[1] - ys[0])], -1)
        add_grid(mesh, P, np.broadcast_to([0.0, 0.0, 1.0], P.shape), UV)
    return mesh


def chogajip(rng, w=6.6, d=3.8) -> dict:
    roof = Roof(w, d, rng)
    thatch = roof.surface(Mesh())
    roof.straws(thatch, rng)
    roof.soffit(thatch, w, d)
    stone, damp, gap = Mesh(), Mesh(), Mesh()
    stone_walls(stone, damp, gap, rng, w, d)
    return {"thatch": thatch, "stone": stone, "stone_damp": damp, "gap": gap, "wood": timber(Mesh(), rng, w, d),
            "rope": roof.ropes(Mesh(), rng), "hanji": paper_windows(Mesh(), w, d)}
