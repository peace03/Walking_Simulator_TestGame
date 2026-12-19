"""제주 소품 절차적 지오메트리. 각 함수는 {머티리얼키: Mesh} 를 돌려준다 (로컬 원점 = 바닥 중심, +Z 정면)."""
from __future__ import annotations

import math

import numpy as np

from jeju_gltf import (Mesh, box, card, chain, ellipsoid, lathe, m_rot_x, m_rot_y, m_rot_z, m_scale,
                       m_translate, prism, grid_surface, normalize)


import jeju_ph as PH

_SCAN = {}
LOW = False  # True 면 충돌·음향용 저폴리 (스캔 돌 대신 상자·300삼각형 돌)


def scan(name, key=None, **fit):
    """Poly Haven 스캔 메시(assets/ph_opt/<name>.gltf)를 바닥 중앙 원점·지정 크기로 맞춘 Mesh (캐시)."""
    k = (name, key, tuple(sorted(fit.items())))
    if k not in _SCAN:
        parts = PH.load_parts(name)
        m = parts[key] if key else next(iter(parts.values()))
        _SCAN[k] = PH.fit(m, **fit)
    return _SCAN[k]


def _merge(dst: dict, src: dict, m4=None):
    for k, m in src.items():
        dst.setdefault(k, Mesh()).extend(m, m4)
    return dst


def _lumpy(rng, amp=0.18, freq=3.0):
    ph = rng.random(6) * 10

    def f(x, y, z):
        return amp * (np.sin(x * freq + ph[0]) * np.sin(y * freq * 1.3 + ph[1]) * np.sin(z * freq + ph[2])
                      + 0.5 * np.sin(x * freq * 2.1 + ph[3]) * np.sin(z * freq * 1.9 + ph[4])
                      + 0.3 * np.sin(y * freq * 3.3 + ph[5]))
    return f


def stone(rng, rx, ry, rz, amp=0.16, rings=6, sectors=9):
    return ellipsoid(rx, ry, rz, rings=rings, sectors=sectors, uv_scale=1.2, deform=_lumpy(rng, amp, 2.6))


# ---------------------------------------------------------------- 돌하르방
def hareubang(rng):
    noise = lambda a, y: 0.025 * math.sin(a * 5 + y * 9) + 0.02 * math.sin(a * 11 + y * 23)
    prof = [(0.0, 0.0), (0.40, 0.0), (0.42, 0.06), (0.41, 0.26), (0.36, 0.30), (0.30, 0.33),
            (0.33, 0.60), (0.345, 0.95), (0.31, 1.22), (0.25, 1.33), (0.27, 1.40), (0.30, 1.55),
            (0.29, 1.70), (0.25, 1.78), (0.34, 1.80), (0.34, 1.85), (0.23, 1.87), (0.21, 1.96),
            (0.16, 2.04), (0.08, 2.09), (0.0, 2.10)]
    body = lathe(prof, 28, uv_scale=(1.0, 1.0), twist_noise=noise)
    parts = {"rock": Mesh().extend(body)}
    b = parts["rock"]
    # 코, 눈, 손 (정면 +Z)
    b.extend(stone(rng, 0.07, 0.10, 0.07, 0.05), m_translate(0, 1.56, 0.28))
    for sx in (-1, 1):
        b.extend(stone(rng, 0.075, 0.05, 0.04, 0.05), m_translate(0.11 * sx, 1.66, 0.25))
    b.extend(stone(rng, 0.17, 0.07, 0.07, 0.06), chain(m_translate(0.09, 0.98, 0.31), m_rot_z(-12)))
    b.extend(stone(rng, 0.16, 0.07, 0.07, 0.06), chain(m_translate(-0.08, 0.82, 0.32), m_rot_z(10)))
    return parts


# ---------------------------------------------------------------- 초가집
def chogajip(rng, w=6.6, d=3.8):
    parts = {"basalt": Mesh(), "wood": Mesh(), "window": Mesh(), "thatch": Mesh()}
    # 현무암 벽 (돌 쌓은 느낌은 텍스처+약간의 요철)
    parts["basalt"].extend(box(w, 2.0, d, uv_scale=0.55, center=(0, 1.0, 0)))
    parts["basalt"].extend(box(w + 0.3, 0.25, d + 0.3, uv_scale=0.55, center=(0, 0.12, 0)))
    # 문·창
    parts["wood"].extend(box(1.0, 1.65, 0.08, uv_scale=1.0, center=(0, 0.83, d / 2 + 0.03)))
    parts["wood"].extend(box(6.2, 0.12, 0.9, uv_scale=1.0, center=(0, 0.35, d / 2 + 0.5)))  # 툇마루
    for x in (-2.0, 2.0):
        parts["window"].extend(box(0.85, 0.65, 0.06, uv_scale=1.0, center=(x, 1.15, d / 2 + 0.03)))
        parts["wood"].extend(box(0.95, 0.08, 0.1, uv_scale=1.0, center=(x, 1.52, d / 2 + 0.05)))
    # 초가지붕: 낮은 돔 + 두께 있는 처마 + 새끼줄 격자 (2차)
    roof = thatch_roof(rng, w / 2 + 0.8, d / 2 + 0.8, 1.35, 2.0, thick=0.32, k_in=0.66)
    parts["thatch"].extend(roof["thatch"])
    parts["rope"] = roof["rope"]
    return parts


# ---------------------------------------------------------------- 초가 지붕 (2차: 두께·처마·새끼줄 격자)
def _grid_mesh(P, UV, outward=None):
    """P (nv+1, nu+1, 3) 격자 -> Mesh. 법선은 면 법선 누적(와인딩과 일치). outward(p)->방향 이 주어지면
    평균이 그쪽을 향하도록 와인딩을 맞춘다."""
    nv, nu = P.shape[0] - 1, P.shape[1] - 1
    W = nu + 1
    j, i = np.meshgrid(np.arange(nv), np.arange(nu), indexing="ij")
    a = (j * W + i).reshape(-1)
    t = np.stack([np.stack([a, a + W, a + 1], -1), np.stack([a + 1, a + W, a + W + 1], -1)], 1).reshape(-1, 3)
    p = P.reshape(-1, 3)
    fn = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    if outward is not None:
        c = p[t].mean(1)
        if np.sum(fn * outward(c)) < 0:
            t = t[:, ::-1]
            fn = -fn
    n = np.zeros_like(p)
    for k in range(3):
        np.add.at(n, t[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(ln > 1e-12, n / np.maximum(ln, 1e-12), [0.0, 1.0, 0.0])
    return Mesh().add(p, n, UV.reshape(-1, 2), t.reshape(-1))


def _tube(pts, radius, sides=4, v_scale=3.0):
    """폴리라인을 따라가는 가는 관(새끼줄). 단면은 sides 각형, 법선은 바깥."""
    pts = np.asarray(pts, float)
    tan = np.gradient(pts, axis=0)
    tan = tan / np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-9)
    up = np.array([0.0, 1.0, 0.0])
    side = np.cross(tan, up)
    bad = np.linalg.norm(side, axis=1) < 1e-6
    side[bad] = [1.0, 0.0, 0.0]
    side = side / np.linalg.norm(side, axis=1, keepdims=True)
    nrm = np.cross(side, tan)
    seg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    P = np.zeros((len(pts), sides + 1, 3))
    UV = np.zeros((len(pts), sides + 1, 2))
    for k in range(sides + 1):
        a = 2 * math.pi * k / sides + math.pi / 4
        d = np.cos(a)[None] * side + np.sin(a)[None] * nrm
        P[:, k] = pts + radius * d
        UV[:, k, 0] = k / sides * 0.25
        UV[:, k, 1] = seg * v_scale
    ctr = np.repeat(pts[:, None, :], sides + 1, 1).reshape(-1, 3)
    return _grid_mesh(P, UV, outward=lambda c: c - _nearest(ctr, c))


def _nearest(pts, q):
    d = ((q[:, None, :] - pts[None, :, :]) ** 2).sum(-1)
    return pts[d.argmin(1)]


def thatch_roof(rng, rx, rz, ry, base, thick=0.34, k_in=0.7, e=0.7, ropes=True, nu=96, nv=18, tile=1.25):
    """제주 초가 지붕: 낮은 돔(평면은 초타원 rx x rz, 높이 ry) + 두께 thick 의 처마(잘린 이엉 단면)·처마 밑면 +
    새끼줄 격자(집줄: 세로·가로로 엮어 처마 밑에 묶음). 처마 선은 들쭉날쭉(볏짚 끝). 반환 {"thatch", "rope"}.
    처마 밑면의 가장 낮은 고리가 지붕 전체의 최저점이다(house_guard 가 이 고리로 벽을 세운다)."""
    ph = rng.uniform(0, 2 * math.pi, 4)
    th = np.linspace(0.0, 2 * math.pi, nu + 1)
    jag_r = 0.035 * np.sin(th * 23 + ph[0]) + 0.02 * np.sin(th * 57 + ph[1])          # 볏짚 끝 들쭉날쭉
    jag_y = 0.03 * np.sin(th * 17 + ph[2]) + 0.015 * np.sin(th * 41 + ph[3])
    jag_r[-1], jag_y[-1] = jag_r[0], jag_y[0]
    c, s = np.cos(th), np.sin(th)
    ex, ez = np.sign(c) * np.abs(c) ** e, np.sign(s) * np.abs(s) ** e

    def height(r):  # 처마(r=1)에서 base, 꼭대기 base+ry. 위는 넓고 완만한 등성이, 처마 쪽은 약 30도
        return base + ry * (1.0 - np.clip(r, 0, 1) ** 2.3)

    r = np.linspace(0.0, 1.0, nv + 1)[:, None]
    rr = r * (1.0 + jag_r[None] * r ** 8)
    P = np.stack([rr * rx * ex[None], height(r) + jag_y[None] * r ** 8, rr * rz * ez[None]], -1)
    # UV: u = 둘레 길이, v = 비탈 길이 (볏짚 결이 비탈을 따라 흐른다)
    perim = 2 * math.pi * math.sqrt((rx * rx + rz * rz) / 2)
    slope = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P[:, 0], axis=0), axis=1))]
    UV = np.stack(np.broadcast_arrays(th[None] / (2 * math.pi) * perim / tile, (slope[-1] - slope)[:, None] / tile), -1)
    ctr = np.array([0.0, base - 1.0, 0.0])
    top = _grid_mesh(P, UV, outward=lambda q: q - ctr)
    # 처마 단면(볏짚 끝: 결이 세로) + 처마 밑면(안쪽으로 0.9m)
    rim = P[-1]
    outn = np.stack([ex / rx, np.zeros_like(ex), ez / rz], -1)
    outn /= np.linalg.norm(outn, axis=1, keepdims=True)
    low = rim + outn * -0.06 + np.array([0.0, -thick, 0.0])
    band = np.stack([rim, low], 0)
    UVb = np.stack(np.broadcast_arrays(th[None] / (2 * math.pi) * perim / (tile * 0.35), np.array([[0.0], [thick / tile]])), -1)
    edge = _grid_mesh(band, UVb, outward=lambda q: np.c_[q[:, 0], np.zeros(len(q)), q[:, 2]])
    # 밑면 안쪽 고리(k_in 배)는 벽 두께 안에 묻혀야 지붕 속(뒷면)이 보이지 않는다
    inner = np.stack([low[:, 0] * k_in, low[:, 1] + 0.12, low[:, 2] * k_in], -1)
    soffit = np.stack([low, inner], 0)
    UVs = np.stack(np.broadcast_arrays(th[None] / (2 * math.pi) * perim / tile, np.array([[0.0], [0.8 / tile]])), -1)
    under = _grid_mesh(soffit, UVs, outward=lambda q: np.tile([0.0, -1.0, 0.0], (len(q), 1)))
    # 밑면 법선을 바깥으로 50도 눕힌다: 아래만 보면 지면 반사광뿐이라 새까맣게 보인다(실제 처마 밑은 하늘빛을 받는다)
    up_, un_, uuv, uidx = under.arrays()
    tilt = np.c_[up_[:, 0] / rx ** 2, np.zeros(len(up_)), up_[:, 2] / rz ** 2]
    tilt /= np.maximum(np.linalg.norm(tilt, axis=1, keepdims=True), 1e-9)
    under = Mesh().add(up_, normalize(tilt * 0.77 + np.array([0.0, -0.64, 0.0])), uuv, uidx)
    thatch = Mesh().extend(top).extend(edge).extend(under)
    rope = Mesh()
    if ropes:
        def surf_y(x, z):
            rad = ((np.abs(x) / rx) ** (2 / e) + (np.abs(z) / rz) ** (2 / e)) ** (e / 2)
            return height(rad), rad

        def run(xs, zs):
            y, rad = surf_y(xs, zs)
            ok = rad <= 0.985
            if ok.sum() < 3:
                return
            xs, zs, y = xs[ok], zs[ok], y[ok]
            pts = np.stack([xs, y + 0.03, zs], -1)
            # 처마 끝을 넘어 단면을 타고 내려가 처마 밑에 묶인다
            for end in (0, -1):
                q = pts[end].copy()
                d = np.array([q[0] / rx ** 2, 0.0, q[2] / rz ** 2])
                d /= max(np.linalg.norm(d), 1e-9)
                tip = q + d * 0.14 + [0, -0.06, 0]
                drop = tip + d * 0.02 + [0, -thick * 0.85, 0]
                pts = np.vstack([pts, tip, drop]) if end == -1 else np.vstack([drop, tip, pts])
            rope.extend(_tube(pts, 0.022, v_scale=4.0))
        nz = max(4, int(round(2 * rz / 0.62)))
        for zz in np.linspace(-0.82, 0.82, nz) * rz:          # 용마루 방향(긴 줄)
            xs = np.linspace(-rx, rx, 56)
            run(xs, np.full_like(xs, zz + rng.uniform(-0.03, 0.03)))
        nx = max(5, int(round(2 * rx / 0.62)))
        for xx in np.linspace(-0.88, 0.88, nx) * rx:          # 가로 줄
            zs = np.linspace(-rz, rz, 40)
            run(np.full_like(zs, xx + rng.uniform(-0.03, 0.03)), zs)
    return {"thatch": thatch, "rope": rope}


# ---------------------------------------------------------------- 돌담 4m 구간
def wall_segment(rng, length=4.0, height=1.15):
    """제주 돌담(밭담): 현무암 스캔(Poly Haven rock_07, CC0) 돌을 3단으로 쌓는다. 돌은 긴 쪽이 담 방향(X)."""
    if LOW:  # 충돌: 담 한 칸 = 상자 하나
        return {"ph_rock_07": Mesh().extend(box(length, height * 0.9, 0.62, center=(0, height * 0.45, 0)))}
    parts = {"ph_rock_07": Mesh()}
    rows = 3
    for r in range(rows):
        x = -length / 2 + rng.uniform(0, 0.15)
        y0 = 0.0 + r * 0.34
        while x < length / 2 - 0.2:
            w = rng.uniform(0.55, 0.80) * (1.0 - 0.08 * r)
            m = scan("rock_07_lo", height=w * 0.62)
            flip = rng.choice([0.0, 180.0])
            parts["ph_rock_07"].extend(
                m, chain(m_translate(x + w / 2, y0 + 0.03, rng.uniform(-0.06, 0.06)),
                         m_rot_y(90.0 + flip + rng.uniform(-18, 18)), m_rot_z(rng.uniform(-6, 6)),
                         m_scale(rng.uniform(1.0, 1.25), 1.0, rng.uniform(1.0, 1.3))))
            x += w * rng.uniform(0.78, 0.9)
    return parts


# ---------------------------------------------------------------- 섭지코지 백색 등대
def lighthouse(rng):
    parts = {"plaster": Mesh(), "rock": Mesh(), "lamp": Mesh(), "redcap": Mesh(), "wood": Mesh()}
    parts["rock"].extend(prism(2.4, 2.2, 0.8, 8, uv_scale=0.6, phase=math.pi / 8))
    parts["plaster"].extend(prism(1.65, 1.1, 11.5, 8, uv_scale=0.35, y0=0.8, phase=math.pi / 8))
    parts["redcap"].extend(prism(1.75, 1.75, 0.22, 8, uv_scale=1.0, y0=12.3, phase=math.pi / 8))
    for k in range(16):
        a = 2 * math.pi * k / 16
        parts["redcap"].extend(box(0.06, 0.9, 0.06, center=(1.6 * math.cos(a), 12.97, 1.6 * math.sin(a))))
    parts["redcap"].extend(prism(1.62, 1.62, 0.06, 16, y0=13.4, cap_top=False))
    parts["lamp"].extend(prism(0.82, 0.82, 1.55, 8, uv_scale=1.0, y0=12.52, phase=math.pi / 8))
    parts["redcap"].extend(prism(1.0, 0.05, 1.1, 8, uv_scale=1.0, y0=14.07, phase=math.pi / 8))
    parts["redcap"].extend(ellipsoid(0.12, 0.12, 0.12, 6, 8), m_translate(0, 15.25, 0))
    parts["wood"].extend(box(0.9, 1.8, 0.08, center=(0, 1.7, 1.55)))
    return parts


# ---------------------------------------------------------------- 주상절리 군락
def columnar_joints(rng, nx=7, nz=5, r=0.46):
    m = Mesh()
    dx = r * math.sqrt(3)
    for i in range(nx):
        for j in range(nz):
            x = (i - nx / 2) * dx + (dx / 2 if j % 2 else 0)
            z = (j - nz / 2) * r * 1.5
            # 계단형 상단: 앞(+z)으로 갈수록 낮아짐 + 무작위
            h = 6.5 - 0.65 * j + rng.uniform(-0.9, 0.6) - 0.15 * abs(i - nx / 2)
            h = max(h, 0.8)
            rr = r * rng.uniform(0.93, 1.0)
            m.extend(prism(rr, rr * 0.98, h, 6, uv_scale=0.6, y0=-1.5, phase=rng.uniform(-0.08, 0.08)),
                     m_translate(x, 0, z))
    return {"rock": m}


# ---------------------------------------------------------------- 나무류
def _trunk(rng, h, r0, r1, bend=0.0, segs=8):
    prof = [(r0 * 1.35, -0.3), (r0 * 1.2, 0.0)] + [
        (r0 + (r1 - r0) * t, h * t) for t in np.linspace(0.08, 1.0, segs)]
    m = lathe(prof, 9, uv_scale=(1.0, 0.8),
              twist_noise=lambda a, y: 0.06 * math.sin(a * 3 + y * 2.0) + 0.04 * math.sin(a * 7 + y * 5))
    if bend:
        p, n, uv, idx = m.arrays()
        t = np.clip(p[:, 1] / h, 0, None)
        p = p.copy()
        p[:, 0] += bend * t * t
        return Mesh().add(p, n, uv, idx)
    return m


def _branch(h, r, tilt, yaw, y0):
    return (_trunk(None, h, r, r * 0.5, segs=3),
            chain(m_translate(0, y0, 0), m_rot_y(yaw), m_rot_z(tilt)))


def soft_normals(m: Mesh, center, radii=(1.0, 1.0, 1.0), up_bias=0.35):
    """잎 카드용 구형 노멀: 카드 방향과 무관하게 수관 바깥쪽을 향해 부드럽고 일관된 음영.

    YunReal G-버퍼는 양면 머티리얼에서도 뒷면 법선을 뒤집지 않고 정점 법선을 그대로 쓴다
    (shaders/pbr/gbuffer.slang). 그래서 같은 위치에 뒷면 삼각형을 복제하면 z-파이팅만 생긴다.
    대신 카드 앞·뒤 어느 쪽에서 보든 같은 바깥 방향 법선이 쓰이도록 하고, 수관 안쪽(중심에 가까운) 카드는
    하늘 쪽으로 더 기울여 천공광을 받게 해 내부가 검게 뭉개지지 않게 한다.
    """
    p, n, uv, idx = m.arrays()
    d = (p - np.asarray(center)) / np.asarray(radii)
    depth = np.clip(1.0 - np.linalg.norm(d, axis=1), 0.0, 1.0)[:, None]  # 0 = 수관 표면, 1 = 중심
    sn = normalize(normalize(d) + np.array([0.0, up_bias, 0.0]) + depth * np.array([0.0, 1.2, 0.0]))
    return Mesh().add(p, sn, uv, idx)


def _crown(rng, center, radii, count, size, tilt=32.0, inner=0.22, lod1_keep=0.55, lod1_grow=1.5, shell_r=(0.72, 1.0)):
    """수관 잎 카드 (LOD0, LOD1). FoliageField 근경에서 평평한 원판처럼 보이지 않게:
    - 대부분(1 - inner)의 카드는 수관 껍질(반경 shell_r, 기본 0.72~1.0)에 두고 앞면을 바깥으로 돌려(± tilt) 옆으로 선 얇은 카드를 줄인다.
    - 카드마다 면 안에서 무작위로 돌리고(roll) 휘게 해 같은 텍스처 반복과 직선 테두리를 깬다.
    - 안쪽 카드(inner)는 크게 두어 수관 속이 비쳐 보이지 않게 한다.
    - 법선 = 구형(soft_normals) 70% + 바깥을 향한 카드 법선 30%: 덩어리 음영은 유지하고 카드마다 약한 면 변화를 준다.
    LOD1 은 껍질 카드 lod1_keep 만 남겨 lod1_grow 배로 키운다(같은 난수로 만든 LOD0 의 부분집합이라 모양이 같다)."""
    center = np.asarray(center, float)
    radii = np.asarray(radii, float)
    lod0, lod1 = Mesh(), Mesh()
    for _ in range(count):
        d = normalize(rng.normal(size=3))
        is_shell = rng.random() >= inner
        rad = rng.uniform(*shell_r) if is_shell else rng.uniform(0.2, 0.6)
        pos = center + d * radii * rad
        s = size * rng.uniform(0.75, 1.2) * (1.0 if is_shell else 1.3)
        yaw = math.degrees(math.atan2(d[0], d[2])) + rng.uniform(-tilt, tilt)
        pitch = -math.degrees(math.asin(np.clip(d[1], -1, 1))) * 0.7 + rng.uniform(-tilt, tilt)
        roll = rng.uniform(0, 360)
        bend = rng.uniform(-0.22, 0.22) * s
        keep = is_shell and rng.random() < lod1_keep
        for m, sc in ((lod0, 1.0), (lod1, lod1_grow)) if keep else ((lod0, 1.0),):
            m.extend(card(s * sc, s * sc, bend=bend * sc, segs=2),
                     chain(m_translate(*pos), m_rot_y(yaw), m_rot_x(pitch), m_rot_z(roll), m_translate(0, -s * sc / 2, 0)))
    return _crown_normals(lod0, center, radii), _crown_normals(lod1, center, radii)


def _crown_normals(m: Mesh, center, radii, card_weight=0.3):
    if m.empty:
        return m
    p, n, uv, idx = m.arrays()
    sn = soft_normals(m, center, radii).arrays()[1]
    n = normalize(n) * np.sign(np.sum(n * sn, axis=1, keepdims=True) + 1e-9)  # 카드 법선을 바깥 반구로
    return Mesh().add(p, normalize((1 - card_weight) * sn + card_weight * n), uv, idx)


def _tree(bark: Mesh, key, crowns):
    """(LOD0 parts, LOD1 parts). crowns = [(lod0, lod1), ...] 를 잎 재질 하나로 합친다."""
    l0, l1 = Mesh(), Mesh()
    for a, b in crowns:
        l0.extend(a)
        l1.extend(b)
    return {"bark": bark, key: l0}, {"bark": bark, key: l1}


# island_tree_02 잎 아틀라스(ph_citrus_leaf, 1k) 의 잎 8장 (x0, y0, x1, y1) 픽셀. 잎자루가 아래(+v)
CITRUS_LEAVES = [(0, 20, 149, 523), (168, 20, 346, 402), (369, 31, 495, 487), (509, 0, 683, 372), (710, 20, 836, 424),
                 (17, 644, 187, 1024), (222, 590, 364, 1024), (403, 617, 575, 1024)]


def _leaf_quads(rng, center, radii, count, length, shell=(0.55, 1.0), lift=25.0):
    """수관 타원체 안에 잎 한 장 = 알파 사각형 하나(실제 잎 사진). 잎은 바깥·위로 뻗고 면은 바깥을 본다.
    법선은 수관 구형 법선 70% + 잎 면 30% (_crown_normals)."""
    center, radii = np.asarray(center, float), np.asarray(radii, float)
    m = Mesh()
    for _ in range(count):
        d = normalize(rng.normal(size=3) + [0.0, 0.25, 0.0])
        rad = rng.uniform(*shell) ** 0.5
        pos = center + d * radii * rad
        x0, y0, x1, y1 = CITRUS_LEAVES[rng.integers(0, len(CITRUS_LEAVES))]
        L = length * rng.uniform(0.75, 1.2)
        W = L * (x1 - x0) / (y1 - y0)
        yaw = math.degrees(math.atan2(d[0], d[2])) + rng.uniform(-50, 50)
        pitch = -rng.uniform(-10, 75)                     # 잎 끝: 수평~위
        m.extend(card(W, L, u0=x0 / 1024, u1=x1 / 1024, v0=y0 / 1024, v1=y1 / 1024, bend=rng.uniform(-0.2, 0.2) * L, segs=1),
                 chain(m_translate(*pos), m_rot_y(yaw), m_rot_x(90 + pitch), m_rot_z(rng.uniform(-35, 35))))
    return _crown_normals(m, center, radii)


def tangerine_tree(rng):
    """(LOD0, LOD1) parts. 2차: 잎 = island_tree_02 잎 사진(알파 사각형 LOD0 3,500장 / LOD1 600장),
    열매 60개(LOD1 20개) = food_lime_01 껍질 스캔 지도를 귤색으로 옮긴 ph_tangerine_peel.
    수관 타원체(중심 1.75, 반경 1.15/0.85)는 감귤 미니게임 열매 위치 계산과 같다."""
    bark = _trunk(rng, 1.0, 0.09, 0.06)
    for k in range(4):
        b, mm = _branch(1.0, 0.05, rng.uniform(35, 55), k * 90 + rng.uniform(-20, 20), 0.75)
        bark.extend(b, mm)
    center, radii = (0, 1.75, 0), (1.15, 0.85, 1.15)
    seed = int(rng.integers(0, 2 ** 31))
    leaf0 = _leaf_quads(np.random.default_rng(seed), center, radii, 3000, 0.17)
    leaf0.extend(_leaf_quads(np.random.default_rng(seed + 7), center, radii, 500, 0.3, shell=(0.1, 0.5)))   # 속 채움(비침 방지)
    leaf1 = _leaf_quads(np.random.default_rng(seed), center, radii, 360, 0.42, shell=(0.6, 1.0))
    # 열매: 나무에 달린 것은 저폴리 타원체(약 90/40 삼각형)에 껍질 스캔 지도의 주황 부분을 입힌다 (수확용 상호작용 귤만 스캔 메시)
    def fruit(rings, sectors, r):
        p, n, uv, idx = ellipsoid(r, r * 0.85, r, rings, sectors, uv_scale=1.0).arrays()
        return Mesh().add(p, n, np.c_[0.72 + 0.14 * uv[:, 0] / max(uv[:, 0].max(), 1e-6), 0.44 + 0.14 * uv[:, 1] / max(uv[:, 1].max(), 1e-6)], idx)
    fruit_hi, fruit_lo = fruit(6, 9, 0.037), fruit(4, 6, 0.045)
    f0, f1 = Mesh(), Mesh()
    frng = np.random.default_rng(seed + 1)
    for k in range(60):                                    # 12월 제주 귤나무: 바깥·아래쪽에 열매가 많다
        d = normalize(frng.normal(size=3) + [0.0, -0.35, 0.0])
        pos = np.asarray(center) + d * np.asarray(radii) * frng.uniform(0.92, 1.04)
        mm = chain(m_translate(*pos), m_rot_y(frng.uniform(0, 360)), m_rot_x(frng.uniform(-20, 20)))
        f0.extend(fruit_hi, mm)
        if k % 3 == 0:
            f1.extend(fruit_lo, mm)
    return ({"bark": bark, "ph_citrus_leaf": leaf0, "ph_tangerine_peel": f0},
            {"bark": bark, "ph_citrus_leaf": leaf1, "ph_tangerine_peel": f1})


def camellia_tree(rng):
    bark = _trunk(rng, 1.5, 0.11, 0.07, bend=rng.uniform(-0.2, 0.2))
    for k in range(3):
        b, mm = _branch(1.1, 0.06, rng.uniform(30, 50), k * 120 + rng.uniform(-30, 30), 1.2)
        bark.extend(b, mm)
    return _tree(bark, "leaf_camellia", [_crown(rng, (0, 2.6, 0), (1.55, 1.7, 1.55), 190, 0.66, tilt=10.0, lod1_grow=1.35, shell_r=(0.3, 0.56))])


def forest_tree(rng):
    h = rng.uniform(4.0, 5.5)
    bark = _trunk(rng, h, 0.19, 0.08, bend=rng.uniform(-0.6, 0.6))
    crowns = []
    for k in range(4):
        yaw = k * 90 + rng.uniform(-30, 30)
        tilt = rng.uniform(30, 55)
        y0 = h * rng.uniform(0.45, 0.75)
        b, mm = _branch(2.0, 0.08, tilt, yaw, y0)
        bark.extend(b, mm)
        tip = mm @ np.array([0, 2.0, 0, 1.0])
        crowns.append(_crown(rng, tip[:3] + [0, 0.3, 0], (1.3, 0.9, 1.3), 26, 1.05))
    crowns.append(_crown(rng, (0, h + 0.6, 0), (1.6, 1.0, 1.6), 34, 1.1))
    return _tree(bark, "leaf_forest", crowns)


# 2차: 사진 지도 아틀라스 u 구간 (tools/ph_atlas.py 와 같다)
EULALIA_U = {"blades": [(0.0, 0.16), (0.17, 0.32), (0.33, 0.48)], "plumes": [(0.52, 0.75), (0.77, 0.99)]}
PALM_U = {"leaflet": (0.02, 0.48), "rachis": (0.55, 0.95)}


def _strip(length, w0, w1, droop, segs, u0, u1, v_tip=0.0, v_base=1.0, twist=0.0):
    """+Y 로 뻗는 띠(밑동 폭 w0 -> 끝 w1), 끝이 -Z(아래)로 droop 만큼 처진다. v: 밑동 v_base, 끝 v_tip."""
    pts, nrm, uv, idx = [], [], [], []
    for j in range(segs + 1):
        t = j / segs
        w = (w0 + (w1 - w0) * t) / 2
        y, z = length * t, -droop * t * t
        dz = -2 * droop * t / max(length, 1e-6)
        n = normalize(np.array([0.0, -dz, 1.0]))
        for i, x in enumerate((-w, w)):
            tw = twist * t * (1 if i else -1)
            pts.append([x, y, z + tw])
            nrm.append(n)
            uv.append([u0 + (u1 - u0) * i, v_base + (v_tip - v_base) * t])
    for j in range(segs):
        q = j * 2
        idx += [q, q + 1, q + 3, q, q + 3, q + 2]
    return Mesh().add(pts, nrm, uv, idx)


def _frond(rng, length, lift, droop, pairs, leaflet_len, leaflet_w, segs, dead=False):
    """깃꼴 야자 잎 한 장(로컬: 밑동 원점, +X 방향으로 뻗음). 중심축(잎자루) 곡선을 따라 양쪽으로 작은잎이 V 자로 난다.
    작은잎·축 모두 grass_medium_02 잎 사진(PALM_U). dead=True 면 마른 잎(축 구간 색)으로 아래로 늘어진다."""
    m = Mesh()
    n = 14

    def axis(t):
        return np.array([length * t, length * (lift * t - droop * t * t), 0.0])
    ts = np.linspace(0, 1, n + 1)
    pts = np.array([axis(t) for t in ts])
    tan = np.gradient(pts, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True)
    # 잎자루(축): 위를 보는 좁은 띠
    for k in range(n):
        p0, p1 = pts[k], pts[k + 1]
        w = 0.05 * (1 - ts[k]) + 0.012
        side = np.array([0.0, 0.0, w / 2])
        q = [p0 - side, p0 + side, p1 + side * 0.85, p1 - side * 0.85]
        u0, u1 = PALM_U["rachis"]
        m.add(q, [[0, 1, 0]] * 4, [[u0, ts[k]], [u1, ts[k]], [u1, ts[k + 1]], [u0, ts[k + 1]]], [0, 1, 2, 0, 2, 3])
    lu = PALM_U["rachis"] if dead else PALM_U["leaflet"]
    for k in range(pairs):
        t = 0.1 + 0.88 * (k + rng.uniform(-0.3, 0.3)) / pairs
        base = axis(t)
        tg = tan[min(int(t * n), n - 1)]
        L = leaflet_len * (0.35 + 0.65 * math.sin(math.pi * min(t * 1.15, 1.0)) ** 0.7) * rng.uniform(0.85, 1.1)
        for side in (-1, 1):
            # 작은잎 방향: 축에 대해 옆으로(±Z) + 앞으로 35도 + V 자로 위로 들림(마른 잎은 아래로)
            fwd = math.radians(rng.uniform(28, 45))
            vang = math.radians(rng.uniform(-35, -15) if dead else rng.uniform(15, 35))
            d = np.array([0.0, 0.0, side * 1.0]) * math.cos(fwd) + tg * math.sin(fwd)
            d = d * math.cos(vang) + np.array([0.0, 1.0, 0.0]) * math.sin(vang)
            d /= np.linalg.norm(d)
            # 띠 로컬 +Y -> d, 로컬 +Z(처짐 반대) -> 위쪽 성분
            up = np.cross(d, tg)
            up /= max(np.linalg.norm(up), 1e-9)
            if up[1] < 0:
                up = -up
            x = np.cross(d, up)
            x /= max(np.linalg.norm(x), 1e-9)
            R = np.eye(4)
            R[:3, 0], R[:3, 1], R[:3, 2] = x, d, up
            R[:3, 3] = base
            m.extend(_strip(L, leaflet_w, leaflet_w * 0.25, L * rng.uniform(0.12, 0.3), segs, *lu), R)
    return m


def palm_tree(rng):
    """(LOD0, LOD1) parts. 2차: 카나리아야자형 깃꼴 잎(작은잎 하나하나가 실제 잎 사진) + 섬유질 줄기(Poly Haven palm_bark).
    LOD1 은 작은잎 쌍을 줄이고 넓힌다(같은 난수 순서라 잎 방향·길이가 같다)."""
    h = rng.uniform(6.5, 8.5)
    bend = rng.uniform(0.4, 1.3)
    trunk = _trunk(rng, h, 0.27, 0.2, bend=bend, segs=14)
    top = np.array([bend, h, 0.0])
    trunk.extend(ellipsoid(0.36, 0.55, 0.36, 7, 10, uv_scale=1.0), m_translate(bend, h - 0.25, 0))  # 잎자루 밑동 뭉치
    crown0, crown1 = Mesh(), Mesh()
    n = 28
    seeds = rng.integers(0, 2 ** 31, n + 4)
    for k in range(n + 4):
        dead = k >= n
        yaw = (k * 360 / n if not dead else rng.uniform(0, 360)) + rng.uniform(-8, 8)
        L = rng.uniform(2.8, 3.6) * (0.8 if dead else 1.0)
        lift = rng.uniform(-0.9, -0.6) if dead else rng.uniform(0.1, 0.9)
        droop = rng.uniform(0.25, 0.5) if dead else rng.uniform(0.45, 0.85)
        m4 = chain(m_translate(*(top - [0, 0.15, 0])), m_rot_y(yaw))
        for out, pairs, w, segs in ((crown0, 30, 0.11, 2), (crown1, 12, 0.2, 1)):
            if dead and out is crown1:
                continue
            fr = _frond(np.random.default_rng(int(seeds[k])), L, lift, droop, pairs, 0.62, w, segs, dead=dead)
            out.extend(fr, m4)
    ctr = top - [0, 0.6, 0]
    return ({"palm_trunk": trunk, "palm": soft_normals(crown0, ctr, up_bias=0.9)},
            {"palm_trunk": trunk, "palm": soft_normals(crown1, ctr, up_bias=0.9)})


def _blade(height, width, bend, segs, u0=0.02, u1=0.48):
    """억새 잎 한 장: 밑동에서 위로 가늘어지는 띠(끝이 뾰족), 끝이 +Z 로 포물선으로 휜다.
    UV 는 텍스처 왼쪽 절반(잎 띠: v=1 밑동 -> v=0 끝)을 쓴다."""
    pts, nrm, uv, idx = [], [], [], []
    for j in range(segs + 1):
        t = j / segs
        w = width * (1.0 - t ** 1.6) * 0.5 if j < segs else 0.0
        z = bend * t * t
        dz = 2 * bend * t / max(height, 1e-6)
        n = (0.0, -dz, 1.0)
        for i, x in enumerate((-w, w)):
            pts.append([x, height * t, z])
            nrm.append(n)
            uv.append([u0 + (u1 - u0) * i, 1.0 - t])
    for j in range(segs):
        a = j * 2
        idx += [a, a + 1, a + 3, a, a + 3, a + 2]
    return Mesh().add(pts, nrm, uv, idx)


def eulalia_clump(rng, blades=22, plumes=7, lod=0):
    """억새 한 포기 (2차: 사진 아틀라스 ph_eulalia). 잎 띠 = grass_medium_02 실제 잎 3종(u 구간 무작위),
    이삭 = 가는 줄기 띠 + 끝의 깃털 이삭 카드(grass_medium_01 이삭을 은빛으로 보정). LOD1 은 분할만 줄인다."""
    m = Mesh()
    for k in range(blades):
        a = (k + rng.uniform(-0.3, 0.3)) * 2 * math.pi / blades
        r = rng.uniform(0.02, 0.2)
        h = rng.uniform(0.9, 1.45)
        u0, u1 = EULALIA_U["blades"][rng.integers(0, 3)]
        m.extend(_blade(h, rng.uniform(0.05, 0.08), rng.uniform(0.25, 0.7) * h, 4 if lod == 0 else 2, u0=u0, u1=u1),
                 chain(m_translate(r * math.cos(a), -0.05, r * math.sin(a)), m_rot_y(math.degrees(a)),
                       m_rot_x(rng.uniform(5, 28))))
    su0, su1 = EULALIA_U["blades"][1]
    for k in range(plumes):
        a = (k + rng.uniform(-0.3, 0.3)) * 2 * math.pi / plumes
        r = rng.uniform(0.0, 0.16)
        h = rng.uniform(1.25, 1.8)
        lean = rng.uniform(-3, 12)
        bend = rng.uniform(0.05, 0.2)
        ph = rng.uniform(0.38, 0.55)                       # 이삭 길이
        mm = chain(m_translate(r * math.cos(a), -0.05, r * math.sin(a)), m_rot_y(math.degrees(a) + rng.uniform(-40, 40)), m_rot_x(lean))
        # 줄기(가는 마른 잎 띠, 이삭 밑까지)
        m.extend(card(0.012, h - ph * 0.8, u0=su0 + 0.05, u1=su1 - 0.05, bend=bend * 0.5, segs=2 if lod == 0 else 1), mm)
        pu0, pu1 = EULALIA_U["plumes"][rng.integers(0, 2)]
        top = chain(mm, m_translate(0, h - ph * 0.85, bend * 0.5), m_rot_x(rng.uniform(-10, 25)))
        for yaw in ((0.0, 90.0) if lod == 0 else (0.0,)):   # 십자 카드 (LOD1 은 한 장)
            m.extend(card(0.2, ph, u0=pu0, u1=pu1, bend=rng.uniform(0.02, 0.1), segs=2 if lod == 0 else 1),
                     chain(top, m_rot_y(yaw + rng.uniform(-15, 15))))
    return {"eulalia": soft_normals(m, (0, -0.6, 0), up_bias=0.6)}


# grass_medium_01 아틀라스의 포기 사진(카드용) 영역: (u0, v0, u1, v1) — 1k 좌표 / 1024 (ph_atlas 그대로)
GRASS_CARDS = [(200 / 1024, 770 / 1024, 500 / 1024, 902 / 1024), (600 / 1024, 776 / 1024, 830 / 1024, 884 / 1024),
               (20 / 1024, 900 / 1024, 200 / 1024, 1010 / 1024), (262 / 1024, 900 / 1024, 500 / 1024, 1012 / 1024),
               (590 / 1024, 900 / 1024, 800 / 1024, 1012 / 1024)]
GRASS_PIECES = ["grass_medium_01_tall_a_LOD0", "grass_medium_01_tall_b_LOD0", "grass_medium_01_tall_c_LOD0",
                "grass_medium_01_small_b_LOD0", "grass_medium_01_mid_c_LOD0"]


def grass_tuft(rng, n=5, lod=0):
    """잔디 포기 (2차: Poly Haven grass_medium_01 스캔). LOD0 = 스캔 풀 조각 3개를 0.35m 안에 모아 1.6배,
    LOD1 = 같은 아틀라스의 포기 사진 카드 3장(60도 간격 십자)."""
    if lod == 0:
        m = Mesh()
        names = list(rng.choice(GRASS_PIECES, 3, replace=False))
        for k, name in enumerate(names):
            piece = scan("grass_medium_01", key=name)
            a = rng.uniform(0, 2 * math.pi)
            r = 0.0 if k == 0 else rng.uniform(0.12, 0.22)
            m.extend(piece, chain(m_translate(r * math.cos(a), -0.02, r * math.sin(a)), m_rot_y(rng.uniform(0, 360)),
                                  m_scale(rng.uniform(1.45, 1.8))))
        return {"grass": soft_normals(m, (0, -0.4, 0), up_bias=0.9)}
    m = Mesh()
    for k in range(3):
        u0, v0, u1, v1 = GRASS_CARDS[(k * 2 + int(rng.integers(0, 5))) % 5]
        w = 0.62
        hgt = w * (v1 - v0) / (u1 - u0) * 1.15
        m.extend(card(w, hgt, u0=u0, u1=u1, v0=v0, v1=v1, segs=1), chain(m_translate(0, -0.03, 0), m_rot_y(k * 60 + rng.uniform(-10, 10))))
    return {"grass": soft_normals(m, (0, -0.5, 0), up_bias=0.8)}


def coastal_rock(rng, variant=0):
    """해안·들판 바위: 스캔 rock_07(현무암색)과 rock_moss_set_01(이끼 낀 큰 돌, 어둡게 틴트), 모두 CC0. 인스턴스마다 0.5~2.6배."""
    sfx = "lo" if LOW else "mid"
    if variant == 0:
        return {"ph_rock_07": scan("rock_07_" + sfx, height=1.0)}
    key = "rock_moss_set_01_rock0%d" % (3 if variant == 1 else 4)
    return {"ph_rock_moss_set_01": scan("rock_moss_" + sfx, key=key, width=2.0)}


# ---------------------------------------------------------------- 구조물
def pier(length=46.0, width=3.0):
    """협재 목재 부두: 로컬 원점 = 해변 쪽 끝 데크 상면, -Z 방향으로 뻗음."""
    m = Mesh()
    n = int(length / 0.5)
    for k in range(n):
        z = -k * 0.5 - 0.25
        m.extend(box(width, 0.08, 0.46, uv_scale=1.0, center=(0, -0.04, z)))
    for z in np.arange(-0.4, -length, -3.0):
        for x in (-width / 2 + 0.1, width / 2 - 0.1):
            m.extend(prism(0.12, 0.12, 3.6, 8, uv_scale=1.0, y0=-3.4), m_translate(x, 0, z))
            m.extend(box(0.08, 0.95, 0.08, center=(x, 0.48, z)))
    for x in (-width / 2 + 0.1, width / 2 - 0.1):
        m.extend(box(0.08, 0.08, length, center=(x, 0.95, -length / 2)))
    return {"wood": m}


def view_deck(size=6.0):
    """전망 데크. 경사면에서는 최고점 기준으로 놓이므로 기둥을 아래로 9m 연장해 낮은 쪽 지면까지 받친다
    (지형 아래로 들어간 부분은 보이지 않는다)."""
    m = Mesh()
    m.extend(box(size, 0.15, size, center=(0, 0.9, 0)))
    for x in (-size / 2 + 0.2, size / 2 - 0.2):
        for z in (-size / 2 + 0.2, size / 2 - 0.2):
            m.extend(box(0.22, 10.0, 0.22, center=(x, -4.0, z)))
            m.extend(box(0.08, 1.0, 0.08, center=(x, 1.45, z)))
    # 중간 기둥 + X 브레이싱 (높은 기둥이 허전하지 않게)
    for x in (-size / 2 + 0.2, size / 2 - 0.2):
        m.extend(box(0.2, 10.0, 0.2, center=(x, -4.0, 0)))
        for d in (-1, 1):
            m.extend(box(0.07, 0.12, size * 1.2), chain(m_translate(x, -0.9, 0), m_rot_x(d * 28.0)))
    for s in (-1, 1):
        m.extend(box(size, 0.07, 0.07, center=(0, 1.9, s * (size / 2 - 0.2))))
        m.extend(box(0.07, 0.07, size, center=(s * (size / 2 - 0.2), 1.9, 0)))
    return {"wood": m}


def beacon_base(rng):
    """봉수대 석단: 원통형 돌 쌓기 + 상단 화구."""
    parts = {"rock": Mesh(), "ember": Mesh()}
    parts["rock"].extend(prism(1.9, 1.5, 2.1, 14, uv_scale=0.6))
    for k in range(14):
        a = 2 * math.pi * k / 14
        parts["rock"].extend(stone(rng, 0.32, 0.22, 0.28, 0.2),
                               m_translate(1.4 * math.cos(a), 2.18, 1.4 * math.sin(a)))
    parts["ember"].extend(prism(1.05, 1.05, 0.05, 14, y0=2.1))
    return parts


def wish_altar(rng):
    parts = {"rock": Mesh()}
    # 현무암 받침: 아래로 2m 연장해 경사면 낮은 쪽에서도 지면에 닿는다
    parts["rock"].extend(box(2.5, 2.0, 2.5, uv_scale=0.6, center=(0, -1.0, 0)))
    parts["rock"].extend(box(2.4, 0.7, 2.4, uv_scale=0.6, center=(0, 0.35, 0)))
    parts["rock"].extend(box(1.6, 0.12, 1.6, uv_scale=0.6, center=(0, 0.76, 0)))
    for k in range(10):
        a = 2 * math.pi * k / 10
        parts["rock"].extend(stone(rng, 0.3, 0.2, 0.25), m_translate(1.6 * math.cos(a), 0.1, 1.6 * math.sin(a)))
    return parts


def bangsatap(rng, h=2.4):
    """방사탑: 원뿔형 돌탑."""
    m = Mesh()
    y = 0.0
    r = 1.1
    while r > 0.15:
        n = max(1, int(2 * math.pi * r / 0.42))
        for k in range(n):
            a = 2 * math.pi * k / n + rng.uniform(-0.1, 0.1)
            m.extend(stone(rng, 0.24, 0.17, 0.2, 0.22, rings=5, sectors=7),
                     chain(m_translate(r * math.cos(a), y + 0.15, r * math.sin(a)), m_rot_y(rng.uniform(0, 360))))
        y += 0.27
        r -= 1.1 * 0.27 / h * 1.05
    m.extend(stone(rng, 0.2, 0.35, 0.2, 0.15), m_translate(0, y + 0.3, 0))
    return {"rock": m}


def olle_sign(rng):
    parts = {"wood": Mesh(), "ribbon": Mesh()}
    parts["wood"].extend(box(0.14, 1.5, 0.14, center=(0, 0.75, 0)))
    parts["wood"].extend(box(0.9, 0.22, 0.05, center=(0.32, 1.25, 0.09)))
    for k, x in enumerate((-0.02, 0.05)):
        rib = card(0.05, 0.55, u0=0.5 * k, u1=0.5 * k + 0.5, segs=2)
        parts["ribbon"].extend(rib, chain(m_translate(0.08 + x, 1.45, 0.08), m_rot_z(180), m_rot_y(rng.uniform(-20, 20))))
    return parts


def stone_lantern(rng):
    parts = {"rock": Mesh(), "window": Mesh()}
    b = parts["rock"]
    b.extend(box(0.7, 0.25, 0.7, uv_scale=0.8, center=(0, 0.12, 0)))
    b.extend(prism(0.16, 0.14, 0.75, 8, uv_scale=0.8, y0=0.25))
    b.extend(box(0.55, 0.1, 0.55, uv_scale=0.8, center=(0, 1.05, 0)))
    for sx in (-1, 1):
        b.extend(box(0.08, 0.42, 0.55, center=(0.235 * sx, 1.31, 0)))
    b.extend(prism(0.5, 0.05, 0.38, 4, uv_scale=0.8, y0=1.52, phase=math.pi / 4))
    parts["window"].extend(box(0.4, 0.38, 0.42, center=(0, 1.31, 0)))
    return parts


# ---------------------------------------------------------------- 개별 인터랙티브 메시
def tangerine_fruit(rng):
    """실제 크기 감귤(지름 약 6.5cm, 살짝 납작) + 꼭지 잎. 2차: 껍질 = Poly Haven food_lime_01 스캔(색만 귤색, ph_tangerine_peel)."""
    fruit = Mesh().extend(scan("lime", width=0.068), m_scale(1.0, 0.82, 1.0))
    leaf = card(0.035, 0.06, bend=0.015, segs=2)
    stem = prism(0.004, 0.003, 0.02, 5, y0=0.054)
    return {"peel": fruit,
            "leaf": Mesh().extend(leaf, chain(m_translate(0.0, 0.06, 0.0), m_rot_x(-65))).extend(stem)}


def basalt_stone(rng):
    return {"rock": ellipsoid(0.42, 0.17, 0.36, 9, 14, uv_scale=1.2, deform=_lumpy(rng, 0.08, 3.0))}


def haenyeo_pearl(rng):
    """반쯤 열린 진주조개 + 발광 진주."""
    def shell(U, V, upper):
        th = (U - 0.5) * math.pi * 0.95
        r = V * 0.16
        ribs = 1 + 0.06 * np.abs(np.sin(U * 30))
        x = r * np.sin(th) * ribs
        z = r * np.cos(th) * ribs - 0.05
        y = (0.05 * (1 - (V) ** 2) * np.cos(th)) * (1 if upper else -0.6) + 0.02
        return np.stack([x, y, z], -1)
    lo = grid_surface(lambda U, V: shell(U, V, False), 16, 6, uv_scale=(0.5, 1.0))
    up = grid_surface(lambda U, V: shell(U, V, True), 16, 6, uv_scale=(0.5, 1.0))
    p, n, uv, idx = lo.arrays()
    uv[:, 0] += 0.5
    shells = Mesh().add(p, n, uv, idx)
    shells.extend(up, chain(m_translate(0, 0.03, -0.05), m_rot_x(-38), m_translate(0, 0, 0.05)))
    pearl = ellipsoid(0.045, 0.045, 0.045, 10, 14, uv_scale=0.4)
    return {"shell": shells, "pearl": Mesh().extend(pearl, m_translate(0, 0.07, 0.02))}


def haenyeo_conch(rng):
    """황금 소라. 2차: Poly Haven lambis_shell 스캔(CC0, 1,400 삼각형), 길이 0.2m (씬에서 1.6배)."""
    return {"conch": scan("lambis_shell", width=0.2)}


def beacon_flame(rng):
    """HDR 불꽃: 교차 테이퍼 원뿔 3겹."""
    m = Mesh()
    core = Mesh()
    for k in range(3):
        prof = [(0.0, 0.0), (0.55 - 0.12 * k, 0.15), (0.45 - 0.1 * k, 0.6), (0.25 - 0.05 * k, 1.3 - 0.2 * k),
                (0.0, 2.0 - 0.45 * k)]
        cone = lathe(prof, 10, twist_noise=lambda a, y: 0.15 * math.sin(a * 3 + y * 4))
        (core if k == 2 else m).extend(cone, m_rot_y(k * 37))
    return {"flame": m, "flame_core": core}


def harvest_basket(rng):
    """감귤 수확 바구니. 2차: Poly Haven wicker_basket_02 몸통 스캔(뚜껑 제외). 폭 0.86m, 높이 0.46m 로 맞춘다
    (minigame_tangerine.ts slotOffset: 반경 0.2·높이 0.16~0.3 에 귤이 쌓인다)."""
    m = scan("wicker_basket", key="wicker_basket_02_base")
    p = m.arrays()[0]
    sx = 0.86 / (p[:, 0].max() - p[:, 0].min())
    sy = 0.46 / (p[:, 1].max() - p[:, 1].min())
    return {"weave": Mesh().extend(m, m_scale(sx, sy, sx))}


def tewak_buoy(rng):
    """테왁(주황 부표) + 망사리(그물 자루)."""
    return {"tewak": ellipsoid(0.26, 0.21, 0.26, 12, 16, uv_scale=1.0),
            "weave": Mesh().extend(ellipsoid(0.24, 0.32, 0.24, 8, 12, uv_scale=2.0,
                                             deform=lambda x, y, z: 0.05 * np.sin(y * 9)),
                                   m_translate(0, -0.42, 0))}


def lighthouse_beam(rng):
    """양방향 회전 광선 (반투명 발광 원뿔, 로컬 ±X)."""
    m = Mesh()
    for s in (1, -1):
        prof = [(0.0, 0.0), (0.35, 0.6), (1.6, 12.0), (3.2, 34.0), (0.0, 34.01)]
        m.extend(lathe(prof, 16), m_rot_z(-90 * s))
    return {"beam": m}


def seagull(rng):
    m = {"gull_white": Mesh(), "gull_gray": Mesh(), "gull_beak": Mesh()}
    m["gull_white"].extend(ellipsoid(0.09, 0.08, 0.26, 8, 10))
    m["gull_white"].extend(ellipsoid(0.07, 0.07, 0.08, 6, 8), m_translate(0, 0.05, 0.24))
    m["gull_beak"].extend(prism(0.02, 0.0, 0.08, 6), chain(m_translate(0, 0.05, 0.31), m_rot_x(90)))
    for s in (-1, 1):
        wing = Mesh().add([[0, 0, 0.08], [0.55 * s, 0.05, 0.02], [0.95 * s, 0.0, -0.12], [0.5 * s, 0.03, -0.12],
                           [0, 0, -0.08]], [[0, 1, 0]] * 5,
                          [[0, 0], [0.5, 0.2], [1, 0.4], [0.5, 0.6], [0, 0.5]],
                          [0, 1, 4, 1, 3, 4, 1, 2, 3][::s])  # 좌우 대칭(s=-1)은 와인딩도 뒤집는다
        m["gull_white"].extend(wing, m_translate(0, 0.03, 0))
        tip = Mesh().add([[0.75 * s, 0.01, -0.06], [0.98 * s, 0.0, -0.13], [0.72 * s, 0.01, -0.13]],
                         [[0, 1, 0]] * 3, [[0, 0], [1, 0], [0, 1]], [0, 1, 2][::s])
        m["gull_gray"].extend(tip, m_translate(0, 0.035, 0))
    m["gull_gray"].extend(ellipsoid(0.07, 0.03, 0.12, 6, 8), m_translate(0, 0.0, -0.3))
    return m


def tewoo_boat(rng):
    """테우(통나무 뗏목) + 작은 돛대. 2차: 통나무 = Poly Haven dead_tree_trunk_02 스캔(풍화된 통나무, CC0)을 6m 로 늘여 9개."""
    parts = {"wood": Mesh(), "ph_driftwood": Mesh()}
    log = scan("driftwood", height=None, width=None)
    p = log.arrays()[0]
    ln, dia = p[:, 0].max() - p[:, 0].min(), 0.6  # 통나무 줄기 지름(잔가지 그루터기 제외) 약 0.6m
    for k in range(9):
        x = (k - 4) * 0.36
        L = 6.2 - abs(k - 4) * 0.25
        parts["ph_driftwood"].extend(log, chain(m_translate(x, 0.02, 0.0), m_rot_y(90.0 + rng.choice([0.0, 180.0])),
                                                m_rot_x(rng.uniform(-4, 4)), m_scale(L / ln, 0.34 / dia, 0.34 / dia)))
    for z in (-2.2, 0.0, 2.2):
        parts["wood"].extend(box(3.6, 0.12, 0.18, center=(0, 0.38, z)))
    parts["wood"].extend(prism(0.07, 0.05, 3.2, 8, y0=0.4), m_translate(0, 0, 0.8))
    parts["wood"].extend(box(1.4, 0.06, 0.06, center=(0, 3.0, 0.8)))
    parts["wood"].extend(box(0.8, 0.4, 0.5, center=(0.6, 0.62, -1.6)))
    return parts


def driftwood(rng):
    """해변 유목: dead_tree_trunk_02 스캔 그대로(4m 통나무, 1,600 삼각형). 배치에서 0.4~0.8배."""
    return {"ph_driftwood": scan("driftwood", height=None)}


def beach_shell(rng):
    """해변 조개껍데기 무더기: lambis_shell 스캔 3개(작게)."""
    m = Mesh()
    for k in range(3):
        a = rng.uniform(0, 2 * math.pi)
        m.extend(scan("lambis_shell", width=0.2), chain(m_translate(0.25 * math.cos(a) * (k > 0), 0.0, 0.25 * math.sin(a) * (k > 0)),
                                                         m_rot_y(rng.uniform(0, 360)), m_rot_z(rng.choice([0.0, 180.0]) * (k == 2)),
                                                         m_scale(rng.uniform(0.6, 1.0))))
    return {"ph_lambis_shell": m}


def viewfinder_frame(rng, hw=0.50, hh=0.28, arm=0.07, t=0.0045):
    """DSLR 뷰파인더 코너 브래킷 + 중앙 초점 십자 (로컬 -Z 방향 0.6m 거리 배치용, 원점 기준)."""
    m = Mesh()
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.extend(box(arm, t, t, center=(sx * (hw - arm / 2), sy * hh, 0)))
            m.extend(box(t, arm, t, center=(sx * hw, sy * (hh - arm / 2), 0)))
    m.extend(box(0.03, t * 0.7, t, center=(0, 0, 0)))
    m.extend(box(t * 0.7, 0.03, t, center=(0, 0, 0)))
    for sx in (-1, 1):  # 초점 영역 괄호
        m.extend(box(t * 0.7, 0.05, t, center=(sx * 0.09, 0, 0)))
    return {"hud": m}


# ---------------------------------------------------------------- 진입 가능한 초가 (HUT)
# 로컬 원점 = 바닥 중심(바닥 윗면 y=HUT_FLOOR), +Z 정면(문), +X 오른쪽. 바깥 폭 W x 깊이 D.
HUT_W, HUT_D, HUT_T, HUT_H = 7.2, 4.6, 0.42, 2.4      # 벽 두께·높이
HUT_FLOOR = 0.06
HUT_DOOR_W = 1.5                                       # 문 폭(양쪽 문짝을 밖으로 열어 둔다)
HUT_WINDOWS = {"front": [(-2.8, -1.9), (1.9, 2.8)], "back": [(1.9, 2.8)], "left": [(-0.6, 0.6)]}  # 창 (좌우/앞뒤 구간, y 0.9~1.7)


def _wall_boxes(length, height, thick, openings):
    """x ∈ [-length/2, length/2] 벽을 열린 곳(x0, x1, y0, y1)을 비워 직육면체 목록 [(x0,x1,y0,y1)] 으로 쪼갠다."""
    xs = sorted({-length / 2, length / 2, *[v for o in openings for v in (o[0], o[1])]})
    out = []
    for a, b in zip(xs[:-1], xs[1:]):
        if b - a < 1e-6:
            continue
        mid = (a + b) / 2
        op = [o for o in openings if o[0] <= mid <= o[1]]
        if not op:
            out.append((a, b, 0.0, height))
        else:
            y0, y1 = op[0][2], op[0][3]
            if y0 > 0:
                out.append((a, b, 0.0, y0))
            if y1 < height:
                out.append((a, b, y1, height))
    return out


def hut_walls():
    """벽 직육면체 [(cx,cy,cz,hx,hy,hz)] (로컬 좌표, 안쪽 회반죽 층 제외). 렌더·충돌·음향 박스가 같은 값을 쓴다."""
    W, D, T, H = HUT_W, HUT_D, HUT_T, HUT_H
    out = []
    door = (-HUT_DOOR_W / 2, HUT_DOOR_W / 2, 0.0, 1.95)
    spans = {
        "front": ([door] + [(a, b, 0.85, 1.65) for a, b in HUT_WINDOWS["front"]], W),
        "back": ([(a, b, 0.9, 1.7) for a, b in HUT_WINDOWS["back"]], W),
    }
    for name, zc in (("front", D / 2 - T / 2), ("back", -D / 2 + T / 2)):
        ops, L_ = spans[name]
        for a, b, y0, y1 in _wall_boxes(L_, H, T, ops):
            out.append(((a + b) / 2, (y0 + y1) / 2, zc, (b - a) / 2, (y1 - y0) / 2, T / 2))
    side_len = D - 2 * T
    for name, xc in (("left", -W / 2 + T / 2), ("right", W / 2 - T / 2)):
        ops = [(a, b, 0.9, 1.7) for a, b in HUT_WINDOWS.get(name, [])]
        for a, b, y0, y1 in _wall_boxes(side_len, H, T, ops):
            out.append((xc, (y0 + y1) / 2, (a + b) / 2, T / 2, (y1 - y0) / 2, (b - a) / 2))
    return out


def enterable_hut(rng):
    parts = {k: Mesh() for k in ("basalt", "plaster", "wood", "thatch", "window", "ph_ceramic_pot", "ph_planter_pot_clay", "weave")}
    W, D, T, H = HUT_W, HUT_D, HUT_T, HUT_H
    F = HUT_FLOOR
    B = lambda k, sx, sy, sz, c, uv=0.6: parts[k].extend(box(sx, sy, sz, uv_scale=uv, center=c))
    # 기단(바깥으로 0.35m) + 마루 바닥. 윗면은 바닥(F)과 같아 문턱이 없다
    B("basalt", W + 0.7, 0.55, D + 0.7, (0, F - 0.275, 0), 0.5)
    B("wood", W - 2 * T, 0.02, D - 2 * T, (0, F + 0.01, 0), 0.9)
    # 벽: 바깥 현무암 + 안쪽 회반죽 얇은 층(안쪽 면에서 0.04 두께)
    for cx, cy, cz, hx, hy, hz in hut_walls():
        B("basalt", 2 * hx, 2 * hy, 2 * hz, (cx, cy + F, cz))
        # 안쪽 회반죽: 벽이 앞뒤(z)로 놓이면 ±z 안쪽, 옆(x)이면 ±x 안쪽
        if hx > hz:                                    # 앞뒤 벽
            s = -1.0 if cz > 0 else 1.0
            B("plaster", 2 * hx, 2 * hy, 0.04, (cx, cy + F, cz + s * (hz + 0.02)), 0.9)
        else:
            s = -1.0 if cx > 0 else 1.0
            B("plaster", 0.04, 2 * hy, 2 * hz, (cx + s * (hx + 0.02), cy + F, cz), 0.9)
    # 문틀(문 위 인방 + 양 기둥) + 활짝 열린 두 문짝(밖으로 90도)
    zf = D / 2 - T / 2
    dw = HUT_DOOR_W
    B("wood", 0.14, 1.97, 0.2, (-dw / 2 - 0.07, 0.985 + F, zf), 1.0)
    B("wood", 0.14, 1.97, 0.2, (dw / 2 + 0.07, 0.985 + F, zf), 1.0)
    B("wood", dw + 0.28, 0.14, 0.2, (0, 2.02 + F, zf), 1.0)
    for sx in (-1, 1):                                  # 경첩은 문틀 바깥쪽, 문짝은 정면 바깥으로 열려 벽과 직각
        B("wood", 0.07, 1.9, dw / 2 - 0.04, (sx * (dw / 2 + 0.1), 0.95 + F, D / 2 + 0.05 + (dw / 2 - 0.04) / 2), 1.0)
    # 창살(창 구멍마다 세로살 3개 + 가로살 2개 + 틀)
    def lattice(cx, cz, wide, y0, y1, along_x):
        for t in np.linspace(-wide / 2, wide / 2, 4):
            B("wood", 0.04, y1 - y0, 0.04, (cx + (t if along_x else 0), (y0 + y1) / 2 + F, cz + (0 if along_x else t)), 1.0)
        for y in (y0 + 0.02, (y0 + y1) / 2, y1 - 0.02):
            B("wood", wide + 0.1 if along_x else 0.05, 0.05, 0.05 if along_x else wide + 0.1, (cx, y + F, cz), 1.0)
    for a, b in HUT_WINDOWS["front"]:
        lattice((a + b) / 2, D / 2 - 0.1, b - a, 0.85, 1.65, True)
    for a, b in HUT_WINDOWS["back"]:
        lattice((a + b) / 2, -D / 2 + 0.1, b - a, 0.9, 1.7, True)
    for a, b in HUT_WINDOWS["left"]:
        lattice(-W / 2 + 0.1, (a + b) / 2, b - a, 0.9, 1.7, False)
    # 툇마루 (정면 앞 마루, 문 앞은 비운다)
    B("wood", W - 1.0, 0.04, 0.8, (0, F + 0.02, D / 2 + 0.45), 1.0)   # 캡슐(발밑 0.25m)이 걸리지 않게 낮게
    # 천장 널 + 들보
    B("wood", W - 2 * T, 0.06, D - 2 * T, (0, H - 0.03 + F, 0), 0.9)
    for z in (-1.4, -0.4, 0.6, 1.5):
        B("wood", W - 2 * T, 0.2, 0.18, (0, H - 0.16 + F, z), 1.0)
    # 칸막이(오른쪽 온돌방): x=1.4, z ∈ [-D/2+T, 0.4], 회반죽 + 목재 기둥
    pl, pr = -D / 2 + T, 0.4
    B("plaster", 0.12, H - 0.1, pr - pl, (1.4, (H - 0.1) / 2 + F, (pl + pr) / 2), 0.9)
    B("wood", 0.2, H - 0.1, 0.2, (1.4, (H - 0.1) / 2 + F, pr), 1.0)
    # 온돌방 바닥(낮은 단 0.18) + 돗자리 + 이불장 + 소반
    B("wood", W / 2 - T - 1.4, 0.18, D - 2 * T, ((W / 2 - T + 1.4) / 2, F + 0.09, 0), 0.9)
    B("weave", 1.6, 0.012, 2.0, (2.35, F + 0.186, 0.0), 0.8)
    B("wood", 0.9, 0.95, 0.6, (3.0, F + 0.18 + 0.475, -1.65), 1.0)          # 이불장
    B("wood", 0.7, 0.04, 0.45, (2.2, F + 0.18 + 0.30, -0.6), 1.0)           # 소반 상판
    for sx in (-0.3, 0.3):
        for sz in (-0.18, 0.18):
            B("wood", 0.05, 0.28, 0.05, (2.2 + sx, F + 0.18 + 0.14, -0.6 + sz), 1.0)
    B("weave", 0.45, 0.06, 0.45, (2.25, F + 0.18 + 0.03, 0.15), 0.8)       # 방석
    # 부뚜막(왼쪽 안쪽 모서리) + 가마솥 + 장작
    B("basalt", 1.6, 0.85, 1.1, (-2.2, F + 0.425, -1.55), 0.6)
    parts["basalt"].extend(prism(0.38, 0.30, 0.3, 14, cap_top=True, y0=0.0), m_translate(-2.2, F + 0.85, -1.55))
    parts["basalt"].extend(prism(0.4, 0.4, 0.04, 14, cap_top=True, y0=0.0), m_translate(-2.2, F + 1.15, -1.55))
    for i in range(5):
        B("wood", 0.9, 0.09, 0.09, (-2.45 + 0.02 * i, F + 0.05 + 0.1 * (i // 2), -0.65 - 0.0 * i), 1.0)
    # 선반 + 항아리(옹기)
    B("wood", 2.3, 0.05, 0.3, (-0.2, F + 1.35, -D / 2 + T + 0.2), 1.0)
    B("wood", 0.05, 0.4, 0.28, (-1.25, F + 1.15, -D / 2 + T + 0.2), 1.0)
    B("wood", 0.05, 0.4, 0.28, (0.85, F + 1.15, -D / 2 + T + 0.2), 1.0)
    # 옹기: 스캔 도자기(Poly Haven ceramic_pot / planter_pot_clay, CC0). 큰 항아리 3개는 바닥, 작은 것 3개는 선반
    for k, x in enumerate((-1.1, -0.45, 0.2)):
        parts["ph_ceramic_pot"].extend(scan("ceramic_pot", height=0.62 + 0.06 * (k % 2)),
                                       chain(m_translate(x, F, -D / 2 + T + 0.5), m_rot_y(40 * k)))
    for k, x in enumerate((-0.9, -0.2, 0.5)):
        parts["ph_planter_pot_clay"].extend(scan("planter_pot_clay", height=0.26), chain(m_translate(x, F + 1.375, -D / 2 + T + 0.2), m_rot_y(70 * k)))
    # 들보에 매단 호롱(발광) + 걸이
    B("wood", 0.02, 0.35, 0.02, (-0.2, H - 0.2 + F - 0.0, 0.5), 1.0)
    parts["window"].extend(ellipsoid(0.1, 0.13, 0.1, rings=6, sectors=10), m_translate(-0.2, F + 1.88, 0.5))
    # 짚 다발(문 옆 바깥)
    for i in range(3):
        parts["thatch"].extend(prism(0.14, 0.1, 0.9, 8, cap_top=True), chain(m_translate(-3.0 + 0.3 * i, 0.6, D / 2 + 0.9), m_rot_z(8 * i - 8)))
    # 초가지붕: 처마가 벽 밖 0.85m, 두께 0.36m 이엉 + 새끼줄 격자 (2차). 처마 밑면은 벽 윗면 근처
    roof = thatch_roof(rng, W / 2 + 0.85, D / 2 + 0.85, 1.5, H + F + 0.22, thick=0.36, k_in=0.72)
    parts["thatch"].extend(roof["thatch"])
    parts["rope"] = roof["rope"]
    return parts
