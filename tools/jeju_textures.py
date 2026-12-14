"""절차적 PBR 텍스처 생성기 (numpy + Pillow, 결정론적).

채널 규약: albedo = sRGB(RGBA), normal = 선형 탄젠트 공간(ts=normalize(-df/du, -df/dv, 1)),
MR = 선형 RGB (G = roughness, B = metallic).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


# --------------------------------------------------------------------------------------
# 노이즈
# --------------------------------------------------------------------------------------
def _interp_axis(grid, n_out, freq, axis, offset=0.0):
    """grid 를 axis 방향으로 n_out 개 샘플로 보간 (주기적, smoothstep)."""
    t = (np.arange(n_out) + 0.5) * freq / n_out + offset
    i0 = np.floor(t).astype(np.int64)
    f = t - i0
    f = f * f * (3 - 2 * f)
    a = np.take(grid, i0 % freq, axis=axis)
    b = np.take(grid, (i0 + 1) % freq, axis=axis)
    shape = [1, 1]
    shape[axis] = n_out
    f = f.reshape(shape)
    return a * (1 - f) + b * f


def value_noise(h, w, fy, fx, rng):
    grid = rng.random((fy, fx)).astype(np.float32)
    rows = _interp_axis(grid, w, fx, axis=1)
    return _interp_axis(rows, h, fy, axis=0).astype(np.float32)


def fbm(h, w, base, octaves, rng, gain=0.5, aspect=1.0):
    """타일링되는 fBm [0,1] 근사."""
    out = np.zeros((h, w), np.float32)
    amp, total = 1.0, 0.0
    f = base
    for _ in range(octaves):
        out += amp * value_noise(h, w, max(1, int(round(f * aspect))), max(1, int(round(f))), rng)
        total += amp
        amp *= gain
        f *= 2
    return out / total


def ridged(h, w, base, octaves, rng):
    out = np.zeros((h, w), np.float32)
    amp, total, f = 1.0, 0.0, base
    for _ in range(octaves):
        n = 1.0 - np.abs(value_noise(h, w, f, f, rng) * 2 - 1)
        out += amp * n * n
        total += amp
        amp *= 0.5
        f *= 2
    return out / total


def worley(h, w, cells, rng, jitter=0.9):
    """타일링 Worley (F1, F2) — 셀 단위 거리."""
    pts = rng.random((cells, cells, 2)) * jitter + (1 - jitter) / 2
    ys = (np.arange(h) + 0.5) * cells / h
    xs = (np.arange(w) + 0.5) * cells / w
    Y, X = np.meshgrid(ys, xs, indexing="ij")
    cy, cx = np.floor(Y).astype(int), np.floor(X).astype(int)
    f1 = np.full((h, w), 9.0, np.float32)
    f2 = np.full((h, w), 9.0, np.float32)
    cid = np.zeros((h, w), np.int64)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            gy, gx = cy + dy, cx + dx
            p = pts[gy % cells, gx % cells]
            d = np.sqrt((gy + p[..., 0] - Y) ** 2 + (gx + p[..., 1] - X) ** 2).astype(np.float32)
            closer = d < f1
            f2 = np.where(closer, f1, np.minimum(f2, d))
            cid = np.where(closer, (gy % cells) * cells + (gx % cells), cid)
            f1 = np.where(closer, d, f1)
    return f1, f2, cid


def height_to_normal(hgt, strength, wrap=True):
    """hgt: 텍셀 단위 높이. strength: 기울기 배율."""
    if wrap:
        du = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1)) * 0.5
        dv = (np.roll(hgt, -1, 0) - np.roll(hgt, 1, 0)) * 0.5
    else:
        dv, du = np.gradient(hgt)
    n = np.stack([-du * strength, -dv * strength, np.ones_like(hgt)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n


def lerp(a, b, t):
    a, b, t = np.asarray(a), np.asarray(b), np.asarray(t)
    if t.ndim > 0 and (a.shape[-1:] == (3,) or b.shape[-1:] == (3,)) and t.shape[-1:] != (3,):
        t = t[..., None]
    return a + (b - a) * t


def ss(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def col(*c):
    return np.array(c, np.float32)


# --------------------------------------------------------------------------------------
# 저장
# --------------------------------------------------------------------------------------
def _to8(x):
    return (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)


def linear_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def dilate_rgb(rgb, alpha, px=12):
    """알파 컷아웃 edge padding: alpha==0 픽셀의 RGB 를 인접 불투명 픽셀 색으로 px 회 번져 채운다.
    밉맵 축소 시 투명 영역의 검정/회색이 섞여 잎 가장자리에 회백색 프린지가 생기는 것을 막는다."""
    rgb = np.array(rgb, np.float32, copy=True)
    filled = np.asarray(alpha) > 0.5
    if filled.all() or not filled.any():
        return rgb
    for _ in range(px):
        acc = np.zeros_like(rgb)
        cnt = np.zeros(filled.shape, np.float32)
        f = filled.astype(np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                acc += np.roll(rgb * f[..., None], (dy, dx), axis=(0, 1))
                cnt += np.roll(f, (dy, dx), axis=(0, 1))
        grow = (~filled) & (cnt > 0)
        rgb[grow] = acc[grow] / cnt[grow][:, None]
        filled = filled | grow
    # 패딩 범위 밖의 나머지 투명 영역은 불투명 평균색 (저해상도 밉에서도 색이 튀지 않게)
    rgb[~filled] = rgb[np.asarray(alpha) > 0.5].mean(axis=0)
    return rgb


def save_albedo(path, rgb_linear, alpha=None):
    if alpha is not None:
        rgb_linear = dilate_rgb(rgb_linear, alpha, 12)
    srgb = linear_to_srgb(rgb_linear)
    if alpha is not None:
        Image.fromarray(_to8(np.dstack([srgb, alpha])), "RGBA").save(path, optimize=False, compress_level=6)
    else:
        Image.fromarray(_to8(srgb), "RGB").save(path, compress_level=6)


def save_normal(path, n):
    Image.fromarray(_to8(n * 0.5 + 0.5), "RGB").save(path, compress_level=6)


def save_mr(path, rough, metal=None, ao=None):
    h, w = rough.shape
    r = np.ones((h, w), np.float32) if ao is None else ao
    b = np.zeros((h, w), np.float32) if metal is None else metal
    Image.fromarray(_to8(np.dstack([r, rough, b])), "RGB").save(path, compress_level=6)


def save_set(out: Path, name, albedo, normal, rough, metal=None, alpha=None):
    save_albedo(out / f"{name}_albedo.png", albedo, alpha)
    save_normal(out / f"{name}_normal.png", normal)
    save_mr(out / f"{name}_mr.png", rough, metal)
    return [f"{name}_albedo.png", f"{name}_normal.png", f"{name}_mr.png"]


# --------------------------------------------------------------------------------------
# 재질별 타일링 텍스처
# --------------------------------------------------------------------------------------
def tex_basalt(out, size=1024, seed=11):
    """제주 현무암: 검회색 다공질(기공) 표면."""
    rng = np.random.default_rng(seed)
    base = fbm(size, size, 4, 7, rng)
    f1, f2, _ = worley(size, size, 48, rng)
    pores = ss(0.32, 0.12, f1)  # 기공 구멍
    f1b, _, _ = worley(size, size, 140, rng)
    pores_small = ss(0.30, 0.10, f1b) * (fbm(size, size, 6, 3, rng) > 0.45)
    hgt = base * 6.0 - pores * 3.5 - pores_small * 1.6 + ridged(size, size, 8, 4, rng) * 1.5
    # 자연스러운 화산암 회흑색 (albedo 0.14~0.22) + 기공은 더 깊고 어둡게
    tone = 0.14 + 0.08 * base + 0.015 * fbm(size, size, 32, 3, rng)
    alb = np.stack([tone, tone * 0.985, tone * 0.965], -1)
    alb *= (1 - 0.62 * pores - 0.45 * pores_small)[..., None]
    # 은은한 이끼·지의류 변주 (초록 이끼 + 회백 지의류)
    moss_n = fbm(size, size, 5, 5, rng)
    lichen = ss(0.60, 0.80, moss_n)
    moss = ss(0.66, 0.86, fbm(size, size, 9, 4, rng)) * (1 - pores)
    alb = lerp(alb, col(0.20, 0.20, 0.16), lichen * 0.30)
    alb = lerp(alb, col(0.07, 0.11, 0.04), moss * 0.45)
    rough = np.clip(0.80 + 0.12 * base - 0.08 * lichen + 0.06 * moss, 0, 1)
    return save_set(out, "basalt", alb, height_to_normal(hgt, 1.35), rough)


def tex_thatch(out, size=512, seed=12):
    """초가지붕: 볏짚 + 마름모 새끼줄(제주 '집줄')."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size] / size
    streak = fbm(size, size, 8, 5, rng, aspect=0.12)
    fine = value_noise(size, size, 8, 256, rng)
    straw = 0.55 * streak + 0.45 * fine
    # 새끼줄 격자 (주기 8 x 8 — 타일링)
    rope_u = np.abs(((x * 4) % 1.0) - 0.5)
    rope_v = np.abs(((y * 4) % 1.0) - 0.5)
    rope = np.maximum(ss(0.045, 0.01, 0.5 - rope_u), ss(0.045, 0.01, 0.5 - rope_v))
    alb = lerp(col(0.28, 0.21, 0.11), col(0.55, 0.44, 0.25), straw)
    alb = lerp(alb, col(0.18, 0.14, 0.08), rope * 0.85)
    weather = fbm(size, size, 3, 4, rng)
    alb = lerp(alb, col(0.22, 0.20, 0.17), ss(0.55, 0.8, weather) * 0.5)
    hgt = straw * 5 + rope * 4
    return save_set(out, "thatch", alb, height_to_normal(hgt, 1.2), 0.88 + 0.1 * straw)


def tex_plaster(out, size=512, seed=13):
    """등대 백색 회반죽 (미세 요철 + 빗물 얼룩)."""
    rng = np.random.default_rng(seed)
    n = fbm(size, size, 6, 7, rng)
    streak = fbm(size, size, 24, 3, rng, aspect=0.15)
    alb = np.ones((size, size, 3), np.float32) * col(0.86, 0.86, 0.83)
    alb = lerp(alb, col(0.66, 0.66, 0.62), ss(0.55, 0.85, streak) * 0.45)
    alb *= (0.95 + 0.07 * n)[..., None]
    return save_set(out, "plaster", alb, height_to_normal(n * 3, 0.6), 0.72 + 0.15 * n)


def tex_wood(out, size=512, seed=14):
    """해풍에 바랜 목재 (부두·데크·이정표)."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size] / size
    grain = fbm(size, size, 4, 6, rng, aspect=0.06)
    rings = 0.5 + 0.5 * np.sin((x * 24 + grain * 6) * 2 * np.pi)
    plank = np.abs(((x * 4) % 1.0) - 0.5)
    gap = ss(0.485, 0.5, plank)
    alb = lerp(col(0.30, 0.25, 0.19), col(0.50, 0.44, 0.36), 0.6 * grain + 0.4 * rings)
    alb = lerp(alb, col(0.62, 0.60, 0.56), ss(0.55, 0.85, fbm(size, size, 3, 4, rng)) * 0.55)  # 은빛 풍화
    alb *= (1 - 0.75 * gap)[..., None]
    hgt = rings * 1.2 + grain * 2 - gap * 6
    return save_set(out, "wood", alb, height_to_normal(hgt, 1.0), 0.78 + 0.15 * grain)


def tex_bark(out, size=512, seed=15):
    rng = np.random.default_rng(seed)
    ridges = ridged(size, size, 6, 5, rng)
    stretch = fbm(size, size, 3, 6, rng, aspect=4.0)
    v = 0.6 * ridges + 0.4 * stretch
    alb = lerp(col(0.06, 0.05, 0.04), col(0.24, 0.20, 0.15), v)
    moss = ss(0.6, 0.8, fbm(size, size, 4, 5, rng))
    alb = lerp(alb, col(0.09, 0.16, 0.04), moss * 0.6)
    return save_set(out, "bark", alb, height_to_normal(v * 8, 1.0), 0.9 - 0.1 * moss)


def tex_tangerine_peel(out, size=512, seed=16):
    rng = np.random.default_rng(seed)
    f1, _, _ = worley(size, size, 64, rng)
    dimples = ss(0.0, 0.45, f1)
    n = fbm(size, size, 4, 5, rng)
    alb = lerp(col(0.80, 0.22, 0.01), col(0.95, 0.42, 0.03), 0.6 * n + 0.4 * dimples)
    # 꼭지 부분(v=0 근처) 초록빛
    y = np.mgrid[0:size, 0:size][0] / size
    alb = lerp(alb, col(0.18, 0.25, 0.04), ss(0.06, 0.0, y))
    return save_set(out, "tangerine", alb, height_to_normal(dimples * 2.5, 1.0), 0.42 + 0.15 * (1 - dimples))


def tex_pearl(out, size=512, seed=17):
    """진주층(자개) + 조개 껍데기 줄무늬."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size] / size
    n = fbm(size, size, 3, 6, rng)
    irid = 0.5 + 0.5 * np.sin((n * 3 + y * 2) * 2 * np.pi)
    nacre = lerp(col(0.82, 0.80, 0.86), col(0.80, 0.90, 0.88), irid)
    bands = 0.5 + 0.5 * np.sin(y * 40 * np.pi + n * 4)
    shell = lerp(col(0.45, 0.30, 0.22), col(0.80, 0.66, 0.52), bands)
    alb = np.where((x < 0.5)[..., None], nacre, shell)
    rough = np.where(x < 0.5, 0.18 + 0.1 * n, 0.55 + 0.2 * bands)
    hgt = np.where(x < 0.5, n * 0.5, bands * 2.0)
    return save_set(out, "pearl", alb, height_to_normal(hgt, 1.0, wrap=False), rough)


def tex_olle_ribbon(out, size=256):
    """올레 리본: 주황 + 하늘색 두 줄 (u 방향 반반)."""
    y, x = np.mgrid[0:size, 0:size] / size
    alb = np.where((x < 0.5)[..., None], col(0.95, 0.38, 0.03), col(0.10, 0.52, 0.85))
    weave = 0.92 + 0.08 * np.sin(y * size * 0.9)
    alb = alb * weave[..., None]
    return save_set(out, "olle_ribbon", alb, height_to_normal(weave * 2, 0.5, wrap=False), np.full((size, size), 0.7))


def _cutout(size, draw, seed):
    """draw(rng) -> (alpha, albedo, height) 공통 래퍼."""
    rng = np.random.default_rng(seed)
    return draw(rng, size)


def _leaf_blobs(rng, size, count, rmin, rmax, colors, flower=None, fruit=None, clusters=5):
    """잎 클러스터 카드: 잔가지에서 갈라진 잎 뭉치(clusters 개)의 알파 컷아웃. (alpha, albedo, normal) 을 돌려준다.
    근경에서 원판처럼 평평해 보이지 않게
    - 외곽선이 뭉치마다 불룩한 불규칙 윤곽이고 뭉치 사이로 하늘이 비친다,
    - 먼저 그린(아래) 잎일수록 어둡다(카드 안 자기 그늘),
    - 잎마다 기울기와 잎맥을 따라 접힌 법선(V 자)을 준다(높이 차분 대신 잎 단위 법선)."""
    alpha = np.zeros((size, size), np.float32)
    alb = np.zeros((size, size, 3), np.float32)
    nrm = np.zeros((size, size, 3), np.float32)
    nrm[..., 2] = 1.0
    Y, X = np.mgrid[0:size, 0:size].astype(np.float32)
    c0 = np.array([size / 2, size / 2], np.float32)
    hubs = []
    for k in range(clusters):
        a = 2 * np.pi * (k + rng.uniform(-0.3, 0.3)) / clusters
        hubs.append(c0 + size * rng.uniform(0.15, 0.3) * np.array([np.cos(a), np.sin(a)], np.float32))
    twig = col(0.16, 0.11, 0.06)
    for h in hubs:  # 잔가지 (가운데 -> 뭉치)
        d = h - c0
        L = float(np.linalg.norm(d))
        t = np.clip(((X - c0[0]) * d[0] + (Y - c0[1]) * d[1]) / (L * L), 0, 1)
        dist = np.hypot(X - (c0[0] + t * d[0]), Y - (c0[1] + t * d[1]))
        m = dist < size * (0.006 + 0.004 * (1 - t))
        alb[m] = twig
        alpha[m] = 1.0
    for i in range(count):
        if rng.random() < 0.15:
            cx, cy = c0 + rng.normal(0, size * 0.07, 2)
        else:
            cx, cy = hubs[rng.integers(clusters)] + rng.normal(0, size * 0.07, 2)
        if np.hypot(cx - c0[0], cy - c0[1]) > size * 0.42:  # 카드 테두리에 잘린 잎 방지
            continue
        L = rng.uniform(rmin, rmax) * size
        W = L * rng.uniform(0.32, 0.45)
        ang = rng.random() * np.pi
        x0, x1 = int(max(cx - L, 0)), int(min(cx + L + 1, size))
        y0, y1 = int(max(cy - L, 0)), int(min(cy + L + 1, size))
        if x1 <= x0 or y1 <= y0:
            continue
        dx, dy = X[y0:y1, x0:x1] - cx, Y[y0:y1, x0:x1] - cy
        ca, sa = np.cos(ang), np.sin(ang)
        u = (dx * ca + dy * sa) / L
        v = (-dx * sa + dy * ca) / W
        shape = (u * u + v * v * (1 + 0.6 * u)) < 1.0
        if not shape.any():
            continue
        layer = 0.62 + 0.38 * i / max(count - 1, 1)  # 아래 잎은 위 잎 그늘
        tone = colors[rng.integers(len(colors))] * rng.uniform(0.8, 1.15) * layer
        vein = 1.0 - 0.25 * ss(0.08, 0.0, np.abs(v))
        shade = (0.78 + 0.22 * (1 - np.abs(v))) * vein
        alb[y0:y1, x0:x1][shape] = tone[None, :] * shade[shape][:, None]
        alpha[y0:y1, x0:x1][shape] = 1.0
        tilt = rng.normal(0, 0.28, 2)
        fold = 0.38 * np.sign(v)  # 잎맥 양쪽이 바깥으로 기운다
        curl = 0.3 * u            # 끝으로 갈수록 휜다
        nx = tilt[0] + fold * -sa + curl * ca
        ny = tilt[1] + fold * ca + curl * sa
        n = np.stack([nx, ny, np.ones_like(nx)], -1)
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        nrm[y0:y1, x0:x1][shape] = n[shape]
    for spec in (flower, fruit):
        if spec is None:
            continue
        color, n, rad = spec
        for _ in range(n):
            cx, cy = hubs[rng.integers(clusters)] + rng.normal(0, size * 0.05, 2)
            R = rad * size * rng.uniform(0.8, 1.2)
            x0, x1 = int(max(cx - R, 0)), int(min(cx + R + 1, size))
            y0, y1 = int(max(cy - R, 0)), int(min(cy + R + 1, size))
            if x1 <= x0 or y1 <= y0:
                continue
            ddx, ddy = (X[y0:y1, x0:x1] - cx) / R, (Y[y0:y1, x0:x1] - cy) / R
            d = np.sqrt(ddx ** 2 + ddy ** 2)
            m = d < 1
            shade = (1.05 - 0.45 * d)[m]
            alb[y0:y1, x0:x1][m] = color[None, :] * shade[:, None]
            alpha[y0:y1, x0:x1][m] = 1.0
            dome = np.stack([ddx, ddy, np.sqrt(np.clip(1 - d * d, 0.05, 1))], -1)
            nrm[y0:y1, x0:x1][m] = (dome / np.linalg.norm(dome, axis=-1, keepdims=True))[m]
    return alpha, alb, nrm


def tex_foliage(out, size=512):
    files = []
    sets = {
        # 감귤나무 잎 (짙은 광택 + 작은 감귤)
        "leaf_tangerine": dict(count=560, rmin=0.035, rmax=0.06,
                               colors=[col(0.09, 0.24, 0.05), col(0.13, 0.31, 0.06), col(0.07, 0.19, 0.04)],
                               fruit=(col(0.95, 0.40, 0.02), 26, 0.028), seed=21),
        # 동백 (짙은 녹색 + 붉은 꽃)
        "leaf_camellia": dict(count=680, rmin=0.03, rmax=0.055,
                              colors=[col(0.06, 0.19, 0.05), col(0.09, 0.25, 0.06), col(0.05, 0.15, 0.04)],
                              flower=(col(0.62, 0.02, 0.05), 30, 0.03), seed=22),
        # 곶자왈 활엽수 (밝은 연두 ~ 짙은 녹색)
        "leaf_forest": dict(count=680, rmin=0.03, rmax=0.07,
                            colors=[col(0.14, 0.30, 0.06), col(0.22, 0.38, 0.08), col(0.10, 0.23, 0.05)],
                            seed=23),
    }
    for name, cfg in sets.items():
        rng = np.random.default_rng(cfg.pop("seed"))
        a, alb, nrm = _leaf_blobs(rng, size, **cfg)
        # 잎 카드는 뒷면에서 볼 때 NdotV~0 이라 거칠기가 낮으면 그레이징 프레넬로 하늘(청회색)을 반사한다 -> 0.88
        rough = np.where(a > 0, 0.88, 1.0).astype(np.float32)
        files += save_set(out, name, alb, nrm, rough, alpha=a)
    files += tex_palm(out, size)
    files += tex_eulalia(out, size)
    files += tex_grass(out, size)
    return files


def tex_palm(out, size=512, seed=24):
    """야자수 잎: 중앙 엽축 + 좌우로 갈라진 소엽 (u=0..1 가로, v=0 엽축 시작 -> v=1 끝)."""
    rng = np.random.default_rng(seed)
    Y, X = np.mgrid[0:size, 0:size].astype(np.float32) / size
    t = Y  # 엽축 따라
    width = 0.48 * np.sin(np.clip(t, 0, 1) * np.pi) ** 0.7 * (1 - 0.3 * t)
    dx = X - 0.5
    rib = np.abs(dx) < 0.012
    # 소엽: 엽축에서 바깥으로 비스듬히 뻗는 줄
    phase = (np.abs(dx) * 1.2 + t) * 46
    leaflet = (np.abs((phase % 1.0) - 0.5) < 0.30) & (np.abs(dx) < width)
    tips = np.abs(dx) < width * (0.85 + 0.15 * value_noise(size, size, 4, 40, rng))
    alpha = ((leaflet & tips) | rib).astype(np.float32)
    shade = 0.75 + 0.25 * (1 - np.abs(dx) / np.maximum(width, 1e-3))
    base = lerp(col(0.13, 0.27, 0.05), col(0.28, 0.38, 0.10), value_noise(size, size, 6, 6, rng))
    alb = base * np.clip(shade, 0.5, 1.0)[..., None]
    alb = np.where(rib[..., None], col(0.30, 0.30, 0.12), alb)
    hgt = (phase % 1.0) * 2
    return save_set(out, "palm_frond", alb, height_to_normal(hgt, 0.5, wrap=False),
                    np.full((size, size), 0.86, np.float32), alpha=alpha)


def tex_eulalia(out, size=512, seed=25):
    """억새 아틀라스. 왼쪽 절반(u 0~0.5) = 잎 띠 한 장(v=1 밑동 -> v=0 끝, 메시가 끝을 뾰족하게 깎는다),
    오른쪽 절반(u 0.5~1) = 곧은 줄기 + 끝의 깃털 이삭 카드(v=1 밑동 -> v=0 이삭 끝)."""
    rng = np.random.default_rng(seed)
    alpha = np.zeros((size, size), np.float32)
    alb = np.zeros((size, size, 3), np.float32)
    nrm = np.zeros((size, size, 3), np.float32)
    nrm[..., 2] = 1.0
    Y, X = np.mgrid[0:size, 0:size].astype(np.float32) / size
    half = size // 2
    # --- 잎 띠: 밑동 짙은 녹색 -> 가운데 올리브 -> 끝 마른 황금빛, 세로 결과 가운데 잎맥
    u = X[:, :half] * 2.0  # 0..1 (띠 가로)
    v = 1.0 - Y[:, :half]  # 0 밑동 -> 1 끝
    streak = value_noise(size, half, 4, 90, rng)  # 세로 결
    tone = lerp(col(0.10, 0.20, 0.04), col(0.26, 0.30, 0.09), ss(0.0, 0.55, v))
    tone = lerp(tone, col(0.46, 0.38, 0.18), ss(0.45, 1.0, v) * (0.75 + 0.25 * streak))
    mid = np.exp(-((u - 0.5) / 0.045) ** 2)
    tone = tone * (0.82 + 0.3 * streak)[..., None]
    tone = lerp(tone, col(0.58, 0.55, 0.32), mid * 0.55)
    edge = np.abs(u - 0.5) * 2.0
    alb[:, :half] = tone * (1.0 - 0.18 * edge)[..., None]  # 가장자리 살짝 어둡게
    alpha[:, :half] = (edge < 0.97).astype(np.float32)
    # 잎맥에서 양쪽으로 접힌 법선 (V 자)
    side = np.sign(u - 0.5) * np.minimum(edge * 0.8, 0.6)
    nn = np.stack([side, np.zeros_like(side), np.sqrt(1 - side ** 2)], -1)
    nrm[:, :half] = nn
    # --- 이삭 카드: 가는 줄기 + 위쪽 38% 깃털
    up = X[:, half:] * 2.0 - 1.0  # -1..1
    t = 1.0 - Y[:, half:]         # 0 밑동 -> 1 끝
    cx = 0.04 * np.sin(t * 2.2)   # 살짝 휜 줄기
    stem = (np.abs(up - cx) < 0.045 * (1.0 - 0.5 * t)) & (t < 0.97)
    plume_t = np.clip((t - 0.58) / 0.40, 0, 1)
    spread = 0.62 * np.maximum(np.sin(np.clip(plume_t, 0, 1) * np.pi * 0.85 + 0.15), 0.0) ** 0.7 * (plume_t > 0)
    hair = value_noise(size, half, 5, 70, rng)  # 세로로 긴 털 결
    fine = value_noise(size, half, 60, 40, rng)
    plume = (plume_t > 0) & (np.abs(up - cx) < spread * (0.55 + 0.7 * hair)) & ((hair * 0.7 + fine * 0.3) > 0.34)
    pt = lerp(col(0.40, 0.33, 0.22), col(0.60, 0.52, 0.38), fine)  # 크림 ~ 연갈색(은빛 하이라이트 없이)
    sub = np.zeros_like(alpha[:, half:])
    sub[stem | plume] = 1.0
    alpha[:, half:] = sub
    ab = np.zeros((size, half, 3), np.float32)
    ab[plume] = (pt * (0.8 + 0.3 * hair)[..., None])[plume]
    ab[stem] = np.broadcast_to(col(0.34, 0.32, 0.16), ab.shape)[stem]
    alb[:, half:] = ab
    return save_set(out, "eulalia", alb, nrm, np.full((size, size), 0.8, np.float32), alpha=alpha)


def tex_grass(out, size=512, seed=26):
    rng = np.random.default_rng(seed)
    alpha = np.zeros((size, size), np.float32)
    alb = np.zeros((size, size, 3), np.float32)
    Y, X = np.mgrid[0:size, 0:size].astype(np.float32) / size
    for k in range(70):
        x0 = rng.random()
        h = rng.uniform(0.4, 0.98)
        bend = rng.uniform(-0.15, 0.15)
        t = np.clip((1.0 - Y) / h, 0, 1)
        cx = x0 + bend * t * t
        w = 0.010 * (1 - t) + 0.0015
        blade = (np.abs(X - cx) < w) & (Y > 1 - h)
        alpha[blade] = 1
        tone = lerp(col(0.10, 0.20, 0.04), col(0.32, 0.38, 0.10), rng.random())
        alb[blade] = tone * (0.6 + 0.5 * t[blade])[:, None]
    return save_set(out, "grass", alb, height_to_normal(alpha, 0.3, wrap=False),
                    np.full((size, size), 0.8, np.float32), alpha=alpha)


def tex_misc(out):
    """작은 단색 계열: 감귤바구니 등 공통 짚 짜임 / 흰 바탕 MR."""
    files = []
    rng = np.random.default_rng(41)
    size = 256
    Y, X = np.mgrid[0:size, 0:size].astype(np.float32) / size
    weave = 0.5 + 0.5 * np.sin(X * 16 * 2 * np.pi) * np.sin(Y * 16 * 2 * np.pi)
    alb = lerp(col(0.30, 0.20, 0.09), col(0.58, 0.42, 0.22), weave * 0.7 + 0.3 * fbm(size, size, 8, 3, rng))
    files += save_set(out, "weave", alb, height_to_normal(weave * 4, 0.8), 0.85 + 0.1 * weave)
    return files
