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
    """격자 위치 (rows, cols, 3) 의 수치 법선. outward 방향과 같은 쪽으로 맞춘다."""
    dv = np.gradient(P, axis=0)
    du = np.gradient(P, axis=1)
    if closed_u:
        du[:, 0] = du[:, -1] = (P[:, 1] - P[:, -2]) * 0.5
    n = np.cross(du, dv)
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    out = normalize(outward)
    n = np.where(ln < 1e-10, out, n / np.maximum(ln, 1e-12))
    return np.where(np.sum(n * out, axis=-1, keepdims=True) < 0, -n, n)


def add_grid(mesh, P, N, UV):
    p, n, uv = P.reshape(-1, 3), N.reshape(-1, 3), UV.reshape(-1, 2)
    idx = drop_degenerate(p, grid_index(*P.shape[:2]))
    return mesh.add(p, n, uv, orient(p, n, idx))


# --------------------------------------------------------------------------------------
# 돌하르방
# --------------------------------------------------------------------------------------
# (반지름, 높이): 기단 → 몸통 → 목 → 큰 머리 → 벙거지 챙과 모자
_PROFILE = np.array([
    (0.0, 0.0), (0.22, 0.0), (0.41, 0.0), (0.43, 0.035), (0.425, 0.20), (0.40, 0.25), (0.315, 0.265),
    (0.318, 0.40), (0.345, 0.66), (0.352, 0.90), (0.338, 1.06), (0.290, 1.16), (0.252, 1.21),
    (0.280, 1.27), (0.302, 1.40), (0.300, 1.56), (0.280, 1.68), (0.258, 1.735), (0.300, 1.742),
    (0.372, 1.752), (0.385, 1.785), (0.368, 1.815), (0.285, 1.832), (0.255, 1.87), (0.238, 1.96),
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


def _capsule(x, y, a, b, radius, height, edge=0.35):
    """선분 a-b 를 따라 둥글게 솟은 부조."""
    ax, ay = a
    vx, vy = b[0] - ax, b[1] - ay
    t = np.clip(((x - ax) * vx + (y - ay) * vy) / max(vx * vx + vy * vy, 1e-9), 0, 1)
    q = np.hypot(x - ax - t * vx, y - ay - t * vy) / radius
    return height * np.sqrt(np.clip(1 - q * q, 0, 1)) * ss(1.0, 1.0 - edge, q)


def _bump(x, y, cx, cy, rx, ry):
    q = np.hypot((x - cx) / rx, (y - cy) / ry)
    return np.sqrt(np.clip(1 - q * q, 0, 1)), q


def face_relief(x, y):
    """정면 기준 호 거리 x(m), 높이 y(m) 의 부조 높이(m). 눈·눈썹·코·입·귀·팔·손·옷깃."""
    up = np.zeros_like(x)      # 돌출부는 max 로 합친다
    cut = np.zeros_like(x)     # 음각은 따로 뺀다
    for sx in (-1, 1):
        # 왕방울 눈: 안구 + 눈두덩 고리 + 둘레 홈 + 눈동자
        dome, q = _bump(x, y, sx * 0.108, 1.545, 0.068, 0.054)
        up = np.maximum(up, 0.036 * dome)
        up = np.maximum(up, 0.019 * np.exp(-((q - 1.34) / 0.13) ** 2))
        cut += 0.013 * np.exp(-((q - 1.04) / 0.08) ** 2)
        cut += 0.010 * np.exp(-(np.hypot(x - sx * 0.108, y - 1.543) / 0.014) ** 2)
        # 눈썹 능선
        up = np.maximum(up, _capsule(x, y, (sx * 0.03, 1.617), (sx * 0.12, 1.645), 0.030, 0.028, 0.6))
        up = np.maximum(up, _capsule(x, y, (sx * 0.12, 1.645), (sx * 0.19, 1.600), 0.028, 0.022, 0.6))
        # 콧방울
        dome, _ = _bump(x, y, sx * 0.047, 1.428, 0.036, 0.032)
        up = np.maximum(up, 0.050 * dome)
        cut += 0.010 * np.exp(-(np.hypot(x - sx * 0.036, y - 1.405) / 0.011) ** 2)
        # 긴 귀 (옆면)
        ex = sx * 0.46
        dome, q = _bump(x, y, ex, 1.47, 0.062, 0.145)
        up = np.maximum(up, 0.050 * dome * (1 - 0.65 * np.exp(-(q / 0.45) ** 2)))
        cut += 0.008 * np.exp(-((q - 1.1) / 0.1) ** 2)
    # 콧대 → 콧등
    t = np.clip((1.60 - y) / 0.165, 0, 1)
    width = 0.024 + 0.030 * t
    nose = (0.030 + 0.045 * t) * np.sqrt(np.clip(1 - (x / width) ** 2, 0, 1)) * ss(1.625, 1.59, y) * ss(1.405, 1.438, y)
    up = np.maximum(up, nose)
    # 꾹 다문 입: 위아래 입술 + 가운데 홈 (양끝이 살짝 처짐)
    mouth_y = 1.335 - 0.9 * x * x
    span = ss(0.135, 0.095, np.abs(x))
    up = np.maximum(up, 0.019 * np.exp(-((y - mouth_y - 0.022) / 0.012) ** 2) * span)
    up = np.maximum(up, 0.017 * np.exp(-((y - mouth_y + 0.022) / 0.012) ** 2) * span)
    cut += 0.016 * np.exp(-((y - mouth_y) / 0.008) ** 2) * span
    # 팔: 어깨 → 팔꿈치 → 손목 (오른손이 위)
    for sx, wrist_y in ((1, 0.965), (-1, 0.785)):
        arm = np.maximum(_capsule(x, y, (sx * 0.42, 1.09), (sx * 0.37, wrist_y - 0.06), 0.075, 0.048, 0.5),
                         _capsule(x, y, (sx * 0.37, wrist_y - 0.06), (sx * 0.15, wrist_y), 0.062, 0.046, 0.5))
        up = np.maximum(up, arm)
        palm, _ = _bump(x, y, sx * 0.115, wrist_y, 0.075, 0.068)
        up = np.maximum(up, 0.040 * np.sqrt(palm))
        # 네 손가락 + 엄지
        for k in range(4):
            fy = wrist_y + 0.045 - k * 0.030
            up = np.maximum(up, _capsule(x, y, (sx * 0.115, fy), (-sx * 0.055, fy - 0.012), 0.0165, 0.040 - 0.002 * k, 0.3))
            cut += 0.007 * np.exp(-((y - (fy - 0.015 + (sx * x - 0.115) * 0.07)) / 0.0035) ** 2) * ss(-0.06, -0.03, sx * x) * ss(0.13, 0.10, sx * x)
        up = np.maximum(up, _capsule(x, y, (sx * 0.13, wrist_y + 0.062), (sx * 0.045, wrist_y + 0.083), 0.020, 0.036, 0.3))
        # 소맷부리 음각
        cut += 0.008 * np.exp(-((sx * x - 0.195) / 0.006) ** 2) * np.exp(-((y - wrist_y) / 0.06) ** 4)
    # 옷깃 V 와 기단 이음새, 모자 띠
    collar = np.abs(y - (1.075 + 0.5 * np.abs(x)))
    cut += 0.009 * np.exp(-(collar / 0.007) ** 2) * ss(0.20, 0.15, np.abs(x))
    cut += 0.007 * np.exp(-((y - 0.30) / 0.008) ** 2) + 0.006 * np.exp(-((y - 1.862) / 0.007) ** 2)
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
    """기존 초가와 같은 각진 타원 돔 + 이엉 단차·줄 눌림."""

    def __init__(self, w, d):
        self.rx, self.ry, self.rz = w / 2 + 0.75, 1.55, d / 2 + 0.75
        self.rope_x = np.linspace(-self.rx * 0.84, self.rx * 0.84, 11)
        self.rope_z = np.linspace(-self.rz * 0.80, self.rz * 0.80, 7)

    def base(self, th, ph):
        y = np.sin(ph)
        return np.stack([_sq(np.cos(ph) * np.cos(th)) * self.rx, 1.85 + y * self.ry - 0.25 * (1 - y),
                         _sq(np.cos(ph) * np.sin(th)) * self.rz], -1)

    def displaced(self, th, ph):
        b = self.base(th, ph)
        out = normalize((b - [0, 1.35, 0]) / np.array([self.rx, self.ry, self.rz]) ** 2)
        # 이엉을 겹겹이 이은 단차: 각 단의 아랫단이 도톰하게 튀어나온다
        layer = ph / (math.pi / 2) * 6.0 + 0.55 * (noise3(b, 0.45, 21) - 0.5) + 0.25 * (noise3(b, 0.11, 22) - 0.5)
        f = layer - np.floor(layer)
        d = 0.10 * (1 - f) ** 1.5 * ss(0.0, 0.07, f) * ss(5.6, 4.8, layer)
        # 집줄이 누른 자리
        press = np.maximum(np.max(np.exp(-((b[..., 0:1] - self.rope_x) / 0.07) ** 2), axis=-1),
                           np.max(np.exp(-((b[..., 2:3] - self.rope_z) / 0.07) ** 2), axis=-1))
        d = d - 0.025 * press + 0.05 * (noise3(b, 0.33, 23) - 0.5) + 0.03 * (noise3(b, 0.09, 24) - 0.5)
        return b + out * d[..., None], out

    def params_at(self, x, z):
        """윗면에서 본 (x, z) 의 (θ, φ). 지붕 밖이면 None."""
        a = abs(x / self.rx) ** (1 / 0.75)
        b = abs(z / self.rz) ** (1 / 0.75)
        c = math.hypot(a, b)
        if c >= 0.999:
            return None
        return math.atan2(math.copysign(b, z), math.copysign(a, x)), math.acos(c)

    def surface(self, mesh, n_th=192, n_ph=44, cap_phi=math.radians(62), tile=1.2):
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

    def ropes(self, mesh, radius=0.024):
        """바람을 막는 격자 집줄 + 처마 거스렁(가로대)."""
        def run(axis, value):
            span = self.rz if axis == "x" else self.rx
            pars = []
            for t in np.linspace(-1, 1, 90):
                x, z = (value, t * span) if axis == "x" else (t * span, value)
                par = self.params_at(x, z)
                if par is not None:
                    pars.append(par)
            if len(pars) < 8:
                return
            th, ph = np.array(pars).T
            base = self.base(th, ph)
            surf, out = self.displaced(th, ph)
            lift = np.sum((surf - base) * out, axis=1)
            # 줄은 이엉에 반쯤 묻힌 채 따라간다: 좁은 이동 최댓값(끊김 방지) + 약한 평활(뜸 방지)
            lift = np.array([lift[max(0, i - 2):i + 3].max() for i in range(len(lift))])
            for _ in range(3):
                lift[1:-1] = (lift[:-2] + lift[1:-1] * 2 + lift[2:]) / 4
            pts = list(base + out * (lift + radius * 0.55)[:, None])
            for end, step in ((pts[0], -1), (pts[-1], 1)):  # 처마 아래로 늘어진 끝
                drop = end + np.array([0.0, -0.16, 0.0])
                pts.insert(0, drop) if step < 0 else pts.append(drop)
            tube(mesh, pts, radius, sides=6, uv_scale=2.5)

        for x in self.rope_x:
            run("x", x)
        for z in self.rope_z:
            run("z", z)
        th = np.linspace(0, 2 * math.pi, 145)
        p, out = self.displaced(th, np.full_like(th, 0.07))
        tube(mesh, p + out * 0.03, radius * 1.4, sides=6, uv_scale=2.5)
        return mesh

    def straws(self, mesh, rng, fringe=1500, loose=1800):
        """처마에 늘어진 이엉 끝과 표면에서 들뜬 지푸라기 (실루엣)."""
        def blades(count, ph, length, width, droop):
            th = rng.uniform(0, 2 * math.pi, count)
            p, out = self.displaced(th, ph)
            if droop:
                grow = normalize(out * [0.45, 0.0, 0.45] + np.array([0.0, -1.0, 0.0]) + rng.normal(0, 0.22, (count, 3)))
            else:
                down = np.array([0.0, -1.0, 0.0]) - out * (-out[:, 1:2])
                grow = normalize(normalize(down) + out * 0.28 + rng.normal(0, 0.18, (count, 3)))
            side = normalize(np.cross(grow, out)) * (width[:, None] / 2)
            tip = p + grow * length[:, None]
            mid = p + grow * (length * 0.5)[:, None] + out * 0.012
            pts = np.stack([p - side, p + side, mid - side * 0.7, mid + side * 0.7, tip - side * 0.15,
                            tip + side * 0.15], 1)
            nrm = np.repeat(normalize(out + [0.0, 0.35, 0.0])[:, None, :], 6, 1)
            u0 = rng.random(count)
            uv = np.stack([u0[:, None] + np.array([0, 0.02, 0, 0.02, 0, 0.02]),
                           rng.random(count)[:, None] + length[:, None] / 1.2 * np.array([0, 0, 0.5, 0.5, 1, 1])], -1)
            idx = (np.arange(count)[:, None] * 6 + np.array([0, 1, 3, 0, 3, 2, 2, 3, 5, 2, 5, 4])).reshape(-1)
            p3, n3 = pts.reshape(-1, 3), nrm.reshape(-1, 3)
            mesh.add(p3, n3, uv.reshape(-1, 2), orient(p3, n3, idx))

        blades(fringe, rng.uniform(0.0, 0.05, fringe), rng.uniform(0.08, 0.26, fringe), rng.uniform(0.012, 0.028, fringe), True)
        blades(loose, np.arccos(rng.uniform(0.12, 1.0, loose)), rng.uniform(0.08, 0.22, loose),
               rng.uniform(0.008, 0.016, loose), False)
        return mesh

    def soffit(self, mesh, w, d):
        """처마 밑면 (아래를 보는 고리)."""
        th = np.linspace(0, 2 * math.pi, 97)
        outer, _ = self.displaced(th, np.zeros_like(th))
        inner = np.stack([_sq(np.cos(th), 0.3) * w * 0.46, np.full_like(th, 2.02), _sq(np.sin(th), 0.3) * d * 0.44], -1)
        P = np.stack([outer, inner])
        N = np.broadcast_to([0.0, -1.0, 0.0], P.shape)
        return add_grid(mesh, P, N, P[..., [0, 2]] / 1.2)


# --------------------------------------------------------------------------------------
# 초가집
# --------------------------------------------------------------------------------------
def _openings(w):
    """정면 개구부 (x0, x1, y0, y1): 문 1 + 창 2."""
    wx = min(2.0, w * 0.30)
    return [(-0.56, 0.56, 0.0, 1.74), (-wx - 0.50, -wx + 0.50, 0.74, 1.56), (wx - 0.50, wx + 0.50, 0.74, 1.56)], wx


def stone_walls(mesh, rng, w, d):
    openings, _ = _openings(w)
    # (길이, 벽 중심까지 거리, 로컬 x 축, 바깥 법선, 개구부)
    sides = [(w, d / 2, np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), openings),
             (w, d / 2, np.array([-1.0, 0, 0]), np.array([0, 0, -1.0]), []),
             (d, w / 2, np.array([0, 0, -1.0]), np.array([1.0, 0, 0]), []),
             (d, w / 2, np.array([0, 0, 1.0]), np.array([-1.0, 0, 0]), [])]
    for length, dist, ax, nrm, holes in sides:
        y = 0.12
        while y < 1.76:
            h = rng.uniform(0.19, 0.34)
            h = min(h, 1.86 - y)
            x = -length / 2 - 0.02
            while x < length / 2 - 0.04:
                sw = rng.uniform(0.22, 0.58)
                x1 = min(x + sw, length / 2 + 0.02)
                for hx0, hx1, hy0, hy1 in holes:              # 개구부 앞에서 돌을 잘라낸다
                    if y + h * 0.25 < hy1 and y + h * 0.75 > hy0 and x1 > hx0 and x < hx1:
                        if x < hx0:
                            x1 = hx0
                        else:
                            x, x1 = hx1, max(hx1 + sw, hx1)
                            x1 = min(x1, length / 2 + 0.02)
                if x1 - x > 0.07:
                    centre = ax * ((x + x1) / 2) + nrm * (dist - 0.09 + rng.uniform(-0.025, 0.02))
                    centre = centre + [0, y + h / 2 + rng.uniform(-0.04, 0.04), 0]
                    size = np.abs(ax) * (x1 - x) * 1.10 + np.abs(nrm) * rng.uniform(0.24, 0.32) + [0, h * rng.uniform(1.0, 1.3), 0]
                    rock(mesh, centre, size, rng, skip=-nrm)
                x = x1
            y += h * 0.95
    # 돌 틈을 막는 속벽
    beam(mesh, (0, 0.95, 0), (w - 0.30, 1.84, d - 0.30), bevel=0.02)
    # 기단석과 댓돌
    for length, dist, ax, nrm, _ in sides:
        x = -length / 2 - 0.12
        while x < length / 2 + 0.1:
            sw = rng.uniform(0.35, 0.62)
            centre = ax * (x + sw / 2) + nrm * (dist + 0.04) + [0, 0.07, 0]
            rock(mesh, centre, np.abs(ax) * sw + np.abs(nrm) * 0.34 + [0, 0.22, 0], rng, skip=np.array([0, -1.0, 0]))
            x += sw * 0.98
    for x in (-0.38, 0.38):
        rock(mesh, np.array([x, 0.07, d / 2 + 1.18]), (0.74, 0.17, 0.46), rng, n=6, roughness=0.1)
    return mesh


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
    roof = Roof(w, d)
    thatch = roof.surface(Mesh())
    roof.straws(thatch, rng)
    roof.soffit(thatch, w, d)
    return {"thatch": thatch, "stone": stone_walls(Mesh(), rng, w, d), "wood": timber(Mesh(), rng, w, d),
            "rope": roof.ropes(Mesh()), "hanji": paper_windows(Mesh(), w, d)}
