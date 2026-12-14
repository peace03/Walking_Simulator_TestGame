"""제주 소품 절차적 지오메트리. 각 함수는 {머티리얼키: Mesh} 를 돌려준다 (로컬 원점 = 바닥 중심, +Z 정면)."""
from __future__ import annotations

import math

import numpy as np

from jeju_gltf import (Mesh, box, card, chain, ellipsoid, lathe, m_rot_x, m_rot_y, m_rot_z, m_scale,
                       m_translate, prism, grid_surface, normalize)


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
    parts = {"basalt": Mesh().extend(body)}
    b = parts["basalt"]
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
    # 초가지붕: 둥근 빵 모양 (상반구 타원체, 처마가 벽 밖으로)
    rx, ry, rz = w / 2 + 0.75, 1.55, d / 2 + 0.75

    def roof(U, V):
        th = U * 2 * math.pi
        ph = V * math.pi / 2
        x = np.cos(ph) * np.cos(th)
        z = np.cos(ph) * np.sin(th)
        y = np.sin(ph)
        sq = lambda c: np.sign(c) * np.abs(c) ** 0.75  # 각진 타원(초가 지붕 윤곽)
        return np.stack([sq(x) * rx, 1.85 + y * ry - 0.25 * (1 - y), sq(z) * rz], -1)

    r = grid_surface(roof, 40, 10, uv_scale=(2 * (rx + rz) * 1.0, ry * 2.0), closed_u=True)
    p, n, uv, idx = r.arrays()
    s = np.sign(np.sum(n * (p - [0, 1.0, 0]), axis=1))
    n = n * np.where(s == 0, 1, s)[:, None]
    parts["thatch"].add(p, normalize(n), uv, idx)
    return parts


# ---------------------------------------------------------------- 돌담 4m 구간
def wall_segment(rng, length=4.0, height=1.15):
    m = Mesh()
    rows = 3
    for r in range(rows):
        x = -length / 2 + rng.uniform(0, 0.2)
        y = 0.22 + r * (height / rows)
        while x < length / 2 - 0.15:
            sx = rng.uniform(0.22, 0.34)
            sy = rng.uniform(0.17, 0.24) * (1.0 - 0.12 * r)
            sz = rng.uniform(0.20, 0.27)
            m.extend(stone(rng, sx, sy, sz, 0.22, rings=5, sectors=7),
                     chain(m_translate(x + sx, y + rng.uniform(-0.04, 0.04), rng.uniform(-0.06, 0.06)),
                           m_rot_y(rng.uniform(-25, 25)), m_rot_z(rng.uniform(-15, 15))))
            x += sx * 2 * rng.uniform(0.86, 1.0)
    return {"basalt": m}


# ---------------------------------------------------------------- 섭지코지 백색 등대
def lighthouse(rng):
    parts = {"plaster": Mesh(), "basalt": Mesh(), "lamp": Mesh(), "redcap": Mesh(), "wood": Mesh()}
    parts["basalt"].extend(prism(2.4, 2.2, 0.8, 8, uv_scale=0.6, phase=math.pi / 8))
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
    return {"basalt": m}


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


def tangerine_tree(rng):
    """(LOD0, LOD1) parts. 수관 타원체(중심 1.75, 반경 1.15/0.85)는 감귤 미니게임 열매 위치 계산과 같다."""
    bark = _trunk(rng, 1.0, 0.09, 0.06)
    for k in range(3):
        b, mm = _branch(0.9, 0.05, rng.uniform(35, 55), k * 120 + rng.uniform(-20, 20), 0.8)
        bark.extend(b, mm)
    return _tree(bark, "leaf_tangerine", [_crown(rng, (0, 1.75, 0), (1.15, 0.85, 1.15), 64, 0.68)])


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


def palm_tree(rng):
    """(LOD0, LOD1) parts. LOD1 은 잎 카드의 세로 분할을 6 -> 3 으로 줄인다."""
    h = rng.uniform(6.5, 8.5)
    bend = rng.uniform(0.4, 1.3)
    bark = _trunk(rng, h, 0.24, 0.17, bend=bend, segs=12)
    crown0, crown1 = Mesh(), Mesh()
    top = np.array([bend, h, 0.0])
    n = 18
    for k in range(n):
        yaw = k * 360 / n + rng.uniform(-8, 8)
        pitch = rng.uniform(45, 95)
        L = rng.uniform(2.6, 3.4)
        fb = rng.uniform(0.6, 1.2)
        m4 = chain(m_translate(*top), m_rot_y(yaw), m_rot_x(pitch), m_rot_x(0))
        crown0.extend(card(1.05, L, bend=fb, segs=6), m4)
        crown1.extend(card(1.05, L, bend=fb, segs=3), m4)
    bark.extend(ellipsoid(0.35, 0.45, 0.35, 6, 8), m_translate(bend, h - 0.15, 0))
    return ({"bark": bark, "palm": soft_normals(crown0, top - [0, 0.8, 0], up_bias=0.8)},
            {"bark": bark, "palm": soft_normals(crown1, top - [0, 0.8, 0], up_bias=0.8)})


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


def eulalia_clump(rng, blades=20, plumes=6, lod=0):
    """억새 한 포기 (LOD0 ~ 200 tris, LOD1 ~ 90 tris): 가는 잎 띠 `blades` 장이 밑동에서 사방으로 활처럼 휘고,
    그 사이로 곧은 줄기 끝의 이삭 카드 `plumes` 장이 선다. 잎 띠는 끝이 뾰족한 실제 지오메트리라
    평면 카드의 직선 테두리가 없다. 이삭은 텍스처 오른쪽 절반(u 0.5~1)."""
    m = Mesh()
    for k in range(blades):
        a = (k + rng.uniform(-0.3, 0.3)) * 2 * math.pi / blades
        r = rng.uniform(0.02, 0.22)
        h = rng.uniform(0.9, 1.5)
        m.extend(_blade(h, rng.uniform(0.07, 0.11), rng.uniform(0.25, 0.7) * h, 4 if lod == 0 else 2),
                 chain(m_translate(r * math.cos(a), -0.05, r * math.sin(a)), m_rot_y(math.degrees(a)),
                       m_rot_x(rng.uniform(5, 28))))
    for k in range(plumes):
        a = (k + rng.uniform(-0.3, 0.3)) * 2 * math.pi / plumes
        r = rng.uniform(0.0, 0.18)
        h = rng.uniform(1.3, 1.85)
        m.extend(card(0.34, h, u0=0.5, u1=1.0, bend=rng.uniform(0.0, 0.18), segs=3 if lod == 0 else 1),
                 chain(m_translate(r * math.cos(a), -0.05, r * math.sin(a)), m_rot_y(math.degrees(a) + rng.uniform(-40, 40)),
                       m_rot_x(rng.uniform(-3, 9))))
    return {"eulalia": soft_normals(m, (0, -0.6, 0), up_bias=0.6)}


def grass_tuft(rng, n=5):
    m = Mesh()
    for k in range(n):
        m.extend(card(0.7, 0.5 * rng.uniform(0.8, 1.3), bend=0.05, segs=1),
                 chain(m_translate(rng.uniform(-0.2, 0.2), -0.03, rng.uniform(-0.2, 0.2)),
                       m_rot_y(k * 180 / n + rng.uniform(-10, 10))))
    return {"grass": soft_normals(m, (0, -0.5, 0), up_bias=0.8)}


def coastal_rock(rng):
    return {"basalt": ellipsoid(1.0, 0.62, 0.85, 9, 13, uv_scale=0.8, deform=_lumpy(rng, 0.28, 2.2))}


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
    parts = {"basalt": Mesh(), "ember": Mesh()}
    parts["basalt"].extend(prism(1.9, 1.5, 2.1, 14, uv_scale=0.6))
    for k in range(14):
        a = 2 * math.pi * k / 14
        parts["basalt"].extend(stone(rng, 0.32, 0.22, 0.28, 0.2),
                               m_translate(1.4 * math.cos(a), 2.18, 1.4 * math.sin(a)))
    parts["ember"].extend(prism(1.05, 1.05, 0.05, 14, y0=2.1))
    return parts


def wish_altar(rng):
    parts = {"basalt": Mesh()}
    # 현무암 받침: 아래로 2m 연장해 경사면 낮은 쪽에서도 지면에 닿는다
    parts["basalt"].extend(box(2.5, 2.0, 2.5, uv_scale=0.6, center=(0, -1.0, 0)))
    parts["basalt"].extend(box(2.4, 0.7, 2.4, uv_scale=0.6, center=(0, 0.35, 0)))
    parts["basalt"].extend(box(1.6, 0.12, 1.6, uv_scale=0.6, center=(0, 0.76, 0)))
    for k in range(10):
        a = 2 * math.pi * k / 10
        parts["basalt"].extend(stone(rng, 0.3, 0.2, 0.25), m_translate(1.6 * math.cos(a), 0.1, 1.6 * math.sin(a)))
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
    return {"basalt": m}


def olle_sign(rng):
    parts = {"wood": Mesh(), "ribbon": Mesh()}
    parts["wood"].extend(box(0.14, 1.5, 0.14, center=(0, 0.75, 0)))
    parts["wood"].extend(box(0.9, 0.22, 0.05, center=(0.32, 1.25, 0.09)))
    for k, x in enumerate((-0.02, 0.05)):
        rib = card(0.05, 0.55, u0=0.5 * k, u1=0.5 * k + 0.5, segs=2)
        parts["ribbon"].extend(rib, chain(m_translate(0.08 + x, 1.45, 0.08), m_rot_z(180), m_rot_y(rng.uniform(-20, 20))))
    return parts


def stone_lantern(rng):
    parts = {"basalt": Mesh(), "window": Mesh()}
    b = parts["basalt"]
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
    """실제 크기 감귤(반지름 5.5cm, 살짝 납작) + 꼭지 잎."""
    f = ellipsoid(0.055, 0.047, 0.055, 12, 18, uv_scale=1.0,
                  deform=lambda x, y, z: 0.004 * np.sin(np.arctan2(z, x) * 9))
    p, n, uv, idx = f.arrays()
    uv = np.c_[uv[:, 0] / uv[:, 0].max(), uv[:, 1] / uv[:, 1].max()]
    uv[:, 1] = 1 - uv[:, 1]
    leaf = card(0.035, 0.06, bend=0.015, segs=2)
    stem = prism(0.004, 0.003, 0.02, 5, y0=0.044)
    return {"peel": Mesh().add(p, n, uv, idx),
            "leaf": Mesh().extend(leaf, chain(m_translate(0.0, 0.05, 0.0), m_rot_x(-65))).extend(stem)}


def basalt_stone(rng):
    return {"basalt": ellipsoid(0.42, 0.17, 0.36, 9, 14, uv_scale=1.2, deform=_lumpy(rng, 0.08, 3.0))}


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
    """황금 소라: 나선형 원뿔."""
    def fn(U, V):
        t = V
        turns = 3.2
        a = U * 2 * math.pi
        sp = t * turns * 2 * math.pi
        R = 0.11 * (1 - t) ** 1.1 + 0.005
        rr = R * (0.55 + 0.45 * np.cos(a)) * (1 + 0.08 * np.abs(np.sin(a * 6)))
        x = (R * 0.9 + rr * np.cos(a) * 0.6) * np.cos(sp)
        z = (R * 0.9 + rr * np.cos(a) * 0.6) * np.sin(sp)
        y = t * 0.26 + rr * np.sin(a) * 0.5
        return np.stack([x, y, z], -1)
    m = grid_surface(fn, 12, 60, uv_scale=(0.5, 2.0), closed_u=True)
    p, n, uv, idx = m.arrays()
    uv[:, 0] = 0.5 + uv[:, 0] % 0.5
    return {"conch": Mesh().add(p, n, uv, idx)}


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
    # 바깥면(테두리까지)과 안쪽면을 따로 만든다. lathe 는 아래->위 프로파일에서 바깥을 향하므로
    # 안쪽 벽·바닥은 법선과 와인딩을 함께 뒤집어 바구니 안쪽을 향하게 한다.
    outer = lathe([(0.0, 0.02), (0.30, 0.02), (0.38, 0.12), (0.44, 0.38), (0.47, 0.46), (0.45, 0.475)],
                  24, uv_scale=(1.0, 1.0))
    p, n, uv, idx = lathe([(0.0, 0.08), (0.35, 0.14), (0.40, 0.40), (0.43, 0.47), (0.45, 0.475)],
                          24, uv_scale=(1.0, 1.0)).arrays()
    m = Mesh().extend(outer).add(p, -n, uv, idx.reshape(-1, 3)[:, ::-1])
    handle = Mesh()
    for k in range(12):
        a0 = math.pi * k / 12
        handle.extend(box(0.04, 0.04, 0.09), m_translate(0.44 * math.cos(a0), 0.47 + 0.4 * math.sin(a0), 0))
    return {"weave": Mesh().extend(m).extend(handle)}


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
    """테우(통나무 뗏목) + 작은 돛대."""
    parts = {"wood": Mesh(), "bark": Mesh()}
    for k in range(9):
        x = (k - 4) * 0.36
        L = 6.2 - abs(k - 4) * 0.25
        parts["bark"].extend(_trunk(rng, L, 0.18, 0.15, segs=4), chain(m_translate(x, 0.18, L / 2), m_rot_x(-90)))
    for z in (-2.2, 0.0, 2.2):
        parts["wood"].extend(box(3.6, 0.12, 0.18, center=(0, 0.38, z)))
    parts["wood"].extend(prism(0.07, 0.05, 3.2, 8, y0=0.4), m_translate(0, 0, 0.8))
    parts["wood"].extend(box(1.4, 0.06, 0.06, center=(0, 3.0, 0.8)))
    parts["wood"].extend(box(0.8, 0.4, 0.5, center=(0.6, 0.62, -1.6)))
    return parts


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
